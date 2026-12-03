"""Evaluate the actual hot path against authorized, current paragraphs during an index update."""
from time import perf_counter
from unittest.mock import patch

from src.backends import KnowledgeService
from src.config import Settings
from src.knowledge_index import KnowledgeIndex
from src.reranker import rerank
from src.storage import Store
from src.vector_index import build_embedder


def compare_updates(root, backend, settings):
    store = Store(Settings(workspace=root, embedding_backend=backend, ollama_url=settings.ollama_url,
                           ollama_embed_model=settings.ollama_embed_model, kb_background_indexing=True,
                           reranker_model_path=settings.reranker_model_path))
    embedder = build_embedder(store.settings)[0]
    if backend == 'ollama' and not embedder.startswith('ollama:'):
        raise RuntimeError('Requested Ollama embedder is unavailable')
    sid = store.new_session()['session_id']
    index = KnowledgeIndex(store)
    records = {}
    revoked_id = 'kb_retired_policy'

    def register(fid, title, value):
        path = root / 'KB' / (fid + '.md')
        # The target is beyond the first 1,500 characters and near-matches other policies.
        background = ('售后工作由受理团队登记、复核并归档。' * 140)
        clause = f'{title}服务制度第七条，首次响应期限为{value}小时。'
        path.write_text(background + '\n\n' + clause, encoding='utf-8')
        item = store.register_file(path, path.name, None, source='kb', file_id=fid)
        records[fid] = (item['hash'], clause)

    for args in [('kb_return', '普通退货申请', 48), ('kb_repair', '授权维修工单', 12),
                 (revoked_id, '退役服务网点', 72)]:
        register(*args)
    index.refresh(sid)
    register('kb_return', '普通退货申请', 24)
    register('kb_refund', '加急退款复核', 6)
    # refresh_kb manages catalog identities by path; keep the two registered revisions stable.
    (root / 'KB' / (revoked_id + '.md')).unlink()
    store.refresh_kb()
    records.pop(revoked_id)
    cases = [('普通退货申请首次响应期限', 'kb_return'), ('授权维修工单首次响应期限', 'kb_repair'),
             ('加急退款复核首次响应期限', 'kb_refund')]

    def score():
        timings, outcomes = [], []
        def timed(*args, **kwargs):
            start = perf_counter()
            ranking, applied = rerank(*args, **kwargs)
            timings.append({'milliseconds': (perf_counter() - start) * 1000, 'applied': applied})
            return ranking, applied
        with patch('src.reranker.rerank', side_effect=timed):
            for query, fid in cases:
                start = perf_counter()
                hits = KnowledgeService(store).semantic_search(sid, query, limit=5)
                elapsed = (perf_counter() - start) * 1000
                version, clause = records[fid]
                recalled = any(row['file_id'] == fid and row['hash'] == version and row['text'] == clause for row in hits)
                stale = sum(row['file_id'] in records and row['hash'] != records[row['file_id']][0] for row in hits)
                revoked = sum(row['file_id'] not in records for row in hits)
                outcomes.append(dict(query=query, recall_at_5=int(recalled), stale_hits=stale, revoked_hits=revoked,
                                     query_ms=round(elapsed, 3), hits=len(hits),
                                     reranker_ms=round(timings[-1]['milliseconds'], 3), reranked=timings[-1]['applied']))
        hits = sum(row['hits'] for row in outcomes)
        bad = sum(row['stale_hits'] + row['revoked_hits'] for row in outcomes)
        return dict(recall_at_5=sum(row['recall_at_5'] for row in outcomes) / len(outcomes),
                    correct_version_rate=(hits - bad) / hits if hits else None, queries=outcomes)

    store.settings.kb_delta_file_limit = 0
    phases = {'pending_without_supplement': score()}
    store.settings.kb_delta_file_limit = 8
    phases['pending_with_supplement'] = score()
    index.refresh(sid)
    phases['published'] = score()
    return dict(suite='pending-versions', embedder=embedder, model_api_tokens=0, phases=phases)
