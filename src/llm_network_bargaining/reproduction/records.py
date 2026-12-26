"""Replay original saved decisions and build normalized scientific records."""
from copy import deepcopy

from pathlib import Path

import gzip

import hashlib

import json

def file_sha256(path):
    digest = hashlib.sha256()
    with Path(path).open('rb') as source:
        for block in iter(lambda: source.read(1048576), b''):
            digest.update(block)
    return digest.hexdigest()

def read_rows(path):
    opener = gzip.open if str(path).endswith('.gz') else open
    with opener(path, 'rt') as source:
        for line in source:
            yield json.loads(line)

class ReconstructionStore:

    def __init__(self, build, *, verify_hashes=True):
        self.build = Path(build).resolve()
        self.registry = json.loads((self.build / 'table_registry.json').read_text())
        self.verify_hashes = verify_hashes

    def _path(self, metadata):
        path = (self.build / metadata['path']).resolve()
        if not path.is_relative_to(self.build):
            raise ValueError('Shard escapes its reconstruction build')
        if self.verify_hashes and file_sha256(path) != metadata['sha256']:
            raise ValueError('Reconstruction shard changed: ' + str(path))
        return path

    def iter_cells(self, network_id=None, information_setting=None):
        if network_id is not None and network_id not in {c['network_id'] for c in self.registry['cells']}:
            raise ValueError('Unknown network')
        if information_setting is not None and information_setting not in {'full_map', 'own_links'}:
            raise ValueError('Unknown information setting')
        for cell in self.registry['cells']:
            if (network_id is None or cell['network_id'] == network_id) and (information_setting is None or cell['information_setting'] == information_setting):
                yield cell

    def iter_table(self, name, *, network_id=None, information_setting=None, analysis_episode_id=None):
        if name in self.registry['global_tables']:
            if any((x is not None for x in (network_id, information_setting, analysis_episode_id))):
                raise ValueError('Global records have no episode/setting filter')
            yield from read_rows(self._path(self.registry['global_tables'][name]))
            return
        if name not in self.registry['cells'][0]['tables']:
            raise ValueError('Unknown reconstruction table')
        for cell in self.iter_cells(network_id, information_setting):
            for row in read_rows(self._path(cell['tables'][name])):
                if analysis_episode_id is None or row['analysis_episode_id'] == analysis_episode_id:
                    yield row

    def iter_observations(self, *, network_id=None, information_setting=None, analysis_episode_id=None, expand_history=False):
        for cell in self.iter_cells(network_id, information_setting):
            past = None
            if expand_history:
                past = {r['past_round_id']: r['payload'] for r in read_rows(self._path(cell['tables']['visible_past_rounds']))}
            for row in read_rows(self._path(cell['tables']['observations'])):
                if analysis_episode_id is not None and row['analysis_episode_id'] != analysis_episode_id:
                    continue
                if expand_history:
                    expanded = deepcopy(row['visible_payload'])
                    refs = expanded.pop('history_refs')
                    expanded['history'] = [deepcopy(past[key]) for key in refs]
                    row['expanded_visible_payload'] = expanded
                yield row

