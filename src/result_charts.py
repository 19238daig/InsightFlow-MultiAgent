"""Fixed-code charts and source-bound ranking conclusions from authorized results."""
from pathlib import Path
import re
import shutil
import json
from src.schemas import AnalysisResult, new_id
from src.storage import StoreError


def chart_from_result(runtime, analysis_id, table_id, category_column, value_column,
                      title, top_n=10, orientation='horizontal', value_label='指标值'):
    from src.report_edits import render_chart, selected_rows, table_rows
    runtime.check()
    source = runtime.authorize_analysis(analysis_id)
    if table_id not in source.table_ids:
        raise StoreError('结果表不属于指定的已授权分析。', 403, 'analysis_not_authorized')
    if (type(top_n) is not int or not 1 <= top_n <= 50 or orientation not in {'horizontal','vertical'}
            or not isinstance(title, str) or not 1 <= len(title) <= 160
            or not isinstance(value_label, str) or not 1 <= len(value_label) <= 60
            or re.search(r'\d', value_label)):
        raise StoreError('图表参数无效；Top 数量为1–50，标签不含统计数字。', 422, 'invalid_chart_edit')
    _, all_rows = table_rows(runtime.store, table_id)
    if not all_rows:
        raise StoreError('结果为空，不能生成排名图。', 422, 'empty_chart_result')
    spec = dict(table_id=table_id,category_column=category_column,value_column=value_column,
        title=title,top_n=min(top_n,len(all_rows)),chart_type='barh' if orientation=='horizontal' else 'bar',
        color='#3D5BC7',figsize=[10, max(3.6,min(top_n,len(all_rows))*.38+1.6)],
        value_label=value_label,category_label=category_column)
    ranked = selected_rows(runtime.store,spec)
    directory = runtime.store.safe_path(Path('script_output')/runtime.task.session_id/runtime.task.task_id/'charts'/new_id(), 'script_output')
    analysis = AnalysisResult(task_id=runtime.task.task_id,session_id=runtime.task.session_id,
        input_versions=dict(source.input_versions),db_refs=list(source.db_refs),
        limitations=['排名基于授权的完整查询结果；查询本身的筛选、日期和 LIMIT 限制仍然适用。'])
    rendered = render_chart(runtime.store,runtime.task,table_id,analysis.analysis_id,spec,directory,artifact_kind='chart')
    copied = directory/'source.csv'
    shutil.copyfile(runtime.store.resolve_artifact(table_id),copied)
    table = runtime.store.register_artifact(copied,runtime.task.task_id,runtime.task.session_id,'table',[table_id])
    analysis.table_ids=[table.artifact_id]
    analysis.chart_ids=[rendered['artifact_id']]
    spec['table_id']=table.artifact_id
    metadata=dict(chart_id=rendered['artifact_id'],chart_hash=rendered['artifact_hash'],
        table_hash=table.hash,spec=spec,selected_rows_hash=rendered['selected_rows_hash'])
    metadata_path=directory/'chart_spec.json'
    metadata_path.write_text(json.dumps(metadata,ensure_ascii=False),encoding='utf8')
    runtime.store.register_artifact(metadata_path,runtime.task.task_id,runtime.task.session_id,
        'chart_spec',[rendered['artifact_id'],table.artifact_id])
    analysis.metrics={'leader_value':ranked[0][1], 'leader_category':ranked[0][0], 'displayed_categories':len(ranked)}
    if len(ranked)>1:
        analysis.metrics.update(second_value=ranked[1][1],second_category=ranked[1][0])
    labels={'leader_value':'领先类别的'+value_label,'second_value':'第二类别的'+value_label,
            'leader_category':'领先类别','second_category':'第二类别','displayed_categories':'图中类别数'}
    for key in analysis.metrics:
        analysis.metric_definitions[key]=dict(operation='verified_result_ranking',source_analysis_id=source.analysis_id,
            source_table_id=table_id,source_table_hash=runtime.store.get_artifact(table_id).hash,
            category_column=category_column,value_column=value_column,label=labels[key])
    ref=lambda key:'{{metric:'+analysis.analysis_id+':'+key+'}}'
    # A label is not a currency registry. Keep the deterministic conclusion
    # unit-neutral while preserving source values and the chart's axis label.
    conclusion_label=re.sub(r'\s*[(（]?\b(?:BRL|USD|EUR|CNY|RMB)\b[)）]?', '', value_label, flags=re.I)
    finding='在当前查询范围内，'+ref('leader_category')+' 的'+conclusion_label+'最高，为'+ref('leader_value')+'。'
    if len(ranked)>1:
        finding+='其次是 '+ref('second_category')+'，为'+ref('second_value')+'。'
    analysis.findings=[finding]
    runtime.check()
    saved=runtime.record_analysis(runtime.store.save_analysis(analysis))
    return {**saved,'chart_source':dict(table_id=table.artifact_id,original_table_id=table_id,
        category_column=category_column,value_column=value_column,top_n=len(ranked)),
        'next_step':'Chart and bound ranking conclusion registered. If complete, finish_analysis(); do not rewrite Python or repeat SQL.'}
