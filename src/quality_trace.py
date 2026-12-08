"""Evaluation-only evidence provenance observed at the agent model boundary."""

from contextlib import contextmanager
from contextvars import ContextVar
from hashlib import sha256
import json

_capture = ContextVar('evaluation_evidence', default=None)


@contextmanager
def capture_retrieval():
    records = []
    token = _capture.set(records)
    try:
        yield records
    finally:
        _capture.reset(token)


def trace_retrieval(task_id, items):
    records = _capture.get()
    if records is None:
        return
    by_query = [item['chunk_id'] for item in items if item.get('chunk_id')]
    records.append(dict(stage='retrieved',task_id=task_id,retrieval_id=f'{task_id}:{len(records)}',chunk_ids=by_query,
                        spans=[span for item in items if (span := _span(item))]))


def _span(item):
    if not isinstance(item,dict) or not item.get('chunk_id') or not isinstance(item.get('text'),str):
        return None
    text = item['text']
    start = item.get('source_start')
    return dict(chunk_id=item['chunk_id'],file_id=item.get('file_id'),
                source_hash=item.get('source_hash') or item.get('hash'),location=item.get('location'),
                source_start=start,source_end=start+len(text) if isinstance(start,int) else None,
                text_sha256=sha256(text.encode()).hexdigest(),chars=len(text))


def trace_model_context(task_id, role, messages):
    records = _capture.get()
    if records is None:
        return
    origins = {chunk_id:row['retrieval_id'] for row in records if row['stage']=='retrieved'
               and row['task_id']==task_id for chunk_id in row['chunk_ids']}
    for message in messages:
        if getattr(message,'type',None) != 'tool' or getattr(message,'name',None) not in {'kb_semantic_search','search_kb'}:
            continue
        try:
            payload=json.loads(message.content)
        except (ValueError,TypeError):
            continue
        if not isinstance(payload,dict) or not isinstance(payload.get('items'),list):
            continue
        spans=[span | dict(retrieval_id=origins.get(span['chunk_id']))
               for item in payload['items'] if (span := _span(item))]
        if spans:
            records.append(dict(stage='model_request',task_id=task_id,role=role,
                                tool_call_id=message.tool_call_id,spans=spans))
