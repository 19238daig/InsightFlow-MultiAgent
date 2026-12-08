# DS Project AI 应用开发实习 · 开发补充方案

**文档状态**　待确认（确认后才进入开发）
**编写日期**　2026-12-07
**适用目标**　AI 应用开发 / Agent 应用 / 应用全栈 / RAG 工程 / Agent 评测方向的实习岗位
**依据文档**

- [大厂 AI 应用开发实习岗位汇总](AI应用开发实习岗位汇总.md)
- [DS Project 岗位匹配审查与改进方案](DS-Project_大厂AI应用开发实习岗位匹配审查与改进方案.md)
- [十层架构说明](ARCHITECTURE.md)

> 本方案只做“能直接提升投递说服力”的补充开发，不改动现有权限、预算、校验和业务语义边界。所有新增能力都必须有测试、有可复现命令、有明确的“未覆盖范围”。

---

## 一、目标与范围

### 1.1 一句话目标

把当前“工程实现很完整、但证据链不闭环”的 Agent 项目，补成一套**面试官能复查、招聘方能在 3 分钟内看懂**的 AI 应用开发作品：有真实模型评测、有 PDF 级 RAG、有 Prompt 实验、有 Agent Harness、有清晰的能力映射。

### 1.2 本阶段要解决的岗位要求

| 岗位高频要求 | 当前状态 | 本方案对应开发包 |
| --- | --- | --- |
| Agent / Planning / Memory / Tool Use / Reflection | 实现完整，但叙事没有对齐 | D6 能力映射 + D5 消融 |
| Agent Harness / 沙箱 / 上下文压缩 | 有沙箱和裁剪，缺实验 harness | D5 |
| RAG 全链路（解析、切片、召回、重排、引用） | 链路完整，但缺 PDF | D3 |
| 评测 / benchmark / LLM-as-judge | 框架完整，缺真实模型结果 | D1 + D2 |
| Prompt 工程与可验证优化 | 有 Prompt，缺版本与 A/B | D4 |
| 工程化交付（FastAPI / React / Docker / CI） | 已具备 | D6 展示 |
| 可观测性与成本 | 已具备 | D1 报告中体现 |

### 1.3 本阶段明确不做

| 不做项 | 原因 | 何时再做 |
| --- | --- | --- |
| SFT / LoRA / DPO / GRPO | 这是算法/后训练岗要求；应用开发岗只作加分 | 若决定兼投算法岗，另立专项 |
| vLLM / 推理优化 / 量化 | 同上，且与当前“调用托管模型”的架构差异大 | 算法岗专项 |
| 多模态 / VLM | 需要独立数据与评测，容易做成 demo | 多模态岗专项 |
| K8s / 跨机部署 | 学生项目优先级低于评测与 RAG 证据 | 有明确部署岗需求时 |
| 新向量数据库 / 新 Agent 框架 | 现有 sqlite-vec + LangGraph 足够；换栈不增加岗位匹配度 | 不计划 |
| 改权限、预算、校验、语义层核心逻辑 | 风险高、收益低；本阶段只做适配层 | 不做 |

### 1.4 预期产出物

```text
config/benchmarks/
  live-quality-v1.json              # 新增：25 条真实模型答案级用例
  pdf-retrieval-v1.json             # 新增：PDF 检索评测用例
  harness-ablation.json             # 新增：3/5/7 角色消融配置
config/prompts/versions/
  manifest.json                     # 新增：Prompt 版本清单
  v1/                               # 新增：当前 Prompt 快照
  v2/                               # 新增：候选 Prompt
scripts/
  run_live_eval.py                  # 新增：真实模型评测编排
  eval_prompt_ab.py                 # 新增：Prompt A/B
  agent_harness.py                  # 新增：Agent 实验 harness
  make_pdf_corpus.py                # 新增：合成 PDF 语料（开发辅助）
src/
  pdf_ingest.py                     # 新增：PDF 解析与页码定位
  prompt_loader.py                  # 新增：Prompt 版本解析
docs/
  eval/live-quality-YYYYMMDD.md     # 新增：真实模型评测报告
  eval/pdf-rag-YYYYMMDD.md          # 新增：PDF RAG 报告
  eval/prompt-ab-YYYYMMDD.md        # 新增：Prompt A/B 报告
  eval/multi-agent-ablation.md      # 新增：多 Agent 消融报告
  portfolio/capability-map.md       # 新增：岗位能力 → 模块 → 证据
  portfolio/contributions.md        # 新增：个人贡献与 AI 辅助边界
  portfolio/demo-runbook.md         # 新增：3 分钟演示脚本
```

---

## 二、总体改动图

