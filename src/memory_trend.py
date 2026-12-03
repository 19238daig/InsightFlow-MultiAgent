"""Bounded Olist order-trend workflow over the authorized monthly query result."""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date

from src.schemas import AnalysisResult, ReportLayout, new_id
from src.semantic_query import SemanticQuery
from src.storage import StoreError

TREND = 'olist-monthly-delivered-orders'
METRIC = 'delivered_order_count'
MAX_MONTHS = 60
MONTH = r'(?:19|20)\d{2}(?:年|-)(?:0?[1-9]|1[0-2])月?'
END_MONTH = r'(?:(?:19|20)\d{2}(?:年|-))?(?:0?[1-9]|1[0-2])月?'
RANGE = re.compile(rf'({MONTH})(?:至|到|~|～|—|–|-|、)({END_MONTH})(?!\d)')
INTENT = re.compile(
    r'(?:请|请帮我)?(?:(?:按项目规则|用已验证流程|沿用已验证流程))?'
    r'(?:生成|制作|查看|查询|输出)?(?:一份)?(?:olist)?'
    r'(?:(?:按购买月|按月|月度)(?:统计)?(?:已交付|交付)订单(?:数|量)?'
    r'|(?:已交付|交付)订单(?:数|量)?(?:月度|按月)?)'
    r'(?:变化)?趋势(?:分析)?报告', re.I)
PERIOD_PROMPT = '请提供至少两个连续自然月的起止月份，例如“2017年1月至2017年6月”。'


@dataclass(frozen=True)
class TrendRequest:
    query: SemanticQuery | None = None
    reuse: bool = False
    prompt: str = PERIOD_PROMPT


def next_month(day):
    return date(day.year + (day.month == 12), day.month % 12 + 1, 1)


def month_count(start, end):
    return (end.year - start.year) * 12 + end.month - start.month


def trend_request(text, task, store):
    normalized = re.sub(r'\s+', '', text)
    period = RANGE.search(normalized)
    period_token = period or re.search(MONTH + r'(?!\d)', normalized)
    intent = normalized
    if period_token:
        intent = normalized[:period_token.start()] + normalized[period_token.end():]
    intent = intent.replace('的', '').strip('，,：:')
    reuse = '已验证流程' in intent
    if not INTENT.fullmatch(intent):
        if not task.parent_task_id or not period or period.group(0) != normalized:
            return None
        parent = store.get_task(task.parent_task_id)
        result = parent.get('result') or {}
        if (parent['session_id'] != task.session_id or parent['status'] != 'waiting_user'
                or result.get('memory_period_request') != TREND):
            return None
        reuse = bool(result.get('memory_reuse_requested'))
    if not period:
        return TrendRequest(reuse=reuse)
    year, month = map(int, re.findall(r'\d+', period[1]))
    end_parts = list(map(int, re.findall(r'\d+', period[2])))
    start = date(year, month, 1)
    end = next_month(date(year if len(end_parts) == 1 else end_parts[0], end_parts[-1], 1))
    count = month_count(start, end)
    if not 2 <= count <= MAX_MONTHS:
        return TrendRequest(reuse=reuse, prompt=f'请选择按时间升序排列的 2 至 {MAX_MONTHS} 个自然月。')
    query = SemanticQuery(metric_ids=[METRIC], dimensions=['purchase_month'], start_date=start,
                          end_date=end, order_by='purchase_month', descending=False, limit=count)
    return TrendRequest(query=query, reuse=reuse)


def validate_trend(request, settings):
    q = request.query
    if not settings.memory_order_trend_enabled:
        raise StoreError('月度交付趋势当前未启用。', 409, 'trend_unavailable')
    if (not request.html_report or q.metric_ids != [METRIC] or q.dimensions != ['purchase_month']
            or not q.start_date or not q.end_date or q.start_date.day != 1 or q.end_date.day != 1
            or q.order_by != 'purchase_month' or q.descending or q.customer_states
            or getattr(q, 'comparison', None) or not 2 <= month_count(q.start_date, q.end_date) <= min(MAX_MONTHS, q.limit)):
        raise StoreError('趋势报告需按购买月升序查询连续完整月份的已交付订单数。', 422, 'invalid_order_trend')


def month_series(rows, query):
    available = {str(row['purchase_month'])[:7]: int(row[METRIC]) for row in rows}
    day = query.start_date
    series = []
    while day < query.end_date:
        key = day.strftime('%Y-%m')
        series.append((key, available.get(key)))
        day = next_month(day)
    return series


