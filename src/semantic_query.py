"""Closed Olist query compiler: preaggregate detail tables to avoid fan-out."""
from datetime import date
import hashlib
import json
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, model_validator
from src.semantic import catalog
from src.storage import StoreError

Metric = Literal['delivered_order_count', 'delivered_item_gmv', 'delivered_freight_total',
                 'delivered_payment_total', 'delivered_customer_count', 'delivered_item_aov']
Dimension = Literal['customer_state', 'purchase_month']


class SemanticQuery(BaseModel):
    model_config = ConfigDict(extra='forbid')
    metric_ids: list[Metric] = Field(min_length=1, max_length=6)
    dimensions: list[Dimension] = Field(default_factory=list, max_length=2)
    start_date: date | None = None
    end_date: date | None = None
    customer_states: list[str] = Field(default_factory=list, max_length=27)
    order_by: str | None = None
    descending: bool = True
    limit: int = Field(default=100, ge=1, le=1000)

    @model_validator(mode='after')
    def valid(self):
        if len(set(self.metric_ids)) != len(self.metric_ids) or len(set(self.dimensions)) != len(self.dimensions):
            raise ValueError('Duplicate metrics or dimensions')
        if self.start_date and self.end_date and self.start_date >= self.end_date:
            raise ValueError('End date must be later than start date (exclusive)')
        if any(len(s) != 2 or not s.isascii() or not s.isalpha() or s != s.upper() for s in self.customer_states):
            raise ValueError('States must be uppercase two-letter codes')
        if self.order_by and self.order_by not in [*self.metric_ids, *self.dimensions]:
            raise ValueError('Ordering must use a selected metric or dimension')
        return self


def compile_query(query: SemanticQuery) -> dict:
    definitions = {m['id']: m for m in catalog()}
    if not set(query.metric_ids) <= definitions.keys():
        raise StoreError('指标目录不包含所请求口径。', 422, 'metric_not_found')
    expressions = {
        'delivered_order_count': 'COUNT(DISTINCT o.order_id)',
        'delivered_item_gmv': 'SUM(i.item_gmv)',
        'delivered_freight_total': 'SUM(i.freight_total)',
        'delivered_payment_total': 'SUM(p.payment_total)',
        'delivered_customer_count': 'COUNT(DISTINCT c.customer_unique_id)',
        'delivered_item_aov': 'SUM(i.item_gmv)/NULLIF(COUNT(DISTINCT CASE WHEN i.item_rows>0 THEN o.order_id END),0)',
    }
    dims = {'customer_state': 'c.customer_state',
            'purchase_month': "date_trunc('month',o.order_purchase_timestamp)::date"}
    ctes, joins, tables, params = [], [], {'olist.orders'}, []
    if set(query.metric_ids) & {'delivered_item_gmv', 'delivered_freight_total', 'delivered_item_aov'}:
        ctes.append('items AS (SELECT order_id,SUM(price) AS item_gmv,SUM(freight_value) AS freight_total,'
                    'COUNT(*) AS item_rows FROM olist.order_items GROUP BY order_id)')
        joins.append('LEFT JOIN items i ON i.order_id=o.order_id')
        tables.add('olist.order_items')
    if 'delivered_payment_total' in query.metric_ids:
        ctes.append('payments AS (SELECT order_id,SUM(payment_value) AS payment_total '
                    'FROM olist.order_payments GROUP BY order_id)')
        joins.append('LEFT JOIN payments p ON p.order_id=o.order_id')
        tables.add('olist.order_payments')
    if ('delivered_customer_count' in query.metric_ids or 'customer_state' in query.dimensions
            or query.customer_states):
        # Customer counts ignore null identities, but other selected metrics
        # must not silently lose orders with a missing customer dimension.
        joins.append('LEFT JOIN olist.customers c ON c.customer_id=o.customer_id')
        tables.add('olist.customers')
    selections = [f'{dims[d]} AS {d}' for d in query.dimensions]
    selections.extend(f'{expressions[m]} AS {m}' for m in query.metric_ids)
    conditions = ["o.order_status='delivered'"]
    for value, operator in ((query.start_date, '>='), (query.end_date, '<')):
        if value:
            params.append(value.isoformat())
            conditions.append(f'o.order_purchase_timestamp {operator} ${len(params)}::date')
    if query.customer_states:
        placeholders = []
        for state in dict.fromkeys(query.customer_states):
            params.append(state)
            placeholders.append(f'${len(params)}')
        conditions.append('c.customer_state IN (' + ','.join(placeholders) + ')')
    sql = ('WITH ' + ','.join(ctes) + ' ' if ctes else '')
    sql += 'SELECT ' + ','.join(selections) + ' FROM olist.orders o ' + ' '.join(joins)
    sql += ' WHERE ' + ' AND '.join(conditions)
    if query.dimensions:
        sql += ' GROUP BY ' + ','.join(dims[d] for d in query.dimensions)
    ordering = query.order_by or (query.dimensions[0] if query.dimensions else None)
    if ordering:
        sql += ' ORDER BY ' + ordering + (' DESC' if query.descending else ' ASC') + ' NULLS LAST'
        for dimension in query.dimensions:
            if dimension != ordering:
                sql += ',' + dimension + ' ASC NULLS LAST'
    if query.dimensions:
        params.append(query.limit)
        sql += f' LIMIT ${len(params)}'
    selected = [definitions[m] for m in query.metric_ids]
    signature = dict(query=query.model_dump(mode='json'), definitions=selected, compiler='olist-semantic-v1')
    return dict(sql=sql, params=params, tables=sorted(tables), definitions=selected,
        query=query.model_dump(mode='json'), compiler_version='olist-semantic-v1',
        definition_sha256=hashlib.sha256(json.dumps(signature, sort_keys=True).encode()).hexdigest())
