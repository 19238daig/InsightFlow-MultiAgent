"""Stage and publish reproducible Agent and RAG quality evaluations."""

import argparse
from collections import defaultdict
from contextlib import nullcontext
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
from uuid import uuid4

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from scripts.eval_full import comparison_jobs
from scripts.quality_worker import run_workers
from src.acceptance_suite import business_cases,regional_workflow_case
from src.build_info import source_fingerprint
from src.config import get_settings
from src.quality_eval import QUALITY_SCOPE, SCORING_VERSION, QualityReport, fraction, summarize_agent
from src.schemas import utcnow
from src.storage import identifier

STAGES=('scoring','agent','reliability','rag','publication')
FAULTS=(
    ('provider_timeout','tests/test_llm_fallback.py::test_fallback_switches_on_transient_error'),
    ('worker_death','tests/test_leased_workers.py::test_two_real_worker_processes_recover_a_killed_owner_and_fence_orphan'),
    ('cancellation','tests/test_api.py::test_idempotency_cancel_retry_and_history'),
    ('feishu_timeout','tests/test_feishu.py::test_delivery_timeout_uses_same_uuid_without_recomputing'),
    ('feishu_acl','tests/test_feishu.py::test_scalar_duplicate_restart_private_acl_and_group'),
    ('report_delivery','tests/test_portfolio_demo.py::test_olist_report_revision_and_attachment_delivery'),
)


def load(path):
    return json.loads(path.read_text(encoding='utf-8'))


def dump(path,value):
    temp=path.with_suffix(path.suffix+'.tmp')
    temp.write_text(json.dumps(value,indent=2,ensure_ascii=False,allow_nan=False)+'\n',encoding='utf-8')
    temp.replace(path)


def run_tests(run, stage, targets):
    from scripts.verify_portfolio import score_cases,test_results
    from src.eval_database import synthetic_postgres
    checks_root=run/'checks'/(stage+'-'+uuid4().hex[:8])
    checks_root.mkdir(parents=True)
    # Explicitly isolated and offline even when the application environment is configured.
    env=dict(os.environ, API_KEY='', OPENAI_API_KEY='', DASHSCOPE_API_KEY='',
             BASE_URL='http://127.0.0.1:1/v1', LLM_FALLBACKS='', OTEL_ENDPOINT='',
             OTEL_EXPORTER_OTLP_ENDPOINT='', EMBEDDING_BACKEND='local',
             AUTO_SOURCE_ROUTER_MODEL_ENABLED='false', WORKER_MODE='single', PYTHONUTF8='1',DS_TEST_POSTGRES='0',
             DB_ENABLED='false',PLATFORM_ENABLED='false',FEISHU_ENABLED='false',FEISHU_APP_SECRET='',
             PLATFORM_DB_HOST='127.0.0.1',PLATFORM_DB_PORT='0',PLATFORM_DB_NAME='',PLATFORM_DB_USER='',PLATFORM_DB_PASSWORD='')
    needs_admin={'feishu_timeout','feishu_acl'}
    groups={'fixtures':[row for row in targets if row[0] not in needs_admin],
            'platform_fixtures':[row for row in targets if row[0] in needs_admin]}
    outcomes=[]
    parsed=defaultdict(list)
    for name,group in groups.items():
        if not group:
            continue
        junit=checks_root/(name+'.xml')
        cmd=[sys.executable,'-B','-m','pytest','-q','-p','no:cacheprovider','--tb=short','-o','junit_family=legacy',
             '--basetemp',str(checks_root/name),'--junitxml',str(junit),*[test for _,test in group]]
        database=synthetic_postgres(checks_root/'database') if name=='platform_fixtures' else nullcontext(({},None))
        group_env=env.copy()
        with database as (_,admin), junit.with_suffix('.log').open('wb') as stream:
            if admin:
                group_env.update(DS_TEST_POSTGRES='1',DB_HOST=admin['host'],DB_PORT=str(admin['port']),
                                 DB_NAME=admin['dbname'],DB_ADMIN_USER=admin['user'],DB_ADMIN_PASSWORD='isolated-trust',
                                 PLATFORM_DB_HOST=admin['host'],PLATFORM_DB_PORT=str(admin['port']))
            outcomes.append(subprocess.run(cmd,cwd=ROOT,env=group_env,stdout=stream,stderr=subprocess.STDOUT,check=False).returncode)
        for key,results in test_results(junit).items():
            parsed[key].extend(results)
    checks=[dict(id=name,test=test,group=stage,mode='isolated') for name,test in targets]
    recorded=score_cases(checks,parsed)
    return dict(status='passed' if all(row['status']=='passed' for row in recorded) and not any(outcomes) else 'failed',
                returncode=next((code for code in outcomes if code),0),checks=recorded,evidence=str(checks_root.relative_to(run)))


