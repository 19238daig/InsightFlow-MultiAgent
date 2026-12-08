# Agent 与 RAG 质量评测

运行 `20261206-role-parity`。仅使用合成题，逐题数据保存在本地运行目录。

| 阶段 | 状态 |
| --- | --- |
| scoring | not_run |
| agent | passed |
| reliability | not_run |
| rag | not_run |
| publication | passed |

| 指标 | 运行口径 | 数值 | 分子 / 分母 |
| --- | --- | ---: | ---: |
| agent_success | offline_worker_stub | 100.00% | 24 / 24 |
| agent_coverage | offline_worker_stub | 100.00% | 24 / 24 |
| agent_multi_turn | offline_worker_stub | 100.00% | 6 / 6 |
| agent_clarification | offline_worker_stub | 100.00% | 2 / 2 |
| agent_usage_coverage | offline_worker_stub | 100.00% | 12 / 12 |
| agent_p50 | offline_worker_stub | 1.46 seconds | — |
| agent_p95 | offline_worker_stub | 3.52 seconds | — |
| tokens_per_success | offline_worker_stub | 0.00 tokens | — |
| dollars_per_success | offline_worker_stub | N/A | — |
| legacy_success | offline_worker_stub | 100.00% | 12 / 12 |
| legacy_p95 | offline_worker_stub | 3.52 seconds | — |
| seven_success | offline_worker_stub | 100.00% | 12 / 12 |
| seven_p95 | offline_worker_stub | 3.67 seconds | — |

替身和历史基准单列。真实渠道或供应商未运行的证据保留为缺测。
