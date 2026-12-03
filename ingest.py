"""一键构建知识库索引：把 data/kb/*.md 切分、向量化，写入 Chroma 与 BM25 索引。

在 PyCharm 里右键本文件 → 运行 'ingest' 即可。知识库文档改动后需要重跑一次。
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from backend.config import require_api_key  # noqa: E402
from backend.rag.ingest import build_index  # noqa: E402

if __name__ == "__main__":
    require_api_key()
    stats = build_index()
    print(
        f"\n索引构建完成：{stats['docs']} 篇文档 → {stats['chunks']} 个文本块"
        f"（其中内部文档块 {stats['internal_chunks']} 个），共 {stats['chars']} 字。"
    )
    print("现在可以运行 chat.py 开始对话。")
