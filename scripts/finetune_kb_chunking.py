"""Run a frozen, stratified generation subset without recharging the baseline."""

import argparse
from pathlib import Path
from random import Random
import sys
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parent))
import eval_kb_chunking as bench
from src.config import get_settings
from src.storage import identifier


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--run-id', required=True)
    p.add_argument('--prior-run', action='append', default=[])
    p.add_argument('--role', default='main', choices=('main','analyst'))
    args=p.parse_args()
    run=bench.ROOT/'.runtime'/'kb-chunking-eval'/identifier(args.run_id)
    selected=bench.read_json(run/'shortlist.json')['shortlist']
    if not selected:
        raise RuntimeError('No development shortlist is available')
    cases=bench.read_json(run/'dataset.json')['cases']
    dev=[c for c in cases if c['split']=='dev']
    rng=Random(42)
    families=sorted({c['family'] for c in dev})
    ids=set()
    for family in families:
        rows=[c for c in dev if c['family']==family]
        for group in ('single','version','cross_clause','refusal'):
            choices=[c['id'] for c in rows if c['category']==group or (group=='refusal' and c['status']!='answer')]
            ids.add(rng.choice(choices))
    bench.write_json(run/'dev-generation-subset.json',dict(ids=sorted(ids),families=families,
                            strategy='one seeded case per family for single, version, cross-clause and refusal'))
    read_rows=bench.read_rows

    def subset_rows(path):
        rows=read_rows(path)
        return [row for row in rows if row['case'] in ids] if path.name=='retrieval.jsonl' else rows

    with patch.object(bench,'read_rows',subset_rows):
        bench.generation(run,[bench.BASELINE,*selected],cases,get_settings(),'dev',args.role,
                         [run.parent/identifier(name) for name in args.prior_run])


if __name__=='__main__':
    main()
