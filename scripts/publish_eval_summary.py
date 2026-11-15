"""Export aggregate-only synthetic experiment evidence; no secrets/raw prompts."""
import json
from pathlib import Path
import statistics
import sys
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))


def main():
    destination=ROOT/'config/benchmarks/results'; destination.mkdir(parents=True,exist_ok=True)
    published=[]
    for path in (ROOT/'.runtime/full-evaluations').glob('*/manifest.json'):
        root=path.parent
        if not (root/'results.jsonl').exists(): continue
        manifest=json.loads(path.read_text(encoding='utf-8'))
        rows=[json.loads(line) for line in (root/'results.jsonl').read_text(encoding='utf-8').splitlines() if line.strip()]
        summary=json.loads((root/'summary.json').read_text()) if (root/'summary.json').exists() else None
        groups=[]
        def usage(row):
            workspace=root/f'{row["repetition"]}-{row["case_id"]}-{row["variant"]}'
            tokens=calls=0
            for events in workspace.glob('state/tasks/*.events.jsonl'):
                for line in events.read_text(encoding='utf-8').splitlines():
                    event=json.loads(line)
                    if event.get('type')=='model_usage':
                        tokens+=event.get('usage',{}).get('total_tokens') or 0
                        calls+=1
            return tokens,calls
        for variant in manifest['variants']:
            selected=[r for r in rows if r['variant']==variant]
            durations=sorted(r['latency_seconds'] for r in selected)
            import math
            groups.append(dict(variant=variant,samples=len(selected),passed=sum(r['passed'] for r in selected),
                p50_seconds=round(statistics.median(durations),3) if durations else None,
                p95_seconds=durations[max(0,math.ceil(len(durations)*.95)-1)] if durations else None,
                actual_reported_tokens=sum(usage(r)[0] for r in selected),
                model_calls=sum(usage(r)[1] for r in selected)))
        document=dict(version='synthetic-live-v1',run_id=root.name,started_at=manifest['started_at'],
            scope='synthetic_cases_only',implementation_fingerprint=manifest['implementation_fingerprint'],
            source_unchanged=(summary or {}).get('source_unchanged'),
            requested_case_ids=manifest['case_ids'],repetitions=manifest['repetitions'],
            complete=summary is not None,budget=(summary or {}).get('budget'),groups=groups,
            note='Small diagnostic sample. Compare only identical case sets, model options and implementation fingerprints. Not 100-case model accuracy.')
        (destination/(root.name+'.json')).write_text(json.dumps(document,indent=2),encoding='utf-8')
        published.append(root.name)
    print('Exported aggregate-only synthetic runs:',len(published))


if __name__=='__main__':main()
