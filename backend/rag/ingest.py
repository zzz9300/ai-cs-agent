import pickle

import chromadb
import jieba
from rank_bm25 import BM25Okapi

from backend import llm
from backend.config import BM25_PATH, CHROMA_DIR, KB_DIR
from backend.rag.chunking import chunk_markdown

COLLECTION = "kb_docs"
BATCH = 50


def collect_chunks() -> list[dict]:
    chunks: list[dict] = []
    for f in sorted(KB_DIR.glob("*.md")):
        text = f.read_text(encoding="utf-8")
        doc_internal = "内部使用" in text
        for c in chunk_markdown(text, f.stem):
            # 整篇内部文档，或对外文档里的「内部提示」小节，都不得作为引用来源展示给用户
            c["internal"] = 1 if (doc_internal or "内部提示" in c["section"]) else 0
            c["doc_internal"] = 1 if doc_internal else 0
            chunks.append(c)
    return chunks


def build_index(verbose: bool = True) -> dict:
    chunks = collect_chunks()
    if not chunks:
        raise SystemExit(f"{KB_DIR} 下没有找到任何 .md 文档")

    texts = [c["text"] for c in chunks]
    if verbose:
        print(f"[1/3] 切分完成：{len(chunks)} 个文本块，开始调用向量化模型…")
    vectors = llm.embed(texts)

    CHROMA_DIR.mkdir(parents=True, exist_ok=True)
    db = chromadb.PersistentClient(path=str(CHROMA_DIR))
    try:
        db.delete_collection(COLLECTION)
    except Exception:
        pass
    col = db.create_collection(COLLECTION, configuration={"hnsw": {"space": "cosine"}})

    ids = [f"chunk_{i:04d}" for i in range(len(chunks))]
    metadatas = [
        {
            "doc": c["doc"],
            "doc_title": c["doc_title"],
            "section": c["section"],
            "internal": c["internal"],
            "doc_internal": c["doc_internal"],
        }
        for c in chunks
    ]
    for i in range(0, len(ids), BATCH):
        col.add(
            ids=ids[i : i + BATCH],
            embeddings=vectors[i : i + BATCH],
            documents=texts[i : i + BATCH],
            metadatas=metadatas[i : i + BATCH],
        )
    if verbose:
        print(f"[2/3] 向量库写入完成：{col.count()} 条")

    BM25_PATH.write_bytes(
        pickle.dumps(
            {"ids": ids, "docs": texts, "metas": metadatas},
            protocol=pickle.HIGHEST_PROTOCOL,
        )
    )
    if verbose:
        print(f"[3/3] BM25 索引写入完成：{BM25_PATH.name}")

    return {
        "chunks": len(chunks),
        "docs": len({c["doc"] for c in chunks}),
        "internal_chunks": sum(c["internal"] for c in chunks),
        "chars": sum(len(t) for t in texts),
    }
