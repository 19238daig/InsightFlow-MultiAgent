import { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { Alert, Button, Select, Table, Tag } from 'antd';
import { engineeringAPI } from './api';
import { ErrorNotice } from '../../shared/ui';

type Metric = { group: string; mode: string; key: string; unit: string; value: number | null;
  numerator: number | null; denominator: number | null };
type Report = { run_id: string; started_at: string; implementation_fingerprint: string;
  dataset_fingerprint: string; stages: Record<string, string>; metrics: Metric[] };

const groups = { agent: 'Agent 任务', reliability: '稳定性', rag: 'RAG' };
const modes: Record<string, string> = { offline_worker_stub: '离线 Worker · 模型替身', fault_test: '故障注入',
  offline_hybrid: '离线 · 混合检索', offline_scoped: '离线 · 锁定文件', historical: '历史基线', live: '真实模型' };
const stages: Record<string, string> = { scoring: '评分契约', agent: 'Agent', reliability: '稳定性', rag: 'RAG', publication: '结果发布' };
const statusLabels: Record<string, string> = { passed: '通过', failed: '未通过', partial: '部分执行', not_run: '待运行' };
const labels: Record<string, string> = { agent_success: '任务成功率', agent_coverage: '运行覆盖率',
  agent_multi_turn: '多轮任务成功率', agent_clarification: '澄清成功率', agent_usage_coverage: '用量回执覆盖率',
  agent_p50: '端到端 P50', agent_p95: '端到端 P95', tokens_per_success: '每成功任务 Token', dollars_per_success: '每成功任务费用',
  pass3: '连续三次成功率', fault_recovery: '故障恢复成功率', fault_contracts: '故障与安全断言通过率',
  scope_violation_rate: '模拟权限用例的违规率', duplicate_delivery_rate: '模拟超时用例的重复投递率' };
const unitLabels: Record<string, string> = { seconds: '秒', ms: '毫秒', tokens: 'Token', usd: 'USD', count: '次' };

function metricName(key: string) {
  if (labels[key]) return labels[key];
  const role = /^(legacy|five|seven)_(success|p95)$/.exec(key);
  if (role) {
    const names: Record<string, string> = { legacy: '三角色', five: '五角色', seven: '七角色' };
    return names[role[1]] + (role[2] === 'success' ? ' · 成功率' : ' · P95');
  }
  const match = /^(current|section|parent_child)_(.+)$/.exec(key);
  if (!match) return key;
  const profiles: Record<string, string> = { current: '当前配置', section: '单层结构语义', parent_child: '父子切片' };
  const kpis: Record<string, string> = { recall6: '证据 Recall@6', complete6: '完整证据命中率@6',
    context_complete6: '组装后完整证据命中率', hallucination: '事实幻觉率', answer_accuracy: '答案正确率',
    citations_precision: '引用准确率', citations_coverage: '引用覆盖率', proper_refusal: '正确拒答率', force_answer: '强答率',
    p95_ms: '检索 P95' };
  return `${profiles[match[1]]} · ${kpis[match[2]] ?? match[2]}`;
}

export function QualityReports() {
  const [selected, setSelected] = useState<string>();
  const [group, setGroup] = useState('all');
  const query = useQuery({ queryKey: ['quality-reports'], queryFn: () =>
    engineeringAPI<{ items: Report[] }>('/engineering/quality-reports') });
  const items = query.data?.items ?? [];
  const complete = items.find(r => r.stages.agent !== 'not_run' && r.stages.rag !== 'not_run');
  const current = items.find(r => r.run_id === selected) ?? complete ?? items[0];
  const rows = (current?.metrics ?? []).filter(metric => group === 'all' || metric.group === group);
  return <section aria-label="Agent 与 RAG 质量评估">
    <div className="engineering-toolbar"><h3>Agent 与 RAG 质量评估</h3>
      <Button loading={query.isFetching} onClick={() => void query.refetch()}>刷新质量结果</Button>
    </div>
    {query.error && <ErrorNotice error={query.error} retry={() => void query.refetch()} />}
    {!current && !query.isPending && !query.error && <Alert type="info" title="尚无已发布的评测运行" />}
    {current && <>
      <div className="engineering-toolbar">
        <Select aria-label="评测运行" value={current.run_id} onChange={setSelected} style={{ minWidth: 230 }}
          options={items.map(run => ({ value: run.run_id, label: `${run.run_id} · ${new Date(run.started_at).toLocaleDateString('zh-CN')}` }))} />
        <Select aria-label="指标组" value={group} onChange={setGroup} style={{ minWidth: 120 }}
          options={[{ value: 'all', label: '所有指标' }, ...Object.entries(groups).map(([value, label]) => ({ value, label }))]} />
      </div>
      <p>实现 {current.implementation_fingerprint.slice(0, 12)} · 题集 {current.dataset_fingerprint.slice(0, 12)}</p>
      <p>{Object.entries(current.stages).map(([stage, status]) => <Tag key={stage}
        color={status === 'passed' ? 'green' : status === 'failed' ? 'red' : status === 'partial' ? 'orange' : undefined}>
        {stages[stage] ?? stage} {statusLabels[status] ?? status}</Tag>)}</p>
      <Table<Metric> size="small" rowKey={m => m.group + '/' + m.mode + '/' + m.key}
        dataSource={rows} scroll={{ x: 580 }} pagination={{ pageSize: 12 }} columns={[
          { title: '指标', render: (_, m) => metricName(m.key) },
          { title: '口径', render: (_, m) => modes[m.mode] ?? m.mode },
          { title: '结果', render: (_, m) => m.value == null ? '缺测' : m.unit === 'ratio'
            ? (100 * m.value).toFixed(2) + '%' : m.value.toFixed(2) + ' ' + (unitLabels[m.unit] ?? m.unit) },
          { title: '样本', render: (_, m) => m.denominator == null ? '—' : `${m.numerator} / ${m.denominator}` },
        ]} />
    </>}
  </section>;
}
