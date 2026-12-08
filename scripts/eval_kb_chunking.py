"""Run the versioned synthetic KB chunking benchmark in an isolated workspace."""

import argparse
from collections import Counter
from dataclasses import asdict
from datetime import datetime, timezone
from functools import partial
from hashlib import md5, sha256
import json
from pathlib import Path
from statistics import median
import subprocess
import sys
from time import perf_counter
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from bs4 import BeautifulSoup
from kb_chunking_cases import corpus
from kb_chunking_score import answer_scores, retrieval_scores, summarize_answers, summarize_retrieval
from src.backends import KnowledgeService
from src.config import Settings, get_settings
from src.kb_chunking import Chunking
from src.storage import Store
from src.vector_index import VectorIndex

BASELINE = 'current-800-240'
PRODUCTION_K = 6
TOKEN_LIMIT = 500_000
MAX_OUTPUT = 320
GENERATION_BUDGET = 400
CONTEXT_CAP = 3200


def write_json(path, data):
    tmp = path.with_suffix(path.suffix + '.tmp')
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + '\n', encoding='utf-8')
    tmp.replace(path)


def read_json(path):
    return json.loads(path.read_text(encoding='utf-8'))


def append_json(path, record):
    with path.open('a', encoding='utf-8') as f:
        f.write(json.dumps(record, ensure_ascii=False, allow_nan=False, separators=(',', ':')) + '\n')


def read_rows(path):
    return [json.loads(line) for line in path.read_text(encoding='utf-8').splitlines()] if path.exists() else []


