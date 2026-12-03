"""Closed comparison query, independent SQL oracle and workspace delivery."""
from datetime import date
from decimal import Decimal
from types import SimpleNamespace

import psycopg
import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from src.database.policy import validate_sql
from src.database.query import check_semantic_mapping
from src.channels.feishu.answer_format import format_answer
from src.jobs import execute_task
from src.platform_db import workspace_context
from src.semantic_catalog import builtin_bundle
from src.semantic_comparison import CONTRACT, match_question
from src.semantic_governance import SemanticGovernance
from src.semantic_query import SemanticQuery, compile_query
from src.schemas import TaskSpec
from src.source_selection import _choose
from src.storage import StoreError
from test_database_core import isolated_postgres
from test_semantic_governance import governance_app


def comparison(**fields):
    return SemanticQuery.model_validate({'metric_ids': ['delivered_item_gmv'], 'dimensions': ['customer_state'],
        'comparison': 'year_over_year', 'start_date': '2020-02-01', 'end_date': '2020-03-01', **fields})


def test_comparison_contract_and_historical_query():
    current = comparison()
    parsed = match_question('2020 年 2 月各客户州的已交付商品成交额比去年同月变化多少？')
    assert parsed and parsed.start_date == date(2020, 2, 1)
    assert parsed.comparison == current.comparison
    assert match_question('2020年2月各客户州的已交付商品成交额同比，排除 SP') is None
    legacy = SemanticQuery(metric_ids=['delivered_item_gmv'])
    historical_bundle = {**builtin_bundle(), 'id': 'approved-old'}
    assert 'comparison' not in compile_query(legacy, historical_bundle)['query']
    with pytest.raises(StoreError) as error:
        compile_query(current, historical_bundle)
    assert error.value.code == 'semantic_comparison_unavailable'
    with pytest.raises(StoreError):
        compile_query(current, builtin_bundle())
    supported = {**historical_bundle, 'comparisons': {'year_over_year': CONTRACT}}
    plan = compile_query(current, supported)
    assert plan['comparison']['prior'] == ['2019-02-01', '2019-03-01']
    validate_sql(plan['sql'], set(plan['tables']), params_count=len(plan['params']))
    with pytest.raises(StoreError):
        validate_sql(plan['sql'], set(plan['tables']) - {'olist.customers'}, params_count=len(plan['params']))
    with pytest.raises(StoreError) as error:
        check_semantic_mapping({'tables': []}, plan)
    assert error.value.code == 'semantic_schema_drift'


@pytest.mark.parametrize('fields', [{'end_date': '2020-02-29'}, {'start_date': '2020-02-02'},
    {'metric_ids': ['delivered_order_count']}, {'dimensions': ['purchase_month']}, {'order_by': 'payment'}])
def test_closed_scope(fields):
    with pytest.raises(ValidationError):
        comparison(**fields)


@pytest.mark.parametrize('allowed', [[], ['olist.orders']])
def test_cleared_or_limited_manual_selection_cannot_expand(allowed):
    store = SimpleNamespace(platform=None, settings=SimpleNamespace(semantic_yoy_enabled=True, semantic_yoy_workspaces='default',
                            semantic_yoy_local_demo=True, platform_enabled=False),
                            read_json=lambda path, default: default)
    task = TaskSpec(session_id='scope', request='2018年4月各客户州的已交付商品成交额同比',
                    database_source_ids=['olist'], database_tables={'olist': allowed}, constraints={'source_mode': 'manual'})
    selected = _choose(task, store, [], {'olist': {}}, lambda *a, **kw: None)
    assert selected.reason == 'scope_mismatch' and selected.question and not selected.sources


