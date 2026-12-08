"""Submit paired synthetic cases through the application service and the Worker."""
from collections import Counter
import json
import math
from statistics import median
import time
import xml.etree.ElementTree as ET

from src.jobs import Worker, dispatch_task
from src.schemas import MessageRequest, TaskSpec
from src.services import Services
from src.task_stream import stream_times
from src.telemetry import summarize_task
from src.workflows.budget import WorkflowBudget


REQUIRED_QUALITY_CASES = frozenset({'rag-0', 'rag-4', 'sql-gmv-1', 'sql-payments-2',
                                    'sql-customers-3', 'regional-policy-sql-report'})


def quality_gate(cases, *, source_unchanged):
    baseline = [case for case in cases if case['variant'] == 'legacy']
    passed = {case['case_id'] for case in baseline if case['status'] == 'passed'}
    missing = sorted(REQUIRED_QUALITY_CASES - passed)
    complete = len(baseline) == 12 and len({case['case_id'] for case in baseline}) == 12 and all(
        case['status'] != 'not_run' for case in baseline)
    complete_pairs = len(cases) == 24 and len({(c['case_id'], c['variant']) for c in cases}) == 24 and all(
        c['status'] != 'not_run' for c in cases)
    return dict(passed=bool(complete and complete_pairs and source_unchanged and len(passed) >= 10 and not missing),
                default_passed=len(passed), default_planned=len(baseline), full_comparison=complete_pairs,
                required_cases_missing=missing, source_unchanged=source_unchanged)


def execution_detail(events):
    return dict(nodes=[(event.get('node_id'), event.get('role'))
                       for event in events if event.get('type') == 'node_started'],
                stages=[{'name': event['name'], 'seconds': event.get('duration_seconds')}
                        for event in events if event.get('type') == 'span_completed' and event.get('name')])


def product_case(store, case, shared, variant, oracle, timeout, *, force_workflow=False,
                 per_task_tokens=80000, per_task_calls=16):
    from scripts.eval_full import prepare, score, score_title_revision
    import psycopg

    sid = store.new_session('Synthetic ' + case['id'])['session_id']
    files = prepare(store, case, sid, bind_rule=True)
    expected = case.get('metrics')
    if 'sql' in case:
        with psycopg.connect(**oracle) as conn:
            cursor = conn.execute(case['sql'])
            expected = dict(cursor.fetchall()) if case['category'] in {'policy_sql_report','complex_report'} else cursor.fetchone()[0]
    worker = Worker(store)
    worker.heartbeat()
    phases = []

    def submit(request):
        clock = time.monotonic()
        queued = Services(store).submit(sid, request, _force_workflow=force_workflow)
        budget = WorkflowBudget(per_task_calls, min(shared.max_tokens, per_task_tokens), 128, parent=shared)
        def runner(task, active_store, event, cancelled):
            return dispatch_task(task, active_store, event, lambda: cancelled() or time.monotonic()-clock >= timeout,
                                 budget=budget)
        while store.get_task(queued['task_id'])['status'] == 'queued':
            if time.monotonic()-clock >= timeout or not worker.run_once(runner, subprocess_mode=False):
                raise TimeoutError('Synthetic Worker did not claim the queued task')
        record = store.get_task(queued['task_id'])
        events = store.list_events(record['task_id'])
        telemetry = summarize_task(record, events, settings=store.settings, stream_times=stream_times(store, record))
        result = record.get('result') or {}
        source = record.get('source_resolution') or {}
        phases.append(dict(task_id=record['task_id'], status=record['status'], route=[e['route'] for e in events if e.get('type') == 'task_routed'],
            mode=result.get('execution_mode'), source_ms=source.get('elapsed_ms'), budget=budget.snapshot(),
            seconds=round(time.monotonic()-clock,3), telemetry=telemetry,
            timed_out=time.monotonic()-clock >= timeout, error_code=record.get('error_code'),
            sources=[s['kind'] for s in source.get('sources', [])],
            **execution_detail(events)))
        return TaskSpec.model_validate(record['spec']), result or {'status': record['status']}

    options = {'file_ids': files} if files else {}
    if case['category'] in {'policy_sql_report', 'complex_report'}:
        options['database_source_ids'] = ['olist']
    if case['category'] in ('report','policy_sql_report','complex_report'):
        options['expected_outputs'] = ['html']
    start = time.monotonic()
    task, result = submit(MessageRequest(content=case['request'], source_mode='auto', **options))
    failures = score(store, task, result, case, expected)
    if case.get('fact') and case['category'] == 'rag':
        refs = result.get('references', [])
        expected_rules = {(fid,store.get_file(fid,sid)['hash']) for fid in files
                          if store.get_file(fid,sid)['name']=='rules.md'}
        if not any((r.get('file_id'),r.get('source_hash')) in expected_rules and r.get('location') for r in refs):
            failures.append('回答缺少本轮制度来源')
    if case.get('followup') and not failures:
        rid = result['report_ids'][0]
        original = store.resolve_artifact(rid).read_bytes()
        _, changed = submit(MessageRequest(content=case['followup'], expected_outputs=['html'], base_report_id=rid))
        ids = changed.get('report_ids') or []
        if (len(ids) != 1 or ids[0] == rid or original != store.resolve_artifact(rid).read_bytes()
                or not score_title_revision(original, store.resolve_artifact(ids[0]).read_bytes(), '修订后的经营分析')):
            failures.append('修订内容或原版保留失败')
    return dict(case_id=case['id'], family=case['family'], category=case['category'], split=case['split'],
                variant=variant, passed=not failures, failures=failures, task_id=task.task_id, session_id=sid,
                multi_turn=bool(case.get('followup')), expected_status=case.get('expected_status','completed'), phases=phases,
                latency_seconds=round(time.monotonic()-start,3), telemetry=phases[0]['telemetry'])


