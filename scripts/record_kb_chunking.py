"""Export reproducible benchmark summaries from private synthetic run records."""

import argparse
import csv
import json
from pathlib import Path
from random import Random
import sys

sys.path.insert(0,str(Path(__file__).resolve().parent))
from eval_kb_chunking import BASELINE, ROOT, read_json, read_rows, write_json


def pct(value):
    return 'N/A' if value is None else f'{100*value:.2f}%'


def display(value):
    return 'N/A' if value is None else f'{value:.2f}'


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--run-id',required=True)
    p.add_argument('--prior-run',action='append',default=[])
    args=p.parse_args()
    from src.storage import identifier
    path=ROOT/'.runtime'/'kb-chunking-eval'/identifier(args.run_id)
    prior=[path.parent/identifier(name) for name in args.prior_run]
    output=ROOT/'config'/'benchmarks'/'results'/path.name
    output.mkdir(parents=True,exist_ok=True)
    manifest=read_json(path/'manifest.json')
    screening=read_json(path/'retrieval-phase-screen.json')
    paired=read_json(path/'paired-results.json')
    diagnostics=read_json(path/'diagnostics.json') if (path/'diagnostics.json').exists() else {}
    transition=read_json(path/'rollout-smoke.json') if (path/'rollout-smoke.json').exists() else {}
    decision=read_json(path/'finalist.json')
    shortlist=read_json(path/'shortlist.json')
    dev_subset=read_json(path/'dev-generation-subset.json') if (path/'dev-generation-subset.json').exists() else {}
    baseline=paired['baseline']
    candidate=paired['finalist']
    chosen=next(row for row in screening if row['id']==decision['finalist'])
    raw_generation=read_rows(path/'answers.jsonl')
    review=[]
    rng=Random(20261204)
    for ident in dict.fromkeys(r['variant'] for r in raw_generation):
        group=[r for r in raw_generation if r['variant']==ident]
        sampled={r['case'] for r in rng.sample(group,max(1,len(group)//5))}
        review.extend(r for r in group if r['case'] in sampled or not r['score']['correct']
                      or any(v['status']!='supported' or v['wrong_version'] for v in r['score']['verdicts']))
    write_json(path/'review-queue.json',review)
    totals={p.name:dict(attempts=len(rows),provider_tokens=sum(r['usage'].get('total_tokens',0) for r in rows),
                        accounted_tokens=sum(r['accounted_tokens'] for r in rows),
                        model_errors=sum(r['error'] is not None for r in rows))
            for p in [*prior,path] for rows in [read_rows(p/'answers.jsonl')]}
    config=dict(strategy_version='sentence-semantic-v2', unit='unicode_characters',
                parameters=chosen['config'], embedding_model=manifest['embedding'], run_id=path.name,
                input_types=['md','txt','html','htm'],fallback='sentence_then_character_window',
                status='eligible' if paired['promote'] else 'experiment_only')
    write_json(output/'recommended.config.json',config)
    write_json(output/'summary.json',dict(manifest=manifest,prior_runs=totals,shortlist=shortlist,
              decision=decision,paired=paired,screening=screening,review_queue_rows=len(review),dev_subset=dev_subset,
              diagnostics=diagnostics,index_transition_status=transition.get('status'),
              development_answers=read_json(path/'answer-summary-dev.json')))
    with (output/'retrieval-grid.csv').open('w',encoding='utf-8-sig',newline='') as stream:
        fields=['variant','mode','chunk_size','overlap','strategy','min_topic_chars','similarity_drop','chunks','before_cap',
                'fallbacks','recall1','recall3','recall6','recall10','complete6','mrr6','evidence_ndcg6',
                'warm_p50_ms','warm_p95_ms','index_bytes','cut_seconds','build_cached_seconds','unique_files']
        writer=csv.DictWriter(stream,fieldnames=fields)
        writer.writeheader()
        for r in screening:
            for lane,k in r['lanes'].items():
                writer.writerow(dict(variant=r['id'],mode=lane,**r['config'],chunks=r['chunks'],
                    before_cap=r['chunk_stats']['before_cap'],fallbacks=sum(r['chunk_stats']['slice_fallbacks'].values()),
                    **{f'recall{i}':k[str(i)]['recall'] for i in (1,3,6,10)},complete6=k['6']['complete'],
                    mrr6=k['6']['mrr'],evidence_ndcg6=k['6']['evidence_ndcg'],
                    warm_p50_ms=r['latency_ms'][lane]['p50'],warm_p95_ms=r['latency_ms'][lane]['p95'],
                    index_bytes=r['index_bytes'],cut_seconds=r['prepare_seconds'],build_cached_seconds=r['build_seconds'],
                    unique_files=len(r['per_file'])))
    b,c=(paired['answers'][name] for name in (baseline,candidate))
    fields=(('事实幻觉率','hallucination'),('无支持率','unsupported'),('证据矛盾率','contradicted'),
            ('忠实度','faithful'),('含幻觉的回答比例','hallucinating_answers'),('答案正确率','answer_accuracy'),
            ('引用准确率','citations_precision'),('引用覆盖率','citations_coverage'),
            ('恰当拒答或澄清率','proper_refusal'),('可回答题错误拒答率','erroneous_refusal'),('不可回答题强答率','force_answer'))
    decision_text='达到了配置启用门槛' if paired['promote'] else '未达到默认配置启用门槛，保留当前默认策略'
    lines=['# DS Studio 知识库切片配对实验结果','',f'运行 `{path.name}`。候选为 `{decision["finalist"]}`。{decision_text}。','',
           '## 评测范围','',f"候选网格 {len(screening)} 组，开发集 {manifest['counters']['dev']} 题，留出集 {manifest['counters']['heldout']} 题。"
           f'留出集完成 {paired["n"]} 个同题回答配对。语料为合成制度，回答阶段使用同一模型和来源限定。','',
           '锁定文件和通用混合两条检索路径分别评测。回答使用结构化约束来单独量化给定检索证据后的错答和幻觉。'
           '延迟为同机热态已构建索引的排序耗时，索引构建计时包含共享嵌入缓存的影响。'
           '模型输入 Token 包含固定提示和上下文，函数式生产检索冒烟独立记录。','',
           '## 开发集精筛','',
           f'两组粗筛候选共用 {len(dev_subset.get("ids",[]))} 道按文档族分层抽样的精筛题，复用同题基线回答。'
           '先检查越权与错版本引用，再比较幻觉率、正确率和 Token。此处的指标用于冻结候选。','',
           '| 配置 | 同题数 | 事实幻觉率 | 答案正确率 | 错版本引用计数 |','| --- | ---: | ---: | ---: | ---: |']
    for name,metrics in decision['paired_subset'].items():
        lines.append(f"| `{name}` | {metrics['cases']} | {pct(metrics['hallucination'])} | {pct(metrics['answer_accuracy'])} | {metrics['wrong_version']} |")
    lines += ['', '## 留出集检索','', '| 入口 / 指标 | 当前 | 候选 |','| --- | ---: | ---: |']
    for lane in ('scoped','hybrid'):
        rb,rc=(paired['retrieval'][name] for name in (baseline,candidate))
        for metric,label in [('recall','证据 Recall@6'),('complete','完整命中@6'),('mrr','MRR@6'),('evidence_ndcg','证据发现折扣分@6')]:
            lines.append(f"| {lane} {label} | {pct(rb['lanes'][lane]['6'][metric])} | {pct(rc['lanes'][lane]['6'][metric])} |")
        lines.append(f"| {lane} 检索 P95（ms） | {display(rb['latency_ms'][lane]['p95'])} | {display(rc['latency_ms'][lane]['p95'])} |")
    lines += ['', '## 留出集问答与引用','','| 指标 | 当前 | 候选 |','| --- | ---: | ---: |']
    lines += [f'| {label} | {pct(b[key])} | {pct(c[key])} |' for label,key in fields]
    lines += [f"| 模型输入 Token 中位数 | {display(b['input_tokens_median'])} | {display(c['input_tokens_median'])} |",
              f"| 有效答案 / 事实主张 | {b['valid']} / {b['claims']} | {c['valid']} / {c['claims']} |",
              f"| 引用跨版本计数 | {b['wrong_version']} | {c['wrong_version']} |",'','## 统计和上线门槛','']
    for label,ci in [('答案正确率',paired['delta95']['answer_accuracy']),('事实幻觉率',paired['delta95']['hallucination']),
                     *[(f'{name} 完整命中率',ci) for name,ci in paired['delta95']['complete_evidence'].items()]]:
        if ci:
            lines.append(f"- {label}候选减基线为 {100*ci['estimate']:+.2f} 个百分点。95% 配对区间 [{100*ci['lower']:+.2f}, {100*ci['upper']:+.2f}]，涉及 {ci['families']} 个文档族。")
    lines += ['', '| 门槛 | 结果 |','| --- | --- |']
    gate_names=dict(full_pair='有效配对完整',critical='关键越权与错版本引用为零',hallucination='事实幻觉率不高于基线',
                    answer_accuracy='答案正确率通过非劣验证',completeness='两条检索路径完整命中通过非劣验证',
                    context_tokens='输入 Token 增幅≤10%',retrieval_latency='暖态检索 P95 增幅≤20%',
                    measured_configured_reranker='按当前生产重排模式验收')
    lines += [f"| {gate_names[key]} | {'通过' if result else '未通过'} |" for key,result in paired['gate'].items()]
    lines += ['', '## 记录与复现','',
              '- [完整参数表](retrieval-grid.csv) · [结构化合并结果](summary.json) · [候选配置](recommended.config.json)。',
              f'- 本地 `.runtime/kb-chunking-eval/{path.name}/` 保存冻结语料、逐题检索（Top 6 与 Top 10）、实际回答、引用判定、配置索引和待人工复核样本。',
              '- 所有阶段共用合成资料外发预算，计入早期短段落试验，连接排查样例保守预留 2,500 Token。']
    lines += [f"- `{name}` 记录了 {usage['attempts']} 次问答请求，模型返回 {usage['provider_tokens']:,} Token，预算计入 {usage['accounted_tokens']:,} Token。"
              for name,usage in totals.items()]
    if prior:
        lines.append('- 第一轮的段落多短于参数下界，参数区分度不足，相关原始记录随旧运行目录保留，第二轮增加长段落后独立冻结。')
    if transition:
        lines.append(f"- 隔离索引切换验证为 `{transition['status']}`，检查了旧代保留、配置切换期间的回退、范围授权和回滚。")
    if not paired['gate']['measured_configured_reranker']:
        rerank=diagnostics.get('configured_reranker') or {}
        if rerank:
            lines.append(f"- 本机配置的 CPU 交叉编码器在 6 个长文本对样例中单条批次约耗时 {rerank['one_pair_per_batch_seconds']:.2f} 秒。全量对照使用同一套无重排设置，已记录启用当前重排器时的验收缺口。")
    lines += ['', '结果适用于本次合成语料、配置和实际模型。真实知识库应通过相同入口按文档族扩样复验。','']
    (output/'report.md').write_text('\n'.join(lines),encoding='utf-8')
    print(json.dumps(dict(path=str(output),recommended=config,gate=paired['gate'],totals=totals),ensure_ascii=True))


if __name__=='__main__':
    main()
