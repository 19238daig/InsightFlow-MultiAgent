"""After-sales compiler. Inputs are typed IDs and bound values from the approved release."""
from datetime import date, timedelta
import re

from src.semantic_catalog import digest
from src.storage import StoreError

TABLE = 'support.closed_tickets'
DIMS = {'queue': 'queue', 'closed_month': "date_trunc('month',closed_on)::date"}


def match_question(question, bundle, *, report=False):
    """Return a typed plan only after consuming the complete supported question."""
    from src.semantic_query import SemanticQuery
    from src.source_selection import Selection
    text = re.sub(r'\s+', '', question).strip('。？?')
    metric = next((m for m in bundle['metrics'].values()
                   if any(a.casefold() in text.casefold() for a in [m['name'], *m.get('aliases', [])])), None)
    if metric is None:
        return None
    aliases = '|'.join(re.escape(a) for a in [metric['name'], *metric.get('aliases', [])])
    syntax = (r'(?:请|帮我)?(?:生成|查看|统计|查询|计算)?(?:售后数据库|售后工单库)?'
              r'(?:(\d{4})年(?:(\d{1,2})月)?)?(?:按(处理队列|队列|关闭月份|月))?'
              r'(?:统计|查询)?(?:'+aliases+r')(?:是多少|多少)?(月报|报告)?'
              r'(?:[，,]?按(\d{4}-\d{2}-\d{2})(?:生效的)?制度)?')
    matched = re.fullmatch(syntax, text, re.I)
    if not matched:
        return None
    year, month, grouping, output, basis = matched.groups()
    grouping = {'处理队列':'queue','队列':'queue','关闭月份':'closed_month','月':'closed_month'}.get(grouping)
    report = bool(report or output)
    if report and not grouping:
        grouping = 'queue'
    try:
        start = date(int(year), int(month or 1), 1) if year else None
        end = (date(start.year + (start.month == 12), start.month % 12 + 1, 1) if month else
               date(start.year + 1,1,1)) if start else None
        query = SemanticQuery(source_id='support',metric_ids=[metric['id']], start_date=start, end_date=end,
            policy_as_of=basis,dimensions=[grouping] if grouping else [],order_by=metric['id'] if report else None,limit=50)
        plan = compile_support(query,bundle)
    except (ValueError,StoreError):
        return Selection('support_policy', question='请指定关闭月份或制度基准日，例如“2025年8月售后工单超时率”。')
    return Selection('approved_report' if report else 'approved_metric',sources=['support'],
                     tables={'support':plan['tables']},query=query.model_dump(mode='json'),html_report=report)


def select_policy(query, bundle):
    policies = bundle['policies']
    if query.policy_as_of:
        day = query.policy_as_of.isoformat()
        return next((p for p in policies if p['start'] <= day < p['end']), None)
    if query.start_date and query.end_date:
        return next((p for p in policies if p['start'] <= query.start_date.isoformat()
                     and query.end_date.isoformat() <= p['end']), None)
    return None


def compile_support(query, bundle):
    definitions = bundle['metrics']
    if (not set(query.metric_ids) <= definitions.keys() or not set(query.dimensions) <= DIMS.keys()
            or query.customer_states or query.comparison):
        raise StoreError('所选指标、维度或筛选不属于售后工单域。',422,'invalid_support_query')
    policy = select_policy(query, bundle)
    if not policy:
        raise StoreError('请指定制度基准日，或将关闭日期限定在同一制度生效期。',422,'semantic_policy_required')
    start = query.start_date or date.fromisoformat(policy['start'])
    end = query.end_date or (query.policy_as_of + timedelta(days=1) if query.policy_as_of else date.fromisoformat(policy['end']))
    if end <= start:
        raise StoreError('关闭时间范围为空。',422,'invalid_support_query')
    params = [start.isoformat(),end.isoformat()]
    selected = [definitions[m] for m in query.metric_ids]
    if any(m['operator'] != 'count' for m in selected):
        params.append(policy['threshold'])
    expressions = [DIMS[d]+' AS '+d for d in query.dimensions]
    for metric in selected:
        op = metric['operator']
        expr = 'COUNT(*)'
        if op != 'count':
            condition = {'late': '>', 'met': '<='}[metric['condition']]
            count = f'COUNT(*) FILTER (WHERE handling_hours {condition} $3)'
            expr = {'count_if': count, 'percent_if': f'100.0 * {count} / NULLIF(COUNT(*),0)'}[op]
        if not re.fullmatch(r'[a-z][a-z0-9_]{0,62}', metric['id']):
            raise ValueError('Invalid released metric identifier')
        expressions.append(expr+' AS '+metric['id'])
    sql = 'SELECT '+', '.join(expressions)+' FROM '+TABLE+' WHERE closed_on >= $1::date AND closed_on < $2::date'
    if query.queues:
        binds = []
        for queue in dict.fromkeys(query.queues):
            params.append(queue)
            binds.append('$'+str(len(params)))
        sql += ' AND queue IN ('+', '.join(binds)+')'
    if query.dimensions:
        sql += ' GROUP BY '+', '.join(DIMS[d] for d in query.dimensions)
        order = query.order_by or query.dimensions[0]
        sql += ' ORDER BY '+ order + (' DESC' if query.descending else ' ASC') + ' NULLS LAST'
        sql += ''.join(', '+d+' ASC' for d in query.dimensions if d != order)
        params.append(query.limit)
        sql += ' LIMIT $'+str(len(params))
    columns = {TABLE+'.closed_on', TABLE+'.ticket_id'}
    columns.update(c for m in selected for c in bundle['ontology']['measures'][m['id']]['columns'])
    columns.update(bundle['ontology']['dimensions'][d]['column'] for d in query.dimensions)
    if query.queues:
        columns.add(TABLE+'.queue')
    plan = dict(release_id=bundle['id'], release_sha256=digest(bundle),ontology_id=bundle['ontology']['id'],
        policy_version=policy['version'], policy_document=policy['filename'], policy_clause=policy['clause'],
        source_id='support',time_role='closed_on',timezone=bundle['ontology']['timezone'],calendar='gregorian',
        query=query.model_dump(mode='json'),compiler_version='support-v1',columns=sorted(columns),tables=[TABLE],
        relationships=['ticket_policy']+(['ticket_queue'] if TABLE+'.queue' in columns else []),
        limit_applied=bool(query.dimensions))
    return dict(sql=sql, params=params, definitions=selected, **plan, definition_sha256=digest(plan))
