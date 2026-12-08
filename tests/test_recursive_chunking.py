"""Recursive chunking contracts: exact offsets, coverage and safe fallback."""

import pytest

from src.kb_chunking import Chunking, chunk_ranges


def _assert_contract(text, ranges, size):
    assert ranges, text
    assert ranges[0][0] == 0
    assert ranges[-1][1] == len(text)
    previous_end = 0
    for start, end in ranges:
        assert 0 <= start < end <= len(text)
        assert end - start <= size
        assert start <= previous_end or start == 0
        previous_end = end


def test_recursive_chunking_preserves_exact_offsets_on_chinese_text():
    text = ('第一段说明退款时限为七天。\n\n第二段说明生鲜类为四十八小时。\n'
            '第三段列出审批阈值和运费承担规则。') * 8
    config = Chunking(strategy='recursive', chunk_size=120, overlap=20)
    ranges = chunk_ranges(text, config=config)
    _assert_contract(text, ranges, 120)
    for start, end in ranges:
        assert text[start:end]
        assert text[start:end].strip()


def test_recursive_chunking_handles_long_text_without_punctuation():
    text = '甲' * 500
    config = Chunking(strategy='recursive', chunk_size=80, overlap=10)
    ranges = chunk_ranges(text, config=config)
    _assert_contract(text, ranges, 80)
    assert all(text[start:end] == '甲' * (end - start) for start, end in ranges)


def test_recursive_chunking_short_and_empty_text():
    config = Chunking(strategy='recursive', chunk_size=100, overlap=10)
    assert chunk_ranges('', config=config) == []
    assert chunk_ranges('短文本', config=config) == [(0, 3)]


def test_recursive_chunking_falls_back_when_splitter_fails(monkeypatch):
    from langchain_text_splitters import RecursiveCharacterTextSplitter

    def broken(*args, **kwargs):
        raise RuntimeError('splitter unavailable')

    monkeypatch.setattr(RecursiveCharacterTextSplitter, 'split_text', broken)
    text = ('甲' * 310 + '。') * 4
    config = Chunking(strategy='recursive', chunk_size=200, overlap=20)
    ranges = chunk_ranges(text, config=config)
    _assert_contract(text, ranges, 200)


def test_recursive_strategy_changes_signature():
    assert (Chunking(strategy='recursive').signature()
            != Chunking(strategy='semantic').signature())

def test_knowledge_service_retrieve_switches_engine_without_losing_metadata(tmp_path):
    from src.backends import KnowledgeService
    from src.config import Settings
    from src.storage import Store

    (tmp_path / 'KB').mkdir()
    path = tmp_path / 'KB' / 'rules.md'
    path.write_text(('退款申请需在签收后 7 天内提交。\n\n生鲜类为 48 小时。\n') * 6, encoding='utf-8')
    settings = Settings(workspace=tmp_path, _env_file=None, embedding_backend='local',
                        rag_engine='langchain')
    store = Store(settings)
    session = store.new_session()
    store.register_file(path, 'rules.md', None, source='kb')
    service = KnowledgeService(store, chunking=Chunking(strategy='recursive', chunk_size=80, overlap=10))
    native = service.semantic_search(session['session_id'], '退款时限', limit=3)
    adapted = service.retrieve(session['session_id'], '退款时限', limit=3)
    assert [(item['file_id'], item['location']) for item in native] == [
        (item['file_id'], item['location']) for item in adapted]
    assert all(item['location'].startswith('chunk ') for item in adapted)
    assert all(item['source_end'] > item['source_start'] for item in adapted)
