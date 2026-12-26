"""Versioned gzip JSONL records and a small analysis-neutral reader interface."""

from datetime import datetime, timezone
import gzip
import hashlib
import json
import os
from pathlib import Path

SCHEMA = 'rule-based-events-v1'


def utc_now():
    return datetime.now(timezone.utc).isoformat()


def encoded(value) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False).encode('utf-8')


def digest(value) -> str:
    return hashlib.sha256(encoded(value)).hexdigest()


def file_sha256(path) -> str:
    h = hashlib.sha256()
    with Path(path).open('rb') as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b''):
            h.update(chunk)
    return h.hexdigest()


def phase_payload(events):
    return [[e['round'], e['phase'], e['order']] for e in events if e['type'] == 'phase_start']


def phase_digest(events):
    # Source contract: compact JSON, preserving field/list order, no newline.
    return hashlib.sha256(json.dumps(phase_payload(events), separators=(',', ':')).encode()).hexdigest()


def round_targets(result, family):
    """Archive targets for all nodes/rounds, even those never asked to act."""
    targets = {n: None if family == 'zero_intelligence' else 12 for n in result.points}
    table = []
    deals = {}
    for d in result.deals:
        deals[d.round, d.maker] = d.maker_points
        deals[d.round, d.recipient] = d.recipient_points
    for r in range(1, result.n_rounds + 1):
        table.append({'round': r, 'targets': dict(targets)})
        if family == 'adaptive_aspiration':
            for node, target in targets.items():
                points = deals.get((r, node))
                if points is None:
                    targets[node] = max(0, target - 1)
                elif points > target:
                    targets[node] = min(24, target + 1)
                elif points < target:
                    raise ValueError('Archived deal below aspiration')
    return table


def scientific_digest(header, events, targets):
    return digest({'header': {k: v for k, v in header.items() if k != 'execution'},
                   'events': events, 'round_start_targets': targets})


def write_record(path, header, result):
    """Write to an attempt path; the runner promotes only after validation."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    targets = round_targets(result, header['job']['agent'])
    events = list(result.events)
    body_hash = hashlib.sha256()
    with path.open('xb') as raw:
        with gzip.GzipFile(filename='', mode='wb', fileobj=raw, compresslevel=6, mtime=0) as stream:
            for record in [header, *events, {'type': 'round_start_targets', 'rows': targets}]:
                line = encoded(record) + b'\n'
                stream.write(line)
                body_hash.update(line)
            footer = {'type': 'footer', 'status': 'completed', 'job_sha256': digest(header['job']),
                      'body_sha256': body_hash.hexdigest(), 'events': len(events),
                      'totals': result.totals, 'phase_order_sha256': phase_digest(events),
                      'scientific_sha256': scientific_digest(header, events, targets)}
            stream.write(encoded(footer) + b'\n')
        raw.flush()
        os.fsync(raw.fileno())
    return footer


def read_episode(path):
    """Return header/events/target table/footer; verify framing and body checksum."""
    with gzip.open(path, 'rb') as stream:
        lines = list(stream)
    if len(lines) < 4 or any(not line.endswith(b'\n') for line in lines):
        raise ValueError('Truncated episode')
    records = [json.loads(line) for line in lines]
    header, target_record, footer = records[0], records[-2], records[-1]
    if header.get('schema') != SCHEMA or header.get('type') != 'header':
        raise ValueError('Unsupported rule-based schema/header')
    if footer.get('type') != 'footer' or footer.get('status') != 'completed':
        raise ValueError('Missing completion footer')
    if target_record.get('type') != 'round_start_targets':
        raise ValueError('Missing round-start target table')
    if hashlib.sha256(b''.join(lines[:-1])).hexdigest() != footer['body_sha256']:
        raise ValueError('Body checksum mismatch')
    return header, records[1:-2], target_record['rows'], footer


def iter_jobs(root, inventory='jobs.jsonl'):
    """Read exact integers and explicit nulls from a frozen or validated inventory."""
    with (Path(root) / inventory).open() as f:
        for line in f:
            yield json.loads(line)


def iter_rounds(path):
    """Yield own integer earnings, explicit deal identities/payoffs and targets."""
    header, events, targets, footer = read_episode(path)
    for row in targets:
        r = row['round']
        deals = [e for e in events if e['type'] == 'deal' and e['round'] == r]
        points = next(e['points'] for e in events if e['type'] == 'round_end' and e['round'] == r)
        yield {'job': header['job'], 'round': r, 'points': points, 'deals': deals,
               'targets': row['targets']}
