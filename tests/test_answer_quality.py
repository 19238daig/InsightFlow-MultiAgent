from unittest.mock import Mock

import pytest

from src.agent_runtime import TaskRuntime
from src.agents import analyst_tools
from src.config import Settings
from src.schemas import TaskSpec
from src.semantic import match_metric_question
from src.storage import Store


def test_scalar_cannot_end_question_with_unanswered_knowledge_requirement(tmp_path):
    store = Store(Settings(workspace=tmp_path, _env_file=None))
    session = store.new_session()['session_id']
    path = tmp_path / 'KB' / 'sales.csv'
    path.write_text('amount\n1\n2\n3\n', encoding='utf-8')
    file_id = store.refresh_kb()[0]['file_id']
    task = TaskSpec(session_id=session, file_ids=[file_id],
                    request='先检索知识库确认对账周期，再计算amount合计，回答周期和金额。')
    store.create_task(task)
    runtime = TaskRuntime(task, store, Mock(), lambda: False)
    scalar = next(t for t in analyst_tools(runtime) if t.name == 'answer_metric')
    returned = scalar.invoke(dict(file_id=file_id, column='amount', aggregation='sum'))
    assert returned['value'] == 6 and len(runtime.analyses) == 1
    assert runtime.terminal_result() is None


def test_conflicting_policy_requests_version_clarification(tmp_path):
    from src.agents import run_task

    store = Store(Settings(workspace=tmp_path, _env_file=None, embedding_backend='local'))
    session = store.new_session()['session_id']
    for name, content in [('first.md', '业务规则R4：对账周期为季度。'),
                          ('second.md', '业务规则R4：对账周期为月度。'),
                          ('sales.csv', 'income\n1\n2\n3\n')]:
        (tmp_path / 'KB' / name).write_text(content, encoding='utf-8')
    file_ids = [file['file_id'] for file in store.refresh_kb()]
    request = '先计算income列合计，再检索知识库中的业务规则R4确认对账周期。'
    task = TaskSpec(session_id=session, request=request, file_ids=file_ids)
    store.create_task(task)
    factory = Mock(side_effect=AssertionError('Conflicting evidence should be handled before model invocation'))

    result = run_task(task, store, Mock(), lambda: False, model_factory=factory)

    assert result['status'] == 'waiting_user'
    assert '适用版本' in result['final_response'] and not result['report_ids']
    factory.assert_not_called()


@pytest.mark.parametrize('question,expected,scope', [
    ('查询 Olist 的已交付商品成交额，不含运费。只看2017年购买的订单。只返回最终结论。',
     'delivered_item_gmv', {'start_date': '2017-01-01', 'end_date': '2018-01-01'}),
    ('查询 Olist 的已交付订单支付额。只看客户所在州为SP的订单。只返回最终结论。',
     'delivered_payment_total', {'customer_states': ['SP']}),
    ('查询 Olist 的已交付订单独立客户数，按customer_unique_id去重。只看2017年1月购买的订单。',
     'delivered_customer_count', {'start_date': '2017-01-01', 'end_date': '2017-02-01'}),
])
def test_catalog_scalar_binds_explicit_scope(question, expected, scope):
    task = TaskSpec(session_id='pilot', request=question, database_source_ids=['olist'])
    plan = match_metric_question(task)
    assert plan['metric_id'] == expected
    assert all(plan.get(key) == value for key, value in scope.items())


def test_catalog_does_not_broaden_unrecognized_or_unauthorized_scope():
    task = TaskSpec(session_id='pilot', database_source_ids=['olist'],
                    request='查询Olist的已交付订单支付额。只看客户所在州为SP的订单。',
                    database_tables={'olist': ['olist.orders', 'olist.order_payments']})
    assert match_metric_question(task) is None
    task.database_tables = {}
    task.request += '只算退款。'
    assert match_metric_question(task) is None


def test_bound_value_uses_verified_unit_and_rejects_wrong_currency():
    from src.answers import bound_metric_value
    from src.schemas import AnalysisResult
    from src.storage import StoreError
    from src.text_guard import TOKEN

    analysis = AnalysisResult(metrics={'total': '143.000'}, metric_definitions={'total': {'unit': 'BRL'}})
    for ending, expected in [('', '143.000 BRL'), (' BRL', '143.000')]:
        text = '支付总额 {{metric:id:total}}' + ending
        assert bound_metric_value(text, TOKEN.search(text), analysis) == expected
    text = '{{metric:id:total}} USD'
    with pytest.raises(StoreError, match='币种'):
        bound_metric_value(text, TOKEN.search(text), analysis)
    legacy = AnalysisResult(metrics={'total': 143})
    with pytest.raises(StoreError, match='币种'):
        bound_metric_value(text, TOKEN.search(text), legacy)
    assert bound_metric_value('{{metric:id:total}}', TOKEN.search(text), legacy) == '143'


def test_budget_diagnostics_distinguish_estimate_and_tool_limits():
    from src.agent_support import BudgetExceeded
    from src.workflows.budget import WorkflowBudget

    budget = WorkflowBudget(1, 20, 1)
    with pytest.raises(BudgetExceeded) as stopped:
        budget.reserve(21)
    assert stopped.value.code == 'token_reservation_limit'
    budget.settle(budget.reserve(20), 20)
    with pytest.raises(BudgetExceeded) as stopped:
        budget.reserve(1)
    assert stopped.value.code == 'model_call_limit'
    budget.tool()
    with pytest.raises(BudgetExceeded) as stopped:
        budget.tool()
    assert stopped.value.code == 'tool_call_limit'


