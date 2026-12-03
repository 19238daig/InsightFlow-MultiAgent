import hashlib

import pytest
from fastapi.testclient import TestClient

from src.api import create_app
from src.backends import KnowledgeService
from src.config import Settings
from src.jobs import execute_task
from src.schemas import TaskSpec
from src.source_router_model import validate_decision
from src.source_selection import resolve_sources, verify_bound
from src.storage import StoreError
from test_semantic_governance import governance_app
from test_database_core import isolated_postgres


def completed(client, store, task_id):
    store.update_task(task_id, status='running')
    execute_task(task_id, store.settings)
    return client.get('/api/v1/tasks/' + task_id).json()


def test_auto_report_binds_immediately_preceding_result_in_same_session(tmp_path):
    app = create_app(Settings(workspace=tmp_path, workflow_fast_paths=True))
    store = app.state.store
    (tmp_path / 'KB' / 'winequality-white.csv').write_text('pH;quality\n3.2;6\n', encoding='utf8')
    with TestClient(app) as client:
        sid = client.post('/api/v1/sessions', json={}).json()['session_id']
        url = f'/api/v1/sessions/{sid}/messages'
        question = {'source_mode': 'auto', 'content': '白葡萄酒的平均 pH 值是多少？'}
        first = completed(client, store, client.post(url, json=question).json()['task_id'])
        assert first['status'] == 'succeeded'
        report = {'source_mode': 'auto', 'content': '把刚才的分析结果整理成 HTML 报告'}
        accepted = client.post(url, json=report)
        assert accepted.status_code == 202
        spec = store.get_task(accepted.json()['task_id'])['spec']
        assert spec['analysis_ids'] == first['result']['analysis_ids']
        assert spec['file_ids'] == first['spec']['file_ids']
        assert spec['expected_outputs'] == ['html']
        other = client.post('/api/v1/sessions', json={}).json()['session_id']
        separate = client.post(f'/api/v1/sessions/{other}/messages', json=report)
        assert store.get_task(separate.json()['task_id'])['spec']['analysis_ids'] == []


def test_file_autoselect_respects_mode_and_file_snapshot(tmp_path):
    app = create_app(Settings(workspace=tmp_path))
    store = app.state.store
    (tmp_path / 'KB' / 'winequality-white.csv').write_text('pH;quality\n3.1;6\n3.5;6\n', encoding='utf-8')
    (tmp_path / 'KB' / 'winequality-red.csv').write_text('pH;quality\n3.6;6\n', encoding='utf-8')
    with TestClient(app) as client:
        sid = client.post('/api/v1/sessions', json={}).json()['session_id']
        messages = f'/api/v1/sessions/{sid}/messages'
        question = '白葡萄酒的平均 pH 值是多少？'
        task_id = client.post(messages, json={'source_mode': 'auto', 'content': question}).json()['task_id']
        task = completed(client, store, task_id)
        assert task['status'] == 'succeeded', task.get('error')
        assert task['final_response'] == '白葡萄酒的平均 pH 值为 3.300。'
        assert task['telemetry']['total_tokens'] == 0
        assert [item['name'] for item in task['source_resolution']['sources']] == ['winequality-white.csv']
        assert 'bound_sources' not in task['spec']['constraints']
        pending = client.post(messages, json={'source_mode': 'manual', 'file_ids': [], 'content': question}).json()
        manual = completed(client, store, pending['task_id'])
        assert manual['status'] == 'waiting_user' and manual['spec']['file_ids'] == []
        pending = client.post(messages, json={'source_mode': 'none', 'content': question}).json()
        none = completed(client, store, pending['task_id'])
        assert none['status'] == 'waiting_user' and none['source_resolution']['sources'] == []
        assert client.post(messages, json={'source_mode': 'none', 'file_ids': task['spec']['file_ids'],
                                           'content': question}).status_code == 422
        stored = TaskSpec.model_validate(store.get_task(task_id)['spec'])
        (tmp_path / 'KB' / 'winequality-white.csv').write_text('pH\n4.0\n', encoding='utf-8')
        with pytest.raises(StoreError):
            verify_bound(store, stored, files=True)