def variants():
    result = {BASELINE: Chunking(), 'historical-1500-200': Chunking(1500, 200, 'fixed')}
    for size in (400, 600, 800, 1000, 1200):
        for overlap in (size//10, size//5, 3*size//10):
            for kind in ('sentence', 'semantic'):
                params = Chunking(size, overlap, kind)
                if params != result[BASELINE]:
                    result[f'{kind}-{size}-{overlap}'] = params
        if size >= 600:
            result[f'section-{size}-{size//5}'] = Chunking(size,size//5,'section')
    for size,overlap in ((600,120),(800,240),(1000,200)):
        for minimum,drop in ((180,.08),(220,.16)):
            result[f'semantic-{size}-{overlap}-min{minimum}d{int(drop*100)}'] = Chunking(size,overlap,'semantic',minimum,drop)
    return result


def freeze(run, documents, cases, source):
    for case in cases:
        for fact in case['facts']:
            doc = documents[fact['doc']]
            body = doc['body']
            if doc['name'].endswith('.html'):
                body = BeautifulSoup(body, 'html.parser').get_text('\n', strip=True)
            assert body.count(fact['quote']) == 1
            start = body.index(fact['quote'])
            fact.update(start=start, end=start+len(fact['quote']), sha256=doc['sha256'])
    dataset = dict(documents=documents, cases=cases)
    dataset_path = run/'dataset.json'
    if dataset_path.exists():
        if read_json(dataset_path) != dataset:
            raise ValueError('Existing run dataset differs from the current benchmark')
    else:
        write_json(dataset_path, dataset)
    sources = ('src/kb_chunking.py', 'src/backends.py', 'src/knowledge_index.py',
               'scripts/eval_kb_chunking.py', 'scripts/kb_chunking_score.py', 'scripts/kb_chunking_cases.py')
    manifest = dict(started=datetime.now(timezone.utc).isoformat(), run_id=run.name,
                    commit=subprocess.check_output(['git','rev-parse','HEAD'],cwd=ROOT,text=True).strip(),
                    source_sha256={p:sha256((ROOT/p).read_bytes()).hexdigest() for p in sources},
                    dataset_sha256=sha256(dataset_path.read_bytes()).hexdigest(),
                    baseline=asdict(Chunking()), variants={k:asdict(v) for k,v in variants().items()},
                    embedding=source.ollama_embed_model, production_reranker_configured=bool(source.reranker_model_path),
                    screen_reranker=False, dataset_scope='synthetic_only',
                    counters=Counter(c['split'] for c in cases), gates=dict(min_delta=-0.02,
                        max_retrieval_p95_multiple=1.20,max_context_token_multiple=1.10),
                    generation_budget_calls=GENERATION_BUDGET, token_limit=TOKEN_LIMIT, max_output=MAX_OUTPUT,
                    max_context_chars=CONTEXT_CAP)
    if not (run/'manifest.json').exists():
        write_json(run/'manifest.json', manifest)
    else:
        recorded = read_json(run/'manifest.json')
        if recorded['source_sha256'] != manifest['source_sha256']:
            raise ValueError('Evaluation code changed after freezing the run')


class Embeddings:
    def __init__(self, source):
        self.url = source.ollama_url.rstrip('/') + '/api/embed'
        self.model = source.ollama_embed_model
        self.vectors = {}

    def prepare(self, texts):
        unique = [t for t in dict.fromkeys(texts) if t not in self.vectors]
        for i in range(0, len(unique), 32):
            batch = unique[i:i+32]
            data = json.dumps(dict(model=self.model, input=batch, truncate=False)).encode()
            req = Request(self.url, data=data, headers={'Content-Type':'application/json'})
            with urlopen(req, timeout=45) as response:
                vectors = json.load(response)['embeddings']
            if len(vectors) != len(batch) or any(len(v) != 1024 for v in vectors):
                raise ValueError('Invalid response from the frozen BGE-M3 embedding backend')
            self.vectors.update(zip(batch, vectors))

    def embed(self, text):
        self.prepare([text])
        return self.vectors[text]


class FrozenFiles:
    """Serve preverified registrations from the immutable synthetic workspace."""

    def __init__(self, store, sid):
        self.settings = store.settings
        self.records = {item['file_id']: item for item in store.list_files(sid)}
        self.paths = {fid: store.resolve_file(fid, sid) for fid in self.records}

    def get_file(self, file_id, session_id):
        return self.records[file_id]

    def resolve_file(self, file_id, session_id):
        return self.paths[file_id]


def percentile(values, percent):
    values = sorted(values)
    return values[max(0, int((len(values)-1)*percent))] if values else None


def retrieval_run(run, ident, chunking, store, frozen, sid, cases, embeds, *, rerank=False):
    destination = run/ident
    destination.mkdir(exist_ok=True)
    summary_path = destination/'retrieval-summary.json'
    if summary_path.exists():
        return read_json(summary_path)
    service = KnowledgeService(store, chunking=chunking)
    ranker = KnowledgeService(frozen, chunking=chunking)
    start = perf_counter()
    chunks = service.snippets(sid)
    prepare_seconds = perf_counter()-start
    cap = len(chunks)
    coverage = Counter(chunk['file_id'] for chunk in chunks)
    lookup = {md5(f"{c['file_id']}::{c['location']}".encode()).hexdigest():c for c in chunks}
    cold = perf_counter()
    embeds.prepare([c['text'] for c in chunks]+[c['query'] for c in cases])
    metrics = []
    warm = {'hybrid': [], 'scoped': []}
    with VectorIndex(destination/'index.sqlite', (f'ollama:{embeds.model}',1024,embeds.embed)) as index:
        for chunk_id, chunk in lookup.items():
            index.upsert('eval', chunk_id, chunk['text'])
        build_seconds = perf_counter()-cold
        write_json(destination/'chunks.json', chunks)
        for case in cases:
            scoped = [c for c in chunks if c['file_id'] in case['files']]
            paths = [('scoped', scoped)]
            if case['category'] != 'restricted':
                paths.append(('hybrid',chunks))
            for lane, available in paths:
                t = perf_counter()
                query = case['query']
                vectors = {key:max(0., score) for key,_,score in index.search('eval',query,k=12)} if lane=='hybrid' else {}
                top6 = ranker._rank(sid,query,6,available,vectors)
                elapsed = (perf_counter()-t)*1000
                warm[lane].append(elapsed)
                vectors10 = {key:max(0., score) for key,_,score in index.search('eval',query,k=20)} if lane=='hybrid' else {}
                top10 = ranker._rank(sid,query,10,available,vectors10)
                score = retrieval_scores(case,top6,ks=(1,3,6)) | retrieval_scores(case,top10,ks=(10,))
                unauthorized = [hit['file_id'] for hit in top10 if lane=='scoped' and hit['file_id'] not in case['files']]
                metrics.append(dict(case=case['id'], family=case['family'], category=case['category'], split=case['split'],
                                    lane=lane, top6=top6, top10=top10, metrics=score, milliseconds=elapsed,
                                    unauthorized=unauthorized))
    for row in metrics:
        append_json(destination/'retrieval.jsonl',row)
    lanes = {lane:summarize_retrieval([r for r in metrics if r['lane']==lane]) for lane in warm}
    summary = dict(id=ident, config=asdict(chunking), config_sha256=chunking.signature(), chunks=cap,
                   chunk_stats=service.chunk_stats, per_file=coverage, prepare_seconds=prepare_seconds,
                   build_seconds=build_seconds, index_bytes=(destination/'index.sqlite').stat().st_size,
                   ranking_reranker=rerank, lanes=lanes,
                   latency_ms={lane:dict(p50=percentile(values,.5),p95=percentile(values,.95)) for lane,values in warm.items()},
                   unauthorized=sum(len(r['unauthorized']) for r in metrics))
    write_json(summary_path,summary)
    print(ident, 'chunks=',cap, 'complete6=', {lane:round(values['6']['complete'],3) for lane,values in lanes.items()},flush=True)
    return summary


def prompt(case, hits):
    excerpts = []
    kept = []
    total = 0
    for hit in hits:
        overhead = len(hit['name']) + len(hit['location']) + 20
        span = hit['text'][:max(0, CONTEXT_CAP-total-overhead)]
        if not span:
            break
        kept.append(dict(hit,text=span))
        excerpts.append(f"[E{len(kept)} {hit['name']} {hit['location']}]\n{span}")
        total += len(span)+overhead
    instruction = ('只使用提供的证据，校对文档名称中的版本。证据不足返回 insufficient，须确定版本时返回 clarify，'
                   '两者的 claims 都为空数组。仅输出 JSON，答案结构为 '
                   '{"status":"answer","claims":[{"key":"所问字段","value":"带单位的原文字段值","citations":["E1"]}]}。'
                   '请用所问字段原样作 key，每字段一条，value 只写字段值，不加解释。')
    return f"{instruction}\n问题：{case['query']}\n所问字段：{'、'.join(case['keys'])}\n证据：\n"+'\n\n'.join(excerpts),kept


def provider(source, role):
    from src.llm import _chat_openai
    return _chat_openai(source,role,overrides=dict(streaming=False,stream_usage=False,timeout=30,
                     temperature=None,max_tokens=MAX_OUTPUT,extra_body={'enable_thinking':False}))


def generation(run, ids, cases, source, phase, role, prior_runs):
    from concurrent.futures import ThreadPoolExecutor
    case_by_id = {c['id']:c for c in cases}
    output = run/'answers.jsonl'
    previous = read_rows(output)
    answered = {(r['variant'],r['phase'],r['case'],r['lane']) for r in previous}
    past = [r for p in prior_runs for r in read_rows(p/'answers.jsonl')]
    smoke_reserve = 2500
    spent = sum(r['accounted_tokens'] for r in [*past,*previous])+smoke_reserve
    model = provider(source,role)
    schedule = {}
    for ident in ids:
        for row in read_rows(run/ident/'retrieval.jsonl'):
            key = (ident,phase,row['case'],row['lane'])
            if key not in answered and row['lane'] == 'scoped':
                schedule.setdefault(row['case'],[]).append((ident,row))
    tasks = [item for i, rows in enumerate(schedule.values()) for item in (rows if i%2==0 else rows[::-1])]
    print('generation schedule',phase,len(tasks),'model',model.model_name,'cap',TOKEN_LIMIT,flush=True)

    def answer(ident,row,message,kept,upper_bound):
        from src.llm_judge import _extract_json
        case=case_by_id[row['case']]
        t=perf_counter()
        raw, payload, usage, error = '', {}, {}, None
        try:
            response = model.invoke(message)
            raw = str(response.content)
            payload = _extract_json(raw) or {}
            usage = response.usage_metadata or {}
        except Exception as exc:
            error = dict(type=type(exc).__name__,status=getattr(exc,'status_code',None))
        except KeyboardInterrupt:
            raise
        score = answer_scores(case,payload,kept,set(case['files']))
        return dict(variant=ident,phase=phase,case=case['id'],family=case['family'],category=case['category'],
                    lane=row['lane'], expected_status=case['status'],score=score,
                    raw=raw, parsed=payload, error=error, usage=usage, model=model.model_name,
                    accounted_tokens=usage.get('total_tokens') or upper_bound,
                    context_chars=sum(len(hit['text']) for hit in kept),
                    context_metrics=retrieval_scores(case,kept,ks=(6,)), sent_evidence=kept,
                    milliseconds=(perf_counter()-t)*1000+row['milliseconds'])

    with ThreadPoolExecutor(max_workers=6) as executor:
        for start in range(0,len(tasks),6):
            pending = []
            for ident,row in tasks[start:start+6]:
                message,kept=prompt(case_by_id[row['case']],row['top6'])
                upper=len(message.encode('utf-8'))+MAX_OUTPUT+128
                if spent+sum(n for _,n in pending)+upper > TOKEN_LIMIT or len(past)+len(previous)+len(pending)>=GENERATION_BUDGET:
                    append_json(run/'skipped.jsonl',dict(variant=ident,phase=phase,case=row['case'],reason='budget'))
                    continue
                pending.append((executor.submit(answer,ident,row,message,kept,upper),upper))
            for job,_ in pending:
                record=job.result()
                append_json(output,record)
                previous.append(record)
                spent += record['accounted_tokens']
            if pending and not any(not r['error'] for r in previous):
                raise RuntimeError('Generation endpoint failed all attempted calls; see answers.jsonl')
    result={}
    for ident in ids:
        rows=[r for r in previous if r['variant']==ident and r['phase']==phase]
        result[ident]=summarize_answers(rows) | dict(p50_ms=percentile([r['milliseconds'] for r in rows],.5),
                p95_ms=percentile([r['milliseconds'] for r in rows],.95),
                input_tokens_median=median([r['usage']['input_tokens'] for r in rows if 'input_tokens' in r['usage']])
                   if any('input_tokens' in r['usage'] for r in rows) else None,
                usage_tokens=sum(r['usage'].get('total_tokens',0) for r in rows),
                context_complete=summarize_retrieval([{'metrics':r['context_metrics']} for r in rows]),
                errors=sum(r['error'] is not None for r in rows))
    write_json(run/f'answer-summary-{phase}.json',result)
    return result


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run-id',required=True)
    parser.add_argument('--phase',choices=('baseline','screen','heldout','generate'),required=True)
    parser.add_argument('--role', choices=('main','analyst'), default='main')
    parser.add_argument('--variants',nargs='+',default=[BASELINE])
    parser.add_argument('--answer-split',choices=('dev','heldout'),default='dev')
    parser.add_argument('--prior-run', action='append',default=[])
    parser.add_argument('--rerank', action='store_true')
    args=parser.parse_args()
    from src.storage import identifier
    run=ROOT/'.runtime'/'kb-chunking-eval'/identifier(args.run_id)
    run.mkdir(parents=True,exist_ok=True)
    source=get_settings()
    documents,cases=corpus()
    freeze(run,documents,cases,source)
    if args.phase=='generate':
        suffix=('-heldout' if args.answer_split=='heldout' else '')+('-reranked' if args.rerank else '')
        generation(run,[i+suffix for i in args.variants],cases,source,args.answer_split,args.role,
                   [run.parent/identifier(p) for p in args.prior_run])
        return
    store=Store(Settings(workspace=run/'workspace',embedding_backend='ollama',ollama_url=source.ollama_url,
                         ollama_embed_model=source.ollama_embed_model,
                         reranker_model_path=source.reranker_model_path if args.rerank else '',
                         reranker_dtype=source.reranker_dtype))
    if args.rerank:
        import torch
        from src.reranker import get_reranker
        torch.set_num_threads(3)
        if get_reranker(store.settings) is None:
            raise RuntimeError('Configured reranker is unavailable')
    session=run/'session.json'
    if not session.exists():
        sid=store.new_session()['session_id']
        for key,doc in documents.items():
            path=store.root/'KB'/doc['name']
            path.write_bytes(doc['body'].encode())
            store.register_file(path,path.name,None,source='kb',file_id=key)
        write_json(session,{'session_id':sid})
    sid=read_json(session)['session_id']
    frozen=FrozenFiles(store,sid)
    if any(frozen.records[key]['hash'] != doc['sha256'] for key,doc in documents.items()):
        raise ValueError('Synthetic source hash mismatch')
    embeds=Embeddings(source)
    configs=variants()
    ids=[BASELINE] if args.phase=='baseline' else list(configs) if args.phase=='screen' else args.variants
    split='heldout' if args.phase=='heldout' else 'dev'
    selected=[c for c in cases if c['split']==split]
    print('retrieval schedule',args.phase,len(ids),len(selected),'path',str(run),flush=True)
    summaries=[]
    for ident in ids:
        suffix=('-heldout' if split=='heldout' else '')+('-reranked' if args.rerank else '')
        summaries.append(retrieval_run(run,ident+suffix,configs[ident],store,frozen,sid,selected,embeds,rerank=args.rerank))
    write_json(run/f'retrieval-phase-{args.phase}{"-reranked" if args.rerank else ""}.json',summaries)


if __name__ == '__main__':
    main()
