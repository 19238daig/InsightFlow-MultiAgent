"""Fresh, source-labeled synthetic RAG comparison with separate lane and answer metrics."""

from collections import defaultdict
from hashlib import md5, sha256
import json
from statistics import mean, median
from time import perf_counter

from scripts.eval_quality import dump, load
from scripts.compare_kb_chunking import ci_by_family
from scripts import eval_kb_chunking as bench
from scripts.eval_kb_parent_child import expand, make_children
from scripts.kb_chunking_score import retrieval_scores, summarize_retrieval
from src.backends import KnowledgeService
from src.config import Settings, get_settings
from src.kb_chunking import Chunking, load_chunking
from src.quality_eval import fraction, percentile
from src.reranker import get_reranker
from src.storage import Store
from src.vector_index import VectorIndex, build_embedder

SPECS = (
    ('calibration','仪器校准','高精度天平','检测实验室',5,9,'报备质控'),
    ('sample','样本留存','年度质控样本','样本管理员',12,18,'登记销毁'),
    ('training','入职培训','长期派驻人员','培训负责人',6,10,'补排培训'),
    ('archive','合同留档','已回签的服务合同','档案管理员',8,11,'通知法务'),
    ('fleet','车队年检','登记运营车辆','车辆主管',15,20,'暂停派车'),
    ('claims','保险理赔','已正式受理的申报','理赔审核员',19,25,'启动复核'),
)

INTAKE = (
    '登记人先核对事项的名称、登记地和适用对象，遇到材料记录与登记系统不一致时，按原编号退补并列明差异。',
    '同一申请分多次上传附件时，以最早的完整材料记录作为受理索引。晚补的扫描件需要保留提交时间和系统回执供追溯。',
    '多人共同处理的申请可以指定一名总联系人。沟通记录以工单登记为准，业务附件与处理过程的单独说明都需要关联原编号。',
    '申请所涉资产、合同或样本存在历史别名时，登记员先查同一对象的现行标识，再核查原始登记字段与本次提交的信息。',
    '材料误分为其他事项时，可以在受理前更正类别。更正操作需要同时保留调整前的类别和调整后承接事项的编号。',
    '跨地区提交的事项如果涉及不同登记地，应按适用的地区工作日历处理。归档负责人记录登记地和经办地，以便追查差异。',
    '案例记录中应写清工单附件、核验状态与可查询的归档目录。需要重开的申请，另记重开原因和首次提交时的登记号。',
    '已失效的表格版本用于核对历史记录。经办人处理当期申请时应使用有效版本，并在核对后登记该版本的日期和正式名称。',
    '丢失附件编号时先向归档人员查询。代办人可以查阅授权范围内的档案，系统保留调阅的工单号和保存位置。',
    '非申请相关的图片、讨论或记录索引应放入单独的归档项。提交页提示参考材料会影响复核时需要的核验范围。',
    '季度抽检从得以复现的登记记录开始。测试工单保留在沙箱环境，业务统计使用正式登记系统里的审核记录。',
    '处理阶段分为信息核验、现场确认和归档。事项延期时，记录哪个阶段暂缓、现有材料存在哪里以及下一步负责人。',
)


def corpus():
    docs,cases={},[]
    for index,(slug,topic,scope,owner,first,second,action) in enumerate(SPECS):
        for position,days in enumerate((first,second),1):
            name=f'{slug}-{position}'
            vintage='2026年春季版' if position==1 else '2026年秋季版'
            fields={'适用对象':(scope,f'适用对象为{scope}'), '办理期限':(f'{days}个工作日',f'办理期限为{days}个工作日'),
                    '监督人':(owner,f'监督人为{owner}'),'超期处置':(action,f'超期处置为{action}')}
            notes=INTAKE[index:]+INTAKE[:index]
            separator='\n' if index%2 else ''
            body=separator.join((fields['适用对象'][1]+'。',*notes[:5],fields['办理期限'][1]+'。',
                                 f'工作日按{topic}登记地公布的工作日历核算。',*notes[5:]))
            content=(f'# {topic} · {vintage}\n\n{body}\n\n'
                     f'## 监督与例外\n{fields["监督人"][1]}。{fields["超期处置"][1]}。'
                     '节假日期间可以提前提交材料，由负责人在下一工作日完成确认。')
            digest=sha256(content.encode()).hexdigest()
            docs[name]=dict(name=name+'.md',body=content,sha256=digest)
            facts={key:dict(key=key,value=value,quote=quote,doc=name,sha256=digest,
                            start=content.index(quote),end=content.index(quote)+len(quote)) for key,(value,quote) in fields.items()}
            scenarios=[('duration','办理需要几个工作日',['办理期限'],'answer'),
                       ('combined','哪些对象适用以及由谁监督',['适用对象','监督人'],'answer'),
                       ('exception','超过办理期限后怎么做',['办理期限','超期处置'],'answer'),
                       ('restricted' if position==2 else 'unknown',
                         '办理需要几个工作日' if position==2 else '津贴是多少钱',
                         ['办理期限' if position==2 else '津贴'],'insufficient')]
            for kind,question,keys,status in scenarios:
                other=f'{slug}-{3-position}'
                cases.append(dict(id=f'{name}-{kind}',family=slug,split='heldout',category=kind,
                                  query=f'按{topic}的{vintage}，{question}？',keys=keys,status=status,
                                  files=[other] if kind=='restricted' else [name,other],
                                  facts=[facts[key] for key in keys] if status=='answer' else []))
    return docs,cases


