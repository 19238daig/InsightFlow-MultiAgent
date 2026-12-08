# DS Project 与大厂 AI 应用开发实习岗位匹配审查及改进方案

**审查日期**　2026-12-07（北京时间）
**审查对象**　InsightFlow MultiAgent（当前仓库，`b005170` 及工作区改动）
**岗位依据**　[《中国互联网大厂「AI 应用开发」方向在校生实习岗位汇总》](AI应用开发实习岗位汇总.md)：百度 13 个、腾讯 6 个、网易 4 个，共 23 个可逐字核对的岗位
**审查方式**　通读架构文档与核心模块；核对评测脚本、基准配置和已有评测结果；复跑 4 个关键测试文件（35 项全部通过）。未新增真实模型实验，未做压力测试和线上验证。

> 结论中的“契合度”是依据岗位原文与代码证据做出的主观工程判断，不是招聘方的正式评分。学历、毕业届别、到岗时间仍需单独核对。

---

## 一、结论

**一句话定位：这是一个“工程完成度明显高于普通课程项目”的 Agent 应用系统，适合主投 AI 应用开发、Agent 后端、应用全栈、RAG 工程和 Agent 评测方向；不适合作为大模型算法、后训练、多模态、强化学习岗位的主项目。**

### 1.1 按岗位族给出的判断

| 岗位族 | 代表岗位 | 契合度 | 判断依据 |
| --- | --- | ---: | --- |
| AI 应用开发 / Agent 应用 | 腾讯 AI 应用工程师、百度智能体应用开发 J99649 | **高（约 85%）** | 多 Agent 编排、工具调用、记忆、RAG、评测、前后端交付都有真实实现 |
| Agent 平台 / Harness | 百度 Agent Harness J107644、网易云音乐 Agent 方向 79643 | **较高（约 70%）** | 有沙箱、状态机、检查点、预算、上下文裁剪；缺“面向 Agent 实验”的 harness 与失败重试/复现报告 |
| Agent 评测 | 百度 Agent 评测算法 J106616 | **较高（约 75%）** | 评测框架、指标口径、LLM-as-judge、检索指标齐全；但真实模型的语义质量结果尚未落成可引用报告 |
| 应用后端 / 全栈 | 百度全栈 J107162、大模型应用后端 J101073、网易全栈 79144 | **高（约 85–90%）** | FastAPI、React 19 + TypeScript、SSE、Docker、CI、MCP、多 Worker 租约 |
| RAG 工程 | 腾讯 AI 应用/全栈、百度 J99649 | **中高（约 70%）** | 混合检索、RRF、重排、切片评测、引用与权限校验完整；缺 PDF/扫描件解析，语料规模偏小 |
| 大模型算法 / 后训练 | 百度 J100925、J99230、网易有道 65260 | **中低（约 40–50%）** | Python 与评测能力可迁移；但无 PyTorch 训练、SFT/DPO/GRPO、vLLM/DeepSpeed 证据 |
| 多模态 / RL / 代码智能体架构 | 百度 J104536、J107371、J101404、J100658 | **低（约 20–30%）** | 项目没有多模态、强化学习、大规模训练或推理优化实现 |

### 1.2 最关键的三个缺口

1. **真实模型质量评测没有闭环成“可引用数字”。** 现有 Agent 指标来自 `offline_worker_stub`（替身执行），`live` 口径的幻觉率仍为 N/A。招聘方最关心的“你怎么证明回答是对的”，目前只能讲机制，不能给出真实模型成绩。
2. **RAG 不支持 PDF/复杂文档，语料规模小。** 岗位原文反复要求“文档解析、分块、向量化、检索排序”的完整链路；当前知识层主要覆盖 CSV/Excel/HTML，代码中未见 PDF 解析依赖。
3. **Prompt 工程与 Agent Harness 缺少可复现实验。** Prompt 文件存在，但没有版本化 A/B 与指标对照；有 Deep Agents 的 `HarnessProfile`，但没有“批量重试、固定种子、轨迹归档、可复现报告”的实验 harness。

### 1.3 什么时候可以开始投

**现在就可以投应用工程类岗位。** 项目已经足够支撑一轮 30 分钟的项目深挖；先完成 P0 中的“真实模型评测报告”和“PDF 入库”两项，投递材料的说服力会明显提升。算法类岗位建议先完成 P1 的 LoRA SFT 与 vLLM 推理实验，再决定是否主投。

---

## 二、岗位要求画像

对 23 个岗位的职责与要求原文做关键词统计（同一岗位只计一次）：

