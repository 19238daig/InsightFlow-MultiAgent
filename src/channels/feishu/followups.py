"""Build executable Feishu suggestions from task evidence and the current scope."""
import csv
import json
import re
from pathlib import Path

from src.database import DatabaseService
from src.reporting import ReportService
from src.schemas import TaskSpec
from src.semantic import evidence_definitions
from src.semantic_files import WINE_COMPARE_QUESTION, wine_bundle, wine_distribution_question
from src.semantic_governance import SemanticGovernance
from src.semantic_catalog import digest
from src.semantic_query import SemanticQuery, compile_query
from src.storage import FILE_TYPES, StoreError


MENU = {
    "ds_overview": ("数据概览", "概览这份数据的字段、主要指标和可分析的维度。"),
    "ds_trends": ("趋势与对比", "用可用的时间或分组字段比较主要指标，说明对比口径。"),
    "ds_report": ("生成报告", "生成一份有结论、关键指标和建议的 HTML 数据分析报告。"),
    "ds_followups": ("沿用上次分析", ""),
    "ds_report_latest": ("用上次结果出报告", ""),
    "ds_claim": ("领取最新报告", ""),
    "ds_reports": ("领取历史版本", ""),
    "ds_revision": ("修改指定版本", ""),
    "ds_recent": ("查看最近任务", ""),
    "ds_new": ("新建分析会话", ""),
    "ds_help": ("使用帮助", ""),
}

MENU_GROUPS = (
    ("查数据", (("查看数据字段", "ds_overview"), ("沿用上次分析", "ds_followups"))),
    ("做报告", (("用上次结果出报告", "ds_report_latest"), ("选择数据出报告", "ds_report"), ("领取最新报告", "ds_claim"),
             ("领取历史版本", "ds_reports"), ("修改指定版本", "ds_revision"))),
    ("会话", (("查看最近任务", "ds_recent"), ("新建分析会话", "ds_new"), ("使用帮助", "ds_help"))),
)

_SCHEMA_QUESTION = re.compile(r"概览|表结构|字段|有哪些表|表之间|如何关联|schema", re.I)
_MONTH_QUESTION = re.compile(r"按月|每月|月份|月度|monthly", re.I)
_DATE_COLUMN = re.compile(r"日期|时间|月份|(?:^|[\s_])(?:date|datetime|timestamp|month)$", re.I)
_REGION_COLUMN = re.compile(r"地区|区域|省份|客户州|城市|^(?:\w+_)?(?:region|state|city|province|territory)$", re.I)
_NUMERIC_TYPE = re.compile(r"^(?:u?int|float|double|decimal|number)", re.I)
_OPERATIONS = {"sum": "合计", "mean": "平均值", "median": "中位数", "count": "计数",
               "nunique": "去重计数", "min": "最小值", "max": "最大值", "std": "标准差"}
_EXPLICIT_AGGREGATIONS = {"平均": "mean", "中位数": "median", "总额": "sum", "合计": "sum"}


def menu_sources(store, session_id):
    files = [f for f in store.list_files(session_id) if Path(f["name"]).suffix.lower() in FILE_TYPES]
    files.sort(key=lambda f: (f["source"] == "kb", f["name"]))
    return [
        (s["name"], {"database_source_ids": [s["source_id"]]})
        for s in DatabaseService(store).list_sources() if s["configured"]
    ][:4] + [(f["name"], {"file_ids": [f["file_id"]]}) for f in files[:8]]


def _states(store, analysis, spec, query):
    if query.dimensions != ["customer_state"] or not analysis.table_ids:
        return []
    obj = store.get_artifact(analysis.table_ids[0])
    if obj.session_id != spec["session_id"] or obj.task_id != spec["task_id"] or obj.kind != "table":
        return []
    path = store.resolve_artifact(obj.artifact_id)
    if path.suffix.lower() != ".csv" or path.stat().st_size > 65536:
        return []
    with path.open(encoding="utf-8-sig", newline="") as stream:
        rows = list(csv.DictReader(stream))
    return sorted({v for row in rows if re.fullmatch("[A-Z]{2}", v := row.get("customer_state") or "")})


def _original_question(store, task):
    """Follow explicit lineage for clarification and retry in the same session."""
    spec = task["spec"]
    question, current = spec["request"], task
    seen = {task["task_id"]}
    for _ in range(6):
        parent_id = current["spec"].get("parent_task_id") or current.get("retry_of")
        if not parent_id or parent_id in seen:
            break
        seen.add(parent_id)
        try:
            parent = store.get_task(parent_id)
        except StoreError:
            break
        if parent["spec"]["session_id"] != spec["session_id"]:
            break
        question, current = parent["spec"]["request"], parent
    return question


