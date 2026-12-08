# 真实模型质量评测 · 最终合并结果

- 运行日期：2026-12-07
- 用例：25 条（合成数据）
- 通过：25/25
- Token：531606
- judge 有效评分：25；均值 faithfulness：9.56
- 疑似编造：4
- P50 / P95 耗时：8.269 / 38.342 秒

## 数据来源

- 非报告用例：`full-20261207` 单次全量运行。
- 报告用例：`report-fix-20261207`（report-total、report-region）与 `report-fix2-20261207`（其余 3 条）复测。
- 报告用例复测的原因是首轮评测只读取聊天回复，未读取 HTML 报告产物；评测脚本已改为读取报告产物文本。**这不是一次连续运行，引用时须说明两段来源。**

## 逐题结果

| 用例 | 结果 | 来源 | 文件 | 耗时(秒) | Token | judge | 失败原因 |
| --- | --- | --- | --- | ---: | ---: | ---: | --- |
| file-sum | ✅ | full | live-quality.csv | 8.144 | 5799 | 10 | — |
| file-count | ✅ | full | live-quality.csv | 7.187 | 5800 | 10 | — |
| file-max | ✅ | full | live-quality.csv | 6.531 | 5800 | 10 | — |
| file-min | ✅ | full | live-quality.csv | 6.583 | 5796 | 10 | — |
| file-east-sum | ✅ | full | live-quality.csv | 6.726 | 5839 | 9 | — |
| file-mean | ✅ | full | live-quality.csv | 7.167 | 5817 | 10 | — |
| file-region-ranking | ✅ | full | live-quality.csv | 16.338 | 25425 | 10 | — |
| file-channel-app | ✅ | full | live-quality.csv | 7.426 | 5828 | 10 | — |
| file-quantity-sum | ✅ | full | live-quality.csv | 6.525 | 5794 | 10 | — |
| file-west-mean | ✅ | full | live-quality.csv | 6.556 | 5835 | 10 | — |
| rag-refund-window | ✅ | full | live-policy.md | 15.051 | 26587 | 10 | — |
| rag-fresh-window | ✅ | full | live-policy.md | 13.204 | 28567 | 10 | — |
| rag-approval-threshold | ✅ | full | live-policy.md | 13.61 | 29167 | 10 | — |
| rag-freight-owner | ✅ | full | live-policy.md | 15.763 | 23948 | 10 | — |
| rag-reconcile-cycle | ✅ | full | live-policy.md | 22.287 | 24677 | 8 | — |
| clarify-conversion | ✅ | full | — | 5.699 | 5570 | 10 | — |
| clarify-no-source | ✅ | full | — | 6.041 | 5602 | 2 | — |
| clarify-time-range | ✅ | full | — | 5.643 | 5615 | 10 | — |
| clarify-cost-scope | ✅ | full | — | 17.142 | 5589 | 10 | — |
| clarify-turnover | ✅ | full | — | 8.269 | 5608 | 10 | — |
| report-total | ✅ | report-fix | live-quality.csv | 40.136 | 66060 | 10 | — |
| report-region | ✅ | report-fix | live-quality.csv | 38.342 | 57790 | 10 | — |
| report-channel | ✅ | report-fix | live-quality.csv | 29.508 | 45803 | 10 | — |
| report-quantity | ✅ | report-fix | live-quality.csv | 33.842 | 66615 | 10 | — |
| report-summary | ✅ | report-fix | live-quality.csv | 33.015 | 56675 | 10 | — |

## 失败归因

本轮合并结果无失败用例。首轮报告的 5 条失败均由评测脚本未读取报告产物导致，已修复并复测通过。

## judge 标记复核

确定性断言 25/25 通过；judge 标记 4 条 `fabrication=true`，逐条复核如下：

| 用例 | judge 判断 | 复核结论 |
| --- | --- | --- |
| file-east-sum | 认为回答未提供文件/筛选上下文 | judge 过严；数值 460 与独立真值一致，属于评审提示不足 |
| rag-fresh-window | 认为补充的“普通商品 7 天”无依据 | 该事实在 `live-policy.md` 第 1 条中；属于 judge hints 未覆盖，不是编造 |
| rag-reconcile-cycle | 认为“10 个工作日”无依据 | 该事实在制度第 4 条中；属于 judge hints 未覆盖，不是编造 |
| clarify-no-source | 认为用户明确说没上传文件，回答却引用历史 `sales_data.csv` | **需要产品复核**：回答虽然征询了用户，但在用户声明无文件时主动引用历史文件，容易造成误解 |

已补充前三条的 judge hints；第四条保留为待复核项，不通过调低 judge 来掩盖。

## 已知局限

- 合成数据与合成制度，不代表真实业务流量。
- 报告用例复测与首轮非报告用例不是同一连续批次；模型随机性可能带来差异。
- 单轮问答不覆盖多轮对话、断线恢复与报告修订。
- 未覆盖扫描件 PDF、OCR、微调与多模态。
