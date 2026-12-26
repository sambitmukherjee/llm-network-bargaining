"""Original source-specific human reconstruction and descriptive counterparts."""
def reconstruct(ctx):
    OUT=ctx.folder('human/reconstruction')
    external=ctx.data.human_inputs(ctx.human_directory)
    issues,deals,outcomes,networks,traces=[],[],[],[],[]
    import collections as co

    import csv

    import hashlib

    import itertools

    import json

    from pathlib import Path

    import random

    import statistics as st

    import zipfile

    CLASSES = {'line3': {'A': 'A|C', 'B': 'B', 'C': 'A|C'}, 'line4': {'A': 'A|D', 'B': 'B|C', 'C': 'B|C', 'D': 'A|D'}, 'line5': {'A': 'A|E', 'B': 'B|D', 'C': 'C', 'D': 'B|D', 'E': 'A|E'}, 'star3': {'H': 'H', 'L1': 'L1|L2|L3', 'L2': 'L1|L2|L3', 'L3': 'L1|L2|L3'}, 'stem': {'A': 'A', 'B': 'B', 'C': 'C|D', 'D': 'C|D'}, 'triangle': dict.fromkeys('ABC', 'A|B|C'), 'cycle4': dict.fromkeys('ABCD', 'A|B|C|D'), 'connected7': {str(x): str(x) for x in range(1, 8)}}

    checks = co.Counter()

    def sha(p):
        return hashlib.sha256(p.read_bytes()).hexdigest()

    def readcsv(p):
        with p.open(newline='') as f:
            return list(csv.DictReader(f))

    def save(name, rows):
        keys = list(dict.fromkeys((k for r in rows for k in r)))
        with (OUT / name).open('w', newline='') as f:
            w = csv.DictWriter(f, fieldnames=keys)
            w.writeheader()
            for r in rows:
                w.writerow({k: json.dumps(v, sort_keys=True) if isinstance(v, (list, dict)) else v for k, v in r.items()})

    def mean(xs):
        a = [x for x in xs if x is not None]
        return st.mean(a) if a else None

    def matchings(nodes, edges):
        if not nodes:
            yield []
            return
        a, tail = (nodes[0], nodes[1:])
        yield from matchings(tail, edges)
        for v in tail:
            if tuple(sorted((a, v))) in edges:
                for m in matchings([x for x in tail if x != v], edges):
                    yield ([(a, v)] + m)

    def nu(nodes, edges):
        return max(map(len, matchings(sorted(nodes), edges)))

    def issue(source, run, period, opportunity, code, detail, severity='hold', component=''):
        issues.append(dict(source_id=source, run_id=run, position_period=period, opportunity=opportunity, component=component, code=code, severity=severity, detail=detail))

    def metrics(row, payment, d, pie, r=0, initial=24):
        row.update(native_payment=payment, deal=d, agreement_pie=pie, disagreement_payment=r, initial_pie=initial)
        row['earnings_24'] = 24 * (payment - r) / (initial - 2 * r) if payment is not None else None
        row['gross_initial_24'] = 24 * payment / initial if payment is not None else None
        row['conditional_received_share'] = (payment - r) / (pie - 2 * r) if d == 1 and pie else None
        row['conditional_gross_share'] = payment / pie if d == 1 and pie else None
        return row

    def netrow(base, rows, m, capacity, pies, valid):
        n = len(rows)
        payment = sum((x['native_payment'] for x in rows)) if valid else None
        r, p0 = (rows[0]['disagreement_payment'], rows[0]['initial_pie'])
        z = dict(base, node_count=n, maximum_matching_size=capacity, completed_deals=m if valid else None, valid=valid, total_native_payment=payment)
        for k in ['matching_fraction', 'maximum_matching_frequency', 'network_participation', 'incremental_efficiency', 'matching_loss', 'delay_loss']:
            z[k] = None
        if valid:
            z.update(matching_fraction=m / capacity, maximum_matching_frequency=int(m == capacity), network_participation=2 * m / n, incremental_efficiency=(payment - n * r) / (capacity * (p0 - 2 * r)), matching_loss=(capacity - m) / capacity, delay_loss=sum((p0 - p for p in pies)) / (capacity * (p0 - 2 * r)))
            assert abs(1 - z['incremental_efficiency'] - z['matching_loss'] - z['delay_loss']) < 1e-10
            assert payment == n * r + sum((p - 2 * r for p in pies))
            checks['network_accounting_validated'] += 1
        networks.append(z)

    def reconstruct_sc():
        audit = {(x['archive'], x['member']): x for x in readcsv(ctx.root / 'data/human/archive_mapping.csv')}
        for c in readcsv(ctx.root / 'data/human/cohorts.csv'):
            if c['analysis_role'] not in ('primary_candidate', 'secondary_descriptive'):
                continue
            with zipfile.ZipFile(external[c['archive']]) as z:
                raw = z.read(c['member'])
            assert hashlib.sha256(raw).hexdigest() == c['raw_member_sha256']
            a = audit[c['archive'], c['member']]
            lines = raw.decode('latin1').splitlines()
            tokens = [x.split() for x in lines if x.strip()]
            head = {x[0]: x[1:] for x in tokens if x[0] != 'D'}
            run = head['IA'][1]
            n, periods = map(int, head['IB'])
            rotations = head['ID'][:-1]
            edges = {tuple(sorted(x)) for x in json.loads(a['source_edges'])}
            mp = json.loads(a['source_to_study_nodes'])
            nodes = sorted(mp)
            assert len(rotations) == n * periods
            persons = {}
            for p in range(1, periods + 1):
                roles = [rotations[i * periods + p - 1] for i in range(n)]
                assert sorted(roles) == nodes
                persons[p] = {v: i + 1 for i, v in enumerate(roles)}
            cap = nu(nodes, edges)
            end = int(c['primary_round_labels'].split('-')[1])
            groups = co.defaultdict(list)
            file_hold = c['initial_hold']
            if file_hold:
                issue('SC_DATA', run, '', '', file_hold, 'Odd labels 1,3,5,7,9; no evidence establishes their meaning. No relabeling or zero filling.')
            for lineno, line in enumerate(lines, 1):
                x = line.split()
                if not x or x[0] != 'D':
                    continue
                assert len(x) == 9, (c['member'], lineno, x)
                p, t, num = map(int, x[1:4])
                ev = dict(source_id='SC_DATA', run_id=run, archive=c['archive'], member=c['member'], source_line=lineno, position_period=p, opportunity=t, deal_number=num, sender=x[4], receiver=x[5], sender_share=int(x[6]), action=x[7], seconds=float(x[8]), raw_line=line)
                traces.append(ev)
                groups[p, t].append(ev)
            assert all((1 <= p <= periods and 1 <= t <= end for p, t in groups))
            for p, t in itertools.product(range(1, periods + 1), range(1, end + 1)):
                es = groups[p, t]
                errors = []
                if not es:
                    errors.append('missing_opportunity_records')
                if len({x['raw_line'] for x in es}) != len(es):
                    errors.append('duplicate_action_record')
                if any((tuple(sorted((x['sender'], x['receiver']))) not in edges for x in es)):
                    errors.append('infeasible_action_pair')
                if any((not 0 <= x['sender_share'] <= 24 for x in es)):
                    errors.append('share_outside_documented_pool')
                if any((x['action'] not in 'OCARE' for x in es)):
                    errors.append('unknown_action')
                if any((y['seconds'] < x['seconds'] for x, y in zip(es, es[1:]))):
                    errors.append('nonmonotone_time')
                ee = [x for x in es if x['action'] == 'E']
                used = [v for x in ee for v in (x['sender'], x['receiver'])]
                if len(used) != len(set(used)):
                    errors.append('completed_exchanges_exceed_node_capacity')
                if len(ee) > cap:
                    errors.append('completed_exchanges_exceed_maximum_matching')
                for e in ee:
                    prior = [x for x in es if x['source_line'] < e['source_line'] and {x['sender'], x['receiver']} == {e['sender'], e['receiver']}]
                    e['prior_pair_actions'] = [x['source_line'] for x in prior]
                    e['prior_acceptance_lines'] = [x['source_line'] for x in prior if x['action'] == 'A']
                    if c['network_label'] not in ('3LINE', '5LINE') and (not e['prior_acceptance_lines']):
                        errors.append('legacy_exchange_without_acceptance_trace')
                errors = sorted(set(errors))
                for code in errors:
                    issue('SC_DATA', run, p, t, code, dict(member=c['member'], event_lines=[x['source_line'] for x in es], exchange_lines=[x['source_line'] for x in ee]))
                valid = not errors and (not file_hold)
                paid = {}
                for j, e in enumerate(ee, 1):
                    x, y = (e['sender'], e['receiver'])
                    sx = e['sender_share']
                    paid[x] = (sx, y, e['seconds'], e['source_line'])
                    paid[y] = (24 - sx, x, e['seconds'], e['source_line'])
                    deals.append(dict(source_id='SC_DATA', run_id=run, position_period=p, opportunity=t, component=c['study_network'], deal_id=f'SC:{run}:{p}:{t}:{j}', record_kind='completed_deal', completed_deals_represented=1, component_valid=valid, position_1=x, position_2=y, canonical_1=mp[x], canonical_2=mp[y], payment_1=sx, payment_2=24 - sx, agreement_pie=24, agreement_stage=None, seconds=e['seconds'], source_rows=[e['source_line']], offer_acceptance_rows=e['prior_pair_actions'], validation_status='validated' if valid else 'held', qualification='Receiver payment derived from documented default 24, not independently observed', pool_basis=c['pool_basis']))
                current = []
                for v in nodes:
                    hit = paid.get(v)
                    row = dict(source_id='SC_DATA', cohort_id=c['cohort_id'], analysis_role=c['analysis_role'], run_id=run, position_period=p, opportunity=t, participant_id=f'{run}:slot{persons[p][v]}', source_position=v, canonical_position=mp[v], node_class=CLASSES[c['study_network']][mp[v]], study_network=c['study_network'], component=c['study_network'], treatment=c['network_label'], period_scope='all', agreement_stage=None, agreement_seconds=hit[2] if hit and valid else None, partner=hit[1] if hit and valid else None, partner_candidates=[hit[1]] if hit and valid else [], observed_native_payment=hit[0] if hit else 0 if valid else None, source_rows=[x['source_line'] for x in es], archive=c['archive'], member=c['member'], pool_basis=c['pool_basis'], valid_earnings=valid, valid_participation=valid, valid_conditional_share=valid, hold_reason=';'.join(errors + [file_hold] if file_hold else errors), nominal_opportunities=end)
                    metrics(row, hit[0] if hit and valid else 0 if valid else None, int(hit is not None) if valid else None, 24 if hit and valid else None)
                    outcomes.append(row)
                    current.append(row)
                netrow(dict(source_id='SC_DATA', cohort_id=c['cohort_id'], run_id=run, position_period=p, opportunity=t, component=c['study_network'], study_network=c['study_network'], treatment=c['network_label'], period_scope='all', nominal_opportunities=end), current, len(ee), cap, [24] * len(ee), valid)
            checks['SC_files_parsed'] += 1

    def ccf_edges(isx, bt, tb):
        return {(1, 3), (2, 3), (4, 6), (4, 7), (5, 7)} | ({(5, 6)} if isx else set()) | ({(3, 4)} if bt else set()) | ({(2, 6)} if tb else set())

    def reconstruct_ccf():
        path = external['charness_2007_corrected_data.txt']
        text = path.read_text()
        start = text.index('session\tperiod\tround')
        (OUT / 'charness_dictionary_and_correction_notice.txt').write_text(text[:start])
        offset = len(text[:start].splitlines())
        raw = []
        for i, r in enumerate(csv.DictReader(text[start:].splitlines(), delimiter='\t'), offset + 2):
            assert len(r) == 19 and None not in r
            z = {k: int(v) if v else None for k, v in r.items()}
            z['source_line'] = i
            raw.append(z)
        save('charness_stage_records.csv', raw)
        assert len({(x['session'], x['period'], x['round'], x['position']) for x in raw}) == len(raw)
        grouped = co.defaultdict(lambda: co.defaultdict(dict))
        for r in raw:
            grouped[r['session'], r['period']][r['round']][r['position']] = r
        session_people = {s: {r['id'] for r in raw if r['session'] == s} for s in range(1, 16)}
        assert all((len(x) == 7 for x in session_people.values()))
        for (session, period), gg in sorted(grouped.items()):
            assert sorted(gg) == list(range(1, max(gg) + 1))
            assert len({r['id'] for r in gg[1].values()}) == len(gg[1])
            ids = {r['id'] for r in gg[1].values()}
            assert ids.issubset(session_people[session])
            isx = any((r['X'] for r in gg[1].values()))
            isn = any((r['N'] for r in gg[1].values()))
            assert isx != isn
            bt = any((r['link_bt'] for g in gg.values() for r in g.values()))
            tb = any((r['link_tb'] for g in gg.values() for r in g.values()))
            assert period <= 4 and (not (bt or tb)) or (period >= 5 and bt != tb)
            future = [r for r in raw if r['session'] == session and r['period'] >= 5]
            future_bt = any((r['link_bt'] for r in future))
            treatment = (1 if future_bt else 3) if isx else 2 if future_bt else 4
            edges = ccf_edges(isx, bt, tb)
            components = [('V', [1, 2, 3], 'line3', {1: 'A', 2: 'C', 3: 'B'}), ('X' if isx else 'N', [4, 5, 6, 7], 'cycle4' if isx else 'line4', {4: 'A', 5: 'B', 6: 'C', 7: 'D'} if isx else {4: 'B', 5: 'D', 6: 'A', 7: 'C'})] if period <= 4 else [('connected7', list(range(1, 8)), 'connected7', {x: str(x) for x in range(1, 8)})]
            for component, nodes, network, mp in components:
                ce = {e for e in edges if all((x in nodes for x in e))}
                run = f'CCF:{session}'
                cohort = ('CCF_V_WITH_X' if isx else 'CCF_V_WITH_N') if component == 'V' else 'CCF_N_WITH_V' if component == 'N' else 'CCF_X_CONTEXT_ONLY' if component == 'X' else 'CCF_POSTLINK_VALIDATION'
                scope = 'prelink' if period <= 4 else 'postlink'
                errors = []
                states = {}
                period_deals = []
                missing = set(nodes) - set(gg[1])
                if missing:
                    errors.append('missing_initial_stage_position')
                    issue('CCF_DATA', run, period, 1, 'missing_initial_stage_position', dict(missing=sorted(missing), ever_present={v: any((v in g for g in gg.values())) for v in missing}), component=component)
                for stage, g0 in sorted(gg.items()):
                    g = {v: r for v, r in g0.items() if v in nodes}
                    if not g:
                        continue
                    following = {v: r for v, r in gg.get(stage + 1, {}).items() if v in nodes}
                    if not set(following).issubset(g):
                        errors.append('stage_position_reappears')
                    for v in g:
                        r = g[v]
                        if v in gg[1]:
                            assert r['id'] == gg[1][v]['id']
                        assert r['amount'] == 2500 - 100 * (stage - 1)
                        if v in following and r['payoff'] != 0:
                            issue('CCF_DATA', run, period, stage, 'nonzero_payment_before_terminal_stage', dict(position=v, payment=r['payoff'], source_line=r['source_line']), 'qualification', component)
                    exits = sorted(set(g) - set(following))
                    sols = []
                    for m in matchings(exits, ce):
                        used = {v for e in m for v in e}
                        if any((g[v]['payoff'] != 200 for v in exits if v not in used)):
                            continue
                        if any((g[a]['payoff'] + g[b]['payoff'] != g[a]['amount'] for a, b in m)):
                            continue
                        sols.append(m)

                    def direct(m):
                        score = 0
                        for a, b in m:
                            prop, resp = (a, b) if (a in (1, 2, 4, 5)) == (stage % 2 == 1) else (b, a)
                            if g[resp]['vote'] == 1 and g[resp]['by'] == prop:
                                score += 1
                        return score
                    if sols:
                        best = max(map(direct, sols))
                        sols = [m for m in sols if direct(m) == best]
                    if not sols:
                        errors.append('terminal_payments_do_not_form_feasible_matching')
                        issue('CCF_DATA', run, period, stage, 'terminal_payments_do_not_form_feasible_matching', dict(exit_positions=exits, rows=[g[v] for v in exits]), component=component)
                        for v in exits:
                            states[v] = dict(stage=stage, row=g[v], deal=None, partners=[])
                        continue
                    checks['CCF_stage_components_accounted'] += 1
                    if len(sols) > 1:
                        issue('CCF_DATA', run, period, stage, 'partner_identity_not_unique', sols, 'qualification', component)
                    dsets = [{v for e in m for v in e} for m in sols]
                    for v in exits:
                        ds = {int(v in used) for used in dsets}
                        partners = sorted({b if a == v else a for m in sols for a, b in m if v in (a, b)})
                        states[v] = dict(stage=stage, row=g[v], deal=next(iter(ds)) if len(ds) == 1 else None, partners=partners)
                        if len(ds) != 1:
                            errors.append('participation_not_unique')
                    common = set(map(tuple, sols[0]))
                    for m in sols[1:]:
                        common &= set(map(tuple, m))
                    for a, b in sorted(common):
                        period_deals.append(dict(source_id='CCF_DATA', run_id=run, position_period=1, opportunity=period, component=component, deal_id=f'CCF:{session}:{period}:{stage}:{a}-{b}', record_kind='completed_deal', completed_deals_represented=1, position_1=a, position_2=b, canonical_1=mp[a], canonical_2=mp[b], payment_1=g[a]['payoff'], payment_2=g[b]['payoff'], agreement_pie=g[a]['amount'], agreement_stage=stage, seconds=None, source_rows=[g[a]['source_line'], g[b]['source_line']], offer_acceptance_rows=[g[a], g[b]], validation_status='validated', qualification='Terminal payments, graph, stage exits; feasible recorded partner choices used where jointly consistent', pool_basis='recorded_stage_amount'))
                    if len(sols) > 1:
                        period_deals.append(dict(source_id='CCF_DATA', run_id=run, position_period=1, opportunity=period, component=component, deal_id=f'CCF:{session}:{period}:{stage}:alternatives', record_kind='matching_alternatives', completed_deals_represented=len(sols[0]) - len(common), agreement_stage=stage, validation_status='partner_ambiguous', candidate_matchings=sols, qualification='Not an additional deal; outcomes retain only invariant participation, payment and agreement stage'))
                    for a, b in sorted(common):
                        prop, resp = (a, b) if (a in (1, 2, 4, 5)) == (stage % 2 == 1) else (b, a)
                        flags = []
                        if g[prop]['accepted'] != 1:
                            flags.append('proposer_accepted_flag')
                        if g[resp]['vote'] != 1:
                            flags.append('responder_vote')
                        if g[resp]['by'] != prop:
                            flags.append('recorded_chosen_proposer')
                        if g[prop]['offer'] != g[resp]['payoff']:
                            flags.append('offer_payment')
                        if flags:
                            issue('CCF_DATA', run, period, stage, 'nonpayment_fields_conflict_with_terminal_matching', dict(pair=[a, b], fields=flags, rows=[g[a]['source_line'], g[b]['source_line']]), 'qualification', component)
                for v in set(nodes) - set(states):
                    states[v] = dict(stage=None, row=dict(id=None, payoff=None, amount=None), deal=None, partners=[])
                valid = not errors
                if errors:
                    issue('CCF_DATA', run, period, '', 'component_withheld', sorted(set(errors)), component=component)
                current = []
                for v in nodes:
                    state = states[v]
                    r = state['row']
                    d = state['deal']
                    row = dict(source_id='CCF_DATA', cohort_id=cohort, analysis_role='primary_candidate' if cohort in ('CCF_V_WITH_X', 'CCF_V_WITH_N', 'CCF_N_WITH_V') else 'validation_only', run_id=run, position_period=1, opportunity=period, participant_id=f"CCF:{session}:id{r['id']}", source_position=v, canonical_position=mp[v], node_class=CLASSES[network][mp[v]], study_network=network, component=component, treatment=treatment, period_scope=scope, agreement_stage=state['stage'] if d else None, agreement_seconds=None, partner=state['partners'][0] if len(state['partners']) == 1 else None, partner_candidates=state['partners'], observed_native_payment=r['payoff'], source_rows=[x[v]['source_line'] for x in gg.values() if v in x], archive='', member=path.name, pool_basis='recorded_stage_amount', valid_earnings=valid, valid_participation=valid, valid_conditional_share=valid, hold_reason=';'.join(sorted(set(errors))), nominal_opportunities=4 if scope == 'prelink' else 6, terminal_stage=state['stage'])
                    metrics(row, r['payoff'] if valid else None, d if valid else None, r['amount'] if d == 1 and valid else None, 200, 2500)
                    outcomes.append(row)
                    current.append(row)
                for x in period_deals:
                    x['component_valid'] = valid
                    if x['record_kind'] == 'matching_alternatives':
                        known = {tuple(sorted((q['position_1'], q['position_2']))) for q in period_deals if q['record_kind'] == 'completed_deal' and q['agreement_stage'] == x['agreement_stage']}
                        x['candidate_matchings'] = [[e for e in m if tuple(sorted(e)) not in known] for m in x['candidate_matchings']]
                    if not valid and x['validation_status'] == 'validated':
                        x['validation_status'] = 'held_component'
                    deals.append(x)
                m = sum((x['deal'] or 0 for x in current)) // 2
                pies = [x['agreement_pie'] for x in current if x['deal'] == 1][::2]
                pc = co.Counter((x['agreement_pie'] for x in current if x['deal'] == 1))
                if valid:
                    assert all((v % 2 == 0 for v in pc.values()))
                    pies = [p for p, cnt in pc.items() for _ in range(cnt // 2)]
                netrow(dict(source_id='CCF_DATA', cohort_id=cohort, run_id=run, position_period=1, opportunity=period, component=component, study_network=network, treatment=treatment, period_scope=scope, nominal_opportunities=4 if scope == 'prelink' else 6), current, m, nu(nodes, ce), pies, valid)
            checks['CCF_periods_parsed'] += 1
        checks['CCF_stage_rows_parsed'] = len(raw)

    def hierarchical_summaries():
        """Keep all nominal opportunities; an unresolved cell withholds a run metric."""
        runrows = []
        metric_fields = {'native_payment': 'native_payment', 'earnings_24': 'earnings_24', 'gross_initial_24': 'gross_initial_24', 'participation': 'deal', 'conditional_received_share': 'conditional_received_share', 'conditional_gross_share': 'conditional_gross_share'}
        primary = [r for r in outcomes if r['analysis_role'] in ('primary_candidate', 'secondary_descriptive')]
        for window in ('primary', 'exclude_first'):
            selected = [r for r in primary if window == 'primary' or (r['source_id'] == 'SC_DATA' and r['opportunity'] != 1)]
            byrun = co.defaultdict(list)
            for r in selected:
                byrun[r['cohort_id'], r['run_id']].append(r)
            for (cohort, run), rs in sorted(byrun.items()):
                assignments = [('position', x) for x in sorted({r['canonical_position'] for r in rs})]
                assignments += [('node_class', x) for x in sorted({r['node_class'] for r in rs})]
                for level, role in assignments:
                    use = [r for r in rs if r['canonical_position' if level == 'position' else 'node_class'] == role]
                    for metric, field in metric_fields.items():
                        conditional = metric.startswith('conditional')
                        validkey = 'valid_conditional_share' if conditional else 'valid_participation' if metric == 'participation' else 'valid_earnings'
                        complete = all((r[validkey] for r in rs))
                        cells = co.defaultdict(list)
                        for r in use:
                            period = r['opportunity'] if r['source_id'] == 'CCF_DATA' else r['position_period']
                            cells[period, r['canonical_position'], r['participant_id']].append(r)
                        cellvalues = co.defaultdict(list)
                        definedcells = 0
                        for (period, pos, person), cr in cells.items():
                            value = mean((r[field] for r in cr))
                            if value is not None:
                                cellvalues[period, pos].append(value)
                                definedcells += 1
                        periods = co.defaultdict(list)
                        for (p, pos), values in cellvalues.items():
                            periods[p].append(mean(values))
                        value = mean((mean(v) for v in periods.values())) if complete else None
                        runrows.append(dict(source_id=rs[0]['source_id'], cohort_id=cohort, run_id=run, study_network=rs[0]['study_network'], window=window, aggregation_level=level, role=role, metric=metric, estimate=value, run_eligible=complete, nominal_individual_opportunities=len(use), validated_individual_opportunities=sum((r[validkey] for r in use)), completed_individual_deals=sum((r['deal'] == 1 for r in use)), defined_participant_position_cells=definedcells, defined_position_periods=len(cellvalues), defined_periods=len(periods), hold_reason=';'.join(sorted({r['hold_reason'] for r in rs if r['hold_reason']})), treatment=rs[0]['treatment']))
            ng = co.defaultdict(list)
            for r in networks:
                if r['cohort_id'] not in {x['cohort_id'] for x in primary}:
                    continue
                if window == 'exclude_first' and r['source_id'] != 'SC_DATA':
                    continue
                if window == 'exclude_first' and r['opportunity'] == 1:
                    continue
                ng[r['cohort_id'], r['run_id']].append(r)
            for (cohort, run), rs in sorted(ng.items()):
                for metric in ('matching_fraction', 'maximum_matching_frequency', 'network_participation', 'incremental_efficiency', 'matching_loss', 'delay_loss', 'total_native_payment'):
                    pg = co.defaultdict(list)
                    for r in rs:
                        pg[r['position_period']].append(r[metric])
                    complete = all((r['valid'] for r in rs))
                    value = mean((mean(v) for v in pg.values())) if complete else None
                    runrows.append(dict(source_id=rs[0]['source_id'], cohort_id=cohort, run_id=run, study_network=rs[0]['study_network'], window=window, aggregation_level='network', role='all', metric=metric, estimate=value, run_eligible=complete, nominal_individual_opportunities=sum((r['node_count'] for r in rs)), validated_individual_opportunities=sum((r['node_count'] for r in rs if r['valid'])), nominal_network_opportunities=len(rs), validated_network_opportunities=sum((r['valid'] for r in rs)), treatment=rs[0]['treatment']))
        splits = [dict(r, window=f"treatment_{r['treatment']}_split") for r in runrows if r['source_id'] == 'CCF_DATA' and r['window'] == 'primary']
        runrows.extend(splits)
        save('human_run_summaries.csv', runrows)
        grouped = co.defaultdict(list)
        for r in runrows:
            grouped[r['cohort_id'], r['window'], r['aggregation_level'], r['role'], r['metric']].append(r)
        all_sessions = {c: sorted({r['run_id'] for r in runrows if r['cohort_id'] == c}) for c in {r['cohort_id'] for r in runrows}}

        def percentile(xs, q):
            xs = sorted(xs)
            p = (len(xs) - 1) * q
            i = int(p)
            return xs[i] + (xs[min(i + 1, len(xs) - 1)] - xs[i]) * (p - i)
        draws = {}
        for context, cohort in [('N', 'CCF_V_WITH_N'), ('X', 'CCF_V_WITH_X')]:
            key = f'human:ccf:{context}_context:prelink'
            seed = int.from_bytes(hashlib.sha256(f'20261216|{key}'.encode()).digest()[:8], 'big')
            rng = random.Random(seed)
            sessions = all_sessions[cohort]
            draws[context] = [[rng.choice(sessions) for _ in sessions] for _ in range(2000)]
        summaries = []
        for (cohort, window, level, role, metric), rs in sorted(grouped.items()):
            values = {r['run_id']: r['estimate'] for r in rs}
            defined = [v for v in values.values() if v is not None]
            z = dict(source_id=rs[0]['source_id'], cohort_id=cohort, study_network=rs[0]['study_network'], window=window, aggregation_level=level, role=role, metric=metric, estimate=mean(defined), candidate_runs=len(rs), eligible_runs=sum((r['run_eligible'] for r in rs)), contributing_runs=len(defined), held_runs=sum((not r['run_eligible'] for r in rs)), subset_qualification='validated complete-run subset' if any((not r['run_eligible'] for r in rs)) else 'all prespecified runs', ci_lower=None, ci_upper=None, bootstrap_draws=None, undefined_draws=None, uncertainty='No new interval: participant reuse across archive runs unresolved', run_values=values)
            z['candidate_individual_opportunities'] = sum((r['nominal_individual_opportunities'] for r in rs))
            z['included_individual_opportunities'] = sum((r['nominal_individual_opportunities'] for r in rs if r['run_eligible']))
            for field in ('completed_individual_deals', 'defined_participant_position_cells', 'defined_position_periods', 'defined_periods', 'nominal_network_opportunities'):
                z['included_' + field] = sum((r[field] for r in rs if r['run_eligible'] and r['estimate'] is not None)) if any((field in r for r in rs)) else None
            if cohort.startswith('CCF_') and window == 'primary':
                context = 'X' if cohort == 'CCF_V_WITH_X' else 'N'
                vals = [mean((values.get(x) for x in d)) for d in draws[context]]
                good = [x for x in vals if x is not None]
                z.update(bootstrap_draws=2000, undefined_draws=2000 - len(good), uncertainty='Descriptive 95% whole-session percentile interval; original candidate sessions resampled, held/undefined session metrics remain missing')
                if len(good) >= 1900:
                    z.update(ci_lower=percentile(good, 0.025), ci_upper=percentile(good, 0.975))
                else:
                    z['uncertainty'] += '; interval withheld (>5% undefined draws)'
            elif cohort.startswith('CCF_'):
                z['uncertainty'] = 'Treatment-split descriptive points only; no new interval'
            summaries.append(z)
        save('human_position_summaries.csv', summaries)
        return (runrows, summaries)
    reconstruct_sc();reconstruct_ccf()
    for name,values in [('human_deal_ledger.csv',deals),('human_period_outcomes.csv',outcomes),('human_network_outcomes.csv',networks),('human_source_events.csv',traces),('reconstruction_exceptions.csv',issues)]:save(name,values)
    runrows,summaries=hierarchical_summaries()
    ctx.save(OUT/'reconstruction_counts.json',dict(checks,deal_ledger_rows=len(deals),individual_outcomes=len(outcomes),network_outcomes=len(networks),exception_rows=len(issues),run_summary_rows=len(runrows),position_summary_rows=len(summaries)))
    print('Reconstructed external human records',flush=True)


def llm_counterparts(ctx):

    import collections as co
    import csv,gzip,hashlib,itertools,json,random,statistics,re
    from pathlib import Path
    from llm_network_bargaining.networks import get_network
    out=ctx.folder('human/comparisons')
    names=list(ctx.config['decision']['sample']['networks']);nets={n:get_network(n) for n in names}
    classes={};capacities={}
    refs=list(ctx.data.iter_llm());paths=sorted(ctx.data.path(r) for r in refs)
    manifest={r.relative_path:{'sha256':r.sha256} for r in refs};replayed=set(manifest)
    def readcsv(path):
        with path.open(newline='') as f:
            return list(csv.DictReader(f))

    def save(out, name, rows):
        keys = list(dict.fromkeys((k for r in rows for k in r)))
        with (out / name).open('w', newline='') as f:
            w = csv.DictWriter(f, fieldnames=keys)
            w.writeheader()
            for r in rows:
                w.writerow({k: json.dumps(v, sort_keys=True, ensure_ascii=False) if isinstance(v, (list, dict)) else v for k, v in r.items()})

    def number(x):
        return None if x in ('', None) else float(x)

    def mean(xs):
        a = [x for x in xs if x is not None]
        return statistics.mean(a) if a else None

    def sha(p):
        return hashlib.sha256(p.read_bytes()).hexdigest()

    def draw_indices(network, setting):
        key = f'llm:{network}:{setting}'
        seed = int.from_bytes(hashlib.sha256(f'20261216|{key}'.encode()).digest()[:8], 'big')
        rng = random.Random(seed)
        return [[rng.randrange(10) for _ in range(10)] for _ in range(2000)]

    def percentile(xs, q):
        xs = sorted(xs)
        p = (len(xs) - 1) * q
        i = int(p)
        return xs[i] + (xs[min(i + 1, len(xs) - 1)] - xs[i]) * (p - i)

    def summarize_llm(rows, draws):
        """Resample whole episodes; pooled ratios retain episode numerators/counts."""
        rows = sorted(rows, key=lambda r: int(r['episode_index']))
        assert [int(r['episode_index']) for r in rows] == list(range(10))
        pooled = rows[0]['aggregation'] == 'pooled_ratio'
        nums = [number(r['numerator']) or 0 for r in rows]
        den = [number(r['denominator']) or 0 for r in rows]

        def estimate(indices):
            d = sum((den[i] for i in indices))
            return sum((nums[i] for i in indices)) / d if d else None
        point = estimate(range(10))
        boot = [estimate(d) for d in draws]
        valid = [x for x in boot if x is not None]
        result = dict(estimate=point, ci_lower=None, ci_upper=None, candidate_episodes=10, contributing_episodes=sum((d > 0 for d in den)), bootstrap_draws=2000, undefined_draws=2000 - len(valid), aggregation='pooled_ratio' if pooled else 'episode_equal', episode_values={str(r['episode_index']): number(r['estimate']) for r in rows}, numerator_total=sum(nums), denominator_total=sum(den), qualifying_deals=sum((number(r.get('qualifying_deals')) or 0 for r in rows)), uncertainty='Descriptive 95% whole-episode percentile interval; shared physical-cluster draws')
        if point is not None and len(valid) >= 1900:
            result.update(ci_lower=percentile(valid, 0.025), ci_upper=percentile(valid, 0.975))
        else:
            result['uncertainty'] += '; interval withheld (undefined point or >5% undefined draws)'
        return result
    def matchings(nodes, edges):
        if not nodes:
            yield []
            return
        a, *tail = nodes
        yield from matchings(tail, edges)
        for b in tail:
            if tuple(sorted((a, b))) in edges:
                for m in matchings([x for x in tail if x != b], edges):
                    yield ([(a, b)] + m)

    for net, g in nets.items():
        edges = {tuple(sorted(e)) for e in g.edges}
        orbit = {v: {v} for v in g.nodes}
        for perm in itertools.permutations(g.nodes):
            m = dict(zip(g.nodes, perm))
            if {tuple(sorted((m[a], m[b]))) for a, b in edges} == edges:
                for v in g.nodes:
                    orbit[v].add(m[v])
        classes[net] = {v: '|'.join(sorted(orbit[v])) for v in g.nodes}
        capacities[net] = max(map(len, matchings(list(g.nodes), edges)))

    foci = {'line3': ('B', 24), 'line4': ('B|C', 16), 'line5': ('B|D', 24), 'star3': ('H', 24), 'star4': ('H', 24), 'stem': ('B', 18)}

    individual = []

    roundrows = []

    ledger = []

    events = []

    episodes = []

    metrics = []

    audit = []

    def add(base, window, level, role, metric, value, qualifying=0, numerator=None, denominator=None):
        pooled = numerator is not None
        metrics.append(dict(base, window=window, aggregation_level=level, role=role, metric=metric, estimate=value, aggregation='pooled_ratio' if pooled else 'episode_equal', numerator=numerator if pooled else value, denominator=denominator if pooled else int(value is not None), qualifying_deals=qualifying))

    def component(nodes, edges, root):
        seen = {root}
        stack = [root]
        while stack:
            a = stack.pop()
            for x, y in edges:
                b = y if x == a else x if y == a else None
                if b in nodes and b not in seen:
                    seen.add(b)
                    stack.append(b)
        return sorted(seen)

    for path in paths:
        rel = str(path.relative_to(ctx.root))
        assert sha(path) == manifest[rel]['sha256'] and rel in replayed
        records = [json.loads(line) for line in gzip.open(path, 'rt')]
        h = records[0]
        footer = records[-1]
        net = h['network_id']
        setting = h['knowledge']
        ep = h['episode_index']
        config = h['config_name']
        assert (config, setting) in [('minimum_study', 'full_map'), ('own_links_arm', 'own_links')]
        assert h['type'] == 'header' and footer['type'] == 'footer' and (footer['status'] == 'completed')
        assert h['dry_run_bot'] is None and h['settings']['rounds'] == 24
        assert h['models']['terra']['model_id'] == 'gpt-6.1-terra' and h['models']['terra']['reasoning_effort'] == 'none'
        assert h['started_at'].startswith('2026-11-06')
        g = nets[net]
        edges = {tuple(sorted(e)) for e in g.edges}
        nodes = g.nodes
        base = dict(study_network=net, information_setting=setting, episode_index=ep, episode_id=f'{config}/{net}/{setting}/terra/{ep:03d}', config_name=config)
        rd = co.defaultdict(list)
        ends = {}
        offers = {}
        turns = []
        totals = dict.fromkeys(nodes, 0)
        for idx, r in enumerate(records, 1):
            typ = r['type']
            if typ == 'turn':
                turns.append((idx, r))
            elif typ == 'offer':
                makerturn = next((x for x in reversed(turns) if x[1]['agent'] == r['maker'] and x[1]['round'] == r['round']), None)
                assert makerturn and makerturn[1]['applied'] == 'offer'
                offers[r['offer_id']] = (idx, r, makerturn)
            elif typ == 'deal':
                a, b = (r['maker'], r['recipient'])
                t = r['round']
                assert tuple(sorted((a, b))) in edges
                assert r['maker_points'] + r['recipient_points'] == 24 and 0 <= r['maker_points'] <= 24
                assert not {a, b} & {v for d in rd[t] for v in (d['maker'], d['recipient'])}
                oi, offer, mt = offers[r['offer_id']]
                assert all((r[k] == offer[k] for k in ['maker', 'recipient', 'maker_points', 'recipient_points', 'round']))
                at = turns[-1]
                assert at[1]['agent'] == b and at[1]['applied'] == 'accept' and at[1]['valid']
                assert at[1]['requested']['to'] == a
                previous = rd[t][-1]['source_line'] if rd[t] else None
                used = {v for d in rd[t] for v in (d['maker'], d['recipient'])}
                d = dict(base, round=t, deal_order=len(rd[t]) + 1, maker=a, recipient=b, maker_points=r['maker_points'], recipient_points=r['recipient_points'], phase=r['phase'], offer_id=r['offer_id'], source_path=rel, source_line=idx, offer_line=oi, maker_decision_line=mt[0], acceptance_line=at[0], remaining_before=sorted(set(nodes) - used))
                rd[t].append(d)
                if t >= 13:
                    ledger.append(d)
                if net in ('line4', 'line5') and t >= 13:
                    focal = {'B', 'C'} if net == 'line4' else {'B', 'D'}
                    for v, pay in [(a, r['maker_points']), (b, r['recipient_points'])]:
                        if v not in focal:
                            continue
                        comp = component(set(nodes) - used, edges, v)
                        category = 'first' if previous is None else 'residual_dyad' if len(comp) == 2 else 'residual_P3' if len(comp) == 3 else 'other'
                        decision = mt if v == a else at
                        prompt = decision[1]['meta']['messages'][-1]['content']
                        current = prompt.split('This round so far:', 1)[-1] if 'This round so far:' in prompt else ''
                        done_line = next((x for x in current.splitlines() if 'Neighbours already done this round:' in x), '')
                        visible = [u for u in used if tuple(sorted((v, u))) in edges and re.search('(?<!\\w)' + re.escape(h['names'][u]) + '(?!\\w)', done_line)]
                        strict = previous is None or (decision[0] > previous and bool(visible))
                        events.append(dict(base, round=t, source_path=rel, source_line=idx, focal=v, payment=pay, category=category, residual_component=comp, focal_decision_line=decision[0], previous_deal_line=previous, visible_closed_neighbours=sorted(visible), strict_updated_observation=strict))
            elif typ == 'round_end':
                t = r['round']
                assert t not in ends
                ends[t] = r
                actual = dict.fromkeys(nodes, 0)
                for d in rd[t]:
                    actual[d['maker']] = d['maker_points']
                    actual[d['recipient']] = d['recipient_points']
                assert actual == r['points']
                assert len(rd[t]) <= capacities[net]
                for v in nodes:
                    totals[v] += actual[v]
                if t >= 13:
                    m = len(rd[t])
                    cap = capacities[net]
                    roundrows.append(dict(base, round=t, completed_deals=m, maximum_matching_size=cap, matching_fraction=m / cap, maximum_matching_frequency=int(m == cap), network_participation=2 * m / len(nodes), total_points_24=sum(actual.values()), incremental_surplus_efficiency=m / cap, matching_loss=(cap - m) / cap, delay_loss=0, source_path=rel, source_line=idx))
                    for v in nodes:
                        hit = next((d for d in rd[t] if v in (d['maker'], d['recipient'])), None)
                        individual.append(dict(base, round=t, canonical_position=v, node_class=classes[net][v], earnings_24=actual[v], deal=int(hit is not None), received_share=actual[v] / 24 if hit else None, partner=(hit['recipient'] if hit['maker'] == v else hit['maker']) if hit else None, agreement_phase=hit['phase'] if hit else None, source_path=rel, source_line=idx, deal_source_line=hit['source_line'] if hit else None))
        assert sorted(ends) == list(range(1, 25)) and totals == footer['totals']
        episodes.append(dict(base, source_path=rel, sha256=sha(path), started_at=h['started_at'], completed_rounds=24, completed_deals=sum(map(len, rd.values())), source_replay_receipt_ok=True, invalid_requested_turns=sum((not r['valid'] for _, r in turns))))
        for window, end in [('primary', 24), ('no_last', 23)]:
            pernode = {}
            for v in nodes:
                ys = [ends[t]['points'][v] for t in range(13, end + 1)]
                pays = [d['maker_points'] if d['maker'] == v else d['recipient_points'] for t in range(13, end + 1) for d in rd[t] if v in (d['maker'], d['recipient'])]
                vals = {'earnings_24': mean(ys), 'participation': len(pays) / len(ys), 'share_agent_first': mean((p / 24 for p in pays))}
                pernode[v] = vals
                for metric, value in vals.items():
                    add(base, window, 'position', v, metric, value, len(pays))
            cv = {}
            for cl in sorted(set(classes[net].values())):
                members = [v for v in nodes if classes[net][v] == cl]
                for metric in ('earnings_24', 'participation', 'share_agent_first'):
                    val = mean((pernode[v][metric] for v in members))
                    cv[cl, metric] = val
                    count = sum((len([d for t in range(13, end + 1) for d in rd[t] if v in (d['maker'], d['recipient'])]) for v in members))
                    add(base, window, 'node_class', cl, metric, val, count)
            q = [r for r in roundrows if r['episode_id'] == base['episode_id'] and r['round'] <= end]
            for metric in ('matching_fraction', 'maximum_matching_frequency', 'network_participation', 'total_points_24', 'incremental_surplus_efficiency', 'matching_loss', 'delay_loss'):
                add(base, window, 'network', 'all', metric, mean((r[metric] for r in q)), sum((r['completed_deals'] for r in q)))
            if net in foci:
                cl, b = foci[net]
                add(base, window, 'node_class', cl, 'power_use_index', (cv[cl, 'earnings_24'] - 12) / (b - 12))
            if net == 'line5':
                add(base, window, 'contrast', 'A|E versus C', 'p5_endpoint_minus_centre', cv['A|E', 'earnings_24'] - cv['C', 'earnings_24'])
                add(base, window, 'contrast', 'B|D versus A|E', 'p5_offcentre_minus_endpoint', cv['B|D', 'earnings_24'] - cv['A|E', 'earnings_24'])
            relations = {'star3': [('H_vs_leaves', 'H', 'L1|L2|L3')], 'line4': [('inner_vs_endpoint', 'B|C', 'A|D')], 'stem': [('B_vs_A', 'B', 'A'), ('B_vs_CD', 'B', 'C|D')]}.get(net, [])
            for label, fc, pc in relations:
                payments = []
                for t in range(13, end + 1):
                    for d in rd[t]:
                        for v, u, pay in [(d['maker'], d['recipient'], d['maker_points']), (d['recipient'], d['maker'], d['recipient_points'])]:
                            if classes[net][v] == fc and classes[net][u] == pc:
                                payments.append(pay)
                add(base, window, 'relation', label, 'deal_allocation_pooled', mean(payments), len(payments), sum(payments), len(payments))
                add(base, window, 'relation', label, 'deal_allocation_run_equal', mean(payments), len(payments))
            if net in ('line4', 'line5'):
                ee = [x for x in events if x['episode_id'] == base['episode_id'] and x['round'] <= end]
                for cat in ('first', 'residual_dyad', 'residual_P3'):
                    if cat == 'residual_P3' and net == 'line4':
                        continue
                    for filt in ('logical', 'strict_updated_observation'):
                        pays = [x['payment'] for x in ee if x['category'] == cat and (filt == 'logical' or x['strict_updated_observation'])]
                        add(base, window, 'event', cat, f'event_focal_allocation_{filt}', mean(pays), len(pays), sum(pays), len(pays))
        audit.append(dict(episode_id=base['episode_id'], all_round_payments_reconciled=True, feasible_disjoint_deals=True, footer_totals_reconciled=True, frozen_input_hash_matches=True))

    assert len({r['episode_id'] for r in episodes}) == 160

    assert len(roundrows) == 1920 and sum((r['maximum_matching_frequency'] for r in roundrows)) == 1919

    assert len(individual) == 7200

    groups = co.defaultdict(list)

    for r in metrics:
        groups[r['study_network'], r['information_setting'], r['window'], r['aggregation_level'], r['role'], r['metric']].append(r)

    summaries = []

    draws = {}

    for (net, setting, window, level, role, metric), rs in sorted(groups.items()):
        indices = draws.setdefault((net, setting), draw_indices(net, setting))
        summaries.append(dict(study_network=net, information_setting=setting, window=window, aggregation_level=level, role=role, metric=metric, **summarize_llm(rs, indices)))

    lookup = {(r['study_network'], r['information_setting'], r['window'], r['aggregation_level'], r['role'], r['metric']): r for r in summaries}

    reference_checks = []

    for ref in readcsv(ctx.output / 'planned/data/section_6/class_earnings.csv'):
        for old, new in [('points_mean', 'earnings_24'), ('deal_rate', 'participation'), ('share_mean', 'share_agent_first')]:
            r = lookup[ref['network_id'], ref['knowledge'], 'primary', 'node_class', ref['node_class'], new]
            assert abs(float(ref[old]) - r['estimate']) < 1e-10
            reference_checks.append(dict(network=ref['network_id'], setting=ref['knowledge'], role=ref['node_class'], metric=new, difference=r['estimate'] - float(ref[old])))

    for filename, rows in [('llm_matched_outcomes.csv', individual), ('llm_round_metrics.csv', roundrows), ('llm_deal_ledger.csv', ledger), ('llm_episode_inventory.csv', episodes), ('llm_episode_metrics.csv', metrics), ('llm_summary_estimates.csv', summaries), ('llm_event_order_diagnostic.csv', events), ('llm_source_validation.csv', audit), ('llm_reference_checks.csv', reference_checks)]:
        save(out, filename, rows)

    (out / 'llm_validation.json').write_text(json.dumps(dict(status='passed', episodes=160, study_configs=['minimum_study', 'own_links_arm'], rounds_checked=3840, analyzed_rounds=1920, maximum_matching_rounds=1919, node_rounds=7200, independent_primary_reference_point_checks=len(reference_checks), raw_source_hashes_match_retained_study_manifest=True, prior_offline_replay_receipt_covers_all_inputs=True, full_engine_replay_repeated_in_phase5=False, invalid_requested_turns=sum((r['invalid_requested_turns'] for r in episodes)), pilot_records_used=False, new_model_calls=False, bootstrap_seed=20261216, bootstrap_draws=2000, intervals_recomputed_for_this_appendix=True, main_paper_intervals_modified=False), indent=2) + '\n')

    print('LLM outcomes complete:', len(episodes), 'episodes;', len(summaries), 'summary rows;', len(reference_checks), 'frozen point checks')

def assemble(ctx):

    import csv,hashlib,json,random,statistics
    import collections as co
    from pathlib import Path
    out=ctx.folder('human/comparisons')
    definitions=json.loads((ctx.root/'data/human/comparisons.json').read_text())
    def readcsv(path):
        with path.open(newline='') as f:
            return list(csv.DictReader(f))

    def save(out, name, rows):
        keys = list(dict.fromkeys((k for r in rows for k in r)))
        with (out / name).open('w', newline='') as f:
            w = csv.DictWriter(f, fieldnames=keys)
            w.writeheader()
            for r in rows:
                w.writerow({k: json.dumps(v, sort_keys=True, ensure_ascii=False) if isinstance(v, (list, dict)) else v for k, v in r.items()})

    def number(x):
        return None if x in ('', None) else float(x)

    def mean(xs):
        a = [x for x in xs if x is not None]
        return statistics.mean(a) if a else None

    def sha(p):
        return hashlib.sha256(p.read_bytes()).hexdigest()

    def draw_indices(network, setting):
        key = f'llm:{network}:{setting}'
        seed = int.from_bytes(hashlib.sha256(f'20261216|{key}'.encode()).digest()[:8], 'big')
        rng = random.Random(seed)
        return [[rng.randrange(10) for _ in range(10)] for _ in range(2000)]

    def percentile(xs, q):
        xs = sorted(xs)
        p = (len(xs) - 1) * q
        i = int(p)
        return xs[i] + (xs[min(i + 1, len(xs) - 1)] - xs[i]) * (p - i)

    def summarize_llm(rows, draws):
        """Resample whole episodes; pooled ratios retain episode numerators/counts."""
        rows = sorted(rows, key=lambda r: int(r['episode_index']))
        assert [int(r['episode_index']) for r in rows] == list(range(10))
        pooled = rows[0]['aggregation'] == 'pooled_ratio'
        nums = [number(r['numerator']) or 0 for r in rows]
        den = [number(r['denominator']) or 0 for r in rows]

        def estimate(indices):
            d = sum((den[i] for i in indices))
            return sum((nums[i] for i in indices)) / d if d else None
        point = estimate(range(10))
        boot = [estimate(d) for d in draws]
        valid = [x for x in boot if x is not None]
        result = dict(estimate=point, ci_lower=None, ci_upper=None, candidate_episodes=10, contributing_episodes=sum((d > 0 for d in den)), bootstrap_draws=2000, undefined_draws=2000 - len(valid), aggregation='pooled_ratio' if pooled else 'episode_equal', episode_values={str(r['episode_index']): number(r['estimate']) for r in rows}, numerator_total=sum(nums), denominator_total=sum(den), qualifying_deals=sum((number(r.get('qualifying_deals')) or 0 for r in rows)), uncertainty='Descriptive 95% whole-episode percentile interval; shared physical-cluster draws')
        if point is not None and len(valid) >= 1900:
            result.update(ci_lower=percentile(valid, 0.025), ci_upper=percentile(valid, 0.975))
        else:
            result['uncertainty'] += '; interval withheld (undefined point or >5% undefined draws)'
        return result
    specs = definitions['comparisons']

    published = {r['estimate_id']: r for r in readcsv(ctx.root / 'data/human/published_estimates.csv')}

    human = readcsv(ctx.output / 'human/reconstruction/human_position_summaries.csv')

    hruns = readcsv(ctx.output / 'human/reconstruction/human_run_summaries.csv')

    llm = readcsv(out / 'llm_summary_estimates.csv')

    li = {(r['study_network'], r['information_setting'], r['window'], r['aggregation_level'], r['role'], r['metric']): r for r in llm}

    individual = readcsv(out / 'llm_matched_outcomes.csv')

    cell_coverage = []

    ci = {}

    for window, end in [('primary', 24), ('no_last', 23)]:
        gg = co.defaultdict(list)
        for r in individual:
            if int(r['round']) > end:
                continue
            for level, role in [('position', r['canonical_position']), ('node_class', r['node_class'])]:
                gg[r['study_network'], r['information_setting'], level, role].append(r)
        for (net, setting, level, role), rs in sorted(gg.items()):
            cells = co.defaultdict(int)
            for r in rs:
                cells[r['episode_index'], r['canonical_position']] += int(r['deal'])
            z = dict(study_network=net, information_setting=setting, window=window, aggregation_level=level, role=role, possible_node_episode_cells=len(cells), defined_conditional_node_episode_cells=sum((v > 0 for v in cells.values())), possible_individual_rounds=len(rs), completed_individual_deals=sum((int(r['deal']) for r in rs)), episodes_with_defined_share=len({ep for (ep, node), v in cells.items() if v > 0}))
            cell_coverage.append(z)
            ci[net, setting, window, level, role] = z

    save(out, 'llm_conditional_coverage.csv', cell_coverage)

    protocols = {r['protocol_id']: r for r in definitions['protocols']}

    foci = {'line3': ('B', 24), 'line4': ('B|C', 16), 'line5': ('B|D', 24), 'star3': ('H', 24), 'stem': ('B', 18)}

    derived = []

    rg = co.defaultdict(dict)

    for r in hruns:
        if r['source_id'] == 'SC_DATA' and r['aggregation_level'] == 'node_class' and (r['metric'] == 'earnings_24'):
            rg[r['cohort_id'], r['run_id'], r['window']][r['role']] = r

    for (cohort, run, window), roles in sorted(rg.items()):
        sample = next(iter(roles.values()))
        net = sample['study_network']
        candidates = []
        if net in foci:
            fc, b = foci[net]
            v = number(roles[fc]['estimate'])
            candidates.append(('power_use_index', fc, (v - 12) / (b - 12) if v is not None else None))
        if net == 'line5':
            for metric, role, a, b in [('p5_endpoint_minus_centre', 'A|E versus C', 'A|E', 'C'), ('p5_offcentre_minus_endpoint', 'B|D versus A|E', 'B|D', 'A|E')]:
                x, y = (number(roles[a]['estimate']), number(roles[b]['estimate']))
                candidates.append((metric, role, x - y if x is not None and y is not None else None))
        for metric, role, v in candidates:
            derived.append(dict(source_id='SC_DATA', cohort_id=cohort, run_id=run, study_network=net, window=window, aggregation_level='contrast' if metric.startswith('p5_') else 'node_class', role=role, metric=metric, estimate=v, run_eligible=sample['run_eligible'], hold_reason=sample['hold_reason'], qualification='Same complete-run class vector; documented default 24-point pool; no new human CI'))

    dg = co.defaultdict(list)

    for r in derived:
        dg[r['cohort_id'], r['window'], r['aggregation_level'], r['role'], r['metric']].append(r)

    ds = []

    for (cohort, window, level, role, metric), rs in sorted(dg.items()):
        vals = {r['run_id']: r['estimate'] for r in rs}
        ds.append(dict(source_id='SC_DATA', cohort_id=cohort, study_network=rs[0]['study_network'], window=window, aggregation_level=level, role=role, metric=metric, estimate=mean(vals.values()), candidate_runs=len(rs), eligible_runs=sum((r['run_eligible'] == 'True' for r in rs)), contributing_runs=sum((v is not None for v in vals.values())), held_runs=sum((r['run_eligible'] == 'False' for r in rs)), subset_qualification='validated complete-run subset' if any((r['run_eligible'] == 'False' for r in rs)) else 'all prespecified runs', ci_lower=None, ci_upper=None, run_values=vals, uncertainty='No new human interval: cross-run participant reuse unresolved'))

    save(out, 'human_derived_run_metrics.csv', derived)

    save(out, 'human_derived_summaries.csv', ds)

    human += ds

    hm = {'earnings_24': 'earnings_24', 'participation': 'participation', 'share_agent_first': 'conditional_received_share', 'network_participation': 'network_participation', 'matching_fraction': 'matching_fraction', 'maximum_matching_frequency': 'maximum_matching_frequency', 'total_points_24': 'total_native_payment', 'power_use_index': 'power_use_index', 'p5_endpoint_minus_centre': 'p5_endpoint_minus_centre', 'p5_offcentre_minus_endpoint': 'p5_offcentre_minus_endpoint', 'native_payment': 'native_payment', 'earnings_incremental_24': 'earnings_24', 'earnings_gross_initial_24': 'gross_initial_24', 'share_incremental_agent_first': 'conditional_received_share', 'share_gross_agent_first': 'conditional_gross_share', 'incremental_surplus_efficiency': 'incremental_efficiency', 'matching_loss': 'matching_loss', 'delay_loss': 'delay_loss'}

    lm = {**{m: m for m in ('earnings_24', 'participation', 'share_agent_first', 'network_participation', 'matching_fraction', 'maximum_matching_frequency', 'total_points_24', 'power_use_index', 'p5_endpoint_minus_centre', 'p5_offcentre_minus_endpoint', 'matching_loss', 'delay_loss')}, 'earnings_incremental_24': 'earnings_24', 'share_incremental_agent_first': 'share_agent_first', 'share_gross_agent_first': 'share_agent_first', 'incremental_surplus_efficiency': 'incremental_surplus_efficiency'}

    comparisons = []

    coverage = []

    def base(s):
        return {k: s[k] for k in ['comparison_id', 'source_id', 'cohort_id', 'study_network', 'metric_id', 'planned_panel', 'status', 'mapping_id', 'human_primary_window', 'human_outcome_definition', 'human_weighting', 'transformation', 'eligibility_gate', 'notes']}

    def counterpart_rows(s, h, metric, role, level, kind):
        b = base(s)
        b.update(comparison_kind=kind, human_role=role, human_aggregation_level=level, human_window=h.get('window', s['human_primary_window']), human_estimate=h.get('estimate'), human_ci_lower=h.get('ci_lower'), human_ci_upper=h.get('ci_upper'), human_candidate_runs=h.get('candidate_runs'), human_contributing_runs=h.get('contributing_runs'), human_held_runs=h.get('held_runs'), human_subset_qualification=h.get('subset_qualification'), human_uncertainty=h.get('uncertainty'), human_run_values=h.get('run_values'), human_sample_unit='laboratory session' if s['source_id'] == 'CCF_DATA' else 'archive run', human_source_table=h.get('source_table'), human_source_cell=h.get('source_cell'), human_source_location=h.get('source_location'), human_source_url=h.get('primary_source_url'), human_reported_dispersion=h.get('dispersion'), human_dispersion_type=h.get('dispersion_type'), human_reported_n=h.get('reported_n'), human_reported_n_unit=h.get('reported_n_unit'), human_group_count=h.get('participant_group_count'), human_transaction_count=h.get('transaction_count'), numeric_human_LLM_difference=None)
        if s['source_id'] == 'SC_DATA':
            b['protocol_qualification'] = 'Documented default 24-point pool; human live negotiation/information differs; masked star is not the LLM own-links treatment; archive publications may reuse participants/data'
        elif s['source_id'] == 'CCF_DATA':
            b['protocol_qualification'] = 'Shrinking pies and 200-peseta disagreement; pre-link component in a seven-person session; fixed seller/buyer stages differ from LLM randomized action order; transformations remain labeled'
            if level == 'position':
                b['protocol_qualification'] += '; mapped LLM position is a structural label, not a fixed seller/buyer role'
        else:
            b['human_sample_unit'] = s['human_denominator']
            b['protocol_qualification'] = s['human_weighting'] + '; ' + s['notes']
        if metric is None:
            b.update(llm_estimate=None, llm_counterpart_status='withheld_by_specification', llm_information_setting=None, llm_window=None)
            comparisons.append(b)
            return
        for setting, window in [('full_map', 'primary'), ('own_links', 'primary'), ('full_map', 'no_last'), ('own_links', 'no_last')]:
            l = li[s['study_network'], setting, window, level, role, metric]
            cv = ci.get((s['study_network'], setting, window, level, role), {})
            comparisons.append(dict(b, llm_information_setting=setting, llm_window='13–24' if window == 'primary' else '13–23', llm_metric=metric, llm_estimate=l['estimate'], llm_ci_lower=l['ci_lower'], llm_ci_upper=l['ci_upper'], llm_candidate_episodes=l['candidate_episodes'], llm_contributing_episodes=l['contributing_episodes'], llm_qualifying_focal_deals=l['qualifying_deals'], llm_undefined_bootstrap_draws=l['undefined_draws'], llm_estimator=l['aggregation'], llm_episode_values=l['episode_values'], llm_uncertainty=l['uncertainty'], llm_possible_node_episode_cells=cv.get('possible_node_episode_cells'), llm_defined_conditional_node_episode_cells=cv.get('defined_conditional_node_episode_cells'), llm_counterpart_status='defined' if l['estimate'] != '' else 'undefined_no_qualifying_observations', delay_qualification='LLM delay loss is zero by fixed-pie design; not an estimate of a human-versus-LLM timing effect' if metric == 'delay_loss' else ''))

    relation_roles = {'SW_STAR_BA': 'H_vs_leaves', 'SW_P4_BA': 'inner_vs_endpoint', 'SW_STEM_BA': 'B_vs_A', 'SW_STEM_BC': 'B_vs_CD', 'WE_P4_BA': 'inner_vs_endpoint', 'WE_STEM_BA': 'B_vs_A'}

    historical = {r['marker_id']: r for r in json.loads((ctx.root / 'data/human/historical_ranges.json').read_text())['rows']}

    for s in specs:
        n0 = len(comparisons)
        sid = s['source_id']
        metric = s['metric_id']
        if sid in ('SC_DATA', 'CCF_DATA') and metric != 'coverage_gap':
            hs = [h for h in human if h['cohort_id'] == s['cohort_id'] and h['metric'] == hm[metric] and (sid == 'CCF_DATA' or h['aggregation_level'] != 'position')]
            if metric == 'power_use_index':
                hs = [h for h in hs if h['role'] == s['human_role_or_node_class']]
            assert hs, s['comparison_id']
            for h in hs:
                mm = lm.get(metric)
                if s['llm_counterpart'] == 'none':
                    mm = None
                counterpart_rows(s, h, mm, h['role'], h['aggregation_level'], 'fixed_pie_descriptive' if sid == 'SC_DATA' else 'transformed_protocol_qualified')
        elif s['status'] in ('secondary_descriptive_published_estimate', 'secondary_descriptive_comparison'):
            q = published[s['source_estimate_ids']]
            h = dict(q, estimate=q['value'], dispersion=q['uncertainty'], dispersion_type=q['uncertainty_type'], uncertainty='Original published ' + q['uncertainty_type'] + '; not a new CI', subset_qualification='Original source estimator; no pooling with reconstructed archive estimates')
            if sid == 'TLY2011':
                counterpart_rows(s, h, 'network_participation', 'all', 'network', 'published_network_participation')
            else:
                mm = 'deal_allocation_pooled' if sid == 'SW1993' else 'deal_allocation_run_equal'
                counterpart_rows(s, h, mm, relation_roles[q['estimate_id']], 'relation', 'published_partner_conditional')
        elif s['status'] == 'secondary_analogous_event_diagnostic':
            for row in llm:
                if row['study_network'] != s['study_network'] or row['aggregation_level'] != 'event':
                    continue
                comparisons.append(dict(base(s), comparison_kind='LLM_event_diagnostic_only', human_estimate=None, human_role=s['human_role_or_node_class'], llm_role=row['role'], llm_metric=row['metric'], llm_information_setting=row['information_setting'], llm_window='13–24' if row['window'] == 'primary' else '13–23', llm_estimate=row['estimate'], llm_ci_lower=row['ci_lower'], llm_ci_upper=row['ci_upper'], llm_contributing_episodes=row['contributing_episodes'], llm_qualifying_focal_deals=row['qualifying_deals'], llm_undefined_bootstrap_draws=row['undefined_draws'], numeric_human_LLM_difference=None, protocol_qualification='Logical event order and visible-updated-neighbour sensitivity; not the human five-second rule; human published rows retained separately'))
        else:
            q = published.get(s['source_estimate_ids'], {})
            hist = historical.get(s['comparison_id'], {})
            comparisons.append(dict(base(s), comparison_kind='source_only_or_coverage_gap', human_estimate=q.get('value'), human_native_text=hist.get('value'), human_role=s['human_role_or_node_class'], human_source_table=q.get('source_table'), human_source_cell=q.get('source_cell'), human_source_location=q.get('source_location'), human_source_url=q.get('primary_source_url'), human_source_measure=q.get('measure', hist.get('unit')), human_reported_dispersion=q.get('uncertainty'), human_dispersion_type=q.get('uncertainty_type'), human_reported_n=q.get('reported_n'), human_reported_n_unit=q.get('reported_n_unit'), llm_estimate=None, llm_counterpart_status='withheld_by_specification', numeric_human_LLM_difference=None, protocol_qualification=s['eligibility_gate'] + '; ' + q.get('notes', '') + '; ' + hist.get('interpretation', '')))
        assert len(comparisons) > n0, s['comparison_id']
        coverage.append(dict(comparison_id=s['comparison_id'], specification_status=s['status'], assembled_rows=len(comparisons) - n0, source_id=sid, metric_id=metric))

    save(out, 'comparison_estimates.csv', comparisons)

    save(out, 'comparison_coverage.csv', coverage)

    five = []

    for cohort in ('SC_P5_LEGACY', 'SC_P5_BONA'):
        for window in ('primary', 'exclude_first'):
            for r in human:
                if r['cohort_id'] == cohort and r['window'] == window and (r['aggregation_level'] in ('node_class', 'contrast')) and (r['metric'] in ('earnings_24', 'participation', 'conditional_received_share', 'p5_endpoint_minus_centre', 'p5_offcentre_minus_endpoint')):
                    five.append(dict(agent_source='human', cohort_id=cohort, information_setting='archive source protocol', window=window, role=r['role'], metric=r['metric'], estimate=r['estimate'], candidate_runs=r['candidate_runs'], contributing_runs=r['contributing_runs'], held_runs=r['held_runs'], ci_lower=None, ci_upper=None, run_values=r['run_values']))

    for r in llm:
        if r['study_network'] == 'line5' and r['aggregation_level'] in ('node_class', 'contrast') and (r['metric'] in ('earnings_24', 'participation', 'share_agent_first', 'p5_endpoint_minus_centre', 'p5_offcentre_minus_endpoint')):
            five.append(dict(agent_source='LLM', cohort_id='sprint_line5', information_setting=r['information_setting'], window='13–24' if r['window'] == 'primary' else '13–23', role=r['role'], metric=r['metric'], estimate=r['estimate'], candidate_runs=10, contributing_runs=r['contributing_episodes'], held_runs=0, ci_lower=r['ci_lower'], ci_upper=r['ci_upper'], run_values=r['episode_values']))

    save(out, 'five_node_findings.csv', five)

    result = dict(status='passed', specified_comparisons=len(specs), covered_specification_ids=len(coverage), assembled_rows=len(comparisons), human_derived_run_rows=len(derived), human_LLM_null_hypothesis_tests=0, numeric_cross_protocol_differences=0, source_only_entries_have_no_LLM_value=True, original_human_uncertainty_labels_preserved=True, source_reconstruction_holds_preserved=True)

    (out / 'comparison_validation.json').write_text(json.dumps(result, indent=2) + '\n')

    print('Assembled', len(comparisons), 'rows for all', len(specs), 'specifications')

def run(ctx):
    reconstruct(ctx)
    llm_counterparts(ctx)
    assemble(ctx)
