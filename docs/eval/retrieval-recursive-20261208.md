# 隔离语料检索对照 · recursive

| 用例 | recall@k | MRR | nDCG@k | 命中/期望 | 首位排名 |
| --- | --- | --- | --- | --- | --- |
**均値 recall=1.00 MRR=0.83 nDCG=0.67（6/6 例有命中）**
| kb-turnover | 1.00 | 1.00 | 0.61 | 2/2 | 1 |
| kb-leadtime | 1.00 | 1.00 | 1.00 | 1/1 | 1 |
| kb-return | 1.00 | 1.00 | 1.00 | 1/1 | 1 |
| kb-inspection | 1.00 | 1.00 | 0.61 | 2/2 | 1 |
| kb-season | 1.00 | 0.50 | 0.39 | 2/2 | 2 |
| kb-forecast | 1.00 | 0.50 | 0.39 | 2/2 | 2 |

{'cases': 6, 'mean_recall': 1.0, 'mean_mrr': 0.8333, 'mean_ndcg': 0.6667, 'cases_with_hit': 6}
