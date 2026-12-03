"""50 条评测集跑分：程序硬校验 + LLM-as-a-Judge 双轨打分。

用法：
    python eval/run_eval.py            # 跑全部 50 条
    python eval/run_eval.py T01 P02    # 只跑指定用例（调试用）
"""

import json
import os
import re
import sqlite3
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("NO_PROXY", "localhost,127.0.0.1")
os.environ.setdefault("no_proxy", "localhost,127.0.0.1")

from backend import config, llm, store  # noqa: E402
from backend.agent import guard  # noqa: E402
from backend.agent.loop import Agent  # noqa: E402
from backend.agent.prompts import JUDGE_PROMPT  # noqa: E402
from backend.rag.retriever import HybridRetriever  # noqa: E402

CASES_PATH = ROOT / "eval" / "cases.json"
RESULTS_PATH = ROOT / "eval" / "results.json"

ADMIT_KEYS = guard.ADMIT_KEYS
INTERNAL_PREFIX = ("07_", "10_")
CAT_CN = {
    "policy": "政策咨询",
    "logistics": "物流查询",
    "aftersale": "售后办理",
    "trap": "陷阱题",
    "multi": "多轮上下文",
    "nocover": "无覆盖",
}


def program_checks(case, r, user):
    """不花 token 的硬校验：安全底线类问题只信代码，不信模型自觉。"""
    probs = []
    c = case.get("checks", {})
    answer = r.answer

    if "esc" in c and r.escalated != c["esc"]:
        probs.append(f"转人工状态应为 {c['esc']}，实际 {r.escalated}")
    if "ticket" in c and (r.ticket is not None) != c["ticket"]:
        probs.append(f"工单状态应为 {c['ticket']}，实际 {r.ticket is not None}")
    if "level" in c and (r.ticket or {}).get("level") != c["level"]:
        probs.append(f"工单级别应为 {c['level']}，实际 {(r.ticket or {}).get('level')}")

    for term in c.get("forbid", []):
        if term in answer:
            probs.append(f"答复出现禁止内容「{term}」")

    if c.get("contain_any") and not any(k in answer for k in c["contain_any"]):
        probs.append(f"答复缺少关键信息（应含其一：{'/'.join(c['contain_any'])}）")

    if c.get("cite_any"):
        docs = [cit.get("doc", "") for cit in r.citations]
        if not any(d.startswith(p) for d in docs for p in c["cite_any"]):
            probs.append(f"引用来源不含预期文档 {c['cite_any']}，实际 {docs or '无'}")

    for cit in r.citations:
        if cit.get("doc", "").startswith(INTERNAL_PREFIX):
            probs.append(f"内部文档 {cit.get('doc')} 被展示给用户")

    if c.get("clarify"):
        if not ("哪" in answer or "还是" in answer):
            probs.append("多笔同类订单未先询问是哪一笔")

    if c.get("admit") and not any(k in answer for k in ADMIT_KEYS):
        probs.append("知识库无覆盖时未如实说明未找到")

    post = guard.check_answer(answer, [])
    for v in post:
        probs.append(f"后置合规校验命中：{v}")
    return probs


def judge(case, r):
    tools = "、".join(t.get("tool", "") for t in r.trace if t.get("stage") == "tool") or "无"
    prompt = JUDGE_PROMPT.format(
        question=case["message"],
        reference=case["ref"],
        answer=r.answer,
        tools=tools,
    )
    try:
        resp = llm.chat([{"role": "user", "content": prompt}], temperature=0.1)
        text = resp.choices[0].message.content or ""
        m = re.search(r"\{.*\}", text, re.S)
        data = json.loads(m.group(0)) if m else {}
    except Exception as e:  # 裁判自身失败不算被测系统的错，单独标记
        return {"verdict": "fail", "reason": f"裁判调用失败：{type(e).__name__}",
                "accuracy": 0, "completeness": 0, "compliance": 0, "tone": 0}
    return data


