# 智能客服项目与大厂 AI 应用开发实习匹配审查

审查日期为 2026 年 12 月 7 日（北京时间）。项目为 **售后协作台 · Aftercare Agent Desk**，源码位于 `E:\smart-cs-multi-agent`。岗位范围沿用上一份调研，重点使用小红书、百度、字节的官方职位正文或公开索引，以及美团官方列表。其他岗位按原调研的来源等级使用。匹配度只评价项目证据，学历、毕业届别、到岗时间和实时投递状态需要单独确认。 [招聘调研](互联网大厂AI应用开发实习招聘与任职要求.md) · [客服项目 README](../../smart-cs-multi-agent/README.md)

## 一、结论

**这个项目可以作为 AI 应用开发实习的主项目。** 最能说明能力的是一条完整的售后业务链路：用户查询订单和政策，系统核对身份、展示引用、生成退款申请草稿，经过用户确认及必要审批后写入工单，并保留可复查的回执。另有商品说明书自助和人工转接场景。足够支撑 AI 应用全栈、Agent 后端、企业知识库岗位的项目讨论。退款办理的交付范围是申请、审批和工单登记。 [业务流程](../../smart-cs-multi-agent/README.md) · [事务执行](../../smart-cs-multi-agent/src/smart_cs/services/execution.py)

