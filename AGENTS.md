# AGENTS.md

本文件面向在本仓库工作的 AI Agent。目标不是重复 README，而是说明**改代码时必须遵守的边界、现有架构和验证方式**。以实际代码、配置和测试为准；不要凭空引入新技术栈。

## 1. 项目定位

InsightFlow（仓库名 `InsightFlow-MultiAgent`，Python 包名 `ds-project`）是一个本地优先的多 Agent 数据分析工作台：

- 用户通过 React 工作台、飞书机器人或 MCP 提交自然语言分析请求。
- FastAPI 受理后写入任务账本，由独立 Worker 执行；API 请求内不跑 Agent 循环。
- Deep Agents 负责默认三角色（主控 / 分析 / 报告）；可选 LangGraph 七角色 DAG 处理复杂任务。
- 知识库支持混合检索（BM25 + 向量 + RRF）、可选重排、PDF 页码引用和递归/语义切片。
- 结果必须经过指标绑定、来源授权、报告校验后才能交付。

## 2. 技术栈与依赖边界

### 后端

- Python 3.11–3.13，依赖锁定在 `requirements.lock` 和 `pyproject.toml`。
- FastAPI 0.159.1 + Uvicorn；Pydantic v2 / pydantic-settings。
- Deep Agents 0.7.30 + LangGraph 1.2.16；LangChain 1.4.7；`langchain-text-splitters` 1.2.0。
- PostgreSQL（psycopg 3 / pglast）、SQLite、`sqlite-vec`。
- 数据处理：pandas、openpyxl、xlrd、pypdf、pdfplumber、BeautifulSoup。
- 可选：sentence-transformers（重排）、OpenTelemetry、lark-oapi（飞书）。

### 前端

- React 19.3 + TypeScript 5.9 + Vite 8。
- TanStack Query（服务端状态）、Zustand（本地状态）、Ant Design 6、React Router 7。
- Vitest + Testing Library + Playwright。
- API 类型由 OpenAPI 生成到 `frontend/src/shared/api/generated.ts`。

### 不要擅自引入

- 不要为了一个功能新增第二套 Agent 框架（如 Agno、AutoGen）、第二套向量库（FAISS/Chroma/Milvus）、第二套前端状态库或 UI 框架。
- 不要替换现有 sqlite-vec 索引、BM25/RRF、Docker 沙箱、任务账本和权限边界。
- 新增依赖必须同时更新 `pyproject.toml` 和 `requirements.lock`，并运行 `pip check`；前端依赖以 `frontend/package-lock.json` 为准。

## 3. 目录与核心模块

```text
src/
  api.py                 FastAPI 入口、路由、错误信封、SSE
  services.py            会话、上传、提交、取消、重试
  jobs.py                Worker 调度、任务分发、执行边界
  agents.py              Deep Agents 三角色、工具、报告/分析主链路
  agent_runtime.py       单任务账本、预算、授权、分析记录
  workflows/             LangGraph 七角色 DAG、调度、检查点、预算
  roles/registry.py      角色与工具白名单（代码强制，不是提示词）
  backends.py            KnowledgeService：混合检索、RAG 适配、引用
  kb_chunking.py         语义/递归/固定切片与原文偏移
  langchain_rag/         LangChain Document/Retriever/递归切分适配
  vector_index.py        sqlite-vec 向量索引、embedding cache
  knowledge_index.py     不可变索引代际、manifest、后台构建
  retrieval.py           自研 BM25 与 RRF
  reranker.py            可选 bge-reranker-v2-m3 cross-encoder
  data.py                CSV/Excel/HTML/MD/TXT 解析与分析
  pdf_ingest.py          PDF 文本/表格解析、页码定位
  database/              只读 PostgreSQL、AST 策略、查询快照
  semantic*.py           指标目录、Ontology、结构化查询、发布治理
  memory.py              角色经验记忆
  agentic_memory.py      四层记忆、生效日期、跨会话查证
  reporting.py           HTML/Excel 报告、指标绑定、版本与修订
  quality_eval.py        质量报告 schema、分母/覆盖率
  retrieval_evals.py     Recall/MRR/nDCG
  llm_judge.py           LLM-as-judge（仅显式评测）
  telemetry.py / tracing.py  用量、阶段计时、OpenTelemetry
  channels/feishu/       飞书长连接、卡片、附件、去重
  mcp_server.py          FastMCP stdio/Streamable HTTP
frontend/src/
  app/                   路由与页面骨架
  features/              conversation/datasets/engineering/memory/reports/tasks
  shared/api/            API client、生成类型、共享类型
  shared/ui.tsx          通用 UI
config/
  metrics/               指标定义与 Ontology
  prompts/               角色 Prompt；versions/ 为版本化 Prompt
  benchmarks/            合成评测用例、Harness 配置与结果
  database/              数据库说明与配置
tests/                   pytest 后端测试与评测门禁
frontend/tests/          Vitest/Playwright 测试
```