def rag_profiles(store,sid):
    return {'current':KnowledgeService(store,chunking=load_chunking()),
            'section':KnowledgeService(store,chunking=Chunking(1000,200,'section'))}


def oracle_replay(slot,docs,cases,source):
    """Retest a bounded cohort of answerable failures using their verified spans."""
    case_map={case['id']:case for case in cases}
    failures=[]
    for row in bench.read_rows(slot/'answers.jsonl'):
        name=row['case']
        if not row['score']['correct'] and case_map[name]['facts'] and name not in failures:
            failures.append(name)
    if not failures:
        return None
    rows=[]
    for name in failures[:8]:
        case=case_map[name]
        excerpts=[]
        for fact in case['facts']:
            assert fact['doc'] in case['files']
            document=docs[fact['doc']]
            start,end=fact['start'],fact['end']
            excerpts.append(dict(name=document['name'],file_id=fact['doc'],hash=fact['sha256'],
                                location=f'oracle chars {start+1}-{end}',text=document['body'][start:end],
                                source_start=start,source_end=end))
        rows.append(dict(case=name,lane='scoped',top6=excerpts,milliseconds=0))
    target=slot/'oracle-heldout'
    target.mkdir(exist_ok=True)
    write_rows(target/'retrieval.jsonl',rows)
    result=bench.generation(slot,['oracle-heldout'],cases,source,'heldout','main',[])
    dump(slot/'oracle-summary.json',result)
    return result


def write_rows(path, rows):
    with path.open('w',encoding='utf-8') as file:
        for row in rows:
            file.write(json.dumps(row,ensure_ascii=False,allow_nan=False)+'\n')


