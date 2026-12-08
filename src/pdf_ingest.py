"""Page-addressable PDF ingestion for the knowledge base.

Only text actually present in the PDF is extracted. A scanned PDF without a
text layer is reported as `pdf_no_text_layer`; it is never passed through an
OCR path implicitly. Embedded JavaScript, attachments and external links are
not executed or fetched.
"""
from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Literal

DEFAULT_MAX_PAGES = 200
DEFAULT_MAX_CHARS = 2_000_000


class PdfIngestError(ValueError):
    def __init__(self, message: str, code: str):
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class PdfBlock:
    page: int
    kind: Literal['text', 'table']
    text: str
    table_index: int | None = None


def _markdown_table(rows: list[list[str | None]]) -> str:
    cleaned = []
    for row in rows:
        cells = [(str(cell).replace('\n', ' ').strip() if cell is not None else '') for cell in row]
        if any(cells):
            cleaned.append(cells)
    if not cleaned:
        return ''
    width = max(len(row) for row in cleaned)
    cleaned = [row + [''] * (width - len(row)) for row in cleaned]
    header, body = cleaned[0], cleaned[1:]
    lines = ['| ' + ' | '.join(header) + ' |', '| ' + ' | '.join('---' for _ in header) + ' |']
    lines += ['| ' + ' | '.join(row) + ' |' for row in body]
    return '\n'.join(lines)


def _drop_repeated_margins(pages: list[list[str]]) -> list[str]:
    """Drop a first/last line that repeats on most pages (headers/footers)."""
    if len(pages) < 3:
        return ['\n'.join(lines).strip() for lines in pages]
    from collections import Counter

    def repeated(index: int):
        present = (lambda lines: len(lines) > index) if index >= 0 else bool
        counts = Counter(lines[index] for lines in pages if present(lines))
        threshold = max(3, int(len(pages) * 0.6))
        return {line for line, count in counts.items() if count >= threshold}

    top, bottom = repeated(0), repeated(-1)
    result = []
    for lines in pages:
        kept = list(lines)
        if kept and kept[0] in top:
            kept = kept[1:]
        if kept and kept[-1] in bottom and len(kept) > 1:
            kept = kept[:-1]
        result.append('\n'.join(kept).strip())
    return result


@lru_cache(maxsize=32)
def _extract_cached(path_str: str, digest: str, max_pages: int, max_chars: int):
    return _extract(Path(path_str), max_pages=max_pages, max_chars=max_chars)


def extract_pdf(path: Path, *, max_pages: int = DEFAULT_MAX_PAGES,
                max_chars: int = DEFAULT_MAX_CHARS) -> tuple[list[PdfBlock], list[str]]:
    return _extract_cached(str(path.resolve()), _file_key(path), max_pages, max_chars)


def _file_key(path: Path) -> str:
    stat = path.stat()
    return f'{stat.st_size}:{stat.st_mtime_ns}'


def _extract(path: Path, *, max_pages: int, max_chars: int):
    try:
        from pypdf import PdfReader
    except ImportError as exc:  # pragma: no cover - installation failure is explicit
        raise PdfIngestError('pypdf is not installed; PDF ingestion is unavailable', 'pdf_dependency_missing') from exc

    try:
        reader = PdfReader(str(path), strict=False)
    except Exception as exc:
        raise PdfIngestError('PDF could not be parsed', 'pdf_invalid') from exc
    if reader.is_encrypted:
        raise PdfIngestError('Encrypted PDFs are not supported', 'pdf_encrypted')
    if len(reader.pages) > max_pages:
        raise PdfIngestError(f'PDF has {len(reader.pages)} pages; limit is {max_pages}',
                             'pdf_too_large')

    warnings: list[str] = []
    page_lines: list[list[str]] = []
    try:
        for page in reader.pages:
            text = page.extract_text() or ''
            text = text.replace('\x00', '').replace('\r\n', '\n').replace('\r', '\n')
            lines = [line.rstrip() for line in text.split('\n')]
            page_lines.append([line for line in lines if line.strip()])
    except Exception as exc:
        raise PdfIngestError('PDF text extraction failed', 'pdf_invalid') from exc

    texts = _drop_repeated_margins(page_lines)
    total = 0
    blocks: list[PdfBlock] = []
    for page_number, text in enumerate(texts, start=1):
        total += len(text)
        if total > max_chars:
            raise PdfIngestError(f'PDF text exceeds {max_chars} characters; limit enforced',
                                 'pdf_too_large')
        if text:
            blocks.append(PdfBlock(page=page_number, kind='text', text=text))

    tables = _extract_tables(path, len(reader.pages), warnings)
    blocks.extend(tables)
    blocks.sort(key=lambda block: (block.page, 0 if block.kind == 'text' else 1,
                                   block.table_index or 0))
    if not any(block.kind == 'text' for block in blocks) and not tables:
        warnings.append('pdf_no_text_layer: no extractable text; OCR is not attempted')
    if not any(block.kind == 'text' for block in blocks) and tables:
        warnings.append('pdf_no_text_layer: only tables were extractable')
    return blocks, warnings


def _extract_tables(path: Path, page_count: int, warnings: list[str]) -> list[PdfBlock]:
    try:
        import pdfplumber
    except ImportError:
        warnings.append('pdf_table_extraction_unavailable: pdfplumber is not installed')
        return []
    blocks: list[PdfBlock] = []
    try:
        with pdfplumber.open(str(path)) as pdf:
            for page_number, page in enumerate(pdf.pages[:page_count], start=1):
                for index, rows in enumerate(page.extract_tables() or [], start=1):
                    markdown = _markdown_table(rows)
                    if markdown:
                        blocks.append(PdfBlock(page=page_number, kind='table', text=markdown,
                                               table_index=index))
    except Exception as exc:
        warnings.append(f'pdf_table_extraction_failed: {type(exc).__name__}')
    return blocks


def blocks_to_chunks(blocks: list[PdfBlock], chunking, *, endpoint: str = '', model: str = '',
                     file_id: str = '', name: str = '', digest: str = '',
                     on_fallback=None) -> list[dict]:
    """Convert page blocks into the snippet schema used by the knowledge layer."""
    from src.kb_chunking import chunk_ranges, prose_blocks

    result: list[dict] = []
    offset = 0
    for block in blocks:
        if block.kind == 'table':
            result.append(dict(file_id=file_id, name=name, hash=digest,
                               location=f'page {block.page} table {block.table_index}',
                               text=block.text, source_start=offset,
                               source_end=offset + len(block.text)))
            offset += len(block.text) + 1
            continue
        if chunking.strategy == 'recursive':
            ranges = chunk_ranges(block.text, endpoint, model, config=chunking, on_fallback=on_fallback)
            for index, (begin, end) in enumerate(ranges, start=1):
                result.append(dict(file_id=file_id, name=name, hash=digest,
                                   location=f'page {block.page} chunk {index} chars {begin + 1}-{end}',
                                   text=block.text[begin:end],
                                   source_start=offset + begin, source_end=offset + end))
        else:
            for index, start, paragraph in prose_blocks(block.text, chunking.strategy):
                ranges = chunk_ranges(paragraph, endpoint, model, config=chunking, on_fallback=on_fallback)
                for begin, end in ranges:
                    location = f'page {block.page} paragraph {index}'
                    if len(ranges) > 1:
                        location += f' chars {begin + 1}-{end}'
                    result.append(dict(file_id=file_id, name=name, hash=digest,
                                       location=location, text=paragraph[begin:end],
                                       source_start=offset + start + begin,
                                       source_end=offset + start + end))
        offset += len(block.text) + 1
    return result