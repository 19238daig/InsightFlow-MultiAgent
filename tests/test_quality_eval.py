import json
from pathlib import Path

from langchain_core.messages import HumanMessage, ToolMessage

from src.quality_eval import policy_fact_present, quality_reports, report_period_facts_present, summarize_agent
from src.quality_trace import capture_retrieval, trace_model_context, trace_retrieval


def test_policy_contract_rejects_contains_only_and_negation():
    contract=dict(subject=['对账周期'],value=['季度'],contradictions=['月度','每月'],actions=['对账'])
    assert policy_fact_present('金额 18 元。对账周期为季度。',contract)
    assert policy_fact_present('根据规则按季度对账。',contract)
    assert not policy_fact_present('季度仅用来命名文件，按月进行对账。',contract)
    assert not policy_fact_present('金额 18 元。对账周期不按季度，按月度。',contract)
    assert not policy_fact_present('对账周期为季度。对账周期为月度。',contract)


def test_report_period_facts_reject_value_swap_missing_unit_and_wrong_direction():
    expected={2017:10,2018:20}
    assert report_period_facts_present('2017 年为 10%，2018 年为 20%。两年占比上升。',expected)
    assert not report_period_facts_present('2017年为20%，2018年为10%。两年占比上升。',expected)
    assert not report_period_facts_present('2017年为10，2018年为20。两年占比上升。',expected)
    assert not report_period_facts_present('2017年为10%，2018年为20%。两年占比下降。',expected)


def test_summary_exposes_missing_usage_and_repeat_denominators():
    def row(case,rep,passed):
        return dict(category='rag',variant='legacy',case_id=case,repetition=rep,passed=passed,latency_seconds=1,
                    phases=[dict(telemetry=dict(total_tokens=None,model_calls=1,unreported_calls=1))])
    rows=[row('complete',i,i!=2) for i in range(3)]+[row('partial',0,True)]
    result=summarize_agent(rows,6)
    assert result['success']=={'numerator':3,'denominator':4,'value':.75}
    assert result['pass3']=={'numerator':0,'denominator':1,'value':0.}
    assert result['repeat_groups_started']==2 and result['not_run']==2
    assert result['tokens_per_success'] is None and result['cost_usd_per_success'] is None


def test_trace_measures_only_spans_present_in_the_model_request():
    excerpt=dict(file_id='file-1',chunk_id='chunk-1',hash='version-1',location='paragraph 1',source_start=10,text='正文证据内容')
    message=ToolMessage(name='kb_semantic_search',tool_call_id='call-a',content=json.dumps({'items':[excerpt|{'text':'正文'}]}))
    with capture_retrieval() as events:
        trace_retrieval('task-1',[excerpt])
        trace_model_context('task-1','main',[HumanMessage(content=message.content)])
        trace_model_context('task-1','main',[message])
    assert [event['stage'] for event in events]==['retrieved','model_request']
    span=events[-1]['spans'][0]
    assert span['source_end']==12 and span['retrieval_id']==events[0]['retrieval_id']
    assert '正文' not in json.dumps(events,ensure_ascii=False)


def test_quality_publication_accepts_only_the_explicit_aggregate_schema(tmp_path):
    data=dict(version='quality-report-v1',scope='synthetic_quality_evaluation',run_id='good',
              started_at='2026-12-06T00:00:00Z',implementation_fingerprint='a'*64,dataset_fingerprint='b'*64,
              stages={'agent':'passed'},metrics=[dict(group='agent',mode='offline_worker_stub',key='agent_success',
                                                       value=1,unit='ratio',numerator=1,denominator=1)])
    for name,payload in [('quality-good',data),('quality-private',data|{'raw_prompt':'must not be served'})]:
        folder=tmp_path/name
        folder.mkdir()
        (folder/'summary.json').write_text(json.dumps(payload),encoding='utf-8')
    assert [row['run_id'] for row in quality_reports(Path(tmp_path))]==['good']
