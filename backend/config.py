import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")

DATA_DIR = ROOT / "data"
KB_DIR = DATA_DIR / "kb"
CHROMA_DIR = DATA_DIR / "chroma"
BM25_PATH = DATA_DIR / "bm25_index.pkl"
DB_PATH = DATA_DIR / "app.db"
ORDERS_SEED = DATA_DIR / "orders_seed.json"

DASHSCOPE_API_KEY = os.getenv("DASHSCOPE_API_KEY", "")
DASHSCOPE_BASE_URL = os.getenv(
    "DASHSCOPE_BASE_URL", "https://dashscope.aliyuncs.com/compatible-mode/v1"
)

CHAT_MODEL = os.getenv("CHAT_MODEL", "qwen-plus")
INTENT_MODEL = os.getenv("INTENT_MODEL", "qwen-turbo")
EMBEDDING_MODEL = os.getenv("EMBEDDING_MODEL", "text-embedding-v3")
EMBEDDING_DIM = int(os.getenv("EMBEDDING_DIM", "1024"))

RETRIEVE_SCORE_THRESHOLD = float(os.getenv("RETRIEVE_SCORE_THRESHOLD", "0.30"))

# 单价（元/千 tokens），用于成本看板。请按百炼官网当前价格填写
PRICE_IN_PER_1K = float(os.getenv("PRICE_IN_PER_1K", "0.0008"))
PRICE_OUT_PER_1K = float(os.getenv("PRICE_OUT_PER_1K", "0.002"))
MAX_AGENT_STEPS = int(os.getenv("MAX_AGENT_STEPS", "5"))
HISTORY_LIMIT = int(os.getenv("HISTORY_LIMIT", "10"))
RETRY_TIMES = int(os.getenv("RETRY_TIMES", "2"))


def require_api_key() -> None:
    if not DASHSCOPE_API_KEY or DASHSCOPE_API_KEY.startswith("sk-xxxx"):
        raise SystemExit(
            "未检测到有效的百炼 API Key。\n"
            "请把项目根目录的 .env.example 复制为 .env，"
            "并在 DASHSCOPE_API_KEY= 后面填入你的 Key。"
        )
