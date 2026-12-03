"""Read-only operational evidence; no model calls in HTTP handlers."""
import time
from src.telemetry import summarize_task


def capability_status(store):
    settings = store.settings
    from src.vector_index import _ollama_reachable
    configured = settings.embedding_backend
    semantic = configured != 'local' and _ollama_reachable(settings.ollama_url)
    from src.leases import worker_status
    worker = worker_status(store)
    return dict(
        retrieval=dict(backend='ollama:' + settings.ollama_embed_model if semantic else 'local-ngram',
                       semantic=semantic, incremental=True, namespace_isolation=True,
                       note='本地语义向量' if semantic else '离线哈希向量；不代表语义模型质量'),
        memory=dict(roles=['analyst', 'report_designer'], vector_sync=True),
        fallback=dict(configured=bool(settings.llm_fallbacks), partial_stream_policy='stop_without_concatenation'),
        mcp=dict(transport='stdio', remote_configured=bool(settings.mcp_issuer_url and settings.mcp_jwks_url and settings.mcp_resource_url),
                 execution='worker_queue', command='python -m src.mcp_server'),
        worker=dict(ready=worker['ready'], concurrency=worker.get('capacity', 0),
                    mode=settings.worker_mode, instances=len(worker.get('workers', []))),
        context=dict(policy=settings.context_policy, fast_paths=settings.workflow_fast_paths),
        workflow=dict(enabled=getattr(settings, 'workflow_v2_enabled', False),
                      roles=(['main','planner','analyst','verifier','report_designer'] if settings.workflow_role_profile=='five'
                        else ['main', 'planner', 'retriever', 'sql_analyst', 'analyst', 'verifier', 'report_designer']),
                      max_parallel=getattr(settings, 'workflow_max_parallel', 2),
                      recovery='official_'+settings.workflow_checkpoint_backend+'_business_node_checkpoints',
                      distributed_workers=settings.worker_mode == 'leased'),
        stages=['能力修复', '评测基准', '指标语义', '用户与空间', '部署与观测'])


TASK_TYPES = {
    'metric': '指标快查', 'analysis': '开放分析', 'report': '生成报告',
    'revision': '报告修订', 'unknown': '未知',
}


def observation_type(spec, kind):
    constraints = spec.get('constraints') or {}
    if constraints.get('report_revision'):
        return 'revision'
    if (set(spec.get('expected_outputs') or []) & {'html', 'xlsx'}
            or (constraints.get('semantic_request') or {}).get('html_report')):
        return 'report'
    # Unambiguous user requests can retain their original goal through a clarification.
    import re
    if re.search(r'^(?:请|帮我|请帮我)?(?:生成|制作|导出|写)(?:一份|一个)?[^。？！?\n]{0,90}报告|^generate (?:a |an )?[^.!?\n]{0,90}report', spec.get('request', '').strip(), re.I):
        return 'report'
    if kind in {'semantic_query', 'business_metric', 'mcp_metric'}:
        return 'metric'
    return 'unknown'


def _routing(task, events):
    spec = task.get('spec') or {}
    kind = task.get('kind', 'message')
    inferred = observation_type(spec, kind)
    task_type = inferred if inferred != 'unknown' else task.get('task_type', 'unknown')
    route = 'unknown'
    reason = None
    for event in events:
        if event['type'] == 'task_routed':
            route, reason = event['route'], event.get('reason')
            if event.get('task_type') == 'revision' or (event.get('task_type') and task_type not in {'report', 'revision'}):
                task_type = event['task_type']
        elif event['type'] == 'workflow_planned':
            route, reason = 'dag', 'validated_workflow'
        elif event['type'] == 'workflow_fast_path' and event.get('mode') == 'pinned_report_revision':
            route, reason, task_type = 'pinned_revision', 'pinned_base_report', 'revision'
        elif event['type'] == 'workflow_fast_path' and event.get('mode') == 'verified_report':
            route, reason, task_type = 'verified_report', 'bound_verified_analysis', 'report'
        elif event['type'] == 'workflow_fast_path_fallback':
            route, reason = 'report_expert', 'verified_render_fallback'
    result = task.get('result') or {}
    mode = result.get('execution_mode')
    if route == 'unknown' and mode:
        route = mode
    if result.get('report_ids') and task_type != 'revision':
        task_type = 'report'
    elif task_type == 'unknown':
        if route in {'catalog_metric', 'semantic_file', 'semantic_query', 'mcp_metric'}:
            task_type = 'metric'
        elif route in {'deep_agents', 'dag'}:
            task_type = 'analysis'
    return task_type, route, reason


def _distribution(values):
    from math import ceil
    values = sorted(value for value in values if value is not None)
    return {'count': len(values), **{
        f'p{p}_seconds': values[ceil(len(values) * p / 100) - 1] if values else None
        for p in (50, 95)
    }}


