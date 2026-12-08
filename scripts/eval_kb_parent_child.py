"""Compare child-only retrieval and expansion to source-addressed semantic parents."""

import argparse
from collections import defaultdict
from hashlib import md5, sha256
import json
from pathlib import Path
from random import Random
from statistics import mean, median
import sys
from time import perf_counter
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import eval_kb_chunking as bench
from kb_chunking_score import retrieval_scores, summarize_answers, summarize_retrieval
from src.backends import KnowledgeService
from src.config import Settings, get_settings
from src.kb_chunking import Chunking, chunk_ranges
from src.storage import Store, identifier
from src.vector_index import VectorIndex

SOURCE_RUN = 'kb-20261204-v2'
PARENT_BASELINE = 'section-1000-200'
VARIANTS = ((250, 50), (350, 70))
CHILD_RANK_LIMIT = 12


def make_children(parents, size, overlap):
    """Retain the parent version, original offsets and a parent-local citation."""
    parent_map, children = {}, []
    childing = Chunking(size, overlap, 'sentence', size // 3)
    for parent in parents:
        key = md5(f"{parent['file_id']}::{parent['location']}".encode()).hexdigest()
        parent_map[key] = dict(parent, chunk_id=key)
        for start, end in chunk_ranges(parent['text'], config=childing):
            child = dict(parent, parent_id=key, text=parent['text'][start:end],
                         location=f"{parent['location']} child {start + 1}-{end}",
                         source_start=parent['source_start'] + start,
                         source_end=parent['source_start'] + end)
            children.append(child)
    return parent_map, children


def expand(hits, parents, limit=6):
    results, seen = [], set()
    for hit in hits:
        key = hit['parent_id']
        parent = parents[key]
        if key in seen or (parent['file_id'], parent['hash']) != (hit['file_id'], hit['hash']):
            continue
        seen.add(key)
        results.append(dict(parent, score=hit['score'], matched_child_id=hit['chunk_id']))
        if len(results) == limit:
            break
    return results


def measured(case, hits):
    _, sent = bench.prompt(case, hits)
    intervals = defaultdict(list)
    for hit in sent:
        start = hit['source_start']
        intervals[(hit['file_id'], hit['hash'])].append((start, start + len(hit['text'])))
    total, unique = 0, 0
    for spans in intervals.values():
        covered = 0
        for start, end in sorted(spans):
            total += end - start
            unique += max(0, end - max(start, covered))
            covered = max(covered, end)
    return dict(metrics=retrieval_scores(case, hits, ks=(6,)),
                context_metrics=retrieval_scores(case, sent, ks=(6,)),
                context_chars=total, duplicate_chars=total - unique)


def summarize(rows):
    return {lane: dict(cases=len(group), retrieval=summarize_retrieval(group).get('6', {}),
                       context=summarize_retrieval([dict(metrics=r['context_metrics']) for r in group]).get('6', {}),
                       context_chars_median=median(r['context_chars'] for r in group),
                       duplicate_chars_fraction=sum(r['duplicate_chars'] for r in group)/max(1,sum(r['context_chars'] for r in group)),
                       ranking_p95_ms=bench.percentile([r['milliseconds'] for r in group], .95),
                       out_of_scope=sum(len(r['unauthorized']) for r in group))
            for lane in ('scoped', 'hybrid') if (group := [r for r in rows if r['lane'] == lane])}


def retrieval(run, original, source):
    snapshot = original/'dataset.json'
    data = bench.read_json(snapshot)
    parent_path = original/f'{PARENT_BASELINE}-heldout'/'chunks.json'
    parents = bench.read_json(parent_path)
    store = Store(Settings(workspace=original/'workspace', embedding_backend='ollama',
                           ollama_url=source.ollama_url, ollama_embed_model=source.ollama_embed_model))
    sid = bench.read_json(original/'session.json')['session_id']
    frozen = bench.FrozenFiles(store, sid)
    if any(frozen.records[p['file_id']]['hash'] != p['hash'] for p in parents):
        raise ValueError('Frozen parent sources were changed')
    manifest = bench.read_json(original/'manifest.json')
    if manifest['embedding'] != source.ollama_embed_model:
        raise ValueError('Embedding backend differs from the comparison run')
    ranker = KnowledgeService(frozen)
    embeddings = bench.Embeddings(source)
    cases = {c['id']: c for c in data['cases']}
    rows_by_variant = {}
    bench.write_json(run/'manifest.json', dict(source=original.name, dataset_sha256=sha256(snapshot.read_bytes()).hexdigest(),
                     parent_snapshot_sha256=sha256(parent_path.read_bytes()).hexdigest(), parent_size=1000,
                     parent_overlap=200, parent_strategy='section', children=VARIANTS, model=manifest['embedding'],
                     reranker=False, child_rank_depth=CHILD_RANK_LIMIT, context_cap=bench.CONTEXT_CAP,
                     selection='development context completeness, recall, characters; holdout reported once'))
    for label in (bench.BASELINE,PARENT_BASELINE):
        rows_by_variant[label] = []
        for split in ('dev','heldout'):
            folder = original/(label if split=='dev' else label+'-heldout')
            for row in bench.read_rows(folder/'retrieval.jsonl'):
                rows_by_variant[label].append(row | measured(cases[row['case']],row['top6']))
    index_stats = {}
    for size, overlap in VARIANTS:
        parent_map, children = make_children(parents,size,overlap)
        variant = f'parent-child-{size}-{overlap}'
        rows, child_rows = [], []
        started = perf_counter()
        embeddings.prepare([c['text'] for c in children]+[c['query'] for c in cases.values()])
        index_path = run/(variant+'.sqlite')
        with VectorIndex(index_path,(f'ollama:{embeddings.model}',1024,embeddings.embed)) as index:
            for child in children:
                key = md5(f"{child['file_id']}::{child['location']}".encode()).hexdigest()
                index.upsert('children',key,child['text'])
            elapsed = perf_counter()-started
            for case in cases.values():
                scoped = [c for c in children if c['file_id'] in case['files']]
                lanes = [('scoped',scoped)]
                if case['category'] != 'restricted':
                    lanes.append(('hybrid',children))
                for lane, available in lanes:
                    begin = perf_counter()
                    vectors = {key:max(0.,score) for key,_,score in index.search('children',case['query'],k=24)} if lane=='hybrid' else {}
                    hits = ranker._rank(sid,case['query'],CHILD_RANK_LIMIT,available,vectors)
                    expanded = expand(hits,parent_map)
                    milliseconds = (perf_counter()-begin)*1000
                    common = dict(case=case['id'],split=case['split'],lane=lane,category=case['category'],
                                  milliseconds=milliseconds,child_hits=hits)
                    for group, ranked in ((rows,expanded),(child_rows,hits[:6])):
                        unauthorized = [h['file_id'] for h in ranked if lane=='scoped' and h['file_id'] not in case['files']]
                        assert not unauthorized
                        group.append(common | dict(top6=ranked,unauthorized=unauthorized) | measured(case,ranked))
        index_stats[variant] = dict(parents=len(parents),children=len(children),bytes=index_path.stat().st_size,
                                    build_seconds=elapsed)
        rows_by_variant[variant]=rows
        rows_by_variant[f'child-only-{size}-{overlap}']=child_rows
        bench.write_json(run/(variant+'-chunks.json'),children)
        print(variant,index_stats[variant],flush=True)
    results = {}
    for variant,rows in rows_by_variant.items():
        results[variant] = {split:summarize([r for r in rows if r['split']==split]) for split in ('dev','heldout')}
        for split in ('dev','heldout'):
            folder = run/(variant if split=='dev' else variant+'-heldout')
            folder.mkdir(exist_ok=True)
            with (folder/'retrieval.jsonl').open('w',encoding='utf-8') as stream:
                for row in rows:
                    if row['split']==split:
                        stream.write(json.dumps(row,ensure_ascii=False,separators=(',',':'))+'\n')
    def ordering(variant):
        lanes = results[variant]['dev'].values()
        return (-mean(r['context']['complete'] for r in lanes),-mean(r['context']['recall'] for r in lanes),
                mean(r['context_chars_median'] for r in lanes),variant)
    winner = min(index_stats,key=ordering)
    rng = Random(42)
    held = [c for c in cases.values() if c['split']=='heldout']
    sample = []
    for group,count in [('cross_clause',3),('version',2),('no_answer',1),('restricted',1),('missing_version',1)]:
        sample.extend(rng.sample([c['id'] for c in held if c['category']==group],count))
    bench.write_json(run/'retrieval-summary.json',dict(results=results,index=index_stats,selected=winner,answer_sample=sample))


def generate(run, original, source):
    summary = bench.read_json(run/'retrieval-summary.json')
    selected = set(summary['answer_sample'])
    cases = bench.read_json(original/'dataset.json')['cases']
    rows = bench.read_rows
    def subset(path):
        records = rows(path)
        return [r for r in records if r['case'] in selected] if path.name=='retrieval.jsonl' else records
    with patch.object(bench,'read_rows',subset):
        while True:
            before = len(rows(run/'answers.jsonl'))
            bench.generation(run,[summary['selected']+'-heldout'],cases,source,'heldout','main',
                             [original.parent/'kb-20261204-v1',original])
            now = len(rows(run/'answers.jsonl'))
            if now >= len(selected) or now == before:
                break


def report(run, original):
    summary = bench.read_json(run/'retrieval-summary.json')
    new = bench.read_rows(run/'answers.jsonl')
    selected = {r['case'] for r in new}
    earlier = [r for r in bench.read_rows(original/'answers.jsonl')
               if r['case'] in selected and r['variant']==PARENT_BASELINE+'-heldout']
    comparison = dict(pairs=len({r['case'] for r in earlier}&selected),
                      baseline=summarize_answers(earlier),candidate=summarize_answers(new),
                      added_provider_tokens=sum(r['usage'].get('total_tokens',0) for r in new))
    destination = bench.ROOT/'config'/'benchmarks'/'results'/run.name
    destination.mkdir(parents=True,exist_ok=True)
    bench.write_json(destination/'summary.json',summary | dict(answer_probe=comparison))
    lines = ['# 知识库父子切片对照', '',
             '复用上一轮 24 份合成制度、70 道开发题和 50 道留出题。父块沿用 1,000/200 字符的结构与 BGE-M3 语义切片。'
             '子块优先沿句界切分。先检索前 12 个子块，再按首次命中顺序去重回填最多 6 个同版本父块。'
             '所有配置使用同一 3,200 字符上下文上限和相同无重排设置。', '',
             f"开发集选出的父子组合为 `{summary['selected']}`。", '',
             '| 留出集策略 | 入口 | Recall@6 | 完整命中@6 | 模型实际上下文完整命中 | 上下文正文中位字符数 |',
             '| --- | --- | ---: | ---: | ---: | ---: |']
    for variant, results in summary['results'].items():
        for lane,metrics in results['heldout'].items():
            lines.append(f"| `{variant}` | {lane} | {metrics['retrieval']['recall']:.2%} | {metrics['retrieval']['complete']:.2%} | "
                         f"{metrics['context']['complete']:.2%} | {metrics['context_chars_median']:.0f} |")
    if comparison['pairs']:
        b,c=comparison['baseline'],comparison['candidate']
        lines += ['',f"另用同一生成模型做了 {comparison['pairs']} 道分层抽样的锁定文件问答，与上一轮同题的 1,000/200 回答配对。"
                  f"样本级正确率为 {b['answer_accuracy']:.2%} → {c['answer_accuracy']:.2%}，事实幻觉率为 {b['hallucination']:.2%} → {c['hallucination']:.2%}。"
                  '问答探针样本量较小，生成时段不同，指标只用于定位问题。']
    lines += ['', '完整原始结果、命中的子块、回填的父块和实际回答均在对应 `.runtime/kb-chunking-eval/` 运行目录。', '']
    (destination/'report.md').write_text('\n'.join(lines),encoding='utf-8')
    print(json.dumps(dict(path=str(destination),selected=summary['selected'],answers=comparison),ensure_ascii=True))


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--phase',choices=('retrieval','generate','report'),required=True)
    parser.add_argument('--run-id',default='kb-parent-child-20261204')
    args=parser.parse_args()
    root=bench.ROOT/'.runtime'/'kb-chunking-eval'
    run,original=root/identifier(args.run_id),root/SOURCE_RUN
    run.mkdir(parents=True,exist_ok=True)
    if args.phase=='report':
        report(run,original)
    else:
        {'retrieval':retrieval,'generate':generate}[args.phase](run,original,get_settings())


if __name__=='__main__':
    main()
