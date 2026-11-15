# 架构与边界

FastAPI 处理身份、来源选择、任务提交与只读查询；独立 Worker 执行任务。React 与 API 同源，SSE 只发布应用确认的进度和结果。

```mermaid
flowchart TD
    U[用户 / HTTP / MCP] --> A[身份、工作空间与来源授权]
    A --> M[Main 主控]
    M -->|简单指标| F[受控快速计算]
    M -->|复杂请求| P[Planner 类型化计划]
    P --> S[DAG 调度、预算与依赖校验]
    S --> R[Retriever]
    S --> Q[SQL Analyst]
    S --> D[Python / 统计 Analyst]
    R --> V[Verifier：语义审阅与硬校验]
    Q --> V
    D --> V
    V -->|定点修复，次数受限| S
    V --> B[Report Designer]
    B --> O[新版本 HTML / Excel 报告]
    F --> O
    S <--> C[(官方 PostgreSQL / SQLite 检查点)]
```

七角色是可用能力集合，按需激活。应用验证角色、引用、拓扑、预算和发布顺序；SQL 与 Python 专家使用不同工具集合。SQL 的多指标查询分别预聚合商品和支付明细，再连接，避免扇出重复计数。

每个业务节点拥有独立 TaskRuntime，共享受限预算。工作流最多 8 节点、2 并行专家，失败时有界重试受影响节点。输入、授权或实现改变时拒绝不合适的证据复用。

## 多 Worker

`WORKER_MODE=leased` 使用数据库时间租约和递增 fencing token。任务的每次执行绑定 owner/token；写入任务、记忆、事件、聊天、产物登记和检查点时验证执行权限。输出按 attempt 目录隔离，预算预留和结算持久化。

同会话的 queued/running 前序任务阻止后续领取。不同会话可由不同 Worker 并行执行。共享文件系统标记用于识别误挂目录，可变向量缓存按数据库身份留在宿主本地。

## 恢复边界

- 恢复粒度为已完成的业务节点，专家内部尚未完成的模型或工具步骤可能重跑。
- 校验和报告发布重新执行；来源版本、权限和指标绑定仍须通过。
- 人工补充使用 waiting_user 与关联新任务。
- 保留失败调用的保守预算预留；不保证外部请求 exactly-once。
- 共享文件系统与元数据事务锁存在吞吐约束，跨物理机及网络故障需要在目标环境单独验收。