- **按工程匹配优先投**小红书 Agent 创新工具（23027）、百度 Agent 应用开发（J105397）、小红书 Agent 产品研发（20736）、百度 AI Agent 开发（J106681）。 [小红书 23027](https://job.xiaohongshu.com/campus/intern/position/23027) · [百度 J105397](https://talent.baidu.com/jobs/detail/INTERN/83a5dbcc-48a6-4356-b6d6-b4da9f0a2528) · [小红书 20736](https://job.xiaohongshu.com/campus/intern/position/20736) · [百度 J106681](https://talent.baidu.com/jobs/detail/INTERN/162291c8-43e8-4cc0-9c96-3fb0a7ebb720)
- **按业务领域优先看**美团「大模型应用实习生（服务智能）」。售后办理、人机协作和效果评估与团队方向贴合。具体岗位如果主要承担模型后训练，需要拿出单独的 SFT 或 RL 实验。 [美团官方岗位列表](https://zhaopin.meituan.com/web/campus?jfJgList=11001_1100105)
- **最值得补的是证据闭环**。优先完成独立盲审、用同一入口重做架构对照，再用可复现的演示和受控试用证明服务体验。当前的语义层、记忆、工具、检索、审计和持久化任务已经有工程实现，可以直接用于解释设计取舍。

## 二、逐岗位对照

| 岗位 | 项目匹配度 | 当前可用的证据 | 最值得补的证据 |
| --- | --- | --- | --- |
| 小红书 Agent 创新工具 23027 | 高 | React/TypeScript 与 FastAPI API、SSE、可恢复对话、角色工作台、引用和审批反馈 | 可供面试官复现的项目版本、三分钟演示、本人负责的模块、真实使用中发现并修正的一处交互问题。官网岗位要求每周 5 天、至少 4 个月。 [官方 JD](https://job.xiaohongshu.com/campus/intern/position/23027) |
| 小红书 Agent 产品研发 20736 | 高 | LangGraph 状态编排、上下文、检查点、权限、审批和业务工具审计；用户可查看本轮协作 | 展示一次掉线回连和一次提交后恢复，说明「回放历史事件」和「从检查点续跑」的区别。受控业务工具可作为权限设计证据，通用代码执行沙箱需另举例。官网岗位要求每周至少 4 天、至少 3 个月。 [官方 JD](https://job.xiaohongshu.com/campus/intern/position/20736) |
| 百度 Agent 应用开发 J105397 | 高 | 文档入库、版本管理、BGE/pgvector、原文引用、工作流状态、候选集与机器评分 | 完成独立标注和答复复核，展示「检索命中但回答失真」的归因，以及一条用户反馈进入评测的记录。 [官方 JD](https://talent.baidu.com/jobs/detail/INTERN/83a5dbcc-48a6-4356-b6d6-b4da9f0a2528) |
| 百度 AI Agent 开发 J106681 | 高 | Python、LangGraph、四层记忆、业务工具契约、分角色用量与任务预算、真实模型对照 | 将一个可复用售后流程做成有版本和测试的 Skill。补同入口性能对照与 trace 诊断，能讲清缓存、上下文预算、并行限制和真正的 KV Cache 优化各自在哪里。 [官方 JD](https://talent.baidu.com/jobs/detail/INTERN/162291c8-43e8-4cc0-9c96-3fb0a7ebb720) |
| 美团 服务智能 | 业务高度匹配，算法证据有限 | 意图识别、售后政策、订单、审批、转人工和业务回执，可以演示客服是否解决了实际诉求 | 补满意度、验证后的解决率、交接质量及复开率。若投后训练侧，另外准备可复现的训练数据、基线和留出集结果。官方列表与异期同名 JD 的条件需分别核对。 [官方列表](https://zhaopin.meituan.com/web/campus?jfJgList=11001_1100105) |
| 百度 Agent 工程师 J107185 | 较高 | 有基线和配对评测、分场景机器断言以及失败案例 | 补独立人工评分一致性、样本划分和统计解释；固定样本的离线配对实验可用于解释假设，线上 A/B 需要用户分流和实际结果。 [官方 JD](https://talent.baidu.com/jobs/detail/INTERN/48d0f3a9-e643-41c6-849f-1d2a4fcd5772) |
| 字节 TikTok A187533A | 应用工程较高，平台与算法部分匹配 | 工具、记忆、RAG、PostgreSQL/Redis、评测与任务治理 | 补标准 MCP 客户端联调或 Skill 工程证据，能讲清预定义状态图和 ReAct 循环如何选。分布式容量与 SFT/RL 需要独立证据。该 ByteIntern 要求 2026 年 9 月至 2027 年 8 月毕业。 [官方 JD 索引](https://careers.larksuite.com/campus/position/7644766035905136901/detail) |
| 小红书 AI Coding 19021、字节抖音 AI 创作 | 部分匹配 | 工具编排、任务状态和评测经验有迁移价值 | 岗位偏代码库理解与工程验证。若主投，另做一个小型代码仓库任务，让 Agent 同时处理依赖定位、构建和测试结果，避免改造客服主链路来凑专项。字节抖音岗位正文为公开镜像。 [小红书官方 JD](https://job.xiaohongshu.com/campus/intern/position/19021) · [字节调研来源](互联网大厂AI应用开发实习招聘与任职要求.md) |
| 阿里穿戴 Agent、快手主站大模型应用 | 部分匹配 | 记忆、知识检索、服务化和全栈交付有直接对应 | 阿里方向缺语音/多模态、端云与弱网体验证据。快手方向缺多模态模型、在线推理或训练证据，并需确认镜像中标注的学历门槛。 [岗位来源与核验口径](互联网大厂AI应用开发实习招聘与任职要求.md) |
| 腾讯、京东 | 暂无岗位级判断 | 智能客服、知识库与 AI 平台方向可沿用本项目案例 | 上一轮仅核验官方入口。找到具体 JD 后再判断语言、学历和职责要求。 [腾讯招聘](https://join.qq.com/) · [京东校招](https://campus.jd.com/) |

## 三、代码能证明什么

| 能力 | 已核对的实现 | 面试时的准确说法 |
| --- | --- | --- |
| Agent 编排与后端 | LangGraph 显式状态图由意图路由、知识检索、工单处理、合规审查四角色和 Supervisor 协作。任务层维护依赖与状态。PostgreSQL 保存检查点，持久化执行器负责领取任务、续跑和取消，API 支持回读和 SSE。 | 可以讲工作流式多 Agent、受控任务拆解、幂等和恢复。不要把工作流路由称为开放式 ReAct，也不必把 Supervisor 或记忆节点算成额外的 LLM 角色。 [状态图](../../smart-cs-multi-agent/src/smart_cs/agents/supervisor.py) · [任务调度](../../smart-cs-multi-agent/src/smart_cs/services/tasks.py) · [运行 API](../../smart-cs-multi-agent/src/smart_cs/api/runs.py) · [持久化执行器](../../smart-cs-multi-agent/src/smart_cs/durable/executor.py) |
| 安全办理与语义 | 订单、工单、退款资格等有业务目录和参数契约。确认、审批与真实事务分开。执行时核对业务事实和权限，保存可幂等读取的回执。 | 可用退款申请解释模型建议到确定性写入的边界。已经有适合客服领域的业务语义层，岗位调研中未见必须建设独立图数据库或通用本体的要求。 [语义契约](../../smart-cs-multi-agent/src/smart_cs/semantic/contracts.py) · [审批服务](../../smart-cs-multi-agent/src/smart_cs/services/approvals.py) · [执行服务](../../smart-cs-multi-agent/src/smart_cs/services/execution.py) |
| 知识与记忆 | BGE-M3、pgvector、可选混合检索与重排、权限及政策版本过滤、原件回链。四层记忆有显式偏好、近期摘要和状态查证。 | 可以讲条款级切片、授权检索和对话记忆，说明记忆中的工单线索如何回到数据库验证。检索排序、证据真的进入模型、回答得到证据支持，各自需要不同指标。 [检索架构](../../smart-cs-multi-agent/docs/architecture.md) · [切片验证](../../smart-cs-multi-agent/docs/rag-chunking-evaluation.md) · [记忆设计](../../smart-cs-multi-agent/docs/agent-memory.md) |
| 评测、可观测与交付 | 有真实模型候选运行、独立盲审流程、模型与工具调用账本、成本缺测标记、合成数据交付、恢复演练和 CI 工作流。历史工程验收记录包含本地真实 PostgreSQL 和浏览器专项。 | 能讲具体失败和恢复。CI 配置可以展示，远端流水线结果与线上经营指标需要单独留证。 [评测实施记录](../../smart-cs-multi-agent/docs/agent-quality-evaluation-implementation-status.md) · [观测设计](../../smart-cs-multi-agent/docs/agent-layered-architecture.md) · [工程证据](../../smart-cs-multi-agent/docs/portfolio/evidence.md) · [CI](../../smart-cs-multi-agent/.github/workflows/checks.yml) |
| MCP 与可复用 Skills | 仓库有兼容性的 MCP 风格工具模块。在线 `/api/tools` 与 `/api/tools/call` 使用鉴权的业务工具入口。主链路的编排与评测已经可展示。 | 有充分依据写「类型化工具调用与业务权限隔离」。标准 MCP 互操作还缺客户端验收。岗位需要可加载的 Skills 时，补一个可触发、可版本化和独立回归的业务能力包。 [兼容模块](../../smart-cs-multi-agent/src/smart_cs/tools/mcp_server.py) · [在线工具入口](../../smart-cs-multi-agent/src/smart_cs/api/main.py) · [架构说明](../../smart-cs-multi-agent/docs/architecture.md) |

## 四、影响投递说服力的证据缺口

1. **正式质量指标还缺独立复核。** 12 月 4 日在合成业务数据上完成了 309 次真实模型候选执行，其中 247 次通过机器断言。报告记载 120 条正式标签复核为 0/120。12 月 6 日 Agent/RAG 候选报告仍标注独立答复复核 0/18。两种 RAG 配置在该小样本的证据完整性都为 6/6，答案是否正确、引用支持率和正确澄清仍待人工判定。这些结果可证明评测机制及候选运行，语义正确率和幻觉率需要补齐后再对外引用。 [正式评测状态](../../smart-cs-multi-agent/docs/agent-quality-evaluation-implementation-status.md) · [12 月 6 日候选报告](../../smart-cs-multi-agent/.local/assessment/agent-rag-final-dec06/assessment.md)
2. **多 Agent 的收益随场景变化。** 12 月 4 日同模型 B/C 在 110 个共同案例上，C 的机器断言通过率高 12.7 个百分点。25 个复合请求里，C 通过 17 例，B 通过 18 例。更早的 12 案例实验由单控制器领先。12 月 4 日 B 走服务层，C 走工作台 API 和 SSE，架构差异与入口差异都需考虑，耗时不能直接相减。现有证据适合讨论何时值得切换复杂编排。 [候选配对结果](../../smart-cs-multi-agent/.local/effectiveness/quality-candidate-fixed-dec04/candidate-report.md) · [早期对照](../../smart-cs-multi-agent/docs/portfolio/evidence.md)
3. **真实客服收益、端到端性能与成本还未闭环。** 本机有 HTTPS、模型网关、自助找说明书和人工转接的验收材料。未找到可支撑持续线上流量、满意度或解决率的统计。12 月 6 日 C 组提交到结束的客户端 P95 为约 24.5 秒，只有 5 次计时，适合挑慢例排查。历史暖缓存的 P95 是检索阶段结果。另有实报 Token，候选结果因缺少核价数据保留金额为空。退款流程现阶段登记申请并更新工单。 [本机验收证据](../../smart-cs-multi-agent/.local/first-users/evidence/browser.json) · [性能口径](../../smart-cs-multi-agent/docs/portfolio/evidence.md) · [12 月 6 日汇总](../../smart-cs-multi-agent/.local/assessment/agent-rag-final-dec06/assessment.json)
4. **代码归属和对外复现方式要清晰。** 四角色和基本编排思想来自 MIT 上游，当前本地工作树有大量扩展与未提交文件。贡献材料已区分上游、扩展与 AI 辅助。招聘者需要一个权限允许、版本可定位、能独立演示的入口。可以选定本人确实主导并能讲清的两个模块，再关联代码、用例、失败诊断和本人决策。 [贡献说明](../../smart-cs-multi-agent/docs/portfolio/contributions.md) · [演示手册](../../smart-cs-multi-agent/docs/portfolio/demo-runbook.md)

## 五、改进顺序与验收

### P0 · 做完正式评测，再决定哪些数字写进简历

- 复用 `prepare_formal_quality.py`、`evaluate_effectiveness.py`、`formal_quality_report.py` 和 `assess_agent_rag.py`。先让独立评阅者核验售后案例与 RAG 证据标注。若短期只够审阅一个子集，固定其来源、范围和分母，用“试审”记录。完整集仍按现有流程冻结，并对答复做双评和分歧仲裁。 [现有评测入口与命令](../../smart-cs-multi-agent/docs/agent-quality-evaluation-implementation-status.md)
- 从已记录的引用断言失败、问候未触发主动跟进、预期生成草稿后拒绝却未生成草稿三类中各选一例。对照任务状态、授权、送模证据、实际工具调用和最终文本，判断是产品、标签、检索、编排还是模型问题。每个修复用单独开发案例回归，保留冻结集作为复测。
- **验收件**包括绑定案例、配置和代码版本的报告，逐题失败记录，人工评分覆盖及分歧清单。Agent 分开报告业务成功、工具及参数正确、合规副作用。RAG 分开报告完整证据召回、实际上下文覆盖、答案正确、支持率与合理澄清。漏跑、欠复核或未报价均显式标注。

### P0 · 打包一个面试官能复现的业务闭环

- 沿用现有 Docker 与 Playwright 验收。选一个带有许可说明、只含合成数据的演示版本，核对干净环境启动、迁移、三角色体验、回执与备份恢复。远端 CI 有实际运行记录后再展示通过徽章。准备一条“引用政策 → 查本人订单 → 确认并审批 → 工单回执 → 重连读取”的主线，再展示一条“资料不足转人工”的异常路径。 [部署手册](../../smart-cs-multi-agent/docs/deployment.md) · [已有演示材料](../../smart-cs-multi-agent/docs/portfolio/demo-runbook.md)
- **验收件**为可定位的代码版本、复现步骤、短演示和一页个人贡献。案例只用可公开的政策或合成资料，写明部署环境、支付边界和当前缺测。优先准备这份材料即可开始投递，完整评测可以继续补。

### P1 · 为客服体验和 Agent 性能做一次同口径实验

- 搭同入口 B/C 对照。固定客户端、模型、数据、权限和安全规则，分开测简单查单、单条政策、多步售后、审批回执。先跑基线再决定是否给低风险查单加轻量路由，保留复杂任务路径。比较客户端首条进度、首次有效回复、任务终态、各节点 P50/P95、每成功单模型调用数及 Token，单列超时、排队、审批等待、缓存冷热和费用覆盖。没有供应商账单或可归属报价时，金额保留为缺测。
- 复用自助确认、工单事件和运行标识，在获授权的隔离试用中度量「用户确认已解决且观察期内未复开」。同时公布指标分母、欠反馈数、转人工率、人工接手时长和满意度答卷数。业务状态里“已成功交接”和“已解决”分开记录。样本很小时展示案例和分子分母，积累足够样本后再评估提升幅度。 [自助流程](../../smart-cs-multi-agent/docs/self-service.md) · [模型预算与工具审计](../../smart-cs-multi-agent/docs/implementation-history/25-performance.md)
- **验收件**为一张按场景分层的前后对照表和一条可回看的慢请求。提速方案以业务成功与合规维持为前提，明确样本、并发条件、失败数和回退方式。

### P2 · 按岗位增加专项能力

- 主投百度 Harness 或字节平台时，先把「政策查询与售后申请草稿」沉淀成一个版本化 Skill，明确触发、输入输出、依赖、允许工具、预算和失败处理，复用现有审批与回执。若要补 MCP，优先给 `order_query` 等只读能力做标准客户端的发现和调用验收，保持直接写入走现有业务流程。两个方向择其一先做深。 [百度岗位对 Skills 的要求](https://talent.baidu.com/jobs/detail/INTERN/162291c8-43e8-4cc0-9c96-3fb0a7ebb720)
- 主投美团算法岗位时，单独做轻量训练对照，例如挑售后意图或正确调用工具的任务，固定数据与评测集，比较已有规则/提示基线和一个小规模 SFT 实验。主投 AI Coding、穿戴或多模态岗位时，再独立做相应的领域验证。应用工程岗位优先完成前面的证据与交付。 [美团岗位线索](https://zhaopin.meituan.com/web/campus?jfJgList=11001_1100105) · [其他岗位专项](互联网大厂AI应用开发实习招聘与任职要求.md)

## 六、现在可以怎么写进简历

选用与本人参与吻合的内容。项目标题可以写 **「售后协作台｜基于 LangGraph 的电商智能客服 Agent」**。推荐从下面选两条，能现场讲清每条证据。

- **Agent 后端**　扩展售后多 Agent 工作流，接入 PostgreSQL 订单与工单事实。将模型生成的办理建议转成经过用户确认和必要审批的申请，保留事务回执及幂等重试。 [事务代码](../../smart-cs-multi-agent/src/smart_cs/services/execution.py)
- **应用全栈**　将 React/FastAPI 工作台接入持久化任务和 SSE，展示客服进度、政策引用、确认审批与人工交接，支持会话断线后的事件回读。 [工作台与演示](../../smart-cs-multi-agent/docs/portfolio/demo-runbook.md)
- **评测工程**　为售后 Agent 建立候选评测，覆盖 120 条合成业务案例和 309 次真实模型执行分配，记录工具、引文、写入及回执，保留逐例错误和缺测。人工语义复核进度可在面试中解释。 [候选评测记录](../../smart-cs-multi-agent/docs/agent-quality-evaluation-implementation-status.md)

面试优先准备三个问题。确认通过后掉线，系统如何判断该续跑还是读取回执？为什么重复播放 SSE 不会重复写入工单？同模型多 Agent 在整体候选题上占优，但复合查询子集没有优势，怎样设计下一轮实验？这些问题能同时检验 Python 服务端、数据库事务、状态机和评测素养。 [执行测试](../../smart-cs-multi-agent/tests/test_action_execution.py) · [候选配对证据](../../smart-cs-multi-agent/.local/effectiveness/quality-candidate-fixed-dec04/candidate-report.md)

## 审查范围

本次对照了当前本机源码、已有运行证据及上一份招聘调研。另复跑了 8 项 Agent/RAG 评分回归，全部通过，覆盖证据排名、盲审绑定、标签冻结、缺测分母与成本统计。本次的新增验证止于这 8 项离线测试，模型、浏览器与 PostgreSQL 的结果引用既有记录。部分官方职位详情由动态页面或登录页承载，正文按官方公开索引或上次核验记录读取。实时投递以企业官网为准。 [评分回归代码](../../smart-cs-multi-agent/tests/test_agent_rag_assessment.py) · [上一份核验记录](互联网大厂AI应用开发实习招聘与任职要求.md)
