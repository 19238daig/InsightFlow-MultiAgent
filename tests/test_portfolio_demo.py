"""Exercise the same Olist case from simulated Feishu ingress to report delivery."""

import hashlib
import json
import os
from pathlib import Path
from time import perf_counter

from bs4 import BeautifulSoup
from fastapi.testclient import TestClient
import psycopg

from src.business_evals import numbers, score_scalar
from src.channels.feishu.engine import Engine
from src.channels.feishu.state import key
from src.jobs import Worker
from src.reporting import ReportService
from test_database_core import isolated_postgres  # noqa: F401 - pytest fixture
from test_feishu import CONFIG, FakeIM, accept, callback, card_action, payload
from test_semantic_governance import governance_app  # noqa: F401 - pytest fixture


SUPPLEMENT = """
    INSERT INTO olist.customers VALUES ('c4','u4','BA'),('c5','u5','PR');
    INSERT INTO olist.orders VALUES ('o5','c4','delivered','2017-08-01'),
        ('o6','c5','delivered','2017-09-10'),('o7','c1','canceled','2017-10-01');
    INSERT INTO olist.order_items VALUES ('o4',1,200,5),('o5',1,8,1),('o6',1,6,1),('o7',1,999,0);
    INSERT INTO olist.order_payments VALUES ('o4',1,205),('o5',1,9),('o6',1,7),('o7',1,999);
"""


def rank_oracle(pg):
    with psycopg.connect(**{**pg, 'user': 'ds_test_reader'}) as conn:
        return conn.execute("""
            SELECT c.customer_state, SUM(i.price) AS gmv
            FROM olist.order_items i JOIN olist.orders o USING (order_id)
            JOIN olist.customers c USING (customer_id)
            WHERE o.order_status = 'delivered' AND o.order_purchase_timestamp >= DATE '2017-01-01'
                AND o.order_purchase_timestamp < DATE '2018-01-01'
            GROUP BY c.customer_state ORDER BY gmv DESC, c.customer_state
        """).fetchall()


def check_chart(html, expected):
    soup = BeautifulSoup(html, 'html.parser')
    labels = [mark.get('data-label', '') for mark in soup.select('figure.chart-card svg [id*="dsmark_"]')]
    assert len(labels) == len(expected)
    for state, gmv in expected:
        assert any(label.startswith(state + ':') and gmv in numbers(label) for label in labels), (labels, state, gmv)
    return soup


