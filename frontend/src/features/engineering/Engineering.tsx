import type { components } from '../../shared/api/generated';
import { useQuery } from '@tanstack/react-query';
import { Alert, Button, Descriptions, Input, Select, Space, Table, Tabs, Tag, Typography } from 'antd';
import { useParams } from 'react-router-dom';
import { useState } from 'react';
import { ErrorNotice, Loading, roleName } from '../../shared/ui';
import './engineering.css';
import { Accounts } from './Accounts';
import { EventLog } from '../tasks/Tasks';
import { BusinessAcceptance } from './BusinessAcceptance';
import { engineeringAPI } from './api';
import { api } from '../../shared/api/client';
import {WorkflowEvaluations} from './WorkflowEvaluations';
import { QualityReports } from './QualityReports';
import { SemanticAcceptance, SemanticRelations, SemanticRun, DomainView } from './Semantics';
type Capabilities = {
  retrieval: { backend: string; semantic: boolean; note: string };
  fallback: { configured: boolean }; worker: { ready: boolean; concurrency: number };
  context: { policy: string; fast_paths: boolean };
  workflow?: { enabled: boolean; roles: string[]; max_parallel: number; recovery: string };
};
export default function Engineering() {
  const { sessionId } = useParams();
  const [tab, setTab] = useState('capabilities');
  const query = useQuery({ queryKey: ['engineering-capabilities'], queryFn: () =>
    engineeringAPI<Capabilities>('/engineering/capabilities') });
  if (query.isPending) return <Loading />;
  if (query.error) return <ErrorNotice error={query.error} retry={() => void query.refetch()} />;
  const data = query.data;
  return <div className="ds-engineering">
    <header><div><h2>运行证据</h2><p>检查能力、质量与交付状态。</p></div>
      <Button onClick={() => void query.refetch()}>刷新状态</Button></header>
    <Tabs activeKey={tab} onChange={setTab} items={[
      { key: 'capabilities', label: '能力状态', children: <>
        <Alert type={data.worker.ready ? 'success' : 'warning'} showIcon
          title={data.worker.ready ? '分析 Worker 已就绪' : '分析 Worker 尚未就绪'} />
        <Descriptions column={1} bordered size="small" items={[
          { key: 'retrieval', label: '知识检索', children: <Space wrap><Tag color={data.retrieval.semantic ? 'green' : 'orange'}>{data.retrieval.backend}</Tag>{data.retrieval.note}</Space> },
          { key: 'memory', label: '独立记忆', children: '分析与报告角色隔离；向量增量同步' },
          { key: 'namespace', label: '会话隔离', children: '向量写入、查询和删除均按命名空间隔离' },
          { key: 'fallback', label: '备用模型', children: data.fallback.configured ? '已配置；部分流输出后停止，避免混合答案' : '未配置；当前使用主提供商' },
          { key: 'mcp', label: 'MCP 分析', children: '统一提交 Worker 队列，可通过 get_analysis_task 查询结果' },
          { key: 'workflow', label: '任务编排', children: data.workflow?.enabled
            ? `已启用按需 DAG；最多 ${data.workflow.max_parallel} 个专家节点并行`
            : '三角色兼容模式；七角色 DAG 可通过工作流配置启用' },
          { key: 'roles', label: '角色能力', children: <Space wrap>{(data.workflow?.roles ?? ['main', 'analyst', 'report_designer'])
            .map(role => <Tag key={role}>{roleName(role)}</Tag>)}</Space> },
          { key: 'context', label: '上下文策略', children: data.context.policy },
        ]} />
        <Typography.Paragraph type="secondary">诊断页显示配置与探测结果。具体任务的调用与耗时请查看“提问日志”。</Typography.Paragraph>
      </> },
      { key: 'evaluations', label: '质量评测', children: <Evaluations /> },
      { key: 'metrics', label: '指标口径', children: <DomainView render={domain => <Metrics key={domain} domain={domain} />} /> },
      ...(sessionId ? [{ key: 'semantic-relations', label: '业务关系与血缘', children: <DomainView render={domain => <SemanticRelations key={domain} domain={domain} sessionId={sessionId} />} /> }] : []),
      { key: 'accounts', label: '用户与空间', children: <Accounts /> },
      { key: 'operations', label: '部署与观测', children: <Operations /> },
      { key: 'knowledge-index', label: '知识索引', children: <KnowledgeIndex /> },
    ]} />
  </div>;
}

