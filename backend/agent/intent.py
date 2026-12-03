import re

from backend import llm
from backend.agent.prompts import INTENT_PROMPT
from backend.config import CHAT_MODEL, INTENT_MODEL

VALID = {"logistics", "aftersale", "policy", "complaint", "chitchat", "out_of_scope"}
DEFAULT = "policy"

LABEL_CN = {
    "logistics": "物流查询",
    "aftersale": "售后办理",
    "policy": "政策咨询",
    "complaint": "投诉与情绪",
    "chitchat": "寒暄闲聊",
    "out_of_scope": "超出服务范围",
}


_broken_model: str | None = None


def classify(message: str, history: list[dict] | None = None) -> tuple[str, str]:
    """返回 (意图标签, 降级说明)。降级说明非空表示分类链路出了问题，必须留痕，不得静默。"""
    global _broken_model
    tail = [m for m in (history or []) if m["role"] in ("user", "assistant")][-4:]
    history_text = "\n".join(f"{m['role']}: {m['content'][:60]}" for m in tail) or "（无）"
    prompt = INTENT_PROMPT.format(history=history_text, message=message)
    messages = [{"role": "user", "content": prompt}]

    # 轻量模型不可用时熔断，后续直接用主模型，避免每轮都白等重试
    candidates = [CHAT_MODEL] if _broken_model else [INTENT_MODEL, CHAT_MODEL]
    if len(set(candidates)) == 1:
        candidates = [CHAT_MODEL]

    errors = []
    for model in candidates:
        try:
            resp = llm.chat(messages, model=model, temperature=0.0)
            text = (resp.choices[0].message.content or "").strip().lower()
        except Exception as e:
            errors.append(f"{model}: {type(e).__name__}")
            if model == INTENT_MODEL:
                _broken_model = model
            continue
        m = re.search(r"[a-z_]{4,}", text)
        label = m.group(0) if m else ""
        if label in VALID:
            note = "" if model == INTENT_MODEL else f"意图模型 {INTENT_MODEL} 不可用，已回退 {model}"
            return label, note
        errors.append(f"{model}: 输出无法解析({text[:20]})")

    return DEFAULT, f"意图分类失败（{'; '.join(errors)}），已降级为默认标签 {DEFAULT}"
