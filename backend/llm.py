import time

from openai import APIConnectionError, APITimeoutError, InternalServerError, OpenAI, RateLimitError

from backend.config import (
    CHAT_MODEL,
    DASHSCOPE_API_KEY,
    DASHSCOPE_BASE_URL,
    EMBEDDING_DIM,
    EMBEDDING_MODEL,
    INTENT_MODEL,
    RETRY_TIMES,
)

RETRYABLE = (RateLimitError, APITimeoutError, APIConnectionError, InternalServerError)

_client = None


def client() -> OpenAI:
    global _client
    if _client is None:
        _client = OpenAI(api_key=DASHSCOPE_API_KEY, base_url=DASHSCOPE_BASE_URL, timeout=60.0)
    return _client


def _with_retry(fn, what: str):
    """限流与网络抖动重试：指数退避，最多 RETRY_TIMES 次。"""
    last = None
    for attempt in range(RETRY_TIMES + 1):
        try:
            return fn()
        except RETRYABLE as e:
            last = e
            if attempt < RETRY_TIMES:
                wait = 1.5 * (attempt + 1)
                print(f"[retry] {what} 第 {attempt + 1} 次失败（{type(e).__name__}），{wait}s 后重试")
                time.sleep(wait)
    raise last


def embed(texts: list[str], batch_size: int = 6) -> list[list[float]]:
    vectors: list[list[float]] = []
    for i in range(0, len(texts), batch_size):
        batch = texts[i : i + batch_size]
        resp = _with_retry(
            lambda: client().embeddings.create(
                model=EMBEDDING_MODEL, input=batch, dimensions=EMBEDDING_DIM
            ),
            "embedding",
        )
        vectors.extend(item.embedding for item in resp.data)
    return vectors


def chat(messages, model: str | None = None, tools=None, temperature: float = 0.3):
    kwargs = {
        "model": model or CHAT_MODEL,
        "messages": messages,
        "temperature": temperature,
    }
    if tools:
        kwargs["tools"] = tools
        kwargs["tool_choice"] = "auto"
    return _with_retry(lambda: client().chat.completions.create(**kwargs), kwargs["model"])


INTENT_MODEL_NAME = INTENT_MODEL
CHAT_MODEL_NAME = CHAT_MODEL
