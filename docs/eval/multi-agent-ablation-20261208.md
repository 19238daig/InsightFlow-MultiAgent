# 多 Agent 复杂用例消融（2026-12-08）

> 本报告是**未完成运行**：24 次计划尝试在 17 次后触发 200 万 Token 预算停止。下面只报告实际执行结果，不补造缺失尝试。

## 1. 运行配置

| 项 | 值 |
| --- | --- |
| 配置 | `config/benchmarks/harness-complex-live.json` |
| 用例 | 6 个复杂跨源报告：`regional-policy-sql-report`、`rj-payment-gap`、`delivered-yoy`、`state-gmv-ranking`、`cancelled-exclusion`、`payment-reconcile` |
| 变体 | legacy / seven |
| 重复 | 2 |
| 强制编排 | `force_workflow=true` |
| 预算 | 2,000,000 Token；单任务 300,000 Token / 40 次调用 |
| 停止原因 | `token_budget` |

运行目录：`.runtime/agent-harness/complex-ablation-20261208/`

## 2. 执行结果（17/24）

| 变体 | 计划 | 执行 | 通过 | 通过率 | Token | 中位耗时 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| legacy | 12 | 9 | 4 | 44.4% | 930,793 | 59.9s |
| seven | 12 | 8 | 2 | 25.0% | 1,047,159 | 76.7s |

**样本不完整，不能据此判定 seven 更差。** 未执行的 7 次可能改变结果。

## 3. 逐次结果

| 用例 | 变体 | 重复 | 结果 | 耗时 | Token | 主要失败 |
| --- | --- | ---: | --- | ---: | ---: | --- |
| state-gmv-ranking | legacy | 1 | ❌ | 59.9s | 102,484 | 文本断言要求 `SP`；实际结论 `spspgmv为130`（后已修正断言） |
| payment-reconcile | legacy | 0 | ✅ | 57.1s | 107,968 | — |
| cancelled-exclusion | legacy | 0 | ✅ | 151.2s | 176,483 | — |
| payment-reconcile | legacy | 1 | ❌ | 66.3s | 103,467 | 报告结论引用了无关计数，未写 187/170/17 |
| regional-policy-sql-report | legacy | 1 | ✅ | 59.8s | 96,521 | — |
| regional-policy-sql-report | legacy | 0 | ✅ | 79.2s | 115,047 | — |
| cancelled-exclusion | legacy | 1 | ❌ | 94.1s | 169,090 | 报告缺少 999 |
| delivered-yoy | legacy | 0 | ❌ | 15.1s | 44,638 | 任务失败，未交付报告 |
| rj-payment-gap | legacy | 1 | ❌ | 16.3s | 15,095 | 任务失败，未登记预期值 |
| state-gmv-ranking | seven | 1 | ❌ | 86.4s | 154,493 | 任务失败；未登记 130/40 |
| payment-reconcile | seven | 0 | ❌ | 26.8s | 39,344 | waiting_user；未登记 187/170/17 |
| cancelled-exclusion | seven | 0 | ❌ | 67.0s | 119,254 | waiting_user；未登记 170/999 |
| payment-reconcile | seven | 1 | ❌ | 130.4s | 163,988 | 报告结论缺少 187/170/17 |
| regional-policy-sql-report | seven | 1 | ✅ | 98.7s | 115,161 | — |
| regional-policy-sql-report | seven | 0 | ✅ | 95.7s | 107,120 | — |
| cancelled-exclusion | seven | 1 | ❌ | 61.5s | 249,623 | 任务失败；未登记 170/999 |
| delivered-yoy | seven | 0 | ❌ | 60.6s | 98,176 | 任务失败；未登记 2/1 |

## 4. 结果解读

1. **预算不足**：平均每次尝试约 11 万 Token，24 次预计需要 260–300 万 Token；200 万预算只能完成 17 次。
2. **七角色没有显示质量优势**：在当前 8 次已完成尝试中通过 2 次，legacy 9 次通过 4 次；但样本不完整，不能下结论。
3. **失败类型集中在报告层**：
   - 报告结论引用无关指标（`payment-reconcile`）；
   - 报告缺少请求值（`cancelled-exclusion`）；
   - 任务 failed / waiting_user，未登记指标（多个 seven 用例）。
4. **一条断言造成假阴性**：`state-gmv-ranking` legacy 的结论实际含 `130`/`40`，但文本断言要求大写 `SP`，报告写成 `spspgmv`。已在用例中改为按数值判定；本轮结果保留原判，不追溯改写。

## 5. 下一步

- 先修报告结论：复杂用例应把请求的指标写入结论，而不是列无关计数。
- 再跑 **6 用例 × 2 变体 × 1 重复 = 12 次**（预算约 150 万）验证完整对照；若通过率稳定，再扩到 2 重复。
- 不建议在报告层未修好前直接加预算重跑 24 次。

## 6. 已知局限

- 17/24，未完成；缺失尝试不能当作失败或通过。
- 合成 Olist 数据与合成制度，不代表真实业务。
- 模型随机性；同一用例两次结果可能不同。
- 分数按“指标值 + 报告标题/结论/制度标识”判定，不检查内部指标键名。