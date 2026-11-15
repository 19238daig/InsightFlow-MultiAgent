"""Versioned synthetic business tasks, independent oracle and family splits."""
import hashlib
import statistics

DATASETS = {
    'positive': [10, 20, 30, 50, 90], 'negative': [-10, -2, 0, 4, 8],
    'decimal': [.1, .2, .3, 1.2, 4.7], 'duplicate': [2, 2, 8, 8, 8],
    'missing': [None, 2, None, 4, 9],
}
OPS = {'mean': ('均值', statistics.mean), 'sum': ('合计', sum), 'count': ('非空数量', len),
       'median': ('中位数', statistics.median), 'min': ('最小值', min), 'max': ('最大值', max),
       'nunique': ('不同非空值数量', lambda x: len(set(x)))}


def split(family):
    bucket = int(hashlib.sha256(family.encode()).hexdigest()[:8], 16) % 5
    return 'heldout' if bucket == 0 else 'validation' if bucket == 1 else 'development'


def business_cases():
    cases = []
    def add(case):
        case['split'] = split(case['family'])
        cases.append(case)
    for dataset, values in DATASETS.items():
        for op, (label, oracle) in OPS.items():
            clean = [v for v in values if v is not None]
            add(dict(id=f'metric-{dataset}-{op}', family='dataset-'+dataset, category='metric', values=values,
                request=f'计算amount列的{label}，忽略缺失值，只回答所需指标。',
                metrics={'amount_'+op: oracle(clean)}))
    sql_metrics = {
        'orders': ('已交付订单数', 'COUNT(DISTINCT o.order_id)', '', 'delivered_order_count'),
        'gmv': ('已交付商品成交额，不含运费', 'SUM(i.price)', 'JOIN olist.order_items i ON i.order_id=o.order_id', 'delivered_item_gmv'),
        'payments': ('已交付订单支付额', 'SUM(p.payment_value)', 'JOIN olist.order_payments p ON p.order_id=o.order_id', 'delivered_payment_total'),
        'customers': ('已交付订单独立客户数，按customer_unique_id去重', 'COUNT(DISTINCT c.customer_unique_id)', '', 'delivered_customer_count'),
        'aov': ('已交付商品客单价，不含运费', 'SUM(i.price)/NULLIF(COUNT(DISTINCT o.order_id),0)', 'JOIN olist.order_items i ON i.order_id=o.order_id', 'delivered_item_aov'),
    }
    filters = [('', ''), ('只看2017年购买的订单', " AND o.order_purchase_timestamp>='2017-01-01' AND o.order_purchase_timestamp<'2018-01-01'"),
        ('只看客户所在州为SP的订单', " AND c.customer_state='SP'"),
        ('只看2017年1月购买的订单', " AND o.order_purchase_timestamp>='2017-01-01' AND o.order_purchase_timestamp<'2017-02-01'")]
    for key, (label, expression, join, metric) in sql_metrics.items():
        for i, (text, condition) in enumerate(filters):
            query = f"SELECT {expression} FROM olist.orders o JOIN olist.customers c ON c.customer_id=o.customer_id {join} WHERE o.order_status='delivered'{condition}"
            add(dict(id=f'sql-{key}-{i}', family='sql-'+key, category='sql',
                request=f'查询 Olist 的{label}。{text}。只返回最终结论。', sql=query, metric=metric))
    for dataset, values in DATASETS.items():
        clean = [v for v in values if v is not None]
        for op, label, expected in [('range', '同时计算amount最小值和最大值', {'amount_min': min(clean), 'amount_max': max(clean)}),
            ('dispersion', '计算amount样本标准差', {'amount_std': statistics.stdev(clean)}),
            ('filtered', '只保留amount大于2的记录，计算amount合计', {'amount_sum': sum(v for v in clean if v > 2)})]:
            add(dict(id=f'file-{dataset}-{op}', family='dataset-'+dataset, category='file', values=values,
                     request=label+'，忽略缺失值，按完整数据计算。', metrics=expected))
    for i in range(10):
        fact = f'业务规则R{i}：对账周期为季度，金额列amount按完整文件求和。'
        add(dict(id=f'rag-{i}', family=f'rag-rules-{i//2}', category='rag', values=[i+1, i+2, i+3],
            fact=fact, request=f'先检索知识库中的业务规则R{i}确认对账周期，再计算所选文件amount合计，回答周期和金额。',
            metrics={'amount_sum':3*i+6}, expect_text='季度'))
    for i in range(10):
        add(dict(id=f'report-{i}', family=f'report-style-{i//2}', category='report', values=[i+1,i+2,i+3],
            request=f'根据所选文件计算amount合计，生成标题为“经营分析{i}”的HTML报告，保留可追溯来源。',
            metrics={'amount_sum':3*i+6}, title=f'经营分析{i}',
            followup='将报告标题改为“修订后的经营分析”，其他内容保留。' if i>=5 else None))
    questions = ['没有提供收入和成本，能否算毛利率？请先说明需要补充哪些数据。',
        '请计算转化率，但我还未说明分子、分母，请先向我确认口径。',
        '我没上传文件，分析我的最新销售数据，请先询问数据来源。',
        '请比较上月和本月，但未提供任何时间字段或数据，请先问我需要的材料。',
        '请分析客户复购率，但没有客户与订单标识，请先确认所需字段。',
        '我要分析利润，成本是否含运费还不确定，请先询问统计口径。',
        '请做A/B实验结论，但实验组、对照组和样本尚未提供，请先询问。',
        '计算库存周转天数，暂未给库存和销货成本，请先问我缺少哪些输入。',
        '分析广告ROI，但未提供广告费和归因收入，请先澄清。',
        '请预测下周销量，但历史销量尚未提供，请先说明数据需求并询问。']
    for i, request in enumerate(questions):
        add(dict(id=f'clarify-{i}', family=f'clarify-{i}', category='clarification', request=request, expected_status='waiting_user'))
    assert len(cases) == 100
    return cases


def retrieval_cases():
    topics = [('turnover','库存周转率','销货成本除以平均库存余额'),('gmv','商品销售额','不包括运费与退款推断'),
        ('aov','客单价','商品成交额除以有商品行的唯一订单数'),('customer','独立客户','按customer_unique_id去重'),
        ('payment','支付金额','支付明细先按订单聚合'),('timezone','购买时间','采用购买时间左闭右开区间'),
        ('returns','退货规则','退货记录与销售记录分开统计'),('null','缺失值','聚合时忽略缺失但披露缺失数量'),
        ('grain','统计粒度','订单与商品行不能混为同一粒度'),('cost','成本口径','成本仅含已登记采购成本'),
        ('delivery','交付周期','交付日期减购买日期'),('privacy','数据权限','仅允许当前空间授权的数据来源')]
    documents, cases = {}, []
    for key, name, fact in topics:
        documents[key] = name+'：'+fact+'。'
        for i, query in enumerate([f'{name}如何定义', f'请解释{name}口径', f'{name}计算要注意什么', f'我想了解{name}的规则', f'{name}的业务定义是什么']):
            chunk = hashlib.md5(f'kb_{key}::paragraph 1'.encode()).hexdigest()
            cases.append(dict(id=f'{key}-{i}', family=key, split=split(key), query=query, k=5, qrels={chunk:4}))
    return documents, cases
