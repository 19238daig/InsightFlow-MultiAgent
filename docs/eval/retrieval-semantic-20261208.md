# 隔离语料检索对照 · semantic

| 用例 | recall@k | MRR | nDCG@k | 命中/期望 | 首位排名 |
| --- | --- | --- | --- | --- | --- |
**均値 recall=1.00 MRR=0.73 nDCG=0.62（6/6 例有命中）**
| kb-turnover | 1.00 | 1.00 | 0.61 | 2/2 | 1 |
| kb-leadtime | 1.00 | 1.00 | 1.00 | 1/1 | 1 |
| kb-return | 1.00 | 1.00 | 1.00 | 1/1 | 1 |
| kb-inspection | 1.00 | 1.00 | 0.61 | 2/2 | 1 |
| kb-season | 1.00 | 0.20 | 0.24 | 2/2 | 5 |
| kb-forecast | 1.00 | 0.20 | 0.24 | 2/2 | 5 |

{'cases': 6, 'mean_recall': 1.0, 'mean_mrr': 0.7333, 'mean_ndcg': 0.6168, 'cases_with_hit': 6}
