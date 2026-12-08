import hashlib
import json

from scripts.eval_full import prepare
from scripts.product_comparison import publish, quality_gate
from scripts.verify_portfolio import MANIFEST, preview_live
from src.acceptance_suite import business_cases, regional_workflow_case
from src.config import Settings
from src.storage import Store


def test_product_rag_includes_policy_in_selected_files(tmp_path):
    store = Store(Settings(_env_file=None, workspace=tmp_path, db_enabled=False,
                           platform_enabled=False, embedding_backend='local'))
    sid = store.new_session('synthetic')['session_id']
    case = next(case for case in business_cases() if case['id'] == 'rag-4')
    file_ids = prepare(store, case, sid, bind_rule=True)
    assert {store.get_file(fid, sid)['name'] for fid in file_ids} == {'sales.csv', 'rules.md'}


def test_preview_matches_product_case_fingerprint():
    manifest = json.loads(MANIFEST.read_text(encoding='utf-8'))
    selected = [case for case in [*business_cases(), regional_workflow_case()]
                if case['id'] in manifest['live_cases']]
    digest = hashlib.sha256(json.dumps(selected, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    assert preview_live(manifest)['case_set_sha256'] == digest


def test_quality_gate_requires_complete_pairs_required_cases_and_same_source():
    manifest = json.loads(MANIFEST.read_text(encoding='utf-8'))
    cases = [dict(case_id=case_id, variant=variant, status='passed')
             for case_id in manifest['live_cases'] for variant in manifest['live_variants']]
    for row in cases:
        if row['variant'] == 'legacy' and row['case_id'] in {'report-0', 'report-3'}:
            row['status'] = 'failed'
    assert quality_gate(cases, source_unchanged=True)['passed']
    assert not quality_gate(cases, source_unchanged=False)['passed']
    row = next(row for row in cases if row['case_id'] == 'rag-4' and row['variant'] == 'legacy')
    row['status'] = 'failed'
    assert 'rag-4' in quality_gate(cases, source_unchanged=True)['required_cases_missing']
    row['status'] = 'passed'
    cases[-1]['status'] = 'not_run'
    assert not quality_gate(cases, source_unchanged=True)['passed']


def test_comparison_separates_shared_success_from_fast_failures(tmp_path):
    jobs = [dict(repetition=0, case_id=case_id, variant=variant)
            for case_id in ['good', 'fast_failure'] for variant in ['legacy', 'seven']]
    rows = [{**job, 'passed': job['case_id'] == 'good', 'failures': [],
             'latency_seconds': seconds}
            for job, seconds in zip(jobs, [3.0, 4.0, 9.0, 0.1])]
    manifest = dict(routing_mode='product_worker', case_set_sha256='test', planned_order=jobs,
                    variants=['legacy', 'seven'])

    evidence = publish(tmp_path, manifest, rows, None)

    assert len(evidence['pairs']) == 2
    assert evidence['common_success'] == {'samples': 1, 'median_seconds_seven_minus_legacy': 1.0}