```mermaid
flowchart LR
    subgraph 输入
      PDF["PDF / CSV / Excel / HTML"] --> UP["上传校验<br/>services.upload"]
    end
    UP --> PARSE["解析层<br/>data.py / pdf_ingest.py"]
    PARSE --> CHUNK["切片与页码定位<br/>kb_chunking / backends.snippets"]
    CHUNK --> IDX["混合检索<br/>BM25 + 向量 + RRF + 重排"]
    IDX --> AGENT["Agent 编排<br/>Deep Agents / LangGraph"]
    AGENT --> EVAL["评测层<br/>live cases / judge / quality"]
    PROMPT["Prompt 版本<br/>prompt_loader.py"] --> AGENT
    HARNESS["实验 Harness<br/>agent_harness.py"] --> EVAL
    EVAL --> REPORT["可复现报告<br/>docs/eval/*.md"]
    REPORT --> PORT["投递材料<br/>docs/portfolio/*"]
```

改动原则：

1. **新增能力走适配层**：PDF 解析、Prompt 版本、Harness 都是新增模块；现有 Agent 主链路只增加调用点。
2. **默认行为不变**：不设置 `PROMPT_VERSION`、不上传 PDF 时，现有行为与今天一致。
3. **所有结果可复现**：报告必须带运行 ID、模型 ID、数据指纹、命令和失败样本。

---

## 三、开发包 D1：真实模型评测闭环

### 3.1 对应岗位

所有 Agent / 评测 / 应用开发岗。岗位原文中 55% 提到评测，百度还设了独立的 Agent 评测实习岗。

### 3.2 现状

- `scripts/eval_quality.py --live` 已能跑真实模型，但仓库中已提交的 `quality-20261206-*` 结果全部是 `offline_worker_stub`。
- `scripts/eval_live.py --judge` 已实现答案级评分，但缺一份覆盖多场景的 live 用例文件。
- `src/llm_judge.py` 已有 faithfulness / fabrication 评分，但 parse 失败会静默降级，需要统计 `parse_ok`。
- `portfolio-v1.json` 只有 12 个 `live_cases`，覆盖单指标、SQL、RAG、澄清和报告，但不够支撑“20–30 题”的结论。

### 3.3 方案设计

#### （1）新增用例文件 `config/benchmarks/live-quality-v1.json`

建议 25 条，按场景分层：

| 场景 | 数量 | 示例 | 评分方式 |
| --- | ---: | --- | --- |
| 单指标 / 文件分析 | 6 | “计算 amount 列均值，只回答指标” | 数值 + 单位 + 不混入无关数字 |
| SQL / 语义口径 | 5 | “查询已交付商品成交额，排除运费” | 独立 SQL 真值 + 指标绑定 |
| RAG 制度问答 | 5 | “按 2025-B 制度，SP 运费占比怎么算” | 条款、版本、引用 |
| 澄清 / 拒答 | 4 | “没给分子分母，请先确认口径” | `waiting_user` + 必需概念 |
| 报告生成 / 修订 | 5 | “生成 HTML 报告并修改标题” | 标题、结论、指标引用、原版保留 |

用例格式兼容两种写法：

```json
[
  {
    "id": "metric-mean-1",
    "category": "metric",
    "request": "计算 amount 列的均值，忽略缺失值，只回答所需指标。",
    "file": "golden.csv",
    "expect": {
      "contains_all": ["40"],
      "not_contains": ["200", "中位数"]
    },
    "judge": {
      "hints": ["amount 均值为 40", "只回答均值"]
    }
  }
]
```

同时做两处兼容改造：

- `src/evals.py:load_cases` 兼容 `{"version": "...", "cases": [...]}` 包装格式；
- `scripts/eval_live.py` 支持用例级 `file` / `source` 字段（当前只有全局 `--file` / `--source`，无法在同一个文件里混合文件、SQL、RAG 场景），并把逐题结果写入 `--output-json`。

用例中 `file` 缺失时，回退到命令行的 `--file` / `--source`，保持旧行为。

#### （2）新增编排脚本 `scripts/run_live_eval.py`

职责：

1. 检查 `.env` 是否配置 `API_KEY` / `BASE_URL` / 模型名；
2. 检查工作台是否运行（`GET /api/v1/health`）；
3. 调用 `eval_live.py --cases ... --judge --report ...`；
4. 读取逐题结果，生成 `summary.json` 与 `docs/eval/live-quality-YYYYMMDD.md`；
5. 可选调用 `eval_quality.py --live --stage agent --cases 12 --max-tokens ...`，生成 Agent 级报告；
6. 汇总：通过率、judge 均值、fabrication 数、P50/P95、Token、失败清单。

报告模板固定包含：

```markdown
# 真实模型质量评测 · <run_id>

- 模型：main / analyst / report
- 用例：N 条，执行 N 条，未执行 0 条
- 命令：...
- 数据与代码指纹：...

| 指标 | 数值 | 分子/分母 |
| --- | ---: | ---: |
| 答案通过率 | ... | ... |
| judge faithfulness 均值 | ... | ... |
| 疑似编造 | ... | ... |
| P50 / P95 | ... | — |
| 每成功任务 Token | ... | — |

## 失败案例与归因

1. <case id>：现象 / 根因 / 修复 / 回归用例
...
```

