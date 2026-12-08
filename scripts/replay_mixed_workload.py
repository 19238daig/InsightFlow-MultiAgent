"""Replay concurrent short queries and report jobs through the normal demo Worker.

Run inside the API container of a dedicated ds-cluster-mixed-* demo. The same
driver works with one Worker or multiple leased Workers. Writes JSON evidence
under the demo volume and prints the same payload for host-side comparison.
"""
from concurrent.futures import ThreadPoolExecutor
from contextvars import copy_context
from datetime import datetime
from pathlib import Path
import argparse
import hashlib
import json
import re
import sys
import time
from bs4 import BeautifulSoup

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.config import Settings
from src.platform_db import actor_context, workspace_context
from src.schemas import MessageRequest, new_id, utcnow
from src.services import Services
from src.source_selection import enabled as auto_source_enabled
from src.storage import Store, TERMINAL
from src.telemetry import summarize_task


def wait_for(store, task_id, timeout):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        task = store.get_task(task_id)
        if task['status'] in TERMINAL:
            # The root span closes immediately after the result transaction.
            if task['status'] != 'succeeded' or any(
                event.get('name') == 'task.execute' for event in store.list_events(task_id)
            ):
                return task
        time.sleep(0.25)
    raise TimeoutError(f'Worker timed out for task {task_id}')


