"""LangChain Document/Retriever adapter contracts."""

from types import SimpleNamespace

from src.langchain_rag.documents import document_to_snippet, snippet_to_document
from src.langchain_rag.retriever import KnowledgeRetriever


def _snippet(index=1):
    return dict(chunk_id=f'c{index}', file_id=f'f{index}', name='rules.md', hash='h1',
                location='page 1 paragraph 1', source_start=0, source_end=10,
                text='制度原文', generation='g1', retrieval='indexed')


def test_snippet_document_roundtrip_preserves_provenance():
    document = snippet_to_document(_snippet())
    assert document.page_content == '制度原文'
    assert document.metadata['file_id'] == 'f1'
    assert document.metadata['hash'] == 'h1'
    assert document.metadata['source_start'] == 0
    assert document_to_snippet(document)['location'] == 'page 1 paragraph 1'


def test_retriever_returns_documents_and_respects_k():
    class FakeService:
        def __init__(self):
            self.calls = []

        def semantic_search(self, session_id, query, limit):
            self.calls.append((session_id, query, limit))
            return [_snippet(1), _snippet(2), _snippet(3)][:limit]

    service = FakeService()
    retriever = KnowledgeRetriever(service=service, session_id='s1', k=2)
    documents = retriever.invoke('退款时限')
    assert len(documents) == 2
    assert [doc.metadata['file_id'] for doc in documents] == ['f1', 'f2']
    assert service.calls == [('s1', '退款时限', 2)]


def test_retriever_does_not_bypass_service_filters():
    class FakeService:
        def semantic_search(self, session_id, query, limit):
            return []  # service already dropped stale/unauthorized chunks

    retriever = KnowledgeRetriever(service=FakeService(), session_id='s1', k=6)
    assert retriever.invoke('anything') == []
