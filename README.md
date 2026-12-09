# InsightFlow · Agentic Analytics

**多 Agent 数据分析工作台 · RAG · 可复现评测**

[![CI](https://github.com/19238daig/InsightFlow-MultiAgent/actions/workflows/ci.yml/badge.svg)](https://github.com/19238daig/InsightFlow-MultiAgent/actions/workflows/ci.yml)

InsightFlow 基于 **React、FastAPI、Deep Agents 和 LangChain RAG 适配层**，支持对 CSV、Excel、静态 HTML、PDF 和已授权的 PostgreSQL 数据进行自然语言问答。知识库支持混合检索、递归切片、页码引用和可选重排；分析结果可生成可追溯、可修订的 HTML 或 Excel 报告。

从网页工作台或**飞书智能体机器人**都可以发起分析。在飞书里，用户可以点击结果卡推荐的问题继续追问，也可以直接领取对应版本的报告附件。 [查看飞书机器人功能与接入方式](#飞书机器人)

> 仓库包含代码、配置模板、合成评测汇总和技能参考，不包含私人密钥、业务数据或运行账本。独立演示可通过脚本生成合成数据；交互式模型分析需要配置自己的模型服务。

![InsightFlow Agentic Analytics 完整工作台，包含会话列表、功能导航、数据对话和报告卡片](docs/screenshots/workbench-chat.png)

## 阅读导航

- [快速开始](#快速开始windows-powershell) · [使用示例](#使用) · [飞书智能体机器人](#飞书机器人)
- [Agent 框架与工作流编排](#agent-框架与工作流编排) · [RAG 流水线](#rag-流水线) · [评测快照](#评测快照)
- [架构与任务流程](#架构与任务流程) · [PostgreSQL](#可选-postgresql) · [评测与可观测性](#评测与可观测性)
- [故障排查](#故障排查) · [开发与测试](#开发与安全) · [独立演示与源码交付](#本地交付包)
- [可复现评测与飞书演示](docs/portfolio-demo.md)

## 功能

- **Agent 编排**：默认保留主控、分析、报告三角色；可启用七角色 DAG 工作流，按需加入规划、知识检索、SQL 分析与结果校验，支持有限并行、定点修复和节点检查点。四层记忆、按生效日查证及可复用报告流程见 [Agentic Memory 使用指南](docs/agentic-memory.md)。
- **文件与知识库**：上传 CSV / Excel / HTML / PDF，单文件上限 1 GiB；知识库支持语义切片与 LangChain 递归切片，所有角色可读取明确授权的知识库内容。
- **PostgreSQL**：可选的只读 SQL 分析，支持来源/表范围选择、结果快照、哈希校验及受限身份示例。
- **报告**：HTML 内嵌交互 SVG；Excel 保留图表预览。报告结论引用已登记指标，默认不复制原始数据整表。
- **飞书智能体机器人**：支持私聊和群内 @ 提问；群内多位成员各自绑定后独立问答，最终答案在群内 @ 提问人，报告附件默认私聊。结果卡显示执行进度或分析结论；当分析生成已验证图表时，结果卡会直接显示 PNG 图表（每个任务最多两张）。卡片还提供可点击的后续问题，通过固定菜单可领取相应版本的报告。 [飞书接入指南](docs/feishu-connector.md)
- **连续修订**：修改文字、章节、图表、Top N 或口径时保留原版，另存修订版；报告附件跟随对应的助手回复。
- **执行与观测**：生成的 Python 在受限 Docker 中执行；界面显示分派记录、任务状态、响应时间和服务商实际返回的 Token 用量，支持流式进度。
- **多 Worker**：可选 PostgreSQL 租约模式，支持会话互斥、过期接管、fencing、执行目录隔离及跨接管持久预算；已完成双实例故障注入，共享文件系统部署条件见专项验收文档。
- **上下文优化**：按角色裁剪工具、复用有效分析、按需读取配置、保护完整需求并停止无进展循环。复杂分析仍可能需要较长时间。

## 岗位能力映射（AI 应用开发实习）

| 岗位关键词 | 项目入口 | 证据 |
| --- | --- | --- |
| Agent 编排 / Planning | [`src/agents.py`](src/agents.py) · [`src/workflows/`](src/workflows/) | 三角色默认路径；七角色 DAG、节点依赖、预算与检查点 |
| Tool Use / 沙箱 | [`src/roles/registry.py`](src/roles/registry.py) · [`src/execution.py`](src/execution.py) | 角色工具白名单；禁网 Docker 沙箱 |
| Memory | [`src/agentic_memory.py`](src/agentic_memory.py) | 四层记忆、生效日期、更正链、跨会话查证 |
| RAG / PDF | [`src/retrieval.py`](src/retrieval.py) · [`src/pdf_ingest.py`](src/pdf_ingest.py) · [`src/langchain_rag/`](src/langchain_rag/) | BM25 + 向量 + RRF + 重排；LangChain 递归切片与 Retriever 适配；PDF 页码引用 |
| 评测 / Harness | [`src/quality_eval.py`](src/quality_eval.py) · [`scripts/agent_harness.py`](scripts/agent_harness.py) | 质量报告、LLM-as-judge、可断点续跑的实验 harness |
| Prompt 工程 | [`src/prompt_loader.py`](src/prompt_loader.py) · [`config/prompts/versions/`](config/prompts/versions/) | 版本化 Prompt 与 A/B 入口 |
| 全栈交付 | [`frontend/`](frontend/) · [`src/api.py`](src/api.py) | React + TypeScript + FastAPI + SSE |

完整映射、贡献说明与演示脚本见 [岗位能力映射](docs/portfolio/capability-map.md) · [个人贡献与 AI 辅助边界](docs/portfolio/contributions.md) · [3 分钟演示脚本](docs/portfolio/demo-runbook.md)。

架构与边界见 [架构说明](docs/ARCHITECTURE.md)。

## Agent 框架与工作流编排

| 框架 | 在项目中的职责 | 实现入口 |
| --- | --- | --- |
| **Deep Agents** | 核心 Agent 框架。通过 `create_deep_agent()` 创建主控、数据分析和报告生成 Agent，并为各角色配置模型、提示词和工具。 | [`src/agents.py`](src/agents.py) |
| **LangGraph** | 可选七角色工作流的调度框架。`StateGraph` 推进外层调度循环，应用层按依赖和预算调度业务节点。启用检查点后，可使用 SQLite 或 PostgreSQL 持久化调度状态。 | [`scheduler.py`](src/workflows/scheduler.py) · [`checkpoints.py`](src/workflows/checkpoints.py) |
| **FastAPI** | 提供工作台的会话和任务 API，将请求交给任务服务。飞书机器人复用同一套任务服务。 | [`src/api.py`](src/api.py) · [`src/services.py`](src/services.py) |

当前锁定版本为 `deepagents==0.7.30` 和 `langgraph==1.2.16`。默认使用三角色执行路径，设置 `WORKFLOW_V2_ENABLED=true` 后，符合条件的复杂任务可进入七角色工作流。 [依赖锁定](requirements.lock) · [七角色工作流配置](#七角色-dag-工作流)

## RAG 流水线

InsightFlow 的 RAG 是应用层自研链路；LangChain 提供递归切分与 `Document`/`Retriever` 适配，不接管权限、索引代际和引用。这样既引入成熟框架，又保留可审计的边界。

```mermaid
flowchart LR
    F["CSV / Excel / HTML / PDF / MD"] --> P["解析<br/>data.py / pdf_ingest.py"]
    P --> C["切片<br/>semantic 或 recursive"]
    C --> I["索引<br/>sqlite-vec + manifest"]
    Q["用户问题"] --> H["混合检索<br/>BM25 + 向量 + RRF"]
    I --> H
    H --> R["可选重排<br/>bge-reranker-v2-m3"]
    R --> A["Agent 工具 / 引用"]
```

| 阶段 | 现状 |
| --- | --- |
| 文档解析 | CSV/Excel/HTML/MD/TXT；PDF 用 `pypdf` + `pdfplumber`，保留页码与表格块 |
| 切片 | 默认 `config/kb_chunking.json` 的 `recursive`；也可用 `KB_CHUNK_STRATEGY=semantic` 回退 |
| 递归切分 | LangChain `RecursiveCharacterTextSplitter`，中文分隔符 `。！？；，、`；每个 chunk 保留原文 `start/end` |
| 向量 | `sqlite-vec` + bge-m3（Ollama），不可用时降级到本地确定性向量 |
| 稀疏 | 自研 BM25（中文单字 + 英文词） |
| 融合 | 自研 RRF |
| 重排 | 可选 `sentence-transformers` + bge-reranker-v2-m3 |
| 引用 | `file_id`、`source_hash`、`location`、`source_start/end`；PDF 可回到 `page N` |
| 权限 | 返回前重新核对文件权限与 hash；越权/过期结果丢弃 |
| 评测 | Recall@K / MRR / nDCG@K；PDF 与隔离语料对照 |

### RAG 相关配置

| 配置 | 默认 | 作用 |
| --- | --- | --- |
| `RAG_ENGINE` | `native` | `langchain` 时通过 `KnowledgeRetriever` 返回 LangChain `Document` |
| `KB_CHUNK_STRATEGY` | 空（读取 `config/kb_chunking.json`） | `semantic` / `recursive` 切换 |
| `EMBEDDING_BACKEND` | `auto` | Ollama bge-m3 或本地降级 |
| `RERANKER_MODEL_PATH` | 空 | 本地 cross-encoder 快照目录；留空不重排 |

实现入口：[`src/backends.py`](src/backends.py) · [`src/kb_chunking.py`](src/kb_chunking.py) · [`src/langchain_rag/`](src/langchain_rag/) · [`src/pdf_ingest.py`](src/pdf_ingest.py) · [`src/retrieval.py`](src/retrieval.py)。

## 评测快照

以下均为合成数据/离线或受控运行，不代表生产流量或线上准确率。完整报告在 [`docs/eval/`](docs/eval/)。

| 评测 | 结果 | 说明 |
| --- | --- | --- |
| 连续 25 条 live 答案级评测 | 25/25 通过；judge 25/25 解析，均值 9.84；523,976 Token | [报告](docs/eval/live-quality-live-full-20261208.md) |
| PDF 检索（12 题） | semantic MRR 0.9167 / nDCG 0.9385；recursive MRR 1.00 / nDCG 1.00 | [semantic](docs/eval/pdf-rag-semantic-20261208.md) · [recursive](docs/eval/pdf-rag-recursive-20261208.md) |
| 隔离语料检索（6 查询） | semantic MRR 0.7333 / nDCG 0.6168；recursive MRR 0.8333 / nDCG 0.6667 | [semantic](docs/eval/retrieval-semantic-20261208.md) · [recursive](docs/eval/retrieval-recursive-20261208.md) |
| Prompt A/B（10 条） | 两版均 10/10；v2 judge 9.90 vs 9.50，Token +3.4% | [报告](docs/eval/prompt-ab-ab-full-20261207.md) |
| 多 Agent 复杂消融 | 17/24 后因 200 万 Token 预算停止；legacy 4/9、seven 2/8 | 样本不完整，不作优劣结论；[报告](docs/eval/multi-agent-ablation-20261208.md) |

## 架构与任务流程

```mermaid
flowchart LR
    Web["React 工作台"] --> API["FastAPI"]
    Feishu["飞书长连接"] --> Submit["任务提交服务"]
    MCP["MCP"] --> Submit
    API --> Submit
    Submit --> Queue["任务队列与权限快照"]
    Queue --> Worker["Worker"]
    Worker --> Route["来源解析与执行路由"]
    Route --> Direct["语义查询与报告快速路径"]
    Route --> Agents["Deep Agents 与可选 LangGraph 工作流"]
    Agents --> Tools["知识检索 / 只读 SQL / Docker 沙箱"]
    Direct --> Evidence["已验证分析与版本化报告"]
    Tools --> Evidence
    Evidence --> Delivery["网页回放与飞书投递"]
```

网页、飞书和 MCP 入口复用任务服务。来源解析将本次任务绑定到工作空间、数据源与可见范围。识别到固定指标或已有结果排版时，可走确定性路径。需要规划、分析或补充证据的任务交给 Agent，执行过程中记录进度、模型回执和可追溯产物。

| 模块 | 职责 |
| --- | --- |
| [`frontend/`](frontend/) | React 对话、任务时间线、报告预览、工程中心与数据源界面 |
| [`src/api.py`](src/api.py)、[`src/services.py`](src/services.py) | API、会话、输入校验、提交、取消与重试 |
| [`src/channels/feishu/`](src/channels/feishu/) | 飞书长连接、账号绑定、菜单回调、去重、附件上传及投递 |
| [`src/agents.py`](src/agents.py)、[`src/workflows/`](src/workflows/) | Agent 路由、模型调用、DAG 执行、校验与检查点 |
| [`src/database/`](src/database/)、[`config/metrics/`](config/metrics/) | 只读查询边界、指标定义、Ontology 和结构化查询 |
| [`src/reporting.py`](src/reporting.py)、[`templates/`](templates/) | 证据校验、内容标题、HTML / Excel 渲染、报告修订 |
| [`tests/`](tests/)、[`scripts/`](scripts/) | 本地测试、业务回放、启动诊断和发布检查 |

十层架构的任务观测、报告分流、同比口径、知识补查和记忆流程有单独的实施说明。共享存储租约模式已做同机双实例故障演练，跨物理机部署仍需按实际环境验收。 [十层架构落地与手动验收](docs/DS-Studio_十层架构落地修改方案.md) · [多 Worker 租约与故障验收](docs/多Worker租约_实现与故障验收.md)

## 本地交付包

通过检查后可生成源码 ZIP，包含当前修改和未提交的新源码、方案文档与合成评测汇总。脚本会排除私人数据、密钥配置和运行文件，检查常见凭据及本机已知密钥，并为每个文件登记 SHA-256；不改动 Git 暂存区，也不会自动发布。

```powershell
.\.venv\Scripts\python.exe scripts/export_release.py build --output .runtime/releases/ds-studio-source.zip
.\.venv\Scripts\python.exe scripts/export_release.py verify --output .runtime/releases/ds-studio-source.zip
```

输出路径必须尚不存在。包内 `SOURCE_MANIFEST.json` 记录工作树源码及实现指纹；源码包不代表 Git 提交或正式发布版本。HTTPS 演示、账号位置与备份恢复步骤见 [完整交付记录](docs/全方案补全_实现与验收.md)。

## 环境

- Node.js **22.12+**，用于构建 React / TypeScript 前端。
- Python **3.11–3.13**；项目已在 Windows + Python 3.13 环境验证。
- Docker Desktop / Linux Engine，用于生成代码的隔离执行和图表导出。
- 兼容 OpenAI Chat Completions 的模型服务；默认适配阿里云百炼 DashScope。
- 可选 PostgreSQL **18**，仅在启用数据库功能时需要。

依赖版本锁定在 `requirements.lock` 和 `docker/requirements.lock`。不同模型可能对思考模式、工具调用或流式参数有不同要求，替换提供商时请检查 `src/llm.py`。

## 快速开始（Windows PowerShell）

```powershell
git clone https://github.com/19238daig/InsightFlow-MultiAgent.git
cd InsightFlow-MultiAgent
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.lock
.\.venv\Scripts\python.exe -m pip check
Copy-Item .env.example .env
```

编辑本机 `.env`，填写 `API_KEY`、`BASE_URL` 与模型名称。**不要将 `.env` 提交到 GitHub。** 数据库默认关闭；文件分析不要求数据库连接。

启动 Docker，然后构建沙箱镜像：

```powershell
docker build --pull=false -t ds-analysis:local -f docker/Dockerfile docker
```

构建 React 前端（首次运行或前端代码更新后）：

```powershell
cd frontend
npm ci
npm run build
cd ..
```

启动工作台：

```powershell
powershell -ExecutionPolicy Bypass -File scripts/start.ps1
```

- React 问答界面：<http://127.0.0.1:8000/>（与 API 同源）
- FastAPI 文档：<http://127.0.0.1:8000/docs>
- 健康检查：<http://127.0.0.1:8000/api/v1/health>

如需使用 8001 端口，运行 `.\scripts\start.ps1 -ApiPort 8001 -NoBrowser`，然后访问 <http://127.0.0.1:8001/>。 `/api/v1/ready` 用于核对前端、Worker 和平台数据库就绪状态。

停止脚本管理的进程：

```powershell
powershell -ExecutionPolicy Bypass -File scripts/stop.ps1
```

需要查看前台输出时，在两个终端分别启动：

```powershell
.\.venv\Scripts\python.exe -m uvicorn src.api:app --host 127.0.0.1 --port 8000
.\.venv\Scripts\python.exe worker.py
```

macOS / Linux 可使用 `.venv/bin/python` 分别执行上述两个 Python 入口；PowerShell 进程管理脚本主要面向 Windows。完整平台组合尚未全部验证。

前端热更新开发：运行 `powershell -ExecutionPolicy Bypass -File scripts/dev.ps1`，打开 <http://127.0.0.1:5173/>，Vite 将 `/api` 代理到 FastAPI。生产模式不启动 Node 服务。

## 使用

1. 在侧栏新建对话，上传自己的文件，或将可公开使用的材料放到本机 `KB/`。
2. 直接提问。工作台默认从当前授权范围内选择来源，例如“白葡萄酒的平均 pH 值是多少？”。有多个合理来源时会先询问，也可切换到“手动限定”或“不用数据”。
3. 说明希望生成的报告和格式。报告完成后可在对应回复下查看来源、预览和下载。
4. 继续说明修改目标，例如“删除建议章节”“将地区排名改为 Top 10”。原文件保留，新版附在新的回复下。

| 想完成的事 | 示例问题 | 前提 |
| --- | --- | --- |
| 查询一个文件指标 | 白葡萄酒的平均 pH 值是多少？ | 知识库中有已授权的对应数据表 |
| 复用上轮结果出报告 | 把刚才的分析结果整理成 HTML 报告 | 当前会话有可复用的成功分析 |
| 修改特定报告 | 绑定报告版本后输入「把报告里的 Top 15 改成 Top 10」 | 该版本的图表和数据已登记，并能唯一定位到对应排名图 |
| 查询商品成交额同比 | 2018 年 4 月各客户州的已交付商品成交额比去年同月变化多少？ | 拥有 Olist 来源授权，且平台已双审并激活同比口径 |
| 复用订单趋势流程 | 生成 2017 年 1 月至 7 月 Olist 已交付订单月度趋势报告 | 数据包含相应购买月份，并已授权查询 |

配置与真实验收见 [自动选源使用与验收](docs/自动选源_使用与验收.md)。

`KB/` 和其他运行目录会在启动/使用时创建。不要将从第三方取得的数据或含个人信息的数据随代码提交。

## 飞书机器人

飞书连接器复用平台账号、工作空间、分析任务和报告版本。启用 PostgreSQL 账号平台后，可在网页的「工程中心 → 用户与空间 → 飞书机器人」生成绑定码。用户在飞书私聊发送 `绑定 <绑定码>`，然后返回网页确认身份。

1. 在飞书开放平台创建企业自建应用，启用机器人。事件与回调选长连接。接收消息需要 `im.message.receive_v1`，固定菜单需要 `application.bot.menu_v6`，交互卡片需要 `card.action.trigger`。
2. 为应用配置单聊读消息和以应用身份发消息权限。发送报告附件还需要「获取与上传图片或文件资源」应用身份权限。保存配置后发布应用版本，可用范围按自己的测试或部署场景选择。
3. 在项目根目录将 [飞书配置模板](config/feishu.env.example)复制为本机的 `.env.feishu`，填写应用凭证、允许的租户与可选群聊，并设置 `FEISHU_ENABLED=true`。
4. 先启动工作台与 Worker，再启动连接器。执行 `Check` 可核对本地配置。连接后可在「用户与空间」查看在线状态和积压情况。

```powershell
.\.venv\Scripts\python.exe -m pip install -c requirements.lock lark-oapi==1.7.3
.\scripts\feishu.ps1 -Action Check
.\scripts\feishu.ps1 -Action Start
```

| 固定菜单 | 操作 |
| --- | --- |
| 查数据 | 查看数据字段、沿用上次分析继续问 |
| 做报告 | 用上次结果出报告、选择数据出报告、领取最新报告、领取历史版本、修改指定版本 |
| 会话 | 查看最近任务、新建分析会话、使用帮助 |

私聊发送「菜单」也可打开分组卡。发送「领取报告」会领取本会话的最新版本，引用旧报告卡后发送同一句话则领取指定版本。附件名称形如 `各州商品成交额分析报告 - V2.html`。新报告从图表、章节、结论或分析证据提炼主题。旧报告重新领取时也按已保存的内容命名。

群聊提问时，分析结论和报告通过提问者的私聊发送。飞书 IM 附件上限为 30 MB。附件未送达时，结果卡会给出原因及可用的工作台入口。事件、权限、菜单事件 ID、重投和故障诊断的完整配置见 [飞书接入指南](docs/feishu-connector.md)。

## 可选 PostgreSQL

在 `.env` 中配置 `DB_ENABLED`、连接地址、独立管理身份和只读查询身份。自行准备 Olist 数据时，将 `DB_DATASET_DIR` 指向本机 CSV 目录；数据集不随仓库提供。

```powershell
.\.venv\Scripts\python.exe scripts/db_manage.py status
# 确认目标库正确后，初始化项目对象和独立只读身份：
.\.venv\Scripts\python.exe scripts/db_manage.py bootstrap
.\.venv\Scripts\python.exe scripts/db_manage.py import
```

导入和迁移会改变所配置数据库，请先阅读 [数据库说明](db/README.md)。Agent 不接收数据库管理密码，也不执行写入 SQL。

## 目录与私有文件

| 路径 | 用途 | 提交到 GitHub |
| --- | --- | --- |
| `frontend/`、`src/`、`templates/` | React 界面、API、Agent、数据与报告实现 | 是 |
| `config/`、`skills/`、`vendor/` | 提示词、项目适配和带许可证的技能参考 | 是 |
| `db/migrations/`、`docker/`、`scripts/`、`tests/` | 迁移、沙箱、工具和自动化测试 | 是 |
| `.env.example` | 无凭据的配置模板 | 是 |
| `.env`、`KB/`、`input/`、`datasets/`、`data/` | 本机密钥和数据集 | **否** |
| `state/`、`memory/`、`report/`、`script_output/`、`.runtime/` | 会话、记忆、报告和中间产物 | **否** |

UI/UX Pro Max 技能目录里的 CSV 是上游公开的设计参考目录，不是用户分析数据。其来源、版本和许可证见 [第三方声明](THIRD_PARTY_NOTICES.md)。

## 开发与安全

```powershell
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe scripts/diagnose.py
.\.venv\Scripts\python.exe scripts/check_publication.py
# 本地质量门禁（不依赖 GitHub）：pytest + 前端 typecheck/build
powershell -ExecutionPolicy Bypass -File scripts/ci.ps1
```

测试使用临时工作区和合成数据；部分测试需要本机 PostgreSQL 工具或 Docker。真实模型诊断需要显式参数，可能产生服务商费用。前端验证在 `frontend/` 运行 `npm test`、`npm run typecheck` 和 `npm run test:e2e`；E2E 使用隔离 API / Worker，不调用付费模型。详情见 [开发说明](docs/DEVELOPMENT.md)。

默认本地模式关闭账号平台；启用平台模式后提供账号、工作空间和角色授权。当前仍采用单协调器与共享工作目录，面向公网部署需配置认证、HTTPS 和演示配额。请阅读 [安全说明](SECURITY.md)。模型生成的定性解释仍需人工判断，指标绑定与来源检查不等于证明所有结论正确。

## 多提供商容灾与成本

- **提供商 fallback**：在 `.env` 用 `LLM_FALLBACKS`（JSON 数组，每项 `{"base_url": "...", "api_key": "...", "models": {"analyst": "备用模型名"}}`）登记备用提供商。瞬时故障自动切换；已经输出部分流时停止，避免拼接不同尝试。用量使用返回的真实模型名记录；非瞬时错误不静默切换。
- **成本估算**：`.env` 用 `PRICING_OVERRIDES`（`{"模型": [输入价, 输出价]}`，USD/M tokens）提供核验过的价格。没有配置价格时显示“未定价”，部分模型有价时标记 partial；估算不等于供应商账单。

## 评测与可观测性

- **任务观测**：在「工程中心 → 部署与观测」按任务类型、渠道、执行路径、终态与实际负载筛选。页面区分排队、执行、飞书投递、数据库锁等待与节点就绪等待。具备完整记录的 DAG 可查看执行关键链。
- **业务回放**：`scripts/eval_business.py --with-report` 覆盖固定口径快查、客户州报告和连续修订。`--dataset-version` 与 `--start-state` 用于标记可匹配的输入快照和冷热状态。相同条件的评测批次可从「工程中心 → 质量评测」查看。
- **评测范围**：隔离环境用于回归工具契约、权限与故障处理。真实模型评测需配置提供商。延迟下降与 Token 节省需用同快照、模型、预算及并发条件的实际回放验证。
- **检索质量评测**：`src/retrieval_evals.py` 提供 recall@k / MRR / nDCG@k 指标；`tests/evals/retrieval_cases.json` 为标注用例（query + 期望片段子串）。`tests/test_retrieval_evals.py` 在 pytest 中作为回归门禁（本地确定性 embedder；本机 Ollama 可达时自动追加 bge-m3 加强门禁）。对真实 KB 运行：`.\.venv\Scripts\python.exe scripts/eval_retrieval.py --cases 你的用例.json [--min-recall 0.9 --min-mrr 0.8]`，不达标退出码为 1。
- **LLM-as-judge**：`src/llm_judge.py` 评审最终回答的 faithfulness（0-10）、编造风险与具体问题；仅在 `scripts/eval_live.py --judge` 显式启用（调用配置的模型服务，可能产生费用），可用 `JUDGE_MODEL` 指定评审模型。
- **OpenTelemetry 追踪**：在 `.env` 设置 `OTEL_EXPORTER_OTLP_ENDPOINT`（或 `OTEL_ENDPOINT`）后，每次任务导出一条完整 trace（`task.execute` → 派发 → Agent/工具/沙箱 span），OTLP/HTTP 协议，可接 Langfuse / Jaeger / 任意 OTLP Collector。不设置时为零开销 no-op；span 只携带白名单结构字段，不导出提示词与数据。依赖见 `pyproject.toml` 的 `[observability]` 可选组。

## Docker Compose 整栈部署（可选）

```powershell
# 沙箱镜像仍需先构建一次
docker build --pull=false -t ds-analysis:local -f docker/Dockerfile docker
docker compose up -d --build   # API + Worker，复用宿主机 PostgreSQL 18
```

界面同为 <http://127.0.0.1:8000/>。先停止本地服务，避免两套协调器共用目录。默认通过 `host.docker.internal` 连接本机 PostgreSQL/Ollama；容器需获数据库连接许可。只有 Worker 挂载 Docker socket；分析沙箱通过命名卷子目录获得选定文件。Windows 需 Docker Desktop。镜像源可通过 NODE_IMAGE、PYTHON_IMAGE、DOCKER_CLI_IMAGE 构建参数覆盖。

## 五阶段工程升级与演示

实施说明、前端操作、验证边界与恢复方式见 [工程升级实施与演示指南](docs/工程升级实施与演示指南.md)。工作台新增“工程中心”：能力状态、质量评测、指标口径、用户与空间、部署与观测。

首次启用平台需先停止服务，运行 `.venv/Scripts/python.exe scripts/setup_platform.py`，再启动。它增量创建独立 schema/账号并迁移旧元数据，保留旧文件；默认所有者初始凭据仅写入本机 `.runtime/project-upgrade-20261104/local-owner-credentials.txt`。启用后需要登录，PostgreSQL 成为元数据权威源。

离线基准 100 条是组件回归成绩，不代表模型问答准确率。临时工作区默认隔离 `.env`、禁用平台数据库与远程嵌入；数据库集成测试使用显式启用的一次性测试库。本地门禁 `scripts/ci.ps1` 默认执行后端和前端单元测试。

## 七角色 DAG 工作流

在本机 `.env` 设置 `WORKFLOW_V2_ENABLED=true`，重启 API 和 Worker 后，新复杂任务通过“主控 → 规划 → 按需检索/SQL/统计 → 校验 → 报告”执行。默认最多 8 个业务节点、2 个并行专家、12 次模型尝试；单指标和已有报告局部修订继续使用快速路径。新增角色的独立模型可用 `PLANNER_MODEL`、`RETRIEVER_MODEL`、`SQL_ANALYST_MODEL`、`VERIFIER_MODEL` 配置，留空沿用对应主控/分析模型。

任务检查面板显示节点依赖、状态、尝试和预算，并按需读取指标证据。重新运行时，系统只复用输入、授权和实现指纹均有效的完成节点，并重新执行校验与报告。检查点按业务节点保存。跨物理机接管请对照专项演练的前提与验证范围。 [多 Worker 验收](docs/多Worker租约_实现与故障验收.md)

无付费模型的合成文件契约对照：

```powershell
.venv\Scripts\python.exe scripts/eval_workflows.py --variant dag --max-cases 5
.venv\Scripts\python.exe scripts/eval_workflows.py --variant legacy --max-cases 5
```

这些成绩验证工具与工作流契约，不表示真实模型准确率。真实模型需显式增加 `--live`，仅在隔离目录使用合成文件，按每任务预算调用已配置服务商。说明、实现边界与验收记录见 [七 Agent 实施指南](docs/七Agent工作流_实施与验收.md)。

## 故障排查

| 现象 | 核对位置 |
| --- | --- |
| 网页无法访问 | 核对启动所选端口及 `/api/v1/ready`，检查 `.runtime/api.stderr.log` |
| 任务一直排队 | 核对 `/api/v1/health` 的 Worker 状态，检查 `.runtime/worker.stderr.log` |
| 模型调用失败 | 核对本机 `.env` 中的提供商、模型名和鉴权配置，查看任务的失败阶段 |
| SQL 查询提示无权访问 | 在「工程中心 → 用户与空间」检查来源和表授权，再查看「指标口径」的发布状态 |
| 飞书没有收到回复 | 确认连接器在线、已绑定正确账号，检查应用发布范围和受理记录 |
| 飞书报告已生成但附件未送达 | 核对附件上传权限是否生效、文件是否超过 30 MB。权限恢复后可按版本重新领取 |
| 飞书输入框上方仍是旧菜单 | 确认开发后台发布的是含新菜单的版本，等待菜单刷新后重新打开机器人会话 |

## 许可证

项目原创代码采用 [MIT](LICENSE)。第三方技能保留其 Apache-2.0 / MIT 等原许可证，详见 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)。外部模型服务和数据集的使用条款需分别遵守。
