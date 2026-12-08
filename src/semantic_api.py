"""Typed semantic queries and workspace governance endpoints."""
from typing import Literal

from fastapi import Query
from pydantic import BaseModel, ConfigDict, Field

from src.schemas import TaskSpec
from src.semantic_catalog import metric_definitions
from src.semantic_governance import SemanticGovernance
from src.semantic_graph import browse_graph, report_impact, task_semantic_evidence
from src.semantic_query import SemanticQuery
from src.storage import StoreError


class SemanticRunRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    query: SemanticQuery
    html_report: bool = False
    report_kind: Literal['ranking', 'monthly_order_trend'] | None = None


class DocumentReference(BaseModel):
    model_config = ConfigDict(extra='forbid')
    metric_id: str = Field(max_length=80)
    file_id: str = Field(max_length=128)
    location: str = Field(max_length=160)


class ReleaseAction(BaseModel):
    model_config = ConfigDict(extra='forbid')
    action: Literal['assign', 'draft', 'approve', 'activate', 'revoke']
    release_id: str | None = Field(None, max_length=128)
    user_id: str | None = Field(None, max_length=128)
    review_role: Literal['business_owner', 'data_steward'] | None = None
    session_id: str | None = Field(None, max_length=128)
    document_references: list[DocumentReference] = Field(default_factory=list, max_length=12)


def register_semantics(app, store, services, prefix):
    @app.get(prefix + '/engineering/semantic/domains')
    def domains():
        scope = workspace_scope(store)
        choices = [('olist','Olist 电商'),('support','售后工单')]
        return {'items': [dict(id=key,name=name) for key,name in choices
                          if (scope is None or key in scope['sources'])
                          and (key != 'support' or store.settings.support_domain_enabled)]}

    @app.get(prefix + '/engineering/semantic/evaluations')
    def evaluations():
        SemanticGovernance(store).require_visible()
        runs = [task for task in store.list_tasks()
                if task.get('kind') == 'semantic_evaluation' and task['status'] == 'succeeded']
        return {'items': [result for task in reversed(runs[-10:])
                if (result := store.read_json(f"state/evaluations/{task['task_id']}.json"))]}

    @app.get(prefix + '/engineering/semantic/releases')
    def releases(domain: str = 'olist'):
        return SemanticGovernance(store, domain).overview()

    @app.post(prefix + '/engineering/semantic/releases')
    def release_action(request: ReleaseAction, domain: str = 'olist'):
        return SemanticGovernance(store, domain).change(**request.model_dump())

    @app.get(prefix + '/engineering/semantic/graph')
    def graph(domain: str = 'olist', focus: str | None = Query(None, max_length=200), depth: int = Query(1, ge=1, le=2),
              release_id: str | None = Query(None, max_length=128)):
        return browse_graph(store, focus, depth=depth, release_id=release_id, domain=domain)

    @app.get(prefix + '/sessions/{session_id}/semantic/impact')
    def impact(session_id: str, domain: str = 'olist', metric_id: str = Query(max_length=80),
               release_id: str | None = Query(None, max_length=128)):
        return report_impact(store, session_id, metric_id, release_id, domain=domain)

    @app.post(prefix + '/sessions/{session_id}/semantic/lineage/rebuild', status_code=202)
    def rebuild(session_id: str, domain: str = 'olist'):
        from src.platform_db import actor_context
        SemanticGovernance(store, domain).require_visible()
        if not (actor_context.get() or {}).get('platform_admin'):
            raise StoreError('重建血缘索引需要平台管理员权限。', 403, 'semantic_reviewer_required')
        with store.lock:
            store.get_session(session_id)
            queued = next((task for task in store.list_tasks() if task['session_id'] == session_id
                           and task.get('kind') == 'semantic_lineage' and task['status'] in {'queued', 'running'}
                           and task['spec']['constraints'].get('lineage_domain', 'olist') == domain), None)
            task = queued or store.create_task(TaskSpec(session_id=session_id, intent='semantic_lineage',
                request='后台重建报告血缘', constraints={'lineage_domain': domain}), kind='semantic_lineage')
        return dict(task_id=task['task_id'], status=task['status'])

    @app.get(prefix + '/tasks/{task_id}/semantic-evidence')
    def semantic_evidence(task_id: str):
        return task_semantic_evidence(store, task_id)

    @app.post(prefix + '/sessions/{session_id}/semantic/query', status_code=202)
    def submit(session_id: str, request: SemanticRunRequest):
        if request.report_kind == 'monthly_order_trend':
            from src.memory_trend import validate_trend
            validate_trend(request, store.settings)
        elif request.html_report and not request.query.comparison and (len(request.query.dimensions) != 1
                or request.query.order_by not in request.query.metric_ids or not request.query.descending
                or request.query.limit > 50):
            raise StoreError('排名报告需选一个维度、按选定指标降序，且最多显示 50 项。', 422, 'semantic_report_scope')
        with store.lock:
            store.get_session(session_id)
            source_id = request.query.source_id
            governance = SemanticGovernance(store,source_id)
            governance.require_visible()
            compiled = governance.compile(request.query, governance.active())
            sources, tables, _ = services.database_selection([source_id], {source_id: compiled['tables']})
            title = '按标准口径' + ('生成排名报告' if request.html_report else '查询') + ' · ' + '、'.join(
                m['name'] for m in compiled['definitions'])
            if request.report_kind == 'monthly_order_trend':
                title = '按购买月统计已交付订单数趋势报告'
            if request.query.comparison:
                title = f"{request.query.start_date:%Y-%m} 各客户州商品成交额同比" + ('报告' if request.html_report else '')
            spec = TaskSpec(session_id=session_id, request=title, intent='semantic_query',
                database_source_ids=sources, database_tables=tables,
                expected_outputs=['html'] if request.html_report else [],
                constraints={'semantic_request': request.model_dump(mode='json')})
            message = store.append_message(session_id, 'user', title, task_id=spec.task_id)
            task = store.create_task(spec, kind='semantic_query', message_id=message['message_id'],
                                     channel='workbench', task_type='report' if spec.expected_outputs else 'metric')
        return dict(task_id=task['task_id'], status=task['status'])


def visible_metrics(store, query='', domain='olist'):
    governance = SemanticGovernance(store, domain)
    scope = workspace_scope(store)
    if scope is not None and domain not in scope['sources']:
        return []
    governance.require_visible()
    return metric_definitions(governance.active(), query)


def workspace_scope(store):
    from src.platform_db import workspace_context
    return (workspace_context.get() or {'sources': []}) if store.platform else None