| 能力簇 | 出现比例 | 岗位原文中的典型表述 | 对项目的含义 |
| --- | ---: | --- | --- |
| Agent / 智能体 | 82% | 理解 Planning、Memory、Tool Use、Reflection；设计可评测、可运维的 Agent 系统 | 项目的核心叙事应与岗位原文对齐，而不是只讲“数据分析工作台” |
| 评测 / 评估 | 55% | Agent 评测、benchmark 构建、效果评估闭环；百度设独立评测岗 | 评测必须从“有框架”升级为“有真实模型结果和失败归因” |
| PyTorch | 41% | 算法岗默认要求，部分接受 PaddlePaddle | 当前项目无训练代码，是算法岗的硬缺口 |
| Prompt / 提示词工程 | 36% | 设计系统提示词、工具描述，并用评测集和调用日志验证优化效果 | 有 Prompt 文件不等于有 Prompt 工程证据 |
| RAG / 检索增强 | 36% | 文档解析、分块、向量化、检索排序、引用溯源 | 链路完整，但文档类型和语料规模不足 |
| 工程化 / 部署 | 36% | Docker、K8s、vLLM、FastAPI，强调“从实验到生产” | Docker/FastAPI 强；K8s、vLLM 缺 |
| Python | 32% | 算法与后端默认语言 | 强 |
| 微调 / SFT / DPO / GRPO | 32% | 算法岗常见，应用岗多为加分项 | 硬缺口 |
| 多模态 | 32% | 多模态 Agent、多模态大模型调优 | 硬缺口 |
| AI 编程工具 | 32% | Cursor / Claude Code / Codex 从加分变要求 | 仓库无法自证，需要单独准备材料 |
| LangChain / LangGraph / AutoGen | 27% | 明确要求“有实际搭建经验” | LangGraph + Deep Agents 是强项 |
| 强化学习 | 23% | PPO / GRPO / RLHF，集中在 Agentic RL | 硬缺口 |

**这批评岗的共同变化**：从“会调 API、能跑 demo”转向“能参与构建可评测、可运维的 Agent 系统”。项目正好踩在这个变化上，但证据链还差最后一段。

---

## 三、项目现有能力盘点（代码核对）

| 能力 | 当前实现 | 证据位置 | 面试时可以怎么讲 |
| --- | --- | --- | --- |
| 多 Agent 编排 | 默认三角色（主控 / 分析 / 报告）由 Deep Agents 驱动；启用 `WORKFLOW_V2_ENABLED` 后，LangGraph 调度七角色 DAG（主控、规划、检索、SQL 分析、Python 统计、校验、报告） | [agents.py](../src/agents.py) · [workflows/runtime.py](../src/workflows/runtime.py) · [roles/registry.py](../src/roles/registry.py) | 讲清“什么时候用固定 DAG、什么时候用开放式工具循环”，以及为什么默认保留三角色 |
| 任务规划 | 规划节点只能提交受校验的 `PlanSpec`：节点类型、依赖、发布顺序、授权引用都受限；最多 8 个业务节点、2 个并行专家 | [workflows/contracts.py](../src/workflows/contracts.py) · [workflows/runtime.py](../src/workflows/runtime.py) | 这是“受约束规划”，不是让模型自由生成任意执行图 |
| 工具调用与权限 | 类型化工具；角色工具白名单强制过滤；工具边界校验输入、授权、取消和预算 | [roles/registry.py](../src/roles/registry.py) · [agents.py](../src/agents.py) | 可以讲“工具权限是代码边界，不是提示词建议” |
| 记忆 | 四层记忆：会话元数据、结构化档案、近期摘要、滑动窗口；偏好带生效日期、版本、更正记录；Agentic Memory 可主动查历史规则与流程 | [agentic_memory.py](../src/agentic_memory.py) · [memory.py](../src/memory.py) · [docs/agentic-memory.md](agentic-memory.md) | 重点讲“记忆中的事实如何回到数据库/权限重新核验”，避免把记忆当真相 |
| 反思与校验 | 七角色中的 verifier 节点读取已登记指标、来源哈希和硬规则；失败可定点修复，但修复次数受限；应用层强制校验决定能否交付 | [workflows/verification.py](../src/workflows/verification.py) · [workflows/runtime.py](../src/workflows/runtime.py) | 讲“模型自评不替代程序校验”，以及修复预算如何防止无限循环 |
| 沙箱与执行 | Python 在 Docker 中执行：`--network none`、`--read-only`、`--cap-drop ALL`、非 root、资源限制 | [execution.py](../src/execution.py) | 与百度 Harness、网易云音乐的沙箱要求直接对应 |
| 上下文控制 | 按角色裁剪工具菜单；长对话用确定性摘要中间件保留完整需求与证据引用；预算预留/结算，未知用量按估算计 | [agent_optimization.py](../src/agent_optimization.py) · [workflows/budget.py](../src/workflows/budget.py) | 讲清“裁剪工具是为了省 Token，不是权限边界”；未知用量不当作 0 |
| RAG 全链路 | BM25 + 向量检索 + RRF 融合 + 可选 cross-encoder 重排；不可变索引代际、索引哈希、变更文件的 delta 关键词回退；返回前重新校验文件权限与版本 | [retrieval.py](../src/retrieval.py) · [backends.py](../src/backends.py) · [knowledge_index.py](../src/knowledge_index.py) · [reranker.py](../src/reranker.py) | 讲“为什么用 RRF 而不是直接相加余弦与 BM25 分数”，以及索引变更时如何避免脏读 |
| 检索评测 | Recall@K、MRR、nDCG@K；支持子串标注与分级 qrels；开发/验证/留出集划分 | [retrieval_evals.py](../src/retrieval_evals.py) · [acceptance_suite.py](../src/acceptance_suite.py) | 有真实数字可讲，见下方“已有评测证据” |
| Agent / 质量评测 | `QualityReport` 强 schema：分母、覆盖率、pass@3、失败码、Token/成本覆盖状态；故障注入；LLM-as-judge（faithfulness、fabrication） | [quality_eval.py](../src/quality_eval.py) · [llm_judge.py](../src/llm_judge.py) · [scripts/eval_quality.py](../scripts/eval_quality.py) | 讲“缺测就标缺测，不用 0 或通过代替未知” |
| 可观测性 | 任务事件账本、SSE 进度、排队/执行/首进度/首内容计时、按角色与调用统计 Token、按配置单价估算成本、OpenTelemetry/OTLP 导出 | [telemetry.py](../src/telemetry.py) · [tracing.py](../src/tracing.py) · [task_stream.py](../src/task_stream.py) | 能从一条慢任务下钻到排队、模型或工具 |
| 语义与数据治理 | 指标目录、Ontology、结构化 `SemanticQuery` 编译为参数化只读 SQL；订单/支付/商品分粒度预聚合；口径发布双审与版本哈希 | [semantic_query.py](../src/semantic_query.py) · [semantic_governance.py](../src/semantic_governance.py) · [docs/ARCHITECTURE.md](ARCHITECTURE.md) | 这是很多学生项目没有的“业务语义层”，适合投企业知识库/数据 Agent |
| 应用交付 | FastAPI + React 19 + TypeScript 5.9 + Vite；工作台、任务时间线、报告预览、工程中心；MCP stdio 与带 JWT 鉴权的 Streamable HTTP；飞书机器人 | [src/api.py](../src/api.py) · [frontend/package.json](../frontend/package.json) · [mcp_server.py](../src/mcp_server.py) | 可以讲“同一套任务服务复用于网页、飞书、MCP 三个入口” |
| 可靠性与运维 | 任务账本、取消/超时/重试、LangGraph 检查点（SQLite/PostgreSQL）、多 Worker 租约、fencing token、持久预算；CI 覆盖后端、前端、浏览器 | [workflows/checkpoints.py](../src/workflows/checkpoints.py) · [leases.py](../src/leases.py) · [.github/workflows/ci.yml](../.github/workflows/ci.yml) | 讲“接管后旧执行为什么不能覆盖新结果” |
| Skills | 项目维护的只读 SKILL.md，按角色原生 pinned skill 加载，记录 sha256；技能不授予新工具或数据权限 | [skills.py](../src/skills.py) · [skills/](../skills/) | 与百度对 Skills 的要求直接对应 |