def _question_key(question):
    return re.sub(r"[\s、，。？！：,.?!:]+", "", question).casefold()


def _catalog_followups(store, bundle, selected_tables):
    selected = set(selected_tables)
    if "olist.orders" not in selected:
        return []
    catalog = DatabaseService(store).catalog("olist")
    columns = {f"{table['qualified_name']}.{column['name']}"
               for table in catalog["tables"] if table["qualified_name"] in selected
               for column in table["columns"]}
    query = SemanticQuery(metric_ids=["delivered_order_count"], dimensions=["purchase_month"],
                          order_by="purchase_month", descending=False)
    candidates = []
    compiled = compile_query(query, bundle)
    if set(compiled["columns"]) <= columns:
        label = "按已有数据的购买月份统计已交付订单数。"
        params = {"database_source_ids": ["olist"], "database_tables": {"olist": compiled["tables"]}}
        candidates.append((label, dict(kind="submit", question=label, params=params,
                                      query=query.model_dump(mode="json"), release=digest(bundle))))
    ontology = bundle["ontology"]
    entities = ontology["entities"]
    required = set()
    for key in ("order_customer", "order_items"):
        relation = ontology["relationships"].get(key)
        if not relation:
            return candidates
        required.update(f"{entities[relation[side]]['table']}.{relation[side + '_key']}"
                        for side in ("from", "to"))
    if required <= columns:
        label = "客户、订单和订单商品明细是怎么关联的？"
        relation_tables = sorted({column.rsplit(".", 1)[0] for column in required})
        params = {"database_source_ids": ["olist"], "database_tables": {"olist": relation_tables}}
        candidates.append((label, dict(kind="submit", question=label, params=params,
                                      required_columns=sorted(required))))
    return candidates


def _field_in_question(field, question):
    if re.fullmatch(r"[a-zA-Z0-9_ ]+", field):
        return bool(re.search(rf"(?<![a-zA-Z0-9_]){re.escape(field)}(?![a-zA-Z0-9_])", question, re.I))
    return field.casefold() in question.casefold()


def _file_followups(store, sid, file_id, analyses, topic):
    record = store.get_file(file_id, sid)
    saved = record.get("profiles") or ([record["profile"]] if record.get("profile") else [])
    profiles = [profile for profile in saved[:12]
                if profile.get("file_hash") == record["hash"] and profile.get("row_count", 0) > 0]
    verified = [d for analysis in analyses if set(analysis.input_versions) == {file_id}
                for d in analysis.metric_definitions.values()
                if isinstance(d, dict) and d.get("operation") == "aggregate" and d.get("aggregations")]
    definition = next((d for d in verified if any(_field_in_question(c, topic) for c in d["aggregations"])),
                      verified[0] if verified else {})
    sheet = definition.get("table")
    matches = [p for p in profiles if p.get("sheet_or_table") == sheet] if sheet else profiles
    if len(matches) != 1:
        return []
    profile = matches[0]
    columns = [c for c in profile["columns"][:100] if isinstance(c, str) and 0 < len(c) <= 35 and c.isprintable()]
    dtypes = profile.get("dtypes", {})
    measures = definition.get("aggregations", {})
    explicitly_asked = [col for col in columns if col in measures and _field_in_question(col, topic)]
    metric = explicitly_asked[0] if len(explicitly_asked) == 1 else (
        next(iter(measures)) if len(measures) == 1 else None
    )
    fallback = None
    if not measures:
        numeric = [col for col in columns if _NUMERIC_TYPE.match(dtypes.get(col, ""))]
        requested = [col for col in numeric if _field_in_question(col, topic)]
        if len(requested) == 1:
            metric = requested[0]
            triggers = {operation for term, operation in _EXPLICIT_AGGREGATIONS.items() if term in topic}
            fallback = next(iter(triggers)) if len(triggers) == 1 else None
        elif len(numeric) == 1 and _SCHEMA_QUESTION.search(topic):
            metric, fallback = numeric[0], "mean"
    if metric not in columns:
        return []
    operations = measures.get(metric, [fallback] if fallback else [])
    operations = [operations] if isinstance(operations, str) else operations
    if len(operations) != 1 or operations[0] not in _OPERATIONS:
        return []
    operation = operations[0]
    if operation not in {"count", "nunique"} and not _NUMERIC_TYPE.match(dtypes.get(metric, "")):
        return []
    dates = [c for c in columns if _DATE_COLUMN.search(c) or dtypes.get(c, "").startswith("datetime")]
    regions = [c for c in columns if _REGION_COLUMN.search(c)]
    interval = _MONTH_QUESTION.search(topic)
    group_by = set(definition.get("group_by", []))
    context = f"沿用上一问的统计范围：{topic[:320]}。"
    if profile.get("sheet_or_table"):
        context += f"使用表「{profile['sheet_or_table']}」。"
    filters = json.dumps(definition.get("filters") or [], ensure_ascii=False)
    if len(filters) > 1200:
        return []
    if filters != "[]":
        context += f"应用已保存的筛选条件 {filters}。"
    params = {"file_ids": [file_id]}
    results = []
    if len(dates) == 1:
        label = f"「{metric}」哪个月的环比变化最大？" if interval else f"按月查看「{metric}」的变化。"
        instruction = f"日期字段为「{dates[0]}」，按月计算「{metric}」的{_OPERATIONS[operation]}。"
        if interval:
            instruction += "只比较连续且有记录的月份，分母为零时标为不可计算。"
        results.append((label, dict(kind="submit", question=f"{label}\n{context}{instruction}", params=params)))
    if len(regions) == 1 and regions[0] not in group_by and not _field_in_question(regions[0], topic):
        label = f"按「{regions[0]}」拆分「{metric}」。"
        instruction = f"分组字段为「{regions[0]}」，沿用原口径计算「{metric}」的{_OPERATIONS[operation]}。"
        results.append((label, dict(kind="submit", question=f"{label}\n{context}{instruction}", params=params)))
    if not results and _NUMERIC_TYPE.match(dtypes.get(metric, "")):
        alternate = "median" if operation == "mean" else "mean"
        label = f"「{metric}」的{_OPERATIONS[alternate]}是多少？"
        results.append((label, dict(kind="submit", question=f"{label}\n{context}", params=params)))
    return results