def run(clients, rounds, timeout, require_mixed_overlap=False):
    settings = Settings()
    if not (settings.platform_enabled and settings.platform_db_host == 'database' and
            settings.platform_db_name == 'studio' and settings.cluster_storage_id.startswith('ds-cluster-mixed-')
            and not settings.api_key.get_secret_value() and settings.perf_trace_enabled):
        raise SystemExit('Use a dedicated keyless ds-cluster-mixed-* demo with performance tracing.')
    store = Store(settings)
    # The demo initializer provisions this identity and its membership. The
    # normal Worker reauthorizes that submitting membership on every task.
    scope = next((w for w in store.platform.workspaces('demo_owner')
                  if w['id'] == 'default' and w['role'] == 'owner'), None)
    if scope is None:
        raise SystemExit('The seeded demo_owner membership is required.')
    workspace_context.set(scope)
    actor_context.set({'id': 'demo_owner'})
    service = Services(store)
    from src.source_report import direct_reports_enabled
    if not (settings.workflow_fast_paths and settings.context_policy == 'enforce' and
            direct_reports_enabled(store) and auto_source_enabled(settings, scope)):
        raise SystemExit('Enable automatic source selection, deterministic queries and verified reports for this demo.')
    required_tasks = clients * (2 + 2 * rounds)
    if settings.workspace_daily_task_limit:
        today = utcnow()[:10]
        consumed = sum(t['created_at'][:10] == today and t.get('kind') not in {'profile', 'kb_index', 'kb_refresh'}
                       for t in store.list_tasks())
        if settings.workspace_daily_task_limit - consumed < required_tasks:
            raise SystemExit(f'This replay needs {required_tasks} daily task slots. '
                             f'{settings.workspace_daily_task_limit - consumed} remain in this demo.')
    payload = b'pH;sample\n3.0;a\n3.2;b\n3.4;c\n'
    fixture_hash = hashlib.sha256(payload).hexdigest()
    fixture = store.safe_path('KB/winequality-white.csv')
    with store.lock:
        try:
            with fixture.open('xb') as output:
                output.write(payload)
        except FileExistsError:
            if fixture.read_bytes() != payload:
                raise SystemExit('Existing fixture differs. Use a fresh mixed-workload demo.')
        entries = [entry for entry in store.refresh_kb() if entry['name'] == fixture.name]
        if len(entries) != 1 or entries[0]['hash'] != fixture_hash:
            raise SystemExit('The isolated KB needs one unambiguous copy of the synthetic fixture.')
        file_id = entries[0]['file_id']
    run_id = new_id()
    sessions = [store.new_session(f'Mixed replay {run_id[:8]} {i+1}')['session_id'] for i in range(clients)]

    def submit(session, content, **options):
        req = MessageRequest(content=content, source_mode='auto', **options)
        with store.lock:
            task = service.submit(session, req, channel='replay')
            store.update_task(task['task_id'], replay_clients=clients)
        return task['task_id']

    question = '白葡萄酒的平均 pH 值是多少？'
    expected_answer = '白葡萄酒的平均 pH 值为 3.200。'

    def correct_scalar(task):
        result = task.get('result') or {}
        aids = result.get('analysis_ids') or []
        if (task['status'] != 'succeeded' or task.get('final_response') != expected_answer or
                result.get('execution_mode') != 'semantic_file' or len(aids) != 1 or result.get('report_ids')):
            return False
        evidence = store.get_analysis(aids[0], task['session_id'])
        return (evidence.task_id == task['task_id'] and evidence.input_versions == {file_id: fixture_hash}
                and evidence.metrics.get('wine_avg_ph') == '3.2')

    def prime(session):
        task = wait_for(store, submit(session, question), timeout)
        if not correct_scalar(task):
            raise ValueError('Synthetic scalar precondition failed for ' + task['task_id'])
        return task['result']['analysis_ids']

    def enqueue(lane):
        index, session, analyses = lane
        batch = []
        for turn in range(rounds):
            order = ['quick', 'report'] if (index + turn) % 2 else ['report', 'quick']
            for kind in order:
                tid = (submit(session, question) if kind == 'quick' else
                       submit(session, '根据已有分析结果生成HTML报告', analysis_ids=analyses, expected_outputs=['html']))
                batch.append((kind, tid))
        # Commit submission before the public cancel operation. Workers can see
        # this task in the interval and must honor a committed cancellation.
        tid = submit(session, '根据已有分析结果生成HTML报告', analysis_ids=analyses, expected_outputs=['html'])
        service.cancel(tid)
        return batch + [('cancel', tid)]

    with ThreadPoolExecutor(max_workers=clients) as executor:
        primes = [executor.submit(copy_context().run, prime, session) for session in sessions]
        inputs = [future.result() for future in primes]
        batch_started = time.monotonic()
        jobs = [executor.submit(copy_context().run, enqueue, lane) for lane in zip(range(clients), sessions, inputs)]
        batches = [future.result() for future in jobs]
    rows = []
    for session, expected_analyses, batch in zip(sessions, inputs, batches):
        previous_finish = None
        for kind, task_id in batch:
            task = wait_for(store, task_id, timeout)
            events = store.list_events(task_id)
            from src.task_stream import stream_times
            summary = summarize_task(task, events, settings=settings, stream_times=stream_times(store,task))
            messages = [m for m in store.get_session(session)['messages']
                        if m.get('task_id') == task_id and m['role'] == 'assistant']
            result = task.get('result') or {}
            reports = result.get('report_ids', [])
            artifacts = [a for a in store.list_artifacts(task_id) if a.mime_type.split(';')[0] == 'text/html']
            valid_report = (len(reports) == len(artifacts) == 1 and reports[0] == artifacts[0].artifact_id)
            if valid_report:
                html = store.resolve_artifact(reports[0]).read_bytes()
                conclusion = BeautifulSoup(html, 'html.parser').select_one('.report-conclusion')
                valid_report = (hashlib.sha256(html).hexdigest() == artifacts[0].hash and conclusion is not None and
                    re.search(r'(?<![\d.])3\.20*(?![\d.])', conclusion.get_text(' ', strip=True)) is not None and
                    set(artifacts[0].source_ids) == set(expected_analyses) == set(result.get('analysis_ids', [])))
            start = task.get('started_at')
            fifo = not (previous_finish and start and datetime.fromisoformat(start) < datetime.fromisoformat(previous_finish))
            if start:
                previous_finish = task.get('finished_at')
            routes = [e.get('route') for e in events if e.get('type') == 'task_routed']
            actual_mode = result.get('execution_mode')
            delivered = (task['status'] == 'cancelled' and task['cancel_requested'] and not messages and not reports and not artifacts
                         if kind == 'cancel' else task['status'] == 'succeeded' and start and task.get('finished_at') and len(messages) == 1 and
                         messages[0]['content'] == task['final_response'] and bool(routes) and routes[-1] == actual_mode and
                         (valid_report and actual_mode == 'verified_report' if kind == 'report'
                          else correct_scalar(task) and not artifacts))
            root = next((e for e in reversed(events) if e.get('name') == 'task.execute'), {})
            rows.append(dict(task_id=task_id, session_id=session, kind=kind, status=task['status'],
                             start=start, finish=task.get('finished_at'), submitted=task['created_at'], first_progress=summary['first_progress_seconds'],
                             elapsed_seconds=summary['elapsed_seconds'], queue_seconds=summary['queue_seconds'],
                             execution_seconds=summary['execution_seconds'], model_calls=summary['model_calls'],
                             process_wait=root.get('process_lock_wait_seconds'), advisory_wait=root.get('advisory_lock_wait_seconds'),
                             lock_attempts=root.get('platform_lock_attempts'), active_at_claim=task.get('worker_active_count'),
                             fifo=fifo, assistant_deliveries=len(messages), report_count=len(artifacts),
                             execution_mode=actual_mode, routes=routes,
                             passed=bool(delivered and fifo and summary['model_calls'] == 0)))
    quick = [r for r in rows if r['kind'] == 'quick' and r['start'] and r['finish']]
    reports = [r for r in rows if r['kind'] == 'report' and r['start'] and r['finish']]
    overlap = any(a['session_id'] != b['session_id'] and
                  max(datetime.fromisoformat(a['start']), datetime.fromisoformat(b['start'])) <
                  min(datetime.fromisoformat(a['finish']), datetime.fromisoformat(b['finish']))
                  for a in quick for b in reports)
    from statistics import median
    from math import ceil
    seconds=time.monotonic()-batch_started
    performance={}
    for kind in ('quick','report','cancel'):
        samples=sorted(r['elapsed_seconds'] for r in rows if r['kind']==kind and r['elapsed_seconds'] is not None)
        performance[kind]=dict(samples=len(samples),p50_seconds=median(samples) if samples else None,
            p95_seconds=samples[ceil(.95*len(samples))-1] if samples else None)
    events=sorted((datetime.fromisoformat(r[key]),step) for r in rows for key,step in
        [('submitted',1),('start' if r['start'] else 'finish',-1)] if r[key])
    pending=peak=0
    for _,step in events:
        pending+=step
        peak=max(peak,pending)
    evidence = dict(elapsed_batch_seconds=seconds, terminal_tasks_per_second=len(rows)/seconds,
                    latency=performance, peak_queued=peak, failed_checks=sum(not r['passed'] for r in rows),run_id=run_id, environment='single_docker_host', mode=settings.worker_mode,
                    clients=clients, rounds=rounds, fixture_sha256=fixture_hash, mixed_execution_overlapped=overlap,
                    overlap_required=require_mixed_overlap,
                    all_passed=all(row['passed'] for row in rows) and (overlap or not require_mixed_overlap), rows=rows)
    path = store.safe_path(f'state/cluster-probes/{run_id}/mixed.json')
    path.parent.mkdir(parents=True, exist_ok=True)
    serialized = json.dumps(evidence, ensure_ascii=False, indent=2, allow_nan=False)
    path.write_text(serialized, encoding='utf-8')
    print(serialized)
    return evidence['all_passed']


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--clients', type=int, choices=range(1, 17), default=4)
    parser.add_argument('--rounds', type=int, choices=range(1, 26), default=1)
    parser.add_argument('--timeout', type=int, default=240)
    parser.add_argument('--require-mixed-overlap', action='store_true',
                        help='Fail the parallel rehearsal unless a quick query and report overlapped across sessions.')
    args = parser.parse_args()
    sys.exit(0 if run(args.clients, args.rounds, args.timeout, args.require_mixed_overlap) else 1)