### 3.1 已有评测证据（可直接引用）

| 证据 | 结果 | 适用范围 |
| --- | --- | --- |
| 知识库切片配对实验 `kb-20261204-v2` | 留出集 50 题：scoped MRR@6 从 47.92% 提升到 89.58%；hybrid 证据 Recall@6 从 52.08% 提升到 86.25%，完整命中@6 从 40.00% 提升到 77.50%；226 次真实模型问答，410,455 Token | 合成制度语料，同一生成模型，锁定文件与通用混合两条检索路径 |
| 父子切片对照 `kb-parent-child-20261204` | 8 道分层抽样问答：样本级正确率 87.50% → 100.00%，事实幻觉率 7.69% → 0.00% | 样本量小，报告中已注明只用于定位问题 |
| 质量评测 `quality-20261206-evaluation` | agent_success 93.33%（56/60）、clarification 55.56%（5/9）、pass@3 95.83%（23/24）；scoped 证据完整命中 100%（36/36），hybrid 33.33%（12/36） | **Agent 指标是 offline_worker_stub，不是真实模型**；live 幻觉率为 N/A |
| 三角色 / 五角色 / 七角色对照 | 历史批次 3 道合成题各跑 3 次：三者均 3/3；三次合计 Token 分别约 37,980 / 142,330 / 153,083 | 样本仅 3 题，只能说明“简单任务下多角色更贵”，不能证明多 Agent 更优 |
| 测试与 CI | 仓库含 662 个测试函数；本次复跑 `test_retrieval`、`test_quality_eval`、`test_agent_boundaries`、`test_workflow_contracts` 共 35 项，全部通过（28.62 秒） | 本地 Windows + Python 3.13 |

### 3.2 一个需要主动说明的弱点