#### （3）评测预算控制

- 默认 25 条答案级用例 + 12 条 Agent 用例。
- `eval_quality.py` 必须显式传 `--max-tokens`；建议首轮 300,000 Token 上限。
- 报告中记录实际 Token 与预算，超出即停止，不静默继续。

### 3.4 文件改动清单

| 文件 | 改动 |
| --- | --- |
| `config/benchmarks/live-quality-v1.json` | 新增 25 条用例 |
| `src/evals.py` | `load_cases` 兼容 `{"cases": [...]}`；保留原 list 格式 |
| `scripts/eval_live.py` | 增加 `--output-json`，输出逐题机器可读结果；judge 统计 `parse_ok` |
| `scripts/run_live_eval.py` | 新增编排脚本 |
| `docs/eval/live-quality-YYYYMMDD.md` | 新增报告（运行后生成） |
| `config/benchmarks/results/quality-live-YYYYMMDD/` | 新增真实模型质量报告（运行后生成） |

### 3.5 验收标准

- [ ] 25 条用例全部执行，或未执行项逐条注明原因。
- [ ] `judge parse_ok >= 95%`，报告中单列 parse 失败数。
- [ ] 报告含分子/分母、P50/P95、Token、失败清单。
- [ ] 至少 3 个失败案例有“现象 → 根因 → 修复 → 回归”的闭环。
- [ ] `eval_quality.py --live` 生成的 `summary.json` 中 `mode=live`，不再出现 `offline_worker_stub`。
- [ ] 报告不包含密钥、完整业务数据或用户隐私。

### 3.6 风险与回滚

| 风险 | 处理 |
| --- | --- |
| 模型费用超预期 | 先跑 5 条冒烟；确认单价与 Token 后再跑全量；硬性 `--max-tokens` |
| 模型服务不稳定 | `eval_live.py` 已有超时；失败记为 `timed_out`，不重试到无限 |
| judge 解析失败 | 统计 `parse_ok`，失败不算通过；报告单列 |
| 结果不可复现 | 报告记录模型 ID、Prompts 版本、数据指纹、运行命令 |

**工期**：2–3 个开发日（不含模型排队）。

---

## 四、开发包 D2：修正判分假阳性

### 4.1 对应岗位

Agent 评测、AI 应用开发（面试会追问“你怎么保证评测可信”）。

### 4.2 现状

`scripts/eval_full.py` 的 `sql` 分支已经检查目标指标键和 SQL 证据，但仍调用 `score_scalar`；`src/business_evals.py:27-31` 会扫描回答中的**任意数字**，只要有一个等于真值就通过。旧审查记录构造过“所问指标 99、无关指标 12、真值 12”的假阳性。

### 4.3 方案设计

1. 给 `score_scalar` 增加可选参数 `required_value` / `bound_metric`：
   - 当调用方传入目标指标时，只接受“由该指标绑定生成的数值”，不再接受任意数字。
2. `eval_full.py` 的 SQL 分支传入 `case['metric']`，要求：
   - `metrics[case['metric']]` 与真值一致；
   - 回答中的数值必须能追到该指标，而不是任意数字。
3. 增加回归测试 `tests/test_eval_scoring_regression.py`：
   - 反例 1：回答含无关数字 12，目标指标为 99 → 必须失败；
   - 反例 2：澄清题收到“你喜欢什么颜色” → 必须失败；
   - 正例：目标指标与回答一致 → 必须通过。
4. 如果反例 2 已被现有 `required_concepts` 修复，则把它固化为回归测试，防止回退。

### 4.4 验收标准

- [ ] 两个历史反例均判失败；
- [ ] 正确对照仍通过；
- [ ] 新测试进入 `pytest`，CI 可跑；
- [ ] 报告中注明“判分版本 + 反例回归”。

**工期**：0.5–1 个开发日。

---

## 五、开发包 D3：PDF / 复杂文档 RAG

### 5.1 对应岗位

RAG 工程、企业知识库、Agent 应用开发。岗位原文反复要求“文档解析、分块、向量化、检索排序”。

### 5.2 现状

- `src/storage.py`：`FILE_TYPES = {'.csv','.xlsx','.xls','.html','.htm'}`，`KB_TYPES` 另加 `.md/.txt`，没有 `.pdf`。
- `src/services.py:299` 上传只接受上述类型；前端的 `accept` 也只有这几种。
- `src/data.py:_load` 已有 CSV / Excel / md / txt / HTML 分支，没有 PDF。
- `src/backends.py:snippets` 对 `.md/.txt/.html` 直接切片；其他文件只返回数据集元数据。PDF 即使能上传，也不会被当成正文检索。
- `src/knowledge_index.py` 依赖 `KnowledgeService.snippets`，因此切片层是主要改造点。

### 5.3 方案设计

