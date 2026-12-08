# 多 Agent 消融报告（2026-12-07）

> 本报告区分“链路验证”和“效果结论”。本轮只做了缩减规模与定向复杂用例，**不足以声称七角色优于三角色**。

## 1. 运行范围

| 运行 | 用例 | 变体 | 重复 | 模式 | 结果 |
| --- | ---: | --- | ---: | --- | --- |
| `ablation-live-20261207` | 6（3 SQL + 2 RAG + 1 澄清） | legacy / seven | 1 | live | 12/12 通过 |
| `ablation-targeted-20261207` | 1（跨源报告） | legacy / seven | 1 | live，强制 workflow | 2/2 通过，但均走确定性快速路径 |
| `ablation-targeted2-20261207` | 1（跨源报告） | legacy / seven | 1 | live，强制 workflow，80k/任务 | 2/2 失败（token reservation） |
| `ablation-targeted3-20261207` | 1（跨源报告） | legacy / seven | 1 | live，强制 workflow，160k/任务 | 2/2 失败（model_call_limit） |

运行目录：`.runtime/agent-harness/<run-id>/`。每个目录含 `manifest.json`、`attempts.jsonl`、`traces/`、`summary.json`、`report.md`。

## 2. 缩减 6 题结果

| 变体 | 通过 | P50 | P95 | 模型调用 | Token |
| --- | ---: | ---: | ---: | ---: | ---: |
| legacy | 6/6 | 2.284s | 5.216s | 3 | 14,537 |
| seven | 6/6 | 2.148s | 3.604s | 3 | 14,516 |

**但这组数据不能说明多 Agent 差异**：3 条 SQL 用例走 `catalog_metric` 确定性快查（0 次模型调用），2 条 RAG 和 1 条澄清走 `deep_agents`；没有任何一次进入七角色 DAG。`seven` 变体只是开启了 `WORKFLOW_V2_ENABLED`，简单任务仍被快速路径拦截。

## 3. 定向复杂用例

用例：`regional-policy-sql-report`（制度检索 + Olist SQL + 报告）。强制 `force_workflow=true` 后：

| 变体 | 结果 | 路由 | 模型调用 | Token | 失败原因 |
| --- | --- | --- | ---: | ---: | --- |
| legacy | 失败 | `deep_agents` | 16 | 135,006 | `model_call_limit`；SQL 真值不一致、缺少制度引用 |
| seven | 失败 | DAG 节点 `retrieve_rules`、`sql_freight_pct` | 16 | 67,246 | `model_call_limit`；SQL 真值不一致、缺少制度引用 |

这说明：

1. Harness 的 `force_workflow` 生效，`seven` 确实进入了七角色 DAG（检索 + SQL 节点）。
2. 两种编排在这个复杂用例上都没有在 16 次模型调用内完成；七角色消耗更少 Token，但同样失败。
3. 当前证据只能说明“链路可运行”，不能说明“七角色效果更好”。

## 4. 结论

- **不能写“多 Agent 效果更好”**：没有成功的复杂用例对照。
- **可以写“可复现的 Agent Harness”**：manifest、attempts JSONL、轨迹、断点续跑、失败码都已验证。
- **下一步**：先修复杂用例的 SQL 绑定与制度引用，再把每任务调用上限提高到 32–40，重跑定向对照；只有两种编排都能完成时，质量/成本/延迟对比才有意义。
- 缩减 6 题只适合验证链路，不适合做结论。

## 5. 复现命令

```powershell
# 缩减 6 题（链路验证）
.\.venv\Scripts\python.exe scripts/agent_harness.py `
  --config .runtime/harness-ablation-live.json --run-id ablation-live-YYYYMMDD

# 定向复杂用例（需 force_workflow + 更大预算）
.\.venv\Scripts\python.exe scripts/agent_harness.py `
  --config .runtime/harness-targeted-live.json --run-id ablation-targeted-YYYYMMDD
```

## 6. 已知局限

- 合成 Olist 数据与合成制度，不代表真实业务。
- 单次运行，模型随机性可能影响结果。
- 定向用例两种编排均失败，因此没有可用于比较的质量指标。
- 未覆盖多轮、断线恢复、报告修订。
## 7. 后续定向复跑（2026-12-07 晚）

针对上述失败，按顺序修复了四处真实缺陷：

1. SQL 分组结果只登记 `result_rows`，报告无法绑定 `freight_pct_2017`（已提升为 `<组>_<指标>`）。
2. 数值型分组键（如年份）被当成值列，导致提升结果为空（已保留为分组键）。
3. 模型用 `freight_pct_2017` 引用实际键 `2017_freight_pct` 时被判不存在（已增加唯一重排别名解析）。
4. 七角色 DAG 中，下游节点看不到上游检索证据，`sql_analyst` 反复因 `missing_policy_evidence` 失败（已把父级与上游引用注入子节点）。

| 运行 | legacy | seven | 关键观察 |
| --- | --- | --- | --- |
| `ablation-targeted8` | 失败（报告层） | 失败（missing_analysis） | 暴露下游节点未继承上游分析 |
| `ablation-targeted9` | 失败（报告层） | 失败（missing_analysis） | 修复引用继承后仍缺分析授权 |
| `ablation-targeted10` | 失败（报告层） | **DAG 五节点全部执行完成** | 检索→SQL→指标登记→校验→报告 |

`ablation-targeted10` 的 seven 结果：20 次模型调用、127,737 Token、104.6 秒；五节点 `retrieve_policy → sql_freight_pct → register_metrics → verify_all → report_html` 全部通过，仅报告结论层未通过 `report_period_facts_present`（未写出百分比单位和制度版本），属于报告模板/生成质量问题，不再是编排失败。

**当前可下的结论**：七角色 DAG 能在该复杂用例上完整执行并产出报告；两种编排的报告质量仍未达标，因此仍不能比较“多 Agent 是否更好”。下一步应修报告结论绑定，而不是继续调编排。

## 9. 首个可比较的成功对照（`ablation-targeted14`）

在修复报告层后，同一复杂用例 `regional-policy-sql-report` 的两种编排都完整通过：

| 变体 | 结果 | 路由/节点 | 耗时 | 模型调用 | Token |
| --- | --- | --- | ---: | ---: | ---: |
| legacy | 通过 | `deep_agents` | 65.0s | 14 | 119,976 |
| seven | 通过 | 检索 → SQL → 指标计算 → 校验 → 报告（5 节点 DAG） | 115.6s | 21 | 131,221 |

观察：

- 两者都给出了正确的 2017/2018 运费占比、百分比单位和制度版本/条款。
- 七角色在该用例上没有带来正确性提升；耗时约多 78%，Token 约多 9.4%，模型调用多 7 次。
- 这是一个**单用例、单次重复**的观察，不能据此断言“七角色更差”或“多 Agent 无价值”；它只说明在这个任务上，额外编排没有换来更好的结果。

## 10. 当前结论

- 七角色 DAG 已能完整执行复杂跨源报告，不再卡在指标绑定、引用继承或报告结论。
- 首个可比较用例显示：legacy 更便宜、更快；seven 没有质量优势。
- 下一步应扩展到 6–10 个复杂用例并至少重复 2 次，再决定是否保留七角色作为复杂任务的可选路径。
