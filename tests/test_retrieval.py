"""Unit tests for BM25 / RRF fusion and long-paragraph chunking."""
from src.kb_chunking import chunk_ranges
from src.retrieval import bm25_scores, reciprocal_rank_fusion, tokenize


def test_tokenize_latin_words_and_cjk_chars():
    tokens = tokenize('Inventory周转率 KPI 2026')
    assert 'inventory' in tokens and '周' in tokens and '转' in tokens and '率' in tokens
    assert '2026' in tokens


def test_bm25_prefers_rare_term_over_common_filler():
    docs = ['库存 库存 库存 库存 库存', '库存周转率优化']
    scores = bm25_scores('库存周转率', docs)
    assert scores[1] > scores[0] > 0


def test_bm25_zero_for_empty_query_and_empty_docs():
    assert bm25_scores('', ['a']) == [0.0]
    assert bm25_scores('a', []) == []


def test_rrf_fuses_disjoint_and_overlapping_rankings():
    fused = reciprocal_rank_fusion([['a', 'b'], ['b', 'c']])
    assert fused['b'] > fused['a'] and fused['b'] > fused['c']
    assert set(fused) == {'a', 'b', 'c'}


def test_split_long_paragraph_keeps_tail_and_overlaps():
    paragraph = '甲' * 1500 + '终点标识' + '乙' * 300
    ranges = chunk_ranges(paragraph)
    assert ranges == [(0, 800), (560, 1360), (1120, len(paragraph))]
    assert '终点标识' in paragraph[ranges[-1][0]:ranges[-1][1]]


def test_split_short_paragraph_is_identity():
    assert chunk_ranges('短段落') == [(0, 3)]


def test_structural_splits_prefer_a_complete_sentence():
    first = '甲' * 369 + '。'
    condition = '乙' * 179 + '。'
    last = '丙' * 450 + '。'
    assert chunk_ranges(first + condition + last) == [(0, 550), (370, 1001)]


def test_semantic_splits_use_sentence_similarity_and_fall_back(monkeypatch):
    import io
    import json

    first = '甲' * 179 + '。'
    second = '乙' * 179 + '。'
    third = '丙' * 179 + '。'
    fourth = '丁' * 179 + '。'
    calls = []

    def embed(req, timeout):
        calls.append(json.loads(req.data)['input'])
        return io.BytesIO(b'{"embeddings":[[1,0],[1,0],[0,1],[0,1]]}')

    monkeypatch.setattr('src.kb_chunking.request.urlopen', embed)
    text = first + second + third + fourth
    assert chunk_ranges(text, 'http://example.test', 'test-model') == [(0, 360), (360, 720)]
    assert chunk_ranges(text, 'http://example.test', 'test-model') == [(0, 360), (360, 720)]
    assert calls == [[first, second, third, fourth]]

    def offline(req, timeout):
        raise TimeoutError()

    monkeypatch.setattr('src.kb_chunking.request.urlopen', offline)
    assert chunk_ranges(text, 'http://example.test', 'unavailable-model') == [(0, 720)]
