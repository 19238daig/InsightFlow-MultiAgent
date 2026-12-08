"""Common assertions, aggregations and read-only quality report schema."""

from collections import Counter, defaultdict
from decimal import Decimal
import math
from pathlib import Path
import re
from typing import Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, ValidationError

SCORING_VERSION = 'quality-v1-bound-facts'
QUALITY_SCOPE = 'synthetic_quality_evaluation'


def policy_fact_present(answer: str, contract: dict) -> bool:
    """Require an affirmative assertion of the expected subject/value relation."""
    subject = '|'.join(re.escape(term) for term in contract['subject'])
    value = '|'.join(re.escape(term) for term in contract['value'])
    decoys = '|'.join(re.escape(term) for term in contract.get('contradictions', ()))
    compact = re.sub(r'[*_`\s]+', '', answer)
    positive = re.compile(rf'(?:{subject})(?:[:：]|为|是|按|采用|按照|以|实行)+(?:每|自然)?(?:{value})(?:统计|对账|核算|计算|进行|执行|汇总|为周期|[,，。；;、/）)]|$)')
    negative = re.compile(rf'(?:不(?:是|为|按|采用|实行)|并非|无需按|非)(?:每|自然)?(?:{value})')
    conflict = re.compile(rf'(?:{subject})(?:[:：]|为|是|按|采用|按照|以|实行)+(?:每|自然)?(?:{decoys})') if decoys else None
    for sentence in re.split(r'[。！？.!?；;\n]', compact):
        if re.search(subject,sentence) and (negative.search(sentence) or (conflict and conflict.search(sentence))):
            return False
    if positive.search(compact):
        return True
    # Also permit normal policy wording such as “按季度对账”.
    return bool(contract.get('actions') and re.search(
        rf'(?:按|按照|采用|以)(?:每|自然)?(?:{value})(?:为周期)?(?:完成|进行)?(?:' +
        '|'.join(re.escape(term) for term in contract['actions']) + ')', compact)
        and not negative.search(compact))


def report_period_facts_present(answer: str, expected: dict, tolerance: str = '.005') -> bool:
    """Bind each reported percentage to its stated period and comparison."""
    if len(expected)!=2 or any(value is None for value in expected.values()):
        return False
    compact=re.sub(r'\s+', '',answer)
    matches=defaultdict(list)
    for year,value in re.findall(r'(?<!\d)(\d{4})年(?:的?运费占比|的?占比)?(?:为|是|[:：])([+-]?\d+(?:\.\d+)?)[%％]',compact):
        matches[int(year)].append(Decimal(value))
    if any(not matches[int(year)] or any(abs(actual-Decimal(str(value)))>Decimal(tolerance) for actual in matches[int(year)])
           for year,value in expected.items()):
        return False
    a,b=(Decimal(str(value)) for _,value in sorted(expected.items()))
    expected_word='持平' if a==b else '上升' if a<b else '下降'
    directions=set(re.findall(r'(?:两年占比|较上年|同比)(持平|上升|下降|未变化|不变)',compact))
    normalized={'持平' if word in {'不变','未变化'} else word for word in directions}
    return normalized=={expected_word}


def fraction(numerator: int, denominator: int) -> dict:
    return dict(numerator=numerator, denominator=denominator, value=numerator/denominator if denominator else None)


def percentile(values, q):
    sorted_values = sorted(value for value in values if value is not None)
    return sorted_values[max(0, math.ceil(len(sorted_values)*q)-1)] if sorted_values else None