def test_local_builtin_comparison_is_opt_in_and_cannot_enable_platform():
    settings = SimpleNamespace(semantic_yoy_enabled=True, semantic_yoy_workspaces='default',
                               semantic_yoy_local_demo=False, platform_enabled=False)
    fake = SimpleNamespace(settings=settings, platform=None, read_json=lambda p, default: default)
    governance = SemanticGovernance(fake)
    with pytest.raises(StoreError):
        governance.compile(comparison(), builtin_bundle())
    settings.semantic_yoy_local_demo = True
    assert governance.compile(comparison(), builtin_bundle())['compiler_version'] == CONTRACT['version']
    fake.platform = object()
    settings.platform_enabled = True
    with pytest.raises(StoreError) as denied:
        governance.compile(comparison(), builtin_bundle())
    assert denied.value.status == 403
    scope = workspace_context.set({'id': 'default', 'sources': ['olist']})
    try:
        with pytest.raises(StoreError) as denied:
            governance.compile(comparison(), builtin_bundle())
        assert denied.value.code == 'semantic_comparison_unavailable'
    finally:
        workspace_context.reset(scope)


def test_yoy_uses_period_union_and_independent_totals(governance_app):
    _, _, pg = governance_app
    with psycopg.connect(**pg) as db:
        db.execute("""INSERT INTO olist.customers VALUES ('cc','uc','SC'),('ba','ub','BA'),('pr','up','PR')""")
        db.execute("""INSERT INTO olist.orders VALUES
            ('a','c1','delivered','2019-02-01'),('b','c1','delivered','2020-02-29 23:59'),
            ('c','c2','delivered','2019-02-28'),('d','c2','delivered','2020-02-11'),
            ('e','c3','delivered','2020-02-11'),('f','cc','delivered','2019-02-11'),
            ('g','ba','delivered','2019-02-11'),('h','ba','delivered','2020-02-11'),
            ('i','pr','delivered','2020-03-01'),('j','c1','canceled','2020-02-01')""")
        db.execute("""INSERT INTO olist.order_items VALUES
            ('a',1,5,0),('a',2,5,0),('b',1,25,0),('c',1,20,0),('d',1,50,0),
            ('e',1,3,0),('f',1,8,0),('g',1,0,0),('h',1,4,0),('i',1,99,0),('j',1,999,0)""")

        def result(**fields):
            plan = compile_query(comparison(**fields), {**builtin_bundle(), 'id': 'sql-oracle',
                                 'comparisons': {'year_over_year': CONTRACT}})
            with psycopg.RawCursor(db) as cursor:
                cursor.execute(plan['sql'], plan['params'])
                return cursor.fetchall()

        rows = result()
        # Two separate simple joins and Python alignment serve as the independent oracle.
        def totals(start, end):
            return dict(db.execute("""SELECT c.customer_state, sum(i.price) FROM olist.order_items i
                JOIN olist.orders o USING (order_id) JOIN olist.customers c USING (customer_id)
                WHERE o.order_status='delivered' AND o.order_purchase_timestamp >= %s::date
                AND o.order_purchase_timestamp < %s::date GROUP BY c.customer_state""", (start, end)))

        now, before = totals('2020-02-01', '2020-03-01'), totals('2019-02-01', '2019-03-01')
        assert {row[0] for row in rows} == now.keys() | before.keys()
        for state, current, prior, reason, delta, rate in rows:
            assert current == now.get(state) and prior == before.get(state)
            if current is None or prior is None:
                assert reason == ('current_missing' if current is None else 'prior_missing')
                assert delta is None and rate is None
            else:
                assert delta == current - prior
                if prior == 0:
                    assert reason == 'zero_base' and rate is None
                else:
                    assert reason == 'comparable' and rate == 100 * (current - prior) / prior
        assert [row[0] for row in result(limit=2)] == ['RJ', 'SP']
        assert result(customer_states=['SP'])[0][-1] == Decimal(150)
        db.execute("DELETE FROM olist.orders WHERE order_id IN ('i','b')")
        assert all(row[3] == 'current_partial' and row[-1] is None for row in result())


