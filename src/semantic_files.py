"""The wine pilot uses a file binding and a different business grain from Olist."""
from decimal import Decimal, InvalidOperation
from functools import lru_cache
import json
import re

from src.data import DataService
from src.schemas import AnalysisResult
from src.semantic_catalog import DIRECTORY, digest
from src.storage import StoreError


@lru_cache(maxsize=1)
def wine_bundle():
    return json.loads((DIRECTORY / 'wine-v1.json').read_text(encoding='utf8'))


def wine_question(request):
    text = re.sub(r'[\s。！!？?，,]', '', request.casefold())
    text = re.sub(r'^(?:请问|请|帮我|查询|计算)+', '', text)
    text = re.sub(r'(?:只给|仅返回)(?:最终)?(?:结论|结果|答案)$', '', text)
    matched = re.fullmatch(r'(白葡萄酒|红葡萄酒)(?:的)?平均ph(?:值)?(?:为多少|是多少|多少)?', text)
    return matched[1] if matched else None


def wine_scalar_binding(task, store):
    if (len(task.file_ids) != 1 or task.database_source_ids or task.analysis_ids or task.expected_outputs
            or (task.parent_task_id and not task.constraints.get('source_choice'))
            or task.constraints.get('report_revision')):
        return None
    label = wine_question(task.request)
    if not label:
        return None
    bundle = wine_bundle()
    dataset = store.get_file(task.file_ids[0], task.session_id)
    if dataset['source'] != 'kb' or dataset['name'] != bundle['bindings'][label]:
        return None
    return label, dataset


def run_wine_scalar(task, store, event, cancel_check, binding):
    label, dataset = binding
    event('agent_assigned', '按葡萄酒样本口径计算平均 pH', role='main', target='analyst')
    values = _wine_values(task, store, dataset)
    value = sum(values, Decimal(0)) / len(values)
    metric = _metric('mean')
    return _publish(task, store, cancel_check, [dataset], {metric['id']: str(value)},
                    {metric['id']: {**metric, 'source_file_id': dataset['file_id'], 'source_sha256': dataset['hash']}},
                    f'{label}的平均 pH 值为 {value:.3f}。')


def _wine_values(task, store, dataset):
    column = wine_bundle()['metric']['column']
    frame = DataService(store).read_table(dataset['file_id'], task.session_id)
    if list(frame.columns).count(column) != 1:
        raise StoreError('葡萄酒数据缺少唯一的 pH 列。', 422, 'semantic_wine_mapping')
    try:
        values = [Decimal(str(value)) for value in frame[column].dropna()]
        if not values or any(not value.is_finite() or not 0 <= value <= 14 for value in values):
            raise ValueError
    except (InvalidOperation, ValueError):
        raise StoreError('pH 列没有有效数值，或存在超出 0–14 的值。', 422, 'semantic_wine_values') from None
    return values


def _metric(operation):
    bundle = wine_bundle()
    return {**bundle['metric'], 'operation': operation, 'file_semantic_release': bundle['id'],
            'release_sha256': digest(bundle)}


def _publish(task, store, cancel_check, datasets, metrics, definitions, answer):
    if cancel_check():
        raise InterruptedError('Wine metric cancelled')
    analysis = store.save_analysis(AnalysisResult(task_id=task.task_id, session_id=task.session_id,
        input_versions={dataset['file_id']: dataset['hash'] for dataset in datasets}, metrics=metrics,
        metric_definitions=definitions))
    if store.settings.sse_stream_enabled:
        from src.task_stream import best_effort_publish
        best_effort_publish(store, task.task_id, 'verified_answer_segment', text=answer, verified=True)
    return dict(status='completed', final_response=answer, analysis_ids=[analysis.analysis_id],
                report_ids=[], execution_mode='semantic_file', tool_calls=0)


WINE_COMPARE_QUESTION = '红、白葡萄酒的平均 pH 相差多少？'


def wine_distribution_question(label):
    return f'{label} pH 的中位数和四分位数是多少？'


def run_wine_followup(task, store, event, cancel_check):
    request = task.request
    bindings = wine_bundle()['bindings']
    expected = (list(bindings) if request == WINE_COMPARE_QUESTION else
                [label for label in bindings if request == wine_distribution_question(label)])
    if not expected or task.database_source_ids or task.analysis_ids or task.expected_outputs:
        return None
    if len(task.file_ids) != len(expected):
        return None
    files = [store.get_file(fid, task.session_id) for fid in task.file_ids]
    indexes = {f['name']: f for f in files if f['source'] == 'kb'}
    if set(indexes) != {bindings[label] for label in expected}:
        return None
    event('agent_assigned', '按葡萄酒样本口径计算 pH', role='main', target='analyst')
    values = {label: _wine_values(task, store, indexes[bindings[label]]) for label in expected}
    metric = _metric('quantile' if len(expected) == 1 else 'mean_difference')
    if len(expected) == 1:
        label = expected[0]
        ordered = sorted(values[label])
        quantiles = []
        for numerator in (1, 2, 3):
            position = Decimal(numerator * (len(ordered) - 1)) / 4
            index = int(position)
            quantiles.append(ordered[index] + (ordered[min(index + 1, len(ordered) - 1)] - ordered[index])
                             * (position - index))
        low, median, high = quantiles
        metrics = dict(wine_ph_q1=str(low), wine_ph_median=str(median), wine_ph_q3=str(high))
        metric['definition'] = '对有效 pH 值排序，按 (样本数 − 1) × 分位数在相邻样本间线性插值。'
        answer = f'{label} pH 的中位数为 {median:.3f}，第一四分位数为 {low:.3f}，第三四分位数为 {high:.3f}。'
    else:
        means = {label: sum(items, Decimal(0)) / len(items) for label, items in values.items()}
        gap = means['红葡萄酒'] - means['白葡萄酒']
        metrics = dict(wine_ph_gap=str(gap))
        metric['definition'] = '分别对红、白葡萄酒的有效 pH 样本求等权平均，差值按红葡萄酒减白葡萄酒计算。'
        answer = (f'红葡萄酒的平均 pH 比白葡萄酒{"高" if gap > 0 else "低"} {abs(gap):.3f}。' if gap
                  else '红、白葡萄酒的平均 pH 相同。')
    definitions = {metric_id: {**metric, 'id': metric_id} for metric_id in metrics}
    return _publish(task, store, cancel_check, files, metrics, definitions, answer)
