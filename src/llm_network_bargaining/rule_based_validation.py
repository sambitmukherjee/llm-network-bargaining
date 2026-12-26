"""Independent policy oracle plus complete replay of requested engine actions.

This module intentionally does not import the policy implementation, RNG wrapper,
or target reconstruction helper. Targets are advanced from replayed round ends.
"""

from dataclasses import asdict
import json

import numpy as np

from .actions import Action, Decision
from .engine import Episode
from .networks import get_network
from .rule_based_records import digest, phase_digest, read_episode, scientific_digest
from .seeds import derive_seed, make_rng


def oracle(observation, family, threshold, base):
    """Independently express approved priorities and regenerate every draw."""
    o = observation
    draws = []

    def select(options, purpose):
        candidates = sorted(options)
        seed = derive_seed(base, o.round, o.phase, purpose)
        uniform = float(np.random.Generator(np.random.PCG64(seed)).random())
        selected = int(len(candidates) * uniform)
        draws.append(dict(purpose=purpose, seed=seed, u=uniform,
                          candidates=candidates, index=selected))
        return candidates[selected]

    live = [v for v in o.current.offers_received if v.status == 'open']
    if family == 'zero_intelligence':
        acceptable = live
    else:
        acceptable = [v for v in live if v.recipient_points >= threshold]
        if acceptable:
            maximum = max(v.recipient_points for v in acceptable)
            acceptable = [v for v in acceptable if v.recipient_points == maximum]
    if acceptable:
        action = Action('accept', select([v.maker for v in acceptable], 'incoming'))
    else:
        standing = any(v.status == 'open' for v in o.current.offers_made)
        can_propose = (o.phase < 3 and bool(o.legal.can_offer_to)
                       and (family == 'zero_intelligence' or not standing))
        if can_propose:
            recipient = select(o.legal.can_offer_to, 'recipient')
            amount = (select(range(25), 'zero_intelligence_amount')
                      if family == 'zero_intelligence' else threshold)
            action = Action('offer', recipient, amount)
        else:
            action = Action('pass')
    meta = dict(policy=family, version='approved-v1', threshold=threshold, draws=draws)
    return asdict(action), meta