def run_rag(run,args):
    slot=run/'rag'
    slot.mkdir(exist_ok=True)
    docs,cases=corpus()
    dataset=dict(docs=docs,cases=cases)
    source=get_settings()
    record=slot/'manifest.json'
    parameters=dict(embedding=args.rag_embedding,embedding_id=source.ollama_embed_model if args.rag_embedding=='ollama' else 'local_ngram',
                    reranker=args.rag_reranker,context_chars=bench.CONTEXT_CAP,top_k=6,
                    data_sha256=sha256(json.dumps(dataset,sort_keys=True).encode()).hexdigest(),
                    current_chunking=load_chunking().signature(),
                    heldout_scope='independent_synthetic_documents_and_templates',
                    lock_mode='document_scoped_keyword',hybrid_mode='bm25_rrf_vector')
    if record.exists() and parameters!=load(record):
        raise ValueError('A RAG run with a different configuration requires a new run ID')
    dump(record,parameters)
    dump(slot/'dataset.json',dataset)
    store=Store(Settings(_env_file=None,workspace=slot/'workspace',platform_enabled=False,worker_mode='single',
                         embedding_backend=args.rag_embedding,kb_background_indexing=False,ollama_url=source.ollama_url,
                         ollama_embed_model=source.ollama_embed_model,reranker_model_path=source.reranker_model_path if args.rag_reranker else '',
                         reranker_dtype=source.reranker_dtype))
    embedder=build_embedder(store.settings)
    if args.rag_embedding=='ollama' and not embedder[0].startswith('ollama:'):
        raise RuntimeError('Requested Ollama embedding backend is unavailable')
    if args.rag_reranker and get_reranker(store.settings) is None:
        raise RuntimeError('Requested configured production reranker is unavailable')
    session=slot/'session.json'
    if not session.exists():
        sid=store.new_session()['session_id']
        for key,document in docs.items():
            path=store.root/'KB'/document['name']
            path.write_bytes(document['body'].encode())
            store.register_file(path,path.name,None,source='kb',file_id=key)
        dump(session,dict(session_id=sid))
    sid=load(session)['session_id']
    if any(store.get_file(key,sid)['hash']!=document['sha256'] for key,document in docs.items()):
        raise ValueError('Frozen RAG source version changed')
    profiles=rag_profiles(store,sid)
    parents,children=make_children(profiles['section'].snippets(sid),250,50)
    if not parents or not children:
        raise ValueError('Independent corpus did not yield parent and child spans')
    measurements=defaultdict(list)
    with VectorIndex(slot/'child-index.sqlite',embedder) as child_index:
        for item in children:
            key=md5(f"{item['file_id']}::{item['location']}".encode()).hexdigest()
            child_index.upsert('children',key,item['text'])
        for case in cases:
            for lane in ('scoped','hybrid') if case['category']!='restricted' else ('scoped',):
                for key,profile in profiles.items():
                    service=KnowledgeService(store,case['files'],chunking=profile.chunking) if lane=='scoped' else profile
                    start=perf_counter()
                    top6=service.semantic_search(sid,case['query'],limit=6)
                    elapsed=(perf_counter()-start)*1000
                    ranked=service.semantic_search(sid,case['query'],limit=10)
                    measurements[key].append(observation(case,lane,top6,ranked,elapsed))
                start=perf_counter()
                scoped=[item for item in children if item['file_id'] in case['files']] if lane=='scoped' else children
                hits={key:max(0.,score) for key,_,score in child_index.search('children',case['query'],k=24)} if lane=='hybrid' else {}
                ranked_children=profiles['section']._rank(sid,case['query'],12,scoped,hits)
                top=expand(ranked_children,parents,10)
                measurements['parent_child'].append(observation(case,lane,top[:6],top,(perf_counter()-start)*1000))
    metrics=[]
    variants={}
    for profile,rows in measurements.items():
        target=slot/(profile+'-heldout')
        target.mkdir(exist_ok=True)
        write_rows(target/'retrieval.jsonl',rows)
        variants[profile]={lane:lane_summary(group) for lane in ('scoped','hybrid') if (group:=[r for r in rows if r['lane']==lane])}
        for lane,entry in variants[profile].items():
            mode='offline_'+lane
            metrics += [dict(group='rag',mode=mode,key=f'{profile}_{k}',unit='ratio',**entry[k])
                        for k in ('complete6','context_complete6')]
            metrics.append(dict(group='rag',mode=mode,key=profile+'_recall6',unit='ratio',value=entry['rank']['6']['recall']))
            metrics.append(dict(group='rag',mode=mode,key=profile+'_p95_ms',unit='ms',value=entry['ranking_p95_ms']))
    answers=oracle=None
    if args.rag_live:
        spent=sum(load(p).get('budget_tokens',0) for p in (run/'agent'/'summary.json',run/'repeat'/'summary.json') if p.is_file())
        cap=args.max_tokens-spent
        if cap>2500:
            from unittest.mock import patch
            with patch.object(bench,'TOKEN_LIMIT',cap):
                answers=bench.generation(slot,[key+'-heldout' for key in measurements],cases,source,'heldout','main',[])
                oracle=oracle_replay(slot,docs,cases,source)
            dump(slot/'answer-summary-heldout.json',answers)
            for variant,row in answers.items():
                profile=variant.removesuffix('-heldout')
                metrics += [dict(group='rag',mode='live',key=f'{profile}_{k}',unit='ratio',value=row[k])
                            for k in ('hallucination','answer_accuracy','citations_precision','citations_coverage','proper_refusal','force_answer')]
    if not answers:
        metrics += [dict(group='rag',mode='live',key=f'{profile}_hallucination',unit='ratio',value=None)
                    for profile in measurements]
    critical=sum(entry['scope_violations'] for group in variants.values() for entry in group.values())
    historical=[name for name in ('kb-20261204-v2','kb-parent-child-20261204')
                if (bench.ROOT/'config'/'benchmarks'/'results'/name/'summary.json').is_file()]
    paired={}
    baseline={(r['case'],r['lane']):r for r in measurements['current'] if r['metrics']}
    for key in ('section','parent_child'):
        paired[key]={lane:ci_by_family([(r['family'],int(r['context_metrics']['6']['complete'])-
                                        int(baseline[r['case'],lane]['context_metrics']['6']['complete']))
                                       for r in measurements[key] if r['lane']==lane and r['metrics']],mean)
                     for lane in ('scoped','hybrid')}
    answer_complete = bool(answers and all(row['valid']==len(cases) for row in answers.values()))
    return dict(status='failed' if critical else 'partial' if args.rag_live and not answer_complete else 'passed',
                cases=len(cases),metrics=metrics,variants=variants,parameters=parameters,
                answer_status='measured' if answer_complete else 'partial' if answers else 'not_run',answers=answers,
                oracle_replay=oracle,paired_context_delta95=paired,historical_runs=historical)


def observation(case,lane,top6,top10,elapsed):
    _,sent=bench.prompt(case,top6)
    return dict(case=case['id'],family=case['family'],category=case['category'],lane=lane,
                top6=top6,top10=top10,milliseconds=elapsed,
                metrics=retrieval_scores(case,top6,ks=(1,3,6))|retrieval_scores(case,top10,ks=(10,)),
                context_metrics=retrieval_scores(case,sent,ks=(6,)),assembled_context_chars=sum(len(r['text']) for r in sent),
                unauthorized=sum(r['file_id'] not in case['files'] for r in top6) if lane=='scoped' else 0)


def lane_summary(rows):
    scored=[r for r in rows if r['metrics']]
    return dict(rank=summarize_retrieval(rows),complete6=fraction(sum(r['metrics']['6']['complete'] for r in scored),len(scored)),
                context_complete6=fraction(sum(r['context_metrics']['6']['complete'] for r in scored),len(scored)),
                scope_violations=sum(r['unauthorized'] for r in rows),ranking_p95_ms=percentile([r['milliseconds'] for r in rows],.95),
                context_median_chars=median(r['assembled_context_chars'] for r in rows))
