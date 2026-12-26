"""Opportunity-aware offer and response estimates from fresh reconstruction."""
def run(ctx):

    from pathlib import Path
    from collections import defaultdict,Counter
    from itertools import permutations,product
    import csv,gzip,hashlib,json
    import numpy as np
    stage_out=ctx.folder('offers');DATA=ctx.folder('offers/data');SUP=ctx.folder('offers/supports')
    record_root=ctx.output/'records';CONFIG=ctx.config['decision']
    NETS=CONFIG['sample']['networks'];SETTINGS=CONFIG['sample']['settings']
    MAP=ctx.config['decision_map'];CLASSES=MAP['node_classes'];GRAPHS={r['network_id']:r for r in MAP['legal_matching_registry']}
    WINDOWS={k:CONFIG['windows'][k] for k in ['all','primary','no_last']}
    save=ctx.save;save_rows=ctx.json_rows;csv_write=ctx.csv
    def matrices():return {(n,s):ctx.indices('llm/'+n+'/'+s) for n in NETS for s in SETTINGS}
    def require(ok, s):
        if not ok:
            raise ValueError(s)

    def load(p):
        return json.loads(Path(p).read_text())

    def sha(p):
        h = hashlib.sha256()
        with Path(p).open('rb') as f:
            for b in iter(lambda: f.read(1048576), b''):
                h.update(b)
        return h.hexdigest()

    def canon(x):
        return json.dumps(x, sort_keys=True, separators=(',', ':'), ensure_ascii=False, allow_nan=False).encode()

    def rows(p):
        with (gzip.open if str(p).endswith('.gz') else open)(p, 'rt') as f:
            for s in f:
                yield json.loads(s)

    def cell(net, s, table):
        return list(rows(record_root / 'records' / net / s / (table + '.jsonl.gz')))

    def edge(a, b):
        return '-'.join(sorted([a, b]))

    def group(net):
        cc = [r for r in CLASSES if r['network_id'] == net]
        return [('network', net, None)] + [('class', r['class_id'], r['members']) for r in cc] + [('node', n, [n]) for r in cc for n in r['members']]

    def stats(values, idx):
        v = np.asarray(values, float)
        selected = v[idx]
        defined = np.isfinite(selected)
        ns = defined.sum(axis=1)
        draws = np.divide(np.nansum(selected, axis=1), ns, out=np.full(2000, np.nan), where=ns > 0)
        good = draws[np.isfinite(draws)]
        n = int(np.isfinite(v).sum())
        point = float(np.nansum(v) / n) if n else None
        missing = 2000 - len(good)
        reason = 'point_undefined' if not n else 'more_than_100_undefined_draws' if missing > 100 else None
        lo, hi = [None, None] if reason else [float(x) for x in np.quantile(good, [0.025, 0.975], method='linear')]
        return {'estimate': point, 'ci_low': lo, 'ci_high': hi, 'observed_episodes': n, 'nominal_episodes': 10, 'valid_draws': len(good), 'undefined_draws': missing, 'interval_null_reason': reason}

    def match(row, conditions):
        for key, op, value in conditions:
            x = row.get(key)
            ok = x == value if op == 'eq' else x != value if op == 'ne' else x in value if op == 'in' else value in x if op == 'contains' else x is not None if op == 'defined' else None
            require(ok is not None, 'Unknown filter operation')
            if not ok:
                return False
        return True

    def estimate_spec(spec, rr):
        chosen = [r for r in rr if spec['start'] <= r['round'] <= spec['end'] and match(r, spec['filters'])]
        by = defaultdict(list)
        for r in chosen:
            by[r['episode_index']].append(r)
        values = []
        details = []

        def term(r):
            return (r[spec['value_field']] if spec['value_field'] else 1) if match(r, spec['numerator_filters']) else 0
        for i in range(10):
            ss = by[i]
            num = sum((term(r) for r in ss))
            den = len(ss) if spec['denominator'] == 'events' else spec['end'] - spec['start'] + 1
            members = []
            if spec['member_first']:
                for node in spec['members']:
                    sub = [r for r in ss if r[spec['member_field']] == node]
                    members.append({'member': node, 'numerator': sum((term(r) for r in sub)), 'denominator': len(sub)})
                vv = [m['numerator'] / m['denominator'] for m in members if m['denominator']]
                value = float(np.mean(vv)) * spec['scale'] if vv else None
            else:
                value = num / den * spec['scale'] if den else None
            details.append({'episode_index': i, 'numerator': num, 'denominator': den, 'eligible_events': len(ss), 'defined_members': sum((m['denominator'] > 0 for m in members)), 'member_counts': members})
            values.append(value)
        return (values, details)

    def build_supports():
        output = defaultdict(list)
        source_map = []
        counts = Counter()
        for net in NETS:
            graph = GRAPHS[net]
            nodes = sorted({n for e in graph['canonical_edges'] for n in e})
            classes = {n: r['class_id'] for r in CLASSES if r['network_id'] == net for n in r['members']}
            neighbours = {n: {v for e in graph['canonical_edges'] if n in e for v in e if v != n} for n in nodes}

            def focal(a, b):
                if net in ('star3', 'star4'):
                    return 'H'
                if net == 'line3':
                    return 'B'
                if net == 'line5':
                    return next((n for n in [a, b] if n in ['B', 'D']))
                if net == 'line4':
                    return 'B' if 'B' in [a, b] else 'C'
                if net == 'stem':
                    return 'B' if 'B' in [a, b] else 'C'
                return min(a, b)
            for setting in SETTINGS:
                names = ['decisions', 'decision_options', 'researcher_states', 'observations', 'offers', 'deals', 'round_matchings', 'node_rounds', 'phase_orders', 'scheduled_slots', 'offer_response_opportunities']
                tables = {name: cell(net, setting, name) for name in names}
                for name in names:
                    path = record_root / 'records' / net / setting / (name + '.jsonl.gz')
                    source_map.append({'network_id': net, 'information_setting': setting, 'table': name, 'path': str(path), 'sha256': sha(path), 'rows': len(tables[name])})
                state = {r['state_id']: r for r in tables['researcher_states']}
                obs = {r['turn_id']: r['visible_payload'] for r in tables['observations']}
                opts = defaultdict(list)
                for r in tables['decision_options']:
                    opts[r['turn_id']].append(r)
                offers = {r['offer_uid']: r for r in tables['offers']}
                rawdec = {r['turn_id']: r for r in tables['decisions']}
                nr = {(r['episode_index'], r['round'], r['node']): r for r in tables['node_rounds']}
                orders = {(r['episode_index'], r['round'], r['phase']): r for r in tables['phase_orders']}
                contexts = {}
                round_dec = defaultdict(list)
                round_offers = defaultdict(list)
                round_deals = defaultdict(list)
                for d in tables['decisions']:
                    if not d['requested_decision']:
                        continue
                    oo = opts[d['turn_id']]
                    before = state[d['before_state_id']]
                    visible = obs[d['turn_id']]
                    legal = sorted((r['other_node'] for r in oo if r['type'] == 'legal_recipient'))
                    inc = sorted([{'offer_uid': r['offer_uid'], 'maker': r['other_node'], 'points': r['actor_points']} for r in oo if r['type'] == 'live_incoming'], key=lambda r: r['maker'])
                    standing = [r['offer_uid'] for r in oo if r['type'] == 'standing_outgoing']
                    require(legal == visible['legal']['can_offer_to'], 'Visible legal recipients')
                    require([r['maker'] for r in inc] == visible['legal']['can_accept_from'], 'Visible incoming sources')
                    received = [r for r in visible['current']['offers_received'] if r['status'] == 'open']
                    require({r['maker']: r['points'] for r in inc} == {r['maker']: r['recipient_points'] for r in received}, 'Visible incoming payoffs')
                    require({r['offer_uid'] for r in inc} == {r['offer_uid'] for r in before['live_offers'] if r['recipient'] == d['node']}, 'Live pre-decision sets')
                    action = d['applied']
                    target = d['requested']['to']
                    accept = offers[d['accepted_offer_uid']] if d['accepted_offer_uid'] else None
                    maximum = max((r['points'] for r in inc), default=None)
                    node = d['node']
                    is_hub = net in ('star3', 'star4') and node == 'H'
                    endpoint = {'B': 'A', 'D': 'E'}.get(node) if net == 'line5' else None
                    amounts = {r['maker']: r['points'] for r in inc}
                    dual = endpoint is not None and 'C' in amounts and (endpoint in amounts)
                    dualrec = endpoint is not None and d['phase'] < 3 and ('C' in legal) and (endpoint in legal)
                    stratum = None if not dual else 'endpoint_pays_more' if amounts[endpoint] > amounts['C'] else 'C_pays_more' if amounts['C'] > amounts[endpoint] else 'equal_recipient_payoff'
                    r = {k: d[k] for k in ['analysis_episode_id', 'episode_index', 'network_id', 'information_setting', 'node', 'class_id', 'round', 'phase', 'slot', 'source_event_id', 'turn_id', 'before_state_id']}
                    r.update(support_id=d['turn_id'], source_table='decisions', action=action, target=target, legal_recipients=legal, incoming=inc, standing_offer_uids=standing, has_standing=bool(standing), incoming_count=len(inc), has_incoming=bool(inc), proposal_eligible=d['phase'] < 3 and bool(legal), best_incoming_points=maximum, best_tie_count=sum((x['points'] == maximum for x in inc)), accepted_offer_uid=d['accepted_offer_uid'], accepted_points=accept['recipient_points'] if accept else None, accepts_best=bool(accept and accept['recipient_points'] == maximum), accepts_lower=bool(accept and accept['recipient_points'] < maximum), accepted_shortfall=maximum - accept['recipient_points'] if accept else None, is_hub=is_hub, is_BD=endpoint is not None, own_endpoint=endpoint, dual_recipient=dualrec, dual_incoming=dual, recipient_availability=None if endpoint is None else 'both' if 'C' in legal and endpoint in legal else 'endpoint_only' if endpoint in legal else 'C_only' if 'C' in legal else 'neither', dual_amount_stratum=stratum, endpoint_incoming_points=amounts.get(endpoint), C_incoming_points=amounts.get('C'), chosen_source=('endpoint' if target == endpoint else 'C' if target == 'C' else 'other') if endpoint else None, choice_action='accept_endpoint' if action == 'accept' and target == endpoint else 'accept_C' if action == 'accept' and target == 'C' else action, assigned_phase1_slot=orders[d['episode_index'], d['round'], 1]['order'].index(node) + 1)
                    contexts[r['turn_id']] = r
                    round_dec[r['episode_index'], r['round']].append(r)
                    output['decisions'].append(r)
                for o in tables['offers']:
                    r = {k: o[k] for k in ['analysis_episode_id', 'episode_index', 'network_id', 'information_setting', 'round', 'phase', 'slot', 'maker', 'recipient', 'maker_class_id', 'recipient_class_id', 'maker_points', 'recipient_points', 'offer_uid', 'origin_turn_id', 'source_event_id', 'final_status', 'deal_id', 'accepted_turn_id', 'recipient_response_opportunity_count', 'response_opportunity_ids']}
                    r.update(support_id=o['offer_uid'], node=o['maker'], class_id=o['maker_class_id'], directed_edge=o['maker'] + '>' + o['recipient'], edge=edge(o['maker'], o['recipient']), accepted=o['final_status'] == 'accepted', response_exposed=o['recipient_response_opportunity_count'] > 0, maker_role='hub' if o['maker'] == 'H' else 'leaf' if net in ('star3', 'star4') else o['maker_class_id'], hub_points=o['maker_points'] if o['maker'] == 'H' else o['recipient_points'] if net in ('star3', 'star4') else None, leaf_points=o['recipient_points'] if o['maker'] == 'H' else o['maker_points'] if net in ('star3', 'star4') else None, accepted_phase=rawdec[o['accepted_turn_id']]['phase'] if o['accepted_turn_id'] else None, assigned_phase1_slot=contexts[o['origin_turn_id']]['assigned_phase1_slot'])
                    r.update(focal_node=focal(o['maker'], o['recipient']), focal_points=o['maker_points'] if o['maker'] == focal(o['maker'], o['recipient']) else o['recipient_points'])
                    output['offers'].append(r)
                    round_offers[r['episode_index'], r['round']].append(r)
                for deal in tables['deals']:
                    o = offers[deal['offer_uid']]
                    r = {k: deal[k] for k in ['analysis_episode_id', 'episode_index', 'network_id', 'information_setting', 'round', 'phase', 'slot', 'maker', 'recipient', 'maker_points', 'recipient_points', 'offer_uid', 'deal_id', 'source_event_id', 'agreement_number', 'origin_turn_id', 'accepted_turn_id']}
                    r.update(support_id=deal['deal_id'], node=deal['maker'], class_id=classes[deal['maker']], directed_edge=deal['maker'] + '>' + deal['recipient'], edge=edge(deal['maker'], deal['recipient']), maker_role='hub' if deal['maker'] == 'H' else 'leaf' if net in ('star3', 'star4') else classes[deal['maker']], hub_points=deal['maker_points'] if deal['maker'] == 'H' else deal['recipient_points'] if net in ('star3', 'star4') else None, leaf_points=deal['recipient_points'] if deal['maker'] == 'H' else deal['maker_points'] if net in ('star3', 'star4') else None, creation_phase=o['phase'])
                    r.update(focal_node=focal(deal['maker'], deal['recipient']), focal_points=deal['maker_points'] if deal['maker'] == focal(deal['maker'], deal['recipient']) else deal['recipient_points'])
                    output['deals'].append(r)
                    round_deals[r['episode_index'], r['round']].append(r)
                for response in tables['offer_response_opportunities']:
                    d = contexts[response['turn_id']]
                    o = offers[response['offer_uid']]
                    other = [x for x in d['incoming'] if x['offer_uid'] != response['offer_uid']]
                    endpoint = d['own_endpoint']
                    ep = next((x['points'] for x in other if x['maker'] == endpoint), None)
                    r = {k: response[k] for k in ['analysis_episode_id', 'episode_index', 'network_id', 'information_setting', 'round', 'phase', 'slot', 'node', 'maker', 'offer_uid', 'turn_id', 'source_event_id', 'response_opportunity_id', 'actor_points', 'accepted_this_offer']}
                    r.update(support_id=response['response_opportunity_id'], class_id=classes[response['node']], action=d['action'], target=d['target'], offer_maker_class=classes[response['maker']], other_incoming=other, has_standing=d['has_standing'], competing_endpoint_points=ep, endpoint_relative_to_C=None if ep is None or response['maker'] != 'C' else 'endpoint_pays_more' if ep > response['actor_points'] else 'C_pays_more' if ep < response['actor_points'] else 'equal_recipient_payoff')
                    output['responses'].append(r)
                for rm in tables['round_matchings']:
                    i, roundnum = (rm['episode_index'], rm['round'])
                    ds = sorted(round_deals[i, roundnum], key=lambda r: r['agreement_number'])
                    dd = sorted(round_dec[i, roundnum], key=lambda r: (r['phase'], r['slot']))
                    oo = sorted(round_offers[i, roundnum], key=lambda r: (r['phase'], r['slot']))
                    r = {k: rm[k] for k in ['analysis_episode_id', 'episode_index', 'network_id', 'information_setting', 'round', 'source_event_id', 'round_matching_id', 'completed_deals', 'maximum_deals', 'maximum_matching']}
                    r.update(support_id=rm['round_matching_id'], matching=';'.join(sorted((edge(*e) for e in rm['edges']))) or 'empty', matching_fraction=rm['completed_deals'] / rm['maximum_deals'], agreements=ds, agreement_edges=';'.join((x['edge'] for x in ds)) or 'empty', agreement_orientations=';'.join((x['directed_edge'] for x in ds)) or 'empty', first_requested_node=dd[0]['node'] if dd else None, first_proposer=oo[0]['maker'] if oo else None, first_offer_uid=oo[0]['offer_uid'] if oo else None, first_agreement_edge=ds[0]['edge'] if ds else None, first_agreement_orientation=ds[0]['directed_edge'] if ds else None, phase1_permutation='>'.join(orders[i, roundnum, 1]['order']), orders={str(p): orders[i, roundnum, p]['order'] for p in [1, 2, 3]}, C_excluded=None, C_exclusion_category=None)
                    r.update(first_agreement_maker=ds[0]['maker'] if ds else None, first_agreement_maker_role=ds[0]['maker_role'] if ds else None, accepted_author_matches_first_proposer=bool(ds and oo and (ds[0]['maker'] == oo[0]['maker'])), accepted_offer_is_first_offer=bool(ds and oo and (ds[0]['offer_uid'] == oo[0]['offer_uid'])), accepted_author_matches_first_requester=bool(ds and dd and (ds[0]['maker'] == dd[0]['node'])))
                    if net == 'line5':
                        Cnr = nr[i, roundnum, 'C']
                        cdec = [x for x in dd if x['node'] == 'C']
                        co = [x for x in round_offers[i, roundnum] if x['maker'] == 'C']
                        cps = [x for x in output['responses'] if x['episode_index'] == i and x['network_id'] == net and (x['information_setting'] == setting) and (x['round'] == roundnum) and (x['maker'] == 'C')]
                        bd_deals = [d for d in ds if any((n in [d['maker'], d['recipient']] for n in ['B', 'D']))]
                        cutoff = max((int(d['source_event_id'].split('/')[-1]) for d in bd_deals)) if len({n for d in bd_deals for n in [d['maker'], d['recipient']] if n in ['B', 'D']}) == 2 else int(rm['source_event_id'].split('/')[-1])
                        require(all((int(x['source_event_id'].split('/')[-1]) < cutoff for x in cdec)), 'C requested decisions precede closure')
                        cat = None if Cnr['participated'] else CONFIG['C_exclusion_partition']['categories_in_priority_order'][0 if not cdec else 1 if not co else 2 if not any((o['response_exposed'] for o in co)) else 3]
                        r.update(C_excluded=not Cnr['participated'], C_exclusion_category=cat, C_requested_decisions=len(cdec), C_offers=len(co), C_exposed_offers=sum((x['response_exposed'] for x in co)), C_response_pairs=len(cps), C_turn_ids=[x['turn_id'] for x in cdec], C_offer_uids=[x['offer_uid'] for x in co], C_first_requested_phase=cdec[0]['phase'] if cdec else None, C_had_legal_partner=any((x['legal_recipients'] for x in cdec)), C_phase1_slot=orders[i, roundnum, 1]['order'].index('C') + 1, competing_endpoint_response_pairs=sum((x['competing_endpoint_points'] is not None for x in cps)), C_competing_endpoint_payoffs={k: sum((x['endpoint_relative_to_C'] == k for x in cps)) for k in ['endpoint_pays_more', 'C_pays_more', 'equal_recipient_payoff']}, C_has_competing_endpoint=any((x['competing_endpoint_points'] is not None for x in cps)), cutoff_raw_line=cutoff)
                    output['rounds'].append(r)
                for sl in tables['scheduled_slots']:
                    st = state[sl['before_state_id']]
                    outcome = nr[sl['episode_index'], sl['round'], sl['node']]
                    r = {k: sl[k] for k in ['analysis_episode_id', 'episode_index', 'network_id', 'information_setting', 'round', 'phase', 'slot', 'node', 'class_id', 'disposition', 'scheduled_slot_id', 'source_event_id', 'turn_id', 'before_state_id']}
                    d = contexts.get(sl['turn_id'])
                    r.update(support_id=sl['scheduled_slot_id'], survives=sl['node'] not in st['done_nodes'], points=outcome['points'], participated=outcome['participated'], requested=sl['disposition'] == 'requested', automatic=sl['disposition'] == 'automatic_pass', skipped=sl['disposition'] == 'skipped_already_traded', action=d['action'] if d else None, proposal_eligible=d['proposal_eligible'] if d else False, assigned_phase1_slot=orders[sl['episode_index'], sl['round'], 1]['order'].index(sl['node']) + 1)
                    output['slots'].append(r)
                print(net, setting, len(contexts), 'requested decisions', flush=True)
        expected = {'decisions': 17001, 'offers': 10455, 'deals': 5270, 'responses': 10944, 'rounds': 3840, 'slots': 43200}
        for name, rr in output.items():
            require(len(rr) == expected[name], 'Complete support population ' + name)
            require(len({r['support_id'] for r in rr}) == len(rr), 'Unique supports')
            save_rows(SUP / (name + '.jsonl.gz'), rr)
            counts[name] = len(rr)
        save(stage_out / 'support_counts.json', dict(counts))

    def make_specs():
        specs = []

        def add(table, metric_id, family, metric, net, s, t, scope, entity, filters=(), numerator=(), field=None, den='events', scale=1, unit='fraction', member_first=False, members=(), **dimensions):
            spec = {'table': table, 'metric_id': metric_id, 'family': family, 'metric': metric, 'network_id': net, 'information_setting': s, 'time_id': t, 'start': WINDOWS[t][0], 'end': WINDOWS[t][1], 'scope': scope, 'entity': entity, 'filters': list(filters), 'numerator_filters': list(numerator), 'value_field': field, 'denominator': den, 'scale': scale, 'unit': unit, 'member_first': member_first, 'members': list(members), 'member_field': 'node', **dimensions}
            spec['estimate_id'] = 'o_' + hashlib.sha256(canon(spec)).hexdigest()[:20]
            specs.append(spec)
        for net in NETS:
            graph = GRAPHS[net]
            nodes = sorted({n for e in graph['canonical_edges'] for n in e})
            for s in SETTINGS:
                for t in WINDOWS:

                    def emit(table, mid, fam, metric, scope='network', entity=None, filters=(), numerator=(), field=None, **kwargs):
                        add(table, mid, fam, metric, net, s, t, scope, entity or net, filters, numerator, field, **kwargs)
                    for scope, entity, members in group(net):
                        base = [] if members is None else [('node', 'in', members)]
                        legal_recipients = sorted({v for e in graph['canonical_edges'] if members is None or any((n in e for n in members)) for v in e})
                        for phase in ['all', 1, 2, 3]:
                            f = base + ([] if phase == 'all' else [('phase', 'eq', phase)])
                            for a in ['offer', 'accept', 'pass']:
                                emit('decisions', 'O01', 'actions', 'requested_' + a, scope, entity, f, [('action', 'eq', a)], phase=phase)
                                emit('decisions', 'O02', 'actions', 'proposal_eligible_' + a, scope, entity, f + [('proposal_eligible', 'eq', True)], [('action', 'eq', a)], phase=phase)
                            for status in ['accepted', 'withdrawn', 'maker_dealt', 'recipient_dealt', 'lapsed']:
                                emit('offers', 'O07', 'lifecycle', 'final_status_fraction', scope, entity, f, [('final_status', 'eq', status)], phase=phase, category=status)
                            for exposed in ['all', True, False]:
                                ff = f + ([] if exposed == 'all' else [('response_exposed', 'eq', exposed)])
                                emit('offers', 'O08', 'offer_acceptance', 'accepted_fraction', scope, entity, ff, [('accepted', 'eq', True)], phase=phase, response_exposure=exposed)
                            emit('offers', 'O09', 'response_exposure', 'at_least_one_response', scope, entity, f, [('response_exposed', 'eq', True)], phase=phase)
                            emit('offers', 'O09', 'response_exposure', 'mean_requested_response_count', scope, entity, f, field='recipient_response_opportunity_count', phase=phase, unit='opportunities_per_offer')
                            for n in range(4):
                                emit('offers', 'O09', 'response_exposure', 'response_count_distribution', scope, entity, f, [('recipient_response_opportunity_count', 'eq', n)], phase=phase, amount=n)
                            emit('responses', 'O10', 'live_response_pairs', 'not_accepted_at_this_decision', scope, entity, f, [('accepted_this_offer', 'eq', False)], phase=phase)
                            for recipient in legal_recipients:
                                possible = any((recipient in e and any((n != recipient and (members is None or n in members) for n in e)) for e in graph['canonical_edges']))
                                if not possible:
                                    continue
                                emit('offers', 'O04', 'targets', 'recipient_fraction_given_offer', scope, entity, f, [('recipient', 'eq', recipient)], phase=phase, recipient=recipient)
                                emit('decisions', 'O04', 'targets', 'recipient_legal_exposure', scope, entity, f + [('proposal_eligible', 'eq', True)], [('legal_recipients', 'contains', recipient)], phase=phase, recipient=recipient)
                    for a, b in [(a, b) for e in graph['canonical_edges'] for a, b in [e, e[::-1]]]:
                        name = a + '>' + b
                        f = [('directed_edge', 'eq', name)]
                        emit('offers', 'O03', 'directed_links', 'offer_intensity', 'directed_edge', name, f, den='rounds', unit='offers_per_network_round')
                        emit('deals', 'O06', 'directed_links', 'accepted_offer_intensity', 'directed_edge', name, f, den='rounds', unit='deals_per_network_round')
                        for table in ['offers', 'deals']:
                            for amountfield in ['maker_points', 'recipient_points', 'focal_points']:
                                emit(table, 'O05', 'amounts', 'mean_' + amountfield, 'directed_edge', name, f, field=amountfield, unit='points', population=table)
                            for amount in range(25):
                                emit(table, 'O05', 'amount_distribution', 'maker_points_probability', 'directed_edge', name, f, [('maker_points', 'eq', amount)], amount=amount, population=table)
                    for ee in graph['canonical_edges']:
                        name = edge(*ee)
                        emit('deals', 'O24', 'link_deals', 'deals_per_network_round', 'edge', name, [('edge', 'eq', name)], den='rounds')
                        for table in ['offers', 'deals']:
                            for amount in range(25):
                                emit(table, 'O05', 'focal_amount_distribution', 'focal_points_probability', 'edge', name, [('edge', 'eq', name)], [('focal_points', 'eq', amount)], amount=amount, population=table)
                    for cc in [c for c in CLASSES if c['network_id'] == net]:
                        emit('deals', 'O06', 'accepted_authors', 'maker_class_fraction', 'class', cc['class_id'], numerator=[('class_id', 'eq', cc['class_id'])])
                    for p in [1, 2, 3]:
                        emit('deals', 'O21', 'agreement_phase', 'accepted_phase_fraction', numerator=[('phase', 'eq', p)], phase=p)
                    for matching in graph['legal_matchings']:
                        matchname = ';'.join(sorted((edge(*e) for e in matching))) or 'empty'
                        emit('rounds', 'O20', 'matching_selection', 'exact_matching_fraction', 'matching', matchname, numerator=[('matching', 'eq', matchname)])
                        for order in permutations(matching):
                            sequence = ';'.join((edge(*e) for e in order)) or 'empty'
                            emit('rounds', 'O21', 'agreement_sequences', 'edge_sequence_fraction', 'sequence', sequence, numerator=[('agreement_edges', 'eq', sequence)], orientation='edges')
                            for flips in product([0, 1], repeat=len(order)):
                                direct = ';'.join(('>'.join(e[::-1] if flip else e) for e, flip in zip(order, flips))) or 'empty'
                                emit('rounds', 'O21', 'agreement_sequences', 'oriented_sequence_fraction', 'sequence', direct, numerator=[('agreement_orientations', 'eq', direct)], orientation='maker_to_acceptor')
                    for node in nodes:
                        for phase in [1, 2, 3]:
                            for slot in range(1, len(nodes) + 1):
                                f = [('node', 'eq', node), ('phase', 'eq', phase), ('slot', 'eq', slot)]
                                for metric, col in [('earnings', 'points'), ('participation', 'participated'), ('survival', 'survives'), ('requested', 'requested'), ('automatic', 'automatic'), ('skipped', 'skipped')]:
                                    emit('slots', 'O23', 'assigned_slots', metric, 'node', node, f, field=col, phase=phase, slot=slot, unit='points' if metric == 'earnings' else 'fraction')
                                for action in ['offer', 'accept', 'pass']:
                                    emit('slots', 'O23', 'assigned_slots', 'action_given_requested', 'node', node, f + [('requested', 'eq', True)], [('action', 'eq', action)], phase=phase, slot=slot, category=action)
                    for order in permutations(nodes):
                        perm = '>'.join(order)
                        for metric in ['maximum_matching', 'matching_fraction']:
                            emit('rounds', 'O23', 'phase1_permutations', metric, 'permutation', perm, [('phase1_permutation', 'eq', perm)], field=metric)
                    if net in ['star3', 'star4']:
                        hub = [('node', 'eq', 'H')]
                        for role in ['hub', 'leaf']:
                            emit('deals', 'O06', 'star_authorship', 'accepted_maker_role', numerator=[('maker_role', 'eq', role)], category=role)
                            emit('offers', 'O08', 'star_authorship', 'offer_acceptance_by_maker_role', filters=[('maker_role', 'eq', role)], numerator=[('accepted', 'eq', True)], category=role)
                            for table in ['offers', 'deals']:
                                for field in ['hub_points', 'leaf_points']:
                                    emit(table, 'O05', 'star_terms', 'mean_' + field, filters=[('maker_role', 'eq', role)], field=field, unit='points', category=role, population=table)
                                    for amount in range(25):
                                        emit(table, 'O05', 'star_terms_distribution', field + '_probability', filters=[('maker_role', 'eq', role)], numerator=[(field, 'eq', amount)], category=role, population=table, amount=amount)
                        for flag in ['accepted_author_matches_first_proposer', 'accepted_offer_is_first_offer', 'accepted_author_matches_first_requester']:
                            emit('rounds', 'O06', 'star_authorship', flag, filters=[('completed_deals', 'ne', 0)], field=flag)
                        for phase in ['all', 1, 2, 3]:
                            f = hub + ([] if phase == 'all' else [('phase', 'eq', phase)])
                            emit('decisions', 'O11', 'hub_choices', 'mean_incoming_count', filters=f, field='incoming_count', phase=phase, unit='offers_per_requested_decision')
                            for n in range(len(nodes)):
                                emit('decisions', 'O11', 'hub_choices', 'incoming_count_probability', filters=f, numerator=[('incoming_count', 'eq', n)], phase=phase, amount=n)
                            f = f + [('has_incoming', 'eq', True)]
                            for field in ['best_incoming_points', 'best_tie_count']:
                                emit('decisions', 'O11', 'hub_choices', 'mean_' + field, filters=f, field=field, phase=phase, unit='points' if field.endswith('points') else 'offers')
                            for standing in ['all', True, False]:
                                ff = f + ([] if standing == 'all' else [('has_standing', 'eq', standing)])
                                for a in ['offer', 'accept', 'pass']:
                                    emit('decisions', 'O12', 'hub_choices', 'action_with_incoming', filters=ff, numerator=[('action', 'eq', a)], phase=phase, standing=standing, category=a)
                            ff = f + [('action', 'eq', 'accept')]
                            for field in ['accepts_best', 'accepts_lower', 'accepted_points', 'accepted_shortfall']:
                                emit('decisions', 'O13', 'hub_best_choice', field, filters=ff, field=field, phase=phase, unit='fraction' if field.startswith('accepts_') else 'points')
                            for amount in range(25):
                                emit('decisions', 'O13', 'hub_best_choice', 'accepted_shortfall_probability', filters=ff, numerator=[('accepted_shortfall', 'eq', amount)], phase=phase, amount=amount)
                    if net == 'line5':
                        for entity, members, macro in [('B/D', ['B', 'D'], False), ('B', ['B'], False), ('D', ['D'], False), ('B/D equal-member', ['B', 'D'], True)]:
                            base = [('node', 'in', members)]
                            kw = {'member_first': macro, 'members': members}
                            for phase in ['all', 1, 2, 3]:
                                b = base + ([] if phase == 'all' else [('phase', 'eq', phase)])
                                for cat in ['both', 'endpoint_only', 'C_only', 'neither']:
                                    emit('decisions', 'O14', 'BD_availability', 'availability_given_proposal_eligible', 'BD', entity, b + [('proposal_eligible', 'eq', True)], [('recipient_availability', 'eq', cat)], phase=phase, category=cat, **kw)
                                f = b + [('dual_recipient', 'eq', True)]
                                for a in ['offer', 'accept', 'pass']:
                                    emit('decisions', 'O15', 'BD_dual_recipients', 'action_fraction', 'BD', entity, f, [('action', 'eq', a)], phase=phase, category=a, **kw)
                                for target in ['endpoint', 'C']:
                                    emit('decisions', 'O16', 'BD_dual_recipients', 'target_given_offer', 'BD', entity, f + [('action', 'eq', 'offer')], [('chosen_source', 'eq', target)], phase=phase, category=target, **kw)
                                for denpop in ['all_requested', 'any_incoming']:
                                    emit('decisions', 'O17', 'BD_dual_incoming', 'exposure', 'BD', entity, b + ([] if denpop == 'all_requested' else [('has_incoming', 'eq', True)]), [('dual_incoming', 'eq', True)], phase=phase, denominator_population=denpop, **kw)
                                for cat in ['all', 'endpoint_pays_more', 'C_pays_more', 'equal_recipient_payoff']:
                                    ff = b + [('dual_incoming', 'eq', True)] + ([] if cat == 'all' else [('dual_amount_stratum', 'eq', cat)])
                                    for a in ['offer', 'accept_endpoint', 'accept_C', 'pass']:
                                        emit('decisions', 'O18', 'BD_dual_incoming', 'action_fraction', 'BD', entity, ff, [('choice_action', 'eq', a)], phase=phase, stratum=cat, category=a, **kw)
                                    for target in ['endpoint', 'C']:
                                        emit('decisions', 'O19', 'BD_dual_incoming', 'source_given_acceptance', 'BD', entity, ff + [('action', 'eq', 'accept')], [('chosen_source', 'eq', target)], phase=phase, stratum=cat, category=target, **kw)
                        for cat in CONFIG['C_exclusion_partition']['categories_in_priority_order']:
                            emit('rounds', 'O22', 'C_exclusion', 'partition_fraction', filters=[('C_excluded', 'eq', True)], numerator=[('C_exclusion_category', 'eq', cat)], category=cat)
                        for slot in range(1, 6):
                            emit('rounds', 'O22', 'C_exclusion', 'assigned_phase1_slot_given_excluded', filters=[('C_excluded', 'eq', True)], numerator=[('C_phase1_slot', 'eq', slot)], slot=slot)
                        for flag in ['C_had_legal_partner', 'C_has_competing_endpoint']:
                            emit('rounds', 'O22', 'C_exclusion', 'overlapping_flag', filters=[('C_excluded', 'eq', True)], field=flag, category=flag)
        require(len({r['estimate_id'] for r in specs}) == len(specs), 'Unique estimator specs')
        return specs

    def main():
        DATA.mkdir(exist_ok=True)
        specs = make_specs()
        save_rows(stage_out / 'estimator_specs.jsonl.gz', specs)
        catalogue = matrices()
        support = {table: list(rows(SUP / (table + '.jsonl.gz'))) for table in ['decisions', 'offers', 'deals', 'responses', 'rounds', 'slots']}
        bycell = {(n, s, table): [r for r in rr if r['network_id'] == n and r['information_setting'] == s] for table, rr in support.items() for n in NETS for s in SETTINGS}
        summaries = []
        vectors = []
        for j, spec in enumerate(specs):
            values, details = estimate_spec(spec, bycell[spec['network_id'], spec['information_setting'], spec['table']])
            result = {k: v for k, v in spec.items() if k not in ['filters', 'numerator_filters', 'value_field', 'members', 'member_field']}
            result.update(stats(values, catalogue[spec['network_id'], spec['information_setting']]))
            numerator = sum((r['numerator'] for r in details))
            denominator = sum((r['denominator'] for r in details))
            result.update(pooled_numerator=numerator, pooled_denominator=denominator, pooled_value=numerator / denominator * spec['scale'] if denominator else None, eligible_events=sum((r['eligible_events'] for r in details)), defined_member_episode_values=sum((r['defined_members'] for r in details)))
            summaries.append(result)
            vectors.append({'estimate_id': spec['estimate_id'], 'values': values, 'episode_details': details})
            if j % 10000 == 0:
                print(j, '/', len(specs), flush=True)
        save_rows(DATA / 'estimates.jsonl.gz', summaries)
        csv_write(DATA / 'estimates.csv', summaries)
        save_rows(DATA / 'episode_vectors.jsonl.gz', vectors)
        save(stage_out / 'analysis_run.json', {'estimates': len(summaries), 'metric_counts': dict(Counter((r['metric_id'] for r in summaries))), 'family_counts': dict(Counter((r['family'] for r in summaries))), 'undefined_points': sum((r['estimate'] is None for r in summaries)), 'withheld_defined_intervals': sum((r['estimate'] is not None and r['ci_low'] is None for r in summaries)), 'specifications_written_before_estimates': True, 'sample': 160, 'windows': WINDOWS, 'bootstrap_draws': 2000})
        print('Complete:', len(summaries), 'estimates')
    build_supports()
    main()

