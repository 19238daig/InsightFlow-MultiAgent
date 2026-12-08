"""Present only registered year-over-year query results."""
from decimal import Decimal

from src.schemas import AnalysisResult, ReportLayout, new_id
from src.storage import StoreError


REASONS = {'current_partial': '本期覆盖不足', 'prior_partial': '上年同期覆盖不足',
           'current_absent': '数据源未覆盖本期', 'prior_absent': '数据源未覆盖上年同期',
           'current_missing': '缺少本期金额', 'prior_missing': '缺少上年同期金额', 'zero_base': '基期为零'}


def display(value, unit):
    return '缺少数据' if value in ('', None) else f'{Decimal(str(value)):,.2f}{unit}'


def row_text(row):
    state = row['customer_state'] or '州未知'
    change = (display(row['yoy_percent'], '%') if row['comparison_status'] == 'comparable'
              else REASONS[row['comparison_status']])
    delta = display(row['gmv_difference'], ' BRL') if row['gmv_difference'] not in ('', None) else '不可比'
    return (f"{state}：本期 {display(row['delivered_item_gmv'], ' BRL')}，"
            f"上年同期 {display(row['prior_gmv'], ' BRL')}，差额 {delta}，同比 {change}。")


def comparison_chart(runtime, rows, plan, table_id):
    import matplotlib
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    from matplotlib.figure import Figure
    from lxml import etree
    from src.chart_export import apply_report_theme, configure_chart_fonts, export_figure
    from src.chart_svg import SVG_NS, parse_svg
    from src.report_edits import discard_artifacts

    store, task = runtime.store, runtime.task
    directory = store.task_output_directory(task) / 'charts' / new_id()
    directory.mkdir(parents=True)
    svg, png = directory / 'comparison.svg', directory / 'comparison.png'
    labels = {}
    with matplotlib.rc_context():
        configure_chart_fonts()
        fig = Figure(figsize=(12, max(3.8, len(rows) * .48 + 1.5)), dpi=110)
        FigureCanvasAgg(fig)
        amounts, rates = fig.subplots(1, 2, gridspec_kw={'width_ratios': [2, 1]}, sharey=True)
        for col, label, offset, color in [
            ('delivered_item_gmv', plan['current'][0][:7], -.18, '#3D5BC7'),
            ('prior_gmv', plan['prior'][0][:7], .18, '#8299AA')
        ]:
            valid = [(i + offset, float(row[col])) for i, row in enumerate(rows) if row[col] not in ('', None)]
            amounts.barh([i for i, _ in valid], [v for _, v in valid], height=.32, label=label, color=color)
            labels['0:' + label] = [f"{row['customer_state'] or '州未知'} · {label} · {display(row[col], ' BRL')}"
                                     for row in rows if row[col] not in ('', None)]
        valid = [(i, float(row['yoy_percent'])) for i, row in enumerate(rows) if row['comparison_status'] == 'comparable']
        rates.barh([i for i, _ in valid], [v for _, v in valid], label='同比变化率', color='#297C72', height=.55)
        labels['1:同比变化率'] = [f"{rows[i]['customer_state'] or '州未知'} · 同比 {display(rows[i]['yoy_percent'], '%')}"
                              for i, _ in valid]
        for i, row in enumerate(rows):
            if reason := REASONS.get(row['comparison_status']):
                rates.text(.02, i, reason, transform=rates.get_yaxis_transform(), va='center', fontsize=9)
        amounts.set_yticks(range(len(rows)), labels=[r['customer_state'] or '州未知' for r in rows])
        amounts.invert_yaxis()
        amounts.set(xlabel='已交付商品成交额（BRL）', ylabel='客户州')
        rates.set_xlabel('同比变化率（%）')
        amounts.set_title('两期成交额')
        rates.set_title('同比变化率')
        amounts.legend()
        apply_report_theme(fig)
        fig.tight_layout()
        export_figure(fig, svg, Figure.savefig)
        fig.savefig(png, format='png')
    root = parse_svg(svg.read_bytes())
    for series, values in labels.items():
        marks = sorted((n for n in root.iter() if n.get('data-series') == series),
                       key=lambda n: int(n.get('id').removeprefix('dsmark_')))
        if len(marks) != len(values):
            raise StoreError('同比图表的数据标记与结果表不符。', 422, 'semantic_report_invalid')
        for mark, value in zip(marks, values):
            mark.set('data-label', value)
            mark.find(f'{{{SVG_NS}}}title').text = value
    svg.write_bytes(etree.tostring(root, encoding='utf-8', xml_declaration=True))
    runtime.check()
    artifact = store.register_artifact(svg, task.task_id, task.session_id, 'chart', [table_id])
    try:
        store.register_artifact(png, task.task_id, task.session_id, 'chart_preview', [artifact.artifact_id])
    except BaseException:
        discard_artifacts(store, [artifact.artifact_id])
        raise
    return artifact.artifact_id