def summarize_agent(rows: list[dict], planned: int) -> dict:
    by_family = defaultdict(list)
    repeat_groups = defaultdict(dict)
    for row in rows:
        by_family[row['category']].append(row)
        repeat_groups[row['variant'],row['case_id']][row['repetition']] = row['passed']
    repeated = [group for group in repeat_groups.values() if set(group) == {0,1,2}]
    passed = sum(bool(row['passed']) for row in rows)
    followups = [row for row in rows if row.get('multi_turn')]
    clarifications = [row for row in rows if row['category'] == 'clarification']
    telemetry = [phase['telemetry'] for row in rows for phase in row.get('phases', ())]
    observed_tokens = sum(t['total_tokens'] or 0 for t in telemetry)
    observed_calls = sum(t['model_calls'] for t in telemetry)
    missing = sum(t['unreported_calls'] for t in telemetry)
    costs = [t.get('cost_usd') for t in telemetry]
    prices_complete = all(t.get('cost_status') in {'estimate','no_model_calls'} for t in telemetry)
    return dict(planned=planned,executed=len(rows),not_run=max(0,planned-len(rows)),passed=passed,
                success=fraction(passed,len(rows)),coverage=fraction(len(rows),planned),
                multi_turn=fraction(sum(r['passed'] for r in followups),len(followups)),
                clarification=fraction(sum(r['passed'] for r in clarifications),len(clarifications)),
                pass3=fraction(sum(all(group.values()) for group in repeated),len(repeated)),
                repeat_groups_started=len(repeat_groups),
                variants={name:fraction(sum(r['passed'] for r in rows if r['variant']==name),
                                       sum(r['variant']==name for r in rows)) for name in sorted({r['variant'] for r in rows})},
                categories={k:fraction(sum(r['passed'] for r in group),len(group)) for k,group in sorted(by_family.items())},
                latency_seconds={k:{'p50':percentile([r['latency_seconds'] for r in group],.5),
                                    'p95':percentile([r['latency_seconds'] for r in group],.95),
                                    'samples':sum(r['latency_seconds'] is not None for r in group)}
                                 for k,group in (('all',rows),('passed',[r for r in rows if r['passed']]))},
                timed_out=sum(any(p.get('timed_out') for p in r.get('phases', ())) for r in rows),
                observed_tokens=observed_tokens if any(t['total_tokens'] is not None for t in telemetry) else None,
                usage_coverage=fraction(observed_calls-missing,observed_calls), observed_model_calls=observed_calls,
                tokens_per_success=observed_tokens/passed if passed and telemetry and not missing and rows and
                                   all(r.get('phases') for r in rows) else None,
                cost_usd_per_success=sum(costs)/passed if passed and all(r.get('phases') for r in rows) and
                                     prices_complete and costs and all(c is not None for c in costs) else None,
                failure_codes=dict(Counter(code for r in rows for code in r.get('failure_codes', ()))))


class QualityMetric(BaseModel):
    model_config = ConfigDict(extra='forbid', allow_inf_nan=False)
    group: Literal['agent', 'reliability', 'rag']
    mode: Literal['offline_worker_stub', 'fault_test', 'offline_hybrid', 'offline_scoped', 'historical', 'live']
    key: str = Field(pattern=r'^[a-z][a-z0-9_]{1,63}$')
    value: float | None = Field(ge=0)
    unit: Literal['ratio', 'seconds', 'tokens', 'count', 'usd', 'ms']
    numerator: int | None = Field(default=None, ge=0)
    denominator: int | None = Field(default=None, ge=0)


class QualityReport(BaseModel):
    model_config = ConfigDict(extra='forbid')
    version: Literal['quality-report-v1']
    scope: Literal['synthetic_quality_evaluation']
    run_id: str = Field(pattern=r'^[a-zA-Z0-9_-]{1,64}$')
    started_at: AwareDatetime
    implementation_fingerprint: str = Field(pattern=r'^[a-f0-9]{64}$')
    dataset_fingerprint: str = Field(pattern=r'^[a-f0-9]{64}$')
    stages: dict[Literal['scoring','agent','reliability','rag','publication'],
                 Literal['passed','failed','partial','not_run']]
    metrics: list[QualityMetric] = Field(max_length=160)


def quality_reports(directory: Path) -> list[dict]:
    items = []
    for path in sorted(directory.glob('quality-*/summary.json'), reverse=True)[:30]:
        try:
            if path.stat().st_size <= 100_000:
                items.append(QualityReport.model_validate_json(path.read_bytes()).model_dump(mode='json'))
        except (OSError, ValueError, ValidationError):
            continue
    return sorted(items,key=lambda item:item['started_at'],reverse=True)