def scoring(run):
    checks=(('policy-score','tests/test_quality_eval.py::test_policy_contract_rejects_contains_only_and_negation'),
            ('period-score','tests/test_quality_eval.py::test_report_period_facts_reject_value_swap_missing_unit_and_wrong_direction'),
            ('metric-denominators','tests/test_quality_eval.py::test_summary_exposes_missing_usage_and_repeat_denominators'),
            ('context-trace','tests/test_quality_eval.py::test_trace_measures_only_spans_present_in_the_model_request'),
            ('stale-evidence','tests/test_kb_chunking_benchmark.py::test_refuses_negated_or_stale_policy_evidence'))
    return run_tests(run,'scoring',checks)


def select_cases(cases, limit):
    index={c['id']:c for c in cases}
    curated=load(ROOT/'config/benchmarks/portfolio-v1.json')['live_cases']
    selected=[index[ident] for ident in curated if ident in index][:limit]
    selected_ids={c['id'] for c in selected}
    groups=defaultdict(list)
    for c in cases:
        if c['id'] not in selected_ids:
            groups[c['category']].append(c)
    while len(selected)<limit and any(groups.values()):
        for group in groups.values():
            if group and len(selected)<limit:
                selected.append(group.pop(0))
    return selected


def worker_stage(run,stage,cases,args):
    slot=run/stage
    slot.mkdir(exist_ok=True)
    repeat=3 if stage=='repeat' else 1
    mode='live' if args.live else 'offline_worker_stub'
    variants=args.variants.split(',')
    jobs=comparison_jobs(cases,variants,repeat,paired=True)
    source=get_settings() if args.live else None
    manifest=dict(implementation=source_fingerprint(), scoring=SCORING_VERSION,
                  started_at=utcnow(),mode=mode,timeout=args.timeout, token_limit=args.max_tokens,
                  harness_hashes={name:sha256((ROOT/'scripts'/name).read_bytes()).hexdigest()
                                  for name in ('quality_worker.py','eval_full.py','product_comparison.py')},
                  model_ids={role:getattr(source,role+'_model') for role in ('main','analyst','report')} if source else {},
                  jobs=[dict(repetition=r,case_id=case['id'],variant=v,category=case['category'],split=case['split'])
                        for r,case,v in jobs])
    meta=slot/'manifest.json'
    if meta.exists():
        old=load(meta)
        for key in manifest.keys()-{'started_at'}:
            if old[key]!=manifest[key]:
                raise ValueError(f'Existing {stage} run differs at {key}; use a new run ID')
    else:
        dump(meta,manifest)
    rows_path=slot/'attempts.jsonl'
    rows=[json.loads(line) for line in rows_path.read_text(encoding='utf-8').splitlines()] if rows_path.exists() else []
    def save(row):
        with rows_path.open('a',encoding='utf-8') as stream:
            stream.write(json.dumps(row,ensure_ascii=False,allow_nan=False)+'\n')
        rows.append(row)
        print(f"{stage} {len(rows)}/{len(jobs)} {row['attempt_id']} {'PASS' if row['passed'] else 'FAIL'}",flush=True)
    prior=run/'agent'/'attempts.jsonl'
    spent_prior=(sum(json.loads(line).get('budget_tokens_delta',0) for line in prior.read_text(encoding='utf-8').splitlines())
                 if args.live and stage=='repeat' and prior.exists() else 0)
    stop=run_workers(slot,jobs,mode,source,max(1,args.max_tokens-spent_prior),args.timeout,save,rows)
    result=summarize_agent(rows,len(jobs))
    used={row['attempt_id'] for row in rows}
    result.update(mode=mode,status='partial' if len(rows)!=len(jobs) else 'passed' if result['passed']==len(rows) else 'failed',
                  stop_reason=stop, missing=[j for j in manifest['jobs'] if f"{j['repetition']}:{j['case_id']}:{j['variant']}" not in used],
                  budget_tokens=sum(r['budget_tokens_delta'] for r in rows),
                  groups={v:summarize_agent([r for r in rows if r['variant']==v],len(cases)*repeat) for v in variants})
    dump(slot/'summary.json',result)
    return result


