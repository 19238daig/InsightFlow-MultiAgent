"""Run the live answer-quality suite and publish a reproducible report.

This is a thin orchestrator around scripts/eval_live.py: it registers the
synthetic KB fixtures, checks the stack, runs the judge, and writes both a
machine-readable summary and a Markdown report. It never invents scores: a
case without a recorded result stays missing.

Usage:
  .venv/Scripts/python.exe scripts/run_live_eval.py --prepare
  .venv/Scripts/python.exe scripts/run_live_eval.py --only file-sum,rag-refund-window
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def percentile(values: list[float], q: float):
    values = sorted(v for v in values if v is not None)
    if not values:
        return None
    return values[max(0, min(len(values) - 1, int(round((len(values) - 1) * q))))]


def prepare_kb() -> None:
    from src.config import get_settings
    from src.storage import Store

    store = Store(get_settings())
    files = store.refresh_kb()
    names = sorted({item['name'] for item in files})
    expected = {'live-quality.csv', 'live-policy.md'}
    present = [name for name in names if name in expected]
    print(f'KB refreshed: {len(files)} files; live fixtures present: {", ".join(present) or "none"}')


def check_stack(base: str) -> None:
    import httpx

    try:
        response = httpx.get(base.rstrip('/') + '/api/v1/health', timeout=5, trust_env=False)
        response.raise_for_status()
    except Exception as exc:
        raise SystemExit(f'Workbench is not reachable at {base}: {type(exc).__name__}. '
                         'Start it with scripts/start.ps1 or uvicorn + worker first.') from exc
    from src.config import get_settings

    if not get_settings().api_key.get_secret_value():
        raise SystemExit('API_KEY is empty; configure .env before running the live suite.')


def run_eval(args, run_dir: Path) -> dict:
    output_json = run_dir / 'results.json'
    raw_report = run_dir / 'answers.md'
    command = [sys.executable, '-B', str(ROOT / 'scripts/eval_live.py'),
               '--base', args.base, '--cases', str(args.cases),
               '--timeout', str(args.timeout),
               '--report', str(raw_report), '--output-json', str(output_json)]
    if args.only:
        command += ['--only', args.only]
    if args.judge:
        command.append('--judge')
    if args.max_tokens:
        command += ['--max-tokens', str(args.max_tokens)]
    if args.file:
        command += ['--file', args.file]

    print('running:', ' '.join(command), flush=True)
    completed = subprocess.run(command, cwd=ROOT, env=dict(os.environ, PYTHONUTF8='1'),
                               capture_output=True, text=True, encoding='utf-8', errors='replace')
    (run_dir / 'stdout.log').write_text(completed.stdout or '', encoding='utf-8')
    (run_dir / 'stderr.log').write_text(completed.stderr or '', encoding='utf-8')
    if not output_json.is_file():
        raise SystemExit(f'eval_live did not write {output_json}. See {run_dir}/stderr.log')
    payload = json.loads(output_json.read_text(encoding='utf-8'))
    payload['exit_code'] = completed.returncode
    payload['command'] = ' '.join(command)
    return payload


def render(payload: dict, args, run_dir: Path) -> str:
    cases = payload.get('cases') or []
    passed = sum(1 for case in cases if case.get('passed'))
    planned = payload.get('planned', len(cases))
    skipped = payload.get('skipped') or []
    latencies = [case.get('latency_seconds') for case in cases]
    judge = payload.get('judge') or {}
    started = datetime.now(timezone.utc).astimezone().isoformat(timespec='seconds')
    lines = [
        '# 真实模型质量评测', '',
        f'- 运行目录：`{run_dir}`',
        f'- 时间：{started}',
        f'- 命令：`{payload.get("command", "")}`',
        f'- 用例：计划 {planned} 条；执行 {len(cases)} 条；通过 {passed} 条；失败 {len(cases) - passed} 条',
        f'- 未执行：{len(skipped)} 条' + (f'（{", ".join(skipped)}）' if skipped else ''),
        f'- 判分：答案断言 + ' + ('LLM-as-judge' if args.judge else '未启用 judge'),
        f'- Token：{payload.get("total_tokens")}；缺测 {payload.get("unknown_tokens", 0)} 条',
        '', '| 指标 | 数值 |', '| --- | ---: |',
        f'| 通过率 | {passed}/{len(cases)} |',
        f'| P50 耗时 | {percentile(latencies, .5) or "—"} 秒 |',
        f'| P95 耗时 | {percentile(latencies, .95) or "—"} 秒 |',
        f'| judge 有效评分 | {judge.get("scored", 0)} |',
        f'| judge 解析失败 | {judge.get("parse_failed", 0)} |',
        f'| faithfulness 均值 | {judge.get("mean_faithfulness") if judge.get("mean_faithfulness") is not None else "—"} |',
        f'| 疑似编造 | {judge.get("fabrication", 0)} |',
        '', '## 逐题结果', '',
        '| 用例 | 结果 | 文件 | 耗时(秒) | Token | 失败原因 |',
        '| --- | --- | --- | ---: | ---: | --- |',
    ]
    for case in cases:
        mark = '✅' if case.get('passed') else '❌'
        failures = '；'.join(case.get('failures') or [])[:120]
        lines.append(
            f"| {case.get('id')} | {mark} | {case.get('file') or '—'} | "
            f"{case.get('latency_seconds')} | {case.get('tokens')} | {failures or '—'} |")
    lines += ['', '## 失败归因（人工填写）', '',
              '> 本节不自动推断原因。逐条对照任务事件、检索引用、工具调用和模型输出后填写。', '']
    failures = [case for case in cases if not case.get('passed')]
    for case in failures:
        lines += [f"### {case.get('id')}", '',
                  f"- 现象：{ '；'.join(case.get('failures') or []) or '任务未成功' }",
                  '- 根因：待查',
                  '- 修复与回归：待补', '']
    if not failures:
        lines.append('本轮无失败用例。')
    lines += ['', '## 已知局限', '',
              '- 用例为合成数据与合成制度，不代表真实业务流量。',
              '- 单轮问答不能覆盖多轮对话、断线恢复与报告修订。',
              '- 模型具有随机性；同一配置重复运行可能出现差异。',
              '- 未执行或 Token 缺测的条目按缺测记录，不按通过处理。', '']
    return '\n'.join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--base', default='http://127.0.0.1:8000')
    parser.add_argument('--cases', type=Path, default=ROOT / 'config/benchmarks/live-quality-v1.json')
    parser.add_argument('--only', default='')
    parser.add_argument('--timeout', type=int, default=600)
    parser.add_argument('--max-tokens', type=int, default=0,
                        help='Stop before the next case once recorded tokens reach this cap')
    parser.add_argument('--judge', action='store_true', default=True)
    parser.add_argument('--no-judge', dest='judge', action='store_false')
    parser.add_argument('--file', default='live-quality.csv',
                        help='Default KB file; cases may override with file/no_file')
    parser.add_argument('--prepare', action='store_true', help='Refresh KB before running')
    parser.add_argument('--run-id', default=datetime.now().strftime('%Y%m%d-%H%M%S'))
    parser.add_argument('--report', type=Path, default=None)
    args = parser.parse_args()

    if args.prepare:
        prepare_kb()
    check_stack(args.base)

    run_dir = ROOT / '.runtime' / 'live-eval' / args.run_id
    run_dir.mkdir(parents=True, exist_ok=False)
    payload = run_eval(args, run_dir)
    report = render(payload, args, run_dir.relative_to(ROOT))
    report_path = args.report or ROOT / 'docs' / 'eval' / f'live-quality-{args.run_id}.md'
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(report, encoding='utf-8')
    (run_dir / 'summary.md').write_text(report, encoding='utf-8')
    print(f'report: {report_path}')
    print(f'results: {run_dir / "results.json"}')
    return 0 if payload.get('exit_code') == 0 else 1


if __name__ == '__main__':
    raise SystemExit(main())