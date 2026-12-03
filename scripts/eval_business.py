"""Authenticated, opt-in real Olist acceptance. Calls configured LLMs; never pushes Git.

Run: .venv/Scripts/python.exe scripts/eval_business.py [--only orders,sp-orders]
Use --with-report for real HTML + two follow-up revisions. Oracle SQL is only
sent to the independent read-only DB connection, never included in prompts.
"""
import argparse
import hashlib
import json
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from src.business_evals import LiveClient, pairing_key, publish, replay_digest, score_report, score_scalar
from src.config import get_settings
from src.database.connection import connect,TABLES,VIEWS
from src.database.policy import validate_sql
from src.schemas import utcnow,new_id
from src.storage import Store
from src.build_info import source_fingerprint


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--base',default='http://127.0.0.1:8000')
    parser.add_argument('--only',default='')
    parser.add_argument('--with-report',action='store_true')
    parser.add_argument('--timeout',type=int,default=480)
    parser.add_argument('--dataset-version', default='', help='Immutable Olist snapshot identifier for paired comparisons')
    parser.add_argument('--start-state', choices=['unknown', 'cold', 'warm'], default='unknown',
                        help='Operator-observed state of the worker at the start of this batch')
    args=parser.parse_args()
    settings=get_settings()
    root=settings.root
    suite_path=root/'config/benchmarks/olist-business-v1.json'
    suite=json.loads(suite_path.read_text(encoding='utf8'))
    selected=set(filter(None,args.only.split(',')))
    cases=[c for c in suite['cases'] if not selected or c['id'] in selected]
    if selected-{c['id'] for c in cases}: raise SystemExit('Unknown case IDs')
    report=dict(version=suite['version'],run_id=new_id(),created_at=utcnow(),
        suite_sha256=hashlib.sha256(suite_path.read_bytes()).hexdigest(),
        models=dict(main=settings.main_model,analyst=settings.analyst_model,report=settings.report_model),
        scope='real_readonly_olist_end_to_end',cases=[],total=0,passed=0,
        code_sha256=source_fingerprint())
    roles = ('main', 'analyst', 'report', 'planner', 'retriever', 'sql_analyst', 'verifier')
    report['models'] = {role: getattr(settings, f'{role}_model') for role in roles}
    from urllib.parse import urlsplit
    from src.llm import _fallback_providers
    provider_settings = [(urlsplit(settings.base_url).hostname, report['models'])]
    for provider in _fallback_providers(settings):
        provider_settings.append((urlsplit(provider['base_url']).hostname,
                                  {role:(provider.get('models') or {}).get(role) for role in roles}))
    report['replay'] = dict(provider_sha256=replay_digest(provider_settings),
        temperatures={role:getattr(settings, role+'_temperature') for role in ('main', 'analyst', 'report')},
        thinking_budget=settings.analyst_thinking_budget, channel='workbench', concurrency=1, start_state=args.start_state,
        dataset_version=args.dataset_version.strip(), timeout=args.timeout, mode='live',
        output_limits={role: getattr(settings, f'{role}_max_output_tokens') for role in roles},
        workflow_tokens=settings.workflow_token_budget, max_model_calls=settings.workflow_max_model_calls,
        max_tool_calls=settings.max_tool_calls, fallback_configured=bool(settings.llm_fallbacks))
    folder=root/'.runtime'/'business-evaluations'/report['run_id']
    folder.mkdir(parents=True)
    client=LiveClient(args.base,root)
    client.login()
    worker=client.request('health')['worker']
    if worker.get('warm_executor') and worker.get('implementation_sha256')!=report['code_sha256']:
        raise SystemExit('运行中的Worker与当前实现不一致，请等待热执行器更新或重启后再验收。')
    me=client.request('auth/me')
    from src.platform_db import workspace_context,actor_context
    scope_token=workspace_context.set(me.get('workspace'))
    actor_token=actor_context.set(me.get('user'))
    try:
        # All reference values are independently computed in one read-only snapshot.
        oracle={}
        with connect(settings,'olist') as conn,conn.transaction():
            conn.execute("SELECT set_config('statement_timeout','30000',true)")
            for case in cases+([dict(id='regional-report',sql=suite['report']['sql'])] if args.with_report else []):
                validate_sql(case['sql'],{'olist.'+t for t in TABLES+VIEWS},params_count=0)
                oracle[case['id']]=conn.execute(case['sql']).fetchall()
            report['database_snapshot']=dict(zip(['database','snapshot'],conn.execute('SELECT current_database(),pg_current_snapshot()::text').fetchone()))
        report['replay']['oracle_sha256'] = replay_digest(oracle)
        sid=client.request('sessions',{'title':'真实业务验收 · '+report['created_at'][:19]})['session_id']
        report['session_id']=sid

        def save(case,task,events,latency,expected,failures,*,path='metric',artifact=None):
            pinned = ((task.get('spec') or {}).get('constraints') or {}).get('semantic_release') or {}
            if task.get('acceptance_timeout'):
                failures.append('超过本批次请求时限，已请求取消')
            row=dict(path=path, semantic_sha256=pinned.get('sha256'), artifact_id=(artifact or {}).get('artifact_id'),
                artifact_sha256=(artifact or {}).get('hash'),
                provider_fallbacks=sum(e.get('type')=='model_started' and '.fallback.' in (e.get('call_id') or '') for e in events),
                render_fallbacks=sum(e['type']=='workflow_fast_path_fallback' or
                    (e['type']=='report_validation' and e.get('reason_code')=='default_template_fallback') for e in events), id=case['id'],request=case['request'],task_id=task['task_id'],status=task['status'],
                answer=task.get('final_response'),expected=expected,passed=not failures,failures=failures,
                latency_seconds=latency,telemetry=task.get('telemetry'),
                tool_errors=sum(e['type']=='tool_error' for e in events),
                first_model_chunk_seconds=next((e.get('duration_seconds') for e in events if e['type']=='model_first_chunk'),None))
            report['cases'].append(row)
            report.update(total=len(report['cases']),passed=sum(r['passed'] for r in report['cases']))
            for suffix,data in [('task',task),('events',events)]:
                (folder/(case['id']+'-'+suffix+'.json')).write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf8')
            (folder/'result.json').write_text(json.dumps(report,ensure_ascii=False,indent=2,default=str),encoding='utf8')
            print(json.dumps({k:row[k] for k in ['id','passed','latency_seconds','failures']},ensure_ascii=True),flush=True)

        for case in cases:
            expected=list(oracle[case['id']][0])
            task,events,latency=client.run(sid,{'content':case['request'],'database_source_ids':['olist']},args.timeout,record_timeout=True)
            failures=score_scalar(task,expected)
            if (task.get('result') or {}).get('execution_mode') == 'catalog_metric':
                usage = task.get('telemetry') or {}
                if usage.get('model_calls') != 0 or usage.get('total_tokens') != 0:
                    failures.append('目录指标快查产生模型调用或用量无法核对')
            if case.get('agent_required') and (task.get('result') or {}).get('execution_mode')=='catalog_metric':
                failures.append('附加筛选被错误送入固定口径路径')
            save(case,task,events,latency,expected,failures)
        if args.with_report:
            case=suite['report']
            expected=oracle['regional-report']
            previous=None
            originals={}
            for scenario in [dict(case,id='regional-report'),*case['edits']]:
                payload={'content':scenario['request'],'database_source_ids':['olist'],'expected_outputs':['html']}
                if scenario['id'] != 'regional-report' and previous is None:
                    save(scenario, {'task_id': None, 'status': 'blocked'}, [], None, [], ['前序报告未交付，缺少可引用版本'], path='revision')
                    continue
                if previous: payload['base_report_id']=previous['artifact_id']
                task,events,latency=client.run(sid,payload,args.timeout,record_timeout=True)
                failures=[]
                html=next((a for a in client.artifacts(task) if a['kind']=='report' and a['name'].endswith('.html')),None)
                if task['status']!='succeeded' or html is None:
                    failures.append('HTML报告未成功交付：'+str(task.get('error') or task.get('status')))
                    previous=None
                else:
                    raw=client.download(html)
                    (folder/(scenario['id']+'.html')).write_bytes(raw)
                    failures+=score_report(raw,expected,scenario['top_n'],quality_absent=scenario.get('quality_absent',False))
                    versions = client.request('sessions/'+sid).get('report_versions', [])
                    version = next((v for v in versions if v['task_id'] == task['task_id']
                        and any(a['artifact_id'] == html['artifact_id'] for a in v['artifacts'])), None)
                    if not version:
                        failures.append('已下载的报告未附着在当前对话的本次任务')
                    if previous:
                        if ((version or {}).get('revision_of') or {}).get('report_id') != previous['artifact_id']:
                            failures.append('修订结果未指向请求指定的基础报告')
                        if any(client.download(a)!=content for a,content in originals.values()):
                            failures.append('原报告版本被修改')
                        if any(e['type']=='sql_started' for e in events): failures.append('纯报告修改重复查询数据库')
                    originals[html['artifact_id']]=(html,raw)
                    previous=html
                save(scenario,task,events,latency,[[str(x) for x in r] for r in expected[:scenario['top_n']]],failures,
                    path='report' if scenario['id']=='regional-report' else 'revision', artifact=html)
        if source_fingerprint()!=report['code_sha256']:
            raise RuntimeError('验收期间源代码发生变化；部分结果已保留但不发布为可比成绩。请固定代码后重跑。')
        report['finished_at']=utcnow()
        report['pairing_key'] = pairing_key(report)
        report=json.loads(json.dumps(report,ensure_ascii=False,default=str))
        report['evidence_task_id']=publish(Store(settings),sid,report)
        (folder/'result.json').write_text(json.dumps(report,ensure_ascii=False,indent=2,default=str),encoding='utf8')
        print(json.dumps({'passed':report['passed'],'total':report['total'],'session_id':sid,'evidence':str(folder/'result.json')}),flush=True)
    finally:
        workspace_context.reset(scope_token)
        actor_context.reset(actor_token)
        client.client.close()
    if report['passed']!=report['total']: raise SystemExit(1)


if __name__=='__main__': main()
