"""Independent replay/oracle tampering, atomic resume and scheduling checks."""

import gzip
import hashlib
import json
import os
from pathlib import Path
import socket
import subprocess
import sys

import pytest

from llm_network_bargaining.rule_based_agents import AGENTS
from llm_network_bargaining.rule_based_records import (digest, encoded, file_sha256,
    iter_rounds, read_episode, scientific_digest)
from llm_network_bargaining.rule_based_runner import execute_job, run_jobs, runtime
from llm_network_bargaining.rule_based_validation import validate_episode
from llm_network_bargaining.seeds import derive_seed

NETWORKS = ('pair','line3','line4','line5','star3','star4','stem','triangle')


def job(family='adaptive_aspiration', network='line5', identity=0):
    return {'job_id':f'technical-test/{network}/{identity}/{family}',
            'block':'technical-test','network_id':network,'identity':identity,
            'agent':family,'agent_version':'approved-v1','knowledge':'full_map',
            'environment_seed':derive_seed(20261216,'rule_based_baselines_v1','technical-test',
                                           'environment',network,identity),
            'pairing_key':f'technical-test/{network}/{identity}', 'source':None,
            'artifact':f'raw/{network}/{family}/{identity}.jsonl.gz','file_stem':str(identity)}


def manifest():
    return {'runtime':runtime(),'code_hashes':{'technical-fixture':'not-production'}}


@pytest.mark.parametrize('network', NETWORKS)
@pytest.mark.parametrize('family', AGENTS)
def test_complete_records_replay_policy_oracle_and_accounting(tmp_path, family, network):
    j = job(family,network)
    receipt = execute_job(j,tmp_path,manifest(),'technical-fixture')
    assert receipt['status'] == 'completed', receipt
    path = tmp_path / j['artifact']
    checked = validate_episode(path,expected_job=j,manifest_sha256='technical-fixture',
                               code_hashes=manifest()['code_hashes'])
    assert checked['passed'] and checked['rounds']==24 and checked['phases']==72
    rows = list(iter_rounds(path))
    assert len(rows)==24 and rows[0]['round']==1 and rows[-1]['round']==24
    assert sum(sum(row['points'].values()) for row in rows) == sum(read_episode(path)[3]['totals'].values())
    assert all(sum(row['points'].values())==24*len(row['deals']) for row in rows)


def rewrite(path, records):
    # Recompute envelopes: these tests must reach the replay/policy checks,
    # not stop merely because a file checksum detected a mutation.
    body = b''.join(encoded(r)+b'\n' for r in records[:-1])
    records[-1]['body_sha256'] = hashlib.sha256(body).hexdigest()
    records[-1]['scientific_sha256'] = scientific_digest(records[0],records[1:-2],records[-2]['rows'])
    with gzip.open(path,'wb') as f:
        f.write(body + encoded(records[-1]) + b'\n')


@pytest.mark.parametrize('mutation', ['action','threshold','seed','candidates','points','target','order','totals'])
def test_independent_verification_detects_self_consistent_envelope_tampering(tmp_path,mutation):
    j = job()
    assert execute_job(j,tmp_path,manifest(),'fixture')['status']=='completed'
    path = tmp_path/j['artifact']
    with gzip.open(path,'rt') as f: records=[json.loads(line) for line in f]
    turn = next(e for e in records if e['type']=='turn' and not e['auto'])
    if mutation=='action': turn['requested']['my_points']+=1
    if mutation=='threshold': turn['meta']['threshold']-=1
    if mutation=='seed': turn['meta']['draws'][0]['seed']+=1
    if mutation=='candidates': turn['meta']['draws'][0]['candidates'].append('ZZZ')
    if mutation=='points': next(e for e in records if e['type']=='round_end')['points']['A']+=1
    if mutation=='target': records[-2]['rows'][2]['targets']['A']+=1
    if mutation=='order': next(e for e in records if e['type']=='phase_start')['order'].reverse()
    if mutation=='totals': records[-1]['totals']['A']+=1
    rewrite(path,records)
    with pytest.raises((AssertionError,ValueError)):
        validate_episode(path,expected_job=j)


