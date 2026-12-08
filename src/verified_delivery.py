"""Closed report paths over already authorized file and semantic inputs."""

from decimal import Decimal
import re

from src.answer_requirements import policy_quotes
from src.schemas import AnalysisResult, ReportLayout
from src.storage import StoreError


_FORMATS = {'html': 'html', 'excel': 'xlsx', 'xlsx': 'xlsx'}
_AGGREGATES = {'合计': 'sum', '总和': 'sum', '平均值': 'mean', '均值': 'mean',
               '中位数': 'median', '最大值': 'max', '最小值': 'min'}
_SCALAR_REPORT = re.compile(
    r'(?:请|帮我)?(?:根据|使用|用)(?:所选|选中的|当前)(?:文件|数据(?:文件)?)'
    r'[，, ]*(?:计算|统计)\s*(?P<column>[\w-]+?)\s*(?:列的?|的)?\s*'
    r'(?P<aggregation>合计|总和|平均值|均值|中位数|最大值|最小值)[，,]\s*'
    r'(?:生成|制作|导出)标题(?:为|是|设为)[“「"](?P<title>[^”」"]{1,160})[”」"]'
    r'的\s*(?P<format>HTML|Excel|XLSX)\s*报告(?:[，,]保留(?:可追溯)?来源)?[。.]?', re.I)
_FREIGHT_BODY = re.compile(
    r'计算客户(?:所在)?州\s*(?P<state>[A-Z]{2})\s*在\s*(?P<first>\d{4})\s*年?\s*(?:和|与|及|、)\s*'
    r'(?P<second>\d{4})\s*年的运费占比[，,]\s*判断占比是否变化[。.]'
    r'(?:分别登记\s*freight_pct_(?P<key_first>\d{4})[、,，]\s*freight_pct_(?P<key_second>\d{4})\s*百分数指标[，,]\s*)?'
    r'说明制度版本(?:并|与)引用条款[。.]?', re.I)
_FREIGHT_HEADER = re.compile(
    r'按(?:照)?知识库《运费复盘制度》\s*(?P<version>\d{4}-[A-Z]+)\s*第\s*(?P<clause>\d+)\s*条'
    r'[，,]\s*使用\s*Olist\s*生成题为[“「"](?P<title>[^”」"]{1,160})[”」"]的\s*HTML\s*报告[。.]', re.I)
# Only an explicit clause matching the declared Olist calculation can enable
# this route. Documents remain evidence; they cannot send SQL to PostgreSQL.
_FREIGHT_RULE = re.compile(
    r'运费占比按已交付商品行运费合计除以商品金额合计[，,]以客户州[、,，]购买年为准')


def _render(runtime, analysis_ids, title, formats, summary, references=()):
    from src.reporting import ReportService

    task, store = runtime.task, runtime.store
    runtime.check()
    store.update_task(task.task_id, stage='report', stages=['understanding', 'analysis', 'report'])
    runtime.event('agent_assigned', '使用已验证结论生成报告', role='main', target='report_designer')
    report = ReportService(store).generate(task, analysis_ids, title=title, formats=formats,
        narrative={'summary': summary}, layout=ReportLayout(include_sources=True, include_tables=False).model_dump())
    if report.status != 'completed' or not report.report_ids:
        raise StoreError('报告未通过结论及来源校验，已保留计算结果。', 422, 'verified_report_invalid')
    return dict(status='completed', final_response='报告已生成，可在任务产物中预览或下载。',
                analysis_ids=analysis_ids, report_ids=report.report_ids,
                references=list(references), execution_mode='verified_report', tool_calls=runtime.calls)


def try_verified_report(task, store, event, cancel_check, budget=None):
    from src.agent_runtime import TaskRuntime

    if task.constraints.get('report_revision') or task.constraints.get('force_workflow'):
        return None
    def runtime():
        instance = TaskRuntime(task, store, event, cancel_check)
        if budget is not None:
            instance.workflow_budget = budget
        return instance
    if len(task.file_ids) == 1 and not task.database_source_ids:
        parsed = _SCALAR_REPORT.fullmatch(task.request.strip())
        if parsed and (not task.expected_outputs or task.expected_outputs == [_FORMATS[parsed['format'].lower()]]):
            return _scalar(runtime(), parsed)
    if task.database_source_ids != ['olist'] or not task.file_ids or task.expected_outputs not in ([], ['html']):
        return None
    title = _FREIGHT_HEADER.match(task.request.strip())
    params = _FREIGHT_BODY.fullmatch(task.request.strip()[title.end():].strip()) if title else None
    if not params:
        return None
    years = sorted({int(params['first']), int(params['second'])})
    if (len(years) != 2 or years[-1] - years[0] > 4 or not 1900 <= years[0] <= years[-1] <= 9998
            or params['key_first'] and (params['key_first'], params['key_second']) != (params['first'], params['second'])):
        return None
    return _freight(runtime(), title, params['state'].upper(), years)