function KnowledgeIndex() {
  const {sessionId} = useParams();
  const [busy,setBusy] = useState(false), [error,setError] = useState<Error>();
  const [taskId,setTaskId] = useState<string>();
  const status = useQuery({queryKey:['knowledge-index',sessionId], enabled:!!sessionId,
    queryFn:() => api.knowledgeIndex(sessionId!), refetchInterval:5000});
  async function rebuild() {
    setBusy(true); setError(undefined);
    try { setTaskId((await api.rebuildKnowledgeIndex(sessionId!)).task_id); await status.refetch(); }
    catch(e) {setError(e as Error);} finally {setBusy(false);}
  }
  return <>
    <h3>知识库索引</h3><p>后台构建索引并原子切换版本。资料变更后重新构建，查询时校验当前访问权限与源文件版本。</p>
    {status.error && <ErrorNotice error={status.error} />}
    {error && <ErrorNotice error={error} />}
    <Descriptions column={1} bordered items={[
      {key:'ready',label:'当前版本',children:status.data?.ready ? '已就绪' : '待构建或有资料变更'},
      {key:'chunks',label:'索引片段',children:status.data?.chunks ?? 0},
      {key:'pending',label:'待索引文件',children:status.data?.pending_files ?? '未知'},
      ...(status.data?.pending_files ? [{key:'delta',label:'更新期间检索',children:
        status.data.keyword_fallback_limit ? `单次最多补查 ${status.data.keyword_fallback_limit} 份新增或变更文件` : '等待索引构建'}] : []),
      {key:'time',label:'构建时间',children:status.data?.built_at || '尚未构建'},
      {key:'embedder',label:'检索引擎',children:status.data?.embedder || '尚未构建'},
    ]} />
    <Button loading={busy} disabled={!sessionId} onClick={() => void rebuild()}>后台重建索引</Button>
    {taskId && <p>已提交索引任务：<code>{taskId}</code>，可在任务页查看进度。</p>}
  </>;
}