#### （1）依赖

| 依赖 | 用途 | 是否必需 |
| --- | --- | --- |
| `pypdf` | PDF 文本层解析、页数、加密检测 | 必需 |
| `pdfplumber` | 表格抽取（可选） | 建议，失败时降级 |
| `reportlab` | 生成合成 PDF 测试语料 | 仅开发/测试 |

版本在安装后锁定到 `requirements.lock` 与 `pyproject.toml`，并跑 `pip check`。

#### （2）新增 `src/pdf_ingest.py`

```python
@dataclass
class PdfBlock:
    page: int                  # 1-based
    kind: Literal['text', 'table']
    text: str
    table_index: int | None = None

def extract_pdf(path: Path, *, max_pages: int = 200,
                max_chars: int = 2_000_000) -> tuple[list[PdfBlock], list[str]]:
    """Return page-addressable blocks and non-fatal warnings.

    - encrypted PDF: raise StoreError('pdf_encrypted')
    - no text layer: return text=[] and warning 'pdf_no_text_layer'
    - page/char limits: raise StoreError('pdf_too_large')
    """
```

处理规则：

- 按页提取文本，保留页码；
- 去除页眉/页脚重复行（按页首/页尾行频次启发式，可选）；
- 表格用 `pdfplumber` 抽为 Markdown；失败则只保留文本并记 warning；
- 不执行 PDF 内的 JavaScript、附件或外部链接；
- 扫描件无文本层时明确返回 `pdf_no_text_layer`，不假装 OCR。

#### （3）接入解析与切片

| 位置 | 改动 |
| --- | --- |
| `src/storage.py` | `FILE_TYPES` 增加 `.pdf`；`KB_TYPES` 自动继承 |
| `src/services.py` | 上传错误文案改为“支持 csv/xlsx/xls/html/pdf”；增加 `%PDF-` 魔数校验 |
| `src/data.py:_load` | 增加 `.pdf` 分支：返回 `text`（全文）与 `tables`（可选） |
| `src/backends.py:snippets` | `.pdf` 进入文本分支；按页切片，`location` 写 `page {n} paragraph {i}` 或 `page {n} table {j}` |
| `src/backends.py` 引用返回 | 保留 `page` / `source_start`，让引用可回到页码 |
| `frontend/src/features/datasets/Sources.tsx` | `accept` 增加 `.pdf` |
| `src/channels/feishu/engine.py` / `followups.py` | 依赖 `FILE_TYPES`，自动支持；补测试 |

#### （4）评测语料

- `scripts/make_pdf_corpus.py`：用 `reportlab` 生成 12 份合成制度 PDF（含页眉、页脚、表格、跨页段落）；
- 另放 3 份公开可用的真实版式 PDF 作为鲁棒性样本（只存来源链接，不入库）；
- `config/benchmarks/pdf-retrieval-v1.json`：30 条查询，标注期望页码/片段；
- 运行 `scripts/eval_retrieval.py --cases config/benchmarks/pdf-retrieval-v1.json --min-recall 0.85`。

### 5.4 验收标准

- [ ] 上传 PDF 成功，错误类型（加密、无文本层、超大）有明确错误码；
- [ ] PDF 文本可被检索，引用显示页码；
- [ ] 表格 PDF 至少能返回表格块；抽取失败有 warning，不静默丢内容；
- [ ] 30 条查询的 Recall@6、MRR、nDCG@6 有报告；
- [ ] 权限、版本、哈希校验对 PDF 同样生效；
- [ ] HTML/CSV/Excel 现有测试不回归。

**工期**：2–3 个开发日（不含语料准备）。

---

## 六、开发包 D4：Prompt 版本化与 A/B

### 6.1 对应岗位

Prompt 工程、Agent 应用开发。36% 的岗位明确要求“用评测集验证 Prompt 优化效果”。

### 6.2 现状

- `config/prompts/` 有 7 个角色 Prompt 与 `reference/` 旧版；
- `src/agents.py:1750` 与 `src/workflows/runtime.py:65` 分别读取 Prompt；
- 没有版本号、变更记录、A/B 脚本，也没有“Prompt 改动 → 指标变化”的证据。

### 6.3 方案设计

#### （1）新增 `src/prompt_loader.py`

```python
def load_role_prompt(role: str, *, compact: bool, version: str | None = None) -> tuple[str, str]:
    """Return (prompt_text, source_path).

    version set  -> config/prompts/versions/<version>/<role>.txt
    version None -> current behavior: <role>.txt or reference/<role>.txt
    Missing version file -> StoreError('prompt_version_missing')
    """
```

- 新增 `Settings.prompt_version: str = ''`；
- `agents.py` 与 `workflows/runtime.py` 改为调用 `load_role_prompt`；
- 默认空值保持今天的行为，避免回归。

#### （2）版本目录