def test_reject_canonical_metric_that_did_not_come_from_the_result_column():
    from src.answer_requirements import verify_sql_bindings
    from src.schemas import AnalysisResult
    from src.storage import StoreError

    definition = dict(semantic_metric_id='gmv', semantic_version='1', unit='BRL', definition_sha256='plan',
                      source_id='olist', snapshot_id='transaction', query_id='query',
                      result_hash='abc', result_artifact_id='complete-result', value_column='gmv')
    snapshot = dict(query_id='query', snapshot_id='transaction', source_id='olist',
                    result_hash='abc', result_artifact_id='complete-result', scalar_metrics={'gmv': '70'},
                    semantic_plan={'definition_sha256': 'plan', 'definitions': [{'id': 'gmv', 'version': '1', 'unit': 'BRL'}]})
    analysis = AnalysisResult(metrics={'gmv': '70'}, metric_definitions={'gmv': definition})
    verify_sql_bindings(analysis, [snapshot])
    analysis.metric_definitions['gmv']['value_column'] = 'payment'
    with pytest.raises(StoreError, match='SQL'):
        verify_sql_bindings(analysis, [snapshot])


def test_report_retry_reuses_verified_source_after_render_failure(tmp_path, monkeypatch):
    from src.data import DataService
    from src.jobs import Worker
    from src.reporting import ReportService
    from src.schemas import MessageRequest, ReportResult
    from src.services import Services

    store = Store(Settings(workspace=tmp_path, _env_file=None, workflow_fast_paths=True))
    session = store.new_session()['session_id']
    (tmp_path / 'KB' / 'sales.csv').write_text('revenue\n5\n7\n', encoding='utf-8')
    file_id = store.refresh_kb()[0]['file_id']
    service = Services(store)
    worker = Worker(store)
    worker.heartbeat()
    original_render = ReportService.generate
    monkeypatch.setattr(ReportService, 'generate', lambda *args, **kwargs: ReportResult(status='need_analysis'))
    task = service.submit(session, MessageRequest(
        content='根据所选文件计算revenue合计，生成标题为“收入复核”的HTML报告，保留可追溯来源。',
        file_ids=[file_id], source_mode='auto', expected_outputs=['html']))
    assert worker.run_once(subprocess_mode=False)
    assert store.get_task(task['task_id'])['status'] == 'failed'
    analysis_id, = store.checkpoint_analyses(task['task_id'])

    monkeypatch.setattr(ReportService, 'generate', original_render)
    monkeypatch.setattr(DataService, 'analyze', Mock(side_effect=AssertionError('Retry must reuse the aggregation')))
    retry = service.retry(task['task_id'])
    assert worker.run_once(subprocess_mode=False)
    record = store.get_task(retry['task_id'])
    assert record['status'] == 'succeeded', record.get('error')
    assert record['result']['analysis_ids'] == [analysis_id]
    report_id, = record['result']['report_ids']
    assert '12' in store.resolve_artifact(report_id).read_text(encoding='utf-8')


@pytest.mark.parametrize('variant', ['legacy', 'seven'])
def test_quality_replays_normal_worker_with_postgres_and_model_stub(tmp_path, monkeypatch, variant):
    from scripts.product_comparison import product_case
    from src import agents
    from src.acceptance_suite import business_cases, regional_workflow_case
    from src.eval_database import synthetic_postgres
    from src.workflows.budget import WorkflowBudget
    from test_agents import call, models

    real_run = agents.run_task

    def simulated_agent(task, store, event, cancel_check, *, budget=None):
        if '转化率' in task.request:
            _, factory = models([call('ask_user', {'question': '请确认转化率的分子和分母。'})])
            return real_run(task, store, event, cancel_check, model_factory=factory, budget=budget)
        assert '对账周期' in task.request, task.request
        file_id = next(fid for fid in task.file_ids if store.get_file(fid, task.session_id)['name'] == 'sales.csv')
        args = dict(file_id=file_id, column='amount', aggregation='sum')
        if variant == 'seven':
            _, factory = models([call('query_metric', args)])
        else:
            _, factory = models([call('task', {'subagent_type': 'analyst', 'description': '计算金额'})],
                                 analyst=[call('answer_metric', args)])
        return real_run(task, store, event, cancel_check, model_factory=factory, budget=budget)

    monkeypatch.setattr(agents, 'run_task', simulated_agent)
    case_map = {case['id']: case for case in [*business_cases(), regional_workflow_case()]}
    from pathlib import Path
    import json
    manifest = Path(__file__).resolve().parents[1] / 'config' / 'benchmarks' / 'portfolio-v1.json'
    targets = json.loads(manifest.read_text(encoding='utf-8'))['live_cases']
    with synthetic_postgres(tmp_path / 'pg') as (database, oracle):
        for case_id in targets:
            workspace = tmp_path / case_id
            settings = Settings(_env_file=None, workspace=workspace, api_key='offline-stub',
                                platform_enabled=False, workflow_v2_enabled=variant == 'seven', worker_mode='single',
                                workflow_fast_paths=True, embedding_backend='local', auto_source_enabled=True,
                                report_direct_edits_enabled=True, **database)
            store = Store(settings)
            budget = WorkflowBudget(16, 80000, 128)
            result = product_case(store, case_map[case_id], budget, variant, oracle, 150)
            assert result['passed'], (case_id, result['failures'], result['phases'])
            for phase in result['phases']:
                stubbed = case_id.startswith(('rag-', 'clarify-'))
                assert phase['telemetry']['model_calls'] <= (2 if stubbed else 0)
