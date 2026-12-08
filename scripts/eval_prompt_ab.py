"""Compare two prompt versions on the same live cases.

The version is passed per task (`prompt_version` in MessageRequest), so the
server does not need a restart between versions. Scores are only those
returned by eval_live.py; missing runs stay missing.

Usage:
  .venv/Scripts/python.exe scripts/eval_prompt_ab.py --prepare --versions v1,v2
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
if hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')


def percentile(values, q):
    values = sorted(value for value in values if value is not None)
    return values[max(0, min(len(values) - 1, int(round((len(values) - 1) * q))))] if values else None


def check_stack(base: str) -> None:
    import httpx
    try:
        response = httpx.get(base.rstrip('/') + '/api/v1/health', timeout=5, trust_env=False)
        response.raise_for_status()
    except Exception as exc:
        raise SystemExit(f'Workbench is not reachable at {base}: {type(exc).__name__}') from exc


def run_version(args, version: str, run_dir: Path) -> dict:
    output = run_dir / f'{version}.json'
    command = [sys.executable, '-B', str(ROOT / 'scripts/eval_live.py'),
               '--base', args.base, '--cases', str(args.cases), '--timeout', str(args.timeout),
               '--judge', '--prompt-version', version,
               '--file', args.file, '--output-json', str(output)]
    if args.only:
        command += ['--only', args.only]
    completed = subprocess.run(command, cwd=ROOT, env=dict(os.environ, PYTHONUTF8='1'),
                               capture_output=True, text=True, encoding='utf-8', errors='replace')
    (run_dir / f'{version}.log').write_text((completed.stdout or '') + (completed.stderr or ''),
                                            encoding='utf-8')
    if not output.is_file():
        return {'version': version, 'error': 'no result file', 'cases': []}
    payload = json.loads(output.read_text(encoding='utf-8'))
    payload['version'] = version
    payload['exit_code'] = completed.returncode
    return payload


def summarize(payload: dict) -> dict:
    cases = payload.get('cases') or []
    passed = sum(1 for case in cases if case.get('passed'))
    judge = payload.get('judge') or {}
    latencies = [case.get('latency_seconds') for case in cases]
    return {'version': payload['version'], 'total': len(cases), 'passed': passed,
            'rate': passed / len(cases) if cases else None,
            'mean_faithfulness': judge.get('mean_faithfulness'),
            'fabrication': judge.get('fabrication', 0),
            'parse_failed': judge.get('parse_failed', 0),
            'p50': percentile(latencies, .5), 'p95': percentile(latencies, .95),
            'tokens': payload.get('total_tokens'),
            'unknown_tokens': payload.get('unknown_tokens', 0),
            'error': payload.get('error')}


def render(rows: list[dict], payloads: dict, args, run_dir: Path) -> str:
    lines = ['# Prompt A/B 对照', '',
             f'- 运行目录：`{run_dir.relative_to(ROOT)}`',
             f'- 时间：{datetime.now().astimezone().isoformat(timespec="seconds")}',
             f'- 用例：`{args.cases}`',
             f'- 版本：{", ".join(args.versions)}',
             '- 每个版本使用同一批用例、同一模型、同一数据；版本通过任务参数传入。',
             '', '| 版本 | 通过 | 通过率 | faithfulness | 编造 | judge 解析失败 | P50 | P95 | Token |',
             '| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |']
    for row in rows:
        rate = '—' if row['rate'] is None else f"{row['rate']:.1%}"
        faith = '—' if row['mean_faithfulness'] is None else f"{row['mean_faithfulness']:.2f}"
        lines.append(f"| {row['version']} | {row['passed']}/{row['total']} | {rate} | {faith} | "
                     f"{row['fabrication']} | {row['parse_failed']} | {row['p50']} | {row['p95']} | {row['tokens']} |")
    lines += ['', '## 逐题差异', '',
              '| 用例 | ' + ' | '.join(row['version'] for row in rows) + ' | 变化 |',
              '| --- | ' + ' | '.join('---' for _ in rows) + ' | --- |']
    by_version = {row['version']: {c['id']: c for c in payloads[row['version']].get('cases', [])}
                  for row in rows}
    all_ids = sorted({case_id for mapping in by_version.values() for case_id in mapping})
    for case_id in all_ids:
        marks, states = [], []
        for row in rows:
            case = by_version[row['version']].get(case_id)
            marks.append('未运行' if case is None else ('✅' if case.get('passed') else '❌'))
            states.append(None if case is None else bool(case.get('passed')))
        change = '—'
        if len(states) == 2 and None not in states:
            change = '无变化' if states[0] == states[1] else ('改善' if states[1] else '退化')
        lines.append(f"| {case_id} | " + ' | '.join(marks) + f' | {change} |')
    lines += ['', '## 失败归因（人工填写）', '',
              '> 本报告只记录结果，不自动推断原因。逐条对照 Prompt 差异、检索证据、工具调用和模型输出。', '']
    for version, payload in payloads.items():
        failures = [c for c in payload.get('cases', []) if not c.get('passed')]
        for case in failures[:10]:
            lines += [f"### {version} / {case['id']}", '',
                      f"- 现象：{'；'.join(case.get('failures') or []) or '任务未成功'}",
                      '- 根因：待查', '- 修复与回归：待补', '']
    lines += ['## 已知局限', '',
              '- 样本量有限，结论只针对本批用例。',
              '- 模型随机性可能导致同一版本重复运行出现差异。',
              '- 未运行或 Token 缺测的条目按缺测记录。', '']
    return '\n'.join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--base', default='http://127.0.0.1:8000')
    parser.add_argument('--versions', required=True)
    parser.add_argument('--cases', type=Path, default=ROOT / 'config/benchmarks/live-quality-v1.json')
    parser.add_argument('--only', default='')
    parser.add_argument('--timeout', type=int, default=600)
    parser.add_argument('--file', default='live-quality.csv')
    parser.add_argument('--prepare', action='store_true')
    parser.add_argument('--run-id', default=datetime.now().strftime('%Y%m%d-%H%M%S'))
    parser.add_argument('--report', type=Path, default=None)
    args = parser.parse_args()
    args.versions = [item.strip() for item in args.versions.split(',') if item.strip()]
    if len(args.versions) < 2:
        raise SystemExit('Need at least two versions')

    if args.prepare:
        from scripts.run_live_eval import prepare_kb
        prepare_kb()
    check_stack(args.base)

    run_dir = ROOT / '.runtime' / 'prompt-ab' / args.run_id
    run_dir.mkdir(parents=True, exist_ok=False)
    payloads = {version: run_version(args, version, run_dir) for version in args.versions}
    rows = [summarize(payloads[version]) for version in args.versions]
    report = render(rows, payloads, args, run_dir)
    report_path = args.report or ROOT / 'docs' / 'eval' / f'prompt-ab-{args.run_id}.md'
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(report, encoding='utf-8')
    print(report)
    print('report:', report_path)
    return 0 if all(payload.get('exit_code') == 0 for payload in payloads.values()) else 1


if __name__ == '__main__':
    raise SystemExit(main())