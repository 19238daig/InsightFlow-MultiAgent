"""Run the synthetic portfolio acceptance suite or preview the live comparison matrix."""

import argparse
from collections import Counter, defaultdict
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import platform
import subprocess
import sys
from uuid import uuid4
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.build_info import source_fingerprint


MANIFEST = ROOT / 'config/benchmarks/portfolio-v1.json'


def preview_live(manifest):
    from src.acceptance_suite import business_cases, regional_workflow_case

    available = {case['id']: case for case in [*business_cases(), regional_workflow_case()]}
    requested = set(manifest['live_cases'])
    if requested - available.keys() or len(requested) != len(manifest['live_cases']):
        raise ValueError('Invalid live case list')
    selected = [case for key, case in available.items() if key in requested]
    return dict(status='planned_only', paid_model_calls=0, variants=manifest['live_variants'],
                planned_runs=len(selected) * len(manifest['live_variants']),
                maximum_followup_runs=sum(bool(case.get('followup')) for case in selected) * len(manifest['live_variants']),
                case_set_sha256=hashlib.sha256(json.dumps(selected, sort_keys=True, ensure_ascii=False).encode()).hexdigest(),
                cases=[dict(id=case['id'], category=case['category'], followup=bool(case.get('followup')))
                       for case in selected])


def test_results(xml_path):
    results = defaultdict(list)
    if xml_path.is_file():
        for element in ET.parse(xml_path).iter('testcase'):
            name = (element.get('classname', '').split('.')[-1], element.get('name'))
            status = next((tag for tag in ('error', 'failure', 'skipped') if element.find(tag) is not None), 'passed')
            results[name].append(dict(status=status, seconds=round(float(element.attrib['time']), 3)))
    return results


def score_cases(cases, results):
    rows = []
    for case in cases:
        path, test = case['test'].split('::', 1)
        recorded = results.get((Path(path).stem, test), [])
        status = next((item for item in ('error', 'failure', 'skipped', 'passed')
                       if any(row['status'] == item for row in recorded)), 'not_run')
        rows.append(dict(id=case['id'], group=case['group'], mode=case['mode'], status=status,
                         pytest_seconds=recorded[0]['seconds'] if len(recorded) == 1 else None))
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--demo-only', action='store_true', help='Only run the synthetic Feishu report demonstration.')
    mode.add_argument('--live-plan', action='store_true', help='Print the real-model comparison matrix without calling a model.')
    args = parser.parse_args()
    manifest_bytes = MANIFEST.read_bytes()
    manifest = json.loads(manifest_bytes)
    if args.live_plan:
        print(json.dumps(preview_live(manifest), indent=2))
        return 0

    selected = [case for case in manifest['cases'] if not args.demo_only or case['id'] == 'feishu-olist-end-to-end']
    output = ROOT / '.runtime' / 'portfolio-acceptance' / uuid4().hex
    output.mkdir(parents=True)
    xml_path = output / 'pytest.xml'
    fingerprint = source_fingerprint()
    files = sorted({case['test'].split('::', 1)[0] for case in selected} |
                   {'tests/test_database_core.py', 'tests/test_semantic_governance.py', 'tests/test_feishu.py',
                    'scripts/verify_portfolio.py'})
    dependencies = {path: hashlib.sha256((ROOT / path).read_bytes()).hexdigest() for path in files}
    started = datetime.now(timezone.utc).isoformat()
    environment = dict(os.environ, INSIGHTFLOW_PORTFOLIO_OUTPUT=str(output), DS_TEST_POSTGRES='0',
                       API_KEY='', OPENAI_API_KEY='', DASHSCOPE_API_KEY='', BASE_URL='http://127.0.0.1:1/v1',
                       LLM_FALLBACKS='', OTEL_ENDPOINT='', OTEL_EXPORTER_OTLP_ENDPOINT='',
                       AUTO_SOURCE_ROUTER_MODEL_ENABLED='false', EMBEDDING_BACKEND='local',
                       WORKER_MODE='single', WORKFLOW_FAST_PATHS='true', WORKFLOW_V2_ENABLED='false',
                       PYTHONUTF8='1')
    command = [sys.executable, '-m', 'pytest', '-q', '-o', 'junit_family=legacy', '--tb=short',
               '--basetemp', str(output / 'workspace'), '--junitxml', str(xml_path),
               *(case['test'] for case in selected)]
    completed = subprocess.run(command, cwd=ROOT, env=environment, check=False)
    cases = score_cases(selected, test_results(xml_path))
    counts = Counter(case['status'] for case in cases)
    changed = manifest_bytes != MANIFEST.read_bytes() or fingerprint != source_fingerprint() or any(
        hashlib.sha256((ROOT / path).read_bytes()).hexdigest() != checksum for path, checksum in dependencies.items())
    demo_file = output / 'demo-evidence.json'
    summary = dict(version=manifest['version'], kind='demo' if args.demo_only else 'portfolio_suite',
                   data='synthetic', started_at=started, python=platform.python_version(), platform=platform.system(),
                   implementation_sha256=fingerprint, manifest_sha256=hashlib.sha256(manifest_bytes).hexdigest(),
                   test_file_sha256=dependencies, source_unchanged=not changed, planned=len(selected),
                   attempted=counts['passed'] + counts['failure'] + counts['error'], passed=counts['passed'],
                   failures=counts['failure'], errors=counts['error'], skipped=counts['skipped'],
                   not_run=counts['not_run'], pytest_returncode=completed.returncode, paid_model_calls=0,
                   live_comparison='not_run', cases=cases,
                   demo=json.loads(demo_file.read_text(encoding='utf-8')) if demo_file.exists() else None)
    (output / 'summary.json').write_text(json.dumps(summary, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(f"{summary['passed']}/{len(selected)} passed. Evidence: {output.relative_to(ROOT)}", flush=True)
    return int(changed or completed.returncode != 0 or counts['passed'] != len(selected) or not demo_file.exists())


if __name__ == '__main__':
    raise SystemExit(main())
