"""Static contracts for the complex ablation suite; SQL truth is checked separately."""

from src.acceptance_suite import complex_ablation_cases


def test_complex_suite_has_five_unique_cases():
    cases = complex_ablation_cases()
    assert len(cases) == 5
    assert len({case['id'] for case in cases}) == 5
    assert all(case['category'] == 'complex_report' for case in cases)


def test_each_complex_case_names_its_metric_keys_and_policy_anchor():
    for case in complex_ablation_cases():
        assert case['sql'].strip().lower().startswith(('select', 'with'))
        assert 'insert' not in case['sql'].lower() and 'delete' not in case['sql'].lower()
        assert case['report_contains'] and case['policy_anchors']
        assert '2025-B' in case['request']
        for key in case['report_contains']:
            assert key in case['request'] or key in case['fact'] or key in case['title'] or key.isdigit() or key in {'SP', 'RJ', 'delivered', 'cancelled'}
