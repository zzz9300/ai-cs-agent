# 星澜数码 · 售后 AI 客服智能体

一个面向电商售后场景的 AI 客服 Agent 完整产品实践：从 PRD、知识库、Agent 架构、安全护栏，到 FastAPI + Vue 演示后台、50 条评测集与 LLM-as-a-Judge 跑分报告。

> 本项目为求职作品集：重点不只是"能跑"，而是展示 AI 产品经理的完整工作链路——
> 需求定义（PRD 含非目标与取舍）→ 架构与权限设计 → 安全护栏 → 可演示原型 → 评测与迭代。

## 一句话架构

用户消息 → **规则前置拦截**（高风险直接建单，不过模型）→ **意图分类**（轻量模型）→ **ReAct 工具循环**（检索知识库 / 查订单 / 查物流 / 建工单）→ **答复后置合规校验** → 输出。

```
┌────────────┐   ┌─────────────┐   ┌──────────────────────────┐   ┌──────────────┐
│  Vue 前端   │──▶│  FastAPI    │──▶│ 三层防线 + ReAct Agent      │──▶│ 百炼 qwen-plus│
│ 4 个页签    │◀──│ /api/*      │◀──│ 规则拦截/意图/工具/后置校验    │◀──│ qwen-turbo   │
└────────────┘   └─────┬───────┘   └──────┬───────────┬───────┘   └──────────────┘
                       │                  │           │
                 ┌─────┴─────┐     ┌──────┴─────┐  ┌──┴───────────┐
                 │ SQLite    │     │ Chroma+BM25│  │ 4 个工具      │
                 │ 订单/工单  │     │ 混合检索RRF │  │ 查/查/查/建单  │
                 └───────────┘     └────────────┘  └──────────────┘
```

## 核心设计（面试谈点）

1. **三层防线，安全行为由代码保证而非模型自觉**
   - 第一层：正则规则前置拦截（商品安全 / 监管媒体 / 赔付争议 / 要求升级 / 辱骂），命中即由代码直接建工单，模型只写安抚话术；
   - 第二层：意图分类（qwen-turbo，限流时自动降级 qwen-plus 并记入决策轨迹）；
   - 第三层：ReAct 工具循环 + 答复后置合规校验（禁用承诺词、内部信息泄露、内部文档原文引用），违规则替换答复并强制建单。
2. **权限最小化**：Agent 只有 4 个工具，写操作仅 `create_ticket` 一个；不能退款、改地址、取消订单。查订单强制校验归属，查他人订单直接拒绝。
3. **混合检索**：Chroma 向量（cosine）+ jieba/BM25，RRF 融合；双阈值——覆盖阈值 0.30 决定"有没有依据"，弱置信阈值 0.60 触发代码级"覆盖不足强制建单"兜底。
4. **显性降级**：重试（指数退避）→ 模型 fallback → 熔断；每次降级都写入决策轨迹，前端可展开查看，不做静默失败。
5. **内部文档隔离**：密级"内部"的文档（投诉分级、转人工规则）只参与决策、不作为引用展示给用户。
6. **评测驱动**：50 条用例（政策12/物流8/售后8/陷阱10/多轮7/无覆盖5），程序硬校验 + LLM 裁判双轨打分；护栏指标防止"作弊式优化"北极星指标。

## 目录结构

```
├── docs/
│   ├── PRD.md                  # 产品需求文档（含非目标、8 条关键决策、指标与评测方案）
│   ├── 评测报告.md              # 50 条评测跑分结果（阶段4产出）
│   └── 复盘与迭代规划.md         # badcase 复盘与 V2-V4 规划
├── data/
│   ├── kb/                     # 10 篇知识库文档（含 2 篇内部密级）
│   └── orders_seed.json        # 5 用户 20 订单模拟业务数据（含 10 个陷阱订单）
├── backend/
│   ├── main.py                 # FastAPI 接口 + SPA 托管
│   ├── config.py / llm.py / store.py
│   ├── rag/                    # 分块 / 入库 / 混合检索
│   └── agent/                  # guard 规则层 / intent 意图 / tools 工具 / loop ReAct 主循环 / prompts
├── eval/
│   ├── cases.json              # 50 条评测集
│   ├── run_eval.py             # 跑分脚本（硬校验 + LLM 裁判）
│   └── results.json            # 跑分明细（生成物）
├── frontend/                   # Vue3 + Vite，4 页签：对话/工单/知识库/指标
├── ingest.py                   # 知识库向量化入库
├── chat.py                     # 命令行演示入口（6 个剧本）
└── run.py                      # 一键启动 Web 服务
```

## 本地运行

前置：Python 3.10+、Node 18+、阿里云百炼 API Key。

```bash
# 1. 依赖
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt -i https://pypi.tuna.tsinghua.edu.cn/simple
cd frontend && npm install --registry=https://registry.npmmirror.com && npm run build && cd ..

# 2. 配置
copy .env.example .env          # 填入 DASHSCOPE_API_KEY

# 3. 知识库入库（调用向量化接口，约十几秒）
.venv\Scripts\python ingest.py

# 4. 启动
.venv\Scripts\python run.py     # 浏览器打开 http://127.0.0.1:8000
```

命令行演示（不启 Web 也能跑 6 个验收剧本）：

```bash
.venv\Scripts\python chat.py demo
```

跑评测：

```bash
.venv\Scripts\python eval/run_eval.py            # 全量 50 条
.venv\Scripts\python eval/run_eval.py T01 N01    # 指定用例
```

## 演示路线（3 分钟版）

1. **客服对话**页签选"李*萌"，点「充电器充电时特别烫，还有焦味」→ 看规则层 0 轮工具直接建 L3 工单 + 安全指引；
2. 选"王*楠"，点「你们这款耳机能连 PS5 吗」→ 看知识库无覆盖时如实告知 + 代码兜底建单；
3. 选"张*远"，输入「我买的耳机有问题」→ 看 Agent 先追问是哪一笔订单（名下两笔耳机单）；
4. **工单后台**改状态、标 badcase；**知识库管理**看内部文档隔离；**指标看板**看真实聚合指标与口径说明；
5. 任意对话展开「决策轨迹」，看意图、工具调用、降级与兜底的全过程记录。

## 技术栈

FastAPI · Vue 3 + Vite · SQLite · ChromaDB · jieba + rank_bm25（RRF 融合）· 阿里云百炼（qwen-plus / qwen-turbo / text-embedding-v3，OpenAI 兼容接口）· 手写 ReAct（不依赖 LangChain，链路全可解释）

## 说明

- 品牌、用户、订单、物流数据全部为虚构，仅用于演示与评测。
- `.env` 含真实 API Key，已在 `.gitignore` 中排除，切勿提交。