type ObservationFilter = 'task_type' | 'route' | 'channel' | 'status' | 'concurrency';
const filterLabels: Record<ObservationFilter, string> = { task_type: '任务类型', route: '执行路径', channel: '接入渠道', status: '任务状态', concurrency: '实测负载' };
const valueLabels: Record<string, string> = { metric:'指标快查', analysis:'开放分析', report:'首次报告', revision:'报告修订', unknown:'未知', workbench:'网页', feishu:'飞书', mcp:'MCP', queued:'排队中', running:'执行中', succeeded:'成功', failed:'失败', cancelled:'已取消', interrupted:'已中断', waiting_user:'待确认', clarification:'澄清', dag:'DAG 工作流', deep_agents:'Deep Agents', catalog_metric:'目录指标', semantic_query:'语义查询', semantic_file:'文件指标', verified_report:'已验证报告', pinned_revision:'锁定版本修订', verified_evidence:'已验证证据', agentic_memory:'记忆指令' };
const seconds = (n?: number|null) => n == null ? '暂无样本' : `${n} 秒`;
type Observation = components['schemas']['ObservationsResponse'];
function Operations() {
  const [filters, setFilters] = useState<Partial<Record<ObservationFilter, string>>>({});
  const params = new URLSearchParams(filters);
  const observations=useQuery({queryKey:['engineering-observations',filters],queryFn:() =>
    engineeringAPI<Observation>('/engineering/observations' + (params.size ? `?${params}` : ''))});
  const deployment=useQuery({queryKey:['engineering-deployment'],queryFn:() =>
    engineeringAPI<{metadata_backend:string;worker_topology:string;disk_free_gib:number;
      checks:Record<string,boolean>;tracing:{configured:boolean}}>('/engineering/deployment')});
  const stats=observations.data, info=deployment.data;
  if (observations.isPending || deployment.isPending) return <Loading />;
  return <>
    <h3>运行与交付</h3><p>最近 200 个当前空间问答任务。历史请求复杂度不同，P50/P95 用于运行观察；性能前后对比应使用相同数据、问题和模型配置。</p>
    <Space wrap className="engineering-toolbar">
      {(Object.keys(filterLabels) as ObservationFilter[]).map(key=><label key={key}>{filterLabels[key]} <Select
        aria-label={filterLabels[key]} allowClear placeholder="全部" style={{minWidth:110}} value={filters[key]}
        options={(stats?.filters?.[key] ?? []).map(value=>({value,label:key==='concurrency' && value!=='unknown' ?
          (value.startsWith('clients:') ? `回放客户端 ${value.slice(8)}` : `Worker 活跃 ${value}`) : valueLabels[value] || value}))}
        onChange={(value?:string)=>setFilters(previous=>{
          const next={...previous};
          if(value) next[key]=value; else delete next[key];
          return next;
        })}/></label>)}
      <Button onClick={() => {void observations.refetch();void deployment.refetch();}}>刷新观测</Button>
    </Space>
    <p>实测负载优先使用回放脚本实际启动的客户端数。常规任务显示领取瞬间的 Worker 活跃数，包含刚领取的任务。</p>
    {observations.error && <ErrorNotice error={observations.error} />}
    {deployment.error && <ErrorNotice error={deployment.error} />}
    <Descriptions bordered size="small" column={{xs:1,sm:2}} items={[
      {key:'count',label:'问答样本',children:stats?.sample_count ?? '—'},
      {key:'success',label:'成功 / 已结束',children:`${stats?.success_count ?? '—'} / ${stats?.completed ?? '—'}`},
      {key:'success50',label:'成功任务 P50',children:seconds(stats?.success_latency?.p50_seconds)},
      {key:'success95',label:'成功任务 P95',children:seconds(stats?.success_latency?.p95_seconds)},
      {key:'coverage',label:'模型用量回执 / 已记录调用',children:stats?.model_attempts ? `${stats.reported_calls} / ${stats.model_attempts}` : '无调用样本'},
      {key:'deterministic',label:'已确认零模型调用',children:stats?.deterministic_count ?? '—'},
      {key:'states',label:'状态分布',children:Object.entries(stats?.statuses ?? {}).map(([key,count])=><Tag key={key}>{valueLabels[key] || key} {count}</Tag>)},
      {key:'p50',label:'全部终态 P50 响应',children:stats?.p50_seconds == null ? '暂无样本' : `${stats.p50_seconds} 秒`},
      {key:'p95',label:'全部终态 P95 响应',children:stats?.p95_seconds == null ? '暂无样本' : `${stats.p95_seconds} 秒`},
      {key:'metadata',label:'平台记录',children:info?.metadata_backend ?? '—'},
      {key:'trace',label:'OTLP 导出',children:info?.tracing.configured ? '已配置，任务结束刷新' : '未配置；本地阶段日志仍记录'},
    ]} />
    <Space wrap>{info && Object.entries(info.checks).map(([key,ok]) =>
      <Tag key={key} color={ok ? 'green' : 'red'}>{key}：{ok?'就绪':'未就绪'}</Tag>)}</Space>
    <h3>阶段耗时</h3><p>阶段可能嵌套或并行。求和包含重叠时间，问答总时长见上方的终态响应。</p>
    <Descriptions size="small" column={{xs:1,sm:2}} items={[
      {key:'samples',label:'锁等待采样',children:stats?.waits ? `${stats.waits.lock_tasks} 个任务 · ${stats.waits.lock_attempts} 次事务锁` : '暂无采样'},
      {key:'locks',label:'进程内锁 / PostgreSQL 事务锁累计等待',children:`${seconds(stats?.waits?.process_lock_seconds)} / ${seconds(stats?.waits?.advisory_lock_seconds)}`},
      {key:'node',label:'节点就绪后等待',children:stats?.waits?.node_ready.count ? `${stats.waits.node_ready.count} 次启动 · P50 ${seconds(stats.waits.node_ready.p50_seconds)} · P95 ${seconds(stats.waits.node_ready.p95_seconds)}` : '暂无适用的节点启动样本'},
    ]}/>
    <Table size="small" rowKey="name" dataSource={stats?.phases} pagination={{pageSize:8}} scroll={{x:480}}
      columns={[{title:'阶段',dataIndex:'name'},{title:'次数',dataIndex:'calls'},{title:'累计秒',dataIndex:'seconds'}]} />
    <h3>问答记录</h3>
    <Table size="small" rowKey="task_id" dataSource={[...(stats?.items || [])].reverse()} pagination={{pageSize:10}} scroll={{x:700}}
      expandable={{expandedRowRender:r=><div>
        {r.dependency_chain && <div>
          <strong>依赖关键链 · {r.dependency_chain.seconds} 秒</strong>
          <p>{r.dependency_chain.nodes.map(node=>`${node.node_id}（${node.seconds} 秒）`).join(' → ')}</p>
          <p>按执行账本中各节点的起止时间，显示实测节点执行时长之和最长的一条依赖路径。节点间的等待单独统计。</p>
        </div>}
        {r.dependency_chain_reason && <p>依赖关键链暂缺 · {r.dependency_chain_reason}</p>}
        {r.lock_wait && <p>事务锁采集 {r.lock_wait.platform_lock_attempts} 次 · 进程内锁等待 {r.lock_wait.process_lock_wait_seconds} 秒 · PostgreSQL 事务锁等待 {r.lock_wait.advisory_lock_wait_seconds} 秒</p>}
        {!!r.node_ready_waits?.length && <Table size="small" rowKey="attempt_id" dataSource={r.node_ready_waits}
          pagination={false} scroll={{x:540}} columns={[{title:'节点',dataIndex:'node_id'},{title:'角色',dataIndex:'role'},
            {title:'就绪时间',dataIndex:'ready_at'},{title:'启动事件时间',dataIndex:'started_at'},{title:'就绪等待秒',dataIndex:'seconds'}]} />}
        <p>路由原因 {r.route_reason || '未知'} · 领取时 Worker 活跃 {r.worker_active_count ?? '未知'} · 回放客户端 {r.replay_clients ?? '未知'}</p>
        {r.failure_stage && <p>失败阶段 {r.failure_stage} · {r.error_code}</p>}
        <ul>{Object.entries(r.stage_seconds??{}).sort((a,b)=>b[1]-a[1]).map(([phase,duration])=><li key={phase}>{phase} · {duration} 秒</li>)}</ul>
        <EventLog taskId={r.task_id} active={r.status==='running'||r.status==='queued'}/>
      </div>}}
      columns={[{title:'任务',dataIndex:'task_id',render:(v:string,r)=><a href={'/sessions/'+r.session_id+'/chat'} title={v}>{v.slice(0,10)}</a>},
        {title:'类型',dataIndex:'category'}, {title:'渠道',dataIndex:'channel',render:(v:string)=>valueLabels[v] || v},
        ...[['排队秒','queue_seconds'],['首进度秒','first_progress_seconds'],['首个结果秒','first_content_seconds'],['执行秒','execution_seconds']].map(([title,dataIndex])=>({title,dataIndex,render:(v:number|null)=>v??'—'})),
        {title:'执行路径',dataIndex:'route',render:(v:string)=>valueLabels[v] || v},
        {title:'渠道投递',render:(_,r)=>r.delivery_state==='delivered' ? `已送达 · ${seconds(r.delivery_seconds)}` : r.delivery_state==='failed' ? '失败' : r.delivery_state==='unknown' ? '待核对' : '—'},
        {title:'状态',dataIndex:'status'},{title:'响应秒',dataIndex:'elapsed_seconds',
          sorter:(a,b)=>(a.elapsed_seconds??-1)-(b.elapsed_seconds??-1)},
        {title:'依赖链秒',render:(_,r)=>r.dependency_chain?.seconds ?? '—'},
        {title:'Token',dataIndex:'total_tokens',render:(v:number|null)=>v??'未知'},
        {title:'成本 USD',render:(_,r)=>r.cost_usd==null?'未定价':`${r.cost_usd}（${r.cost_status}）`},
        {title:'已验证检查点',dataIndex:'checkpoint_count'}]} />
    <p>缺少供应商计价配置时显示“未定价”，缺少用量时显示“未知”。本地质量门禁：<code>powershell -ExecutionPolicy Bypass -File scripts/ci.ps1</code>。</p>
  </>;
}

