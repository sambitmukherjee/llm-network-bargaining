"""Local-only atomic execution/resume for the frozen rule-based inventory."""

import argparse
from concurrent.futures import ProcessPoolExecutor, as_completed
import json
import os
from pathlib import Path
import platform
import socket
import sys
import time
import traceback
import uuid

import networkx as nx
import numpy as np

from .engine import run_episode
from .networks import get_network
from .rule_based_agents import KeyedDraws, RuleBasedAgent, node_seed
from .rule_based_records import (SCHEMA, digest, encoded, file_sha256, iter_jobs,
                                  utc_now, write_record)
from .rule_based_validation import validate_episode


def runtime():
    return {'python': platform.python_version(), 'python_full': sys.version,
            'executable': sys.executable, 'numpy': np.__version__, 'networkx': nx.__version__,
            'bit_generator': type(np.random.default_rng(0).bit_generator).__name__}


def atomic_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + f'.{uuid.uuid4().hex}.tmp')
    with temp.open('xb') as f:
        f.write(encoded(value) + b'\n')
        f.flush()
        os.fsync(f.fileno())
    os.replace(temp, path)


def simulate(job):
    network = get_network(job['network_id'])
    bases = {node: node_seed(job['block'], network.id, job['identity'], node) for node in network.nodes}
    agents = {node: RuleBasedAgent(job['agent'], KeyedDraws(bases[node])) for node in network.nodes}
    result = run_episode(network, agents, knowledge=job['knowledge'], n_rounds=24, n_phases=3,
                         episode_seed=job['environment_seed'])
    return result, bases


def load_frozen(root, project_root):
    root, project_root = Path(root), Path(project_root)
    ref = json.loads((root / 'manifest_ref.json').read_text())
    path = root / ref['path']
    if file_sha256(path) != ref['sha256']:
        raise ValueError('Frozen manifest hash mismatch')
    manifest = json.loads(path.read_text())
    if runtime() != manifest['runtime']:
        raise ValueError('Runtime differs from frozen runtime')
    for relative, h in manifest['code_hashes'].items():
        if file_sha256(project_root / relative) != h:
            raise ValueError(f'Frozen source changed: {relative}')
    for relative, h in manifest['frozen_artifacts'].items():
        if file_sha256(root / relative) != h:
            raise ValueError(f'Frozen inventory/input changed: {relative}')
    return manifest, ref['sha256']


def execute_job(job, root, manifest, manifest_hash):
    """Validate before resume/promotion. Retain attempts on every interruption/failure."""
    root = Path(root)
    output = root / job['artifact']
    attempt_id = uuid.uuid4().hex
    attempt_stem = root / 'attempts' / job['block'] / job['network_id'] / job['agent'] / (job['file_stem'] + '.' + attempt_id)
    receipt_path = Path(str(attempt_stem) + '.json')
    partial = Path(str(attempt_stem) + '.partial.jsonl.gz')
    started = utc_now()
    receipt = {'job_id': job['job_id'], 'attempt_id': attempt_id, 'status': 'running',
               'started_at': started, 'manifest_sha256': manifest_hash, 'artifact': job['artifact'],
               'pid': os.getpid(), 'hostname': socket.gethostname()}
    atomic_json(receipt_path, receipt)
    before = time.perf_counter()
    try:
        if output.exists():
            checked = validate_episode(output, expected_job=job, manifest_sha256=manifest_hash,
                                       code_hashes=manifest['code_hashes'])
            status = 'validated_existing'
        else:
            result, bases = simulate(job)
            header = {'type': 'header', 'schema': SCHEMA, 'job': job, 'job_sha256': digest(job),
                      'manifest_sha256': manifest_hash, 'code_hashes': manifest['code_hashes'],
                      'runtime': manifest['runtime'], 'node_policy_seeds': bases,
                      'protocol': {'rounds': 24, 'phases': 3, 'pie': 24},
                      'execution': {'attempt_id': attempt_id, 'started_at': started,
                                    'pid': os.getpid(), 'hostname': socket.gethostname()}}
            write_record(partial, header, result)
            checked = validate_episode(partial, expected_job=job, manifest_sha256=manifest_hash,
                                       code_hashes=manifest['code_hashes'])
            output.parent.mkdir(parents=True, exist_ok=True)
            # Hard-link creation is atomic and refuses to overwrite an existing
            # result, even if another process violated the root execution lock.
            os.link(partial, output)
            partial.unlink()
            status = 'completed'
        receipt.update(status=status, finished_at=utc_now(), elapsed_seconds=time.perf_counter() - before,
                       output_sha256=file_sha256(output), output_bytes=output.stat().st_size,
                       validation=checked)
    except BaseException as error:
        receipt.update(status='failed', finished_at=utc_now(), elapsed_seconds=time.perf_counter() - before,
                       error=f'{type(error).__name__}: {error}', traceback=traceback.format_exc(),
                       partial_artifact=str(partial.relative_to(root)) if partial.exists() else None)
        atomic_json(receipt_path, receipt)
        if isinstance(error, (KeyboardInterrupt, SystemExit)):
            raise
        return receipt
    atomic_json(receipt_path, receipt)
    return receipt


