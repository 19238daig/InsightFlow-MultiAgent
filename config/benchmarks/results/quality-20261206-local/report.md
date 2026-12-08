# Agent 与 RAG 质量评测

运行 `20261206-local`。仅使用合成题，逐题数据保存在本地运行目录。

| 阶段 | 状态 |
| --- | --- |
| scoring | passed |
| agent | failed |
| reliability | failed |
| rag | passed |
| publication | passed |

| 指标 | 运行口径 | 数值 | 分子 / 分母 |
| --- | --- | ---: | ---: |
| agent_success | offline_worker_stub | 41.67% | 25 / 60 |
| agent_coverage | offline_worker_stub | 100.00% | 60 / 60 |
| agent_multi_turn | offline_worker_stub | 100.00% | 5 / 5 |
| agent_clarification | offline_worker_stub | 11.11% | 1 / 9 |
| agent_usage_coverage | offline_worker_stub | 0.00% | 0 / 3 |
| agent_p50 | offline_worker_stub | 0.81 seconds | — |
| agent_p95 | offline_worker_stub | 2.20 seconds | — |
| tokens_per_success | offline_worker_stub | N/A | — |
| pass3 | offline_worker_stub | 58.33% | 14 / 24 |
| fault_recovery | fault_test | 100.00% | 3 / 3 |
| fault_contracts | fault_test | 66.67% | 4 / 6 |
| current_complete6 | offline_scoped | 100.00% | 36 / 36 |
| current_context_complete6 | offline_scoped | 100.00% | 36 / 36 |
| current_recall6 | offline_scoped | 100.00% | — |
| current_p95_ms | offline_scoped | 35.15 ms | — |
| current_complete6 | offline_hybrid | 13.89% | 5 / 36 |
| current_context_complete6 | offline_hybrid | 13.89% | 5 / 36 |
| current_recall6 | offline_hybrid | 20.83% | — |
| current_p95_ms | offline_hybrid | 565.16 ms | — |
| section_complete6 | offline_scoped | 100.00% | 36 / 36 |
| section_context_complete6 | offline_scoped | 100.00% | 36 / 36 |
| section_recall6 | offline_scoped | 100.00% | — |
| section_p95_ms | offline_scoped | 34.50 ms | — |
| section_complete6 | offline_hybrid | 13.89% | 5 / 36 |
| section_context_complete6 | offline_hybrid | 13.89% | 5 / 36 |
| section_recall6 | offline_hybrid | 20.83% | — |
| section_p95_ms | offline_hybrid | 475.68 ms | — |
| parent_child_complete6 | offline_scoped | 100.00% | 36 / 36 |
| parent_child_context_complete6 | offline_scoped | 100.00% | 36 / 36 |
| parent_child_recall6 | offline_scoped | 100.00% | — |
| parent_child_p95_ms | offline_scoped | 18.80 ms | — |
| parent_child_complete6 | offline_hybrid | 13.89% | 5 / 36 |
| parent_child_context_complete6 | offline_hybrid | 13.89% | 5 / 36 |
| parent_child_recall6 | offline_hybrid | 20.83% | — |
| parent_child_p95_ms | offline_hybrid | 106.61 ms | — |
| current_hallucination | live | N/A | — |
| section_hallucination | live | N/A | — |
| parent_child_hallucination | live | N/A | — |

替身和历史基准单列。真实渠道或供应商未运行的证据保留为缺测。
