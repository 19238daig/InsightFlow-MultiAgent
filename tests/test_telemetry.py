from datetime import datetime, timezone

from src.telemetry import summarize_task


def record(**changes):
    return dict(status='succeeded', created_at='2026-10-23T10:00:00Z',
                started_at='2026-10-23T10:00:03Z', finished_at='2026-10-23T10:00:10Z', **changes)


def usage(role, call_id=None, **changes):
    return dict(type='model_usage', role=role, call_id=call_id,
                usage=dict(input_tokens=10, output_tokens=5, total_tokens=15,
                           input_token_details={'cache_read': 4}, output_token_details={'reasoning': 2}), **changes)


def test_all_agents_totals_exclude_detail_subsets_and_duplicate_call_records():
    events = []
    for role in ('main', 'analyst', 'report_designer'):
        events += [dict(type='model_started', role=role, call_id=role), usage(role, role), usage(role, role)]
    events += [dict(type='agent_assigned', role='main', target='analyst', created_at='stamp')]
    result = summarize_task(record(), events)
    assert (result['input_tokens'], result['output_tokens'], result['total_tokens']) == (30, 15, 45)
    assert result['usage_status'] == 'complete' and result['model_calls'] == 3
    assert result['elapsed_seconds'] == 10 and result['queue_seconds'] == 3 and result['execution_seconds'] == 7
    assert result['routes'][0]['target'] == 'analyst'
    assert all(item['total_tokens'] == 15 for item in result['by_agent'])


def test_missing_partial_and_explicit_zero_usage_are_distinct():
    assert summarize_task(record(), [])['total_tokens'] is None
    events = [dict(type='model_started', role='main', call_id='one'), usage('main', 'one'),
              dict(type='model_started', role='main', call_id='two')]
    result = summarize_task(record(), events)
    assert result['usage_status'] == 'partial' and result['total_tokens'] == 15
    zero = usage('main', 'one')
    zero['usage'] = dict(input_tokens=0, output_tokens=0, total_tokens=0)
    result = summarize_task(record(), events[:1] + [zero])
    assert result['usage_status'] == 'complete' and result['total_tokens'] == 0


def test_filtered_observations_use_one_authorized_cohort_for_counts_spans_and_rows(tmp_path):
    from src.config import Settings
    from src.engineering import task_observations
    from src.platform_db import workspace_context
    from src.schemas import TaskSpec
    from src.storage import Store

    store = Store(Settings(workspace=tmp_path))
    sid = store.new_session()['session_id']
    records = []
    for workspace, source, channel in [('pilot','olist','feishu'), ('pilot','restricted','feishu'),
                                       ('other','olist','feishu'), ('pilot','olist','workbench')]:
        task = store.create_task(TaskSpec(session_id=sid,request='分析', database_source_ids=[source]))
        task.update(workspace_id=workspace, channel=channel, **record(), result={'execution_mode':'catalog_metric'})
        store.add_event(task['task_id'], 'span_completed', 'SQL', name='sql.read', duration_seconds=2)
        records.append(task)
    token = workspace_context.set({'id':'pilot','sources':['olist']})
    try:
        result = task_observations(store, records, channel='feishu')
        empty = task_observations(store, records, route='absent')
    finally:
        workspace_context.reset(token)
    assert result['sample_count'] == len(result['items']) == result['deterministic_count'] == 1
    assert result['items'][0]['task_id'] == records[0]['task_id']
    assert result['phases'] == [dict(name='sql.read', calls=1, seconds=2)]
    assert result['success_latency']['count'] == 1 and result['usage_coverage'] is None
    assert empty['sample_count'] == 0 and empty['p95_seconds'] is None and empty['phases'] == []


def test_running_clock_and_old_terminal_tasks_stop_at_recorded_finish():
    running = record()
    running.update(status='running', finished_at=None)
    now = datetime(2026, 10, 23, 10, 0, 20, tzinfo=timezone.utc)
    assert summarize_task(running, [], now=now)['elapsed_seconds'] == 20
    running.update(status='cancelled', updated_at='2026-10-23T10:00:12Z')
    assert summarize_task(running, [], now=now)['elapsed_seconds'] == 12
    old = record()
    old['started_at'] = None
    summary = summarize_task(old, [], now=now)
    assert summary['elapsed_seconds'] == 10 and summary['queue_seconds'] is None
    assert summarize_task(record(), [usage('main', seq=1)])['usage_status'] == 'recorded'


def test_observed_dependency_chain_uses_one_parallel_branch_and_requires_evidence():
    from src.engineering import _dependency_chain
    tid = 'trial'
    plan, nodes = [], {}
    for key, dependencies, start, end in [
            ('short', [], 0, 2), ('long', [], 0, 7), ('verify', ['long', 'short'], 8, 10)]:
        plan.append(dict(node_id=key, depends_on=dependencies, role='analyst',
                         instruction='Inspect evidence', acceptance='Validated'))
        nodes[key] = dict(status='succeeded', attempts=[dict(task_id=tid, status='succeeded',
            started_at=f'2026-12-02T10:00:{start:02}Z', finished_at=f'2026-12-02T10:00:{end:02}Z')])
    task = dict(task_id=tid, status='succeeded', workflow=dict(task_id=tid,
                plan=dict(goal='Inspect evidence', nodes=plan), nodes=nodes))
    chain, reason = _dependency_chain(task, [])
    assert reason is None and chain['seconds'] == 9
    assert [node['node_id'] for node in chain['nodes']] == ['long', 'verify']
    nodes['verify']['attempts'][0]['started_at'] = '2026-12-02T10:00:03Z'
    assert _dependency_chain(task, [])[0] is None
    del nodes['long']['attempts'][0]['finished_at']
    assert _dependency_chain(task, [])[0] is None
