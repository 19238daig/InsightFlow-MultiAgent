"""Business definitions shipped with the application. Database drafts copy this trusted bundle."""
from functools import lru_cache
from hashlib import sha256
import json
from pathlib import Path

from src.storage import StoreError


DIRECTORY = Path(__file__).resolve().parents[1] / 'config/metrics'


def digest(value) -> str:
    return sha256(json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(',', ':')).encode()).hexdigest()


@lru_cache(maxsize=1)
def _builtin():
    manifest = json.loads((DIRECTORY / 'olist-v1.json').read_text(encoding='utf-8'))
    ontology = json.loads((DIRECTORY / 'olist-ontology-v1.json').read_text(encoding='utf-8'))
    entities, relationships = ontology['entities'], ontology['relationships']
    assert all(r['from'] in entities and r['to'] in entities for r in relationships.values())
    metrics = {}
    for metric in manifest['metrics']:
        mid = metric['id']
        measure = ontology['measures'][mid]
        metrics[mid] = {**metric, 'dimensions': list(ontology['dimensions']),
                        'time_role': ontology['time_role'], 'additivity': measure['additivity']}
    return {'id': manifest['version'], 'ontology': ontology, 'metrics': metrics, 'policy_version': 'olist-policy-v1'}


DOMAIN_IDS = ('olist', 'support')


@lru_cache(maxsize=1)
def _support():
    from src.file_domains import packaged_contracts
    bundle = json.loads((DIRECTORY / 'support-v1.json').read_text(encoding='utf-8'))
    bundle['policies'] = next(c['policies'] for c in packaged_contracts() if c['version'] == bundle['policy_version'])
    ontology = bundle['ontology']
    ontology['measures'] = {}
    table = ontology['entities']['Ticket']['table']
    for mid, metric in bundle['metrics'].items():
        metric.update(id=mid, version='1.0.0', tables=[table], dimensions=list(ontology['dimensions']),
                      grain='唯一已关闭工单', owner='售后业务', time_role='closed_on')
        columns = ['ticket_id','closed_on'] + ([] if metric['operator']=='count' else ['handling_hours'])
        ontology['measures'][mid] = dict(columns=[table+'.'+c for c in columns], relationship='ticket_policy')
    return bundle


def task_domain(task):
    return 'support' if task.database_source_ids == ['support'] else 'olist'


def builtin_bundle(domain='olist'):
    from copy import deepcopy
    require_source(domain)
    return deepcopy(_support() if domain == 'support' else _builtin())


def metric_definitions(bundle=None, query=''):
    bundle = bundle or builtin_bundle()
    words = query.casefold().split()
    return [metric for metric in bundle['metrics'].values() if not words or any(
        word in json.dumps(metric, ensure_ascii=False).casefold() for word in words)]


def require_source(source_id):
    if source_id not in DOMAIN_IDS:
        raise StoreError('此来源没有登记标准指标。', 422, 'semantic_source_not_supported')
