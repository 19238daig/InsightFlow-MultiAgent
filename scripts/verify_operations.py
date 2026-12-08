"""Run the mixed workload on a fresh, keyless local Compose project with isolated volumes."""
import argparse
import json
from pathlib import Path
import subprocess
import sys
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.demo_stack import initialize


def run(port, clients, rounds):
    name = 'ds-cluster-mixed-'+uuid4().hex[:10]
    folder = ROOT/'.runtime'/name
    initialize(folder, name, port)
    env = folder/'demo.env'
    # Mount only application source and synthetic definitions; keep local workspaces out.
    mounts = [f'{(ROOT/path).as_posix()}:/app/{path}:ro' for path in ('src','scripts','config','templates')]
    settings = {'WORKSPACE_DAILY_TASK_LIMIT':'0','KB_BACKGROUND_INDEXING':'false','API_KEY':'',
                'PERF_TRACE_ENABLED':'true','CONTEXT_POLICY':'enforce','AUTO_SOURCE_ENABLED':'true',
                'WORKFLOW_FAST_PATHS':'true','REPORT_DIRECT_EDITS_ENABLED':'true','MODEL_STREAMING_ENABLED':'false'}
    override = folder/'replay-compose.json'
    compose = ['docker','compose','--project-name',name,'--env-file',str(env),'-f',str(ROOT/'docker-compose.demo.yml'),'-f',str(override)]
    outcomes=[]
    try:
        for count in (1,2):
            options={**settings,'WORKER_MODE':'single' if count==1 else 'leased'}
            override.write_text(json.dumps({'services':{k:{'volumes':mounts,'environment':options}
                                                    for k in ('api','worker','initialize')}}),encoding='utf-8')
            subprocess.run(compose+['up','-d','--scale','worker='+str(count),'--wait','--wait-timeout','210'],check=True)
            for n in clients:
                command=compose+['exec','-T','api','python','scripts/replay_mixed_workload.py','--clients',str(n),'--rounds',str(rounds)]
                result=subprocess.run(command,capture_output=True,timeout=900)
                (folder/f'{count}w-{n}c.stderr').write_bytes(result.stderr)
                (folder/f'{count}w-{n}c.json').write_bytes(result.stdout)
                if result.returncode:
                    raise RuntimeError(f'Workload failed for {count} workers / {n} clients. Inspect {folder}')
                data=json.loads(result.stdout)
                outcomes.append(dict(workers=count,clients=n,fixture_sha256=data['fixture_sha256'],rows=len(data['rows']),
                    passed=data['all_passed'],latency=data['latency'],peak_queued=data['peak_queued'],
                    terminal_tasks_per_second=data['terminal_tasks_per_second'], overlap=data['mixed_execution_overlapped']))
                (folder/'summary.json').write_text(json.dumps(outcomes,indent=2),encoding='utf-8')
                print(f'{count} workers / {n} clients: {len(data["rows"])} tasks verified',flush=True)
    finally:
        subprocess.run(compose+['down'],check=True)
    print(folder)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--port',type=int,default=18563)
    parser.add_argument('--clients',type=int,choices=range(1,17),nargs='+',default=[1,4,8])
    parser.add_argument('--rounds',type=int,choices=range(1,26),default=1)
    args=parser.parse_args()
    run(args.port,args.clients,args.rounds)
