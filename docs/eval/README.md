# 评测报告目录

本目录保存可复现的评测报告。报告只引用实际运行结果；未运行的项标为缺测，不补造数字。

| 报告 | 运行方式 | 数据 | 当前状态 |
| --- | --- | --- | --- |
| `pdf-rag-20261207.md` | `scripts/eval_pdf_retrieval.py` | 6 份合成 PDF，12 题 | 已运行（Recall@3 1.00 / MRR 0.92 / nDCG@3 0.94） |
| `pdf-rag-semantic-20261208.md` | `scripts/eval_pdf_retrieval.py` | 6 份合成 PDF，12 题 | semantic：Recall 1.00 / MRR 0.9167 / nDCG 0.9385 |
| `pdf-rag-recursive-20261208.md` | `KB_CHUNK_STRATEGY=recursive scripts/eval_pdf_retrieval.py` | 同上 | recursive：Recall 1.00 / MRR 1.00 / nDCG 1.00 |
| `retrieval-semantic-20261208.md` | 隔离 3 文档 + 6 查询 | 本方案对照 | semantic：Recall 1.00 / MRR 0.7333 / nDCG 0.6168 |
| `retrieval-recursive-20261208.md` | 同上，recursive | 本方案对照 | recursive：Recall 1.00 / MRR 0.8333 / nDCG 0.6667 |
| `live-quality-final-20261207.md` | `scripts/run_live_eval.py --prepare` | 25 条用例（报告类复测） | 已运行：确定性断言 25/25；judge 4 条标记已复核 |
| `live-quality-live-full-20261208.md` | `scripts/run_live_eval.py --prepare --max-tokens 700000` | 25 条用例 | **单次连续运行**：25/25；judge 25/25 解析，均值 9.84；2 条标记已复核 |
| `prompt-ab-ab-full-20261207.md` | `scripts/eval_prompt_ab.py --versions v1,v2` | 10 条用例 × 2 版本 | 已运行：两版 10/10；v2 judge 9.90 vs 9.50，Token +3.4% |
| `multi-agent-ablation-20261207.md` | `scripts/agent_harness.py` | 6 题缩减 + 1 题定向复杂用例 | 已运行：缩减 12/12（未进 DAG）；定向用例修复后两版均通过，legacy 65s/119,976 Token，seven 116s/131,221 Token（单例，不作外推） |
| `multi-agent-ablation-20261208.md` | `scripts/agent_harness.py --config config/benchmarks/harness-complex-live.json` | 6 复杂用例 ×2 变体 ×2 重复 | 部分完成：17/24（200 万 Token 预算停止）；legacy 4/9，seven 2/8；不能下结论 |
| `user-pilot-20261208.md` | 人工试用 | 3–5 人（至少 1 位飞书） | 模板就绪，待参与者；记录表见 `config/benchmarks/user-pilot-20261208.csv` |

## 口径说明

- `live`：真实模型调用。
- `offline_worker_stub`：替身模型执行，只验证工具契约与流程，不能当作模型质量。
- 合成数据：`KB/live-eval/`、`config/benchmarks/fixtures/pdf/`。
- 报告必须带运行目录、命令、模型 ID、数据指纹与失败样本。

## 生成真实模型报告

```powershell
# 1. 启动工作台与 Worker（另开终端）
powershell -ExecutionPolicy Bypass -File scripts/start.ps1

# 2. 答案级评测（25 题）
.\.venv\Scripts\python.exe scripts/run_live_eval.py --prepare

# 3. Prompt A/B
.\.venv\Scripts\python.exe scripts/eval_prompt_ab.py --prepare --versions v1,v2

# 4. 多角色消融：先把 config/benchmarks/harness-ablation.json 的 mode 改为 live
.\.venv\Scripts\python.exe scripts/agent_harness.py --config config/benchmarks/harness-ablation.json
```

