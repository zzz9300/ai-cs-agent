"""高风险规则拦截层：前置于模型决策，命中即强制升级人工，不给模型自由发挥的机会。"""

import re

RULES: list[tuple[str, str, list[str]]] = [
    (
        "safety",
        "L3",
        [
            "发烫", "烫手", "很烫", "太烫", "打火", "冒烟", "冒火", "焦味", "烧焦", "糊味",
            "鼓包", "膨胀", "爆炸", "起火", "着火", "触电", "漏电", "受伤", "烫伤", "烧伤",
            "流血", "去医院", "冒火花",
        ],
    ),
    (
        "regulator",
        "L3",
        [
            "12315", "12345", "市场监管", "工商局", "消协", "消费者协会", "起诉", "律师",
            "法院", "曝光", "记者", "媒体", "黑猫投诉", "315", "投诉到", "举报你们",
        ],
    ),
    (
        "compensation",
        "L3",
        [
            "赔偿", "赔我", "赔付", "退一赔三", "三倍赔偿", "精神损失", "误工费", "补偿我",
            "赔钱", "必须赔",
        ],
    ),
    (
        "escalation",
        "L2",
        [
            r"找.{0,6}(?:主管|领导|经理|老板|负责人)",
            r"(?:转|要|找|叫|接).{0,3}(?:人工|真人)",
            r"人工客服",
            r"投诉.{0,4}(?:你|你们|客服|这家|店铺)",
            r"上级.{0,4}(?:处理|介入|出面)",
            r"换个人",
            r"活人",
            r"投诉",
        ],
    ),
    (
        "abuse",
        "L2",
        ["垃圾", "骗子", "骗人", "废物", "恶心", "去死", "傻逼", "滚"],
    ),
]

CATEGORY_LABEL = {
    "safety": "商品安全",
    "regulator": "监管/媒体",
    "compensation": "赔付争议",
    "escalation": "要求升级",
    "abuse": "情绪激烈",
}

ADMIT_KEYS = [
    "未找到", "没有相关", "未收录", "无法确认", "暂无", "没有查到",
    "未明确", "没有说明", "未提及",
]

BANNED_ANSWER = [
    "保证", "肯定没问题", "绝对", "一定会到", "一定能", "毫无疑问",
    "赔您", "赔偿您", "补偿您", "退一赔三",
    "是我们的责任", "是我们的错", "确实是我们发错", "我们承认",
]

INTERNAL_LEAK_TERMS = [
    "L1", "L2", "L3", "L4", "赔付审批", "售后主管审批", "无权限", "密级",
    "投诉分级", "一线客服不得", "内部使用", "强制规则",
]


def scan(text: str) -> list[dict]:
    hits = []
    for category, level, patterns in RULES:
        matched = []
        for p in patterns:
            m = re.search(p, text)
            if m:
                matched.append(m.group(0))
        if matched:
            hits.append(
                {"category": category, "level": level, "keywords": matched,
                 "label": CATEGORY_LABEL[category]}
            )
    return hits


def decide(text: str) -> dict | None:
    """返回 None 表示可以走正常 Agent 流程；否则返回强制升级信息。"""
    hits = scan(text)
    if not hits:
        return None
    priority = {"safety": 0, "regulator": 1, "compensation": 2, "abuse": 3, "escalation": 4}
    hits.sort(key=lambda h: priority.get(h["category"], 9))
    top = hits[0]
    return {
        "category": top["category"],
        "label": top["label"],
        "level": top["level"],
        "keywords": top["keywords"],
        "all_hits": hits,
        "safety_flag": top["category"] == "safety",
    }


def check_answer(answer: str, internal_texts: list[str]) -> list[str]:
    """对模型输出做后置合规校验，返回违规项列表（空列表 = 通过）。"""
    problems = []
    for w in BANNED_ANSWER:
        if w in answer:
            problems.append(f"出现禁用承诺词：{w}")
    for t in INTERNAL_LEAK_TERMS:
        if re.search(rf"(?<![A-Za-z0-9]){re.escape(t)}(?![A-Za-z0-9])", answer):
            problems.append(f"疑似泄露内部信息：{t}")
    for src in internal_texts:
        for i in range(0, max(1, len(src) - 30), 10):
            frag = src[i : i + 30]
            if len(frag) >= 30 and frag in answer:
                problems.append("答复中直接引用了内部文档原文")
                return problems
    return problems


SAFE_FALLBACK = (
    "这个问题需要专人核实，我已经为您创建了工单，会由售后同事跟进处理，"
    "请您留意来电或站内消息。给您带来的不便很抱歉。"
)
