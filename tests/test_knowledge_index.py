from datetime import datetime, timedelta, timezone
from unittest.mock import patch
import pytest
from src.config import Settings
from src.storage import Store, StoreError
from src.schemas import TaskSpec
from src.backends import KnowledgeService
from src.knowledge_index import KnowledgeIndex
from src.memory import MemoryService


@pytest.fixture
def kb(tmp_path):
    store = Store(Settings(workspace=tmp_path, kb_background_indexing=True, embedding_backend='local'))
    sid = store.new_session()['session_id']
    path = tmp_path / 'KB' / 'rules.md'
    path.write_text('库存周转率按季度统计。\n\n退货主要原因为尺码不符。', encoding='utf-8')
    file = store.register_file(path, path.name, None, source='kb')
    return store, sid, file


def test_background_generation_and_query_never_reembed_documents(kb):
    store, sid, file = kb
    index = KnowledgeIndex(store)
    queued = index.enqueue(sid)
    assert index.enqueue(sid)['task_id'] == queued['task_id']
    assert index.status(sid)['ready'] is False
    result = index.refresh(sid)
    assert result['chunk_count'] >= 1 and index.status(sid)['ready']
    with patch('src.backends.KnowledgeService.snippets', side_effect=AssertionError('hot-path parse')):
        hits = KnowledgeService(store).semantic_search(sid, '库存周转率', limit=1)
    assert hits and hits[0]['file_id'] == file['file_id']


def test_revocation_filters_before_dense_retrieval(kb):
    store, sid, file = kb
    KnowledgeIndex(store).refresh(sid)
    (store.root / 'KB' / 'rules.md').unlink()
    store.refresh_kb()
    assert KnowledgeService(store).semantic_search(sid, '库存') == []


def test_tampered_source_cannot_serve_old_generation(kb):
    store, sid, _ = kb
    KnowledgeIndex(store).refresh(sid)
    (store.root / 'KB' / 'rules.md').write_text('changed', encoding='utf-8')
    with pytest.raises(StoreError):
        KnowledgeService(store).semantic_search(sid, '库存')


def test_pending_files_use_current_version_until_a_generation_is_published(kb):
    store, sid, original = kb
    index = KnowledgeIndex(store)
    baseline = index.refresh(sid)['generation']
    path = store.root / 'KB' / 'rules.md'
    path.write_text('Orange allowance changed in December.', encoding='utf-8')
    replaced = store.register_file(path, path.name, None, source='kb', file_id=original['file_id'])
    extra = store.root / 'KB' / 'warranty.md'
    extra.write_text('Warranty coverage doubles.', encoding='utf-8')
    new = store.register_file(extra, extra.name, None, source='kb')
    assert index.status(sid)['pending_files'] == 2
    search = KnowledgeService(store).semantic_search
    for query, expected in [('Orange', replaced), ('warranty', new)]:
        hits = search(sid, query)
        hit = next(row for row in hits if row['file_id'] == expected['file_id'])
        assert hit['hash'] == expected['hash'] and hit['retrieval'] == 'pending_index_keyword'
        assert hit['active_generation'] == baseline and hit['keyword_fallback_files'] == 2
        assert all(row['hash'] != original['hash'] for row in hits)
    assert KnowledgeService(store, [replaced['file_id']]).semantic_search(sid, 'warranty') == []
    store.settings.kb_delta_file_limit = 0
    assert not search(sid, 'warranty')
    published = index.refresh(sid)['generation']
    assert published != baseline and index.status(sid)['pending_files'] == 0
    assert search(sid, 'warranty', 1)[0]['generation'] == published


def test_expired_memory_is_absent_from_summary_and_vector_search(kb):
    store, sid, _ = kb
    task = store.create_task(TaskSpec(session_id=sid, request='x'))
    service = MemoryService(store)
    entry = service.propose('analyst', '用季度口径分析', task['task_id'])
    service.finalize(task['task_id'], success=True, verified=True)
    entries = store.read_json(service._path('analyst'))
    entries[0]['expires_at'] = (datetime.now(timezone.utc)-timedelta(days=1)).isoformat()
    store.write_json(service._path('analyst'), entries)
    assert service.search('analyst', '季度') == []
    assert service.list('analyst')[0]['status'] == 'expired'
    assert '季度口径' not in (service.summary_root('analyst')/'AGENTS.md').read_text(encoding='utf-8')


def test_replacement_during_retrieval_never_returns_the_previous_version(kb, monkeypatch):
    from src.vector_index import VectorIndex
    store, sid, original = kb
    index = KnowledgeIndex(store)
    index.refresh(sid)
    rank = VectorIndex.search

    def change_version(index, *args, **kwargs):
        hits = rank(index, *args, **kwargs)
        path = store.root / 'KB' / 'rules.md'
        path.write_text('New policy applies.', encoding='utf-8')
        store.register_file(path, path.name, None, source='kb', file_id=original['file_id'])
        return hits

    monkeypatch.setattr(VectorIndex, 'search', change_version)
    assert KnowledgeService(store).semantic_search(sid, '库存周转率') == []


def test_confirmed_replacement_versions_old_memory_without_erasing_failure(kb):
    store, sid, _ = kb
    service = MemoryService(store)
    first = store.create_task(TaskSpec(session_id=sid, request='记住偏好'))
    old = service.propose('analyst', '先给摘要', first['task_id'], kind='preference', memory_key='answer_style')
    service.finalize(first['task_id'], success=True, explicit_preferences=True)
    second = store.create_task(TaskSpec(session_id=sid, request='替换偏好'))
    new = service.propose('analyst', '先给表格', second['task_id'], kind='preference', memory_key='answer_style')
    service.finalize(second['task_id'], success=True, explicit_preferences=True)
    records = {x['memory_id']:x for x in service.list('analyst')}
    assert records[old['memory_id']]['status'] == 'superseded'
    assert records[new['memory_id']]['status'] == 'active'
    assert all(x['memory_id'] != old['memory_id'] for x in service.search('analyst', '先给'))
