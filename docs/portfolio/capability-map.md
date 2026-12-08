# 岗位能力映射

面向 AI 应用开发 / Agent 应用 / 应用全栈 / RAG 工程 / Agent 评测实习岗位。每一行都能在 3 分钟内从“关键词”走到“代码 + 命令 + 证据”。

| 岗位关键词 | 项目模块 | 可核对的证据 | 演示动作 | 对应岗位举例 |
| --- | --- | --- | --- | --- |
| Agent 编排 | [src/agents.py](../../src/agents.py)、[src/workflows/](../../src/workflows/) | 默认三角色；可选七角色 DAG；节点依赖、并行上限、检查点 | 提一个复杂问题，展开“本轮协作”时间线 | 腾讯 Agent 开发、百度智能体应用开发 |
| Planning | [src/workflows/contracts.py](../../src/workflows/contracts.py)、[src/workflows/runtime.py](../../src/workflows/runtime.py) | `PlanSpec` 校验节点类型、依赖、授权引用；最多 8 个业务节点 | 打开任务检查面板，指出规划节点与依赖 | 百度 Agent Harness |
| Tool Use | [src/roles/registry.py](../../src/roles/registry.py)、[src/execution.py](../../src/execution.py) | 角色工具白名单；Docker 沙箱 `--network none`、`--cap-drop ALL` | 展示主控/分析/报告角色不同的工具菜单 | 腾讯 Agent、百度应用开发 |
| Memory | [src/agentic_memory.py](../../src/agentic_memory.py)、[docs/agentic-memory.md](../agentic-memory.md) | 四层记忆；偏好带生效日期、版本、更正链；跨会话查证 | “请记住：报告默认用 HTML” → 新会话验证 | 百度 AI Agent、网易 Agent |
| Reflection / 校验 | [src/workflows/verification.py](../../src/workflows/verification.py) | verifier 节点读取已登记指标、来源哈希和硬规则；有限修复 | 展示一次校验失败与定点修复 | 百度 Harness、Agent 评测 |
| RAG 全链路 | [src/retrieval.py](../../src/retrieval.py)、[src/backends.py](../../src/backends.py)、[src/pdf_ingest.py](../../src/pdf_ingest.py) | BM25 + 向量 + RRF + 重排；PDF 页码引用；不可变索引代际 | 上传 `config/benchmarks/fixtures/pdf/after-sales-policy.pdf`，问条款并点引用 | 腾讯 AI 应用、百度 J99649 |
| RAG 评测 | [src/retrieval_evals.py](../../src/retrieval_evals.py)、[docs/eval/pdf-rag-20261207.md](../eval/pdf-rag-20261207.md) | 12 题 PDF 检索：Recall@3 1.00、MRR 0.92、nDCG@3 0.94 | 运行 `scripts/eval_pdf_retrieval.py` | RAG 工程、Agent 应用 |
| Agent 评测 | [src/quality_eval.py](../../src/quality_eval.py)、[src/llm_judge.py](../../src/llm_judge.py) | 质量报告 schema、分母/覆盖率、pass@3、失败码、LLM-as-judge | 打开工程中心“质量评测”，讲一次失败归因 | 百度 Agent 评测、所有 Agent 岗 |
| 真实模型评测 | [scripts/run_live_eval.py](../../scripts/run_live_eval.py)、[config/benchmarks/live-quality-v1.json](../../config/benchmarks/live-quality-v1.json) | 25 条答案级用例；文件、RAG、澄清、报告；judge 统计 | 运行 `run_live_eval.py --prepare`，打开生成的报告 | 所有应用开发岗 |
| Prompt 工程 | [src/prompt_loader.py](../../src/prompt_loader.py)、[config/prompts/versions/](../../config/prompts/versions/) | 版本化 Prompt；任务级 `prompt_version`；A/B 脚本 | 对比 v1/v2 报告，讲一次改动与指标变化 | 腾讯 AI 应用、百度 J99649 |
| Agent Harness | [scripts/agent_harness.py](../../scripts/agent_harness.py) | manifest 指纹、attempts JSONL、轨迹归档、断点续跑、失败码 | 跑 `--dry-run`，再展示一次 resume | 百度 Harness、网易云音乐 |
| 可观测性 | [src/telemetry.py](../../src/telemetry.py)、[src/tracing.py](../../src/tracing.py) | 排队/执行/首进度分段计时；Token/成本覆盖；OTel/OTLP | 打开任务详情，区分排队与执行耗时 | 所有应用岗 |
| 后端服务 | [src/api.py](../../src/api.py)、[src/services.py](../../src/services.py)、[src/jobs.py](../../src/jobs.py) | FastAPI、任务队列、取消/重试、幂等、多 Worker 租约 | 提交后取消再重试，展示状态一致 | 百度应用后端、应用全栈 |
| 前端全栈 | [frontend/](../../frontend/) | React 19 + TypeScript + Vite + SSE + 工程中心 | 走完“提问 → 进度 → 报告 → 修订” | 网易全栈、腾讯 AI 全栈 |
| MCP / Skills | [src/mcp_server.py](../../src/mcp_server.py)、[src/skills.py](../../src/skills.py) | FastMCP stdio + Streamable HTTP；角色技能 pinned 且记录 sha256 | 用 MCP 客户端调用 `query_metric` | 腾讯财经线、百度 Agent |
| 语义与治理 | [src/semantic_query.py](../../src/semantic_query.py)、[src/semantic_governance.py](../../src/semantic_governance.py) | 指标目录、Ontology、参数化只读 SQL、口径双审与版本哈希 | 从报告结论追到指标定义与发布版本 | 企业知识库、数据 Agent |
| 可靠性 | [src/leases.py](../../src/leases.py)、[src/workflows/checkpoints.py](../../src/workflows/checkpoints.py) | 租约、fencing token、检查点、持久预算 | 讲一次双 Worker 接管与旧执行隔离 | 百度应用后端 |

## 30 秒版本

如果招聘方只看一段话：

> 我构建了一个基于 Deep Agents + LangGraph 的多 Agent 数据分析工作台：主控负责路由与委派，七角色 DAG 负责规划、检索、SQL/Python 分析和校验；工具权限由代码白名单约束，生成代码在禁网 Docker 沙箱中执行。知识层支持 BM25 + 向量 + RRF + 重排和 PDF 页码引用；评测层有真实模型用例、LLM-as-judge、检索指标和可断点续跑的 Agent Harness。前端是 React + TypeScript，后端是 FastAPI，任务通过 SSE 推送进度。

## 证据边界

- 已有真实模型结果：知识库切片实验、PDF 检索实验、25 条答案级 live 评测、10 条 Prompt A/B、缩减规模多 Agent 消融。
- 仍受限：复杂跨源报告用例在 16 次模型调用内未完成，七角色 DAG 已进入但两版均失败；不能据此声称多 Agent 更优。
- 不声称：线上用户、真实业务流量、模型微调、多模态、K8s 部署。