def _rank_followup(report, topic):
    if re.search(r"改|缩|调整|减少", topic) and re.search(r"top\s*\d+", topic, re.I):
        return None
    rankings = [(chart.get("edit_spec") or {}).get("top_n") for chart in report["charts"] if chart["visible"]]
    rankings = [size for size in rankings if isinstance(size, int)]
    if len(rankings) != 1 or not 4 <= rankings[0] <= 50:
        return None
    current = rankings[0]
    target = 10 if current > 10 else 5 if current > 5 else 3
    label = f"把这份报告的排名缩为 Top {target}。"
    return label, dict(kind="submit", question=f"把这份报告 Top {current} 改成 Top {target}",
                       params={"base_report_id": report["report_id"]}, report_hash=report["hash"])


def _evidence_subject(analyses, topic):
    names = []
    for analysis in analyses:
        for definition in analysis.metric_definitions.values():
            if not isinstance(definition, dict):
                continue
            plan = definition.get("semantic_plan")
            items = plan.get("definitions", []) if isinstance(plan, dict) else [definition]
            names.extend(item["name"] for item in items if isinstance(item.get("name"), str))
            aggregations = definition.get("aggregations")
            if isinstance(aggregations, dict):
                names.extend(column for column in aggregations if isinstance(column, str))
    names = [name.strip() for name in dict.fromkeys(names) if 0 < len(name.strip()) <= 24 and name.isprintable()]
    matches = [name for name in names if _field_in_question(name, topic)]
    return (matches or names or [""])[0]