def test_typed_and_chat_queries_share_comparison_and_immutable_report(governance_app):
    app, password, pg = governance_app
    store = app.state.store
    store.settings.semantic_yoy_workspaces = 'pilot'
    # The fixture already contains two orders in SP, a year apart. Complete January coverage.
    with psycopg.connect(**pg) as db:
        db.execute("INSERT INTO olist.order_items VALUES ('o4',1,75,0)")
        db.execute("INSERT INTO olist.orders VALUES ('scope_end','c1','canceled','2018-02-01')")
    with TestClient(app) as client:
        assert client.post('/api/v1/auth/login', json={'username': 'admin', 'password': password}).status_code == 200
        session = client.post('/api/v1/sessions', json={'title': '同比回归'}).json()['session_id']
        path = '/api/v1/sessions/' + session
        query = comparison(start_date='2018-01-01', end_date='2018-02-01').model_dump(mode='json')
        releases = '/api/v1/engineering/semantic/releases'
        assert not client.get(releases).json()['year_over_year_available']
        assert client.post(path + '/semantic/query', json={'query': query}).status_code == 409
        unapproved = client.post(path + '/messages', json={'source_mode': 'auto',
            'content': '2018年1月各客户州的已交付商品成交额比去年同月变化多少？'})
        assert unapproved.status_code == 202
        blocked_id = unapproved.json()['task_id']
        store.update_task(blocked_id, status='running')
        execute_task(blocked_id, store.settings)
        blocked = client.get('/api/v1/tasks/' + blocked_id).json()
        assert blocked['status'] == 'waiting_user' and '审核' in blocked['final_response']
        assert not blocked['result']['analysis_ids']
        def publish_as(uid, action, **fields):
            with TestClient(app) as reviewer:
                assert reviewer.post('/api/v1/auth/login', json={'username': uid, 'password': password}).status_code == 200
                result = reviewer.post(releases, json={'action': action, 'release_id': 'approved-yoy', **fields})
                assert result.status_code == 200, result.text
        for uid, role in [('author', 'data_steward'), ('business', 'business_owner'), ('steward', 'data_steward')]:
            publish_as('admin', 'assign', user_id=uid, review_role=role)
        publish_as('author', 'draft')
        publish_as('business', 'approve')
        assert client.post(path + '/semantic/query', json={'query': query}).status_code == 409
        publish_as('steward', 'approve')
        assert client.post(path + '/semantic/query', json={'query': query}).status_code == 409
        publish_as('admin', 'activate')
        assert client.get(releases).json()['year_over_year_available']
        with TestClient(app) as outsider:
            assert outsider.post('/api/v1/auth/login', json={'username': 'outsider', 'password': password}).status_code == 200
            other = outsider.post('/api/v1/sessions', json={'title': '隔离工作区'}).json()['session_id']
            assert outsider.post('/api/v1/sessions/' + other + '/semantic/query', json={'query': query}).status_code == 403
        def finish(response):
            assert response.status_code == 202, response.text
            task_id = response.json()['task_id']
            store.update_task(task_id, status='running')
            execute_task(task_id, store.settings)
            task = client.get('/api/v1/tasks/' + task_id).json()
            assert task['status'] == 'succeeded', task.get('error')
            return task
        typed = finish(client.post(path + '/semantic/query', json={'query': query}))
        chat = finish(client.post(path + '/messages', json={'source_mode': 'auto',
            'content': '2018年1月各客户州的已交付商品成交额比去年同月变化多少？'}))
        assert '同比 50.00%' in typed['result']['final_response']
        assert typed['result']['final_response'] == chat['result']['final_response']
        assert '同比 50.00%' in format_answer(chat['result']['final_response']).plain
        report = finish(client.post(path + '/semantic/query', json={'query': query, 'html_report': True}))
        artifact = report['result']['report_ids'][0]
        preview = '/api/v1/artifacts/' + artifact + '/preview'
        original = client.get(preview)
        assert original.status_code == 200 and '<svg' in original.text and 'BRL' in original.text
        evidence = client.get('/api/v1/tasks/' + report['task_id'] + '/semantic-evidence').json()['items']
        assert evidence and all(e['coverage']['prior'] == 'full' and e['snapshot_id'] for e in evidence)
        store.settings.semantic_yoy_enabled = False
        assert client.post(path + '/semantic/query', json={'query': query}).status_code == 409
        assert client.get(preview).content == original.content
        store.settings.semantic_yoy_enabled = True
        publish_as('admin', 'revoke')
        assert not client.get(releases).json()['year_over_year_available']
        assert client.get(preview).content == original.content
