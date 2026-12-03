import json
import sqlite3
import time
from collections import Counter
from datetime import datetime

from backend.config import DB_PATH, ORDERS_SEED

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    user_id TEXT PRIMARY KEY,
    name TEXT,
    phone_masked TEXT,
    member_level TEXT,
    points INTEGER,
    coupons TEXT
);
CREATE TABLE IF NOT EXISTS orders (
    order_id TEXT PRIMARY KEY,
    user_id TEXT,
    product_name TEXT,
    category TEXT,
    status TEXT,
    amount_paid REAL,
    signed_at TEXT,
    warranty_until TEXT,
    created_at TEXT,
    payload TEXT
);
CREATE TABLE IF NOT EXISTS tickets (
    ticket_id TEXT PRIMARY KEY,
    created_at TEXT,
    user_id TEXT,
    order_id TEXT,
    type TEXT,
    level TEXT,
    category TEXT,
    issue TEXT,
    emotion TEXT,
    safety_flag INTEGER,
    sla TEXT,
    status TEXT,
    is_badcase INTEGER DEFAULT 0
);
CREATE TABLE IF NOT EXISTS messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id TEXT,
    role TEXT,
    content TEXT,
    meta TEXT,
    created_at TEXT
);
"""

SLA_BY_LEVEL = {
    "L1": "工作日 4 小时内",
    "L2": "12 小时内",
    "L3": "2 小时内",
    "L4": "30 分钟内",
}


def conn() -> sqlite3.Connection:
    c = sqlite3.connect(DB_PATH)
    c.row_factory = sqlite3.Row
    return c


def init_db(force_reseed: bool = False) -> None:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    with conn() as c:
        c.executescript(SCHEMA)
        if force_reseed:
            c.execute("DELETE FROM users")
            c.execute("DELETE FROM orders")
        n = c.execute("SELECT COUNT(*) FROM orders").fetchone()[0]
        if n == 0:
            _seed(c)


def _seed(c: sqlite3.Connection) -> None:
    data = json.loads(ORDERS_SEED.read_text(encoding="utf-8"))
    for u in data["users"]:
        c.execute(
            "INSERT INTO users VALUES (?,?,?,?,?,?)",
            (
                u["user_id"],
                u["name"],
                u["phone_masked"],
                u["member_level"],
                u["points"],
                json.dumps(u["coupons"], ensure_ascii=False),
            ),
        )
    for o in data["orders"]:
        c.execute(
            "INSERT INTO orders VALUES (?,?,?,?,?,?,?,?,?,?)",
            (
                o["order_id"],
                o["user_id"],
                o["product_name"],
                o.get("category"),
                o["status"],
                o.get("amount_paid"),
                o.get("signed_at"),
                o.get("warranty_until"),
                o.get("created_at"),
                json.dumps(o, ensure_ascii=False),
            ),
        )


def get_user(user_id: str) -> dict | None:
    with conn() as c:
        row = c.execute("SELECT * FROM users WHERE user_id=?", (user_id,)).fetchone()
    return _user_dict(row) if row else None


def list_users() -> list[dict]:
    with conn() as c:
        rows = c.execute("SELECT * FROM users ORDER BY user_id").fetchall()
    return [_user_dict(r) for r in rows]


def _user_dict(row) -> dict:
    d = dict(row)
    d["coupons"] = json.loads(d["coupons"])
    return d


def get_order(order_id: str) -> dict | None:
    with conn() as c:
        row = c.execute("SELECT * FROM orders WHERE order_id=?", (order_id,)).fetchone()
    return json.loads(row["payload"]) if row else None


def get_orders_by_user(user_id: str) -> list[dict]:
    with conn() as c:
        rows = c.execute(
            "SELECT payload FROM orders WHERE user_id=? ORDER BY created_at DESC",
            (user_id,),
        ).fetchall()
    return [json.loads(r["payload"]) for r in rows]


def order_brief(o: dict) -> dict:
    return {
        "order_id": o["order_id"],
        "product_name": o["product_name"],
        "sku": o.get("sku"),
        "status": o["status"],
        "amount_paid": o.get("amount_paid"),
        "created_at": o.get("created_at"),
        "signed_at": o.get("signed_at"),
        "warranty_until": o.get("warranty_until"),
        "is_presale": o.get("is_presale", False),
        "is_customized": o.get("is_customized", False),
    }


def create_ticket(
    user_id: str,
    issue: str,
    type_: str = "咨询升级",
    level: str = "L1",
    order_id: str | None = None,
    emotion: str = "平静",
    safety_flag: bool = False,
    category: str = "其他",
) -> dict:
    level = level if level in SLA_BY_LEVEL else "L1"
    ticket_id = "GD" + datetime.now().strftime("%Y%m%d%H%M%S") + str(int(time.time()) % 100).zfill(2)
    sla = SLA_BY_LEVEL[level]
    with conn() as c:
        c.execute(
            "INSERT INTO tickets (ticket_id, created_at, user_id, order_id, type, level,"
            " category, issue, emotion, safety_flag, sla, status) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                ticket_id,
                datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                user_id,
                order_id,
                type_,
                level,
                category,
                issue,
                emotion,
                1 if safety_flag else 0,
                sla,
                "待处理",
            ),
        )
    return {
        "ticket_id": ticket_id,
        "level": level,
        "sla": sla,
        "status": "待处理",
        "issue": issue,
        "order_id": order_id,
        "safety_flag": safety_flag,
    }


def list_tickets(limit: int = 50) -> list[dict]:
    with conn() as c:
        rows = c.execute(
            "SELECT * FROM tickets ORDER BY created_at DESC LIMIT ?", (limit,)
        ).fetchall()
    return [dict(r) for r in rows]


def get_ticket(ticket_id: str) -> dict | None:
    with conn() as c:
        row = c.execute("SELECT * FROM tickets WHERE ticket_id=?", (ticket_id,)).fetchone()
    return dict(row) if row else None


def mark_badcase(ticket_id: str, flag: int = 1) -> None:
    with conn() as c:
        c.execute("UPDATE tickets SET is_badcase=? WHERE ticket_id=?", (flag, ticket_id))


def save_message(session_id: str, role: str, content: str, meta: dict | None = None) -> None:
    with conn() as c:
        c.execute(
            "INSERT INTO messages (session_id, role, content, meta, created_at) VALUES (?,?,?,?,?)",
            (
                session_id,
                role,
                content,
                json.dumps(meta or {}, ensure_ascii=False),
                datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            ),
        )


def get_history(session_id: str, limit: int = 20) -> list[dict]:
    with conn() as c:
        rows = c.execute(
            "SELECT role, content FROM messages WHERE session_id=? AND role IN ('user','assistant')"
            " ORDER BY id DESC LIMIT ?",
            (session_id, limit),
        ).fetchall()
    return [{"role": r["role"], "content": r["content"]} for r in reversed(rows)]


def set_ticket_status(ticket_id: str, status: str) -> None:
    with conn() as c:
        c.execute("UPDATE tickets SET status=? WHERE ticket_id=?", (status, ticket_id))


def stats() -> dict:
    """指标看板数据源：全部由真实会话与工单记录聚合，不用假数据。"""
    with conn() as c:
        msgs = c.execute("SELECT session_id, role, meta FROM messages").fetchall()
        tickets = [dict(r) for r in c.execute("SELECT * FROM tickets").fetchall()]

    sessions: dict[str, dict] = {}
    for row in msgs:
        s = sessions.setdefault(
            row["session_id"],
            {"turns": 0, "escalated": False, "intent": None, "cost": 0.0, "in_tok": 0, "out_tok": 0, "violations": 0},
        )
        if row["role"] == "user":
            s["turns"] += 1
            continue
        m = json.loads(row["meta"] or "{}")
        if m.get("escalated") or m.get("ticket_id"):
            s["escalated"] = True
        s["intent"] = m.get("intent") or s["intent"]
        s["cost"] += m.get("cost") or 0
        s["violations"] += len(m.get("violations") or [])
        u = m.get("usage") or {}
        s["in_tok"] += u.get("prompt_tokens", 0)
        s["out_tok"] += u.get("completion_tokens", 0)

    total = len(sessions)
    escalated = sum(1 for s in sessions.values() if s["escalated"])
    solved = total - escalated
    intents = Counter(s["intent"] for s in sessions.values() if s["intent"])
    cost = sum(s["cost"] for s in sessions.values())

    return {
        "sessions": total,
        "messages": len(msgs),
        "self_solved": solved,
        "escalated": escalated,
        "self_solve_rate": round(solved / total, 4) if total else 0.0,
        "escalation_rate": round(escalated / total, 4) if total else 0.0,
        "avg_turns": round(sum(s["turns"] for s in sessions.values()) / total, 2) if total else 0.0,
        "total_cost": round(cost, 4),
        "avg_cost_per_session": round(cost / total, 5) if total else 0.0,
        "prompt_tokens": sum(s["in_tok"] for s in sessions.values()),
        "completion_tokens": sum(s["out_tok"] for s in sessions.values()),
        "compliance_violations": sum(s["violations"] for s in sessions.values()),
        "intent_distribution": dict(intents.most_common()),
        "tickets": {
            "total": len(tickets),
            "by_level": dict(Counter(t["level"] for t in tickets).most_common()),
            "by_category": dict(Counter(t["category"] for t in tickets).most_common()),
            "safety": sum(1 for t in tickets if t["safety_flag"]),
            "badcase": sum(1 for t in tickets if t["is_badcase"]),
            "open": sum(1 for t in tickets if t["status"] in ("待处理", "处理中")),
        },
    }
