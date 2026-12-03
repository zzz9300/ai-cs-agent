"""一键启动后端服务。

在 PyCharm 里右键本文件 → 运行 'run'，然后浏览器打开 http://127.0.0.1:8000
接口文档在 http://127.0.0.1:8000/docs
"""

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
os.environ["NO_PROXY"] = "localhost,127.0.0.1"
os.environ["no_proxy"] = "localhost,127.0.0.1"

import uvicorn  # noqa: E402

if __name__ == "__main__":
    uvicorn.run("backend.main:app", host="127.0.0.1", port=8000, reload=False)
