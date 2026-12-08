"""Evidence and answer scoring for the frozen synthetic KB benchmark."""

import itertools
import math
import re
import unicodedata
from statistics import mean


def normalize(value):
    return re.sub(r'[\s,，。.!！]+', '', unicodedata.normalize('NFKC', str(value))).casefold()


def covering_hits(fact, hits):
    """Union only ranges from the annotated source and version."""
    cursor = fact['start']
    covered = []
    intervals = sorted((hit['source_start'], hit['source_start'] + len(hit['text']), i)
                       for i, hit in enumerate(hits, 1)
                       if hit['file_id'] == fact['doc'] and hit['hash'] == fact['sha256'])
    for start, end, index in intervals:
        if start <= cursor < end:
            cursor = end
            covered.append(index)
        if cursor >= fact['end']:
            return covered
    return []


def retrieval_scores(case, hits, ks=(1, 3, 6, 10)):
    facts = case['facts']
    if not facts:
        return {}
    scores = {}
    for k in ks:
        covered = [any(covering_hits(fact, hits[:rank])) for rank in range(1, k + 1) for fact in facts]
        gain = [sum(covered[i:i+len(facts)]) for i in range(0, len(covered), len(facts))]
        first = next((rank for rank, count in enumerate(gain, 1) if count), None)
        new = [gain[0], *itertools.starmap(lambda a, b: b-a, zip(gain, gain[1:]))]
        scores[str(k)] = dict(recall=gain[-1]/len(facts), complete=gain[-1] == len(facts),
                              mrr=1/first if first else 0.,
                              evidence_ndcg=sum(n/math.log2(i+2) for i,n in enumerate(new))/len(facts))
    return scores


def answer_scores(case, payload, hits, documents):
    facts = {f['key']: f for f in case['facts']}
    verdicts = []
    claims = payload.get('claims')
    valid = (payload.get('status') in {'answer', 'insufficient', 'clarify'} and isinstance(claims, list))
    if not valid:
        return dict(valid=False, correct=False, verdicts=[], refusal_ok=False)
    for claim in claims:
        if not isinstance(claim, dict) or not isinstance(claim.get('value'), str) or not isinstance(claim.get('key'), str):
            valid = False
            continue
        fact = facts.get(claim['key'])
        ids = claim.get('citations', [])
        if not isinstance(ids, list) or not all(isinstance(i, str) for i in ids):
            ids = []
            valid = False
        ids = list(dict.fromkeys(ids))
        selected = {i: hit for i, hit in enumerate(hits, 1) if f'E{i}' in ids}
        correct = bool(fact and normalize(claim['value']) == normalize(fact['value']))
        ground = covering_hits(fact, hits) if fact and correct else []
        matches = covering_hits(fact, list(selected.values())) if fact and correct else []
        # An explicitly cited previous version must never count as current evidence.
        case_doc = facts.get(claim['key'], {}).get('doc')
        wrong_version = bool(case_doc and any(hit['file_id'] != case_doc for hit in selected.values()))
        unauthorized = any(hit['file_id'] not in documents for hit in selected.values())
        status = 'supported' if ground else 'contradicted' if fact and not correct else 'unsupported'
        accepted = []
        if matches:
            for i, hit in selected.items():
                if (hit['file_id'] == fact['doc'] and hit['hash'] == fact['sha256']
                        and hit['source_start'] < fact['end']
                        and hit['source_start'] + len(hit['text']) > fact['start']):
                    accepted.append(f'E{i}')
        verdicts.append(dict(claim=claim, status=status, correct=correct, evidence=fact, accepted=accepted,
                             citations=ids, wrong_version=wrong_version, unauthorized=unauthorized))
    exact = (len(verdicts) == len(facts) and {v['claim']['key'] for v in verdicts} == set(facts)
             and all(v['correct'] for v in verdicts))
    right_status = payload.get('status') == case['status']
    return dict(valid=valid, correct=valid and right_status and exact, verdicts=verdicts,
                refusal_ok=valid and right_status and not claims and case['status'] != 'answer',
                wrong_refusal=case['status'] == 'answer' and payload.get('status') != 'answer',
                force_answer=case['status'] != 'answer' and bool(claims or payload.get('status') == 'answer'))


def summarize_retrieval(rows):
    scored = [r['metrics'] for r in rows if r.get('metrics')]
    return {k: {metric: mean(row[k][metric] for row in scored) for metric in scored[0][k]}
            for k in scored[0]} if scored else {}


def summarize_answers(rows):
    verdicts = [v for r in rows for v in r['score']['verdicts']]
    answers = [r for r in rows if r['expected_status'] == 'answer']
    refusals = [r for r in rows if r['expected_status'] != 'answer']
    errors = sum(v['status'] != 'supported' for v in verdicts)

    def ratio(a, b):
        return a/b if b else None

    return dict(cases=len(rows), valid=sum(r['score']['valid'] for r in rows), claims=len(verdicts),
                hallucination=ratio(errors,len(verdicts)),
                faithful=ratio(len(verdicts)-errors,len(verdicts)),
                unsupported=ratio(sum(v['status']=='unsupported' for v in verdicts),len(verdicts)),
                contradicted=ratio(sum(v['status']=='contradicted' for v in verdicts),len(verdicts)),
                hallucinating_answers=ratio(sum(any(v['status'] != 'supported' for v in r['score']['verdicts']) for r in rows),len(rows)),
                answer_accuracy=ratio(sum(r['score']['correct'] for r in rows),len(rows)),
                citations_precision=ratio(sum(len(v['accepted']) for v in verdicts),sum(len(v['citations']) for v in verdicts)),
                citations_coverage=ratio(sum(bool(v['accepted']) for v in verdicts),len(verdicts)),
                wrong_version=sum(v['wrong_version'] for v in verdicts),
                unauthorized=sum(v['unauthorized'] for v in verdicts),
                erroneous_refusal=ratio(sum(r['score'].get('wrong_refusal', False) for r in answers),len(answers)),
                force_answer=ratio(sum(r['score'].get('force_answer', False) for r in refusals),len(refusals)),
                proper_refusal=ratio(sum(r['score']['refusal_ok'] for r in refusals),len(refusals)))
