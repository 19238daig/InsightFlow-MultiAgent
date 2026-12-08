"""LangChain Retriever adapter over the application-owned KnowledgeService.

Permissions, source hashes, index generations and reranking stay in the
application. This adapter only exposes the existing hybrid retrieval as
LangChain Documents.
"""
from __future__ import annotations

from typing import Any

from langchain_core.callbacks import CallbackManagerForRetrieverRun
from langchain_core.documents import Document
from langchain_core.retrievers import BaseRetriever
from pydantic import ConfigDict, Field

from .documents import snippet_to_document


class KnowledgeRetriever(BaseRetriever):
    """Thin synchronous retriever used when RAG_ENGINE=langchain."""

    model_config = ConfigDict(arbitrary_types_allowed=True)

    service: Any = Field(exclude=True)
    session_id: str
    k: int = 6

    def _get_relevant_documents(
            self, query: str, *, run_manager: CallbackManagerForRetrieverRun | None = None
    ) -> list[Document]:
        items = self.service.semantic_search(self.session_id, query, limit=self.k)
        return [snippet_to_document(item) for item in items]