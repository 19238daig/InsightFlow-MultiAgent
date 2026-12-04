"""Read back two versions already delivered in one bound private chat. Output contains no report contents."""
import argparse
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.channels.feishu.__main__ import options
from src.channels.feishu.engine import Engine
from src.channels.feishu.transport import Transport
from src.reporting import ReportService
from src.schemas import TaskSpec
from src.storage import Store


def verify(engine, first, second):
    store = engine.store
    with store.platform.connection() as conn:
        identities = conn.execute("""SELECT body->>'identity' FROM ds_platform.records
            WHERE starts_with(path,'channels/feishu/identity/') AND body->>'app'=%s""",
            (engine.config.app,)).fetchall()
        if len(identities) != 1:
            raise ValueError('Receipt audit requires one unambiguous pilot binding')
        rows = conn.execute("""SELECT body FROM ds_platform.records WHERE starts_with(path,'channels/feishu/out/')
            AND body->>'app'=%s AND body->>'destination'='private' AND body->>'state'='done'
            AND body ? 'file_key' AND body ? 'message_id' ORDER BY updated_at DESC""",(engine.config.app,)).fetchall()
    candidates = {}
    for (out,) in rows:
        e = engine.book.get('in',out['incoming'])
        if not e or e['group'] or e['identity'] != identities[0][0] or not engine.allowed(e):
            continue
        aid = out['artifact']
        with engine.book.authorized(e):
            task = engine.task(e['task'])
            if aid not in (task.get('result') or {}).get('report_ids',[]):
                continue
            version = next((v for v in engine.reports(e,task) if any(a['artifact_id']==aid for a in v['artifacts'])),None)
            if version and version['number'] in (first,second) and store.get_artifact(aid).mime_type == 'text/html':
                candidates.setdefault(e['session'],{}).setdefault(version['number'],(e,out))
    pairs = [pair for pair in candidates.values() if first in pair and second in pair]
    if len(pairs) != 1:
        raise ValueError(f'Found {len(pairs)} private sessions with both requested delivered versions')
    proofs = []
    for number in (first,second):
        event,out = pairs[0][number]
        with engine.book.authorized(event):
            task = engine.task(event['task'])
            aid = out['artifact']
            ReportService(store).read_report(TaskSpec.model_validate(task['spec']),aid)
            artifact = store.get_artifact(aid)
            size = store.resolve_artifact(aid).stat().st_size
            checksum = hashlib.sha256()
            received = 0
            transport = engine.transport
            with transport.http.stream('GET', 'im/v1/files/' + out['file_key'], headers=transport.headers()) as response:
                if response.status_code != 200:
                    response.read()
                    transport.check(response)
                for block in response.iter_bytes(chunk_size=65536):
                    received += len(block)
                    if received > size:
                        raise ValueError('Feishu file exceeds registered size')
                    checksum.update(block)
            digest = checksum.hexdigest()
            if received != size or digest != artifact.hash:
                raise ValueError('Feishu resource digest differs from registered version')
            proofs.append(dict(version=number,bytes=received,sha256=digest))
    if proofs[0]['sha256'] == proofs[1]['sha256']:
        raise ValueError('Both delivered versions have identical content')
    return dict(environment='real_feishu_private_chat',verification='private_delivery_receipt_and_app_owned_file_readback',
                client_download_verified=False,versions=proofs)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('versions',nargs=2,type=int)
    args=parser.parse_args()
    if not 0 < args.versions[0] < args.versions[1]:
        parser.error('Supply an earlier and a later version number')
    enabled,cfg,secret=options()
    if not enabled:
        parser.error('Feishu is disabled')
    transport=Transport(cfg.app,secret)
    try:
        proof=verify(Engine(Store(),cfg,transport),*args.versions)
        print(json.dumps(proof,indent=2))
    finally:
        transport.http.close()
