# 3 分钟演示脚本

目标：让面试官在 3 分钟内看到 Agent 编排、RAG 引用、评测证据和工程交付，而不是只看截图。

## 0. 演示前准备

```powershell
# 依赖与前端
.\.venv\Scripts\python.exe -m pip install -r requirements.lock
Push-Location frontend
npm ci
npm run build
Pop-Location

# 启动 Docker（沙箱与可选 PostgreSQL）
docker build --pull=false -t ds-analysis:local -f docker/Dockerfile docker

# 启动工作台
powershell -ExecutionPolicy Bypass -File scripts/start.ps1
```

浏览器打开 `http://127.0.0.1:8000/`。确认右上角健康状态正常。

准备两个演示文件：

- 数据：`KB/live-eval/live-quality.csv`（12 行合成订单）
- 文档：`config/benchmarks/fixtures/pdf/after-sales-policy.pdf`（合成制度，含页码）

## 1. 演示一：文件分析 + 报告（约 60 秒）

1. 新建会话。
2. 选择 `live-quality.csv`，提问：

   > 按 region 汇总 amount 合计，指出最高的区域和金额，并生成标题为“区域销售报告”的 HTML 报告。

3. 展开“本轮协作”，指出：
   - 主控如何选择分析角色；
   - 分析角色调用了哪些工具；
   - 结果校验发生在哪一步。
4. 打开生成的报告，指出：
   - 结论引用已登记指标；
   - 图表是内嵌 SVG，不是截图；
   - 报告有版本号，可继续修订。

**要讲的一句话**：数字不是模型直接写的，而是先登记为指标，再由报告模板绑定。

## 2. 演示二：PDF 制度问答 + 页码引用（约 45 秒）

1. 新建会话，上传 `config/benchmarks/fixtures/pdf/after-sales-policy.pdf`。
2. 提问：

   > 根据上传的售后制度，退款申请需要在签收后多少天内提交？请说明制度版本。

3. 打开回答中的引用，指出：
   - 引用能回到 PDF 页码；
   - 不是把整份 PDF 塞进上下文；
   - 如果 PDF 没有文本层，系统会明确拒绝，而不是假装 OCR。

**要讲的一句话**：RAG 的可信度取决于“引用能不能回到原文位置”，而不是“召回了几个片段”。

## 3. 演示三：记忆与权限（约 30 秒）

1. 在当前会话发送：

   > 请记住：报告默认用 HTML。

2. 新建会话，提问：

   > 我上次说的报告默认格式是什么？

3. 指出：
   - 记忆有生效日期、版本和来源；
   - 读取时会重新核对当前账号与权限；
   - 记忆不是“模型自己记住”，而是可追溯的记录。

## 4. 演示四：评测证据（约 45 秒）

打开：

- `docs/eval/pdf-rag-20261207.md`
- `config/benchmarks/results/quality-20261206-evaluation/report.md`

指出：

- PDF 检索：12 题，Recall@3 1.00、MRR 0.92、nDCG@3 0.94；
- Agent 质量报告里，哪些指标是 `offline_worker_stub`，哪些是 `live`；
- 缺测没有被写成 0 或通过。

如果时间允许，现场运行：

```powershell
.\.venv\Scripts\python.exe scripts/eval_pdf_retrieval.py --report docs/eval/pdf-rag-demo.md
```

**要讲的一句话**：我不仅做功能，还定义“怎么证明它是对的”，并且把替身与真实模型分开报告。

## 5. 演示五：七角色工作流（可选，约 30 秒）

在 `.env` 设置：

```text
WORKFLOW_V2_ENABLED=true
```

重启 API 和 Worker，提交一个复杂问题：

> 按知识库制度核对 Olist 的 SP 州运费占比，生成带引用的报告。

展开任务检查面板，指出：

- 规划节点提交了受校验的 DAG；
- 检索、SQL、校验、报告节点的依赖；
- 共享预算与节点尝试次数；
- 检查点可恢复。

**要讲的一句话**：多 Agent 不是“多叫几个模型”，而是“有依赖、有预算、有校验、可恢复的任务图”。

## 6. 评测命令（面试后补做）

```powershell
# 真实模型答案级评测（25 题）
.\.venv\Scripts\python.exe scripts/run_live_eval.py --prepare

# Prompt A/B（v1 vs v2）
.\.venv\Scripts\python.exe scripts/eval_prompt_ab.py --prepare --versions v1,v2

# 多角色消融（先把 harness-ablation.json 的 mode 改为 live）
.\.venv\Scripts\python.exe scripts/agent_harness.py --config config/benchmarks/harness-ablation.json
```

## 7. 3 分钟口播稿

> 这是一个多 Agent 数据分析工作台。用户上传表格或 PDF 后，主控 Agent 先判断来源，再把任务交给分析、检索或报告角色。复杂任务会进入 LangGraph 的七角色 DAG，节点有依赖、预算和检查点。
>
> 我最关注两件事。第一，数字必须可追溯：模型不能直接写数字，必须先登记为指标，报告模板再绑定；引用要能回到 PDF 页码。第二，效果必须可评测：我有检索指标、真实模型用例、LLM-as-judge 和可断点续跑的 Agent Harness；替身结果和真实模型结果分开报告。
>
> 这个项目让我熟悉了 Agent 编排、RAG、评测和 FastAPI/React 交付，也让我知道多 Agent 在什么任务上不值得。

## 8. 演示边界

- 合成数据，不是线上业务。
- PDF 仅支持文本层；扫描件会明确拒绝。
- 多 Agent 收益需要 live 消融结果支撑，不在演示中下结论。
- 未配置模型服务时，只能演示确定性路径和离线评测。