def _scalar(runtime, parsed):
    task = runtime.task
    file_id, column, operator = task.file_ids[0], parsed['column'], _AGGREGATES[parsed['aggregation']]
    key = column + '_' + operator
    analysis = None
    for aid in task.analysis_ids:
        candidate = runtime.authorize_analysis(aid)
        definition = candidate.metric_definitions.get(key, {})
        if (set(candidate.input_versions) == {file_id} and key in candidate.metrics
                and definition.get('operation') == 'aggregate' and not definition.get('filters')
                and not definition.get('group_by') and definition.get('table') is None
                and definition.get('aggregations', {}).get(column) == operator):
            analysis = candidate
            runtime.event('verified_evidence_reused', '复用本轮范围内的已验证文件汇总', analysis_id=aid)
            break
    if analysis is None:
        runtime.consume('analyst', 'verified_report_scalar')
        analysis = runtime.data.analyze(task, file_id, 'aggregate', aggregations={column: operator})
        runtime.record_analysis(analysis)
    return _render(runtime, [analysis.analysis_id], parsed['title'], [_FORMATS[parsed['format'].lower()]],
                   f'{column} 的{parsed["aggregation"]}为 {{{{metric:{analysis.analysis_id}:{key}}}}}。')


def _freight(runtime, header, state, years):
    from src.report_edits import table_rows
    from src.semantic_query import SemanticQuery

    task, store = runtime.task, runtime.store
    runtime.consume('analyst', 'verified_report_policy')
    from src.backends import KnowledgeService
    knowledge = KnowledgeService(store, task.file_ids)
    runtime.record_retrieval(knowledge.semantic_search(task.session_id, runtime.policy_requirement['query'], limit=6))
    applicable = policy_quotes(runtime)
    if not applicable or not all(_FREIGHT_RULE.search(re.sub(r'\s+', '', ref['text'])) for _, ref in applicable):
        return dict(status='waiting_user', final_response='请确认并提供适用的运费复盘条款及计算公式。当前引用不足以确定一致口径。',
                    analysis_ids=[], report_ids=[])
    query = SemanticQuery(metric_ids=['delivered_freight_total', 'delivered_item_gmv'],
                          dimensions=['purchase_month'], customer_states=[state],
                          start_date=f'{years[0]}-01-01', end_date=f'{years[-1] + 1}-01-01', limit=60)
    from src.semantic_catalog import digest
    from src.semantic_governance import SemanticGovernance
    bundle = SemanticGovernance.for_task(store, task).task_bundle(task, check_actor=True)
    source_id = None
    try:
        for aid in task.analysis_ids:
            previous = runtime.authorize_analysis(aid)
            for ref in previous.db_refs:
                candidate = runtime.database.authorize_snapshot(task, ref)
                plan = candidate.get('semantic_plan') or {}
                if (plan.get('query') == query.model_dump(mode='json') and plan.get('release_sha256') == digest(bundle)
                        and candidate['result_artifact_id'] in previous.table_ids):
                    snapshot, source_id = candidate, aid
                    break
            if source_id:
                break
        if source_id is None:
            runtime.consume('analyst', 'verified_report_sql')
            snapshot = runtime.database.query_semantic(task, 'olist', query, runtime.cancel_check)
            source_id = runtime.record_sql(snapshot)['analysis_id']
        else:
            runtime.event('verified_evidence_reused', '复用当前口径及授权一致的查询快照', analysis_id=source_id)
    except StoreError as exc:
        if exc.code == 'semantic_period_not_covered':
            return dict(status='waiting_user', final_response=str(exc), analysis_ids=[], report_ids=[])
        raise
    _, rows = table_rows(store, snapshot['result_artifact_id'])
    record = AnalysisResult(task_id=task.task_id, session_id=task.session_id,
                            db_refs=[snapshot['db_ref']])
    for source, ref in applicable:
        record.input_versions[source['file_id']] = source['hash']
        record.kb_refs.append({key: ref[key] for key in ('file_id', 'source_hash', 'location', 'chunk_id')})
    citation = '运费复盘制度 ' + header['version'] + ' 第' + header['clause'] + '条'
    rates = {}
    for year in years:
        key = f'freight_pct_{year}'
        months = [row for row in rows if row['purchase_month'].startswith(str(year) + '-')]
        def total(column):
            return sum((Decimal(row[column]) for row in months if row[column] not in ('', None)), start=Decimal(0))
        amount, freight = total('delivered_item_gmv'), total('delivered_freight_total')
        has_freight = any(row['delivered_freight_total'] not in ('', None) for row in months)
        rate = 100 * freight / amount if amount and has_freight else None
        rates[year] = rate
        record.metrics[key] = format(rate.normalize(), 'f') if rate is not None else None
        record.metric_definitions[key] = dict(operation='ratio_of_sums', unit='%', definition=citation,
            source_id='olist', snapshot_id=snapshot['snapshot_id'], query_id=snapshot['query_id'],
            result_artifact_id=snapshot['result_artifact_id'], result_hash=snapshot['result_hash'],
            source_analysis_id=source_id, year=year, customer_state=state, policy_references=record.kb_refs,
            numerator_column='delivered_freight_total', denominator_column='delivered_item_gmv')
    record = store.save_analysis(record)
    runtime.record_analysis(record)
    values = [f'{year} 年为 ' + ('缺少可计算数据' if rates[year] is None else
              '{{metric:' + record.analysis_id + f':freight_pct_{year}' + '}}') for year in years]
    first, second = (rates[year] for year in years)
    result = ('两年可用数据不足，无法判断变化。' if first is None or second is None else
              '按当前数据口径，两年占比' + ('持平。' if first == second else '上升。' if second > first else '下降。'))
    if snapshot['semantic_plan'].get('coverage', {}).get('partial'):
        result += '所选期间仅部分有数据覆盖，结论基于已有记录。'
    summary = f'依据{citation}，客户州 {state} 的已交付商品运费占比' + '，'.join(values) + '。' + result
    return _render(runtime, [source_id, record.analysis_id], header['title'], ['html'], summary, record.kb_refs)
