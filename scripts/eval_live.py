"""Opt-in live evaluation: run the golden set against the running local stack.

Usage:  .venv/Scripts/python.exe scripts/eval_live.py [--base http://127.0.0.1:8000]
        [--only id1,id2] [--report docs/eval-report.md]

Requires the workbench to be running. Authenticates with local credentials or
DS_TEST_USERNAME/DS_TEST_PASSWORD. Use --file for a real KB file or --source
for an authorized PostgreSQL source. Calls the configured model service.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
if hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')

from src.config import get_settings
from src.evals import render_report, score_response
from src.llm_judge import build_judge_model, judge_answer, render_judge_summary
from src.business_evals import LiveClient

def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument('--base', default='http://127.0.0.1:8000')
    parser.add_argument('--only', default='')
    parser.add_argument('--report', default='')
    parser.add_argument('--cases', required=True, help='JSON cases with non-empty positive ground truth')
    parser.add_argument('--timeout', type=int, default=600)
    parser.add_argument('--file', default='', help='Exact KB filename; default golden.csv only when no source is selected')
    parser.add_argument('--source', default='', help='Configured database source, e.g. olist')
    parser.add_argument('--prompt-version', default='',
                        help='Optional prompt version for A/B; empty uses the deployment default')
    parser.add_argument('--judge', action='store_true',
                        help='LLM-as-judge 评审最终回答（faithfulness/编造检测），使用配置的模型服务')
    parser.add_argument('--output-json', default='',
                        help='Write machine-readable per-case results to this path')
    parser.add_argument('--max-tokens', type=int, default=0,
                        help='Stop before the next case once recorded tokens reach this cap (0 = unlimited)')
    args = parser.parse_args()
    from src.evals import load_cases
    cases = load_cases(args.cases)
    if any(not any(c['expect'].get(k) for k in ('contains_all', 'regex_all')) for c in cases):
        raise SystemExit('All cases require positive ground truth')
    only = {x.strip() for x in args.only.split(',') if x.strip()}

    client = LiveClient(args.base, get_settings().root)
    client.login()
    api_call = lambda path, payload=None: client.request(path.lstrip('/'), payload)
    default_file = args.file or ('' if args.source else 'golden.csv')
    kb_files = api_call('/kb/files')['items'] if default_file or any(c.get('file') for c in cases) else []
    by_name = {item['name']: item for item in kb_files}

    def target_for(case):
        if case.get('no_file'):
            return None, ''
        name = case.get('file') or default_file
        if not name:
            return None, ''
        target = by_name.get(name)
        if target is None:
            raise SystemExit('KB 中没有指定文件：' + name)
        return target, name

    judge_model = build_judge_model(get_settings()) if args.judge else None
    verdicts = []
    results = []
    skipped = []
    spent = 0
    for case in cases:
        if only and case['id'] not in only:
            continue
        if args.max_tokens and spent >= args.max_tokens:
            skipped.append(case['id'])
            continue
        target, file_name = target_for(case)
        source = case.get('source') or args.source
        session = api_call('/sessions', {'title': '真实问答验收 · ' + case['id']})
        payload = {'content':case['request'], 'file_ids':[target['file_id']] if target else []}
        if source:
            payload['database_source_ids'] = [source]
        version = case.get('prompt_version') or args.prompt_version
        if version:
            payload['prompt_version'] = version
        try:
            task, _, latency = client.run(session['session_id'], payload, args.timeout)
        except TimeoutError:
            task, latency = dict(status='timed_out', final_response=''), args.timeout
        answer = task.get('final_response') or (task.get('result') or {}).get('final_response') or ''
        report_texts, report_error = [], None
        if case.get('category') == 'report':
            try:
                from bs4 import BeautifulSoup
                for artifact in client.artifacts(task):
                    if artifact.get('kind') == 'report' and artifact.get('downloadable', True):
                        downloaded = client.download(artifact)
                        report_texts.append(BeautifulSoup(downloaded, 'html.parser').get_text(' ', strip=True))
                if not report_texts:
                    report_error = 'No downloadable report artifact'
            except Exception as exc:  # artifact failures must be visible, not silently pass
                report_error = f'{type(exc).__name__}: {exc}'
        scored = score_response('\n'.join([answer, *report_texts]), case['expect'])
        expected_status = 'waiting_user' if case.get('category') == 'clarification' else 'succeeded'
        if task['status'] != expected_status:
            scored['passed'] = False
            scored['failures'].append('Task status: ' + task['status'])
        if report_error:
            scored['passed'] = False
            scored['failures'].append('Report artifact: ' + report_error)
        verdict = None
        if judge_model is not None:
            hints = (case.get('judge') or {}).get('hints') or case['expect'].get('contains_all', [])
            verdict = judge_answer(judge_model, case['request'],
                                   '\n'.join([answer, *report_texts]), expect_hints=hints)
            verdicts.append(verdict)
            print(f"  judge[{case['id']}]: faithfulness={verdict['faithfulness']} "
                  f"fabrication={verdict['fabrication']} issues={verdict['issues']}")
        results.append({'id': case['id'], 'passed': scored['passed'], 'failures': scored['failures'],
                        'latency_seconds': latency, 'request': case['request'],
                        'status': task['status'], 'answer': answer, 'file': file_name,
                        'source': source, 'prompt_version': version,
                        'task_id': task.get('task_id'), 'error': task.get('error'),
                        'report_text_chars': sum(len(text) for text in report_texts),
                        'report_error': report_error,
                        'tokens': (task.get('telemetry') or {}).get('total_tokens'),
                        'judge': verdict})
        spent += results[-1].get('tokens') or 0
    print(render_report(results))
    if judge_model is not None:
        print(render_judge_summary(verdicts))
    known = [r['tokens'] for r in results if r['tokens'] is not None]
    client.client.close()
    print(f"tokens recorded: {sum(known)}; unknown cases: {len(results) - len(known)}")
    if args.report:
        with open(args.report, 'w', encoding='utf-8') as stream:
            stream.write(render_report(results) + '\n')
        print('report written:', args.report)
    if args.output_json:
        payload = {'cases': results,
                   'planned': len([c for c in cases if not only or c['id'] in only]),
                   'executed': len(results), 'skipped': skipped,
                   'total_tokens': sum(known),
                   'unknown_tokens': len(results) - len(known),
                   'judge': {'enabled': judge_model is not None,
                             'scored': sum(1 for v in verdicts if v.get('parse_ok')),
                             'parse_failed': sum(1 for v in verdicts if not v.get('parse_ok')),
                             'mean_faithfulness': (
                                 sum(v['faithfulness'] for v in verdicts
                                     if v.get('parse_ok') and v.get('faithfulness') is not None)
                                 / max(1, sum(1 for v in verdicts
                                              if v.get('parse_ok') and v.get('faithfulness') is not None))
                                 if any(v.get('parse_ok') and v.get('faithfulness') is not None for v in verdicts)
                                 else None),
                             'fabrication': sum(1 for v in verdicts if v.get('fabrication') is True)}}
        Path(args.output_json).write_text(
            json.dumps(payload, ensure_ascii=False, indent=2, default=str) + '\n', encoding='utf-8')
        print('json written:', args.output_json)
    if not results or skipped or any(not r['passed'] for r in results):
        raise SystemExit(1)


if __name__ == '__main__':
    main()
