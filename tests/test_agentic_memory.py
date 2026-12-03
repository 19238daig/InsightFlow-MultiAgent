from datetime import date, datetime, timezone

import pytest
from fastapi.testclient import TestClient
from types import SimpleNamespace

from src.agentic_memory import FactChange, MemoryPolicy
from src.config import Settings
from src.jobs import execute_task
from src.storage import Store, StoreError
from test_database_core import isolated_postgres
from test_semantic_governance import governance_app


def change(key, value, day, version, request, **extra):
    return dict(scope='project' if key == 'report_top_n' else 'profile',
                key=key, value=value, effective_from=day, expected_revision=version,
                request_id=request, reason='Confirmed test setting', **extra)


def test_monthly_orders_use_a_complete_range_and_preserve_gaps():
    from src.memory_trend import METRIC, month_series, trend_request
    task = SimpleNamespace(parent_task_id=None)
    request = '生成Olist按购买月统计已交付订单数趋势报告'
    assert trend_request(request, task, None).query is None
    assert trend_request(request + '，2020年1月', task, None).query is None
    assert trend_request(request + '，2020年3月至1月', task, None).query is None
    assert trend_request(request + '，按城市拆分', task, None) is None
    query = trend_request(request + '，2020年1月至3月', task, None).query
    assert (query.start_date, query.end_date) == (date(2020, 1, 1), date(2020, 4, 1))
    assert query.limit == 3 and query.order_by == 'purchase_month' and not query.descending
    rows = [{'purchase_month': '2020-03-01', METRIC: 6}, {'purchase_month': '2020-01-01', METRIC: 0}]
    assert month_series(rows, query) == [('2020-01', 0), ('2020-02', None), ('2020-03', 6)]


def test_event_versions_resolve_effective_and_known_at_times(tmp_path, monkeypatch):
    import src.agentic_memory as memory
    policy = MemoryPolicy(Store(Settings(workspace=tmp_path)))
    def write(body):
        return policy.remember(FactChange.model_validate(body), {'channel': 'test'})

    monkeypatch.setattr(memory, 'utcnow', lambda: '2026-11-20T10:00:00+00:00')
    edit = change('report_top_n', 5, '2026-11-01', 0, 'initial')
    assert write(edit) == write(edit)
    future = write(change('report_top_n', 8, '2026-12-01', 1, 'future'))
    correction_time = datetime(2026, 12, 3, tzinfo=timezone.utc)
    monkeypatch.setattr(memory, 'utcnow', lambda: correction_time.isoformat())
    write(change('report_top_n', 8, '2026-12-02', 2, 'correct', corrects=future['event_id']))

    assert policy.read_fact('report_top_n', date(2026, 12, 1))['value'] == 5
    assert policy.read_fact('report_top_n', date(2026, 12, 2))['value'] == 8
    old_knowledge = datetime(2026, 12, 1, tzinfo=timezone.utc)
    assert policy.read_fact('report_top_n', date(2026, 12, 1), old_knowledge)['value'] == 8
    with pytest.raises(StoreError) as conflict:
        write(change('report_top_n', 11, '2026-12-03', 1, 'stale'))
    assert conflict.value.code == 'memory_version_conflict'
    write(change('report_top_n', None, '2026-12-03', 3, 'withdrawn'))
    assert policy.read_fact('report_top_n', date(2026, 12, 3)) is None


def test_agent_memory_tool_stops_after_two_evidence_reads(tmp_path):
    from src.agent_runtime import TaskRuntime
    from src.agents import common_tools
    from src.schemas import TaskSpec

    store = Store(Settings(workspace=tmp_path))
    task = TaskSpec(session_id=store.new_session()['session_id'], request='核对过去讨论过的规则')
    store.create_task(task, kind='message')
    events = []
    runtime = TaskRuntime(task, store,
                          lambda kind, message='', **fields: events.append((kind, fields)), lambda: False)
    lookup = next(tool for tool in common_tools(runtime, 'main') if tool.name == 'consult_memory')
    assert lookup.invoke({'topic': '报告'})['stop_reason'] == 'insufficient_evidence'
    assert lookup.invoke({'fact_key': 'report_top_n'})['stop_reason'] == 'insufficient_evidence'
    assert lookup.invoke({'topic': '排名'})['stop_reason'] == 'recall_budget_exhausted'
    assert [evt[1]['stop_reason'] for evt in events if evt[0] == 'memory_consulted'] == [
        'insufficient_evidence', 'insufficient_evidence', 'recall_budget_exhausted']


