import base64
import json
import os
import re
import secrets
import uuid
from collections import Counter
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from backend import store
from backend.agent.loop import Agent
from backend.config import HISTORY_LIMIT, KB_DIR, require_api_key
from backend.rag.ingest import build_index
from backend.rag.retriever import HybridRetriever

FRONTEND_DIST = Path(__file__).resolve().parent.parent / "frontend" / "dist"
SAFE_FILENAME = re.compile(r"^[\w\u4e00-\u9fa5.\-]+\.md$")


@asynccontextmanager
async def lifespan(app: FastAPI):
    require_api_key()
    store.init_db()
    try:
        retriever = HybridRetriever()
    except Exception as e:
        raise SystemExit(f"知识库索引未就绪，请先运行 ingest.py。（{type(e).__name__}: {e}）")
    app.state.retriever = retriever
    app.state.agent = Agent(retriever)
    yield


app = FastAPI(title="星澜售后 AI 客服智能体", version="1.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

DEMO_PASSWORD = os.getenv("DEMO_PASSWORD", "")


@app.middleware("http")
async def demo_auth(request: Request, call_next):
    if DEMO_PASSWORD:
        header = request.headers.get("Authorization", "")
        ok = False
        if header.startswith("Basic "):
            try:
                _, _, pwd = base64.b64decode(header[6:]).decode().partition(":")
                ok = secrets.compare_digest(pwd, DEMO_PASSWORD)
            except Exception:
                ok = False
        if not ok:
            return JSONResponse(
                {"detail": "需要演示密码"},
                status_code=401,
                headers={"WWW-Authenticate": 'Basic realm="cs-agent-demo"'},
            )
    return await call_next(request)


class ChatIn(BaseModel):
    user_id: str
    message: str = Field(min_length=1, max_length=500)
    session_id: str | None = None


class TicketStatusIn(BaseModel):
    status: str


class BadcaseIn(BaseModel):
    flag: int = 1


class KbDocIn(BaseModel):
    filename: str
    content: str = Field(min_length=20)


def _reload_retriever() -> None:
    app.state.retriever = HybridRetriever()
    app.state.agent = Agent(app.state.retriever)


@app.get("/api/health")
def health():
    return {"status": "ok", "kb_chunks": len(app.state.retriever)}


@app.get("/api/users")
def users():
    return [
        {**u, "order_count": len(store.get_orders_by_user(u["user_id"]))}
        for u in store.list_users()
    ]


@app.get("/api/orders")
def orders(user_id: str):
    return [store.order_brief(o) for o in store.get_orders_by_user(user_id)]


@app.post("/api/chat")
def chat(body: ChatIn):
    user = store.get_user(body.user_id)
    if user is None:
        raise HTTPException(404, "用户不存在")
    session_id = body.session_id or uuid.uuid4().hex[:12]
    history = store.get_history(session_id, HISTORY_LIMIT * 2)

    r = app.state.agent.run(body.message, user, history)

    store.save_message(session_id, "user", body.message)
    store.save_message(
        session_id,
        "assistant",
        r.answer,
        {
            "intent": r.intent,
            "escalated": r.escalated,
            "ticket_id": r.ticket["ticket_id"] if r.ticket else None,
            "steps": r.steps,
            "cost": r.cost,
            "usage": r.usage,
            "violations": r.violations,
            "guard": r.guard_hit["label"] if r.guard_hit else None,
        },
    )
    return {
        "session_id": session_id,
        "answer": r.answer,
        "intent": r.intent,
        "intent_label": r.intent_label,
        "escalated": r.escalated,
        "ticket": r.ticket,
        "citations": r.citations[:3],
        "trace": r.trace,
        "steps": r.steps,
        "usage": r.usage,
        "cost": r.cost,
        "violations": r.violations,
    }


@app.get("/api/tickets")
def tickets(limit: int = 50):
    return store.list_tickets(limit)


@app.post("/api/tickets/{ticket_id}/status")
def ticket_status(ticket_id: str, body: TicketStatusIn):
    if store.get_ticket(ticket_id) is None:
        raise HTTPException(404, "工单不存在")
    if body.status not in ("待处理", "处理中", "已解决", "已关闭"):
        raise HTTPException(400, "非法状态")
    store.set_ticket_status(ticket_id, body.status)
    return store.get_ticket(ticket_id)


@app.post("/api/tickets/{ticket_id}/badcase")
def ticket_badcase(ticket_id: str, body: BadcaseIn):
    if store.get_ticket(ticket_id) is None:
        raise HTTPException(404, "工单不存在")
    store.mark_badcase(ticket_id, 1 if body.flag else 0)
    return store.get_ticket(ticket_id)


@app.get("/api/kb")
def kb_docs():
    metas = app.state.retriever.metas
    counts = Counter(m["doc"] for m in metas)
    internal_chunks = Counter(m["doc"] for m in metas if m.get("internal"))
    doc_internal = {m["doc"]: m.get("doc_internal", 0) for m in metas}
    docs = [
        {
            "filename": f.name,
            "chunks": counts.get(f.stem, 0),
            "internal_chunks": internal_chunks.get(f.stem, 0),
            "doc_internal": doc_internal.get(f.stem, 0),
            "chars": len(f.read_text(encoding="utf-8")),
            "indexed": counts.get(f.stem, 0) > 0,
        }
        for f in sorted(KB_DIR.glob("*.md"))
    ]
    return {
        "total_chunks": len(app.state.retriever),
        "internal_chunks": sum(internal_chunks.values()),
        "docs": docs,
    }


def _safe_path(filename: str) -> Path:
    if not SAFE_FILENAME.match(filename) or ".." in filename:
        raise HTTPException(400, "文件名非法，只允许中英文、数字、下划线、点、连字符，且以 .md 结尾")
    return KB_DIR / filename


@app.post("/api/kb/reindex")
def kb_reindex():
    stats = build_index(verbose=False)
    _reload_retriever()
    return {"reindexed": True, **stats}


@app.post("/api/kb/doc")
def kb_put_doc(body: KbDocIn):
    path = _safe_path(body.filename)
    path.write_text(body.content, encoding="utf-8")
    stats = build_index(verbose=False)
    _reload_retriever()
    return {"saved": path.name, **stats}


@app.delete("/api/kb/doc/{filename}")
def kb_delete_doc(filename: str):
    path = _safe_path(filename)
    if not path.exists():
        raise HTTPException(404, "文档不存在")
    path.unlink()
    stats = build_index(verbose=False)
    _reload_retriever()
    return {"deleted": filename, **stats}


@app.get("/api/stats")
def stats():
    return store.stats()


if FRONTEND_DIST.exists():
    app.mount("/assets", StaticFiles(directory=FRONTEND_DIST / "assets"), name="assets")

    @app.get("/{full_path:path}")
    def spa(full_path: str):
        candidate = FRONTEND_DIST / full_path
        if full_path and candidate.is_file():
            return FileResponse(candidate)
        return FileResponse(FRONTEND_DIST / "index.html")