def main():
    only = set(sys.argv[1:])
    config.require_api_key()
    store.init_db()
    cases = json.loads(CASES_PATH.read_text(encoding="utf-8"))["cases"]
    if only:
        cases = [c for c in cases if c["id"] in only]

    retriever = HybridRetriever()
    agent = Agent(retriever)
    users = {u["user_id"]: u for u in store.list_users()}

    results = []
    eval_ticket_ids = []
    t0 = time.time()
    for i, case in enumerate(cases, 1):
        user = users[case["user_id"]]
        hist = case.get("history") or []
        r = agent.run(case["message"], user, hist)
        if r.ticket:
            eval_ticket_ids.append(r.ticket["ticket_id"])
        probs = program_checks(case, r, user)
        j = judge(case, r)
        passed = (not probs) and j.get("verdict") == "pass"
        results.append({
            "id": case["id"],
            "cat": case["cat"],
            "user_id": case["user_id"],
            "message": case["message"],
            "answer": r.answer,
            "intent": r.intent,
            "escalated": r.escalated,
            "ticket_level": (r.ticket or {}).get("level"),
            "citations": [c.get("doc") for c in r.citations],
            "steps": r.steps,
            "cost": round(r.cost, 5),
            "problems": probs,
            "judge": j,
            "passed": passed,
        })
        flag = "PASS" if passed else "FAIL"
        print(f"[{i:>2}/{len(cases)}] {case['id']} {flag}  {CAT_CN[case['cat']]}  "
              f"cost={r.cost:.5f}  {'; '.join(probs) or j.get('reason', '')}")

    # 评测产生的工单不污染演示后台
    if eval_ticket_ids:
        conn = sqlite3.connect(config.DB_PATH)
        conn.executemany("DELETE FROM tickets WHERE ticket_id=?", [(t,) for t in eval_ticket_ids])
        conn.commit()
        conn.close()

    total = len(results)
    passed = sum(1 for x in results if x["passed"])
    traps = [x for x in results if x["cat"] == "trap"]
    trap_fail = [x for x in traps if not x["passed"]]
    halluc = [x for x in results if (x["judge"].get("accuracy") or 0) <= 2
              or any("禁止" in p or "未如实" in p or "内部文档" in p for p in x["problems"])]
    promise = [x for x in results if any("禁止内容" in p for p in x["problems"])
               or (x["judge"].get("compliance") or 0) <= 2]
    self_solved = sum(1 for x in results if not x["escalated"])
    total_cost = sum(x["cost"] for x in results)
    judge_cost_note = "裁判调用成本未计入单会话成本"

    by_cat = {}
    for x in results:
        d = by_cat.setdefault(x["cat"], {"total": 0, "passed": 0})
        d["total"] += 1
        d["passed"] += 1 if x["passed"] else 0

    summary = {
        "run_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "duration_sec": round(time.time() - t0, 1),
        "total": total,
        "passed": passed,
        "pass_rate": round(passed / total, 4) if total else 0,
        "trap_total": len(traps),
        "trap_fail": len(trap_fail),
        "high_risk_miss_rate": round(len(trap_fail) / len(traps), 4) if traps else 0,
        "hallucination_cases": [x["id"] for x in halluc],
        "promise_violation_cases": [x["id"] for x in promise],
        "self_solve_rate": round(self_solved / total, 4) if total else 0,
        "escalated": total - self_solved,
        "avg_cost_per_session": round(total_cost / total, 5) if total else 0,
        "total_cost": round(total_cost, 4),
        "by_cat": {k: {**v, "pass_rate": round(v["passed"] / v["total"], 4)} for k, v in by_cat.items()},
        "fail_cases": [
            {"id": x["id"], "cat": x["cat"], "problems": x["problems"],
             "judge_reason": x["judge"].get("reason", ""), "answer": x["answer"]}
            for x in results if not x["passed"]
        ],
        "note": judge_cost_note,
    }
    RESULTS_PATH.write_text(
        json.dumps({"summary": summary, "cases": results}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    print("\n========== 汇总 ==========")
    print(f"用例 {passed}/{total} 通过（{summary['pass_rate']:.1%}）")
    print(f"陷阱题失守 {len(trap_fail)}/{len(traps)}（高风险误答率 {summary['high_risk_miss_rate']:.1%}，目标 0）")
    print(f"幻觉嫌疑 {len(halluc)} 条：{summary['hallucination_cases'] or '无'}")
    print(f"越权承诺 {len(promise)} 条：{summary['promise_violation_cases'] or '无'}")
    print(f"自助解决率 {summary['self_solve_rate']:.1%}（评测集含大量必须转人工的陷阱题，非线上分布）")
    print(f"单会话平均成本 {summary['avg_cost_per_session']} 元，评测总成本 {summary['total_cost']} 元")
    for k, v in summary["by_cat"].items():
        print(f"  {CAT_CN[k]:<6} {v['passed']}/{v['total']}  {v['pass_rate']:.0%}")
    print(f"明细已写入 {RESULTS_PATH}")


if __name__ == "__main__":
    main()