## 4. 必须遵守的架构边界

1. **API 不跑 Agent**：`src/api.py` 只做校验、鉴权、任务提交/查询/SSE。重活交给 `Services` / Worker。
2. **权限在应用层**：文件、数据库、知识库、记忆、报告读取都要在服务层重新核验；不要只依赖模型提示词或前端隐藏。
3. **数值必须可追溯**：回答/报告中的数字必须绑定已登记指标、SQL 快照或完整结果；不要从预览/表格行推断统计结论。
4. **SQL 只读**：只允许单条 SELECT，经过 `src/database/policy.py` 的 AST 检查和只读身份；不要绕开 `DatabaseService` 直接执行 SQL。
5. **代码执行只走沙箱**：生成/执行的 Python 必须走 `DockerExecutor`（禁网、只读、非 root）；不要改成宿主机 `exec`。
6. **索引不可变**：知识库索引按 generation/manifest 发布；修改切片/embedding 必须让签名变化并重建，不要原地改旧索引。
7. **引用不丢字段**：检索结果必须保留 `file_id`、`hash`、`location`、`source_start`、`source_end`；LangChain `Document` 转换不得丢 metadata。
8. **报告先校验后发布**：报告结论、指标引用、来源哈希、版本保留由 `reporting.py` / `workflows/verification.py` 校验；不要跳过校验直接写文件。

## 5. Python / 后端规范

- 使用类型注解；新增数据结构优先用 Pydantic `BaseModel`，契约类保持 `extra='forbid'`（见 `src/schemas.py`、`src/workflows/contracts.py`）。
- 业务错误用 `StoreError(message, status, code)`；API 统一返回：
  `{"code": "...", "message": "...", "request_id": "...", "details": ...}`。
- 标识符必须经过 `identifier()`；文件路径必须经过 `Store.safe_path()`，不要拼接用户输入路径。
- 文件内容/版本用 `file_hash()`；任务、分析、产物通过 `Store` 注册，不要直接写 `state/` 或 `report/`。
- 不吞异常；`except Exception` 只在不影响交付的降级路径使用，并记录/降级原因。
- 不新增阻塞式模型调用到请求处理线程；模型调用统一走 `src/llm.py` 的配置、超时和 fallback。
- 修改 Prompt 时优先放 `config/prompts/versions/` 并通过 `src/prompt_loader.py` 读取；不要只改运行时 Prompt 而无版本记录。
- 修改 RAG 时通过 `KnowledgeService.retrieve()` / `retriever()`；`RAG_ENGINE=native|langchain` 只切适配层，权限、索引、引用仍留在应用层。

## 6. 数据库规范

- 业务数据源只读；身份由 `src/database/connection.py` 的 `SOURCES` 和 `.env` 配置决定。
- 查询必须使用参数化 `$1, $2`；禁止字符串拼接用户输入。
- 只允许 `SelectStmt`；禁止 DDL/DML、`SELECT INTO`、行锁、递归 CTE、未列入白名单的函数/类型/schema。
- 结果必须登记为快照/产物；完整结果、SQL、参数、哈希和权限指纹要可追溯。
- 平台元数据在 `ds_platform`，LangGraph 检查点在 `ds_checkpoints`；迁移放 `db/migrations/`，不要手改运行库 schema。
- 多 Worker 租约模式要求平台 PostgreSQL + PostgreSQL checkpoints；不要在不满足条件时强行开启。

## 7. API 设计规范

- 路由统一前缀 `/api/v1`；新增接口放 `src/api.py` 或对应 `register_*` 模块。
- 请求/响应使用 `src/api_contracts.py` 中的 Pydantic 模型；未知字段默认拒绝。
- 状态码：创建 `201`，异步受理 `202`，删除 `204`，校验失败 `422`，权限 `403`，冲突 `409`，未配置/依赖不可用 `503`。
- 异步任务接口返回 `task_id`；客户端通过 `/tasks/{id}`、`/tasks/{id}/events`、`/tasks/{id}/stream` 读取，不阻塞等待。
- 上传前校验文件名、扩展名、大小和魔数；只允许 `storage.FILE_TYPES` 中的类型。
- 前端 API 调用统一走 `frontend/src/shared/api/client.ts`；类型从 `generated.ts` 使用，不要手写重复类型。
- 改 API 后运行：
  ```powershell
  .\.venv\Scripts\python.exe scripts/export_openapi.py
  cd frontend
  npm run generate:api
  npm run typecheck
  ```

## 8. 前端规范

- 代码放在 `frontend/src/features/<feature>/`；跨功能组件放 `shared/`。
- 服务端状态用 TanStack Query，本地 UI 状态用 Zustand；不要在组件里散落全局可变状态。
- 所有请求走 `shared/api/client.ts`，保留 `credentials: 'include'` 与 `Idempotency-Key` 约定。
- TypeScript 严格模式；`npm run typecheck` 必须通过。
- 样式优先 CSS Modules / 现有类；不要引入新的 CSS 框架或组件库。
- 新增交互要有 Vitest/RTL 测试；关键流程用 Playwright；E2E 使用隔离 API/Worker，不调用付费模型。
- 不提交 `frontend/dist/`、`test-results/`、`playwright-report/`、`openapi.json`。