def publish(root, manifest, rows, stop):
    lookup = {(r['repetition'], r['case_id'], r['variant']): r for r in rows}
    cases, pairs = [], {}
    suite = ET.Element('testsuite', name=manifest['routing_mode'])
    for job in manifest['planned_order']:
        key = (job['repetition'], job['case_id'], job['variant'])
        row = lookup.get(key)
        phases = (row or {}).get('phases', [])
        status = ('not_run' if row is None else 'timeout' if any(p['timed_out'] for p in phases)
                  else 'passed' if row['passed'] else 'failed')
        telemetry = [p['telemetry'] for p in phases]
        case = dict(**job, status=status, seconds=row.get('latency_seconds') if row else None,
                    route=[(p['route'],p['mode'],p.get('nodes')) for p in phases],
                    phases=[dict(status=p['status'], error_code=p.get('error_code'), budget=p['budget'],
                                 first_progress_seconds=p['telemetry']['first_progress_seconds'],
                                 queue_seconds=p['telemetry']['queue_seconds'],source_ms=p.get('source_ms'),
                                 input_tokens=p['telemetry']['input_tokens'],output_tokens=p['telemetry']['output_tokens'],
                                 stages=p.get('stages', [])) for p in phases],
                    reported_tokens=sum(t['total_tokens'] or 0 for t in telemetry)
                        if any(t['total_tokens'] is not None for t in telemetry) else None,
                    missing_usage_calls=sum(t['unreported_calls'] for t in telemetry),
                    model_calls=sum(t['model_calls'] for t in telemetry) if telemetry else None,
                    failures=(row or {}).get('failures', []))
        cases.append(case)
        if row:
            pairs.setdefault(key[:2], {})[key[2]] = case
        test = ET.SubElement(suite,'testcase',name='/'.join(map(str,key)),time=str(case['seconds'] or 0))
        if status != 'passed':
            ET.SubElement(test,'skipped' if status=='not_run' else 'failure').text = stop if not row else '、'.join(case['failures'])
    diffs = [dict(repetition=k[0], case_id=k[1], seconds_seven_minus_legacy=round(p['seven']['seconds']-p['legacy']['seconds'],3),
                  both_passed=all(p[v]['status'] == 'passed' for v in ('legacy','seven')),
                  same_observed_route=p['seven']['route']==p['legacy']['route'] if all(p[v]['route'] for v in p) else None)
             for k,p in pairs.items() if {'legacy','seven'} <= p.keys() and all(p[v]['seconds'] is not None for v in ('legacy','seven'))]
    common_success = [pair['seconds_seven_minus_legacy'] for pair in diffs if pair['both_passed']]
    groups = {}
    for variant in manifest['variants']:
        observations = [c for c in cases if c['variant']==variant]
        times = sorted(c['seconds'] for c in observations if c['seconds'] is not None)
        groups[variant] = dict(counts=dict(Counter(c['status'] for c in observations)), latency_samples=len(times),
            p50_seconds=median(times) if times else None,p95_seconds=times[math.ceil(.95*len(times))-1] if times else None)
    evidence = dict(routing_mode=manifest['routing_mode'],case_set_sha256=manifest['case_set_sha256'],
                    counts=dict(Counter(c['status'] for c in cases)), stop_reason=stop, groups=groups, pairs=diffs, cases=cases,
                    common_success=dict(samples=len(common_success),
                        median_seconds_seven_minus_legacy=median(common_success) if common_success else None))
    (root/'comparison.json').write_text(json.dumps(evidence, ensure_ascii=False, indent=2),encoding='utf-8')
    md = ['# 产品路由配对结果','','样本为合成数据。耗时包含首轮和实际执行的修订。P95 使用最近秩。','',
          '|用例|组别|状态|秒|平台返回 Token|缺用量调用|','|---|---|---|---:|---:|---:|']
    for c in cases:
        md.append('|'+ '|'.join(str(c[k]) if c[k] is not None else '—' for k in
                  ('case_id','variant','status','seconds','reported_tokens','missing_usage_calls'))+'|')
    (root/'comparison.md').write_text('\n'.join(md)+'\n',encoding='utf-8')
    ET.ElementTree(suite).write(root/'comparison.xml',encoding='utf-8',xml_declaration=True)
    return evidence