def chart(runtime, title, series, table_id):
    import matplotlib
    from matplotlib.figure import Figure
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    from src.chart_export import configure_chart_fonts, apply_report_theme, export_figure
    from src.chart_svg import parse_svg
    from src.report_edits import discard_artifacts

    task = runtime.task
    store = runtime.store
    directory = store.task_output_directory(task) / 'charts' / new_id()
    directory.mkdir(parents=True)
    svg, png = directory / 'monthly-orders.svg', directory / 'monthly-orders.png'
    months, values = zip(*series)
    with matplotlib.rc_context():
        configure_chart_fonts()
        figure = Figure(figsize=(11, 4.5), dpi=120)
        FigureCanvasAgg(figure)
        axis = figure.subplots()
        axis.plot(range(len(months)), [float('nan') if n is None else n for n in values],
                  color='#3D5BC7', marker='o', label='已交付订单数')
        axis.set_xticks(range(len(months)), labels=months, rotation=40)
        for index, label in enumerate(axis.get_xticklabels()):
            if index % max(1, (len(months) + 11) // 12) and index != len(months) - 1:
                label.set_alpha(0)
        axis.set(xlabel='购买月', ylabel='已交付订单数', title=title)
        apply_report_theme(figure)
        figure.tight_layout()
        export_figure(figure, svg, Figure.savefig)
        figure.savefig(png, format='png', dpi=110)
    parse_svg(svg.read_bytes())
    runtime.check()
    artifact = store.register_artifact(svg, task.task_id, task.session_id, 'chart', [table_id])
    try:
        store.register_artifact(png, task.task_id, task.session_id, 'chart_preview', [artifact.artifact_id])
    except BaseException:
        discard_artifacts(store, [artifact.artifact_id])
        raise
    return artifact.artifact_id


def generate_trend(runtime, query, result, snapshot):
    from src.report_edits import table_rows
    from src.reporting import ReportService

    store, task = runtime.store, runtime.task
    source = runtime.authorize_analysis(result['analysis_id'])
    table_id = snapshot['result_artifact_id']
    if table_id not in source.table_ids:
        raise StoreError('趋势指标缺少已授权结果表。', 403, 'analysis_not_authorized')
    _, rows = table_rows(store, table_id)
    series = month_series(rows, query)
    known = [(month, count) for month, count in series if count is not None]
    if not known:
        return dict(status='waiting_user', final_response='所选期间没有已交付订单分组，请选择另一个期间。',
                    report_ids=[], analysis_ids=[source.analysis_id], execution_mode='semantic_query', tool_calls=runtime.calls)
    title = '按购买月统计已交付订单趋势'
    runtime.store.update_task(task.task_id, stage='report', stages=['understanding', 'analysis', 'report'])
    runtime.event('agent_assigned', '生成按月排列的订单趋势报告', role='main', target='report_designer')
    chart_id = chart(runtime, title, series, table_id)
    first, last = known[0], known[-1]
    record = AnalysisResult(task_id=task.task_id, session_id=task.session_id, db_refs=list(source.db_refs),
                            chart_ids=[chart_id], metrics={'first_month': first[0], 'first_count': first[1],
                                                         'last_month': last[0], 'last_count': last[1]})
    labels = {'first_month': '首个有数据月份', 'first_count': '首个有数据月份订单数',
              'last_month': '最后有数据月份', 'last_count': '最后有数据月份订单数'}
    semantic_plan = next(definition['semantic_plan'] for definition in source.metric_definitions.values()
                         if 'semantic_plan' in definition)
    table_hash = store.get_artifact(table_id).hash
    for key, label in labels.items():
        record.metric_definitions[key] = dict(operation='verified_result_cell', label=label, source_table_id=table_id,
            source_table_hash=table_hash, source_analysis_id=source.analysis_id,
            semantic_plan=semantic_plan, category_column='purchase_month',
            category=(first[0] if key.startswith('first') else last[0]) + '-01',
            display_format='YYYY-MM' if key.endswith('month') else 'integer',
            value_column='purchase_month' if key.endswith('month') else METRIC)
    ref = lambda key: '{{metric:' + record.analysis_id + ':' + key + '}}'
    if len(known) == 1:
        record.findings = ['区间内仅 ' + ref('first_month') + ' 有数据，已交付订单为' + ref('first_count') + '笔。']
    else:
        record.findings = ['首个有数据月份 ' + ref('first_month') + ' 的已交付订单为' + ref('first_count')
                           + '笔，最后有数据月份 ' + ref('last_month') + ' 为' + ref('last_count') + '笔。']
    gaps = [month for month, count in series if count is None]
    if gaps:
        record.limitations.append('以下月份未返回已交付订单分组，图上留空：' + '、'.join(gaps) + '。')
    runtime.check()
    derived = runtime.record_analysis(store.save_analysis(record))
    report = ReportService(store).generate(task, [source.analysis_id, derived['analysis_id']], title=title,
        formats=task.expected_outputs or ['html'], layout=ReportLayout(include_tables=False, include_metrics_summary=False).model_dump())
    if report.status != 'completed' or not report.report_ids:
        raise StoreError('趋势报告未通过发布校验。', 422, 'semantic_report_invalid')
    answer = f'趋势报告已生成。{last[0]} 是区间内最后有数据的月份，已交付订单为 {last[1]} 笔。'
    if gaps:
        answer += f' 区间内有 {len(gaps)} 个月缺少分组，图上已留空。'
    return dict(status='completed', final_response=answer, report_ids=report.report_ids, analysis_ids=runtime.analyses,
                execution_mode='semantic_query', tool_calls=runtime.calls)
