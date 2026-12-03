# InsightFlow 演示与评测复现

这套验收使用合成 Olist 数据。Feishu 入口和附件投递由测试内的模拟传输承接，FastAPI、任务 Worker、只读 PostgreSQL 查询和 HTML 渲染使用项目实现。Worker 在测试进程里运行，测得的排队和投递时间适用于这次本机演示。

## 运行方式

准备项目虚拟环境，安装[锁定依赖](../requirements.lock)和 `pytest`。PostgreSQL 18 的 `initdb`、`pg_ctl` 需要在 `PATH` 中，也可以用环境变量 `POSTGRES_BIN` 指向安装目录的 `bin`。

```powershell
# 完整回归（24 项）
.\.venv\Scripts\python.exe scripts/verify_portfolio.py

# 只复现飞书提问、SQL 对账和两版报告交付
.\.venv\Scripts\python.exe scripts/verify_portfolio.py --demo-only

# 核对拟使用的真实模型对照用例与版本，无需 API 额度
.\.venv\Scripts\python.exe scripts/verify_portfolio.py --live-plan
```

命令会输出本轮的证据目录 `.runtime/portfolio-acceptance/<run-id>`。每次运行创建一个新的测试目录和只在回环地址监听的临时 PostgreSQL。完整回归检查 24 个冻结用例，按自动选源、查询与证据、报告与修订、飞书各 6 项组织。任一用例失败、跳过、未运行或实施指纹在运行中变化时，程序返回非零退出码。

## 三分钟演示

| 步骤 | 现场展示 | 核对点 |
| --- | --- | --- |
| 1. 问总额 | `Olist 2017年已交付商品成交额是多少？` | 自动选中 `olist`，用独立 SQL 对账得到 94 BRL。 |
| 2. 生成排名 | `生成2017年Olist各客户州商品成交额Top5报告` | 打开 `olist-top5.html`。查看 SVG 排名、统计口径和来源。独立真值为 SP 50、RJ 20、MG 10、BA 8、PR 6。 |
| 3. 局部修订 | 引用原报告附件并发送 `把上一份Top5报告改成Top3` | 打开 `olist-top3.html` 并查看图表。图表保留前三个州及其原值，报告主标题沿用原版。原版仍可下载，修订无新增 SQL。 |
| 4. 领取两个版本 | 点击修订版卡片中的「领取报告附件」，再引用原版发送「领取报告」 | 模拟传输分别确认新旧文件。重放同一领取卡片回调时文件数不增加，解绑后不再投递。 |
| 5. 说明工程取舍 | 对照 `summary.json` 和 `demo-evidence.json` | 展示实际执行路径及模型调用记录。受控 SQL 负责数值，以证据生成报告，修订复用原分析快照。 |

有授权的飞书测试应用时，可按相同顺序在客户端重做第 1–4 步，并在工作台打开关联会话查看任务详情。输入应指向已配置的演示数据源。真实飞书的界面、授权状态、平台时延和附件下载成功情况以该轮客户端验收为准。 [飞书配置](feishu-connector.md)

## 产物与口径

| 文件 | 怎么读 |
| --- | --- |
| `summary.json` | 记录计划用例数、通过、失败、错误、跳过、未运行、实现哈希及案例状态。`pytest_seconds` 是回归用例运行时间。 |
| `demo-evidence.json` | 记录独立 SQL 真值、两版报告 SHA-256、模型用量，以及选源、排队、Worker 执行、报告渲染和模拟投递耗时。首张卡片时间从模拟事件进入到接收卡片。 |
| `olist-top5.html` / `olist-top3.html` | 由应用生成的两版合成业务报告，双击即可查看。 |
| `pytest.xml` / `workspace/` | 本机排障资料。归档或对外展示时使用摘要和已检查的合成报告。 |

## 2026-12-03 本机验收结果

24 项全部通过，四组各 6 项。下表来自同一轮的合成演示，Worker 在测试进程内执行，飞书传输使用模拟回执。时间是这三条任务的单次观测值。

| 任务 | 选源 | 排队 | Worker 执行 | 其中报告渲染 | 从事件进入到任务终态 | 模拟投递 | 模型调用 / Token |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 查询总额 | 82.38 ms | 0.028 s | 1.170 s | — | 1.262 s | 0.143 s | 0 / 0 |
| 生成 Top 5 报告 | 90.58 ms | 0.027 s | 3.117 s | 0.913 s | 3.217 s | 0.994 s | 0 / 0 |
| 将图表改为 Top 3 | 87.65 ms | 0.026 s | 1.977 s | 1.371 s | 3.164 s | 0.930 s | 0 / 0 |

独立 SQL 验证总额和州排名，原版的文件哈希保持一致。通过生成、修订及分别领取，模拟传输共确认 4 次附件投递；重复点击领取和解绑后的领取均未新增附件。结果目录为 `.runtime/portfolio-acceptance/3e4a0a00df5e4091b8d5b723f02eea3e`。

## 复杂任务真实模型对照

[`portfolio-v1.json`](../config/benchmarks/portfolio-v1.json) 固定了 12 个复杂任务及 `legacy`、`seven` 两种执行路径。`--live-plan` 核对用例、预期执行次数、可能触发的追问次数和用例指纹。双路径计划至少各执行一次时，共 24 次首轮，初始报告通过后最多新增 6 次连续修订。

确认供应商、总 Token 预算和已用额度后，可将计划中的 ID 传给 [`eval_full.py`](../scripts/eval_full.py) 的 `--only`，使用 `--variants legacy,seven --paired-order --repetitions 1`。实际调用需要显式指定 `--live` 和 `--max-total-tokens`。同一案例的两条路径连续执行，每对交换运行顺序，运行清单记录用例、模型参数、计划顺序和预算，用量摘要可通过现有导出脚本整理。 [模型评测入口](../scripts/eval_full.py) · [聚合摘要导出](../scripts/publish_eval_summary.py)

完成后按相同样本比较正确性、耗时中位数、每题模型调用数及 Token，并保留失败和中止记录。只有完整配对才能进入配对差值统计。零付费回归检查的是系统行为和业务契约，真实供应商的准确率和时延以另行执行的对照为准。