def test_new_session_uses_current_rule_and_reuses_validated_report(governance_app, monkeypatch):
    import src.agentic_memory as memory
    monkeypatch.setattr(memory, 'as_of_day', lambda: date(2026, 11, 30))
    app, password, _ = governance_app
    store = app.state.store
    root = '/api/v1/memory/v2'

    def sign_in(client, name):
        assert client.post('/api/v1/auth/login', json={'username': name, 'password': password}).is_success

    def ask(client, text):
        sid = client.post('/api/v1/sessions', json={}).json()['session_id']
        tid = client.post(f'/api/v1/sessions/{sid}/messages',
                          json={'source_mode': 'auto', 'content': text}).json()['task_id']
        store.update_task(tid, status='running')
        execute_task(tid, store.settings)
        response = client.get('/api/v1/tasks/' + tid)
        assert response.is_success
        data = response.json()
        assert data['status'] == 'succeeded', data['error']
        return data

    with TestClient(app) as admin, TestClient(app) as author, TestClient(app) as outsider:
        sign_in(admin, 'admin')
        sign_in(author, 'author')
        sign_in(outsider, 'outsider')
        first = change('report_top_n', 3, '2026-11-01', 0, 'base')
        assert admin.post(root + '/facts', json=first).is_success
        assert author.post(root + '/facts', json=first).status_code == 403
        assert outsider.get(root).json()['layers']['project']['report_top_n']['current'] is None
        change_date = '2026-12-01'
        future = admin.post(root + '/facts', json=change('report_top_n', 7, change_date, 1, 'new')).json()
        assert admin.post(root + '/facts', json=change(
            'report_top_n', 7, '2026-12-02', 2, 'correct', corrects=future['event_id'])).is_success
        assert admin.get(root, params={'valid_on': change_date}).json()['layers']['project']['report_top_n']['current']['value'] == 3
        assert admin.get(root, params={'valid_on': '2026-12-02'}).json()['layers']['project']['report_top_n']['current']['value'] == 7

        profile = author.post(root + '/facts', json=change('answer_style', 'concise', '2026-11-01', 0, 'personal'))
        assert profile.is_success
        assert admin.get(root).json()['layers']['profile']['answer_style']['current'] is None
        assert '已更新' in ask(author, '请记住，以后报告默认用HTML')['final_response']
        assert author.get(root).json()['layers']['profile']['report_format']['current']['value'] == 'html'
        assert admin.get(root).json()['layers']['profile']['report_format']['current'] is None

        for month, verb in ((1, '按项目规则'), (2, '按项目规则'), (7, '用已验证流程')):
            task = ask(author, f'{verb}生成2017年{month}月Olist州销售排名报告')
            assert task['telemetry']['total_tokens'] == 0
            assert task['spec']['constraints']['semantic_request']['query']['limit'] == 3
            assert 'Top 3' in task['final_response']
            for rid in task['result']['report_ids']:
                assert author.get(f'/api/v1/artifacts/{rid}/preview').is_success
            assert bool(task['spec']['constraints']['agentic_report']['skill_id']) == (month == 7)
        assert len(author.get(root).json()['summaries']) == 3
        ids = {r['event_id'] for r in author.get(root).json()['summaries']}
        assert author.post(root + '/rebuild').json()['replayed'] == 3
        assert {r['event_id'] for r in author.get(root).json()['summaries']} == ids
        assert admin.get(root).json()['summaries'] == []
        assert outsider.get(root).json()['summaries'] == []
        from src.memory_trend import TREND
        early = ask(author, '用已验证流程生成2017年1月至2月Olist已交付订单月度趋势报告')
        assert '尚未通过' in early['final_response'] and not early['result']['report_ids']
        for months, reuse in [('1月至2月', False), ('2月至7月', False), ('1月至7月', True)]:
            verb = '用已验证流程' if reuse else '按项目规则'
            trend = ask(author, f'{verb}生成2017年{months}Olist已交付订单月度趋势报告')
            constraints = trend['spec']['constraints']
            assert constraints['semantic_request']['report_kind'] == 'monthly_order_trend'
            assert constraints['agentic_report']['workflow_id'] == TREND
            assert bool(constraints['agentic_report']['skill_id']) == reuse
            assert 'rule_revision' not in constraints['agentic_report']
            assert constraints['semantic_request']['query']['descending'] is False
            assert trend['result']['report_ids'] and 'Top' not in trend['final_response']
        summaries = author.get(root, params={'topic': 'olist 订单趋势'}).json()['summaries']
        assert len(summaries) == 3 and len(summaries[0]['evidence']) == 2
        assert all(s['report_kind'] == '月度订单趋势' for s in summaries)
        assert outsider.get(root, params={'topic': '订单趋势'}).json()['summaries'] == []
        monkeypatch.setattr('src.build_info.source_fingerprint', lambda: 'changed-implementation')
        blocked = ask(author, '用已验证流程生成2017年7月Olist州销售排名报告')
        assert '尚未通过' in blocked['final_response'] and not blocked['result']['report_ids']

