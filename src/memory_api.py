"""Authenticated four-layer memory views and explicit fact changes."""
from datetime import date, datetime
from fastapi import Query

from src.agentic_memory import FactChange, MemoryPolicy


def register_memory(app, store, prefix):
    @app.get(prefix + '/memory/v2')
    def memory_overview(valid_on: date | None = None, known_at: datetime | None = None,
                        topic: str = Query(default='', max_length=60)):
        policy = MemoryPolicy(store)
        view = policy.overview(valid_on, known_at)
        summaries = policy.history(topic.strip(), limit=8)
        evidence_ids = {eid for row in summaries for eid in (row.get('skill') or {}).get('evidence_ids', [])}
        references = {r['event_id']: r for r in policy.history(event_ids=evidence_ids, limit=len(evidence_ids))} if evidence_ids else {}
        view['summaries'] = []
        for item in summaries:
            entry = {k: item[k] for k in ('event_id', 'task_id', 'session_id', 'category', 'recorded_at', 'status',
                                          'topics', 'report_kind') if k in item}
            skill = item.get('skill')
            if skill:
                entry.update(workflow_version=skill['fingerprint'], rule_revision=skill.get('rule_revision'),
                             period=skill['period'], evidence=[
                                 {'event_id': eid, 'session_id': references[eid]['session_id'],
                                  'period': references[eid]['skill']['period']}
                                 for eid in skill.get('evidence_ids', []) if eid in references and references[eid].get('skill')])
            view['summaries'].append(entry)
        return view

    @app.post(prefix + '/memory/v2/facts')
    def change_fact(change: FactChange):
        return MemoryPolicy(store).remember(change, {'channel': 'workbench', 'action': 'confirmed_edit'})

    @app.post(prefix + '/memory/v2/rebuild')
    def rebuild():
        return MemoryPolicy(store).rebuild_history()