def _worker(args):
    return execute_job(*args)


def acquire_lock(root):
    """Refuse a live runner; preserve and recover a demonstrably dead local lock."""
    lock = root / '.execution.lock'
    if lock.exists():
        old = json.loads(lock.read_text())
        if old['hostname'] != socket.gethostname():
            raise RuntimeError('Execution lock belongs to another host')
        try:
            os.kill(old['pid'], 0)
        except ProcessLookupError:
            atomic_json(root / 'attempts/interrupted_execution_locks' / (uuid.uuid4().hex + '.json'), old)
            lock.unlink()
        else:
            raise RuntimeError('Execution lock belongs to a live process')
    with lock.open('x') as f:
        f.write(json.dumps({'pid': os.getpid(), 'started_at': utc_now(), 'hostname': socket.gethostname()}))
    return lock


def run_jobs(jobs, root, manifest, manifest_hash, *, workers=4, receipt_name='execution'):
    """A bounded local pool; completion is explicit and summaries survive restart."""
    root = Path(root)
    root.mkdir(parents=True, exist_ok=True)
    lock = acquire_lock(root)
    started_at, start = utc_now(), time.perf_counter()
    summary = {'started_at': started_at, 'manifest_sha256': manifest_hash, 'workers': workers,
               'intended': len(jobs), 'completed': 0, 'validated_existing': 0, 'failed': 0,
               'pending': len(jobs), 'status': 'running'}
    failures = []
    summary_path = root / 'checks' / (receipt_name + '.json')
    atomic_json(summary_path, summary)
    try:
        with ProcessPoolExecutor(max_workers=workers) as pool:
            futures = [pool.submit(_worker, (job, str(root), manifest, manifest_hash)) for job in jobs]
            try:
                for future in as_completed(futures):
                    receipt = future.result()
                    summary[receipt['status']] += 1
                    summary['pending'] -= 1
                    if receipt['status'] == 'failed':
                        failures.append({'job_id': receipt['job_id'], 'error': receipt['error']})
                    done = len(jobs) - summary['pending']
                    if done % 250 == 0 or summary['pending'] == 0 or receipt['status'] == 'failed':
                        summary.update(elapsed_seconds=time.perf_counter() - start, failures=failures)
                        atomic_json(summary_path, summary)
                        print(json.dumps({k: v for k, v in summary.items() if k != 'failures'}), flush=True)
            except BaseException:
                for future in futures:
                    future.cancel()
                raise
        summary['status'] = 'completed' if not summary['failed'] else 'failed'
    except BaseException:
        summary['status'] = 'interrupted'
        raise
    finally:
        summary.update(finished_at=utc_now(), elapsed_seconds=time.perf_counter() - start, failures=failures)
        atomic_json(summary_path, summary)
        lock.unlink()
    return summary


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, required=True)
    parser.add_argument('--project-root', type=Path, default=Path.cwd())
    parser.add_argument('--workers', type=int, default=4)
    args = parser.parse_args(argv)
    if not 1 <= args.workers <= 8:
        parser.error('workers must be between 1 and 8')
    manifest, h = load_frozen(args.root, args.project_root)
    jobs = list(iter_jobs(args.root))
    assert len(jobs) == 24480 and len({j['job_id'] for j in jobs}) == 24480
    result = run_jobs(jobs, args.root, manifest, h, workers=args.workers)
    return 0 if result['status'] == 'completed' else 1


if __name__ == '__main__':
    raise SystemExit(main())
