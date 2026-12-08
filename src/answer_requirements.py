"""Evidence requirements for explicit knowledge-backed analysis questions."""

import re

from src.storage import StoreError


def requested_policy(request):
    """Keep the source request apart from the calculation and output clauses."""
    text = re.sub(r'\s+', '', request)
    action = r'(?:检索|查找|查看|查阅|查询|读取|引用|根据|依据|参照|参考|结合|按)'
    source = r'(?:知识库|制度|规则|条款|规程|文档)'
    clauses = re.split(r'[，,；;。！!？?]|(?:然后|再)(?=统计|计算|查询|核算)', text)
    lookup = next((clause for clause in clauses if re.search(action + r'.{0,32}' + source, clause)
                   and not re.search(r'不要|不用|不查|无需|不必|不引用|不参考', clause)), '')
    if not lookup or not re.search(r'计算|统计|合计|求和|数值|金额|报告|对比|占比|汇总|结论', text):
        return None
    subject = re.search(r'(?:确认|说明|核对|回答|给出)([^，,。；;]{2,30})$', lookup)
    anchors = re.findall(r'[A-Za-z]+[\w-]*\d[\w-]*|\d{4}-[A-Za-z]+|第\d+条', lookup, re.ASCII)
    if not (anchors or re.search(r'知识库|《[^》]+》|检索|查阅|查找|读取', lookup)):
        return None
    return dict(query=lookup, subject=subject[1] if subject else '', anchors=anchors)


def policy_quotes(runtime):
    """Return verbatim, version-checked passages that answer the policy clause."""
    requirement = runtime.policy_requirement
    if not requirement:
        return []
    quotes = []
    for ref in runtime.retrieved_references:
        if ref['file_id'] not in runtime.task.file_ids:
            continue
        source = runtime.selected(ref['file_id'])
        if ref['location'] == 'dataset metadata':
            continue
        searchable = re.sub(r'\s+', '', source['name'] + ref['text']).casefold()
        if not all(anchor.casefold() in searchable for anchor in requirement['anchors']):
            continue
        subject = requirement['subject']
        if subject and subject.casefold() not in searchable:
            continue
        runtime.store.resolve_file(ref['file_id'], runtime.task.session_id)
        if source['hash'] != ref['source_hash']:
            raise StoreError('制度资料版本已变化，请重新查证。', 409, 'stale_source')
        quotes.append((source, ref))
    return quotes[:3]


def conflicting_policy(runtime, quotes):
    subject = runtime.policy_requirement['subject'] if runtime.policy_requirement else ''
    if not subject:
        return False
    choices = set()
    for _, ref in quotes:
        text = re.sub(r'\s+', '', ref['text'])
        for match in re.finditer(re.escape(subject) + r'(?:设为|应为|为|是|[:：])([^。；;，,\n]{1,40})', text):
            choices.add(match[1].casefold())
    return len(choices) > 1


def unanswered_operations(runtime, refs):
    from src.answers import metric_operation, requested_operations

    if runtime.task.database_source_ids or runtime.report_required():
        return set()
    operations = requested_operations(runtime.task.request)
    if len(operations) < 2:
        return set()
    covered = {metric_operation(ref.metric_key) for ref in refs}
    missing = operations - covered
    # "Which group is highest/lowest" is a comparison over the grouped values,
    # not a second aggregation. When every bound ref is a grouped aggregate and
    # only max/min remain, the values needed for that comparison are present.
    grouped = False
    for ref in refs:
        try:
            analysis = runtime.authorize_analysis(ref.analysis_id)
        except Exception:
            continue
        definition = (analysis.metric_definitions or {}).get(ref.metric_key)
        if isinstance(definition, dict) and definition.get('operation') == 'group_aggregate':
            grouped = True
            break
    if grouped and missing <= {'max', 'min'}:
        return set()
    return missing


def require_policy(runtime):
    if not runtime.policy_requirement:
        return
    quotes = policy_quotes(runtime)
    if conflicting_policy(runtime, quotes):
        raise StoreError('查到的制度口径互相冲突，请先明确适用版本。', 422, 'conflicting_policy_evidence')
    if not quotes:
        raise StoreError('仍缺少问题指定的制度条款或规则说明。请查证后再交付，已完成计算可复用。',
                         422, 'missing_policy_evidence')


def verify_sql_bindings(analysis, snapshots):
    """Ensure catalog scalar claims still match the registered complete SQL result."""
    for key, definition in analysis.metric_definitions.items():
        if not isinstance(definition, dict) or not definition.get('semantic_metric_id'):
            continue
        snap = next((item for item in snapshots if item['query_id'] == definition.get('query_id')), {})
        plan = snap.get('semantic_plan') or {}
        metric = next((item for item in plan.get('definitions', []) if item['id'] == key), {})
        column = definition.get('value_column', key)
        values = snap.get('scalar_metrics', {})
        if (definition['semantic_metric_id'] != key or column != key
                or definition.get('semantic_version') != metric.get('version')
                or definition.get('unit') != metric.get('unit')
                or definition.get('definition_sha256') != plan.get('definition_sha256')
                or definition.get('source_id') != snap.get('source_id')
                or definition.get('snapshot_id') != snap.get('snapshot_id')
                or definition.get('result_hash', snap.get('result_hash')) != snap.get('result_hash')
                or definition.get('result_artifact_id', snap.get('result_artifact_id')) != snap.get('result_artifact_id')
                or column not in values or key not in analysis.metrics or analysis.metrics[key] != values[column]):
            raise StoreError('标准指标与其已验证 SQL 结果不一致。', 409, 'semantic_evidence_changed')
