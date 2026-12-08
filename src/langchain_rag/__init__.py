"""Thin LangChain adapters around the existing RAG pipeline.

The application keeps ownership of permissions, index generations and
citations. LangChain supplies the recursive splitter and Document/Retriever
interfaces only.
"""
from .documents import document_to_snippet, snippet_to_document
from .retriever import KnowledgeRetriever
from .splitter import RECURSIVE_SEPARATORS, recursive_ranges

__all__ = ['RECURSIVE_SEPARATORS', 'recursive_ranges', 'KnowledgeRetriever',
           'snippet_to_document', 'document_to_snippet']
