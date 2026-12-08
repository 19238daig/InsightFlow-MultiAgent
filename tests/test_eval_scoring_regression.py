"""Regression guards for evaluation scoring.

The SQL oracle must be bound to the requested metric. A decoy number that
happens to equal the oracle value must not make a wrong answer pass.
"""

from src.business_evals import score_scalar


def test_bound_metric_rejects_decoy_number_equal_to_oracle():
    task = {'status': 'succeeded', 'final_response': '目标指标为 99，另有一个无关数字 12。'}
    failures = score_scalar(task, [12], metric_key='delivered_item_gmv',
                            metrics={'delivered_item_gmv': 99})
    assert any('不一致' in item for item in failures), failures


def test_bound_metric_accepts_answer_that_carries_the_bound_value():
    task = {'status': 'succeeded', 'final_response': '已交付商品成交额为 12 BRL。'}
    failures = score_scalar(task, [12], metric_key='delivered_item_gmv',
                            metrics={'delivered_item_gmv': 12})
    assert failures == [], failures


def test_bound_metric_requires_binding_when_key_is_missing():
    task = {'status': 'succeeded', 'final_response': '结果为 12。'}
    failures = score_scalar(task, [12], metric_key='delivered_item_gmv', metrics={})
    assert any('缺少目标指标绑定' in item for item in failures), failures


def test_bound_metric_rejects_answer_without_the_bound_value():
    task = {'status': 'succeeded', 'final_response': '结果约为 13。'}
    failures = score_scalar(task, [12], metric_key='delivered_item_gmv',
                            metrics={'delivered_item_gmv': 12})
    assert any('未包含目标指标值' in item for item in failures), failures


def test_unbound_scalar_keeps_legacy_contract():
    task = {'status': 'succeeded', 'final_response': '合计 96478。'}
    assert score_scalar(task, [96478]) == []
    assert score_scalar(task, [96479])


def test_clarification_rejects_unrelated_question():
    from scripts.eval_full import score

    case = {'category': 'clarification', 'required_concepts': [['收入', '营收'], ['成本']]}
    result = {'status': 'waiting_user', 'final_response': '你喜欢什么颜色？'}
    failures = score(object(), None, result, case, None)
    assert failures, 'A clarification case must not pass on an unrelated question'
    assert all(item.startswith('缺少澄清项：') for item in failures), failures


def test_clarification_accepts_answer_with_required_concepts():
    from scripts.eval_full import score

    case = {'category': 'clarification', 'required_concepts': [['收入', '营收'], ['成本']]}
    result = {'status': 'waiting_user', 'final_response': '请补充收入和成本数据。'}
    assert score(object(), None, result, case, None) == []