def test_source_selection_resolves_only_scoped_database_and_preserves_report(governance_app):
    import json
    import psycopg
    from bs4 import BeautifulSoup
    from src.business_evals import numbers

    app, password, pg = governance_app
    with psycopg.connect(**{**pg, 'user':'ds_test_reader'}) as conn:
        expected = conn.execute("""
            SELECT c.customer_state, SUM(i.price)
            FROM olist.orders o JOIN olist.order_items i USING (order_id)
                JOIN olist.customers c USING (customer_id)
            WHERE o.order_status='delivered' AND o.order_purchase_timestamp >= DATE '2017-01-01'
                AND o.order_purchase_timestamp < DATE '2018-01-01'
            GROUP BY c.customer_state ORDER BY SUM(i.price) DESC, c.customer_state
        """).fetchall()
        order_count = conn.execute("SELECT COUNT(*) FROM olist.orders WHERE order_status='delivered'").fetchone()[0]

    def svg_values(html):
        soup = BeautifulSoup(html, 'html.parser')
        marks = soup.select('figure.chart-card svg [id*="dsmark_"]')
        return [mark.get('data-label', '') for mark in marks]

    store = app.state.store
    store.settings.report_direct_edits_workspaces = 'pilot'
    with TestClient(app) as client, TestClient(app) as outsider:
        assert client.post('/api/v1/auth/login', json={'username': 'admin', 'password': password}).is_success
        assert outsider.post('/api/v1/auth/login', json={'username': 'outsider', 'password': password}).is_success
        sid = client.post('/api/v1/sessions', json={}).json()['session_id']
        messages = f'/api/v1/sessions/{sid}/messages'
        outsider_session = outsider.post('/api/v1/sessions', json={}).json()['session_id']
        outside_id = outsider.post(f'/api/v1/sessions/{outsider_session}/messages',
            json={'content': 'Olist 已交付订单数是多少？', 'source_mode': 'auto'}).json()['task_id']
        denied = completed(outsider, store, outside_id)
        assert denied['status'] == 'waiting_user'
        assert denied['source_resolution']['sources'] == []
        task_id = client.post(messages, json={'content': 'Olist 已交付订单数是多少？', 'source_mode': 'auto'}).json()['task_id']
        task = completed(client, store, task_id)
        assert task['status'] == 'succeeded', task.get('error')
        assert f'{order_count} 单' in task['final_response'] and task['telemetry']['total_tokens'] == 0
        assert task['telemetry']['model_calls'] == 0
        assert task['spec']['database_tables'] == {'olist': ['olist.orders']}
        task_id = client.post(messages, json={'content': '销售额是多少？', 'source_mode': 'auto'}).json()['task_id']
        task = completed(client, store, task_id)
        assert task['status'] == 'waiting_user'
        choice = task['source_resolution']['choices'][0]
        chosen = client.post(messages, json={'content': choice['label'], 'source_mode': 'auto',
            'reply_to_task_id': task_id, 'source_choice_id': choice['id']})
        assert chosen.is_success, chosen.text
        answer = completed(client, store, chosen.json()['task_id'])
        assert answer['status'] == 'succeeded' and '80.00 BRL' in answer['final_response'], answer.get('error')
        task_id = client.post(messages, json={'content': '生成2017年Olist各客户州商品成交额Top3报告',
            'source_mode': 'auto'}).json()['task_id']
        report = completed(client, store, task_id)
        assert report['status'] == 'succeeded', report.get('error')
        rid = report['result']['report_ids'][0]
        original = client.get('/api/v1/artifacts/' + rid + '/download')
        assert original.is_success
        previous = hashlib.sha256(original.content).hexdigest()
        original_labels = svg_values(original.content)
        assert len(original_labels) == len(expected)
        for state, amount in expected:
            assert any(state in mark and amount in numbers(mark) for mark in original_labels)
        versions = client.get('/api/v1/sessions/'+sid).json()['report_versions']
        assert any(v['task_id']==task_id and rid in {a['artifact_id'] for a in v['artifacts']} for v in versions)
        revision_id = client.post(messages, json={'content': '把上一份Top3报告改成Top2',
            'source_mode': 'auto'}).json()['task_id']
        revision = completed(client, store, revision_id)
        assert revision['status'] == 'succeeded', revision.get('error')
        assert revision['result']['report_ids'][0] != rid
        assert revision['telemetry']['total_tokens'] == 0
        assert hashlib.sha256(client.get('/api/v1/artifacts/' + rid + '/download').content).hexdigest() == previous
        assert not [item for item in store.list_artifacts(revision_id) if item.kind == 'sql']
        edited = revision['result']['report_ids'][0]
        edited_raw = client.get(f'/api/v1/artifacts/{edited}/download').content
        edit_labels = svg_values(edited_raw)
        assert len(edit_labels) == 2
        for state, amount in expected[:2]:
            assert any(state in label and amount in numbers(label) for label in edit_labels)

        request = {'content':'把报告标题改为“区域营收复盘”', 'source_mode':'auto', 'base_report_id':edited}
        headers = {'Idempotency-Key':'isolated-report-title-edit'}
        first = client.post(messages, json=request, headers=headers).json()['task_id']
        assert client.post(messages, json=request, headers=headers).json()['task_id'] == first
        titled = completed(client, store, first)
        assert titled['status'] == 'succeeded', titled.get('error')
        changed = client.get('/api/v1/artifacts/'+titled['result']['report_ids'][0]+'/download').content
        assert '区域营收复盘' in BeautifulSoup(changed,'html.parser').find('h1').get_text()
        assert svg_values(changed) == edit_labels
        assert client.get(f'/api/v1/artifacts/{edited}/download').content == edited_raw
        assert not any(e['type']=='sql_started' for e in store.list_events(first))

        stream = '/api/v1/tasks/'+first+'/stream'
        frames = [json.loads(line[6:]) for line in client.get(stream).text.splitlines() if line.startswith('data: ')]
        cursor = frames[0]['seq']
        replay = [json.loads(line[6:]) for line in client.get(stream,params={'after':cursor}).text.splitlines()
                  if line.startswith('data: ')]
        assert [e['seq'] for e in replay] == [e['seq'] for e in frames if e['seq'] > cursor]


