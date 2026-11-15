"""Versioned business metrics compiled from trusted, parameterized templates."""
from datetime import date
import hashlib
import json
from pathlib import Path
import re
from src.storage import StoreError

REGISTRY = Path(__file__).resolve().parents[1] / 'config/metrics/olist-v1.json'


def match_metric_question(task):
    """Recognize only fully consumed, unambiguous catalog scalar questions.

    Unknown filters, comparisons, multiple metrics and revision instructions
    fall through to the agent. This is an execution optimization, not an LLM
    guess about SQL or a broader grant of data access.
    """
    if (task.database_source_ids != ['olist'] or task.file_ids or task.analysis_ids
            or task.expected_outputs or task.parent_task_id
            or task.constraints.get('report_revision')):
        return None
    text = re.sub(r'[\s，,。.!！?？:：；;、]', '', task.request).casefold()
    text = re.sub(r'^(?:请问|请|帮我|查询|查看|统计|计算|olist)+', '', text)
    start = end = None
    period = re.match(r'^(\d{4})年(?:(\d{1,2})月)?', text)
    if period:
        year, month = int(period[1]), int(period[2] or 1)
        if not 1900 <= year <= 9998 or not 1 <= month <= 12:
            return None
        start = date(year, month, 1).isoformat()
        end = (date(year + (month == 12), month % 12 + 1, 1) if period[2]
               else date(year + 1, 1, 1)).isoformat()
        text = text[period.end():]
    text = re.sub(r'(?:只给|仅给|只需要|仅返回|只返回)(?:出)?(?:最终)?(?:结论|答案|结果)$', '', text)
    unique_annotation = bool(re.search(r'(?:使用|按)customer_unique_id去重$', text))
    text = re.sub(r'(?:使用|按)customer_unique_id去重$', '', text)
    text = re.sub(r'(?:是多少|有多少|为多少|多少|是什么|总计多少|合计多少)(?:单|人|元)?$', '', text)
    text = text.removesuffix('吗')
    for metric in catalog():
        names = [metric['name'], *metric.get('fast_query_aliases', [])]
        if text not in [re.sub(r'\s', '', name).casefold() for name in names]:
            continue
        if unique_annotation and metric['id'] != 'delivered_customer_count':
            return None
        allowed = task.database_tables.get('olist')
        if allowed is not None and not set(metric['tables']).issubset(allowed):
            return None
        return dict(source_id='olist', metric_id=metric['id'], start_date=start, end_date=end)
    return None


def catalog(query=''):
    items = json.loads(REGISTRY.read_text(encoding='utf-8'))['metrics']
    if query:
        words = query.casefold().split()
        items = [m for m in items if any(word in json.dumps(m, ensure_ascii=False).casefold() for word in words)]
    return items


def compile_metric(metric_id, start_date=None, end_date=None):
    metric = next((m for m in catalog() if m['id'] == metric_id), None)
    if not metric:
        raise StoreError('指标不存在，请从指标目录选择。', 404, 'metric_not_found')
    params, conditions = [], []
    for value, op in ((start_date, '>='), (end_date, '<')):
        if value:
            try:
                date.fromisoformat(value)
            except (ValueError, TypeError):
                raise StoreError('日期格式必须为 YYYY-MM-DD。', 422, 'invalid_metric_date') from None
            params.append(value)
            conditions.append(f'o.order_purchase_timestamp {op} ${len(params)}::date')
    if start_date and end_date and start_date >= end_date:
        raise StoreError('结束日期必须晚于开始日期（结束日期不包含）。', 422, 'invalid_metric_date')
    sql = metric['sql'] + ((' AND ' + ' AND '.join(conditions)) if conditions else '')
    return dict(metric=metric, sql=sql, params=params,
                definition_sha256=hashlib.sha256(json.dumps(metric, sort_keys=True, ensure_ascii=False).encode()).hexdigest())


def run_metric_task(task, store, event, cancel_check):
    from src.agents import TaskRuntime, common_tools
    runtime = TaskRuntime(task, store, event, cancel_check)
    args = task.constraints['business_metric']
    runtime.check()
    store.update_task(task.task_id, stage='analysis', stages=['understanding', 'analysis'])
    event('agent_assigned', '按已确认的指标口径直接查询数据库', role='main', target='analyst')
    runtime.consume('analyst', 'run_business_metric')
    result = next(t for t in common_tools(runtime, 'analyst') if t.name == 'run_business_metric').invoke(args)
    if result.get('status') == 'error':
        raise StoreError(result.get('message', '指标计算失败'), 422, 'metric_execution_failed')
    compiled = compile_metric(args['metric_id'], args.get('start_date'), args.get('end_date'))
    metric = compiled['metric']
    analysis = store.get_analysis(runtime.analyses[-1], task.session_id)
    value = analysis.metrics.get(metric['id'])
    runtime.check()
    from decimal import Decimal
    if value is None:
        display = '无符合条件的数据'
    else:
        number = Decimal(str(value))
        display = format(number, ',.0f') if metric['unit'] in {'单', '人'} else format(number, ',.2f')
    period = (f'（购买时间 {args["start_date"]} 至 {args["end_date"]}，结束日不含）'
              if args.get('start_date') and args.get('end_date') else '')
    answer = f'{metric["name"]}{period}：{display}' + (f' {metric["unit"]}。' if value is not None else '。')
    if getattr(store.settings, 'sse_stream_enabled', False):
        from src.task_stream import best_effort_publish
        best_effort_publish(store, task.task_id, 'verified_answer_segment', text=answer, verified=True)
    event('workflow_fast_path', '受控指标查询完成，无需模型调用', role='analyst',
          mode='catalog_metric', additional_model_calls=0)
    return dict(status='completed', final_response=answer, analysis_ids=runtime.analyses,
                report_ids=[], tool_calls=runtime.calls, execution_mode='catalog_metric',
                semantic_metric=dict(id=metric['id'], version=metric['version'], value=value,
                    definition=metric['definition'], unit=metric['unit'], source_id=args['source_id'],
                    definition_sha256=compiled['definition_sha256']))
