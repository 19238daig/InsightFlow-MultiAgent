# 评测与开发

## 后端与前端门禁

```powershell
python scripts/test_batches.py --output .runtime/quality-check
cd frontend
npm ci
npm run typecheck
npm test
npm run build
npm run test:e2e
```

分批入口读取 pyproject.toml 中的测试路径与文件模式，每批启动新 pytest 进程，保留逐批日志、JUnit 和合并统计，检查运行前后实现指纹一致。测试使用临时工作区和合成数据。数据库检查需要 PATH 中的 initdb / pg_ctl 或显式 POSTGRES_BIN；Docker 检查需要服务与分析镜像。

本地真实重排检查需显式配置 RERANKER_MODEL_PATH。重排模型在独立子进程中加载和推理。未配置本机环境的检查会明确跳过或提示配置要求。

## 合成回归与真实模型

`config/benchmarks/` 包含版本化的合成任务、检索 qrels 和安全场景定义。没有提交本机实验结果。

- `scripts/eval_workflows.py`：脚本模型验证编排和工具契约。
- `scripts/eval_retrieval_suite.py`：检索配置对照。
- `scripts/eval_security.py`：安全与故障场景族，可复用已有 JUnit。
- `scripts/eval_full.py`：必须显式 --live 才调用真实模型；使用隔离合成数据和总预算。
- `scripts/eval_business.py`：基于用户明确配置的数据源与独立 SQL 真值验收。

组件回归成功不能表述为真实模型问答准确率；脚本模型不是付费模型实验。比较不同角色方案需要固定数据、问题、实现版本、模型选项和预算，保留失败与未知用量。缺少服务商用量时按保守估计记账，未配置价格时不虚构费用。

## 浏览器

标准 E2E 启动隔离 API 与 Worker，使用合成数据和确定性执行器。默认使用 Edge；也可安装 Chromium 并调整 Playwright 配置。测试输出、截图和 trace 留在忽略目录。

已有独立演示时，可通过 DS_DEMO_URL、DS_DEMO_ENV、DS_DEMO_WORKERS 和 DS_DEMO_OUTPUT 指定 demo Playwright 的目标和私有配置路径。凭据只从本机环境文件读取。

GitHub Actions 的实际结果以当前提交的 Actions 记录为准。真实模型接口和真实数据不应放进默认 CI。