def reliability(run,cases,args):
    file=run/'faults.json'
    fault=load(file) if file.is_file() else run_tests(run,'faults',FAULTS)
    counts={row['id']:row['status'] for row in fault['checks']}
    injection=('provider_timeout','worker_death','cancellation','feishu_timeout')
    attempted=[counts[k] for k in injection if counts[k] in {'passed','failure','error'}]
    fault['recovery']=fraction(attempted.count('passed'),len(attempted))
    fault['passed_contracts']=fraction(sum(v=='passed' for v in counts.values()),len(FAULTS))
    repeat=worker_stage(run,'repeat',select_cases(cases,args.repeat_cases),args)
    return dict(status='passed' if fault['status']=='passed' and repeat['status']=='passed' else 'partial'
                if repeat['status']=='partial' else 'failed', fault=fault,repeat=repeat)


def metrics_for(stages):
    def ratio(group, mode, key, entry):
        return dict(group=group,mode=mode,key=key,unit='ratio',**entry)
    metrics=[]
    if agent:=stages.get('agent'):
        mode=agent['mode']
        metrics += [ratio('agent',mode,'agent_'+key,agent[key]) for key in ('success','coverage','multi_turn','clarification','usage_coverage')]
        metrics += [dict(group='agent',mode=mode,key='agent_'+key,unit='seconds',value=agent['latency_seconds']['all'][key]) for key in ('p50','p95')]
        metrics.append(dict(group='agent',mode=mode,key='tokens_per_success',unit='tokens',value=agent['tokens_per_success']))
        metrics.append(dict(group='agent',mode=mode,key='dollars_per_success',unit='usd',value=agent['cost_usd_per_success']))
        if len(agent.get('groups',{}))>1:
            for variant,summary in agent['groups'].items():
                metrics.append(ratio('agent',mode,variant+'_success',summary['success']))
                metrics.append(dict(group='agent',mode=mode,key=variant+'_p95',unit='seconds',
                                    value=summary['latency_seconds']['all']['p95']))
    if rel:=stages.get('reliability'):
        metrics += [ratio('reliability',rel['repeat']['mode'],'pass3',rel['repeat']['pass3']),
                    ratio('reliability','fault_test','fault_recovery',rel['fault']['recovery']),
                    ratio('reliability','fault_test','fault_contracts',rel['fault']['passed_contracts'])]
        checks={row['id']:row for row in rel['fault']['checks']}
        for case,key in (('feishu_acl','scope_violation_rate'),('feishu_timeout','duplicate_delivery_rate')):
            observed=checks.get(case,{}).get('status')=='passed'
            metrics.append(ratio('reliability','fault_test',key,fraction(0,int(observed))))
    if rag:=stages.get('rag'):
        metrics += rag.get('metrics',[])
    return metrics


