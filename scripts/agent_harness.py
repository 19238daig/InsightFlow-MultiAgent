"""Reproducible Agent experiment harness.

Compared with a one-off eval script, this harness freezes the case order,
records a manifest (source/config/data/model/prompt fingerprints), appends one
JSONL row per attempt, archives a retrieval/timing trace, and resumes without
re-running completed attempts.

Usage:
  .venv/Scripts/python.exe scripts/agent_harness.py --config config/benchmarks/harness-ablation.json --dry-run
  .venv/Scripts/python.exe scripts/agent_harness.py --config config/benchmarks/harness-ablation.json
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def sha256_json(value) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False,
                                     default=str).encode()).hexdigest()


def load(path: Path) -> dict:
    return json.loads(path.read_text(encoding='utf-8'))


def dump(path: Path, value) -> None:
    temporary = path.with_suffix(path.suffix + '.tmp')
    temporary.write_text(json.dumps(value, indent=2, ensure_ascii=False, default=str) + '\n',
                         encoding='utf-8')
    temporary.replace(path)


def safe_name(value: str) -> str:
    return ''.join(ch if ch.isalnum() or ch in '-_.' else '_' for ch in value)


def manifest_for(config: dict, cases: list[dict], jobs: list) -> dict:
    from src.build_info import source_fingerprint
    from src.config import get_settings

    settings = get_settings()
    return {
        'schema': 'agent-harness-v1',
        'started_at': datetime.now(timezone.utc).isoformat(),
        'source_fingerprint': source_fingerprint(),
        'dataset_sha256': sha256_json(cases),
        'config_sha256': sha256_json(config),
        'cases': [case['id'] for case in cases],
        'jobs': [{'repetition': repetition, 'case_id': case['id'], 'variant': variant}
                 for repetition, case, variant in jobs],
        'variants': config['variants'],
        'repeat': config['repeat'],
        'mode': config.get('mode', 'stub'),
        'max_tokens': config.get('max_tokens'),
        'timeout_seconds': config.get('timeout_seconds'),
        'force_workflow': bool(config.get('force_workflow')),
        'per_task_tokens': int(config.get('per_task_tokens') or 80000),
        'per_task_calls': int(config.get('per_task_calls') or 16),
        'models': {role: getattr(settings, f'{role}_model') for role in ('main', 'analyst', 'report')},
        'prompt_version': config.get('prompt_version') or settings.prompt_version or 'default',
    }


def write_trace(run_dir: Path, row: dict) -> None:
    directory = run_dir / 'traces'
    directory.mkdir(exist_ok=True)
    payload = {key: row.get(key) for key in
               ('attempt_id', 'case_id', 'variant', 'repetition', 'passed', 'failure_codes',
                'latency_seconds', 'phases', 'telemetry', 'retrieval_trace', 'task_id', 'session_id')}
    dump(directory / f'{safe_name(row["attempt_id"])}.json', payload)


def summary_rows(rows: list[dict], manifest: dict) -> dict:
    from collections import Counter
    from src.quality_eval import summarize_agent

    planned = Counter(job['variant'] for job in manifest['jobs'])
    return dict(
        overall=summarize_agent(rows, len(manifest['jobs'])),
        by_variant={variant: summarize_agent([row for row in rows if row['variant'] == variant],
                                             planned[variant])
                    for variant in manifest['variants']},
    )


def render(manifest: dict, summary: dict, rows: list[dict], run_dir: Path, stop) -> str:
    lines = [
        '# Agent Harness 运行报告', '',
        f'- 运行目录：`{run_dir.relative_to(ROOT)}`',
        f'- 模式：{manifest["mode"]}',
        f'- 用例：{len(manifest["cases"])} 条；计划尝试：{len(manifest["jobs"])} 次',
        f'- 变体：{", ".join(manifest["variants"])}；重复：{manifest["repeat"]}',
        f'- 源码指纹：`{manifest["source_fingerprint"]}`',
        f'- 数据指纹：`{manifest["dataset_sha256"]}`',
        f'- 配置指纹：`{manifest["config_sha256"]}`',
        f'- Prompt 版本：{manifest["prompt_version"]}',
        f'- 停止原因：{stop or "completed"}', '',
        '## 汇总', '',
        '| 变体 | 计划 | 执行 | 通过 | 通过率 | P50 | P95 | 每成功任务 Token |',
        '| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |',
    ]
    for variant in manifest['variants']:
        item = summary['by_variant'].get(variant)
        if not item:
            continue
        rate = item['success']['value']
        lines.append(
            f"| {variant} | {item['planned']} | {item['executed']} | {item['passed']} | "
            f"{'—' if rate is None else f'{rate:.1%}'} | "
            f"{item['latency_seconds']['all']['p50']} | {item['latency_seconds']['all']['p95']} | "
            f"{item['tokens_per_success']} |")
    overall = summary['overall']
    lines += ['', f"总体：{overall['passed']}/{overall['executed']} 通过，"
                  f"未执行 {overall['not_run']} 次。", '',
              '## 失败尝试', '',
              '| 尝试 | 用例 | 变体 | 失败码 | 耗时 |', '| --- | --- | --- | --- | ---: |']
    for row in rows:
        if row.get('passed'):
            continue
        lines.append(f"| {row['attempt_id']} | {row['case_id']} | {row['variant']} | "
                     f"{';'.join(row.get('failure_codes') or []) or '—'} | {row.get('latency_seconds')} |")
    if all(row.get('passed') for row in rows):
        lines.append('| — | — | — | 无失败 | — |')
    lines += ['', '## 已知局限', '',
              '- 结果为合成用例；模型随机性可能导致重复运行差异。',
              '- 未执行或 Token 缺测的条目按缺测记录。',
              '- 不能从本报告外推真实业务收益。', '']
    return '\n'.join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config', type=Path, default=ROOT / 'config/benchmarks/harness-ablation.json')
    parser.add_argument('--run-id', default=datetime.now().strftime('%Y%m%d-%H%M%S'))
    parser.add_argument('--dry-run', action='store_true')
    parser.add_argument('--allow-code-change', action='store_true',
                        help='Resume even if the source fingerprint changed')
    args = parser.parse_args()

    config = load(args.config)
    from scripts.eval_full import comparison_jobs
    from scripts.eval_quality import select_cases
    from src.acceptance_suite import business_cases, complex_ablation_cases, regional_workflow_case

    all_cases = [*business_cases(), regional_workflow_case(), *complex_ablation_cases()]
    if config.get('case_ids'):
        by_id = {case['id']: case for case in all_cases}
        missing = [case_id for case_id in config['case_ids'] if case_id not in by_id]
        if missing:
            raise SystemExit('Unknown case ids: ' + ', '.join(missing))
        cases = [by_id[case_id] for case_id in config['case_ids']]
    else:
        cases = select_cases(all_cases, int(config.get('case_limit', 24)))
    jobs = comparison_jobs(cases, config['variants'], int(config['repeat']), paired=True)
    manifest = manifest_for(config, cases, jobs)

    if args.dry_run:
        print(json.dumps({'cases': [case['id'] for case in cases],
                          'jobs': len(jobs), 'manifest': manifest}, ensure_ascii=False, indent=2))
        return 0

    run_dir = ROOT / '.runtime' / 'agent-harness' / args.run_id
    manifest_path = run_dir / 'manifest.json'
    if run_dir.exists():
        old = load(manifest_path)
        for key in ('config_sha256', 'dataset_sha256', 'jobs', 'variants', 'repeat', 'mode'):
            if old.get(key) != manifest.get(key):
                raise SystemExit(f'Existing run differs at {key}; use a new run ID')
        if (old.get('source_fingerprint') != manifest.get('source_fingerprint')
                and not args.allow_code_change):
            raise SystemExit('Source changed since this run started; pass --allow-code-change to resume')
        manifest = old
    else:
        run_dir.mkdir(parents=True, exist_ok=False)
        dump(manifest_path, manifest)
        dump(run_dir / 'cases.json', cases)
    attempts = run_dir / 'attempts.jsonl'

    rows = [json.loads(line) for line in attempts.read_text(encoding='utf-8').splitlines()] if attempts.exists() else []

    def save(row):
        with attempts.open('a', encoding='utf-8') as stream:
            stream.write(json.dumps(row, ensure_ascii=False, default=str) + '\n')
        rows.append(row)
        write_trace(run_dir, row)
        print(f"{len(rows)}/{len(jobs)} {row['attempt_id']} {'PASS' if row.get('passed') else 'FAIL'}",
              flush=True)

    from scripts.quality_worker import run_workers
    from src.config import get_settings

    mode = 'live' if config.get('mode') == 'live' else 'offline_worker_stub'
    source = get_settings() if mode == 'live' else None
    if source is not None and config.get('prompt_version'):
        source = source.model_copy(update={'prompt_version': config['prompt_version']})
    if mode == 'live' and not config.get('max_tokens'):
        raise SystemExit('live harness requires an explicit max_tokens budget')
    if mode == 'live' and not get_settings().api_key.get_secret_value():
        raise SystemExit('API_KEY is empty; live harness needs a configured provider')

    stop = run_workers(run_dir / 'workspaces', jobs, mode, source,
                       int(config.get('max_tokens') or 400000),
                       int(config.get('timeout_seconds') or 180), save, rows,
                       force_workflow=bool(config.get('force_workflow')),
                       per_task_tokens=int(config.get('per_task_tokens') or 80000),
                       per_task_calls=int(config.get('per_task_calls') or 16))
    summary = summary_rows(rows, manifest)
    dump(run_dir / 'summary.json', {'manifest': manifest, 'summary': summary, 'stop': stop})
    report = render(manifest, summary, rows, run_dir, stop)
    (run_dir / 'report.md').write_text(report, encoding='utf-8')
    print(report)
    print('run dir:', run_dir)
    return 0 if all(row.get('passed') for row in rows) else 1


if __name__ == '__main__':
    raise SystemExit(main())