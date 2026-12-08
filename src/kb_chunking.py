"""Bounded, source-addressable chunks for prose in the knowledge base."""

from bisect import bisect_left, bisect_right
from dataclasses import asdict, dataclass
from functools import lru_cache
import hashlib
import json
import os
from pathlib import Path
import re
from statistics import median
from urllib import request


CHUNKER_VERSION = 'sentence-semantic-v3'
MAX_CHARS = 800
OVERLAP_CHARS = 240
_MIN_TOPIC_CHARS = 280
_SENTENCE_END = re.compile(r'(?:[。！？!?]+|\.(?=\s|$))[”’」』）"]*\s*')
_PARAGRAPH_END = re.compile(r'\n\s*\n|\n')
_SECTION_END = re.compile(r'\n[ \t]*\n[ \t]*|\n(?=[ \t]*(?:#{1,6} |[-*+] |\d+[.、] |第[一二三四五六七八九十\d]+[章节条]))')
_CONFIG_PATH = Path(__file__).resolve().parents[1] / 'config' / 'kb_chunking.json'


@dataclass(frozen=True)
class Chunking:
    chunk_size: int = MAX_CHARS
    overlap: int = OVERLAP_CHARS
    strategy: str = 'semantic'
    min_topic_chars: int = _MIN_TOPIC_CHARS
    similarity_drop: float = 0.12

    def __post_init__(self):
        if (self.strategy not in {'fixed', 'sentence', 'semantic', 'section', 'recursive'}
                or not 1 <= self.chunk_size <= 10000 or not 0 <= self.overlap < self.chunk_size
                or not 1 <= self.min_topic_chars or not 0 < self.similarity_drop < 1):
            raise ValueError('Invalid knowledge base chunking configuration')

    def signature(self):
        payload = json.dumps([CHUNKER_VERSION, asdict(self)], sort_keys=True).encode()
        return hashlib.sha256(payload).hexdigest()


def load_chunking(path: Path = _CONFIG_PATH) -> Chunking:
    parameters = json.loads(path.read_text(encoding='utf-8'))['parameters'] if path.is_file() else {}
    strategy = os.environ.get('KB_CHUNK_STRATEGY', '').strip()
    if strategy:
        parameters = {**parameters, 'strategy': strategy}
    return Chunking(**parameters) if parameters else Chunking()


def prose_blocks(text: str, strategy: str):
    """Yield original block number, offset and unmodified text after edge trimming."""
    splitter = _SECTION_END if strategy == 'section' else _PARAGRAPH_END
    start = 0
    for index, boundary in enumerate([*splitter.finditer(text), None], start=1):
        end = boundary.start() if boundary else len(text)
        block = text[start:end]
        if block.strip():
            yield index, start + len(block) - len(block.lstrip()), block.strip()
        if boundary:
            start = boundary.end()


def _sentence_ends(text: str) -> list[int]:
    return [match.end() for match in _SENTENCE_END.finditer(text) if match.end() < len(text)]


@lru_cache(maxsize=256)
def _sentence_scores(text: str, endpoint: str, model: str) -> tuple[tuple[int, float], ...]:
    ends = _sentence_ends(text)
    edges = [0, *ends, len(text)]
    if not ends:
        return ()
    sentences = [text[a:b].strip() for a, b in zip(edges, edges[1:])]
    unique_sentences = list(dict.fromkeys(sentences))
    embedding_request = request.Request(
        endpoint.rstrip('/') + '/api/embed',
        data=json.dumps({'model': model, 'input': unique_sentences, 'truncate': False}).encode(),
        headers={'Content-Type': 'application/json'},
    )
    with request.urlopen(embedding_request, timeout=6) as response:
        vectors = json.load(response)['embeddings']
    if len(vectors) != len(unique_sentences) or not all(vectors):
        raise ValueError('Ollama returned an incomplete sentence embedding batch')
    by_sentence = dict(zip(unique_sentences, vectors))
    # /api/embed returns unit vectors. Adjacent sentence similarity is their dot product.
    scores = [sum(a * b for a, b in zip(by_sentence[left], by_sentence[right], strict=True))
              for left, right in zip(sentences, sentences[1:])]
    return tuple(zip(ends, scores))


def chunk_ranges(text: str, endpoint: str = '', model: str = '', *, config: Chunking | None = None,
                 on_fallback=None) -> list[tuple[int, int]]:
    """Return original text offsets, preserving progress and the document tail."""
    config = config or Chunking()
    size, overlap = config.chunk_size, config.overlap
    if config.strategy == 'recursive':
        from src.langchain_rag.splitter import recursive_ranges
        return recursive_ranges(text, config=config, on_fallback=on_fallback)
    if config.strategy == 'fixed':
        spans = []
        for start in range(0, len(text), size - overlap):
            spans.append((start, min(start + size, len(text))))
            if start + size >= len(text):
                break
        return spans
    ends = _sentence_ends(text)
    topic_ends = ()
    if (config.strategy in {'semantic', 'section'} and endpoint and len(text) >= 2 * config.min_topic_chars
            and ends and max(b - a for a, b in zip([0, *ends], [*ends, len(text)])) <= size):
        try:
            scores = _sentence_scores(text, endpoint, model)
            threshold = (min(0.72, max(0.45, median(score for _, score in scores) - config.similarity_drop))
                         if len(scores) >= 3 else 0.60)
            topic_ends = tuple(end for end, score in scores if score < threshold)
        except (OSError, ValueError, TypeError, KeyError) as error:
            # Keyword and sentence-based retrieval remain available during a model outage.
            if on_fallback is not None:
                on_fallback(type(error).__name__)

    ranges = []
    start = previous_end = 0
    while previous_end < len(text):
        limit = min(start + size, len(text))
        topic_index = bisect_left(topic_ends, previous_end + config.min_topic_chars)
        at_topic_change = (topic_index < len(topic_ends)
                           and topic_ends[topic_index] <= min(limit, len(text) - config.min_topic_chars))
        if at_topic_change:
            end = topic_ends[topic_index]
            next_start = end
        else:
            last_sentence = bisect_right(ends, limit) - 1
            end = limit
            if limit < len(text) and last_sentence >= 0:
                boundary = ends[last_sentence]
                if boundary >= max(previous_end + 1, start + max(config.min_topic_chars, overlap + 1)):
                    end = boundary
            next_start = end - overlap
            whole_sentence = bisect_left(ends, next_start)
            if whole_sentence < len(ends) and ends[whole_sentence] <= end - overlap // 2:
                next_start = ends[whole_sentence]
        ranges.append((start, end))
        start, previous_end = next_start, end
    return ranges