def _dependency_chain(task, events):
    """Longest dependency path weighted by observed node runtimes in this task."""
    from datetime import timedelta
    from src.telemetry import TERMINAL, _date
    from src.workflows.contracts import PlanSpec

    ledger = task.get('workflow')
    if not isinstance(ledger, dict):
        return None, None
    if task.get('status') not in TERMINAL:
        return None, '任务仍在运行'
    if ledger.get('task_id') != task['task_id'] or sum(e['type'] == 'workflow_planned' for e in events) > 1:
        return None, '无法将完整计划唯一对应到本次任务'
    source_plan = ledger.get('plan')
    plan_nodes = source_plan.get('nodes') if isinstance(source_plan, dict) else None
    if not isinstance(plan_nodes, list) or any(not isinstance(n, dict) or not isinstance(n.get('depends_on'), list)
                                              for n in plan_nodes):
        return None, '缺少节点依赖记录'
    try:
        plan = PlanSpec.model_validate(source_plan)
    except ValueError:
        return None, '缺少可验证的节点依赖'
    states = ledger.get('nodes')
    if not isinstance(states, dict) or set(states) != {node.node_id for node in plan.nodes}:
        return None, '计划与执行记录不完整'
    observed, best = {}, {}
    for node in sorted(plan.nodes, key=lambda n: len(plan.ancestors(n.node_id))):
        state = states[node.node_id]
        if not isinstance(state, dict):
            return None, '缺少节点执行记录'
        attempts = state.get('attempts')
        if (state.get('reused_from') or not isinstance(attempts, list) or len(attempts) != 1
                or not isinstance(attempts[0], dict) or attempts[0].get('task_id') != task['task_id']):
            return None, '缺少本次单次执行记录，或包含重试及检查点复用'
        attempt = attempts[0]
        start, end = _date(attempt.get('started_at')), _date(attempt.get('finished_at'))
        if (state.get('status') not in {'succeeded', 'failed', 'interrupted'}
                or state['status'] != attempt.get('status') or not start or not end or start > end):
            return None, '节点缺少完整的终态时间'
        if any(observed[dep][1] > start for dep in node.depends_on):
            return None, '依赖完成时间晚于后继启动时间'
        observed[node.node_id] = start, end
        duration, prefix = max((best[d] for d in node.depends_on), default=(timedelta(), ()))
        best[node.node_id] = duration + (end - start), (*prefix, node.node_id)

    # A DAG can have more than one sink or equally long paths.
    sinks = set(best) - {dep for node in plan.nodes for dep in node.depends_on}
    duration, path = max(best[node_id] for node_id in sinks)
    return dict(seconds=round(duration.total_seconds(), 6), nodes=[
        dict(node_id=node_id, seconds=round((observed[node_id][1]-observed[node_id][0]).total_seconds(), 6))
        for node_id in path]), None