def test_partial_failure_retained_and_resume_is_idempotent(tmp_path,monkeypatch):
    import llm_network_bargaining.rule_based_runner as runner
    j = job('zero_intelligence')
    def interrupted(path,*args):
        Path(path).parent.mkdir(parents=True,exist_ok=True)
        Path(path).write_bytes(gzip.compress(b'interrupted valid gzip, missing completion footer\n'))
        raise RuntimeError('simulated interruption')
    with monkeypatch.context() as m:
        m.setattr(runner,'write_record',interrupted)
        failed=execute_job(j,tmp_path,manifest(),'fixture')
    assert failed['status']=='failed' and failed['partial_artifact']
    partial=tmp_path/failed['partial_artifact']
    assert partial.exists() and not (tmp_path/j['artifact']).exists()
    assert execute_job(j,tmp_path,manifest(),'fixture')['status']=='completed'
    path=tmp_path/j['artifact']
    before=file_sha256(path)
    assert execute_job(j,tmp_path,manifest(),'fixture')['status']=='validated_existing'
    assert file_sha256(path)==before and partial.exists()
    attempts=list((tmp_path/'attempts').rglob('*.json'))
    assert len(attempts)==3
    # Incompatible completed outputs are refused, retained and never overwritten.
    refused=execute_job(j,tmp_path,manifest(),'other-manifest')
    assert refused['status']=='failed' and 'manifest mismatch' in refused['error']
    assert file_sha256(path)==before
    assert len(list((tmp_path/'raw').rglob('*.jsonl.gz')))==1


def test_truncation_refused(tmp_path):
    j=job()
    execute_job(j,tmp_path,manifest(),'fixture')
    path=tmp_path/j['artifact']
    path.write_bytes(path.read_bytes()[:-40])
    assert execute_job(j,tmp_path,manifest(),'fixture')['status']=='failed'
    path.rename(path.with_suffix('.corrupt.bin'))  # retain bytes outside the legacy fixture's gzip scan


def test_workers_order_and_deterministic_fresh_repeats(tmp_path):
    jobs=[job(family, 'stem', i) for i in range(2) for family in AGENTS]
    one=tmp_path/'one'
    two=tmp_path/'two'
    assert run_jobs(jobs,one,manifest(),'fixture',workers=1)['completed']==6
    assert run_jobs(list(reversed(jobs)),two,manifest(),'fixture',workers=2)['completed']==6
    for j in jobs:
        a=read_episode(one/j['artifact'])
        b=read_episode(two/j['artifact'])
        assert a[3]['scientific_sha256']==b[3]['scientific_sha256']
        assert a[1:3]==b[1:3]
        assert {k:v for k,v in a[3].items() if k!='body_sha256'} == {k:v for k,v in b[3].items() if k!='body_sha256'}
        assert a[0]['execution']!=b[0]['execution']
    summary=run_jobs(jobs,one,manifest(),'fixture',workers=2,receipt_name='resume')
    assert summary['validated_existing']==6 and summary['completed']==0 and summary['pending']==0


def test_abrupt_process_exit_and_stale_lock_resume(tmp_path):
    j=job('zero_intelligence','stem')
    payload=tmp_path/'inputs.json'
    payload.write_text(json.dumps({'job':j,'manifest':manifest(),'root':str(tmp_path)}))
    code='''
import gzip, json, os, sys
from pathlib import Path
from llm_network_bargaining import rule_based_runner as r
p=json.loads(Path(sys.argv[1]).read_text())
def abrupt(path,*args):
    Path(path).write_bytes(gzip.compress(b'{"type":"interrupted-prefix"}\\n'))
    os._exit(73)
r.write_record=abrupt
r.execute_job(p['job'],p['root'],p['manifest'],'fixture')
'''
    exited=subprocess.run([sys.executable,'-B','-c',code,str(payload)],check=False)
    assert exited.returncode==73
    partials=list((tmp_path/'attempts').rglob('*.partial.jsonl.gz'))
    assert len(partials)==1 and not (tmp_path/j['artifact']).exists()
    dead_pid=2147483647
    (tmp_path/'.execution.lock').write_text(json.dumps({'pid':dead_pid,'hostname':socket.gethostname()}))
    result=run_jobs([j],tmp_path,manifest(),'fixture',workers=1)
    assert result['completed']==1 and result['pending']==0
    assert partials[0].exists()
    assert len(list((tmp_path/'attempts/interrupted_execution_locks').glob('*.json')))==1
    before=file_sha256(tmp_path/j['artifact'])
    assert execute_job(j,tmp_path,manifest(),'fixture')['status']=='validated_existing'
    assert before==file_sha256(tmp_path/j['artifact'])


def test_live_lock_refuses_concurrent_execution(tmp_path):
    (tmp_path/'.execution.lock').write_text(json.dumps({'pid':os.getpid(),'hostname':socket.gethostname()}))
    with pytest.raises(RuntimeError,match='live process'):
        run_jobs([job()],tmp_path,manifest(),'fixture',workers=1)
