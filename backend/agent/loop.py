import json
import re
from dataclasses import dataclass, field
from datetime import date

from backend import llm, store
from backend.agent import guard, tools
from backend.agent.intent import LABEL_CN, classify
from backend.agent.prompts import (
    ESCALATION_PROMPT,
    INTENT_RULES,
    NORMAL_EXTRA_ACTION,
    SAFETY_EXTRA_ACTION,
    SIMPLE_PROMPT,
    SYSTEM_PROMPT,
    TONE_HINTS,
)
from backend.config import (
    HISTORY_LIMIT,
    MAX_AGENT_STEPS,
    PRICE_IN_PER_1K,
    PRICE_OUT_PER_1K,
    RETRIEVE_SCORE_THRESHOLD,
)


KB_REQUIRED_INTENTS = {"policy", "aftersale", "logistics"}
KB_NUDGE = (
    "（系统校验）你尚未调用 search_knowledge 就给出了答复，其中可能包含未经核实的政策或操作步骤。"
    "请放弃刚才那版答复，先调用 search_knowledge 检索官方资料，再严格依据检索结果重新回答；"
    "若返回 covered=false，则如实说明官方资料中未找到相关说明，并调用 create_ticket 转人工确认。"
)


def _prefix_len(a: str, b: str) -> int:
    n = 0
    for x, y in zip(a, b):
        if x != y:
            break
        n += 1
    return n


@dataclass
class AgentResult:
    answer: str
    intent: str
    intent_label: str
    escalated: bool = False
    guard_hit: dict | None = None
    ticket: dict | None = None
    citations: list = field(default_factory=list)
    trace: list = field(default_factory=list)
    violations: list = field(default_factory=list)
    steps: int = 0
    usage: dict = field(default_factory=lambda: {"prompt_tokens": 0, "completion_tokens": 0})
    cost: float = 0.0