def validate_episode(path, *, expected_job=None, manifest_sha256=None, code_hashes=None):
    """Raise on any mismatch; no invalid-request fallback counts as success."""
    header, logged, target_table, footer = read_episode(path)
    job = header['job']
    if expected_job is not None and job != expected_job:
        raise ValueError('Inventory job/header mismatch')
    if manifest_sha256 is not None and header['manifest_sha256'] != manifest_sha256:
        raise ValueError('Frozen manifest mismatch')
    if code_hashes is not None and header['code_hashes'] != code_hashes:
        raise ValueError('Frozen code mismatch')
    assert header['job_sha256'] == footer['job_sha256'] == digest(job), 'Job digest mismatch'
    assert footer['events'] == len(logged)
    assert footer['scientific_sha256'] == scientific_digest(header, logged, target_table)
    network = get_network(job['network_id'])
    family = job['agent']
    assert family in ('equal_split', 'zero_intelligence', 'adaptive_aspiration')
    assert job['agent_version'] == 'approved-v1'
    assert header['protocol'] == {'rounds': 24, 'phases': 3, 'pie': 24}
    bases = {node: derive_seed(20261216, 'rule_based_baselines_v1', job['block'], 'policy',
                              job['network_id'], job['identity'], node) for node in network.nodes}
    assert header['node_policy_seeds'] == bases
    assert footer['phase_order_sha256'] == phase_digest(logged)
    if job['block'] == 'main':
        assert job['knowledge'] == 'full_map'
        assert job['environment_seed'] == derive_seed(20261216, 'rule_based_baselines_v1',
            'main', 'environment', job['network_id'], job['identity'])
    if job.get('source'):
        assert footer['phase_order_sha256'] == job['source']['phase_order_sha256']
    # The engine independently draws all orders. Explicit equality below includes
    # all phases, including phases without an active participant.
    rng = make_rng(derive_seed(job['environment_seed'], 'turn_order'))
    expected_orders = [[r, p, [network.nodes[int(i)] for i in rng.permutation(len(network.nodes))]]
                       for r in range(1, 25) for p in range(1, 4)]
    actual_orders = [[e['round'], e['phase'], e['order']] for e in logged if e['type'] == 'phase_start']
    assert actual_orders == expected_orders, 'Seeded phase orders mismatch'
    episode = Episode(network, knowledge=job['knowledge'], n_rounds=24, n_phases=3,
                      episode_seed=job['environment_seed'])
    targets = {n: None if family == 'zero_intelligence' else 12 for n in network.nodes}
    table = []
    cursor = 0
    round_deals = {}
    totals = {n: 0 for n in network.nodes}
    counts = {'requested_turns': 0, 'automatic_passes': 0, 'skipped_slots': 0,
              'rounds': 0, 'phases': 0, 'policy_checks': 0, 'target_node_rounds': 0}
    used = set()

    def compare():
        nonlocal cursor, round_deals, used
        for actual in episode.events_since(cursor):
            assert cursor < len(logged), 'Replay generated extra events'
            assert actual == logged[cursor], f'Engine event mismatch at {cursor}'
            kind = actual['type']
            if kind == 'phase_start':
                counts['phases'] += 1
                if actual['phase'] == 1:
                    table.append({'round': actual['round'], 'targets': dict(targets)})
            elif kind == 'turn':
                assert actual['valid'] and actual['reason'] is None, 'Invalid policy request'
                counts['automatic_passes' if actual['auto'] else 'requested_turns'] += 1
                assert actual['agent'] not in used, 'Traded participant acted again'
            elif kind == 'deal':
                assert not used.intersection((actual['maker'], actual['recipient']))
                assert tuple(sorted((actual['maker'], actual['recipient']))) in network.edges
                assert type(actual['maker_points']) is int and type(actual['recipient_points']) is int
                assert 0 <= actual['maker_points'] <= 24 and 0 <= actual['recipient_points'] <= 24
                assert actual['maker_points'] + actual['recipient_points'] == 24
                for node, value in ((actual['maker'], actual['maker_points']),
                                    (actual['recipient'], actual['recipient_points'])):
                    used.add(node)
                    round_deals[node] = value
                    if family != 'zero_intelligence':
                        assert value >= targets[node], 'Completed deal below threshold'
            elif kind == 'round_end':
                counts['rounds'] += 1
                for node in network.nodes:
                    assert actual['points'][node] == round_deals.get(node, 0)
                    totals[node] += actual['points'][node]
                    if family == 'adaptive_aspiration':
                        if node not in round_deals:
                            targets[node] = max(targets[node] - 1, 0)
                        elif round_deals[node] > targets[node]:
                            targets[node] = min(targets[node] + 1, 24)
                round_deals, used = {}, set()
            cursor += 1

    compare()
    while True:
        pending = episode.next_turn()
        compare()
        if pending is None:
            break
        turn = logged[cursor]
        assert turn['type'] == 'turn' and not turn['auto'], 'Missing requested turn'
        expected_action, expected_meta = oracle(pending.observation, family, targets[pending.agent],
                                                bases[pending.agent])
        assert turn['requested'] == expected_action, f'Policy action mismatch turn {turn["turn_index"]}'
        assert turn['meta'] == expected_meta, f'Policy metadata mismatch turn {turn["turn_index"]}'
        counts['policy_checks'] += 1
        episode.submit(Decision(Action(**turn['requested']), turn['meta']))
        compare()
    assert cursor == len(logged) and episode.finished, 'Unreplayed events or incomplete episode'
    assert counts['rounds'] == 24 and counts['phases'] == 72
    assert footer['totals'] == totals == episode.result().totals
    assert table == target_table, 'All-node aspiration/threshold table mismatch'
    assert counts['requested_turns'] == counts['policy_checks']
    counts['target_node_rounds'] = 24 * len(network.nodes)
    counts['skipped_slots'] = 72 * len(network.nodes) - counts['requested_turns'] - counts['automatic_passes']
    return {'passed': True, 'job_id': job['job_id'], 'scientific_sha256': footer['scientific_sha256'],
            'phase_order_sha256': footer['phase_order_sha256'], **counts}
