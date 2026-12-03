import pickle

import chromadb
import jieba
from rank_bm25 import BM25Okapi

from backend import llm
from backend.config import BM25_PATH, CHROMA_DIR
from backend.rag.ingest import COLLECTION

RRF_K = 60


class HybridRetriever:
    """向量检索 + BM25 关键词检索，RRF 融合排序。"""

    def __init__(self) -> None:
        self.db = chromadb.PersistentClient(path=str(CHROMA_DIR))
        self.col = self.db.get_collection(COLLECTION)
        payload = pickle.loads(BM25_PATH.read_bytes())
        self.ids: list[str] = payload["ids"]
        self.docs: list[str] = payload["docs"]
        self.metas: list[dict] = payload["metas"]
        self.bm25 = BM25Okapi([list(jieba.cut(d)) for d in self.docs])
        self.index_of = {cid: i for i, cid in enumerate(self.ids)}

    def __len__(self) -> int:
        return len(self.ids)

    def search(self, query: str, top_k: int = 5, pool: int = 10) -> dict:
        if not self.ids:
            return {"hits": [], "confidence": 0.0}

        q_vec = llm.embed([query])[0]
        n = min(pool, len(self.ids))
        res = self.col.query(query_embeddings=[q_vec], n_results=n, include=["distances"])
        vec_ids = res["ids"][0]
        sim = {cid: 1.0 - d for cid, d in zip(vec_ids, res["distances"][0])}

        scores = self.bm25.get_scores(list(jieba.cut(query)))
        bm25_ids = [self.ids[i] for i in sorted(range(len(scores)), key=lambda k: scores[k], reverse=True)[:pool]]

        fused: dict[str, float] = {}
        for ranking in (vec_ids, bm25_ids):
            for rank, cid in enumerate(ranking):
                fused[cid] = fused.get(cid, 0.0) + 1.0 / (RRF_K + rank)

        ordered = sorted(fused, key=fused.get, reverse=True)[:top_k]
        hits = []
        for cid in ordered:
            i = self.index_of[cid]
            hits.append(
                {
                    "id": cid,
                    "text": self.docs[i],
                    "doc": self.metas[i]["doc"],
                    "section": self.metas[i]["section"],
                    "internal": self.metas[i]["internal"],
                    "similarity": round(sim.get(cid, 0.0), 4),
                    "rrf": round(fused[cid], 5),
                }
            )

        confidence = round(max(sim.values()), 4) if sim else 0.0
        return {"hits": hits, "confidence": confidence}
