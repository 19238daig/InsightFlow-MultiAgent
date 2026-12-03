"""Closed year-over-year contract for delivered item GMV by customer state."""
from calendar import monthrange
from datetime import date, timedelta
import re

from src.semantic_catalog import digest
from src.storage import StoreError


GMV = 'delivered_item_gmv'
ORDER_COLUMNS = {GMV, 'prior_gmv', 'gmv_difference', 'yoy_percent', 'customer_state'}
CONTRACT = {
    'version': 'olist-customer-state-gmv-yoy-v1',
    'metric': GMV, 'dimension': 'customer_state', 'period': 'calendar_month',
    'formula': '（本期商品成交额－上年同月商品成交额）÷ 上年同月商品成交额 × 100%',
    'null_policy': '任一期覆盖不全、缺失或基期为零时不计算同比百分比。',
}


def enabled(settings):
    from src.semantic_governance import workspace_id
    pilots = {value.strip() for value in settings.semantic_yoy_workspaces.split(',') if value.strip()}
    return settings.semantic_yoy_enabled and workspace_id() in pilots


def supports(bundle):
    return bundle.get('comparisons', {}).get('year_over_year') == CONTRACT

def month_end(start):
    return start + timedelta(days=monthrange(start.year, start.month)[1])


def validate_comparison(query):
    start = query.start_date
    if (query.metric_ids != [GMV] or query.dimensions != ['customer_state'] or not start
            or not 2 <= start.year <= 9998 or start.day != 1 or query.end_date != month_end(start)):
        raise ValueError('同比仅支持按客户州和一个完整的购买月份比较已交付商品成交额。')