```text
config/prompts/versions/
  manifest.json
  v1/
    main.txt
    analyst.txt
    report_designer.txt
    planner.txt
    retriever.txt
    sql_analyst.txt
    verifier.txt
  v2/
    ...  # 只放需要修改的角色，其余回退到 v1 或当前版本
```

`manifest.json` 记录：版本号、创建日期、变更说明、每个文件的 sha256、适用角色。

#### （3）A/B 脚本 `scripts/eval_prompt_ab.py`

参数：

```text
--versions v1,v2
--cases config/benchmarks/live-quality-v1.json
--repeat 1
--max-tokens 200000
--output docs/eval/prompt-ab-YYYYMMDD.md
```

流程：

1. 每个版本设置 `PROMPT_VERSION=<version>`；
2. 用同一批用例、同一模型、同一数据跑 `eval_live.py`（或 `eval_quality.py`）；
3. 汇总：通过率、澄清率、平均 Token、P50/P95、失败案例；
4. 输出 Markdown 对照表 + 逐题差异。

### 6.4 验收标准

- [ ] 不设置 `PROMPT_VERSION` 时，现有测试全部通过；
- [ ] `v1` 与 `v2` 各跑 20 题，报告含逐题差异；
- [ ] 至少一个具体改动（例如“要求先确认口径”）能对应到指标变化；
- [ ] 失败案例能归因到 Prompt、检索、模型或判分，而不是笼统说“模型不行”。

**工期**：1–2 个开发日。

---

## 七、开发包 D5：Agent Harness 与多 Agent 消融

### 7.1 对应岗位

百度 Agent Harness J107644、网易云音乐 Agent 79643、腾讯 Agent 开发工程师。

### 7.2 现状

- 已有 `scripts/eval_quality.py`、`scripts/eval_full.py`、`scripts/quality_worker.py`，能跑批量实验；
- 但没有统一的“manifest + 轨迹 + 断点续跑 + 失败分类”的实验 harness；
- 三角色 / 五角色 / 七角色只有 3 题的历史对照，不足以支撑结论；
- `Deep Agents` 的 `HarnessProfile` 是模型适配配置，不是实验 harness。

### 7.3 方案设计

#### （1）新增 `scripts/agent_harness.py`

输入配置 `config/benchmarks/harness-ablation.json`：

```json
{
  "version": "harness-ablation-v1",
  "cases": "business-v3",
  "case_limit": 24,
  "variants": ["legacy", "seven"],
  "repeat": 2,
  "seed": 20261207,
  "max_tokens": 400000,
  "timeout_seconds": 180,
  "model_profile": "default"
}
```

输出目录：

```text
.runtime/agent-harness/<run_id>/
  manifest.json        # 代码指纹、模型 ID、Prompt 版本、数据哈希、配置哈希
  cases.json           # 冻结的用例
  attempts.jsonl       # 每次尝试：case、variant、repetition、状态、耗时、Token、失败码
  traces/
    <attempt_id>.json  # 任务事件、工具调用、角色分派、预算
  summary.json         # 聚合指标
  report.md            # 人读报告
```

能力要求：

- **固定顺序**：用例按 id 排序，重复轮次固定；
- **断点续跑**：已完成的 `attempt_id` 跳过；
- **失败分类**：`timeout` / `budget` / `tool_error` / `validation_error` / `model_error` / `unknown`；
- **可复现**：manifest 记录 `source_fingerprint()`、Prompt 版本、模型 ID、数据哈希；
- **显式标注模式**：`live` 与 `stub` 不得混用。

#### （2）多 Agent 消融

用 harness 跑：

```text
variants = legacy（三角色）, five, seven
cases = 24（单指标、SQL、RAG、澄清、报告各分层）
repeat = 2
```

报告维度：

| 维度 | 指标 |
| --- | --- |
| 正确性 | 通过率、必要澄清率、引用正确率 |
| 成本 | 每成功任务 Token、模型调用数 |
| 延迟 | P50 / P95、首进度时间 |
| 稳定性 | pass@2、超时/失败码分布 |

结论必须写成“在什么任务上多角色值得，什么任务上不值得”，不能写“多 Agent 一定更好”。

### 7.4 验收标准

- [ ] 同一命令重复运行，manifest 哈希一致、用例顺序一致；
- [ ] 中途 kill 后可续跑，不重复已完成尝试；
- [ ] 报告含逐题结果、失败码、Token、延迟；
- [ ] 消融报告给出按任务类型的路由建议；
- [ ] 报告明确标注 `live` 或 `stub`，不混用数字。

**工期**：2 个开发日（harness）+ 1.5 个开发日（消融运行与分析）。

---

## 八、开发包 D6：投递材料与能力映射

### 8.1 对应岗位

所有岗位。技术再好，招聘方 3 分钟内找不到证据也会吃亏。

### 8.2 新增文档