def suggestions(store, task, *, report_id=None):
    """Return (questions, related data, filter) for a validated successful task."""
    spec = task["spec"]
    result = task.get("result") or {}
    sid = spec["session_id"]
    topic = _original_question(store, task)
    report = None
    if report_id:
        try:
            report = ReportService(store).read_report(TaskSpec.model_validate(spec), report_id)
        except StoreError:
            pass
    analyses = []
    analysis_ids = report["analysis_ids"] if report else result.get("analysis_ids", [])
    for aid in analysis_ids[:6]:
        try:
            analysis = store.get_analysis(aid, sid)
        except StoreError:
            continue
        if analysis.status == "completed" and (report or analysis.task_id == task["task_id"]):
            analyses.append(analysis)
    files = spec.get("file_ids", [])
    sources = spec.get("database_source_ids", [])
    tables = spec.get("database_tables", {})
    base = {"file_ids": files, "database_source_ids": sources, "database_tables": tables}
    proof = (task.get("source_resolution") or {}).get("sources", [])
    details = ["来源：" + "、".join(s["name"][:100] for s in proof[:6])] if proof else []
    if not details and sources == ["olist"]:
        details.append("来源：Olist 只读分析")
    definitions = evidence_definitions(analyses)
    details.extend(definitions[:3])
    candidates = []

    def add(question, params=base, *, query=None, release=None):
        candidates.append((question, dict(kind="submit", question=question, params=params, query=query, release=release)))

    rank = _rank_followup(report, topic) if report else None
    if rank:
        candidates.append(rank)
    if report:
        layout = report["presentation"]["layout"]
        if layout.get("include_quality_and_limitations") and "数据质量与局限" not in topic:
            candidates.append(("移除数据质量与局限", dict(kind="submit",
                question="删除报告中的「数据质量与局限」模块", params={"base_report_id": report["report_id"]},
                report_hash=report["hash"])))

    wine_keys = {"wine_avg_ph", "wine_ph_median"}
    wine = len(files) == 1 and not sources and any(wine_keys.intersection(a.metrics) for a in analyses)
    if wine:
        present = {}
        bindings = wine_bundle()["bindings"]
        for row in store.list_files(sid):
            if row["source"] == "kb" and row["name"] in bindings.values():
                present.setdefault(row["name"], []).append(row["file_id"])
        present = {name: ids[0] for name, ids in present.items() if len(ids) == 1}
        label = next((name for name, filename in bindings.items() if present.get(filename) == files[0]), None)
        if label:
            add(wine_distribution_question(label))
            other = next((present.get(filename) for name, filename in bindings.items() if name != label), None)
            if other:
                add(WINE_COMPARE_QUESTION, {"file_ids": [files[0], other]})

    filter_card = None
    if sources == ["olist"] and (analyses or _SCHEMA_QUESTION.search(topic)):
        bundle = SemanticGovernance(store).active()
        release = digest(bundle)
        if _SCHEMA_QUESTION.search(topic):
            candidates.extend(_catalog_followups(store, bundle, tables.get("olist", [])))
        for analysis in analyses:
            plan = next((v["semantic_plan"] for v in analysis.metric_definitions.values()
                         if isinstance(v, dict) and isinstance(v.get("semantic_plan"), dict)), None)
            if not plan or plan.get("release_sha256") != release:
                continue
            original = SemanticQuery.model_validate(plan["query"])
            rows = analysis.metrics.get("result_rows")
            if (original.dimensions == ["purchase_month"] and len(original.metric_ids) == 1
                    and original.start_date and original.end_date and _MONTH_QUESTION.search(topic)
                    and not plan.get("coverage", {}).get("partial")
                    and isinstance(rows, int) and 1 < rows < original.limit):
                metric_name = bundle["metrics"][original.metric_ids[0]]["name"]
                label = f"这段时间哪个月的{metric_name}环比变化最大？"
                add(label, {**base, "analysis_ids": [analysis.analysis_id]})
            for dimension, name in (("customer_state", "客户州"), ("purchase_month", "购买月份")):
                if dimension in original.dimensions:
                    continue
                try:
                    query = SemanticQuery.model_validate({
                        **original.model_dump(), "dimensions": [dimension], "order_by": dimension, "limit": 60,
                    })
                    compiled = compile_query(query, bundle)
                except (StoreError, ValueError):
                    continue
                if set(compiled["tables"]) <= set(tables.get("olist", [])):
                    label = "、".join(d["name"] for d in compiled["definitions"])
                    add(f"按{name}查看{label}。", query=query.model_dump(mode="json"), release=release)
            states = _states(store, analysis, spec, original)
            if len(states) >= 2:
                query = original.model_dump(mode="json")
                filter_card = dict(label="选择客户州", options=states, query=query, params=base, release=release)
            break

    if not wine and len(files) == 1 and not sources:
        candidates.extend(_file_followups(store, sid, files[0], analyses, topic))
    evidence_params = ({"analysis_ids": [a.analysis_id for a in analyses]} if report else
                       {**base, "analysis_ids": [a.analysis_id for a in analyses]})
    subject = "pH" if wine else _evidence_subject(analyses, topic)
    if definitions and subject:
        label = f"查看「{subject}」的计算口径"
        candidates.append((label, {"kind": "evidence", "question": label, "params": evidence_params}))
    if (files or sources) and analyses and not result.get("report_ids"):
        question = "把这次分析整理为 HTML 报告。"
        label = f"生成「{subject}」HTML 报告" if subject else "将本次结果生成 HTML 报告"
        candidates.append((label, dict(kind="submit", question=question,
                                        params={**evidence_params, "expected_outputs": ["html"]})))

    seen = {_question_key(topic), _question_key(spec["request"])}
    selected = []
    file_versions = {}
    for label, action in candidates:
        key = _question_key(label)
        if key in seen:
            continue
        candidate_files = action.get("params", {}).get("file_ids", [])
        try:
            for file_id in candidate_files:
                if file_id not in file_versions:
                    file_versions[file_id] = store.get_file(file_id, sid)["hash"]
        except StoreError:
            continue
        seen.add(key)
        if candidate_files:
            action["file_versions"] = {file_id: file_versions[file_id] for file_id in candidate_files}
        selected.append((label, action))
        if len(selected) == 3:
            break
    return selected, "\n".join(details), filter_card