def run(ctx):
    from collections import Counter, defaultdict

    from dataclasses import asdict

    from pathlib import Path

    import csv

    import gzip

    import hashlib

    import json

    import sys

    from llm_network_bargaining.actions import Action, Decision

    from llm_network_bargaining.engine import Episode

    from llm_network_bargaining.networks import get_network

    from llm_network_bargaining.prompts import build_messages

    from llm_network_bargaining.schema import parse_reply

    from llm_network_bargaining.seeds import derive_seed, make_rng

    ENGINE_TYPES = {'episode_start', 'phase_start', 'turn', 'offer', 'offer_status', 'deal', 'round_end', 'episode_end'}

    TABLES = ('episodes', 'source_events', 'phase_orders', 'scheduled_slots', 'decisions', 'researcher_states', 'observations', 'visible_past_rounds', 'decision_options', 'offers', 'offer_status_events', 'offer_response_opportunities', 'deals', 'round_matchings', 'node_rounds', 'note_occurrences')
    def require(ok, message):
        if not ok:
            raise ValueError(message)

    def encoded(value):
        return json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=False, allow_nan=False).encode('utf-8')

    def normalized(value):
        return json.loads(encoded(value))

    def sha(path):
        h = hashlib.sha256()
        with Path(path).open('rb') as f:
            for block in iter(lambda: f.read(1048576), b''):
                h.update(block)
        return h.hexdigest()

    def load(path):
        return json.loads(Path(path).read_text())

    def read_rows(path):
        opener = gzip.open if str(path).endswith('.gz') else open
        with opener(path, 'rt') as f:
            for line in f:
                yield json.loads(line)

    class Writer:

        def __init__(self, path):
            self.path = Path(path)
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.raw = self.path.open('wb')
            self.gz = gzip.GzipFile(filename='', mode='wb', fileobj=self.raw, mtime=0)
            self.count = 0

        def write(self, value):
            self.gz.write(encoded(value) + b'\n')
            self.count += 1

        def close(self):
            if not self.raw.closed:
                self.gz.close()
                self.raw.close()
            return {'rows': self.count, 'bytes': self.path.stat().st_size, 'sha256': sha(self.path)}

    class TrackedEpisode(Episode):
        """Observation/state hooks only; the pinned protocol methods remain unchanged."""

        def __init__(self, raw, events, header):
            self.eid = raw['analysis_episode_id']
            self.raw = raw
            self.header = header
            self.raw_events = events
            self.raw_turns = {r['payload']['turn_index']: r for r in events if r['payload']['type'] == 'turn'}
            self.phase_sources = {(r['payload']['round'], r['payload']['phase']): r for r in events if r['payload']['type'] == 'phase_start'}
            self.captures = {}
            self.phase_captures = {}
            self.past = {}
            orders = {k: v['payload']['order'] for k, v in self.phase_sources.items()}
            super().__init__(get_network(header['network_id']), knowledge=header['knowledge'], n_rounds=header['settings']['rounds'], n_phases=header['settings']['phases'], episode_seed=header['episode_seed'], turn_order=lambda r, p: orders[r, p])

        def offer_id(self, n):
            return self.eid + '/offer/' + str(n).zfill(5)

        def turn_id(self, n):
            return self.eid + '/turn/' + str(n).zfill(5)

        def past_id(self, r, node):
            return self.eid + '/past/' + str(r).zfill(2) + '/' + node

        def event_id(self, ordinal):
            return self.raw_events[ordinal]['source_event_id'] if ordinal >= 0 else None

        def snapshot(self, timing, actor=None, slot=None, cutoff=None):
            cutoff = len(self._events) - 1 if cutoff is None else cutoff
            live = []
            for i in sorted(self._open.values()):
                offer = self._offers[i]
                require(offer.status == 'open', 'Live state has only open offers')
                live.append({'offer_uid': self.offer_id(i), **asdict(offer)})
            return {'round': self._round, 'phase': self._phase, 'slot': self._slot if slot is None else slot, 'actor': actor, 'timing': timing, 'effective_engine_event_ordinal': cutoff, 'effective_source_event_id': self.event_id(cutoff), 'done_nodes': sorted(self._done), 'unmatched_nodes': [n for n in self.network.nodes if n not in self._done], 'live_offers': live, 'completed_round_totals': dict(self._totals), 'current_round_points': dict(self._round_points), 'round_offer_uids': [self.offer_id(i) for i in self._round_offers], 'round_agreement_ids': [self.offer_id(d.offer_id) + '/deal' for d in self._round_deals], 'agreement_history_ids': [self.offer_id(d.offer_id) + '/deal' for d in self._deals]}

        def _new_order(self):
            order = super()._new_order()
            source = self.phase_sources[self._round, self._phase]
            self.phase_captures[self._round, self._phase] = self.snapshot('after_phase_start_before_slot_1', slot=0, cutoff=source['engine_event_ordinal'])
            return order

        def _apply(self, node, requested, meta, *, auto, reason):
            index = len(self._turns)
            source = self.raw_turns[index]
            require((self._round, self._phase, self._slot, node, auto) == tuple((source['payload'][k] for k in ('round', 'phase', 'slot', 'agent', 'auto'))), 'Replay turn context')
            before = self.snapshot('before_action', actor=node)
            observation = super()._observation(node)
            visible = normalized(asdict(observation))
            refs = [self.past_id(r['round'], node) for r in visible['history']]
            for ref, payload in zip(refs, visible['history']):
                require(ref in self.past and self.past[ref]['payload'] == payload, 'Normalized visible history equals pinned observation')
            visible_hash = hashlib.sha256(encoded(visible)).hexdigest()
            visible.pop('history')
            visible['history_refs'] = refs
            reconstructed = None
            if not auto:
                raw_meta = source['payload']['meta']
                reconstructed = build_messages(observation, self.header['names'], version=self.header['prompt_version'])
                require(reconstructed == raw_meta['messages'], 'Complete archived/reconstructed prompt equality: ' + self.turn_id(index))
                require(hashlib.sha256(reconstructed[0]['content'].encode()).hexdigest() == raw_meta['prompt_sha256'], 'Reconstructed prompt digest')
                parsed = parse_reply(raw_meta.get('content'), self.header['names'], refusal=raw_meta.get('refusal'))
                require(parsed.error is None and parsed.action is not None and (asdict(parsed.action) == source['payload']['requested']), 'Raw reply parses to recorded request')
            result = super()._apply(node, requested, meta, auto=auto, reason=reason)
            self.captures[index] = {'source': source, 'before': before, 'after': self.snapshot('after_action_effects', actor=node), 'visible_payload': visible, 'visible_full_sha256': visible_hash, 'reconstructed_messages': reconstructed, 'result': result}
            return result

        def _end_round(self):
            super()._end_round()
            source = next((r for r in self.raw_events if r['payload']['type'] == 'round_end' and r['payload']['round'] == self._round))
            for node in self.network.nodes:
                uid = self.past_id(self._round, node)
                self.past[uid] = {'past_round_id': uid, 'node': node, 'round': self._round, 'source_event_id': source['source_event_id'], 'payload': normalized(asdict(self._history[node][-1]))}

    def reconstruct(raw):
        eid = raw['analysis_episode_id']
        source_rows, events = ([], [])
        with gzip.open(raw['path'], 'rb') as f:
            for number, line in enumerate(f, 1):
                payload = json.loads(line)
                engine_ordinal = len(events) if payload['type'] in ENGINE_TYPES else None
                record = {'analysis_episode_id': eid, 'source_event_id': eid + '/event/' + str(number).zfill(6), 'line_number': number, 'engine_event_ordinal': engine_ordinal, 'type': payload['type'], 'source_sha256': raw['sha256'], 'source_line_sha256': hashlib.sha256(line).hexdigest(), 'canonical_payload_sha256': hashlib.sha256(encoded(payload)).hexdigest(), 'payload': payload}
                source_rows.append(record)
                if engine_ordinal is not None:
                    events.append(record)
        h = source_rows[0]['payload']
        footer = source_rows[-1]['payload']
        require(h['type'] == 'header' and footer['type'] == 'footer' and (footer['status'] == 'completed'), 'Complete source framing')
        rng = make_rng(derive_seed(h['episode_seed'], 'turn_order'))
        network = get_network(h['network_id'])
        phase_order = {}
        for r in range(1, 25):
            for p in range(1, 4):
                phase_order[r, p] = [network.nodes[int(i)] for i in rng.permutation(len(network.nodes))]
        for event in events:
            row = event['payload']
            if row['type'] == 'phase_start':
                require(row['order'] == phase_order[row['round'], row['phase']], 'Recorded order matches original seeded permutation')
        episode = TrackedEpisode(raw, events, h)
        cursor = 0

        def compare_new():
            nonlocal cursor
            for actual in episode.events_since(cursor):
                require(cursor < len(events), 'No extra replayed event')
                left = {k: v for k, v in actual.items() if k != 'meta'}
                right = {k: v for k, v in events[cursor]['payload'].items() if k != 'meta'}
                require(normalized(left) == right, 'Exact protocol event replay: ' + events[cursor]['source_event_id'])
                cursor += 1
        compare_new()
        while True:
            pending = episode.next_turn()
            compare_new()
            if pending is None:
                break
            original = events[cursor]['payload']
            require(original['type'] == 'turn' and (not original['auto']), 'Expected recorded requested turn')
            request = original['requested']
            episode.submit(Decision(Action(**request) if request else None))
            compare_new()
        require(episode.finished and cursor == len(events), 'Replay consumes complete episode')
        require(episode.result().totals == footer['totals'], 'Footer totals equal reconstructed totals')
        return (source_rows, events, episode)

    def emit_episode(raw, writers, classes, capacity):
        source, events, ep = reconstruct(raw)
        h = source[0]['payload']
        eid = raw['analysis_episode_id']
        base = {'analysis_episode_id': eid, 'source_episode_id': raw['source_episode_id'], 'network_id': raw['network_id'], 'information_setting': raw['information_setting'], 'episode_index': raw['identity'], 'source_sha256': raw['sha256']}
        counts = Counter()

        def emit(table, row):
            writers[table].write({**base, **row})
            counts[table] += 1

        def state(uid, payload):
            emit('researcher_states', {'state_id': uid, **payload})
        for r in source:
            emit('source_events', r)
        turn_sources = {r['payload']['turn_index']: r for r in events if r['payload']['type'] == 'turn'}
        offers_by_id = {r['payload']['offer_id']: r for r in events if r['payload']['type'] == 'offer'}
        deals_by_id = {r['payload']['offer_id']: r for r in events if r['payload']['type'] == 'deal'}
        statuses_by_id = defaultdict(list)
        for r in events:
            if r['payload']['type'] == 'offer_status':
                statuses_by_id[r['payload']['offer_id']].append(r)
        end_sources = {r['payload']['round']: r for r in events if r['payload']['type'] == 'round_end'}
        origin_turn = {cap['result'].offer_id: i for i, cap in ep.captures.items() if cap['result'].offer_id is not None}
        accepting_turn = {cap['result'].deal.offer_id: i for i, cap in ep.captures.items() if cap['result'].deal is not None}
        responses = defaultdict(list)
        done_by_slot = {}
        for phase, boundary in sorted(ep.phase_captures.items()):
            r, p = phase
            phase_source = ep.phase_sources[phase]
            phase_id = eid + '/phase/' + str(r).zfill(2) + '/' + str(p)
            boundary_id = phase_id + '/entry'
            state(boundary_id, boundary)
            order = phase_source['payload']['order']
            emit('phase_orders', {'phase_order_id': phase_id, 'round': r, 'phase': p, 'order': order, 'source_event_id': phase_source['source_event_id'], 'entry_state_id': boundary_id, 'seed_order_matches': True})
            actual = {(c['before']['slot'], c['result'].agent): (i, c) for i, c in ep.captures.items() if (c['before']['round'], c['before']['phase']) == phase}
            current = boundary
            for slot, node in enumerate(order, 1):
                slot_id = phase_id + '/slot/' + str(slot)
                if node in current['done_nodes']:
                    require((slot, node) not in actual, 'Skipped actor has no turn')
                    uid = slot_id + '/before'
                    snapshot = {**current, 'round': r, 'phase': p, 'slot': slot, 'actor': node, 'timing': 'before_skipped_slot'}
                    state(uid, snapshot)
                    emit('scheduled_slots', {'scheduled_slot_id': slot_id, 'phase_order_id': phase_id, 'round': r, 'phase': p, 'slot': slot, 'node': node, 'class_id': classes[node], 'disposition': 'skipped_already_traded', 'turn_id': None, 'before_state_id': uid, 'after_state_id': uid, 'source_event_id': phase_source['source_event_id'], 'synthetic_slot_from_permutation': True})
                    continue
                require((slot, node) in actual, 'Unmatched scheduled actor has a turn')
                i, cap = actual[slot, node]
                for field in ['done_nodes', 'unmatched_nodes', 'live_offers', 'completed_round_totals', 'current_round_points', 'round_agreement_ids', 'agreement_history_ids']:
                    require(cap['before'][field] == current[field], 'Scheduled-slot state continuity: ' + field)
                turn_id = ep.turn_id(i)
                before_id = turn_id + '/before'
                after_id = turn_id + '/after'
                state(before_id, cap['before'])
                state(after_id, cap['after'])
                turn = cap['result']
                original = cap['source']['payload']
                obs_id = turn_id + '/observation' if not turn.auto else None
                emit('scheduled_slots', {'scheduled_slot_id': slot_id, 'phase_order_id': phase_id, 'round': r, 'phase': p, 'slot': slot, 'node': node, 'class_id': classes[node], 'disposition': 'automatic_pass' if turn.auto else 'requested', 'turn_id': turn_id, 'before_state_id': before_id, 'after_state_id': after_id, 'source_event_id': cap['source']['source_event_id'], 'synthetic_slot_from_permutation': False})
                emit('decisions', {'turn_id': turn_id, 'turn_index': i, 'scheduled_slot_id': slot_id, 'round': r, 'phase': p, 'slot': slot, 'node': node, 'class_id': classes[node], 'auto': turn.auto, 'requested_decision': not turn.auto, 'requested': original['requested'], 'applied': turn.applied, 'valid': turn.valid, 'reason': turn.reason, 'before_state_id': before_id, 'after_state_id': after_id, 'observation_id': obs_id, 'created_offer_uid': ep.offer_id(turn.offer_id) if turn.offer_id is not None else None, 'accepted_offer_uid': ep.offer_id(turn.deal.offer_id) if turn.deal else None, 'source_event_id': cap['source']['source_event_id'], 'metadata_source_event_id': cap['source']['source_event_id'], 'raw_response_content': original.get('meta', {}).get('content'), 'raw_note': original['requested'].get('note') if original['requested'] else None})
                if not turn.auto:
                    meta = original['meta']
                    visible = cap['visible_payload']
                    emit('observations', {'observation_id': obs_id, 'turn_id': turn_id, 'node': node, 'round': r, 'phase': p, 'before_state_id': before_id, 'visible_payload': visible, 'expanded_observation_sha256': cap['visible_full_sha256'], 'archived_messages': meta['messages'], 'archived_prompt_sha256': meta['prompt_sha256'], 'reconstructed_messages': cap['reconstructed_messages'], 'reconstructed_prompt_sha256': hashlib.sha256(cap['reconstructed_messages'][0]['content'].encode()).hexdigest(), 'messages_equal': True, 'source_event_id': cap['source']['source_event_id']})
                    live = cap['before']['live_offers']
                    incoming = [o for o in live if o['recipient'] == node]
                    outgoing = [o for o in live if o['maker'] == node]
                    require(len(outgoing) <= 1, 'At most one standing outgoing offer')
                    require(sorted((o['maker'] for o in incoming)) == sorted(visible['legal']['can_accept_from']), 'Legal acceptance set equals live incoming offers')
                    require(bool(visible['legal']['can_offer_to'] or incoming), 'Requested decision has a legal action beyond pass')
                    incoming_ids = [o['offer_uid'] for o in incoming]
                    for recipient in visible['legal']['can_offer_to']:
                        emit('decision_options', {'option_id': turn_id + '/recipient/' + recipient, 'turn_id': turn_id, 'type': 'legal_recipient', 'node': node, 'other_node': recipient, 'offer_uid': None, 'actor_points': None, 'before_state_id': before_id})
                    for o in incoming + outgoing:
                        kind = 'live_incoming' if o['recipient'] == node else 'standing_outgoing'
                        emit('decision_options', {'option_id': turn_id + '/' + kind + '/' + str(o['offer_id']), 'turn_id': turn_id, 'type': kind, 'node': node, 'other_node': o['maker'] if kind == 'live_incoming' else o['recipient'], 'offer_uid': o['offer_uid'], 'actor_points': o['recipient_points'] if kind == 'live_incoming' else o['maker_points'], 'before_state_id': before_id})
                    for o in incoming:
                        response_id = o['offer_uid'] + '/response/' + str(i).zfill(5)
                        statuses = statuses_by_id[o['offer_id']]
                        require(len(statuses) == 1, 'Exactly one terminal offer status')
                        terminal = statuses[0]
                        closure_in_action = terminal['engine_event_ordinal'] <= cap['after']['effective_engine_event_ordinal']
                        row = {'response_opportunity_id': response_id, 'turn_id': turn_id, 'offer_uid': o['offer_uid'], 'round': r, 'phase': p, 'slot': slot, 'node': node, 'maker': o['maker'], 'actor_points': o['recipient_points'], 'before_state_id': before_id, 'pre_decision_status': 'open', 'incoming_offer_uids': incoming_ids, 'other_incoming_offer_uids': [x for x in incoming_ids if x != o['offer_uid']], 'standing_outgoing_offer_uid': outgoing[0]['offer_uid'] if outgoing else None, 'applied_action': turn.applied, 'requested_to': original['requested'].get('to'), 'accepted_this_offer': bool(turn.deal and turn.deal.offer_id == o['offer_id']), 'this_action_closes_offer': closure_in_action, 'closure_status_if_this_action': terminal['payload']['status'] if closure_in_action else None, 'source_event_id': cap['source']['source_event_id']}
                        emit('offer_response_opportunities', row)
                        responses[o['offer_id']].append(response_id)
                    raw_note = original['requested']['note']
                    emit('note_occurrences', {'note_occurrence_id': turn_id + '/note', 'turn_id': turn_id, 'turn_index': i, 'round': r, 'phase': p, 'slot': slot, 'node': node, 'class_id': classes[node], 'raw_note': raw_note, 'source_event_id': cap['source']['source_event_id']})
                else:
                    require(not cap['visible_payload']['legal']['can_offer_to'] and (not cap['visible_payload']['legal']['can_accept_from']), 'Automatic pass has no choice')
                current = cap['after']
        for row in ep.past.values():
            emit('visible_past_rounds', row)
        offer_states = {o.offer_id: o for o in ep.result().offers}
        for oid, source_offer in sorted(offers_by_id.items()):
            offer = source_offer['payload']
            status = statuses_by_id[oid]
            require(len(status) == 1 and status[0]['payload']['status'] != 'open', 'One terminal offer transition')
            terminal = status[0]
            out = offer_states[oid]
            require(out.status == terminal['payload']['status'], 'Replay final offer status matches source')
            i = origin_turn[oid]
            deal = deals_by_id.get(oid)
            emit('offers', {'offer_uid': ep.offer_id(oid), 'offer_id': oid, 'round': offer['round'], 'phase': offer['phase'], 'slot': turn_sources[i]['payload']['slot'], 'maker': offer['maker'], 'recipient': offer['recipient'], 'maker_class_id': classes[offer['maker']], 'recipient_class_id': classes[offer['recipient']], 'maker_points': offer['maker_points'], 'recipient_points': offer['recipient_points'], 'origin_turn_id': ep.turn_id(i), 'source_event_id': source_offer['source_event_id'], 'final_status': out.status, 'terminal_source_event_id': terminal['source_event_id'], 'terminal_engine_event_ordinal': terminal['engine_event_ordinal'], 'accepted_turn_id': ep.turn_id(accepting_turn[oid]) if deal else None, 'deal_id': ep.offer_id(oid) + '/deal' if deal else None, 'recipient_response_opportunity_count': len(responses[oid]), 'response_opportunity_ids': responses[oid]})
            cause_turn = None
            cause_deal = None
            ordinal = terminal['engine_event_ordinal']
            for prior in reversed(events[:ordinal]):
                if prior['payload']['type'] == 'deal':
                    candidate = prior['payload']['offer_id']
                    if out.status in ('accepted', 'maker_dealt', 'recipient_dealt'):
                        cause_deal = ep.offer_id(candidate) + '/deal'
                        cause_turn = ep.turn_id(accepting_turn[candidate])
                        break
                if prior['payload']['type'] == 'turn' and out.status == 'withdrawn':
                    cause_turn = ep.turn_id(prior['payload']['turn_index'])
                    break
            emit('offer_status_events', {'offer_status_id': terminal['source_event_id'], 'offer_uid': ep.offer_id(oid), 'from_status': 'open', 'to_status': out.status, 'source_event_id': terminal['source_event_id'], 'engine_event_ordinal': ordinal, 'causing_turn_id': cause_turn, 'causing_deal_id': cause_deal, 'replacement_offer_uid': ep.offer_id(ep.captures[int(cause_turn.rsplit('/', 1)[1])]['result'].offer_id) if out.status == 'withdrawn' else None, 'round_end_source_event_id': end_sources[offer['round']]['source_event_id'] if out.status == 'lapsed' else None})
        round_deals = defaultdict(list)
        for oid, source_deal in sorted(deals_by_id.items(), key=lambda x: x[1]['engine_event_ordinal']):
            d = source_deal['payload']
            i = accepting_turn[oid]
            r = d['round']
            row = {'deal_id': ep.offer_id(oid) + '/deal', 'offer_uid': ep.offer_id(oid), 'round': r, 'phase': d['phase'], 'slot': turn_sources[i]['payload']['slot'], 'maker': d['maker'], 'recipient': d['recipient'], 'maker_points': d['maker_points'], 'recipient_points': d['recipient_points'], 'agreement_number': len(round_deals[r]) + 1, 'accepted_turn_id': ep.turn_id(i), 'origin_turn_id': ep.turn_id(origin_turn[oid]), 'source_event_id': source_deal['source_event_id']}
            emit('deals', row)
            round_deals[r].append(row)
        for r in range(1, 25):
            ending = end_sources[r]
            deals = round_deals[r]
            nodes = [n for d in deals for n in (d['maker'], d['recipient'])]
            require(len(nodes) == len(set(nodes)) and len(deals) <= capacity, 'Round matching feasibility')
            require(sum(ending['payload']['points'].values()) == 24 * len(deals), 'Round deal/point accounting')
            emit('round_matchings', {'round_matching_id': eid + '/round/' + str(r).zfill(2), 'round': r, 'edges': sorted([sorted((d['maker'], d['recipient'])) for d in deals]), 'agreement_deal_ids': [d['deal_id'] for d in deals], 'completed_deals': len(deals), 'maximum_deals': capacity, 'maximum_matching': len(deals) == capacity, 'unmatched_nodes': [n for n in ep.network.nodes if n not in nodes], 'created_points': 24 * len(deals), 'source_event_id': ending['source_event_id']})
            for node in ep.network.nodes:
                matches = [d for d in deals if node in (d['maker'], d['recipient'])]
                d = matches[0] if matches else None
                points = ending['payload']['points'][node]
                role = 'maker' if d and d['maker'] == node else 'recipient' if d else None
                require(points == (d['maker_points'] if role == 'maker' else d['recipient_points'] if d else 0), 'Node-round point account')
                turns = [(i, cap) for i, cap in ep.captures.items() if cap['result'].agent == node and cap['before']['round'] == r]
                emit('node_rounds', {'node_round_id': eid + '/node_round/' + str(r).zfill(2) + '/' + node, 'round': r, 'node': node, 'class_id': classes[node], 'points': points, 'participated': d is not None, 'received_share': points / 24 if d else None, 'partner': d['recipient'] if role == 'maker' else d['maker'] if d else None, 'deal_id': d['deal_id'] if d else None, 'accepted_offer_role': role, 'agreement_phase': d['phase'] if d else None, 'requested_decisions': sum((not cap['result'].auto for _, cap in turns)), 'automatic_passes': sum((cap['result'].auto for _, cap in turns)), 'visible_past_round_id': ep.past_id(r, node), 'source_event_id': ending['source_event_id']})
        emit('episodes', {'source_path': raw['path'], 'original_path': raw['original_path'], 'selected_completed_attempt': raw['selected_completed_attempt'], 'environment_seed': raw['environment_seed'], 'header_source_event_id': source[0]['source_event_id'], 'footer_source_event_id': source[-1]['source_event_id'], 'header': h, 'footer': source[-1]['payload'], 'canonical_node_order': list(ep.network.nodes), 'edges': [list(e) for e in ep.network.edges], 'nodes': len(ep.network.nodes), 'rounds': 24, 'phases': 3, 'capacity': capacity, 'complete_protocol_replay_passed': True, 'all_requested_prompts_equal': True, 'counts': dict(counts)})
        return dict(counts)

    def build_cell(task):
        cell, sources, outdir, class_rows, capacity = task
        out = Path(outdir)
        rel = Path('records') / cell[0] / cell[1]
        writers = {name: Writer(out / rel / (name + '.jsonl.gz')) for name in TABLES}
        classes = {node: r['class_id'] for r in class_rows for node in r['members']}
        counts = Counter()
        episode_counts = []
        try:
            for source in sorted(sources, key=lambda r: r['identity']):
                local = emit_episode(source, writers, classes, capacity)
                counts.update(local)
                episode_counts.append({'analysis_episode_id': source['analysis_episode_id'], 'counts': local})
            files = {name: {'path': str(rel / (name + '.jsonl.gz')), **w.close()} for name, w in writers.items()}
            return {'network_id': cell[0], 'information_setting': cell[1], 'episodes': len(sources), 'tables': files, 'counts': dict(counts), 'episode_counts': episode_counts, 'passed': True}
        except BaseException:
            for w in writers.values():
                w.close()
            raise

    out=ctx.folder('records')
    sources=ctx.sources(False)
    classes=ctx.config['decision_map']['node_classes']
    graphs={g['network_id']:g for g in ctx.config['decision_map']['legal_matching_registry']}
    cells=[]
    for net in ctx.config['decision']['sample']['networks']:
        for setting in ['full_map','own_links']:
            selected=[r for r in sources if r['network_id']==net and r['information_setting']==setting]
            graph=graphs[net]
            capacity=graph.get('maximum_deals_per_round',graph.get('maximum_matching_size'))
            if capacity is None:
                from llm_network_bargaining.structure import max_deals
                capacity=max_deals(get_network(net))
            cell=build_cell(((net,setting),selected,out,[r for r in classes if r['network_id']==net],capacity))
            cells.append(cell)
            print('Reconstructed '+net+'/'+setting,flush=True)
    ctx.save(out/'table_registry.json',{'cells':cells,'global_tables':{}})
    ctx.json_rows(out/'episode_inventory.jsonl',sources)