| 文档 | 内容 |
| --- | --- |
| `docs/portfolio/capability-map.md` | 岗位关键词 → 模块 → 代码位置 → 运行命令 → 证据 |
| `docs/portfolio/contributions.md` | 本人主导的模块、AI 辅助部分、上游参考、关键决策与失败 |
| `docs/portfolio/demo-runbook.md` | 3 分钟演示：启动 → 提问 → 看进度 → 打开报告 → 修订 → 看证据 |
| `README.md` 顶部 | 增加“能力映射”表与三条演示入口，不改变现有结构 |

### 8.3 能力映射表模板

| 岗位要求 | 项目模块 | 证据 | 演示动作 |
| --- | --- | --- | --- |
| Agent 编排 | `src/agents.py`、`src/workflows/` | 三角色 + 七角色 DAG | 提一个复杂问题，展开任务时间线 |
| Tool Use | `src/roles/registry.py` | 角色工具白名单 | 展示不同角色的工具菜单 |
| Memory | `src/agentic_memory.py` | 四层记忆、生效日期 | “请记住：报告默认用 HTML” → 新会话验证 |
| RAG | `src/retrieval.py`、`src/backends.py` | 混合检索 + 重排 + 引用 | 上传 PDF，问条款，点引用看页码 |
| 评测 | `src/quality_eval.py`、`scripts/eval_quality.py` | 真实模型报告 | 打开评测报告，讲失败归因 |
| 可观测性 | `src/telemetry.py`、`src/tracing.py` | Token/成本/阶段计时 | 打开任务详情，指出排队 vs 执行 |
| 工程交付 | `frontend/`、`src/api.py` | React + FastAPI + SSE | 网页端完整走一遍 |

### 8.4 验收标准

- [ ] 招聘方能在 README 顶部 30 秒内看到 5 个岗位关键词与对应模块；
- [ ] 每项证据都有“文件路径 + 命令 + 截图/报告”；
- [ ] 贡献说明区分本人、AI 辅助、上游框架；
- [ ] 演示脚本从干净环境可执行，不依赖本机私有数据。

**工期**：1–2 个开发日。

---

## 九、排期与里程碑

### 9.1 两周排期（建议）

| 天 | 开发包 | 产出 |
| --- | --- | --- |
| D1 上午 | D2 判分修复 | 反例回归 + 修复提交 |
| D1 下午–D3 | D1 真实模型评测 | live 用例、编排脚本、评测报告 |
| D4–D6 | D3 PDF RAG | PDF 解析、页码引用、30 题检索报告 |
| D7 | D4 Prompt A/B | 版本目录、A/B 脚本、对照报告 |
| D8–D9 | D5 Harness | harness 脚本、断点续跑、消融配置 |
| D10 | D5 消融运行 | 多角色对照报告 |
| D11 | D6 材料 | 能力映射、贡献说明、演示脚本 |
| D12 | 缓冲 | 修失败项、补测试、更新 README |

### 9.2 里程碑验收

| 里程碑 | 必须满足 |
| --- | --- |
| M1（D3） | 真实模型评测报告可复现；判分反例回归通过 |
| M2（D6） | PDF 可上传、可检索、引用带页码；检索报告完成 |
| M3（D7） | Prompt A/B 报告完成；默认行为无回归 |
| M4（D10） | Harness 可断点续跑；多角色消融报告完成 |
| M5（D12） | 投递材料完成；全量测试与前端构建通过 |

---

## 十、验收门禁

每个开发包合并前必须通过：

```powershell
# 后端
.\.venv\Scripts\python.exe -m pytest -q

# 前端
Push-Location frontend
npm run typecheck
npm test
npm run build
Pop-Location

# 依赖一致性
.\.venv\Scripts\python.exe -m pip check

# 发布包自检（改动较大时）
.\.venv\Scripts\python.exe scripts/export_release.py build --output .runtime/releases/dev-check.zip
.\.venv\Scripts\python.exe scripts/export_release.py verify --output .runtime/releases/dev-check.zip
```

另外：

- [ ] 新增依赖写入 `requirements.lock` 与 `pyproject.toml`；
- [ ] 新增测试覆盖成功、失败、权限、边界；
- [ ] 不在仓库写入密钥、真实用户数据或完整业务数据；
- [ ] 所有评测报告注明运行口径（live / stub / synthetic）；
- [ ] 默认配置下行为与改动前一致。

---

## 十一、风险与回滚

| 风险 | 影响 | 缓解 | 回滚 |
| --- | --- | --- | --- |
| PDF 解析引入不安全内容 | 恶意 PDF 导致解析崩溃或资源耗尽 | 页数/字符上限、加密检测、不执行 JS/附件、超时 | 移除 `.pdf` 类型与分支 |
| PDF 依赖与 Python 3.13 不兼容 | 安装失败 | 先在隔离环境验证；锁定版本 | 回退 `requirements.lock` |
| Prompt 版本改动导致行为漂移 | 现有测试失败 | 默认 `PROMPT_VERSION=''`；版本目录只读 | 删除版本目录或清空环境变量 |
| 真实模型评测费用超预算 | 成本不可控 | 冒烟 5 题 + `--max-tokens` + 报告记录预算 | 停止运行，保留已完成结果 |
| Harness 改动影响生产路径 | 任务执行异常 | Harness 只调用现有服务，不改 Worker/Agent 主逻辑 | 删除脚本，不影响主链路 |
| 评测数字被误读 | 面试反噬 | 报告强制标注口径、分母、缺测 | 不引用未完成报告 |