def test_olist_report_revision_and_attachment_delivery(governance_app, monkeypatch):
    app, password, pg = governance_app
    store = app.state.store
    with psycopg.connect(**pg) as conn:
        conn.execute(SUPPLEMENT)
    expected = rank_oracle(pg)
    assert len(expected) == 5

    (store.root / 'KB' / 'regional_sales.csv').write_text('state,sales\nSP,777\nRJ,888\n', encoding='utf-8')
    store.refresh_kb()
    wire = FakeIM()
    worker = Worker(store)
    worker.heartbeat()
    engine = Engine(store, CONFIG, wire)
    engine.book.heartbeat(CONFIG.app, True)
    metrics = []
    render_times = []
    generate = ReportService.generate

    def timed_generate(service, *args, **kwargs):
        started = perf_counter()
        result = generate(service, *args, **kwargs)
        render_times.append(perf_counter() - started)
        return result

    monkeypatch.setattr(ReportService, 'generate', timed_generate)

    with TestClient(app) as web:
        assert web.post('/api/v1/auth/login', json={'username': 'admin', 'password': password}).is_success
        binding = '/api/v1/channels/feishu/binding'
        code = web.post(binding + '/code').json()['code']
        accept(engine, payload('om_portfolio_bind', '绑定 ' + code))
        assert web.post(binding + '/confirm').json()['bound']

        def submit(phase, message):
            render_times.clear()
            started = perf_counter()
            row = accept(engine, message)
            progress = wire.messages[row['card'].removeprefix('om_')][3]
            assert row.get('task') and progress
            first_progress = perf_counter() - started
            assert worker.run_once(subprocess_mode=False)
            finished = perf_counter()
            engine.watch(engine.book.get('in', row['id']))
            engine.cycle()
            delivered = perf_counter()
            delivery = engine.book.get('out', key(row['id'], 'final', 'private'))
            assert delivery['state'] == 'done'
            task = web.get('/api/v1/tasks/' + row['task']).json()
            assert task['status'] == 'succeeded', task.get('error') or task.get('final_response')
            assert task['telemetry']['model_calls'] == 0 and task['telemetry']['total_tokens'] == 0
            metrics.append(dict(phase=phase, status=task['status'],
                execution_mode=task['result'].get('execution_mode'),
                source_ms=(task.get('source_resolution') or {}).get('elapsed_ms'),
                queue_seconds=task['telemetry']['queue_seconds'], execution_seconds=task['telemetry']['execution_seconds'],
                render_seconds=round(sum(render_times), 3) if render_times else None,
                first_simulated_card_seconds=round(first_progress, 3),
                event_to_terminal_seconds=round(finished - started, 3),
                simulated_delivery_seconds=round(delivered - finished, 3),
                model_calls=0, input_tokens=0, output_tokens=0))
            return row, task

        _, scalar = submit('metric', payload('om_portfolio_metric', 'Olist 2017年已交付商品成交额是多少？'))
        assert not score_scalar(scalar, [sum(amount for _, amount in expected)])
        assert [source['id'] for source in scalar['source_resolution']['sources']] == ['olist']

        original_row, original = submit('report', payload('om_portfolio_report', '生成2017年Olist各客户州商品成交额Top5报告'))
        v1 = original['result']['report_ids'][0]
        path = '/api/v1/artifacts/{}/download'
        response = web.get(path.format(v1))
        assert response.is_success
        before = response.content
        before_soup = check_chart(before, expected)
        assert not before_soup.select('table')
        original_file = engine.book.get('out', key(original_row['id'], 'report-' + v1, 'private'))
        assert original_file['state'] == 'done' and before in wire.files.values()
        assert '接着问' in str(wire.messages[original_row['card'].removeprefix('om_')][3])

        changed_row, changed = submit('revision', payload('om_portfolio_revision',
            '把上一份Top5报告改成Top3', parent=original_file['message_id']))
        v2 = changed['result']['report_ids'][0]
        assert v1 != v2
        response = web.get(path.format(v2))
        assert response.is_success
        after = response.content
        after_soup = check_chart(after, expected[:3])
        assert before_soup.find('h1') and after_soup.find('h1')
        original_headings = [heading.get_text(strip=True) for heading in before_soup.select('main h2')]
        assert original_headings and original_headings == [heading.get_text(strip=True) for heading in after_soup.select('main h2')]
        assert not any(artifact.kind in {'sql', 'database_query'} for artifact in store.list_artifacts(changed_row['task']))
        assert before == web.get(path.format(v1)).content
        assert len(wire.files) == 2

        token = card_action(wire, changed_row['card'], '领取报告附件')
        assert token
        action = callback(changed_row['card'], token)
        claimed = accept(engine, action)
        assert claimed['task'] == changed_row['task'] and len(wire.files) == 3
        assert accept(engine, action)['id'] == claimed['id'] and len(wire.files) == 3
        assert next(reversed(wire.files.values())) == after
        assert any(' - V2.html' in filename for filename in wire.files)
        historic = accept(engine, payload('om_portfolio_historic', '领取报告', parent=original_file['message_id']))
        assert historic['task'] == original_row['task'] and next(reversed(wire.files.values())) == before
        assert len(wire.files) == 4
        assert web.post(binding + '/unbind').is_success
        accept(engine, payload('om_portfolio_revoked', '领取报告'))
        assert len(wire.files) == 4

    if output := os.environ.get('INSIGHTFLOW_PORTFOLIO_OUTPUT'):
        directory = Path(output)
        samples = [('olist-top5.html', before), ('olist-top3.html', after)]
        for name, data in samples:
            (directory / name).write_bytes(data)
        evidence = dict(environment='in_process_worker_simulated_feishu',
                        oracle=[dict(state=state, gmv=str(amount)) for state, amount in expected],
                        steps=metrics, sha256={name: hashlib.sha256(data).hexdigest() for name, data in samples},
                        original_unchanged=True, revision_new_sql=0, verified_attachments=4)
        (directory / 'demo-evidence.json').write_text(json.dumps(evidence, indent=2), encoding='utf-8')
