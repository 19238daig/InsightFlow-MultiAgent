"""Budgeted three/five/seven-role live comparison on synthetic business cases.

No original data/credentials are sent to the model. SQL uses a private native
cluster, outputs remain in .runtime. --live is required for model requests.
"""
import argparse
from contextlib import nullcontext
import hashlib
import json
from pathlib import Path
import random
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.acceptance_suite import business_cases
from src.config import get_settings, Settings
from src.schemas import TaskSpec, MessageRequest, new_id, utcnow
from src.storage import Store
from src.workflows.budget import WorkflowBudget
from src.build_info import source_fingerprint


def prepare(store, case, sid):
    from src.data import DataService
    files = []
    if 'values' in case:
        import csv
        path = store.root/'KB'/'sales.csv'
        with path.open('w',encoding='utf-8',newline='') as stream:
            writer=csv.writer(stream);writer.writerow(['amount']);writer.writerows([[v] for v in case['values']])
        fid = store.register_file(path,path.name,None,source='kb')['file_id']
        profiles = [p.model_dump() for p in DataService(store).profiles(fid,sid)]
        store.update_file_metadata(fid,sid,profiles=profiles,profile=profiles[0],profile_status='ready')
        files=[fid]
    if case.get('fact'):
        path=store.root/'KB'/'rules.md'
        path.write_text(case['fact'],encoding='utf-8')
        store.register_file(path,path.name,None,source='kb')
        from src.knowledge_index import KnowledgeIndex
        KnowledgeIndex(store).refresh(sid)
    return files


def score(store, task, result, case, expected):
    failures=[]
    if case['category']=='clarification':
        return [] if result['status']=='waiting_user' and result.get('final_response') else ['未按预期请求澄清']
    if result['status']!='completed':
        failures.append('任务状态：'+result['status'])
    metrics={}
    for aid in result.get('analysis_ids',[]):
        metrics.update(store.get_analysis(aid,task.session_id).metrics)
    if case['category']=='sql':
        values=[v for k,v in metrics.items() if k not in {'source_rows','result_rows'}]
        if not any(v is not None and abs(float(v)-float(expected))<=.005 for v in values):
            failures.append('与独立SQL真值不符')
    else:
        for key,value in case.get('metrics',{}).items():
            aliases={'amount_sum':['total_amount','amount_total','sum_amount'],
                'amount_std':['amount_sample_std_ddof1','sample_std','std_sample'],
                'amount_mean':['mean_amount','amount_avg']}
            actual=next((metrics[name] for name in [key,*aliases.get(key,[])] if name in metrics),None)
            if actual is None or abs(float(actual)-float(value))>max(1e-8,abs(float(value))*1e-8):
                failures.append('指标不符：'+key)
    if case.get('expect_text') and case['expect_text'] not in result.get('final_response',''):
        failures.append('回答缺少业务知识口径')
    if case['category']=='report':
        reports=result.get('report_ids',[])
        if not reports:
            failures.append('未交付报告')
        else:
            raw=store.resolve_artifact(reports[0]).read_text(encoding='utf-8')
            if case['title'] not in raw:
                failures.append('报告标题不符')
    return failures