def comparison_result(runtime, request, analysis, snapshot):
    from src.report_edits import table_rows
    from src.reporting import ReportService

    task, store = runtime.task, runtime.store
    source = runtime.authorize_analysis(analysis['analysis_id'])
    table_id = snapshot['result_artifact_id']
    if table_id not in source.table_ids:
        raise StoreError('同比结果表未登记。', 409, 'semantic_evidence_changed')
    _, rows = table_rows(store, table_id)
    plan = snapshot['semantic_plan']['comparison']
    coverage = snapshot['semantic_plan']['coverage']
    coverage_notes = [REASONS[period + '_' + coverage[period]] for period in ('current', 'prior')
                      if coverage[period] != 'full']
    months = plan['current'][0][:7] + ' 与 ' + plan['prior'][0][:7]
    answer = ('\n\n'.join(row_text(row) for row in rows) if rows else '两期均未查询到符合条件的客户州分组。')
    report_ids = []
    if request.html_report:
        runtime.store.update_task(task.task_id, stage='report', stages=['understanding', 'analysis', 'report'])
        runtime.event('agent_assigned', '生成客户州两期成交额与同比报告', role='main', target='report_designer')
        evidence = next(d['semantic_plan'] for d in source.metric_definitions.values() if 'semantic_plan' in d)
        detail = AnalysisResult(task_id=task.task_id, session_id=task.session_id, db_refs=list(source.db_refs),
                                metrics={'periods': months}, limitations=[plan['null_policy'], *coverage_notes])
        detail.metric_definitions['periods'] = dict(operation='comparison_period', semantic_plan=evidence)
        ref = lambda key: '{{metric:' + detail.analysis_id + ':' + key + '}}'
        if rows:
            detail.chart_ids.append(comparison_chart(runtime, rows, plan, table_id))
        comparable = [row for row in rows if row['comparison_status'] == 'comparable']
        if comparable:
            leader = max(comparable, key=lambda r: Decimal(r['yoy_percent']))
            for name in ('customer_state', 'delivered_item_gmv', 'prior_gmv', 'gmv_difference', 'yoy_percent'):
                detail.metrics[name] = (leader[name] or '州未知') if name == 'customer_state' else display(leader[name], '')
                detail.metric_definitions[name] = dict(operation='verified_result_cell', value_column=name,
                    unit=('%' if name == 'yoy_percent' else None if name == 'customer_state' else 'BRL'),
                    source_table_id=table_id, source_table_hash=snapshot['result_hash'],
                    category_column='customer_state', category=leader['customer_state'], source_value=leader[name],
                    source_analysis_id=source.analysis_id, semantic_plan=evidence)
            summary = ('在本次返回的可比州中，' + ref('customer_state') + ' 的同比变化率最高，为 '
                       + ref('yoy_percent') + '%。本期成交额 ' + ref('delivered_item_gmv')
                       + ' BRL，上年同期 ' + ref('prior_gmv') + ' BRL，差额 ' + ref('gmv_difference') + ' BRL。')
        else:
            summary = '当前查询范围内没有可计算同比百分比的客户州。'
        detail.findings = [summary]
        for status, reason in REASONS.items():
            states = [r['customer_state'] or '州未知' for r in rows if r['comparison_status'] == status]
            if states:
                detail.limitations.append(reason + '：' + '、'.join(states) + '。')
        runtime.check()
        runtime.record_analysis(store.save_analysis(detail))
        result = ReportService(store).generate(task, [source.analysis_id, detail.analysis_id],
            title='客户州已交付商品成交额同比', formats=task.expected_outputs or ['html'],
            narrative={'summary': ref('periods') + '。' + summary},
            layout=ReportLayout(include_tables=False, include_metrics_summary=False).model_dump())
        if result.status != 'completed' or not result.report_ids:
            raise StoreError('同比报告未通过发布校验。', 422, 'semantic_report_invalid')
        report_ids = result.report_ids
        answer = '客户州商品成交额同比报告已生成。' + (row_text(leader) if comparable else summary)
    text = months + '。' + ('；'.join(coverage_notes) + '。' if coverage_notes else '') + '\n' + answer
    return dict(status='completed', final_response=text, report_ids=report_ids,
                analysis_ids=runtime.analyses, execution_mode='semantic_query', tool_calls=runtime.calls)
