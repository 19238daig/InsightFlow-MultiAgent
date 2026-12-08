"""Smoke-test profile activation and rollback without changing live KB state."""

import argparse
from pathlib import Path
import sys
from uuid import uuid4

sys.path.insert(0,str(Path(__file__).resolve().parent))
from eval_kb_chunking import ROOT, read_json, write_json
from src.backends import KnowledgeService
from src.config import Settings
from src.kb_chunking import Chunking, load_chunking
from src.knowledge_index import KnowledgeIndex
from src.storage import Store, identifier


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--run-id',required=True)
    args=p.parse_args()
    run=ROOT/'.runtime'/'kb-chunking-eval'/identifier(args.run_id)
    finalist=read_json(run/'finalist.json')['finalist']
    candidate=Chunking(**read_json(run/finalist/'retrieval-summary.json')['config'])
    sandbox=run/('transition-smoke-'+uuid4().hex[:8])
    store=Store(Settings(workspace=sandbox,kb_background_indexing=True,embedding_backend='local'))
    config_path=sandbox/'chunking.json'
    original=load_chunking(config_path)
    assert original==Chunking()
    docs=read_json(run/'dataset.json')['documents']
    for key in ('returns-1','returns-2','invoice-1'):
        item=docs[key]
        path=store.root/'KB'/item['name']
        path.write_bytes(item['body'].encode())
        store.register_file(path,path.name,None,source='kb',file_id=key)
    sid=store.new_session()['session_id']
    query='跨境退货受理时限和适用范围'
    first_index=KnowledgeIndex(store,chunking=original)
    first=first_index.refresh(sid)
    first_path=store.read_json(first_index.manifest_path())['path']
    first_hits=KnowledgeService(store,chunking=original).semantic_search(sid,query)
    assert first_hits and all(hit['generation']==first['generation'] for hit in first_hits)
    write_json(config_path,{'parameters':read_json(run/finalist/'retrieval-summary.json')['config']})
    assert load_chunking(config_path)==candidate
    next_index=KnowledgeIndex(store,chunking=candidate)
    pending=KnowledgeService(store,chunking=candidate).semantic_search(sid,query)
    assert pending and all(hit['retrieval']=='pending_chunking_keyword' and hit['generation'] is None for hit in pending)
    new=next_index.refresh(sid)
    new_path=store.read_json(next_index.manifest_path())['path']
    current=KnowledgeService(store,chunking=candidate).semantic_search(sid,query)
    scoped=KnowledgeService(store,['returns-2'],chunking=candidate).semantic_search(sid,query)
    assert current and all(hit['generation']==new['generation'] for hit in current)
    assert scoped and {r['file_id'] for r in scoped}=={'returns-2'}
    assert first['signature']!=new['signature']
    restored=first_index.refresh(sid)
    restored_path=store.read_json(first_index.manifest_path())['path']
    assert restored['signature']==first['signature'] and restored['generation']!=new['generation']
    assert all((sandbox/relative).is_file() for relative in (first_path,new_path,restored_path))
    write_json(run/'rollout-smoke.json',dict(before=first, after=new, rollback=restored,
               pending_hit_count=len(pending),scoped_files=sorted({r['file_id'] for r in scoped}),status='passed',
               embedder='local-ngram (transition smoke only)', workspace=str(sandbox)))
    print('Profile signature, immutable index generations, authorization and rollback verified.')


if __name__=='__main__':
    main()
