"""Evaluate PDF retrieval in an isolated temporary workspace.

The corpus is copied into a scratch KB, so the main workspace is never
polluted. Uses the deterministic local embedder by default.

Usage:
  .venv/Scripts/python.exe scripts/make_pdf_corpus.py
  .venv/Scripts/python.exe scripts/eval_pdf_retrieval.py \
      --cases config/benchmarks/pdf-retrieval-v1.json --min-recall 0.85
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cases', type=Path, default=ROOT / 'config/benchmarks/pdf-retrieval-v1.json')
    parser.add_argument('--corpus', type=Path, default=ROOT / 'config/benchmarks/fixtures/pdf')
    parser.add_argument('--report', type=Path, default=None)
    parser.add_argument('--min-recall', type=float, default=0.85)
    parser.add_argument('--min-mrr', type=float, default=0.70)
    parser.add_argument('--min-ndcg', type=float, default=0.70)
    args = parser.parse_args()

    if not args.corpus.is_dir() or not any(args.corpus.glob('*.pdf')):
        raise SystemExit(f'No PDF corpus at {args.corpus}; run scripts/make_pdf_corpus.py first')

    from src.backends import KnowledgeService
    from src.config import Settings
    from src.retrieval_evals import aggregate, evaluate_cases, load_cases, render_report
    from src.storage import Store

    with tempfile.TemporaryDirectory(prefix='ds-pdf-eval-') as temporary:
        workspace = Path(temporary)
        kb = workspace / 'KB'
        kb.mkdir()
        for source in sorted(args.corpus.glob('*.pdf')):
            shutil.copyfile(source, kb / source.name)

        store = Store(Settings(workspace=workspace))
        session = store.new_session(title='PDF retrieval eval')
        for path in sorted(kb.glob('*.pdf')):
            store.register_file(path, path.name, None, source='kb')
        service = KnowledgeService(store)
        cases = load_cases(args.cases)

        def retriever(query: str, k: int):
            return service.semantic_search(session['session_id'], query, limit=k)

        results = evaluate_cases(cases, retriever)
        totals = aggregate(results)
        report = render_report(results)
        print(report)
        print(json.dumps(totals, ensure_ascii=False))

        if args.report:
            args.report.parent.mkdir(parents=True, exist_ok=True)
            args.report.write_text(
                '# PDF 检索评测\n\n' + report + '\n\n' +
                f"语料：{len(list(kb.glob('*.pdf')))} 份合成 PDF；用例：{totals['cases']} 条。\n",
                encoding='utf-8')
            print('report written:', args.report)

    failed = (totals['mean_recall'] < args.min_recall
              or totals['mean_mrr'] < args.min_mrr
              or totals['mean_ndcg'] < args.min_ndcg)
    if failed:
        print(f"thresholds not met: recall>={args.min_recall} mrr>={args.min_mrr} ndcg>={args.min_ndcg}")
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())