@pytest.mark.parametrize('content', ['{"candidate_id":"hidden"}', '{"candidate_id":"a","sql":"anything"}',
                                     'prose', '{"candidate_id":null}'])
def test_router_rejects_unlisted_ids_and_extra_actions(content):
    assert validate_decision(content, [{'id': 'a'}]) is None


def test_similar_catalog_candidates_ask_and_named_document_stays_scoped(tmp_path, monkeypatch):
    app = create_app(Settings(workspace=tmp_path))
    store = app.state.store
    for name, text in {'仓库盘点.md': '代理盘点政策内容。',
                       'warehouse.csv': 'inventory\n1\n', 'archive.csv': 'inventory\n2\n'}.items():
        (tmp_path / 'KB' / name).write_text(text, encoding='utf-8')

    def unexpected(*args):
        raise AssertionError('A close ranking should ask before invoking a model')

    monkeypatch.setattr('src.source_router_model.route_model', unexpected)
    with TestClient(app) as client:
        sid = client.post('/api/v1/sessions', json={}).json()['session_id']
        for item in store.list_files(sid):
            if item['name'].endswith('.csv'):
                store.update_file_metadata(item['file_id'], sid, profiles=[{'columns': ['inventory']}])
        messages = f'/api/v1/sessions/{sid}/messages'
        candidate = client.post(messages, json={'content': '统计 inventory 数据', 'source_mode': 'auto'}).json()
        result = completed(client, store, candidate['task_id'])
        assert result['status'] == 'waiting_user' and result['source_resolution']['reason'] == 'ambiguous_candidates'
        assert len(result['source_resolution']['choices']) == 2
        assert not result['spec']['file_ids'] and result['telemetry']['model_calls'] == 0
        named = client.post(messages, json={'content': '查看仓库盘点.md中的规则', 'source_mode': 'auto'}).json()
        result = completed(client, store, named['task_id'])
        assert result['source_resolution']['sources'][0]['kind'] == 'document'
        bound = KnowledgeService(store, result['spec']['file_ids']).snippets(sid)
        assert bound and all(chunk['name'] == '仓库盘点.md' for chunk in bound)


def test_question_selects_session_or_kb_by_topic_with_no_picker(tmp_path):
    app = create_app(Settings(workspace=tmp_path,api_key='',db_enabled=False))
    store = app.state.store
    with TestClient(app) as client:
        sid=client.post('/api/v1/sessions',json={}).json()['session_id']
        def add(name,source):
            path=tmp_path / ('KB' if source=='kb' else 'input/'+sid) / name
            path.parent.mkdir(parents=True,exist_ok=True)
            path.write_text('amount\n7\n',encoding='utf8')
            return store.register_file(path,name,None if source=='kb' else sid,source=source)['file_id']
        hr=add('emp.csv','kb')
        mexico=add('墨西哥项目数据.csv','kb')
        draft=add('local.csv','upload')
        def resolve(question):
            submitted=client.post(f'/api/v1/sessions/{sid}/messages',json={'content':question,'source_mode':'auto'})
            spec=TaskSpec.model_validate(store.get_task(submitted.json()['task_id'])['spec'])
            result,clarify=resolve_sources(spec,store,lambda *a,**kw:None,lambda:False)
            assert clarify is None,clarify
            return result.file_ids
        assert resolve('查询员工数量')==[hr]
        assert resolve('帮我生成墨西哥项目经营报告')==[mexico]
        assert resolve('分析刚上传的文件')==[draft]
        assert resolve('生成一份分析报告')==[draft]
        eu=add('EU value1.csv','kb')
        assert resolve('分析 EU value1.csv 中的数据')==[eu]


def test_open_database_question_discovers_authorized_catalog(governance_app):
    from src.platform_db import workspace_context
    app,password,_=governance_app
    store=app.state.store
    with TestClient(app) as client:
        client.post('/api/v1/auth/login',json={'username':'admin','password':password}).raise_for_status()
        sid=client.post('/api/v1/sessions',json={}).json()['session_id']
        tid=client.post(f'/api/v1/sessions/{sid}/messages',json={'content':'生成 freight_value 分布报告',
            'source_mode':'auto'}).json()['task_id']
        scope=workspace_context.set(client.get('/api/v1/auth/me').json()['workspace'])
        try:
            spec=TaskSpec.model_validate(store.get_task(tid)['spec'])
            selected,question=resolve_sources(spec,store,lambda *a,**kw:None,lambda:False)
            assert not question
            assert selected.database_source_ids==['olist']
            assert 'olist.order_items' in selected.database_tables['olist']
            assert store.get_task(tid)['source_resolution']['reason']=='catalog_match'
        finally:
            workspace_context.reset(scope)