`scripts/eval_full.py` 的 SQL 判分在检查指标外，还会调用 `score_scalar`；后者只要回答里“任意一个数字”等于真值就算通过（[business_evals.py:27-31](../src/business_evals.py#L27-L31)）。旧审查记录曾构造出假阳性案例。**建议在 P0 中先用反例回归确认是否仍存在**，再决定是否把“目标指标必须由指定指标键绑定”写成硬条件。面试时主动讲这个问题，比被面试官问出来更好。

---

## 四、逐项匹配矩阵

评级口径：**强**＝有完整实现且有可复现证据；**中**＝有实现但覆盖或证据不足；**弱**＝只有零散实现或间接相关；**缺**＝未实现。

| # | 岗位要求 | 项目现状 | 评级 | 主要缺口 |
| ---: | --- | --- | :---: | --- |
| 1 | Agent 编排 / Planning | 三角色 + 七角色 DAG，规划结果受 schema 与依赖校验 | 强 | 规划节点是“提交 DAG”，不是开放式长程规划；可在面试中解释取舍 |
| 2 | Tool Use / 函数调用 | 类型化工具、角色白名单、参数校验、预算与取消 | 强 | 无 |
| 3 | Memory | 四层记忆、生效日期、更正链、跨会话查证 | 强 | 缺少“记忆投毒/错误记忆”的对抗测试 |
| 4 | Reflection / 自我校验 | verifier 节点 + 硬规则 + 有限修复；LLM-as-judge 可显式启用 | 强 | 没有“反思前后”的质量对照数据 |
| 5 | 多 Agent 协作 | 主控委派、专家节点、并行限制、共享预算 | 强（实现）/ 中（收益证据） | 3/5/7 角色对照样本太少，无法证明净收益 |
| 6 | Agent Harness / 沙箱 | Docker 沙箱、检查点、取消、重试、预算；Deep Agents `HarnessProfile` | 中 | 缺实验级 harness：批量重复、固定输入、轨迹归档、复现报告 |
| 7 | 上下文压缩 / compaction | 确定性摘要中间件、按角色裁剪工具、证据引用保留 | 中 | 缺“压缩前后 Token 与质量”的量化对照 |
| 8 | RAG 全链路 | 解析（CSV/Excel/HTML）→ 切片 → 嵌入 → 混合召回 → 重排 → 引用 | 中高 | **不支持 PDF/扫描件**；语料仅 24 份合成文档级别；无 OCR/复杂表格 |
| 9 | Prompt 工程 | 7 个角色 Prompt、技能 Prompt、工具描述 | 弱 | 无版本化、无 A/B、无“Prompt 改动 → 指标变化”案例 |
| 10 | 评测体系 | 质量报告 schema、场景划分、pass@3、故障注入、检索指标、LLM-judge | 强（机制）/ 中（真实结果） | Agent 质量指标是替身执行；缺真实模型语义质量报告 |
| 11 | 可观测性 / 成本 | 事件账本、SSE、分阶段计时、Token/成本、OTel/OTLP | 强 | 无 |
| 12 | 后端服务 | FastAPI、任务队列、Worker、租约、幂等、取消/重试 | 强 | 无 |
| 13 | 前端全栈 | React 19 + TypeScript + Vite + TanStack Query + Zustand + Ant Design | 强 | 无节点编辑器/React Flow，但仅网易全栈岗明确要求 |
| 14 | 部署 / 运维 | Docker、Compose、CI、多 Worker 同机故障演练 | 中 | 无 K8s、无跨机共享存储验证、无正式压测 |
| 15 | 模型训练 / 微调 | 无 | 缺 | 无 PyTorch 训练、SFT/LoRA/DPO/GRPO、数据配比与训练评测 |
| 16 | 推理优化 | 无 | 缺 | 无 vLLM/SGLang、量化、吞吐/延迟对照 |
| 17 | 多模态 | 无 | 缺 | 无图像/图表/表格理解，无 VLM 调用 |
| 18 | 强化学习 | 无 | 缺 | 无 PPO/GRPO/RLHF |
| 19 | Agent 安全 | DAG 契约、预算、取消、权限、越权拒绝有测试 | 中 | 无提示词注入、RAG 投毒、工具滥用、记忆污染的专项测试 |
| 20 | 真实用户验证 | 合成数据、合成题集、离线回放 | 弱 | 无真实用户、无采纳率/完成时长/满意度 |
| 21 | AI 编程工具 | 仓库无法自证 | 弱 | 需要单独准备“用 Claude Code / Cursor 完成过什么”的材料 |

---

## 五、缺口详解

### 5.1 证据缺口：有实现，但拿不出结果

#### （1）真实模型质量评测

- **现状**：`quality-20261206-*` 的 Agent 指标标记为 `offline_worker_stub`；`live` 口径的 `current_hallucination` 等全部为 N/A。`eval_quality.py --live` 已有可运行路径（`portfolio-v1.live_cases` 12 题 + 合成业务题），但已提交的结果仍是替身执行；`eval_live.py --judge` 已实现，缺的是面向答案层评审的 live 用例文件与运行记录。
- **影响**：岗位中 55% 提到评测。面试官会追问“你的 Agent 准确率是多少、错在哪、怎么归因”。目前只能回答“评测框架支持”，说服力不足。
- **最低可交付**：20–30 条真实模型用例，覆盖单指标、文件分析、SQL、RAG 制度问答、澄清、报告生成；输出逐题结果、失败码、Token、延迟、judge 分数；报告明确分母与缺测。

#### （2）多 Agent 收益证据

- **现状**：三角色是默认路径；五/七角色可开关；历史对照只有 3 道题。
- **影响**：腾讯、百度多个岗位要求“理解多 Agent 协作”，但更想听“什么时候不该用多 Agent”。没有配对实验，容易被认为“为了多 Agent 而多 Agent”。
- **最低可交付**：20 道以上分层任务，同模型、同数据、同预算，三角色 vs 七角色配对；报告正确率、必要澄清、引用正确、P50/P95、每成功任务 Token；给出“按任务类型路由”的结论。

#### （3）Prompt 版本化与 A/B

- **现状**：`config/prompts/*.txt` 有 7 个角色 Prompt，但没有版本号、变更记录或指标对照。
- **影响**：36% 的岗位要求 Prompt 工程。只展示 Prompt 文本，无法证明“你能用评测验证 Prompt 改动”。
- **最低可交付**：固定 20 题，比较 v1 与 v2 两个 Prompt；报告通过率、澄清率、平均 Token、失败案例；保留 diff 与运行配置。

#### （4）上下文压缩效果

- **现状**：`ContextPolicyMiddleware` + `deterministic_summary` 已实现，但没有量化“省了多少 Token、损失了多少质量”。
- **影响**：百度 Harness 岗明确要求“上下文交接与 compaction”。这是可以讲深的技术点。
- **最低可交付**：10 组长对话，分别关闭/开启压缩；报告输入 Token、首 token 延迟、答案正确率、证据引用完整率。

### 5.2 能力缺口：需要新增实现

#### （5）PDF / 复杂文档 RAG

- **现状**：代码中未见 `pypdf`、`pdfplumber` 等依赖；知识层主要覆盖 CSV/Excel/HTML。
- **影响**：RAG 岗位原文反复出现“文档解析”，企业知识库场景几乎默认 PDF。当前链路会被认为“只做过结构化文件”。
- **建议实现**：PDF 文本层解析 + 页码/段落定位；扫描件走 OCR（可选）；表格优先保留结构；切片与引用要能回到页码。用 10–20 份真实版式 PDF 做召回评测。

#### （6）模型训练 / 后训练

- **现状**：无训练代码、无 PyTorch 依赖、无数据标注与训练脚本。
- **影响**：41% 岗位要求 PyTorch，32% 要求 SFT/DPO/GRPO。应用岗可作加分项，算法岗是硬门槛。
- **建议实现**：不要泛泛做“微调一个大模型”。选一个窄任务，例如“指标选择 / 工具调用参数生成 / 答案忠实度”，用 Qwen2.5-1.5B 或 7B + LoRA；固定训练/验证/留出集；报告 base vs SFT 的任务成功率、格式合法率、幻觉率、显存与耗时。若时间允许，再做一版 DPO 偏好优化。

#### （7）推理服务与优化

- **现状**：只调用外部 OpenAI 兼容接口，没有本地推理服务。
- **影响**：36% 岗位提到部署/推理；算法岗常问 vLLM、吞吐、显存。
- **建议实现**：用 vLLM 部署基座与 LoRA adapter，比较吞吐、P50/P95、首 token 延迟、显存；再做一版 4-bit 量化对照。哪怕数据规模小，也要有方法和口径。

#### （8）多模态

- **现状**：无图像输入、无 VLM、无图表理解。
- **影响**：32% 岗位涉及多模态。若主投多模态 Agent，需要独立项目；若投应用岗，可作为加分。
- **建议实现**：给报告图表增加“截图问答”能力：用户上传图表截图，VLM 提取趋势/极值，再与结构化结果交叉校验。关键不是调 VLM，而是“视觉结论如何被证据校验”。

#### （9）Agent 安全

- **现状**：已有 DAG 契约、预算、取消、越权拒绝、沙箱隔离测试；但没有提示词注入、RAG 投毒、工具滥用、记忆污染。
- **影响**：网易智企有专门的 Agent 安全实习岗；其他岗位也越来越重视。
- **建议实现**：构造 20 条攻击样例（文档内注入、工具参数越权、伪造系统指令、记忆投毒），记录攻击成功率与防御后的成功率；防御包括来源隔离、工具白名单、输出校验、记忆写入审批。

#### （10）真实用户验证

- **现状**：合成数据、合成题、离线回放。
- **影响**：多数应用岗会问“有没有真实用户/真实业务反馈”。
- **建议实现**：3–5 位有表格分析经验的试用者，完成 3 类任务；记录完成时长、人工修订次数、是否采纳；明确标注为“小规模试点”，不要包装成线上指标。

### 5.3 表达缺口：项目本身能打，但叙事没对准岗位

1. **项目名和 README 的定位是“数据分析工作台”，岗位关键词是“AI 应用 / Agent”。** 建议在 README 顶部增加一段“岗位能力映射”：Agent 编排、RAG、评测、可观测性分别对应哪些模块，让招聘方 30 秒内看到匹配点。
2. **没有“个人贡献边界”。** 如果项目大量使用 AI 辅助或参考了上游框架，需要准备一页贡献说明：哪些模块由你主导、关键决策是什么、失败过什么、如何修复。招聘方对“AI 生成的项目”警惕度在上升。
3. **AI 编程工具的使用没有证据。** 32% 岗位明确要求 Cursor / Claude Code / Codex。建议单独写一页“AI 辅助开发记录”：用它完成了哪些重构、如何验证、哪些地方它错了。

---

## 六、改进路线图

按“对投递命中率的提升 / 投入时间”排序。工期为个人开发估算，不含模型实验排队和试用者招募。

### P0：1–2 周内完成，直接提升应用岗命中率

| 顺序 | 任务 | 目标岗位 | 具体做法 | 验收标准 | 估算 |
| ---: | --- | --- | --- | --- | ---: |
| P0-1 | **真实模型质量评测闭环** | 所有 Agent / 评测岗 | 新建 `config/benchmarks/live-quality-v1.json`（20–30 题，覆盖单指标、文件、SQL、RAG、澄清、报告）；用 `scripts/eval_quality.py --live --rag-live` 与 `scripts/eval_live.py --judge` 各跑一轮；把逐题结果、失败码、Token、延迟、judge 分数写入 `docs/` | 一份可复现报告：固定用例、模型、数据、预算；明确分母与缺测；至少 3 个失败案例的归因与修复记录 | 2–3 天 |
| P0-2 | **修正判分假阳性** | 评测岗 | 用旧审查中的两个反例回归 `scripts/eval_full.py` / `src/business_evals.py`；把“目标指标必须由指定指标键绑定”写成硬条件；补回归测试 | 两个反例均判失败，正确对照仍通过；CI 增加该回归 | 1 天 |
| P0-3 | **PDF / 复杂文档入库** | RAG、知识库、Agent 应用 | 增加 PDF 解析（`pypdf`/`pdfplumber`），保留页码、段落、表格结构；引用可回到页码；用 10–20 份真实版式 PDF 建评测集 | 新语料上 Recall@6、MRR、引用准确率有报告；权限与版本校验不退化 | 2–3 天 |
| P0-4 | **Prompt 版本化 + A/B** | Prompt / Agent 应用 | 建立 `config/prompts/versions/` 与变更记录；写 `scripts/eval_prompt_ab.py`，固定 20 题比较两个版本 | 报告通过率、澄清率、Token、失败案例；能讲清“为什么 v2 更好/更差” | 1–2 天 |
| P0-5 | **Agent Harness 最小实现** | 百度 Harness、网易云音乐 | 写 `scripts/agent_harness.py`：批量运行、失败重试、固定输入/种子、轨迹归档、断点续跑、生成可复现报告 | 同一命令重复运行结果可复现；失败样本有轨迹；报告含版本指纹 | 2 天 |
| P0-6 | **README 岗位映射 + 贡献说明** | 所有岗位 | README 顶部加“能力 → 模块 → 证据”表；新增 `docs/portfolio/contributions.md` 与 `docs/portfolio/demo-runbook.md` | 招聘方 3 分钟内能定位到 Agent/RAG/评测证据；贡献边界清楚 | 1 天 |

**P0 完成后的投递材料**：一份真实模型评测报告、一份 PDF RAG 报告、一份 Prompt A/B 报告、一份 3 分钟演示脚本。

### P1：2–4 周，补齐算法 / 评测 / 安全岗

| 顺序 | 任务 | 目标岗位 | 具体做法 | 验收标准 | 估算 |
| ---: | --- | --- | --- | --- | ---: |
| P1-1 | **LoRA SFT 窄任务** | 百度 J100925/J99230、网易有道 65260 | 选“指标选择 / 工具调用参数生成”任务；构造 1–2k 条训练数据；Qwen2.5-1.5B/7B + PEFT/LoRA；固定训练/验证/留出 | base vs SFT：任务成功率、JSON 合法率、幻觉率、显存/耗时；训练脚本与配置可复现 | 5–7 天 |
| P1-2 | **vLLM 推理服务** | 算法 / 工程化岗位 | 用 vLLM 部署基座与 LoRA；比较吞吐、P50/P95、首 token、显存；可选 4-bit 量化 | 一张对照表 + 复现命令；说明瓶颈与取舍 | 3–4 天 |
| P1-3 | **多 Agent 消融** | 腾讯 / 百度 Agent 岗 | 20+ 道分层任务，三角色 vs 七角色配对；固定模型、数据、预算 | 正确率、澄清率、引用正确率、P50/P95、每成功任务 Token；给出路由建议 | 3–5 天 |
| P1-4 | **Agent 安全专项** | 网易智企 Agent 安全 | 20 条攻击样例：文档注入、工具越权、伪造指令、记忆投毒；实现来源隔离、工具白名单、输出校验、记忆审批 | 攻击成功率前后对照；失败案例与修复记录 | 3 天 |
| P1-5 | **多模态加分项** | 多模态 Agent 岗 | 报告图表截图问答：VLM 提取趋势/极值，再与结构化结果交叉校验 | 20 张图表问答集；视觉结论与结构化结果一致率；错误归因 | 4–5 天 |
| P1-6 | **小规模用户试点** | 所有应用岗 | 3–5 位试用者，3 类任务；记录完成时长、修订次数、采纳状态 | 试点报告，明确样本量与局限；不包装成线上指标 | 3–5 天 + 招募 |

### P2：差异化，不急于做

| 任务 | 价值 | 估算 |
| --- | --- | ---: |
| MCP 客户端联调（Claude Desktop / Cursor） | 直接对应“工具生态 / MCP”要求；已有服务端，补客户端演示即可 | 1 天 |
| K8s 部署 + Locust 压测 | 对应部署/容量要求；但学生项目优先级低于评测与 RAG | 3–5 天 |
| 演示视频 + 一页纸项目说明 | 提升投递转化率；比继续加功能更划算 | 1–2 天 |
| 开源仓库整理（Issue 模板、贡献指南、Release） | 对应“开源贡献/独立开源项目”加分项 | 1–2 天 |

---

## 七、简历与面试表述

### 7.1 可以写的三条（按岗位选择）

> **Agent 后端**　基于 Deep Agents + LangGraph 构建多 Agent 数据分析工作台：主控委派、受约束 DAG 规划、SQL/Python 工具沙箱、结果校验与检查点恢复；以共享预算和角色工具白名单约束模型行为。

> **RAG 与评测**　实现 BM25 + 向量 + RRF + cross-encoder 重排的混合检索，索引代际不可变、返回前重新校验权限与版本；在 50 题留出集上，scoped MRR@6 从 47.92% 提升到 89.58%，hybrid 完整命中@6 从 40.00% 提升到 77.50%。

> **应用全栈**　FastAPI + React 19 + TypeScript 交付工作台，SSE 推送任务进度；同一任务服务复用于网页、飞书与 MCP 三个入口；Docker 沙箱隔离生成代码，CI 覆盖后端、前端与浏览器验收。

### 7.2 不要写的（容易被追问穿）

- 不要写“线上用户 / 生产流量 / 满意度提升”——目前只有合成数据与离线回放。
- 不要写“支持 PDF / 扫描件”——当前代码没有 PDF 解析。
- 不要写“完成模型微调 / RLHF”——没有训练代码。
- 不要写“多 Agent 比单 Agent 效果更好”——现有对照只有 3 题，结论不成立。
- 不要写“准确率 93%”——那是替身执行的 Agent 契约通过率，不是真实模型语义正确率。

### 7.3 面试优先准备的三问

1. **为什么用多 Agent，而不是一个 Agent 加工具？** 用三角色/七角色对照数据回答；承认“简单任务多角色更贵”，说明按任务类型路由的规则。
2. **怎么保证回答里的数字是对的？** 讲指标绑定、程序校验、来源哈希、权限复核；再讲一个真实失败案例和修复。
3. **RAG 效果怎么评估？** 讲 Recall@K/MRR/nDCG 的区别、qrels 标注、开发/留出划分、索引变更时的回归；承认当前语料规模与 PDF 缺口。

---

## 八、投递优先级

| 优先级 | 岗位 | 理由 | 投递前建议补齐 |
| --- | --- | --- | --- |
| 第一梯队 | 腾讯 AI 应用工程师、Agent 开发工程师、AI 全栈工程师 | 技术栈与项目几乎逐项对应；日常实习面向全体在校生 | P0-1、P0-6 |
| 第一梯队 | 百度智能体应用开发 J99649、全栈 J107162、大模型应用后端 J101073 | RAG、Agent、FastAPI/React、SSE 都是项目强项 | P0-1、P0-3 |
| 第一梯队 | 网易全栈（AI 工作流画布）79144 | React/TS + Python/FastAPI + Agent 工具调用高度匹配；注意 2027/2028 届限制 | P0-6 |
| 第二梯队 | 百度 Agent Harness J107644、网易云音乐 Agent 79643 | 沙箱、状态管理、上下文、预算匹配；缺实验 harness | P0-5 |
| 第二梯队 | 百度 Agent 评测 J106616 | 评测框架与指标匹配；注意 2028 届及以后硕博限制 | P0-1、P0-2 |
| 第三梯队 | 百度大模型算法 J100925/J99230、网易有道 65260 | 应用与评测能力可迁移；训练侧证据不足 | P1-1、P1-2 |
| 不建议主投 | 百度 Agentic RL J107371、代码智能体架构 J101404、多模态 J104536、代码智能体 J100658 | 需要 RL/大规模训练/多模态/推理优化，项目无对应证据 | 先做独立专项 |

**投递前必须核对**：毕业时间是否落在岗位允许区间；每周到岗天数与连续时长；是否要求线下。多数岗位写的是“每周 4 天以上、连续 3–6 个月”。

---

## 九、两周执行清单

| 天 | 任务 | 产出 |
| --- | --- | --- |
| D1 | 回归判分反例；修正 `score_scalar` 的假阳性路径 | 回归测试 + 修复提交 |
| D2–D3 | 建 20–30 题真实模型用例；跑 `eval_quality --live --rag-live` 与 `eval_live --judge` | `docs/eval-live-YYYYMMDD.md` |
| D4–D5 | PDF 解析与页码引用；建 10–20 份 PDF 评测集 | PDF RAG 评测报告 |
| D6 | Prompt 版本化 + A/B 脚本 | Prompt A/B 报告 |
| D7 | Agent Harness 批量运行与轨迹归档 | `scripts/agent_harness.py` + 示例报告 |
| D8 | README 岗位映射、贡献说明、3 分钟演示脚本 | 投递材料第一版 |
| D9–D10 | 按第一梯队岗位改写简历；准备三问答案 | 简历 + 面试提纲 |
| 可选 | 开始 P1-1 LoRA SFT 数据构造 | 训练数据与基线脚本 |

**完成 P0 后，这个项目对应用工程类岗位的支撑已经足够；算法类岗位再投入 2–3 周补 SFT 与推理实验。**

---

## 十、审查边界与已知局限

- 本次只审查当前仓库的代码、配置、已有评测结果和测试；没有新增真实模型调用，没有做压力测试、跨机部署或线上流量验证。
- 岗位样本只有 23 个，且集中在百度、腾讯、网易，统计比例只反映这批岗位的倾向，不宜外推为全行业规律。
- 已有评测数字均来自报告中注明的运行口径；`offline_worker_stub` 与 `live` 不可混用。
- 招聘信息时效性强，投递前请以企业官网最新岗位为准。
- 本审查与 2026-11-26 的 [DS Studio 项目审查与改进方案](DS-Studio_AI应用开发求职项目审查与改进方案.md) 互补：旧文侧重工程质量与评测缺陷，本文侧重岗位匹配与投递证据链。

## 附录：关键证据索引

| 主题 | 文件 |
| --- | --- |
| 岗位汇总与统计 | [AI应用开发实习岗位汇总.md](AI应用开发实习岗位汇总.md) |
| 十层架构 | [ARCHITECTURE.md](ARCHITECTURE.md) |
| Agent 编排与工具 | [src/agents.py](../src/agents.py) · [src/agent_runtime.py](../src/agent_runtime.py) · [src/roles/registry.py](../src/roles/registry.py) |
| 七角色 DAG | [src/workflows/runtime.py](../src/workflows/runtime.py) · [src/workflows/scheduler.py](../src/workflows/scheduler.py) · [src/workflows/budget.py](../src/workflows/budget.py) |
| 检查点与租约 | [src/workflows/checkpoints.py](../src/workflows/checkpoints.py) · [src/leases.py](../src/leases.py) |
| 检索与索引 | [src/retrieval.py](../src/retrieval.py) · [src/backends.py](../src/backends.py) · [src/knowledge_index.py](../src/knowledge_index.py) · [src/reranker.py](../src/reranker.py) |
| 检索评测 | [src/retrieval_evals.py](../src/retrieval_evals.py) · [tests/evals/retrieval_cases.json](../tests/evals/retrieval_cases.json) |
| 质量评测 | [src/quality_eval.py](../src/quality_eval.py) · [src/llm_judge.py](../src/llm_judge.py) · [scripts/eval_quality.py](../scripts/eval_quality.py) |
| 记忆 | [src/agentic_memory.py](../src/agentic_memory.py) · [docs/agentic-memory.md](agentic-memory.md) |
| MCP / Skills | [src/mcp_server.py](../src/mcp_server.py) · [src/skills.py](../src/skills.py) |
| 可观测性 | [src/telemetry.py](../src/telemetry.py) · [src/tracing.py](../src/tracing.py) |
| 语义层 | [src/semantic_query.py](../src/semantic_query.py) · [src/semantic_governance.py](../src/semantic_governance.py) |
| 评测结果 | [config/benchmarks/results/](../config/benchmarks/results/) |
| CI | [.github/workflows/ci.yml](../.github/workflows/ci.yml) |