type BusinessMetric = { id: string; name: string; version: string; unit: string; grain: string;
  definition: string; null_policy: string; tables: string[]; owner: string; dimensions?: string[] };
function Metrics({ domain }: { domain: string }) {
  const { sessionId } = useParams();
  const metrics = useQuery({ queryKey: ['engineering-metrics', domain], queryFn: () =>
    engineeringAPI<{ items: BusinessMetric[] }>('/engineering/metrics' + (domain === 'olist' ? '' : '?domain=' + domain)) });
  const [selected, setSelected] = useState<string>(), [start, setStart] = useState(''), [end, setEnd] = useState('');
  const [taskId, setTaskId] = useState<string>(), [busy, setBusy] = useState(false), [error, setError] = useState<Error>();
  const detail = metrics.data?.items.find(m => m.id === selected);
  const task = useQuery({ queryKey: ['metric-query', taskId], enabled: !!taskId,
    queryFn: () => engineeringAPI<{status: string; error?: string; result?: {final_response?: string;
      semantic_metric?: {version: string; source_id: string; definition_sha256: string}}}>(`/tasks/${taskId}`),
    refetchInterval: q => ['succeeded', 'failed', 'cancelled', 'interrupted', 'waiting_user'].includes(q.state.data?.status || '') ? false : 1500 });
  async function run() {
    setBusy(true); setError(undefined);
    try { const result = await engineeringAPI<{task_id: string}>(`/sessions/${sessionId}/metrics/query`, {
      metric_id: selected, start_date: start || null, end_date: end || null, source_id: 'olist' }); setTaskId(result.task_id); }
    catch(e) { setError(e as Error); } finally { setBusy(false); }
  }
  return <>
    <h3>业务指标目录</h3>{domain === 'support' ? <p>售后指标按工单关闭日期统计。选择同一制度生效期内的起止日期，或在组合查询中指定制度基准日。</p> : <p>先确认订单状态、统计粒度和金额含义，再查询。以下是 Olist 的显式示例口径；成交额、支付额和运费分别定义，避免多表连接导致重复计算。</p>}
    {metrics.error && <ErrorNotice error={metrics.error} retry={() => void metrics.refetch()} />}
    {domain === 'olist' && <label>选择指标 <Select aria-label="选择业务指标" value={selected} placeholder="查看口径后运行" onChange={setSelected}
      style={{ minWidth: 240, maxWidth: '100%' }} options={metrics.data?.items.map(m => ({ value: m.id, label: m.name }))} /></label>}
    {detail && <>
      <Descriptions column={1} size="small" bordered items={[
        {key:'definition',label:'计算口径',children:detail.definition},
        {key:'version',label:'版本',children:detail.version},
        {key:'grain',label:'统计粒度',children:detail.grain},
        {key:'unit',label:'单位',children:detail.unit},
        {key:'null',label:'空值处理',children:detail.null_policy},
        {key:'source',label:'数据来源',children:detail.tables.join('、')},
        {key:'dimensions',label:'可用维度',children:detail.dimensions?.map(
          dimension => dimension === 'customer_state' ? '客户所在州' : '购买月份').join('、')},
      ]} />
      <div className="engineering-toolbar">
        <label>开始日期<Input type="date" value={start} onChange={e => setStart(e.target.value)} /></label>
        <label>结束日期（不包含）<Input type="date" value={end} onChange={e => setEnd(e.target.value)} /></label>
        <Button type="primary" loading={busy} onClick={() => void run()}
          disabled={['queued','running'].includes(task.data?.status || '')}>按此口径查询</Button>
      </div>
    </>}
    {error && <ErrorNotice error={error} retry={() => void run()} />}
    {taskId && <p>任务 {taskId} · {task.data?.status || '已提交'} · 通过 Worker 执行，不调用模型</p>}
    {task.error && <ErrorNotice error={task.error} retry={() => void task.refetch()} />}
    {task.data?.error && <Alert type="error" title={task.data.error} />}
    {task.data?.result?.final_response && <Alert type={task.data.status === 'waiting_user' ? 'info' : 'success'}
      title={task.data.result.final_response}
      description={task.data.result.semantic_metric && `来源 ${task.data.result.semantic_metric.source_id} · 口径版本 ${task.data.result.semantic_metric.version}`} />}
    <Table rowKey="id" size="small" dataSource={metrics.data?.items} pagination={false} scroll={{ x: 700 }}
      columns={[{ title:'指标',dataIndex:'name' },{ title:'粒度',dataIndex:'grain' },
        { title:'单位',dataIndex:'unit' },{ title:'口径',dataIndex:'definition' }]} />
    {sessionId && !!metrics.data?.items.length && <SemanticRun domain={domain} sessionId={sessionId}
      options={metrics.data.items.map(item => ({ value: item.id, label: item.name }))} />}
  </>;
}

