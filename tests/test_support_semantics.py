"""Exercise both real submission paths, approvals, business truth and historical access."""
from contextlib import ExitStack
import csv
from decimal import Decimal
from io import StringIO
from pathlib import Path
import re

from fastapi.testclient import TestClient
import psycopg
import pytest
from src.jobs import execute_task
from src.semantic_catalog import builtin_bundle
from src.semantic_query import SemanticQuery, compile_query
from src.storage import StoreError
from test_database_core import isolated_postgres  # noqa: F401
from test_semantic_governance import governance_app  # noqa: F401


def test_policy_boundaries_and_registered_operator():
    def compile(**fields):
        return compile_query(SemanticQuery(source_id='support', metric_ids=['ticket_sla_met_rate'], **fields))
    assert compile(start_date='2025-06-01',end_date='2025-07-01')['policy_version']=='2025-A'
    assert compile(policy_as_of='2025-07-01')['policy_version']=='2025-B'
    with pytest.raises(StoreError, match='制度基准日'):
        compile(start_date='2025-06-01',end_date='2025-08-01')
    extra = compile(policy_as_of='2025-07-01',queues=["O'Brien"])
    assert "O'Brien" not in extra['sql'] and "O'Brien" in extra['params']
    assert 'handling_hours <= $3' in extra['sql']
    assert builtin_bundle()['ontology']['source_id']=='olist'


def test_support_release_chat_report_revoke(governance_app):
    app,pw,pg=governance_app
    store=app.state.store
    store.settings.support_domain_enabled=True
    with psycopg.connect(**pg) as admin:
        admin.execute((Path(__file__).resolve().parents[1]/'db/support-demo.sql').read_text(encoding='utf8'))
        admin.execute('GRANT USAGE ON SCHEMA support TO ds_test_reader')
        admin.execute('GRANT SELECT ON support.closed_tickets TO ds_test_reader')
        admin.execute("""UPDATE ds_platform.workspaces SET sources='["olist","support"]' WHERE id='pilot'""")
        with pytest.raises(psycopg.errors.UniqueViolation):
            with admin.transaction():
                admin.execute("INSERT INTO support.closed_tickets VALUES ('AF-003','2025-08-01','一线',24)")
        hours=[r[0] for r in admin.execute("SELECT handling_hours FROM support.closed_tickets WHERE closed_on >= '2025-08-01'")]
        expected=Decimal(sum(h>24 for h in hours))*100/len(hours)
    path='/api/v1/engineering/semantic/releases?domain=support'
    with ExitStack() as stack:
        def login(uid):
            client=stack.enter_context(TestClient(app))
            assert client.post('/api/v1/auth/login',json=dict(username=uid,password=pw)).is_success
            return client
        admin,author,business,steward,outsider=map(login,['admin','author','business','steward','outsider'])
        assert outsider.get(path).status_code==403
        assert admin.get('/api/v1/engineering/metrics?domain=support').json()['items'][0]['grain']=='唯一已关闭工单'
        def change(client,action,**kw):
            res=client.post(path,json=dict(action=action,release_id='support-pilot',**kw))
            assert res.is_success,res.text
        for uid,role in [('author','data_steward'),('business','business_owner'),('steward','data_steward')]:
            change(admin,'assign',user_id=uid,review_role=role)
        change(author,'draft')
        change(business,'approve')
        change(steward,'approve')
        change(admin,'activate')
        assert admin.get('/api/v1/engineering/semantic/releases').json()['active'] is None
        graph=admin.get('/api/v1/engineering/semantic/graph?domain=support&focus=metric:ticket_sla_late_rate').json()
        assert any(n['id']=='policy:2025-B' for n in graph['nodes'])
        sid=admin.post('/api/v1/sessions',json={'title':'合成工单月报'}).json()['session_id']
        base='/api/v1/sessions/'+sid
        def run(url,body):
            posted=admin.post(base+url,json=body)
            assert posted.status_code==202,posted.text
            tid=posted.json()['task_id']
            execute_task(tid,store.settings)
            result=admin.get('/api/v1/tasks/'+tid).json()
            assert result['status']=='succeeded',result.get('error') or result.get('final_response')
            return result
        task=run('/messages',{'content':'2025年8月售后工单超时率','source_mode':'auto'})
        actual = re.search(r'([\d.]+)\s*%', task['final_response'])
        assert actual and Decimal(actual[1]).quantize(Decimal('.001'))==expected.quantize(Decimal('.001'))
        assert task['spec']['constraints']['semantic_release']['domain']=='support'
        assert task['telemetry']['model_calls']==0
        query=dict(source_id='support',metric_ids=['closed_ticket_count','late_ticket_count','ticket_sla_met_rate'],
                   dimensions=['queue'],order_by='closed_ticket_count',start_date='2025-08-01',end_date='2025-09-01',limit=5)
        for dimension, group, start, expected_count, expected_late, met_pct in (
                ('queue','一线','2025-08-01',2,1,50),
                ('queue','二线','2025-08-01',1,0,100),
                ('closed_month','2025-03-01','2025-03-01',2,1,50)):
            params = {**query,'dimensions':[dimension], 'start_date':start,
                      'end_date':'2025-04-01' if dimension=='closed_month' else '2025-09-01'}
            if dimension=='queue':
                params['queues']=[group]
            scoped = run('/semantic/query',dict(query=params))
            artifacts = admin.get('/api/v1/tasks/'+scoped['task_id']+'/artifacts').json()['items']
            table, = [a for a in artifacts if a['kind']=='table']
            contents = admin.get('/api/v1/artifacts/'+table['artifact_id']+'/download')
            assert contents.is_success
            row, = csv.DictReader(StringIO(contents.content.decode('utf-8-sig')))
            assert row[dimension] == group
            assert Decimal(row['closed_ticket_count']) == expected_count
            assert Decimal(row['late_ticket_count']) == expected_late
            assert Decimal(row['ticket_sla_met_rate']) == met_pct
        report=run('/semantic/query',dict(query=query,html_report=True))
        empty=run('/semantic/query',dict(query=dict(source_id='support',metric_ids=['ticket_sla_late_rate'],
            start_date='2025-09-01',end_date='2025-10-01')))
        assert '没有符合条件' in empty['final_response']
        art=report['result']['report_ids'][0]
        url='/api/v1/artifacts/'+art+'/download'
        before=admin.get(url)
        assert before.is_success and '已关闭工单数' in before.text
        evidence='/api/v1/tasks/'+report['task_id']+'/semantic-evidence'
        assert admin.get(evidence).json()['items'][0]['policy_version']=='2025-B'
        impact=admin.get(base+'/semantic/impact?domain=support&metric_id=closed_ticket_count').json()
        assert art in [r['artifact_id'] for r in impact['items']]
        change(admin,'revoke')
        assert admin.get(evidence).json()['items'][0]['revoked']
        assert admin.get(url).content==before.content
        assert admin.post(base+'/semantic/query',json=dict(query=query)).status_code==409
