"""Static checks for the live quality suite; never calls a model."""

import json
from pathlib import Path

from src.evals import load_cases

ROOT = Path(__file__).resolve().parents[1]
SUITE = ROOT / 'config/benchmarks/live-quality-v1.json'
FIXTURES = ROOT / 'KB/live-eval'


def test_live_suite_loads_and_has_unique_ids():
    cases = load_cases(SUITE)
    assert len(cases) == 25
    ids = [case['id'] for case in cases]
    assert len(ids) == len(set(ids))


def test_every_live_case_has_positive_ground_truth():
    for case in load_cases(SUITE):
        expect = case['expect']
        assert expect.get('contains_all') or expect.get('regex_all'), case['id']


def test_file_cases_reference_existing_synthetic_fixtures():
    for case in load_cases(SUITE):
        name = case.get('file')
        if name:
            assert (FIXTURES / name).is_file(), (case['id'], name)


def test_clarification_cases_do_not_require_a_file():
    for case in load_cases(SUITE):
        if case['category'] == 'clarification':
            assert case.get('no_file') is True, case['id']


def test_cases_cover_the_expected_categories():
    categories = {}
    for case in load_cases(SUITE):
        categories[case['category']] = categories.get(case['category'], 0) + 1
    assert categories == {'file': 10, 'rag': 5, 'clarification': 5, 'report': 5}


def test_wrapped_case_file_is_supported(tmp_path):
    wrapped = tmp_path / 'wrapped.json'
    wrapped.write_text(json.dumps({'version': 'x', 'cases': [
        {'id': 'one', 'request': 'q', 'expect': {'contains_all': ['a']}}]}), encoding='utf-8')
    assert load_cases(wrapped)[0]['id'] == 'one'