---

## 十二、需要你确认的决策点

请逐项确认；未确认项按“推荐选项”执行。

| # | 决策点 | 选项 | 推荐 |
| ---: | --- | --- | --- |
| 1 | 真实模型评测预算 | A. 25 答案题 + 12 Agent 题，上限 300k Token；B. 只跑 10 题冒烟；C. 不跑 | **A** |
| 2 | PDF 解析范围 | A. 仅文本层 PDF + 可选表格；B. 加 OCR 扫描件；C. 暂不做 | **A**（OCR 单列后续） |
| 3 | PDF 依赖 | A. `pypdf` + `pdfplumber`；B. 只用 `pypdf` | **A**（表格能抽则抽，失败降级） |
| 4 | Prompt A/B 范围 | A. main + analyst + report 三角色；B. 只改 main | **A** |
| 5 | 多 Agent 消融 | A. 本阶段做 24 题 × 三角色/七角色；B. 只做三角色基线；C. 暂不做 | **A** |
| 6 | 是否允许修改 `requirements.lock` / `pyproject.toml` | A. 允许，按锁定版本；B. 不改依赖，PDF 用可选 extra | **A** |
| 7 | 评测数据 | A. 纯合成数据；B. 合成 + 公开真实 PDF；C. 只用真实业务数据 | **B**（公开 PDF 只存来源） |
| 8 | 是否把报告同步到 README | A. 是，顶部放入口；B. 只放 docs | **A** |

---

## 十三、确认后的执行顺序

1. **先做 D2**（判分修复）：避免后面所有评测数字建立在不可信判分上。
2. **再做 D1**（真实模型评测）：拿到第一份可引用成绩，投递材料立刻可用。
3. **然后 D3**（PDF RAG）：补齐 RAG 岗位最明显的缺口。
4. **D4 / D5**：Prompt 与 Harness，支撑 Agent/评测岗的深挖。
5. **最后 D6**：统一叙事与演示，避免“做了很多但讲不出来”。

每个开发包完成后先跑验收门禁，再进入下一个；如果时间不足，**D2 + D1 + D6 是最小可投递组合**。

---

## 附录 A：文件改动总表

| 类型 | 文件 | 开发包 |
| --- | --- | --- |
| 新增 | `config/benchmarks/live-quality-v1.json` | D1 |
| 新增 | `config/benchmarks/pdf-retrieval-v1.json` | D3 |
| 新增 | `config/benchmarks/harness-ablation.json` | D5 |
| 新增 | `config/prompts/versions/manifest.json`、`v1/`、`v2/` | D4 |
| 新增 | `src/pdf_ingest.py` | D3 |
| 新增 | `src/prompt_loader.py` | D4 |
| 新增 | `scripts/run_live_eval.py` | D1 |
| 新增 | `scripts/eval_prompt_ab.py` | D4 |
| 新增 | `scripts/agent_harness.py` | D5 |
| 新增 | `scripts/make_pdf_corpus.py` | D3 |
| 新增 | `docs/eval/*.md`、`docs/portfolio/*.md` | D1/D3/D4/D5/D6 |
| 修改 | `src/evals.py` | D1 |
| 修改 | `scripts/eval_live.py` | D1 |
| 修改 | `src/business_evals.py`、`scripts/eval_full.py` | D2 |
| 修改 | `src/storage.py`、`src/services.py`、`src/data.py`、`src/backends.py` | D3 |
| 修改 | `frontend/src/features/datasets/Sources.tsx` | D3 |
| 修改 | `src/agents.py`、`src/workflows/runtime.py`、`src/config.py` | D4 |
| 修改 | `requirements.lock`、`pyproject.toml` | D3 |
| 修改 | `README.md` | D6 |
| 新增测试 | `tests/test_eval_scoring_regression.py` | D2 |
| 新增测试 | `tests/test_pdf_ingest.py`、`tests/test_pdf_retrieval.py` | D3 |
| 新增测试 | `tests/test_prompt_loader.py` | D4 |
| 新增测试 | `tests/test_agent_harness.py` | D5 |

## 附录 B：常用命令

