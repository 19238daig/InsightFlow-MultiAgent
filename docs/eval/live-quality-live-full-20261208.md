# 真实模型质量评测

- 运行目录：`.runtime\live-eval\live-full-20261208`
- 时间：2026-12-08T11:29:08+08:00
- 命令：`E:\DS project\.venv\Scripts\python.exe -B E:\DS project\scripts\eval_live.py --base http://127.0.0.1:8010 --cases E:\DS project\config\benchmarks\live-quality-v1.json --timeout 600 --report E:\DS project\.runtime\live-eval\live-full-20261208\answers.md --output-json E:\DS project\.runtime\live-eval\live-full-20261208\results.json --judge --max-tokens 700000 --file live-quality.csv`
- 用例：计划 25 条；执行 25 条；通过 25 条；失败 0 条
- 未执行：0 条
- 判分：答案断言 + LLM-as-judge
- Token：523976；缺测 0 条

| 指标 | 数值 |
| --- | ---: |
| 通过率 | 25/25 |
| P50 耗时 | 15.518 秒 |
| P95 耗时 | 40.202 秒 |
| judge 有效评分 | 25 |
| judge 解析失败 | 0 |
| faithfulness 均值 | 9.84 |
| 疑似编造 | 2 |

## 逐题结果

| 用例 | 结果 | 文件 | 耗时(秒) | Token | 失败原因 |
| --- | --- | --- | ---: | ---: | --- |
| file-sum | ✅ | live-quality.csv | 24.324 | 5802 | — |
| file-count | ✅ | live-quality.csv | 6.666 | 5800 | — |
| file-max | ✅ | live-quality.csv | 5.612 | 5798 | — |
| file-min | ✅ | live-quality.csv | 7.25 | 5800 | — |
| file-east-sum | ✅ | live-quality.csv | 15.518 | 5837 | — |
| file-mean | ✅ | live-quality.csv | 6.897 | 5817 | — |
| file-region-ranking | ✅ | live-quality.csv | 17.255 | 25734 | — |
| file-channel-app | ✅ | live-quality.csv | 7.337 | 5830 | — |
| file-quantity-sum | ✅ | live-quality.csv | 7.739 | 5799 | — |
| file-west-mean | ✅ | live-quality.csv | 15.545 | 5831 | — |
| rag-refund-window | ✅ | live-policy.md | 17.375 | 26570 | — |
| rag-fresh-window | ✅ | live-policy.md | 11.967 | 24746 | — |
| rag-approval-threshold | ✅ | live-policy.md | 17.942 | 24698 | — |
| rag-freight-owner | ✅ | live-policy.md | 15.521 | 23935 | — |
| rag-reconcile-cycle | ✅ | live-policy.md | 16.704 | 24617 | — |
| clarify-conversion | ✅ | — | 7.862 | 5552 | — |
| clarify-no-source | ✅ | — | 7.525 | 5602 | — |
| clarify-time-range | ✅ | — | 6.078 | 5640 | — |
| clarify-cost-scope | ✅ | — | 6.92 | 5601 | — |
| clarify-turnover | ✅ | — | 6.342 | 5621 | — |
| report-total | ✅ | live-quality.csv | 31.045 | 50415 | — |
| report-region | ✅ | live-quality.csv | 53.362 | 80048 | — |
| report-channel | ✅ | live-quality.csv | 33.374 | 45873 | — |
| report-quantity | ✅ | live-quality.csv | 40.202 | 59665 | — |
| report-summary | ✅ | live-quality.csv | 39.731 | 57345 | — |

## 失败归因（人工填写）

> 本节不自动推断原因。逐条对照任务事件、检索引用、工具调用和模型输出后填写。

本轮无失败用例。

## judge 标记复核

确定性断言 25/25 通过；judge 标记 2 条 `fabrication=true`：

| 用例 | judge 判断 | 复核结论 |
| --- | --- | --- |
| rag-approval-threshold | 认为“未超过 500 元由客服直接处理”无依据 | 该句在 `live-policy.md` 第 2 条中；属于 judge hints 未覆盖，不是编造 |
| rag-reconcile-cycle | 认为“10 个工作日”无依据 | 该句在制度第 4 条中；属于 judge hints 未覆盖，不是编造 |

已把上述事实补入 judge hints；本轮结果保留原 judge 标记，不通过调低评审来改写。

## 已知局限

- 用例为合成数据与合成制度，不代表真实业务流量。
- 单轮问答不能覆盖多轮对话、断线恢复与报告修订。
- 模型具有随机性；同一配置重复运行可能出现差异。
- 未执行或 Token 缺测的条目按缺测记录，不按通过处理。