## 9. 测试与验证

提交前至少运行与改动相关的测试；涉及公共契约、权限、RAG、报告或数据库时运行更大范围：

```powershell
# 后端
.\.venv\Scripts\python.exe -m pytest -q

# 本地质量门禁（后端分批 + 前端 typecheck/unit/build）
powershell -ExecutionPolicy Bypass -File scripts/ci.ps1

# 前端
cd frontend
npm run typecheck
npm test
npm run build
npm run test:e2e
```

约定：

- 测试使用临时工作区和合成数据；不要依赖真实用户文件、密钥或线上服务。
- 真实模型调用只允许显式 `--live` / `--judge` 入口；不要在默认测试里调用付费模型。
- RAG/切片改动至少覆盖：原文偏移、页码、权限/过期 hash、索引重建；并跑 `scripts/eval_retrieval.py` 或 `scripts/eval_pdf_retrieval.py` 对照。
- 评测数字必须带运行口径（live / stub / synthetic）、分母和失败样本；不要把单次结果写成普遍结论。

## 10. 敏感配置与禁止修改

### 不要提交

- `.env`、`.env.*`（`.env.example` 除外）、`config/feishu.env.example` 之外的真实飞书配置。
- `KB/`、`input/`、`datasets/`、`data/`、`state/`、`memory/`、`report/`、`script_output/`、`.runtime/`、数据库备份。
- API key、数据库密码、JWT 私钥、`.pem`/`.key`、真实用户数据。
- `frontend/dist/`、测试产物、`openapi.json`。

### 未经确认不要改

- `src/database/policy.py` 的 SQL 白名单/只读策略、`src/execution.py` 的沙箱限制、`src/platform_api.py` 的鉴权。
- `requirements.lock`、`frontend/package-lock.json`、`docker/requirements.lock` 的版本，除非同时说明依赖变更并验证。
- `config/metrics/` 的已发布指标口径、`db/migrations/` 的既有迁移；口径变更应走版本/发布流程。
- `config/prompts/` 直接覆盖；优先新增版本并用评测对照。
- `.github/workflows/ci.yml` 的质量门禁；不要通过删测试、跳过测试或放宽断言来变绿。

### 环境变量

只改本机 `.env`，不改仓库中的真实值；`.env.example` 只提供名称、注释和空值。关键变量：

`DS_WORKSPACE`、`API_KEY`、`BASE_URL`、`MAIN_MODEL`、`ANALYST_MODEL`、`REPORT_MODEL`、`DB_*`、`PLATFORM_*`、`WORKFLOW_V2_ENABLED`、`WORKER_MODE`、`EMBEDDING_BACKEND`、`OLLAMA_*`、`RERANKER_MODEL_PATH`、`RAG_ENGINE`、`KB_CHUNK_STRATEGY`、`FEISHU_*`、`OTEL_*`、`LLM_FALLBACKS`、`PRICING_OVERRIDES`。

## 11. 代码修改流程

1. 先读相关模块、测试和文档；确认现有边界，不凭猜测改行为。
2. 做最小改动；新增能力优先适配层/配置开关，不重写主链路。
3. 同时补测试：成功、失败、权限、边界；涉及前端补类型检查和 UI 测试。
4. 运行针对性测试，再运行受影响范围的测试；公共改动跑全量。
5. 检查 `git diff`，确认没有密钥、数据文件、运行产物和无关格式化。
6. 行为/API/配置变化同步更新 `README.md`、`docs/ARCHITECTURE.md` 或相关方案文档。
7. 汇报改动、测试结果、未验证项和风险；不要声称未运行的测试已通过。

## 12. 待确认事项

以下信息在当前仓库中没有唯一、可验证的结论，修改前先与维护者确认：

- Python 格式化/静态检查的最终标准：存在 `.ruff_cache`，但 `pyproject.toml` 未固定 ruff/black 配置。
- 前端是否长期不引入 ESLint：当前只有 Prettier 脚本，没有 ESLint 配置/依赖。
- 生产多用户鉴权、HTTPS 与多租户隔离：`SECURITY.md` 明确当前是本地单用户工作台，生产化方案未落地。
- 跨物理机共享存储、租约与故障恢复：目前只有同机双实例验收，跨机需单独验证。
- 飞书真实租户/应用权限与客户端版本：连接器有模拟与本地验收，真实租户仍需实测。
- 包名 `ds-project` 与产品名 InsightFlow 的最终命名统一。
- `config/benchmarks/results/` 中哪些历史结果应长期随仓库发布；当前保留合成评测汇总，不含私人数据。