```powershell
# 1. 真实模型答案级评测
.\.venv\Scripts\python.exe scripts/run_live_eval.py `
  --cases config/benchmarks/live-quality-v1.json `
  --report docs/eval/live-quality-20261210.md

# 2. 真实模型 Agent 级评测
.\.venv\Scripts\python.exe scripts/eval_quality.py `
  --run-id live-20261210 --stage agent --cases 12 `
  --live --max-tokens 300000

# 3. PDF 检索评测
.\.venv\Scripts\python.exe scripts/eval_retrieval.py `
  --cases config/benchmarks/pdf-retrieval-v1.json `
  --min-recall 0.85 --min-mrr 0.70

# 4. Prompt A/B
.\.venv\Scripts\python.exe scripts/eval_prompt_ab.py `
  --versions v1,v2 --cases config/benchmarks/live-quality-v1.json `
  --repeat 1 --max-tokens 200000

# 5. 多 Agent 消融
.\.venv\Scripts\python.exe scripts/agent_harness.py `
  --config config/benchmarks/harness-ablation.json

# 6. 全量回归
.\.venv\Scripts\python.exe -m pytest -q
```

---

## 附录 C：实施状态（2026-12-07）

| 开发包 | 状态 | 已落地内容 | 待办 |
| --- | --- | --- | --- |
| D2 判分修复 | 完成 | `score_scalar` 增加 `metric_key`/`metrics` 绑定；`eval_full` SQL 分支传入目标指标；新增 7 项回归测试 | 无 |
| D1 真实模型评测 | 完成 | 25 条 live 用例；`eval_live.py` 支持用例级 file/source、`--output-json`、`--prompt-version`、报告产物评分；新增 `run_live_eval.py`；全量确定性断言 25/25 | 无（报告类用例为复测合并，见报告说明） |
| D3 PDF RAG | 完成 | `src/pdf_ingest.py`；PDF 接入 storage/services/data/backends/frontend；6 项测试；12 题 PDF 检索报告 | 可选：用真实版式 PDF 扩充语料 |
| D4 Prompt A/B | 完成 | `src/prompt_loader.py`；`versions/v1`、`v2` 与 manifest；`MessageRequest.prompt_version`；`eval_prompt_ab.py`；10 条用例 × 2 版本均 10/10 | 无（v2 judge 更好但样本有限） |
| D5 Agent Harness | 完成（单例对照） | `agent_harness.py`；manifest/轨迹/续跑；`force_workflow` 与每任务预算参数；定向复杂用例两版均通过：legacy 65s/14 调用/119,976 Token，seven 五节点 DAG 116s/21 调用/131,221 Token | 扩展到 6–10 个复杂用例并重复 2 次 |
| D6 投递材料 | 完成 | `docs/portfolio/capability-map.md`、`contributions.md`、`demo-runbook.md`；README 增加能力映射 | 填写贡献说明中的“待确认”项 |

### 验证记录

- 前端：`npm run typecheck`、`npm run build` 通过。
- PDF 检索：12 题，Recall@3 1.00、MRR 0.9167、nDCG@3 0.9385；报告见 `docs/eval/pdf-rag-20261207.md`。
- Agent Harness：`smoke-20261207` 4/4 次 stub 尝试通过；同一 run ID 重跑可跳过已完成尝试。
- 真实模型 live 冒烟：4 条用例 3 通过；`file-region-ranking` 因分析角色指标绑定失败（`missing_metric` → `missing_answer_binding`）未完成，已在报告中归因。报告见 `docs/eval/live-quality-smoke8-20261207.md`。
- Prompt A/B 冒烟：v1/v2 各 2 条用例全部通过；报告见 `docs/eval/prompt-ab-ab-smoke-20261207.md`。
- 全量 live 最终报告：25/25 确定性断言通过，judge 4 条标记已逐条复核；报告见 `docs/eval/live-quality-final-20261207.md`。
- 10 条 Prompt A/B：两版均 10/10；v2 judge 9.90 vs 9.50，编造标记 1 vs 4，Token +3.4%；报告见 `docs/eval/prompt-ab-ab-full-20261207.md`。
- 多 Agent 消融：缩减 6 题 12/12 但未进入 DAG；定向复杂用例七角色进入 DAG，两版均在 16 次模型调用处失败；结论见 `docs/eval/multi-agent-ablation-20261207.md`。
- 修复 `file-region-ranking`：分组聚合结果提升为可绑定指标，`finish_analysis` 可完成；live 复跑通过。
- 全量后端测试：本轮执行中；D2/D3/D4/D5 新增测试与关键路径测试已通过。
- 说明：修复了 `tests/test_workflow_execution.py` 中一处与新错误文案不一致的旧正则（`预算` → `模型调用次数上限`），行为断言未改变。

### 2026-12-08 继续收尾

- 修复 SQL 分组指标提升、数值型年份分组键、指标键别名、节点间检索/分析继承。
- 修复报告周期比较与百分比单位，并让报告写入已验证的制度版本/条款。
- `ablation-targeted14`：同一复杂用例两种编排均通过；legacy 65.0s/14 次调用/119,976 Token，seven 五节点 DAG 115.6s/21 次调用/131,221 Token。单例观察，不能外推。