def run_case(store, case, global_budget, variant, oracle, timeout):
    from src.agents import run_task
    from src.telemetry import summarize_task
    sid=store.new_session('Synthetic acceptance '+case['id'])['session_id']
    files=prepare(store,case,sid)
    expected=case.get('metrics')
    if case['category']=='sql':
        import psycopg
        with psycopg.connect(**oracle) as conn:
            expected=conn.execute(case['sql']).fetchone()[0]
    task=TaskSpec(session_id=sid,request=case['request'],file_ids=files,
        database_source_ids=['olist'] if case['category']=='sql' else [],
        expected_outputs=['html'] if case['category']=='report' else [],
        constraints={'force_workflow':case['category']!='clarification'})
    store.create_task(task)
    started=time.monotonic()
    local=WorkflowBudget(16,250000,128,parent=global_budget)
    def event(kind,message='',**kw):
        return store.add_event(task.task_id,kind,message,**kw)
    store.update_task(task.task_id,status='running',started_at=utcnow())
    try:
        result=run_task(task,store,event,lambda:time.monotonic()-started>timeout,budget=local)
    except Exception as exc:
        from src.secrets_text import redact_text
        result={'status':'failed','final_response':redact_text(exc,store.settings),'analysis_ids':[],'report_ids':[]}
    failures=score(store,task,result,case,expected)
    store.update_task(task.task_id,status='succeeded' if result['status']=='completed' else result['status'] if result['status']=='waiting_user' else 'failed',
        result=result,final_response=result.get('final_response'),finished_at=utcnow())
    if case.get('followup') and not failures:
        from src.services import Services
        report_id=result['report_ids'][0]
        old_hash=store.get_artifact(report_id).hash
        follow=Services(store).submit(sid,MessageRequest(content=case['followup'],file_ids=files,
            expected_outputs=['html'],base_report_id=report_id))
        follow_spec=TaskSpec.model_validate(follow['spec'])
        store.update_task(follow_spec.task_id,status='running',started_at=utcnow())
        try:
            follow_result=run_task(follow_spec,store,
                lambda k,message='',**kw:store.add_event(follow_spec.task_id,k,message,**kw),
                lambda:time.monotonic()-started>timeout*2,
                budget=WorkflowBudget(8,160000,64,parent=global_budget))
        except Exception:
            follow_result={'status':'failed','analysis_ids':[],'report_ids':[]}
        store.update_task(follow_spec.task_id,status='succeeded' if follow_result['status']=='completed' else 'failed',
            result=follow_result,finished_at=utcnow())
        if follow_result['status']!='completed' or not follow_result.get('report_ids'):
            failures.append('报告连续修订失败')
        else:
            raw=store.resolve_artifact(follow_result['report_ids'][0]).read_text(encoding='utf-8')
            if '修订后的经营分析' not in raw or store.get_artifact(report_id).hash!=old_hash:
                failures.append('修订内容或原版保留失败')
    return dict(case_id=case['id'],family=case['family'],category=case['category'],split=case['split'],
        variant=variant,passed=not failures,failures=failures,task_id=task.task_id,
        latency_seconds=round(time.monotonic()-started,3),budget=local.snapshot(),
        telemetry=summarize_task(store.get_task(task.task_id),store.list_events(task.task_id),settings=store.settings))


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--live',action='store_true')
    parser.add_argument('--export-cases',type=Path)
    parser.add_argument('--only',default='metric-positive-sum,sql-gmv-1,file-positive-dispersion,rag-0,report-0,clarify-0')
    parser.add_argument('--variants',default='legacy,five,seven')
    parser.add_argument('--repetitions',type=int,default=1)
    parser.add_argument('--max-total-tokens',type=int,default=2000000)
    parser.add_argument('--initial-used-tokens',type=int,default=0)
    parser.add_argument('--timeout',type=int,default=300)
    args=parser.parse_args()
    cases=business_cases()
    if args.export_cases:
        args.export_cases.write_text(json.dumps({'version':'business-v2','scope':'synthetic','cases':cases},ensure_ascii=False,indent=2),encoding='utf-8')
    if not args.live:
        print('Exported/validated 100 synthetic cases; no model calls. Add --live explicitly to evaluate.')
        return
    variants=args.variants.split(',')
    if not set(variants)<={'legacy','five','seven'} or not 1<=args.repetitions<=3 or not 0<=args.initial_used_tokens<args.max_total_tokens:
        parser.error('Invalid variants, repetitions or shared budget')
    selected=set(args.only.split(',')) if args.only else {c['id'] for c in cases}
    cases=[c for c in cases if c['id'] in selected]
    if not cases: parser.error('No matching cases')
    root=ROOT/'.runtime'/'full-evaluations'/new_id()
    root.mkdir(parents=True)
    source=get_settings()
    global_budget=WorkflowBudget(10000,args.max_total_tokens,100000)
    global_budget.tokens=args.initial_used_tokens
    def persist_budget(snapshot):
        temporary=root/'budget.tmp'
        temporary.write_text(json.dumps(snapshot,indent=2),encoding='utf-8')
        temporary.replace(root/'budget.json')
    global_budget.on_change=persist_budget
    persist_budget(global_budget.snapshot())
    manifest=dict(run_id=root.name,started_at=utcnow(),implementation_fingerprint=source_fingerprint(),
        scoring_version='business-v2-explicit-metric-aliases',
        case_set_sha256=hashlib.sha256(json.dumps(cases,sort_keys=True,ensure_ascii=False).encode()).hexdigest(),
        models={p:getattr(source,p+'_model') for p in ['main','analyst','report']},
        specialist_models={p:getattr(source,p+'_model') for p in ['planner','retriever','sql_analyst','verifier']},
        model_options=dict(main_max_output_tokens=4096,analyst_max_output_tokens=8192,report_max_output_tokens=8192,
            main_temperature=source.main_temperature,analyst_temperature=source.analyst_temperature,
            report_temperature=source.report_temperature,analyst_enable_thinking=False,
            main_enable_thinking=source.main_enable_thinking,report_enable_thinking=source.report_enable_thinking),
        scope='live_synthetic_business',case_ids=[c['id'] for c in cases],variants=variants,
        total_token_cap=args.max_total_tokens,initial_used_tokens=args.initial_used_tokens,
        repetitions=args.repetitions,all_cases=100,prices='provider_overrides_or_unknown')
    (root/'manifest.json').write_text(json.dumps(manifest,indent=2),encoding='utf-8')
    from src.eval_database import synthetic_postgres
    database=synthetic_postgres(root/'postgres') if any(c['category']=='sql' for c in cases) else nullcontext(({'db_enabled':False},None))
    rows=[]
    with database as (db_config,oracle):
        jobs=[(r,c,v) for r in range(args.repetitions) for c in cases for v in variants]
        random.Random(20261114).shuffle(jobs)
        for r,case,variant in jobs:
            if (root/'STOP').exists():
                break
            if global_budget.tokens+30000>=global_budget.max_tokens:
                break
            workspace=root/f'{r}-{case["id"]}-{variant}'
            values=source.model_dump()
            values.update(workspace=workspace,platform_enabled=False,**db_config,
                workflow_v2_enabled=variant!='legacy',workflow_role_profile='five' if variant=='five' else 'seven',
                workflow_checkpoint_backend='sqlite',embedding_backend='local',kb_background_indexing=False,
                model_streaming_enabled=False,main_max_output_tokens=4096,analyst_max_output_tokens=8192,
                report_max_output_tokens=8192,analyst_enable_thinking=False,workflow_timeout_seconds=args.timeout)
            store=Store(Settings(**values,_env_file=None))
            row=run_case(store,case,global_budget,variant,oracle,args.timeout)
            row['repetition']=r
            rows.append(row)
            with (root/'results.jsonl').open('a',encoding='utf-8') as stream:
                stream.write(json.dumps(row,ensure_ascii=False)+'\n')
            (root/'budget.json').write_text(json.dumps(global_budget.snapshot(),indent=2),encoding='utf-8')
            print(f'{variant}/{case["id"]}/{r}: {"PASS" if row["passed"] else "FAIL"}; total_tokens={global_budget.tokens}',flush=True)
    summary=dict(executed=len(rows),requested=len(jobs),passed=sum(x['passed'] for x in rows),
        implementation_fingerprint_end=source_fingerprint(),
        source_unchanged=manifest['implementation_fingerprint']==source_fingerprint(),
        budget=global_budget.snapshot(),not_run=len(jobs)-len(rows))
    (root/'summary.json').write_text(json.dumps(summary,indent=2),encoding='utf-8')
    print(json.dumps(summary,indent=2)); print('Evidence directory:',root)


if __name__=='__main__':
    main()
