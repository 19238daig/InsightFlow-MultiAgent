"""Select on development data and report one paired held-out comparison."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
from random import Random
from statistics import mean
import sys

sys.path.insert(0,str(Path(__file__).resolve().parent))
from eval_kb_chunking import BASELINE, ROOT, read_json, read_rows, write_json
from kb_chunking_score import summarize_answers


def ci_by_family(rows, metric, *, draws=2000):
    families = {}
    for family,value in rows:
        families.setdefault(family,[]).append(value)
    groups = list(families.values())
    if not groups:
        return None
    random = Random(42)
    scores = sorted(metric([item for group in random.choices(groups,k=len(groups)) for item in group])
                    for _ in range(draws))
    return dict(estimate=metric([item for group in groups for item in group]),
                lower=scores[int(draws*.025)],upper=scores[min(draws-1,int(draws*.975))],
                n=sum(map(len,groups)),families=len(groups))


def screen(run):
    rows = read_json(run/'retrieval-phase-screen.json')
    baseline = next(r for r in rows if r['id']==BASELINE)
    deltas=[]
    for r in rows:
        if r['id']==BASELINE:
            continue
        complete = {lane:r['lanes'][lane]['6']['complete']-base['6']['complete'] for lane,base in baseline['lanes'].items()}
        recall = {lane:r['lanes'][lane]['6']['recall']-base['6']['recall'] for lane,base in baseline['lanes'].items()}
        eligible = not (r['unauthorized'] or r['chunk_stats']['slice_fallbacks']
                        or set(r['per_file']) != set(baseline['per_file']) or min(complete.values()) < -.02)
        deltas.append(dict(id=r['id'], config=r['config'], complete_delta=complete, recall_delta=recall,
                           eligible=eligible, chunks=r['chunks']))
    deltas.sort(key=lambda x:(not x['eligible'],-min(x['complete_delta'].values()),
                -mean(x['complete_delta'].values()),-mean(x['recall_delta'].values()),x['chunks'],x['id']))
    chosen = []
    fingerprints = {sha256((run/BASELINE/'chunks.json').read_bytes()).hexdigest()}
    for row in deltas:
        fingerprint=sha256((run/row['id']/'chunks.json').read_bytes()).hexdigest()
        row['chunk_fingerprint']=fingerprint
        if row['eligible'] and fingerprint not in fingerprints and len(chosen)<2:
            chosen.append(row)
            fingerprints.add(fingerprint)
    result=dict(shortlist=[r['id'] for r in chosen],candidates=deltas)
    write_json(run/'shortlist.json',result)
    return result['shortlist']


def choose(run):
    baseline, *ids = [BASELINE,*read_json(run/'shortlist.json')['shortlist']]
    from statistics import median
    all_rows = read_rows(run/'answers.jsonl')
    subset = set(read_json(run/'dev-generation-subset.json')['ids']) if (run/'dev-generation-subset.json').exists() else None
    marks = {}
    for ident in (baseline,*ids):
        rows=[r for r in all_rows if r['variant']==ident and r['phase']=='dev' and (subset is None or r['case'] in subset)]
        tokens=[r['usage']['input_tokens'] for r in rows if 'input_tokens' in r['usage']]
        marks[ident]=summarize_answers(rows) | dict(input_tokens_median=median(tokens) if tokens else None)
    cap = marks[baseline]['input_tokens_median']
    valid = [ident for ident in ids if marks[ident]['cases']==marks[baseline]['cases'] and marks[ident]['cases']>0
             and marks[ident]['hallucination'] is not None and marks[ident]['input_tokens_median'] is not None]
    if not valid:
        raise ValueError('No candidate completed the development answer benchmark')
    valid.sort(key=lambda ident:(marks[ident]['valid']<marks[ident]['cases'],
                  bool(marks[ident]['unauthorized'] or marks[ident]['wrong_version']),
                  marks[ident]['hallucination'] > marks[baseline]['hallucination'],
                  marks[ident]['answer_accuracy'] < marks[baseline]['answer_accuracy']-.02,
                  marks[ident]['input_tokens_median'] > 1.1*cap,
                  marks[ident]['hallucination'],-marks[ident]['answer_accuracy'],
                  marks[ident]['input_tokens_median'],ident))
    result=dict(baseline=baseline, finalist=valid[0], ranked=valid, gate_stage='development',paired_subset=marks)
    write_json(run/'finalist.json',result)
    return result


def paired(run):
    final = read_json(run/'finalist.json')['finalist']
    with_rerank=all((run/(ident+'-heldout-reranked')/'retrieval-summary.json').is_file() for ident in (BASELINE,final))
    lane_suffix='-heldout-reranked' if with_rerank else '-heldout'
    answers=read_json(run/'answer-summary-heldout.json')
    if all(ident+lane_suffix in answers for ident in (BASELINE,final)):
        baseline, contender=[ident+lane_suffix for ident in (BASELINE,final)]
    else:
        baseline, contender=[ident+'-heldout' for ident in (BASELINE,final)]
    issued=read_rows(run/'answers.jsonl')
    sample={ident:{r['case']:r for r in issued if r['variant']==ident and r['phase']=='heldout'}
            for ident in (baseline,contender)}
    pairs=[(r['family'],(r,sample[contender][key])) for key,r in sample[baseline].items() if key in sample[contender]]
    answer_ci=ci_by_family(pairs, lambda p: mean(int(b['score']['correct'])-int(a['score']['correct']) for a,b in p))

    def hallucination_delta(p):
        a,b=(summarize_answers([item[i] for item in p])['hallucination'] for i in (0,1))
        return (b or 0.)-(a or 0.)

    hallucination_ci=ci_by_family(pairs,hallucination_delta)
    retrieval_ids={baseline:BASELINE+lane_suffix,contender:final+lane_suffix}
    retrieval={ident:read_json(run/source/'retrieval-summary.json') for ident,source in retrieval_ids.items()}
    rows={ident:{(r['case'],r['lane']):r for r in read_rows(run/source/'retrieval.jsonl')} for ident,source in retrieval_ids.items()}
    retrieval_ci={lane:ci_by_family([(r['family'],int(rows[contender][k]['metrics']['6']['complete'])-int(r['metrics']['6']['complete']))
                                for k,r in rows[baseline].items() if k[1]==lane and r['metrics']],mean)
                  for lane in ('scoped','hybrid')}
    b,c=answers[baseline],answers[contender]
    expected_pairs=read_json(run/'manifest.json')['counters']['heldout']
    gates=dict(full_pair=len(pairs)==expected_pairs==b['valid']==c['valid']==b['cases']==c['cases'],
               critical=c['unauthorized']==0 and c['wrong_version']==0 and retrieval[contender]['unauthorized']==0,
               hallucination=c['hallucination'] is not None and b['hallucination'] is not None and c['hallucination']<=b['hallucination'],
               answer_accuracy=bool(answer_ci and answer_ci['lower']>=-.02),
               completeness=all(ci and ci['lower']>=-.02 for ci in retrieval_ci.values()),
               context_tokens=c['input_tokens_median'] is not None and b['input_tokens_median'] is not None
                    and c['input_tokens_median']<=1.1*b['input_tokens_median'],
               retrieval_latency=all(retrieval[contender]['latency_ms'][lane]['p95']<=
                    1.2*retrieval[baseline]['latency_ms'][lane]['p95'] for lane in ('scoped','hybrid')),
               measured_configured_reranker=(not read_json(run/'manifest.json')['production_reranker_configured']
                    or ('reranked' in baseline and all(r['ranking_reranker'] for r in retrieval.values()))))
    result=dict(baseline=baseline, finalist=contender, n=len(pairs), n_expected=expected_pairs,
                gate=gates, promote=all(gates.values()),
                answers=answers, retrieval=retrieval, delta95=dict(answer_accuracy=answer_ci,
                hallucination=hallucination_ci, complete_evidence=retrieval_ci))
    write_json(run/'paired-results.json',result)
    return result


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--run-id',required=True)
    p.add_argument('--phase',choices=('shortlist','choose','paired'),required=True)
    args=p.parse_args()
    from src.storage import identifier
    run=ROOT/'.runtime'/'kb-chunking-eval'/identifier(args.run_id)
    result={'shortlist':screen,'choose':choose,'paired':paired}[args.phase](run)
    print(json.dumps(result,ensure_ascii=True,indent=2))


if __name__=='__main__':
    main()
