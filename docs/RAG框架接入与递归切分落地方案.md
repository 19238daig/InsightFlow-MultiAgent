# RAG 框架接入与递归切分落地方案

**文档状态**　待确认，确认后才进入开发
**目标**　在不破坏现有权限、版本、引用和评测边界的前提下，把 LangChain 接入 RAG 层，并引入递归切分
**审查日期**　2026-12-08
**依据**
- [RAG 现有实现](#二当前-rag-基线)（`src/backends.py`、`src/kb_chunking.py`、`src/vector_index.py`、`src/knowledge_index.py`）
- [检索评测](eval/README.md)
- [架构说明](ARCHITECTURE.md)

---

## 一、选型结论

**选 LangChain，不选 Agno。**

| 维度 | LangChain | Agno |
| --- | --- | --- |
| 现有依赖 | 已有 `langchain==1.4.7`、`langchain-core==1.6.13` | 未安装 |
| 与现有 Agent 栈关系 | Deep Agents / LangGraph 同生态，可共用 `Document`、`BaseRetriever` | 第二套 Agent/知识框架，与 Deep Agents 重叠 |
| 切入成本 | 只需补 `langchain-text-splitters` | 需引入新依赖、知识库/向量库抽象和迁移 |
| 风险 | 低，可做薄适配层 | 高，容易出现两套编排、两套权限 |
| 本方案用途 | 递归切分 + Document/Retriever 适配 | 不采用 |

**准确说法**：LangChain 负责“文档/切分/检索接口”，底层索引、权限、版本和引用仍由现有代码负责。不是把整个 RAG 换成 LangChain，也不是引入第二套 Agent。

---

## 二、当前 RAG 基线

| 环节 | 当前实现 | 文件 |
| --- | --- | --- |
| 文档解析 | CSV/Excel/HTML/MD/TXT；PDF 用 pypdf + pdfplumber，保留页码 | [data.py](../src/data.py) · [pdf_ingest.py](../src/pdf_ingest.py) |
| 切片 | 自研 `sentence-semantic-v2`，默认 800/240；支持 fixed/sentence/semantic/section | [kb_chunking.py](../src/kb_chunking.py) |
| 向量索引 | SQLite + sqlite-vec；不可变 generation、manifest 签名、embedding cache | [vector_index.py](../src/vector_index.py) · [knowledge_index.py](../src/knowledge_index.py) |
| Embedding | Ollama bge-m3（1024 维）；本地 hashed n-gram 降级 | [vector_index.py](../src/vector_index.py) |
| 稀疏检索 | 自研 BM25（中文单字 + 英文词） | [retrieval.py](../src/retrieval.py) |
| 融合 | 自研 RRF | [retrieval.py](../src/retrieval.py) |
| 重排 | 可选 bge-reranker-v2-m3（sentence-transformers） | [reranker.py](../src/reranker.py) |
| 权限/版本 | 返回前重新核对文件权限与 hash；旧索引不越权 | [backends.py](../src/backends.py) |
| 引用 | file_id、source_hash、location、source_start/end | [backends.py](../src/backends.py) · [pdf_ingest.py](../src/pdf_ingest.py) |
| 评测 | Recall@K / MRR / nDCG@K；PDF 与切片评测 | [retrieval_evals.py](../src/retrieval_evals.py) |

**关键约束**：

1. 现有 `snippets` 返回 `dict`，包含 `file_id`、`name`、`hash`、`location`、`source_start`、`source_end`、`text`。
2. `KnowledgeIndex.signature` 包含 chunker 签名；切换切分策略必须让旧索引失效并重建。
3. 权限、版本、引用校验必须在应用层；不能因为接入框架绕过。

---

## 三、范围与非目标

### 3.1 本阶段要做

1. 引入 `langchain-text-splitters`，实现 **递归切分**。
2. 增加 LangChain `Document` / `BaseRetriever` 薄适配层。
3. 增加配置开关，默认行为不变；用评测决定是否把递归切分设为默认。
4. 补齐单元、集成、回归和评测。

### 3.2 本阶段不做

- 不引入 Agno。
- 不把 sqlite-vec 换成 FAISS/Chroma/Milvus。
- 不用 LangChain `RetrievalQA` 替换现有 Agent 工具链。
- 不重写 BM25/RRF/重排；它们继续由现有代码负责。
- 不一次性删掉现有 `semantic` 切分；保留回退。

---

## 四、方案设计

### 4.1 递归切分

#### （1）依赖

```text
langchain-text-splitters==<与 langchain 1.4.7 兼容的版本>
```

安装后锁定到 `requirements.lock` 与 `pyproject.toml`，跑 `pip check`。不引入 `langchain-community`。

#### （2）实现位置

新增 `src/langchain_rag/splitter.py`：

```python
from langchain_text_splitters import RecursiveCharacterTextSplitter

RECURSIVE_SEPARATORS = [
    "\n\n", "\n",
    "。", "！", "？", "；",
    "，", "、", " ",
    "",
]

def recursive_ranges(text: str, *, chunk_size: int, overlap: int) -> list[tuple[int, int]]:
    """Return (start, end) offsets into the original text.

    Use split_text() and locate each returned chunk from a moving cursor so
    whitespace stripping inside LangChain cannot shift the citation offsets.
    Falls back to the existing chunk_ranges on any inconsistency.
    """
```

实现要点：

- `keep_separator=True`，保留中文句末标点。
- `split_text()` 返回 chunk 后，用 `text.find(chunk, cursor)` 定位；找不到或越界时回退到现有 `chunk_ranges`，并记录 fallback。
- 保证：
  - 第一个 chunk `start=0`；
  - 最后一个 chunk `end=len(text)`；
  - 每个 `end > start`；
  - chunk 文本严格等于 `text[start:end]`；
  - 相邻 chunk 有 `overlap` 时允许重叠，但不能跳过原文。
- 空文本、单段短文本、超长无标点文本、代码块、表格文本都要有测试。

#### （3）接入 `Chunking`

在 [`src/kb_chunking.py`](../src/kb_chunking.py)：

- `Chunking` 增加 `recursive` 策略（`strategy not in {...}` 校验同步更新）。
- `chunk_ranges` 在 `strategy == 'recursive'` 时惰性导入 `recursive_ranges`，避免循环依赖。
- `CHUNKER_VERSION` 从 `sentence-semantic-v2` 升到 `recursive-v1` 或 `sentence-semantic-v3`，使旧索引失效。
- 默认策略**先不改**：`Chunking(strategy='semantic')` 保持现状；通过配置切换。
- 新增 `config/kb_chunking.json` 示例：

```json
{
  "parameters": {
    "chunk_size": 800,
    "overlap": 240,
    "strategy": "recursive",
    "min_topic_chars": 280,
    "similarity_drop": 0.12
  }
}
```

> 该文件不存在时仍使用现有默认；是否提交为默认配置由评测结果决定。

#### （4）切片入口调整

当前 `src/backends.py:snippets` 和 `src/pdf_ingest.py:blocks_to_chunks` 都是“先按段落，再 chunk_ranges”。递归切分需要看到完整文本才能利用 `\n\n`、`。` 等分隔符：

- 文本分支：`strategy == 'recursive'` 时对整段文本调用一次 `chunk_ranges(text)`，不再逐 `prose_blocks`。
- PDF 分支：每页文本调用一次 `chunk_ranges(page_text)`，location 仍写 `page N paragraph M` 或 `page N chars a-b`。
- 非递归策略保持现有路径，确保行为不变。

### 4.2 LangChain RAG 适配层

新增 `src/langchain_rag/`：

| 文件 | 职责 |
| --- | --- |
| `documents.py` | `snippet_to_document()` / `document_to_snippet()`；metadata 保留 file_id、hash、location、source_start/end、chunk_id |
| `retriever.py` | `KnowledgeRetriever(BaseRetriever)`；`_get_relevant_documents()` 调 `KnowledgeService.semantic_search()`，返回 `list[Document]` |
| `splitter.py` | 递归切分 |
| `__init__.py` | 导出 |

`KnowledgeRetriever` 只做适配，不复制权限逻辑：

```python
class KnowledgeRetriever(BaseRetriever):
    service: Any
    session_id: str
    k: int = 6

    def _get_relevant_documents(self, query, *, run_manager=None):
        items = self.service.semantic_search(self.session_id, query, limit=self.k)
        return [snippet_to_document(item) for item in items]
```

接入方式：

- `Settings.rag_engine: Literal['native', 'langchain'] = 'native'`。
- `KnowledgeService.retriever(session_id, k)` 返回适配器。
- `KnowledgeService.retrieve(session_id, query, limit)`：
  - `native`：现有 `semantic_search`；
  - `langchain`：走 `KnowledgeRetriever`，再转回现有 `dict` 结构。
- `search_kb` / `kb_semantic_search` 工具继续调用 `retrieve()`，工具输出 schema 不变。
- 这样 LangChain 真正参与检索路径，而不是只放一个未使用的类。

**不做**：首期不实现 LangChain `VectorStore` 包装。原因是现有 sqlite-vec 索引、权限、代际和哈希都在应用层，包装容易产生第二套真相；等适配层稳定后再评估。

### 4.3 与现有边界的兼容

| 边界 | 处理 |
| --- | --- |
| 权限 | 仍由 `KnowledgeService` 在返回前重新解析文件、核对 hash；LangChain 适配器不直接读文件 |
| 索引代际 | `KnowledgeIndex.signature` 包含 chunker 签名；切换 recursive 自动触发重建 |
| 引用 | `Document.metadata` 原样保留 `source_start/end`；转回 snippet 时不丢字段 |
| Agent 工具 | `search_kb` / `kb_semantic_search` 的输入输出不变 |
| 评测 | 继续用 `retrieval_evals.py` 的 Recall/MRR/nDCG |

---

## 五、文件改动清单

| 类型 | 文件 | 改动 |
| --- | --- | --- |
| 依赖 | `pyproject.toml`、`requirements.lock` | 增加 `langchain-text-splitters` |
| 新增 | `src/langchain_rag/__init__.py` | 导出 |
| 新增 | `src/langchain_rag/splitter.py` | 递归切分与偏移回退 |
| 新增 | `src/langchain_rag/documents.py` | snippet ↔ Document |
| 新增 | `src/langchain_rag/retriever.py` | `KnowledgeRetriever(BaseRetriever)` |
| 修改 | `src/kb_chunking.py` | 增加 `recursive` 策略、版本号、委托 |
| 修改 | `src/backends.py` | recursive 整段切片；`retrieve()` / `retriever()`；`rag_engine` |
| 修改 | `src/pdf_ingest.py` | PDF 每页整段递归切片 |
| 修改 | `src/config.py` | `rag_engine` 设置 |
| 修改 | `.env.example` | `RAG_ENGINE`、`KB_CHUNK_STRATEGY` 示例 |
| 新增 | `config/kb_chunking.json` | 可选递归配置（评测后决定是否默认） |
| 新增测试 | `tests/test_recursive_chunking.py` | 偏移、中文分隔、重叠、空文本、回退 |
| 新增测试 | `tests/test_langchain_retriever.py` | Document metadata、k、权限/过期过滤 |
| 修改测试 | `tests/test_kb_chunking_benchmark.py` | signature 与 recursive 覆盖 |
| 修改测试 | `tests/test_pdf_ingest.py` | PDF recursive 页码 |
| 新增脚本 | `scripts/compare_rag_engines.py` | native vs langchain、semantic vs recursive 对照 |
| 文档 | `README.md`、`docs/ARCHITECTURE.md`、`docs/eval/README.md` | 更新 RAG 说明与评测入口 |

---

## 六、配置

| 配置 | 默认 | 说明 |
| --- | --- | --- |
| `RAG_ENGINE` | `native` | `native` 现有路径；`langchain` 走 `KnowledgeRetriever` |
| `KB_CHUNK_STRATEGY` | 空（用 `semantic`） | `recursive` 时启用递归切分 |
| `KB_CHUNK_SIZE` / `KB_CHUNK_OVERLAP` | 800 / 240 | 与现有 `Chunking` 一致 |
| `EMBEDDING_BACKEND` | `auto` | 不变 |
| `RERANKER_MODEL_PATH` | 空 | 不变 |

`.env.example` 只加注释示例，不改变默认行为。

---

## 七、评测与验收

### 7.1 对照矩阵

| 维度 | 配置 A | 配置 B |
| --- | --- | --- |
| 切分 | `semantic` 800/240（当前） | `recursive` 800/240 |
| 检索引擎 | `native` | `langchain` |
| 重排 | 关闭 | 关闭（首轮只比切分/引擎） |

### 7.2 数据集

- 现有 `tests/evals/retrieval_cases.json`（合成短文档，60 查询）；
- `config/benchmarks/pdf-retrieval-v1.json`（12 题 PDF）；
- 开发/留出划分沿用现有 `acceptance_suite.py` 的 split；
- 可加一组中文长段落（含标题、列表、代码块）验证递归分隔符。

### 7.3 指标

- Recall@K、MRR、nDCG@K；
- 检索 P50/P95；
- 引用位置正确率（`source_start/end` 能回到原文）；
- 索引构建时间与 chunk 数；
- 如跑回答层，另看 Token 与引用准确率。

### 7.4 验收门槛

- [ ] `native` 与 `langchain` 在同一配置下返回的 snippet 集合一致（顺序可不同）。
- [ ] recursive 的每个 chunk 都满足 `text[start:end] == chunk`，无跳字、无越界。
- [ ] 留出集上 recursive 的 Recall@6/MRR/nDCG 不低于当前 semantic（允许 -1 个百分点以内的波动，需记录）。
- [ ] 若低于门槛：recursive 只作为可选，不设默认。
- [ ] 权限、过期 hash、越权引用测试全部通过。
- [ ] 现有 949 项测试保持 0 failed。

### 7.5 决策规则

- recursive 不劣于 semantic → 提交 `config/kb_chunking.json` 作为默认，`KB_CHUNK_STRATEGY=recursive`。
- recursive 更差 → 保留开关，默认 semantic，在报告里写清原因。
- LangChain 适配层与 native 结果一致 → 默认仍 native；等团队需要 LangChain 生态时再切。

---

## 八、测试计划

### 8.1 新增单元测试

`tests/test_recursive_chunking.py`：

- 中文 `。！？；` 分隔；
- 英文段落与代码块；
- `chunk_size`/`overlap` 边界；
- 空文本、单字符、超长无标点；
- 每个 chunk 的 `text[start:end]` 严格相等；
- 首 chunk 从 0 开始、末 chunk 到 `len(text)`；
- LangChain 不可用/异常时回退 `chunk_ranges`。

`tests/test_langchain_retriever.py`：

- `snippet_to_document` 保留全部 metadata；
- `document_to_snippet` 可逆；
- `KnowledgeRetriever` 的 `k` 生效；
- 权限/过期过滤由 fake service 验证，不绕过；
- 不发起网络请求。

### 8.2 集成测试

- `tests/test_kb_chunking_benchmark.py`：recursive signature 与 semantic 不同；索引重建。
- `tests/test_pdf_ingest.py`：PDF recursive 页码引用。
- `tests/test_retrieval_evals.py`：同一 case 在两种引擎下的指标。
- `tests/test_knowledge_index.py`：chunker 签名变化触发重建。

### 8.3 回归

```powershell
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m pip check
```

要求：0 failed；新增依赖已锁定。

---

## 九、风险与回滚

| 风险 | 影响 | 缓解 | 回滚 |
| --- | --- | --- | --- |
| LangChain 切片改变原文/偏移 | 引用错位 | `find` 定位 + 严格断言 + 回退 | `KB_CHUNK_STRATEGY=semantic` |
| 中文分隔符不理想 | 切片质量下降 | 评测决定默认；保留 semantic | 删除 recursive 配置 |
| 依赖版本冲突 | 安装/运行失败 | 先隔离安装、`pip check`、锁定版本 | 回退 `requirements.lock` |
| 索引全量重建 | 构建耗时 | 后台索引、generation 机制 | 旧 generation 保留 |
| LangChain 适配层绕过权限 | 越权 | 适配器只调 `KnowledgeService`，不碰原始文件 | `RAG_ENGINE=native` |
| 两套框架重复 | 维护成本 | 不引入 Agno；LangChain 只做薄层 | 移除适配层 |

---

## 十、里程碑

| 阶段 | 内容 | 验收 | 估算 |
| --- | --- | --- | ---: |
| M1 | 依赖 + 递归切分 + 单元测试 | 偏移/中文分隔/回退测试通过 | 1 天 |
| M2 | 接入 `Chunking`、`backends`、PDF | 现有检索测试 + PDF 测试通过 | 1 天 |
| M3 | LangChain Document/Retriever + `RAG_ENGINE` | native/langchain 结果一致 | 1 天 |
| M4 | 对照评测（semantic vs recursive；native vs langchain） | 留出集指标与报告 | 1–2 天 |
| M5 | 默认策略决策 + 文档/README/评测目录 | 0 failed；报告归档 | 0.5 天 |

---

## 十一、需要确认的决策

| # | 决策 | 选项 | 推荐 |
| ---: | --- | --- | --- |
| 1 | 框架选型 | A. LangChain；B. Agno | **A** |
| 2 | 首期范围 | A. 递归切分 + Retriever 适配；B. 只做递归切分；C. 连 VectorStore 一起包 | **A** |
| 3 | 默认策略 | A. 评测后决定；B. 直接默认 recursive | **A** |
| 4 | 是否引入 `langchain-community` | A. 不引入；B. 引入 BM25/重排组件 | **A**（避免重复） |
| 5 | 验收门槛 | A. 留出集不低于 semantic；B. 只要求功能可用 | **A** |
| 6 | 是否保留 `semantic` 回退 | A. 保留；B. 直接删除 | **A** |

---

## 十二、明确不做

- 不引入 Agno。
- 不替换 sqlite-vec。
- 不把现有 Agent 工具链改成 LangChain Agent。
- 不删除现有 semantic 切分。
- 不在未评测前把 recursive 设为默认。
- 不用 LangChain 绕开权限、版本、引用校验。

---

## 十三、实施进度（2026-12-08）

| 阶段 | 状态 | 结果 |
| --- | --- | --- |
| M1 依赖 + 递归切分 | 完成 | `langchain-text-splitters==1.2.0`；`recursive_ranges`；5 项单测 |
| M2 接入 Chunking/backends/PDF | 完成 | 文本与 PDF 递归切片；页码/偏移保持；PDF 测试通过 |
| M3 LangChain 适配层 | 完成 | `Document`/`KnowledgeRetriever`；`RAG_ENGINE=native|langchain`；3 项测试 |
| M4 对照评测 | 完成 | PDF：MRR 0.9167→1.00，nDCG 0.9385→1.00；隔离检索：MRR 0.7333→0.8333，nDCG 0.6168→0.6667；Recall 均 1.00 |
| M5 默认与文档 | 完成 | `config/kb_chunking.json` 默认 recursive；README/ARCHITECTURE/评测目录已更新 |

### 默认策略

基于两组对照，recursive 在 Recall 不变的情况下提升 MRR/nDCG，因此提交 `config/kb_chunking.json` 作为默认。回退方式：

```text
KB_CHUNK_STRATEGY=semantic
```

`RAG_ENGINE` 默认仍为 `native`；需要 LangChain Retriever 时设 `RAG_ENGINE=langchain`。

### 验证

- 递归/检索/PDF/知识索引相关测试通过；
- 全量测试结果见本轮执行记录；
- 评测报告：`docs/eval/pdf-rag-recursive-20261208.md`、`docs/eval/retrieval-recursive-20261208.md`。