def compile_comparison(query, bundle, *, allow_builtin_demo=False):
    if not supports(bundle) and not (allow_builtin_demo and bundle['id'] == 'olist-v1'):
        raise StoreError('当前口径版本未发布客户州商品成交额同比，请提交并审核新版口径。', 409,
                         'semantic_comparison_unavailable')
    if (GMV not in bundle['metrics'] or bundle['ontology']['measures'][GMV]['expression'] != 'SUM(i.item_gmv)'
            or 'customer_state' not in bundle['metrics'][GMV]['dimensions']):
        raise StoreError('当前口径与客户州商品成交额同比定义不兼容。', 409, 'semantic_comparison_unavailable')
    start, end = query.start_date, query.end_date
    prior_start = start.replace(year=start.year - 1)
    prior_end = month_end(prior_start)
    periods = dict(current=[start.isoformat(), end.isoformat()],
                   prior=[prior_start.isoformat(), prior_end.isoformat()])
    params = [*periods['current'], *periods['prior']]
    state_filter = ''
    if query.customer_states:
        markers = []
        for state in dict.fromkeys(query.customer_states):
            params.append(state)
            markers.append(f'${len(params)}')
        state_filter = ' AND c.customer_state IN (' + ', '.join(markers) + ')'
    sort_key = query.order_by or 'yoy_percent'
    if sort_key not in ORDER_COLUMNS:
        raise ValueError('未知同比排序字段。')
    params.append(query.limit)
    # Same snapshot and one scan of the qualifying cohorts. Including both
    # periods before grouping retains states present in just one cohort.
    sql = f"""
        WITH coverage AS (
            SELECT min(order_purchase_timestamp)::date AS first_day,
                   max(order_purchase_timestamp)::date AS last_day FROM olist.orders
        ), items AS (
            SELECT order_id, sum(price) AS gmv FROM olist.order_items GROUP BY order_id
        ), cohorts AS (
            SELECT c.customer_state, o.order_purchase_timestamp >= $1::date AS current_period, i.gmv
            FROM olist.orders o LEFT JOIN items i ON i.order_id = o.order_id
            LEFT JOIN olist.customers c ON c.customer_id = o.customer_id
            WHERE o.order_status = 'delivered'
              AND ((o.order_purchase_timestamp >= $1::date AND o.order_purchase_timestamp < $2::date)
                OR (o.order_purchase_timestamp >= $3::date AND o.order_purchase_timestamp < $4::date))
              {state_filter}
        ), amounts AS (
            SELECT customer_state,
                   sum(gmv) FILTER (WHERE current_period) AS delivered_item_gmv,
                   sum(gmv) FILTER (WHERE NOT current_period) AS prior_gmv
            FROM cohorts GROUP BY customer_state
        ), compared AS (
            SELECT a.*, CASE
                WHEN last_day < $1::date OR first_day >= $2::date THEN 'current_absent'
                WHEN last_day < $3::date OR first_day >= $4::date THEN 'prior_absent'
                WHEN first_day > $1::date OR last_day < $2::date - 1 THEN 'current_partial'
                WHEN first_day > $3::date OR last_day < $4::date - 1 THEN 'prior_partial'
                WHEN delivered_item_gmv IS NULL THEN 'current_missing'
                WHEN prior_gmv IS NULL THEN 'prior_missing'
                WHEN prior_gmv = 0 THEN 'zero_base'
                ELSE 'comparable' END AS comparison_status
            FROM amounts a CROSS JOIN coverage
        )
        SELECT customer_state, delivered_item_gmv, prior_gmv, comparison_status,
               CASE WHEN comparison_status IN ('comparable', 'zero_base')
                    THEN delivered_item_gmv - prior_gmv END AS gmv_difference,
               CASE WHEN comparison_status = 'comparable'
                    THEN (delivered_item_gmv - prior_gmv) * 100 / NULLIF(prior_gmv, 0) END AS yoy_percent
        FROM compared ORDER BY {sort_key} {'DESC' if query.descending else 'ASC'} NULLS LAST,
            customer_state ASC NULLS LAST LIMIT ${len(params)}
    """
    ontology = bundle['ontology']
    plan = dict(release_id=bundle['id'], release_sha256=digest(bundle), ontology_id=ontology['id'],
                policy_version=bundle['policy_version'], source_id=ontology['source_id'],
                time_role=ontology['time_role'], timezone=ontology['timezone'], calendar=ontology['calendar'],
                query=query.model_dump(mode='json'), compiler_version=CONTRACT['version'],
                comparison={**CONTRACT, **periods}, relationships=['order_customer', 'order_items'],
                columns=['olist.customers.customer_id', 'olist.customers.customer_state',
                         'olist.order_items.order_id', 'olist.order_items.price', 'olist.orders.customer_id',
                         'olist.orders.order_id', 'olist.orders.order_purchase_timestamp', 'olist.orders.order_status'],
                tables=['olist.customers', 'olist.order_items', 'olist.orders'], limit_applied=True)
    return dict(sql=sql.strip(), params=params, definitions=[bundle['metrics'][GMV]],
                **plan, definition_sha256=digest(plan))


def match_question(question):
    """Only consume the supported month, scope, metric, comparison and format."""
    from src.semantic_query import SemanticQuery
    text = re.sub(r'[\s，,。？?！!]', '', question.casefold())
    if ('同比' not in text and '去年同月' not in text and '上年同期' not in text) or '州' not in text:
        return None
    match = re.fullmatch(
        r'(?:请|请问|帮我)?(?:生成|比较|查询|统计|分析|查看)?(?:一份|一下)?(?:olist)?'
        r'(\d{4})年(\d{1,2})月(?:份)?(?:olist)?(?:的)?(?:按|各|按各)?客户(?:所在)?州(?:的)?'
        r'(?:已交付(?:订单)?(?:的)?)?商品(?:成交额|销售额|gmv)(?:的)?'
        r'(?:同比|(?:与|比|相比)?(?:去年同月|上年同期))(?:变化|增长|增幅|变化率|增长率|相比)?'
        r'(?:多少|如何|是多少)?(?:的)?(?:(?:html|网页|分析)?报告)?', text)
    if not match or not 2 <= int(match[1]) <= 9998 or not 1 <= int(match[2]) <= 12:
        return None
    start = date(int(match[1]), int(match[2]), 1)
    return SemanticQuery(metric_ids=[GMV], dimensions=['customer_state'], comparison='year_over_year',
                         start_date=start, end_date=month_end(start), order_by='yoy_percent', limit=50)