type BenchmarkReport = { version: string; suite_sha256: string; total: number; passed: number;
  elapsed_seconds: number; split: string; cases: { id: string; category: string; passed: boolean;
    detail: string; expected: unknown; actual: unknown; latency_ms: number }[] };
function Evaluations() {
  const { sessionId } = useParams();
  const [split, setSplit] = useState('all'), [busy, setBusy] = useState(false);
  const [error, setError] = useState<Error>();
  const [chosenRun, setChosenRun] = useState<string>();
  const runs = useQuery({ queryKey: ['engineering-evaluations'], queryFn: () =>
    engineeringAPI<{ items: { task_id: string; status: string; report: BenchmarkReport | null }[] }>('/engineering/evaluations'),
    refetchInterval: 2500 });
  const latest = runs.data?.items[0];
  const selectedRun = runs.data?.items.find(r => r.task_id === chosenRun) || latest;
  const report = selectedRun?.report;
  async function run() {
    setBusy(true); setError(undefined);
    try { const submitted = await engineeringAPI<{task_id:string}>(`/sessions/${sessionId}/evaluations?split=${split}`, {});
      setChosenRun(submitted.task_id); await runs.refetch(); }
    catch (e) { setError(e as Error); } finally { setBusy(false); }
  }
  return <>
    <QualityReports />
    <SemanticAcceptance />
    <BusinessAcceptance />
    <WorkflowEvaluations />
    <h3>回归基准</h3><p>100 条合成数据用例，覆盖文件指标、SQL 权限、报告局部修改和检索。80 条开发集、20 条保留集。此处成绩用于组件回归，不代表真实模型问答准确率。</p>
    <div className="engineering-toolbar">
      <label>评测范围 <Select aria-label="评测范围" value={split} onChange={setSplit} options={[
        { value: 'all', label: '全部 100 条' }, { value: 'development', label: '开发集 80 条' },
        { value: 'heldout', label: '保留集 20 条' }]} style={{ minWidth: 160 }} /></label>
      <Button type="primary" onClick={() => void run()} loading={busy}
        disabled={latest?.status === 'queued' || latest?.status === 'running'}>运行离线评测</Button>
      {latest && <Tag>{latest.status}</Tag>}
    </div>
    {error && <ErrorNotice error={error} retry={() => void run()} />}
    {runs.error && <ErrorNotice error={runs.error} retry={() => void runs.refetch()} />}
    {!!runs.data?.items.length && <label>查看历史结果 <Select aria-label="查看历史评测" value={selectedRun?.task_id}
      onChange={setChosenRun} style={{minWidth:250,maxWidth:'100%'}} options={runs.data.items.map(r => ({value:r.task_id,
        label:`${r.report?.split || '执行中'} · ${r.report ? `${r.report.passed}/${r.report.total}` : r.status} · ${r.task_id.slice(0,8)}`}))} /></label>}
    {report && <>
      <Alert showIcon type={report.passed === report.total ? 'success' : 'warning'}
        title={`${report.passed}/${report.total} 通过 · ${report.elapsed_seconds} 秒 · 无模型调用`} />
      <p>基准 {report.version} · {report.split} · 指纹 {report.suite_sha256.slice(0, 16)}</p>
      <Table rowKey="id" size="small" scroll={{ x: 600 }} dataSource={report.cases} pagination={{ pageSize: 10 }}
        columns={[{ title: '用例', dataIndex: 'id' }, { title: '分类', dataIndex: 'category' },
          { title: '结果', dataIndex: 'passed', render: (value: boolean) => <Tag color={value ? 'green' : 'red'}>{value ? '通过' : '失败'}</Tag> },
          { title: '耗时 ms', dataIndex: 'latency_ms' }, { title: '原因', dataIndex: 'detail' }]} />
    </>}
    <h3>真实问答基线</h3><p>真实模型的耗时与用量在“部署与观测”中汇总。带标准答案的线上评测可通过 scripts/eval_live.py --cases 执行；失败任务、空答案和缺少正向标准的用例均不能通过。</p>
  </>;
}
