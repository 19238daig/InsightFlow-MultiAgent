"""Recursive chunking via LangChain, preserving original text offsets.

`RecursiveCharacterTextSplitter` is the canonical recursive splitter. This
module does not return its chunks directly: it locates each chunk in the
original text and returns `(start, end)` ranges so PDF page/paragraph
citations remain exact.
"""
from __future__ import annotations

from dataclasses import replace

RECURSIVE_SEPARATORS = [
    '\n\n', '\n',
    '。', '！', '？', '；',
    '，', '、', ' ',
    '',
]


def _fallback(text: str, config, on_fallback):
    from src.kb_chunking import chunk_ranges
    if on_fallback is not None:
        on_fallback('recursive_split_fallback')
    semantic = replace(config, strategy='semantic')
    return chunk_ranges(text, config=semantic)


def recursive_ranges(text: str, *, config, on_fallback=None) -> list[tuple[int, int]]:
    """Return character ranges whose text equals `text[start:end]`.

    The moving cursor allows the splitter's overlap but never lets a chunk be
    located before the previous one. Any inconsistency falls back to the
    existing semantic chunker rather than returning shifted citations.
    """
    if not text:
        return []
    if len(text) <= config.chunk_size:
        return [(0, len(text))]
    try:
        from langchain_text_splitters import RecursiveCharacterTextSplitter
    except ImportError:
        return _fallback(text, config, on_fallback)
    try:
        splitter = RecursiveCharacterTextSplitter(
            chunk_size=config.chunk_size,
            chunk_overlap=config.overlap,
            separators=RECURSIVE_SEPARATORS,
            keep_separator=True,
            strip_whitespace=False,
            add_start_index=True,
        )
        documents = splitter.create_documents([text])
    except Exception:
        return _fallback(text, config, on_fallback)
    if not documents:
        return _fallback(text, config, on_fallback)

    ranges: list[tuple[int, int]] = []
    cursor = 0
    for document in documents:
        chunk = document.page_content
        if not chunk:
            continue
        start = document.metadata.get('start_index')
        if not isinstance(start, int) or text[start:start + len(chunk)] != chunk:
            # Compatibility fallback for a splitter version that omits or
            # misreports start_index. Prefer the next occurrence at/after the
            # previous position; repeated text is still checked for equality.
            start = text.find(chunk, cursor)
        if not isinstance(start, int) or start < 0 or text[start:start + len(chunk)] != chunk:
            return _fallback(text, config, on_fallback)
        end = start + len(chunk)
        if end <= start:
            continue
        ranges.append((start, end))
        cursor = max(cursor, start + 1)
    if not ranges:
        return _fallback(text, config, on_fallback)

    # Preserve trailing text that the splitter may drop (e.g. a final blank
    # line). Never fabricate a chunk: append only the real remaining slice.
    if ranges[-1][1] < len(text):
        ranges.append((ranges[-1][1], len(text)))
    return ranges