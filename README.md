# InsightFlow MultiAgent

多 Agent 数据分析工作台，基于 **Deep Agents、LangGraph、FastAPI、React / TypeScript**。工作台界面名称为 DS Studio。

通过对话分析本机 CSV、Excel、静态 HTML 或已授权 PostgreSQL 数据，生成带 SVG 图表的 HTML / Excel 报告，并保留连续修订版本。

## 能力

- 七角色按需编排：主控、规划、检索、SQL 分析、Python / 统计分析、校验、报告。类型化 DAG 最多 8 个业务节点、2 个并行专家，支持有界修复。
- SQL 与 Python 工具隔离，来源授权、只读 SQL 策略、文件版本与产物哈希检查，结论绑定已登记指标。
- PostgreSQL / SQLite 官方检查点，按已完成业务节点恢复；校验和报告发布重新执行。
- 可选 PostgreSQL 多 Worker 租约，支持会话互斥、过期接管、fencing token、执行目录隔离与持久预算。
- 后台知识索引、混合检索、可选本地重排、记忆有效期及来源执行校验。
- JWT / RBAC 保护的 MCP 资源服务器、HTTP / stdio 接口、SSE 进度与 OTLP 观测。
- 独立 HTTPS 合成演示、只读访客、任务配额、完整备份和新卷恢复。

项目包含源码、配置模板、合成测试用例和带许可证的上游技能参考。**不包含个人密钥、真实数据集、聊天历史、报告产物、数据库备份、本机模型实验结果或旧 Git 历史。**

## 快速开始

要求 Python 3.11–3.13、Node.js 22.12+、Docker。数据库分析可选；交互式模型任务需要自行配置兼容 OpenAI Chat Completions 的模型服务。

```powershell
git clone https://github.com/19238daig/InsightFlow-MultiAgent.git
cd InsightFlow-MultiAgent
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.lock
Copy-Item .env.example .env
```

在本机 `.env` 设置 `API_KEY`、`BASE_URL` 与模型名称。保持该文件不被 Git 跟踪。

```powershell
docker build -t ds-analysis:local -f docker/Dockerfile docker
cd frontend
npm ci
npm run build
cd ..
powershell -ExecutionPolicy Bypass -File scripts/start.ps1
```

打开 <http://127.0.0.1:8000>。默认本地模式关闭账号平台；对外服务应启用平台身份、授权、HTTPS 和网络限制。

macOS / Linux 可在两个终端分别运行 `.venv/bin/python -m uvicorn src.api:app --host 127.0.0.1 --port 8000` 与 `.venv/bin/python worker.py`。

## 无付费模型的 HTTPS 演示

```powershell
docker build -f docker/Dockerfile.app -t ds-studio-app:local .
docker build -f docker/Dockerfile.sandbox-cached -t ds-analysis:local .
.\.venv\Scripts\python.exe scripts/demo_stack.py init --directory .runtime/demo --project insightflow-demo --port 18443 --worker-mode leased --replicas 2
.\.venv\Scripts\python.exe scripts/demo_stack.py up --directory .runtime/demo
.\.venv\Scripts\python.exe scripts/demo_stack.py check --directory .runtime/demo
```

该环境自动生成合成数据、随机账号密码和本地测试证书，默认不配置模型密钥。账号为 `demo_owner` / `demo_viewer`，生成的密码只保存在本机 `.runtime/demo/demo.env`。本地证书不会自动安装到系统信任库。

## 验证

```powershell
powershell -ExecutionPolicy Bypass -File scripts/ci.ps1
# 或使用跨平台分批入口：
python scripts/test_batches.py --output .runtime/quality-check
cd frontend
npm run typecheck
npm test
npm run build
```

原生 PostgreSQL 集成测试从 PATH 或 `POSTGRES_BIN` 查找工具。没有本机工具时，部分原生检查会跳过或提示配置要求。真实重排检查仅在显式设置 `RERANKER_MODEL_PATH` 时执行。真实模型实验必须显式运行相应脚本，可能产生服务商费用；合成组件回归不代表业务模型准确率。

GitHub Actions 的结果以该仓库当前提交的实际运行记录为准。

## 文档

- [架构与恢复边界](docs/ARCHITECTURE.md)
- [部署、租约与备份恢复](docs/DEPLOYMENT.md)
- [评测与开发](docs/EVALUATION.md)
- [隐私与发布规则](docs/PRIVACY.md)
- [数据库迁移说明](db/README.md)
- [安全说明](SECURITY.md)

## 许可

原创代码使用 [MIT](LICENSE)。第三方技能保留各自的许可证，见 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)。上游设计参考 CSV 属于公开参考资料，并非用户分析数据集。