def publish(run,manifest):
    summaries={stage:load(run/f'{stage}.json') for stage in STAGES[:-1] if (run/f'{stage}.json').is_file()}
    stages={stage:summaries.get(stage,{}).get('status','not_run') for stage in STAGES[:-1]}
    initial=manifest['initial_fingerprint']
    publication_status='passed' if initial==source_fingerprint() else 'partial'
    report=QualityReport(version='quality-report-v1',scope=QUALITY_SCOPE,run_id=run.name,started_at=manifest['started_at'],
                         implementation_fingerprint=initial,dataset_fingerprint=manifest['dataset_sha256'],
                         stages=stages | {'publication':publication_status},metrics=metrics_for(summaries)).model_dump(mode='json')
    out=ROOT/'config'/'benchmarks'/'results'/('quality-'+run.name)
    out.mkdir(parents=True,exist_ok=True)
    dump(out/'summary.json',report)
    lines=['# Agent 与 RAG 质量评测','',f"运行 `{run.name}`。仅使用合成题，逐题数据保存在本地运行目录。",'',
           '| 阶段 | 状态 |','| --- | --- |',*[f'| {stage} | {status} |' for stage,status in report['stages'].items()],'',
           '| 指标 | 运行口径 | 数值 | 分子 / 分母 |','| --- | --- | ---: | ---: |']
    for m in report['metrics']:
        value=('N/A' if m['value'] is None else f"{m['value']:.2%}" if m['unit']=='ratio' else f"{m['value']:.2f} {m['unit']}")
        count='—' if m['denominator'] is None else f"{m['numerator']} / {m['denominator']}"
        lines.append(f"| {m['key']} | {m['mode']} | {value} | {count} |")
    lines+=['','替身和历史基准单列。真实渠道或供应商未运行的证据保留为缺测。','']
    (out/'report.md').write_text('\n'.join(lines),encoding='utf-8')
    dump(run/'publication.json',dict(status=publication_status,output=str(out),metric_count=len(report['metrics'])))
    return out


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--run-id',required=True)
    p.add_argument('--stage',choices=(*STAGES,'faults','all'),default='all')
    p.add_argument('--cases',type=int,default=60)
    p.add_argument('--repeat-cases',type=int,default=24)
    p.add_argument('--variants',default='legacy')
    p.add_argument('--timeout',type=int,default=120)
    p.add_argument('--live',action='store_true',help='Run synthetic Agent cases via the configured provider')
    p.add_argument('--max-tokens',type=int,default=None)
    p.add_argument('--rag-embedding',choices=('local','ollama'),default='local')
    p.add_argument('--rag-reranker',action='store_true')
    p.add_argument('--rag-live',action='store_true')
    args=p.parse_args()
    variants=args.variants.split(',')
    if (len(set(variants))!=len(variants) or not set(variants)<={'legacy','five','seven'} or not 1<=args.cases<=200
            or not 1<=args.repeat_cases<=60 or args.timeout<=0 or (args.live or args.rag_live) and not args.max_tokens):
        p.error('Invalid cases, variants, timeout or missing explicit live token budget')
    args.max_tokens=args.max_tokens or 80_000
    run=ROOT/'.runtime'/'quality-eval'/identifier(args.run_id)
    run.mkdir(parents=True,exist_ok=True)
    cases=[*business_cases(),regional_workflow_case()]
    ordered=json.dumps(cases,ensure_ascii=False,sort_keys=True).encode()
    manifest=dict(run_id=run.name,started_at=utcnow(),scope=QUALITY_SCOPE,dataset_sha256=sha256(ordered).hexdigest(),
                  initial_fingerprint=source_fingerprint(),scoring_version=SCORING_VERSION)
    location=run/'manifest.json'
    if location.exists():
        manifest=load(location)
        if manifest['dataset_sha256']!=sha256(ordered).hexdigest():
            raise ValueError('Existing run uses another suite revision')
    else:
        dump(location,manifest)
        dump(run/'cases.json',cases)
    order=STAGES if args.stage=='all' else (args.stage,)
    for stage in order:
        if stage=='publication':
            print(f'Report {publish(run,manifest)}',flush=True)
            continue
        if stage=='scoring':
            result=scoring(run)
        elif stage=='agent':
            result=worker_stage(run,'agent',select_cases(cases,args.cases),args)
        elif stage=='reliability':
            result=reliability(run,cases,args)
        elif stage=='faults':
            result=run_tests(run,'faults',FAULTS)
        else:
            from scripts.quality_rag import run_rag
            result=run_rag(run,args)
        dump(run/f'{stage}.json',result)
        print(f'{stage}: {result["status"]}',flush=True)
        if args.stage=='all' and stage=='scoring' and result['status']!='passed':
            return 1
    return 0


if __name__=='__main__':
    sys.exit(main())
