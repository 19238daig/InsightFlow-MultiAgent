"""Sixty versioned synthetic qrels cases, actual local/Ollama index ablations."""
import argparse
import hashlib
import json
from pathlib import Path
import sys
import time
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from src.acceptance_suite import retrieval_cases
from src.backends import KnowledgeService
from src.config import Settings, get_settings
from src.retrieval import bm25_scores, reciprocal_rank_fusion
from src.retrieval_evals import aggregate, evaluate_cases
from src.schemas import new_id
from src.storage import Store
from src.vector_index import VectorIndex, build_embedder


def main():
    p=argparse.ArgumentParser();p.add_argument('--backend',choices=['local','ollama'],default='local')
    args=p.parse_args(); documents,cases=retrieval_cases()
    path=ROOT/'config/benchmarks/retrieval-v2.json'
    path.write_text(json.dumps(dict(version='retrieval-v2',documents=documents,cases=cases),ensure_ascii=False,indent=2),encoding='utf-8')
    root=ROOT/'.runtime/retrieval-evaluations'/new_id();root.mkdir(parents=True)
    source=get_settings()
    store=Store(Settings(workspace=root,embedding_backend=args.backend,ollama_url=source.ollama_url,
        ollama_embed_model=source.ollama_embed_model,reranker_model_path=source.reranker_model_path))
    sid=store.new_session()['session_id']
    for key,body in documents.items():
        file=root/'KB'/(key+'.md');file.write_text(body,encoding='utf-8')
        store.register_file(file,file.name,None,source='kb',file_id='kb_'+key)
    chunks=KnowledgeService(store).snippets(sid)
    ids=[hashlib.md5(f"{c['file_id']}::{c['location']}".encode()).hexdigest() for c in chunks]
    embedder=build_embedder(store.settings)
    if args.backend=='ollama' and not embedder[0].startswith('ollama:'):
        raise RuntimeError('Ollama unavailable; refusing to label local fallback as dense model evaluation')
    with VectorIndex(root/'retrieval.sqlite',embedder) as index:
        for key,c in zip(ids,chunks):index.upsert('eval',key,c['text'])
        cache={}
        for c in cases:
            query=c['query']
            dense=[key for key,_,_ in index.search('eval',query,k=len(chunks))]
            scores=bm25_scores(query,[x['text'] for x in chunks])
            sparse=[ids[i] for i in sorted(range(len(ids)),key=lambda i:-scores[i]) if scores[i]>0]
            fused=reciprocal_rank_fusion([dense,sparse])
            hybrid=sorted(fused,key=lambda key:-fused[key])
            cache[query]=dict(bm25=sparse,dense=dense,hybrid=hybrid)
        result={}
        for variant in ['bm25','dense','hybrid']:
            started=time.monotonic()
            rows=evaluate_cases(cases,lambda q,k:[{'chunk_id':key} for key in cache[q][variant][:k]])
            result[variant]=dict(summary=aggregate(rows),cases=rows,scoring_seconds=time.monotonic()-started)
    from src.reranker import get_reranker,rerank
    available=get_reranker(store.settings) is not None
    if available:
        lookup=dict(zip(ids,chunks))
        applications=[]
        def rank(q,k):
            candidates=[dict(lookup[key],chunk_id=key) for key in cache[q]['hybrid'][:max(k*2,8)]]
            ranked,applied=rerank(store.settings,q,candidates,top_k=k)
            applications.append(applied)
            return ranked
        rows=evaluate_cases(cases,rank);result['reranker']=dict(summary=aggregate(rows),cases=rows,
            actually_reranked=sum(applications),fallback_queries=len(applications)-sum(applications))
    report=dict(version='retrieval-v2',scope='synthetic_12_documents_60_paraphrased_queries',
        suite_sha256=hashlib.sha256(path.read_bytes()).hexdigest(),embedder=embedder[0],
        reranker_available=available,reranker_dtype=store.settings.reranker_dtype,results=result,model_api_tokens=0)
    (root/'report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(dict(path=str(root),embedder=embedder[0],reranker_available=available,
        results={k:v['summary'] for k,v in result.items()}),indent=2))


if __name__=='__main__':main()