def task_observations(store, tasks=None, *, task_type=None, route=None, channel=None, status=None, concurrency=None):
    from collections import Counter, deque
    from src.task_stream import stream_times
    from src.platform_api import task_sources_visible
    from src.platform_db import record_visible, workspace_context
    scope = workspace_context.get()
    all_tasks = store.list_tasks() if tasks is None else tasks
    recent = deque((task for task in all_tasks
                    if task.get('kind', 'message') in {'message', 'semantic_query', 'business_metric', 'mcp_metric'}
                    and record_visible(task, scope) and task_sources_visible(task, scope)), maxlen=200)
    filters = dict(task_type=task_type, route=route, channel=channel, status=status, concurrency=concurrency)
    facets = {key: set() for key in filters}
    rows, phases = [], {}
    for task in recent:
        events = store.list_events(task['task_id'])
        category, path, reason = _routing(task, events)
        keys = dict(task_type=category, route=path, channel=task.get('channel') or 'unknown',
                    status=task['status'], concurrency=(f"clients:{task['replay_clients']}" if task.get('replay_clients')
                        else str(task.get('worker_active_count') or 'unknown')))
        for key, value in keys.items():
            facets[key].add(value)
        if any(value is not None and keys[key] != value for key, value in filters.items()):
            continue
        summary = summarize_task(task, events, settings=store.settings, stream_times=stream_times(store, task))
        task_phases = Counter()
        lock_wait = None
        ready_waits = []
        for event in events:
            if event.get('type') == 'node_started' and isinstance(event.get('ready_wait_seconds'), (int, float)):
                ready_waits.append(dict(node_id=event.get('node_id'), attempt_id=event.get('attempt_id'),
                    role=event.get('role'), ready_at=event.get('ready_at'), started_at=event.get('created_at'),
                    seconds=event['ready_wait_seconds']))
            if event.get('type') == 'span_completed':
                name = event.get('name', 'unknown')
                if name == 'task.execute' and event.get('platform_lock_attempts') is not None:
                    if lock_wait is None:
                        lock_wait = Counter()
                    for field in ('platform_lock_attempts', 'process_lock_wait_seconds', 'advisory_lock_wait_seconds'):
                        lock_wait[field] += event.get(field) or 0
                seconds = event.get('duration_seconds') or 0
                phase = phases.setdefault(name, dict(name=name, calls=0, seconds=0.0))
                phase['calls'] += 1
                phase['seconds'] += seconds
                task_phases[name] += seconds
        delivery = next((e for e in reversed(events) if e['type'] == 'channel_delivery'), {})
        chain, chain_reason = _dependency_chain(task, events)
        rows.append(dict(task_id=task['task_id'], session_id=task.get('session_id'), **keys,
                         dependency_chain=chain, dependency_chain_reason=chain_reason,
                         category=TASK_TYPES.get(category, TASK_TYPES['unknown']), route_reason=reason,
                         worker_active_count=task.get('worker_active_count'), replay_clients=task.get('replay_clients'),
                         lock_wait=dict(lock_wait) if lock_wait is not None else None, node_ready_waits=ready_waits,
                         failure_stage=task.get('failure_stage'), error_code=task.get('error_code'),
                         delivery_state=delivery.get('delivery_state'), delivery_seconds=delivery.get('delivery_seconds'),
                         checkpoint_count=len(task.get('verified_checkpoints', {})),
                         stage_seconds={k: round(v, 3) for k, v in task_phases.items()}, **summary))
    ended = [row for row in rows if row['finished']]
    successful = [row for row in ended if row['status'] == 'succeeded']
    latency = _distribution(row['elapsed_seconds'] for row in ended)
    attempts = sum(row['model_calls'] for row in rows)
    observed = attempts - sum(row['unreported_calls'] for row in rows)
    locks = [row['lock_wait'] for row in rows if row['lock_wait'] is not None]
    node_waits = [entry['seconds'] for row in rows for entry in row['node_ready_waits']]
    waits = dict(lock_tasks=len(locks), lock_attempts=sum(entry['platform_lock_attempts'] for entry in locks),
        process_lock_seconds=round(sum(entry['process_lock_wait_seconds'] for entry in locks), 6) if locks else None,
        advisory_lock_seconds=round(sum(entry['advisory_lock_wait_seconds'] for entry in locks), 6) if locks else None,
        node_ready=_distribution(node_waits))
    return dict(waits=waits, sample_count=len(rows), completed=len(ended), success_count=len(successful),
                p50_seconds=latency['p50_seconds'], p95_seconds=latency['p95_seconds'],
                terminal_latency=latency, success_latency=_distribution(row['elapsed_seconds'] for row in successful),
                statuses=dict(Counter(row['status'] for row in rows)), model_attempts=attempts, reported_calls=observed,
                deterministic_count=sum(row['usage_status'] == 'not_required' for row in rows),
                usage_coverage=observed / attempts if attempts else None,
                filters={key: sorted(values) for key, values in facets.items()},
                phases=[dict(p, seconds=round(p['seconds'], 3)) for p in sorted(phases.values(), key=lambda x:-x['seconds'])],
                items=rows, scope='latest_200_message_tasks')


def readiness(store):
    from src.leases import worker_status
    try:
        worker = worker_status(store)
    except Exception:
        worker = dict(ready=False)
    checks = {'worker': worker['ready'],
              'frontend': ( __import__('pathlib').Path(__file__).resolve().parents[1] / 'frontend/dist/index.html').is_file()}
    try:
        if store.platform:
            with store.platform.connection() as conn:
                checks['platform_database'] = conn.execute('SELECT max(version) FROM ds_platform.migrations').fetchone()[0] >= 1
        else:
            checks['platform_database'] = True
    except Exception:
        checks['platform_database'] = False
    return dict(status='ready' if all(checks.values()) else 'not_ready', checks=checks)


def deployment_status(store):
    import shutil
    result = readiness(store)
    result.update(metadata_backend='postgresql' if store.platform else 'json',
        implementation_fingerprint=__import__('src.build_info',fromlist=['source_fingerprint']).source_fingerprint(),
        authentication=bool(store.platform),
        worker_topology='postgres_leases_shared_filesystem' if store.settings.worker_mode == 'leased' else 'single_coordinator_local_processes',
        artifacts='shared_workspace_filesystem', queue='transactional_postgresql' if store.platform else 'file_lock_queue',
        tracing=dict(configured=bool(store.settings.otel_endpoint), protocol='OTLP/HTTP',
                     flush_at_task_end=True, prompts_exported=False),
        local_quality_gate='powershell -ExecutionPolicy Bypass -File scripts/ci.ps1',
        deployment='docker compose --env-file .env up -d --build',
        disk_free_gib=round(shutil.disk_usage(store.root).free / 1024**3, 2))
    return result
