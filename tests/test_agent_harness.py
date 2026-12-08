"""Static contracts for the reproducible Agent harness."""

from scripts.agent_harness import manifest_for, safe_name, sha256_json, summary_rows


def _config():
    return {'version': 'test', 'mode': 'stub', 'case_limit': 2, 'variants': ['legacy', 'seven'],
            'repeat': 1, 'max_tokens': 1000, 'timeout_seconds': 10}


def _cases():
    return [{'id': 'a', 'category': 'metric', 'family': 'f', 'split': 'development'},
            {'id': 'b', 'category': 'sql', 'family': 'f', 'split': 'development'}]


def test_manifest_records_reproducibility_fields():
    config = _config()
    cases = _cases()
    jobs = [(0, cases[0], 'legacy'), (0, cases[0], 'seven')]
    manifest = manifest_for(config, cases, jobs)
    assert manifest['schema'] == 'agent-harness-v1'
    assert manifest['dataset_sha256'] == sha256_json(cases)
    assert manifest['config_sha256'] == sha256_json(config)
    assert manifest['cases'] == ['a', 'b']
    assert len(manifest['jobs']) == 2
    assert len(manifest['source_fingerprint']) == 64


def test_summary_keeps_planned_denominator_for_missing_attempts():
    manifest = {'jobs': [{'variant': 'legacy'}, {'variant': 'seven'}], 'variants': ['legacy', 'seven']}
    summary = summary_rows([], manifest)
    assert summary['overall']['planned'] == 2
    assert summary['overall']['executed'] == 0
    assert summary['overall']['not_run'] == 2
    assert summary['by_variant']['legacy']['planned'] == 1


def test_safe_name_is_filesystem_safe():
    assert safe_name('1:a/b') == '1_a_b'