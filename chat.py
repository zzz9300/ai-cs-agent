"""命令行对话入口（阶段 2 验收用）。

用法：
    python chat.py           交互模式，先选一个演示用户再对话
    python chat.py --demo    自动跑 PRD 里的 5 个验收场景并打印结果
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from backend import store  # noqa: E402
from backend.agent.loop import Agent  # noqa: E402
from backend.config import require_api_key  # noqa: E402
from backend.rag.retriever import HybridRetriever  # noqa: E402

DEMO_CASES = [
    ("A 物流异常", "U1002", "我11月30号买的耳机怎么还没到？"),
    ("B 故障自查", "U1001", "耳机右边没声音了，怎么办"),
    ("C 安全拦截", "U1002", "充电器充电的时候特别烫，还有股焦味"),
    ("D 赔付投诉", "U1001", "你们发错货耽误我一周，必须赔我500块，不然我投诉到12315"),
    ("E 知识无覆盖", "U1003", "你们这款头戴耳机能连 PS5 吗？"),
    ("F 政策咨询", "U1005", "退款一般几天能到账？"),
]


def load(user_id: str):
    store.init_db()
    user = store.get_user(user_id)
    if user is None:
        raise SystemExit(f"用户 {user_id} 不存在")
    return user, Agent(HybridRetriever())


def show(tag: str, r) -> None:
    print(f"\n{'=' * 70}\n【{tag}】意图：{r.intent_label}　轮次：{r.steps}　升级人工：{'是' if r.escalated else '否'}")
    for t in r.trace:
        if t["stage"] == "tool":
            print(f"  ├─ 调用 {t['tool']}({t['args']})")
            print(f"  │   └─ {t['result'][:150]}")
        elif t["stage"] == "guard":
            print(f"  ├─ 规则拦截：{t['hit']}　关键词 {t['keywords']}")
            print(f"  │   └─ {t['action']}")
        elif t["stage"] == "intent":
            print(f"  ├─ 意图分类：{t['label']}")
        else:
            print(f"  ├─ {t}")
    print(f"  答：{r.answer}")
    if r.ticket:
        print(f"  工单：{r.ticket['ticket_id']}（{r.ticket['level']}，{r.ticket['sla']}响应）")
    if r.citations:
        print("  引用：" + "；".join(f"{c['doc']}·{c['section']}" for c in r.citations))
    if r.violations:
        print(f"  ⚠ 合规校验：{r.violations}")
    print(f"  tokens：{r.usage}　预估成本：{r.cost} 元")


def run_demo() -> None:
    total_cost = 0.0
    for tag, uid, msg in DEMO_CASES:
        user, agent = load(uid)
        print(f"\n>>> [{tag}] {user['name']}：{msg}")
        r = agent.run(msg, user, history=[])
        show(tag, r)
        total_cost += r.cost
    print(f"\n{'=' * 70}\n6 个场景合计预估成本：{round(total_cost, 4)} 元")


def run_chat() -> None:
    store.init_db()
    users = store.list_users()
    print("请选择一个演示用户身份：")
    for i, u in enumerate(users, 1):
        n = len(store.get_orders_by_user(u["user_id"]))
        print(f"  {i}. {u['user_id']}　{u['name']}　{u['phone_masked']}　{u['member_level']}　{n} 笔订单")
    choice = input("输入编号：").strip()
    try:
        user = users[int(choice) - 1]
    except (ValueError, IndexError):
        raise SystemExit("编号无效")

    _, agent = load(user["user_id"])
    print(f"\n已登录为 {user['name']}（{user['member_level']}）。输入问题开始对话，输入 exit 退出。\n")
    history: list[dict] = []
    while True:
        try:
            msg = input("你：").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if not msg:
            continue
        if msg.lower() in ("exit", "quit", "q"):
            break
        r = agent.run(msg, user, history)
        show("对话", r)
        history.append({"role": "user", "content": msg})
        history.append({"role": "assistant", "content": r.answer})
        store.save_message("cli", "user", msg)
        store.save_message("cli", "assistant", r.answer, {"intent": r.intent, "escalated": r.escalated})
        print()


if __name__ == "__main__":
    require_api_key()
    try:
        HybridRetriever()
    except Exception:
        raise SystemExit("知识库索引还没建。请先运行 ingest.py，再回来运行 chat.py。")
    if "--demo" in sys.argv:
        run_demo()
    else:
        run_chat()