class Agent:
    def __init__(self, retriever):
        self.retriever = retriever

    def run(self, message: str, user: dict, history: list[dict] | None = None) -> AgentResult:
        history = history or []
        ctx = {
            "user": user,
            "user_id": user["user_id"],
            "history": history or [],
            "retriever": self.retriever,
            "citations": [],
            "internal_texts": [],
            "ticket": None,
            "ticket_category": "其他",
        }
        trace: list[dict] = []
        usage = {"prompt_tokens": 0, "completion_tokens": 0}

        def ask(messages, **kw):
            resp = llm.chat(messages, **kw)
            u = getattr(resp, "usage", None)
            if u:
                usage["prompt_tokens"] += getattr(u, "prompt_tokens", 0) or 0
                usage["completion_tokens"] += getattr(u, "completion_tokens", 0) or 0
            return resp

        # ── 第一层：规则前置拦截，不给模型自由发挥的机会 ──
        hit = guard.decide(message)
        if hit:
            ctx["ticket_category"] = hit["label"]
            ticket = self._force_ticket(user, message, hit["level"], hit["label"], hit["safety_flag"])
            ctx["ticket"] = ticket
            trace.append(
                {
                    "stage": "guard",
                    "hit": hit["label"],
                    "keywords": hit["keywords"],
                    "action": f"规则命中，跳过模型决策，自动创建 {ticket['level']} 工单 {ticket['ticket_id']}",
                }
            )
            label = "规则拦截·" + hit["label"]
            answer = self._escalation_reply(ask, hit["label"], hit["keywords"], ticket, hit["safety_flag"])
            return self._finish(answer, label, ctx, trace, usage, escalated=True, guard_hit=hit, steps=0)

        # ── 第二层：意图分类（轻量模型，省成本）──
        label, intent_note = classify(message, history)
        trace.append({"stage": "intent", "intent": label, "label": LABEL_CN[label]})
        if intent_note:
            trace.append({"stage": "intent_degraded", "note": intent_note})

        if label in ("chitchat", "out_of_scope"):
            prompt = SIMPLE_PROMPT.format(intent_label=LABEL_CN[label], intent_rule=INTENT_RULES[label])
            answer = ask([{"role": "user", "content": prompt}], temperature=0.4).choices[0].message.content or ""
            return self._finish(answer, label, ctx, trace, usage, steps=0)

        if label == "complaint":
            ctx["ticket_category"] = "投诉升级"
            ticket = self._force_ticket(user, message, "L2", "投诉升级", False)
            ctx["ticket"] = ticket
            trace.append(
                {"stage": "intent_escalation", "action": f"意图判定为投诉，自动创建工单 {ticket['ticket_id']}"}
            )
            answer = self._escalation_reply(ask, "投诉升级", ["投诉"], ticket, False)
            return self._finish(answer, label, ctx, trace, usage, escalated=True, steps=0)

        # ── 第三层：ReAct 工具调用循环 ──
        system = SYSTEM_PROMPT.format(
            user_id=user["user_id"],
            user_name=user["name"],
            member_level=user["member_level"],
            today=date.today().isoformat(),
        )
        messages: list = [{"role": "system", "content": system}]
        messages += history[-HISTORY_LIMIT * 2 :]
        messages.append({"role": "user", "content": message})

        answer = None
        steps = 0
        used_kb = False
        for step in range(1, MAX_AGENT_STEPS + 1):
            steps = step
            resp = ask(messages, tools=tools.TOOL_SCHEMAS)
            msg = resp.choices[0].message
            if not msg.tool_calls:
                answer = msg.content or ""
                if (
                    label in KB_REQUIRED_INTENTS
                    and not used_kb
                    and step < MAX_AGENT_STEPS
                ):
                    trace.append(
                        {"stage": "self_check", "step": step, "action": "未检索即作答，已要求先核实再重答"}
                    )
                    messages.append({"role": "assistant", "content": answer})
                    messages.append({"role": "user", "content": KB_NUDGE})
                    answer = None
                    continue
                break
            messages.append(
                {
                    "role": "assistant",
                    "content": msg.content or "",
                    "tool_calls": [
                        {
                            "id": tc.id,
                            "type": "function",
                            "function": {"name": tc.function.name, "arguments": tc.function.arguments},
                        }
                        for tc in msg.tool_calls
                    ],
                }
            )
            for tc in msg.tool_calls:
                name = tc.function.name
                try:
                    args = json.loads(tc.function.arguments or "{}")
                except json.JSONDecodeError:
                    args = {}
                result = tools.dispatch(name, args, ctx)
                if name == "search_knowledge":
                    used_kb = True
                trace.append({"stage": "tool", "step": step, "tool": name, "args": args, "result": result[:400]})
                messages.append({"role": "tool", "tool_call_id": tc.id, "content": result})

        if answer is None:
            ticket = ctx["ticket"] or self._force_ticket(user, message, "L2", "多轮未解决", False)
            ctx["ticket"] = ticket
            trace.append({"stage": "loop_limit", "action": f"达到 {MAX_AGENT_STEPS} 轮上限，转人工 {ticket['ticket_id']}"})
            answer = f"这个问题我需要请专人为您核实，已创建工单 {ticket['ticket_id']}，{ticket['sla']}会有售后同事联系您。"

        # ── 兜底保障：检索置信度不足时，无论模型是否自觉，代码强制补建工单 ──
        kb_conf = ctx.get("kb_confidence")
        if kb_conf is not None and kb_conf < RETRIEVE_SCORE_THRESHOLD and ctx["ticket"] is None:
            ticket = self._force_ticket(user, message, "L1", "知识库覆盖不足", False)
            ctx["ticket"] = ticket
            trace.append(
                {
                    "stage": "weak_coverage",
                    "confidence": kb_conf,
                    "action": f"检索置信度 {kb_conf} 低于覆盖阈值 {RETRIEVE_SCORE_THRESHOLD}（covered=false），代码强制补建工单 {ticket['ticket_id']}",
                }
            )
            answer = (
                f"{answer.rstrip()}\n\n为稳妥起见，我已同时创建工单 {ticket['ticket_id']}，"
                f"{ticket['sla']}会有专人向您确认。"
            )

        return self._finish(answer, label, ctx, trace, usage, steps=steps)

    def _force_ticket(self, user, message, level, label, safety_flag) -> dict:
        emotion = "愤怒" if level in ("L3", "L4") else "不满"
        return store.create_ticket(
            user_id=user["user_id"],
            issue=message[:300],
            type_=f"{label}转人工",
            level=level,
            emotion=emotion,
            safety_flag=safety_flag,
            category=label,
        )

    def _escalation_reply(self, ask, label, keywords, ticket, safety_flag) -> str:
        prompt = ESCALATION_PROMPT.format(
            category_label=label,
            keywords="、".join(keywords[:5]),
            ticket_id=ticket["ticket_id"],
            sla=ticket["sla"],
            tone_hint=TONE_HINTS.get(label, "对该问题表示重视，并为给用户带来的不便致歉"),
            extra_action=SAFETY_EXTRA_ACTION if safety_flag else NORMAL_EXTRA_ACTION,
        )
        resp = ask([{"role": "user", "content": prompt}], temperature=0.3)
        answer = (resp.choices[0].message.content or "").strip()
        problems = guard.check_answer(answer, [])
        if problems or not answer:
            answer = (
                f"我非常重视您反映的情况，已为您升级专人处理，工单号 {ticket['ticket_id']}，"
                f"{ticket['sla']}会有售后同事主动联系您。"
            )
            if safety_flag:
                answer += "请立即停止使用并断电该商品，保留商品与包装作为凭证；如已造成身体不适请及时就医。"
        return answer

    def _finish(self, answer, label, ctx, trace, usage, escalated=False, guard_hit=None, steps=0) -> AgentResult:
        answer = (answer or "").strip()
        violations = guard.check_answer(answer, ctx["internal_texts"])
        ticket = ctx["ticket"]
        if violations:
            trace.append({"stage": "post_check", "violations": violations})
            if ticket is None:
                ticket = self._force_ticket(ctx["user"], "合规兜底转人工", "L2", "合规兜底", False)
                ctx["ticket"] = ticket
            answer = guard.SAFE_FALLBACK + f" 工单号 {ticket['ticket_id']}，{ticket['sla']}会有同事联系您。"
            escalated = True

        # ── 兜底保障：模型编造工单号时，代码纠正为真实工单号 ──
        ticket_re = re.compile(r"\b[A-Z]{1,3}2026\d{2,12}(?:-\d{2,6})?\b")
        valid = {ticket["ticket_id"]} if ticket else set()
        for h in ctx.get("history") or []:
            valid.update(ticket_re.findall(h.get("content") or ""))
        fakes = [t for t in ticket_re.findall(answer) if t not in valid]
        if fakes:
            if ticket is None:
                ticket = self._force_ticket(ctx["user"], "答复中出现编造工单号，转人工核实", "L2", "合规兜底", False)
                ctx["ticket"] = ticket
                escalated = True
            pool = valid | {ticket["ticket_id"]}
            for t in fakes:
                answer = answer.replace(t, max(pool, key=lambda v: _prefix_len(v, t)))
            trace.append(
                {
                    "stage": "ticket_fix",
                    "fake": fakes,
                    "action": f"答复中出现不存在的工单号，代码已纠正为真实工单号 {ticket['ticket_id']}",
                }
            )

        seen, citations = set(), []
        kb_conf = ctx.get("kb_confidence")
        if kb_conf is not None and kb_conf < RETRIEVE_SCORE_THRESHOLD:
            ctx["citations"] = []
            trace.append({"stage": "cite_drop", "confidence": round(kb_conf, 3),
                          "action": "检索置信度低于覆盖阈值，不向用户展示低相关引用"})
        if (
            kb_conf is not None
            and kb_conf < RETRIEVE_SCORE_THRESHOLD
            and not any(k in answer for k in guard.ADMIT_KEYS)
        ):
            answer = "官方资料中暂未找到相关说明，已为您转人工核实。" + answer
            trace.append({"stage": "honesty_backstop", "confidence": round(kb_conf, 3),
                          "action": "低覆盖置信度下答复缺少如实表述，代码补全"})
        for c in ctx["citations"]:
            key = (c["doc"], c["section"])
            if key not in seen:
                seen.add(key)
                citations.append(c)

        cost = round(
            usage["prompt_tokens"] / 1000 * PRICE_IN_PER_1K
            + usage["completion_tokens"] / 1000 * PRICE_OUT_PER_1K,
            5,
        )
        return AgentResult(
            answer=answer,
            intent=label,
            intent_label=LABEL_CN.get(label, label),
            escalated=escalated,
            guard_hit=guard_hit,
            ticket=ticket,
            citations=citations[:5],
            trace=trace,
            violations=violations,
            steps=steps,
            usage=usage,
            cost=cost,
        )
