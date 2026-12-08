"""Worker evaluation workloads with explicit offline and live execution modes."""

from contextlib import nullcontext
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, ChatResult

from scripts.product_comparison import product_case
from src.config import Settings
from src.eval_database import synthetic_postgres
from src.quality_trace import capture_retrieval
from src.storage import Store
from src.workflows.budget import WorkflowBudget


class ScriptedToolSelection(BaseChatModel):
    calls: list[dict | list[dict]]
    answer: str = '已完成工具调用。'

    @property
    def _llm_type(self):
        return 'quality-offline-stub'

    def bind_tools(self, tools, **kwargs):
        return self

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        prior=sum(isinstance(message,ToolMessage) for message in messages)
        if prior<len(self.calls):
            chosen=self.calls[prior]
            response=AIMessage(content='',tool_calls=chosen if isinstance(chosen,list) else [chosen])
        else:
            response=AIMessage(content=self.answer)
        response.usage_metadata=dict(input_tokens=0,output_tokens=0,total_tokens=0)
        return ChatResult(generations=[ChatGeneration(message=response)])


def tool_call(name, **kwargs):
    return dict(id=uuid4().hex,name=name,args=kwargs)


def scripted_factory(case, task, store, variant):
    category=case['category']
    columns=case.get('metrics') or {}
    calls={}
    if category=='clarification':
        question='请确认'+'和'.join(group[0] for group in case['required_concepts'])+'。'
        calls['main']=[tool_call('ask_user',question=question)]
    elif category in {'metric','file','rag'} and columns:
        file_id=next((fid for fid in task.file_ids if store.get_file(fid,task.session_id)['name']=='sales.csv'),None)
        if file_id:
            entries=[dict(file_id=file_id,column='amount',aggregation=key.removeprefix('amount_'),decimals=8) for key in columns]
            if case['id'].endswith('-filtered'):
                entries[0]['filters']=[{'column':'amount','op':'gt','value':2}]
            if category=='rag' and variant=='legacy':
                calls['main']=[tool_call('task',subagent_type='analyst',description='计算金额')]
                calls['analyst']=[tool_call('answer_metric',**entries[0])]
            else:
                batch=[tool_call('query_metric',**entry) for entry in entries]
                calls['main']=[batch[0] if len(batch)==1 else batch]
            if category=='rag':
                calls['main'].insert(0,tool_call('search_kb',query='业务规则 对账周期'))
    return lambda _settings,role: ScriptedToolSelection(calls=calls.get(role,[]))


def run_workers(root: Path, jobs, mode, source, budget_limit, timeout, save, existing, *,
                force_workflow=False, per_task_tokens=80000, per_task_calls=16):
    from src import agents

    spent=sum(row.get('budget_tokens_delta',0) for row in existing)
    budget=WorkflowBudget(10000,budget_limit,100000)
    budget.tokens=spent
    remaining=[(attempt,case,variant) for attempt,case,variant in jobs
               if (attempt,case['id'],variant) not in {(r['repetition'],r['case_id'],r['variant']) for r in existing}]
    if not remaining:
        return None
    live=mode=='live'
    original=agents.run_task
    database=synthetic_postgres(root/f'postgres-{uuid4().hex[:10]}') if any(c.get('sql') for _,c,_ in remaining) else nullcontext(({},None))
    with database as (db_config,oracle):
        for attempt,case,variant in remaining:
            if (root/'STOP').exists():
                return 'operator_stop'
            if live and budget.tokens+30_000>=budget_limit:
                return 'token_budget'
            values = ({key:value for key,value in source.model_dump().items()
                       if key.startswith(('main_','analyst_','report_','planner_','retriever_','sql_analyst_','verifier_'))
                       or key in {'base_url','pricing_overrides','model_timeout_seconds','prompt_version'}} if live else {})
            values.update(workspace=root/f'{attempt}-{case["id"]}-{variant}-{uuid4().hex[:8]}',
                          api_key=source.api_key if live else 'offline-stub',
                          platform_enabled=False,db_enabled=False,worker_mode='single',embedding_backend='local',
                          kb_background_indexing=False,workflow_v2_enabled=variant!='legacy',
                          workflow_role_profile=('five' if variant=='five' else 'seven'),
                          workflow_checkpoint_backend='sqlite',auto_source_router_model_enabled=False,
                          auto_source_workspaces='',model_streaming_enabled=False,otel_endpoint='',
                          llm_fallbacks='',workflow_timeout_seconds=timeout,db_admin_password='',
                          db_restricted_password='',platform_db_password='', sandbox_shared_volume='')
            values.update(db_config)
            if not live:
                values.update(main_max_output_tokens=512,analyst_max_output_tokens=512,report_max_output_tokens=512)

            def simulated(task, store, event, cancel_check, *, budget=None):
                return original(task,store,event,cancel_check,budget=budget,
                                model_factory=scripted_factory(case,task,store,variant))

            store=Store(Settings(**values,_env_file=None))
            before=budget.tokens
            with capture_retrieval() as trace, (nullcontext() if live else patch.object(agents,'run_task',simulated)):
                try:
                    row=product_case(store,case,budget,variant,oracle,timeout,force_workflow=force_workflow,
                             per_task_tokens=per_task_tokens, per_task_calls=per_task_calls)
                    codes=['business_assertion_failed'] if not row['passed'] else []
                except Exception as exc:
                    from src.secrets_text import redact_text
                    (store.root/'case-error.txt').write_text(redact_text(str(exc),store.settings),encoding='utf-8')
                    row=dict(case_id=case['id'],family=case['family'],category=case['category'],
                             variant=variant,passed=False,latency_seconds=None,phases=[],failures=[type(exc).__name__])
                    codes=[type(exc).__name__]
            save(row | dict(repetition=attempt,mode=mode,attempt_id=f'{attempt}:{case["id"]}:{variant}',
                            budget_tokens_delta=budget.tokens-before, failure_codes=codes,
                            workspace=store.root.name, retrieval_trace=trace))
    return None
