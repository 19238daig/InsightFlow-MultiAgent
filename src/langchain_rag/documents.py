"""Snippet ↔ LangChain Document conversion without losing provenance."""
from __future__ import annotations

from typing import Any

from langchain_core.documents import Document

_METADATA_KEYS = ('file_id', 'name', 'hash', 'location', 'source_start', 'source_end',
                  'chunk_id', 'generation', 'retrieval')


def snippet_to_document(snippet: dict) -> Document:
    metadata = {key: snippet[key] for key in _METADATA_KEYS if key in snippet and snippet[key] is not None}
    return Document(page_content=str(snippet.get('text', '')), metadata=metadata)


def document_to_snippet(document: Document) -> dict:
    metadata: dict[str, Any] = dict(document.metadata or {})
    snippet = {key: metadata[key] for key in _METADATA_KEYS if key in metadata}
    snippet['text'] = document.page_content
    return snippet