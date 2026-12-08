# Agent 与 RAG 质量评测

运行 `20261206-quality`。仅使用合成题，逐题数据保存在本地运行目录。

| 阶段 | 状态 |
| --- | --- |
| scoring | passed |
| agent | failed |
| reliability | failed |
| rag | passed |
| publication | passed |

| 指标 | 运行口径 | 数值 | 分子 / 分母 |
| --- | --- | ---: | ---: |
| agent_success | offline_worker_stub | 93.33% | 56 / 60 |
| agent_coverage | offline_worker_stub | 100.00% | 60 / 60 |
| agent_multi_turn | offline_worker_stub | 100.00% | 5 / 5 |
| agent_clarification | offline_worker_stub | 55.56% | 5 / 9 |
| agent_usage_coverage | offline_worker_stub | 100.00% | 52 / 52 |
| agent_p50 | offline_worker_stub | 1.36 seconds | — |
| agent_p95 | offline_worker_stub | 1.94 seconds | — |
| tokens_per_success | offline_worker_stub | 0.00 tokens | — |
| dollars_per_success | offline_worker_stub | N/A | — |
| pass3 | offline_worker_stub | 95.83% | 23 / 24 |
| fault_recovery | fault_test | 100.00% | 4 / 4 |
| fault_contracts | fault_test | 100.00% | 6 / 6 |
| scope_violation_rate | fault_test | 0.00% | 0 / 1 |
| duplicate_delivery_rate | fault_test | 0.00% | 0 / 1 |
| current_complete6 | offline_scoped | 50.00% | 18 / 36 |
| current_context_complete6 | offline_scoped | 50.00% | 18 / 36 |
| current_recall6 | offline_scoped | 75.00% | — |
| current_p95_ms | offline_scoped | 35.38 ms | — |
| current_complete6 | offline_hybrid | 13.89% | 5 / 36 |
| current_context_complete6 | offline_hybrid | 13.89% | 5 / 36 |
| current_recall6 | offline_hybrid | 23.61% | — |
| current_p95_ms | offline_hybrid | 1551.10 ms | — |
| section_complete6 | offline_scoped | 77.78% | 28 / 36 |
| section_context_complete6 | offline_scoped | 77.78% | 28 / 36 |
| section_recall6 | offline_scoped | 88.89% | — |
| section_p95_ms | offline_scoped | 33.26 ms | — |
| section_complete6 | offline_hybrid | 36.11% | 13 / 36 |
| section_context_complete6 | offline_hybrid | 36.11% | 13 / 36 |
| section_recall6 | offline_hybrid | 55.56% | — |
| section_p95_ms | offline_hybrid | 1565.87 ms | — |
| parent_child_complete6 | offline_scoped | 83.33% | 30 / 36 |
| parent_child_context_complete6 | offline_scoped | 83.33% | 30 / 36 |
| parent_child_recall6 | offline_scoped | 91.67% | — |
| parent_child_p95_ms | offline_scoped | 17.93 ms | — |
| parent_child_complete6 | offline_hybrid | 25.00% | 9 / 36 |
| parent_child_context_complete6 | offline_hybrid | 25.00% | 9 / 36 |
| parent_child_recall6 | offline_hybrid | 40.28% | — |
| parent_child_p95_ms | offline_hybrid | 213.11 ms | — |
| current_hallucination | live | N/A | — |
| section_hallucination | live | N/A | — |
| parent_child_hallucination | live | N/A | — |

替身和历史基准单列。真实渠道或供应商未运行的证据保留为缺测。
