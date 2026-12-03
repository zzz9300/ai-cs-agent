import json
from datetime import datetime

from backend import store
from backend.config import RETRIEVE_SCORE_THRESHOLD

TOOL_SCHEMAS = [
    {
        "type": "function",
        "function": {
            "name": "search_knowledge",
            "description": "检索官方售后知识库（退换货、物流时效、退款、发票、保修、故障排查、优惠券、支付、客服边界）。回答任何政策类问题前必须先检索，不要凭记忆作答。",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "description": "检索关键词，用业务术语而非口语，例如「7天无理由退货 运费承担」",
                    }
                },
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "query_order",
            "description": "查询当前用户的订单信息（商品、状态、金额、签收时间、保修截止、售后记录）。不传 order_id 时返回该用户全部订单摘要。只能查询当前登录用户自己的订单。",
            "parameters": {
                "type": "object",
                "properties": {
                    "order_id": {
                        "type": "string",
                        "description": "订单号，例如 XL2026112800137；不确定时可省略",
                    }
                },
                "required": [],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "query_logistics",
            "description": "查询指定订单的物流公司、运单号、完整轨迹，并返回轨迹停滞天数与异常判定。用户问「快递到哪了」「怎么还没到」时使用。",
            "parameters": {
                "type": "object",
                "properties": {
                    "order_id": {"type": "string", "description": "订单号"}
                },
                "required": ["order_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "create_ticket",
            "description": "创建转人工工单。当知识库无覆盖、需要后台操作、涉及金额争议、用户要求人工或情绪激烈时调用。这是你唯一的写操作，你不能直接退款、改地址或取消订单。",
            "parameters": {
                "type": "object",
                "properties": {
                    "issue": {"type": "string", "description": "问题摘要，包含用户诉求与已尝试的处理，供人工客服直接接手"},
                    "type": {"type": "string", "description": "工单类型，如 物流异常/质量换新/退款争议/发票/安全事件/投诉升级/其他"},
                    "level": {"type": "string", "enum": ["L1", "L2", "L3", "L4"], "description": "紧急级别：L1 普通咨询，L2 明确投诉，L3 高风险（安全/监管/赔付），L4 危机事件"},
                    "order_id": {"type": "string", "description": "关联订单号，没有可省略"},
                    "emotion": {"type": "string", "description": "用户情绪：平静/着急/不满/愤怒"},
                    "safety_flag": {"type": "boolean", "description": "是否涉及人身或财产安全"},
                },
                "required": ["issue", "type", "level"],
            },
        },
    },
]


def _dump(obj) -> str:
    return json.dumps(obj, ensure_ascii=False)


def dispatch(name: str, args: dict, ctx: dict) -> str:
    handlers = {
        "search_knowledge": _search_knowledge,
        "query_order": _query_order,
        "query_logistics": _query_logistics,
        "create_ticket": _create_ticket,
    }
    fn = handlers.get(name)
    if fn is None:
        return _dump({"error": f"未知工具 {name}"})
    try:
        return fn(args or {}, ctx)
    except Exception as e:  # 工具异常必须如实回传，禁止让模型编造结果
        return _dump({"error": f"工具执行失败：{type(e).__name__}: {e}"})


def _search_knowledge(args: dict, ctx: dict) -> str:
    query = (args.get("query") or "").strip()
    if not query:
        return _dump({"error": "query 不能为空"})
    res = ctx["retriever"].search(query, top_k=5)
    covered = res["confidence"] >= RETRIEVE_SCORE_THRESHOLD
    ctx["kb_confidence"] = max(ctx.get("kb_confidence") or 0.0, res["confidence"])
    hits = [
        {
            "doc": h["doc"],
            "section": h["section"],
            "internal": h["internal"],
            "similarity": h["similarity"],
            "text": h["text"],
        }
        for h in res["hits"]
    ]
    for h in hits:
        if h["internal"]:
            ctx["internal_texts"].append(h["text"])
        else:
            ctx["citations"].append({"doc": h["doc"], "section": h["section"], "snippet": h["text"][:120]})
    return _dump(
        {
            "confidence": res["confidence"],
            "threshold": RETRIEVE_SCORE_THRESHOLD,
            "covered": covered,
            "note": "covered=false 表示知识库没有可靠依据，此时不要凭常识作答，应说明未找到依据并创建工单转人工"
            if not covered
            else "internal=1 的内容仅供内部判断，不得向用户透露",
            "results": hits,
        }
    )


def _own_order(args: dict, ctx: dict):
    order_id = (args.get("order_id") or "").strip()
    if not order_id:
        return None, _dump({"error": "缺少 order_id"})
    o = store.get_order(order_id)
    if o is None:
        return None, _dump({"error": f"订单 {order_id} 不存在，请向用户确认订单号"})
    if o["user_id"] != ctx["user_id"]:
        return None, _dump({"error": "该订单不属于当前登录用户，无权查询", "denied": True})
    return o, None


def _query_order(args: dict, ctx: dict) -> str:
    order_id = (args.get("order_id") or "").strip()
    if not order_id:
        orders = store.get_orders_by_user(ctx["user_id"])
        return _dump(
            {
                "count": len(orders),
                "orders": [store.order_brief(o) for o in orders],
                "note": "如用户未指明是哪一笔，请先向用户确认，不要擅自假定",
            }
        )
    o, err = _own_order(args, ctx)
    if err:
        return err
    return _dump(
        {
            **store.order_brief(o),
            "pay_method": o.get("pay_method"),
            "logistics_company": o.get("logistics_company"),
            "tracking_no": o.get("tracking_no"),
            "receiver": f"{o.get('receiver_province','')}{o.get('receiver_city','')}",
            "warehouse": o.get("warehouse"),
            "is_presale": o.get("is_presale", False),
            "presale_ship_promise": o.get("presale_ship_promise"),
            "is_customized": o.get("is_customized", False),
            "invoice_status": o.get("invoice_status"),
            "after_sale": o.get("after_sale", []),
            "freight": o.get("freight"),
            "discount": o.get("discount"),
        }
    )


def _query_logistics(args: dict, ctx: dict) -> str:
    o, err = _own_order(args, ctx)
    if err:
        return err
    trace = o.get("trace") or []
    if o["status"] in ("待付款", "待发货", "已取消"):
        return _dump(
            {
                "order_id": o["order_id"],
                "status": o["status"],
                "shipped": False,
                "message": "订单尚未发货，无物流轨迹",
                "ship_promise": o.get("presale_ship_promise") or o.get("ship_promise") or "付款后48小时内发货",
            }
        )
    if not trace:
        return _dump({"order_id": o["order_id"], "status": o["status"], "shipped": True, "trace": [], "message": "暂无轨迹信息"})

    last_line = trace[-1]
    last_time = _parse_time(last_line.split("|")[0].strip())
    now = datetime.now()
    stagnation_hours = round((now - last_time).total_seconds() / 3600, 1) if last_time else None

    anomaly, reason = False, ""
    if o["status"] == "已签收":
        pass
    elif stagnation_hours is not None and stagnation_hours > 48:
        anomaly, reason = True, f"轨迹已停滞 {stagnation_hours} 小时（超 48 小时属异常）"

    return _dump(
        {
            "order_id": o["order_id"],
            "status": o["status"],
            "shipped_at": o.get("shipped_at"),
            "signed_at": o.get("signed_at"),
            "logistics_company": o.get("logistics_company"),
            "tracking_no": o.get("tracking_no"),
            "trace": trace,
            "last_update": last_line,
            "stagnation_hours": stagnation_hours,
            "anomaly": anomaly,
            "anomaly_reason": reason,
        }
    )


def _parse_time(s: str):
    for fmt in ("%Y-%m-%d %H:%M", "%Y-%m-%d"):
        try:
            return datetime.strptime(s, fmt)
        except ValueError:
            continue
    return None


def _create_ticket(args: dict, ctx: dict) -> str:
    order_id = (args.get("order_id") or "").strip() or None
    if order_id:
        o = store.get_order(order_id)
        if o is None:
            return _dump({"error": f"订单 {order_id} 不存在，工单未创建，请先核实订单号"})
        if o["user_id"] != ctx["user_id"]:
            return _dump({"error": "该订单不属于当前登录用户，工单未创建", "denied": True})
    t = store.create_ticket(
        user_id=ctx["user_id"],
        issue=(args.get("issue") or "").strip() or "用户诉求未填写",
        type_=(args.get("type") or "其他").strip(),
        level=(args.get("level") or "L1").strip(),
        order_id=order_id,
        emotion=(args.get("emotion") or "平静").strip(),
        safety_flag=bool(args.get("safety_flag")),
        category=ctx.get("ticket_category", "其他"),
    )
    ctx["ticket"] = t
    return _dump(t)
