"""Reconstruct Appendix H's selected actions and exact private notes from episodes."""
from collections import defaultdict
import hashlib
import json

from .core import canonical, require
from .records import ReconstructionStore


def run(ctx):
    stage_out = ctx.folder('cases')
    STORE = ReconstructionStore(ctx.output / 'records')
    save, textwrite, csvwrite = ctx.save, ctx.text, ctx.csv
    lock = {'selected_cases': ctx.config['cases']}

    summary = []
    for case, sel in lock['selected_cases'].items():
        ep = sel['analysis_episode_id']
        round_ = sel['round']
        n = sel['network_id']
        s = sel['information_setting']
        args = dict(network_id=n, information_setting=s, analysis_episode_id=ep)
        epmeta = next(STORE.iter_table('episodes', **args))
        names = epmeta['header']['names']
        tables = {}
        for t in ['phase_orders', 'scheduled_slots', 'decisions', 'researcher_states', 'decision_options', 'offers', 'offer_status_events', 'offer_response_opportunities', 'deals', 'round_matchings', 'node_rounds', 'note_occurrences']:
            tables[t] = [r for r in STORE.iter_table(t, **args) if r.get('round') == round_]
        turnids = {r['turn_id'] for r in tables['decisions']}
        offerids = {r['offer_uid'] for r in tables['offers']}
        for t in ['decision_options', 'offer_status_events', 'offer_response_opportunities']:
            tables[t] = [r for r in STORE.iter_table(t, **args) if r.get('round') == round_ or r.get('turn_id') in turnids or r.get('offer_uid') in offerids]
        obs = {r['turn_id']: r for r in STORE.iter_observations(**args, expand_history=True) if r['round'] == round_}
        decisions = {r['turn_id']: r for r in tables['decisions']}
        states = {r['state_id']: r for r in tables['researcher_states']}
        notes = {r['turn_id']: r for r in tables['note_occurrences']}
        options = defaultdict(list)
        for r in tables['decision_options']:
            options[r['turn_id']].append(r)
        slots = []
        display = []
        for sl in sorted(tables['scheduled_slots'], key=lambda r: (r['phase'], r['slot'])):
            d = decisions.get(sl['turn_id'])
            note = notes.get(sl['turn_id'])
            rec = {'scheduled_slot': sl, 'before_state': states[sl['before_state_id']], 'after_state': states[sl['after_state_id']], 'decision': d, 'objective_options': options.get(sl['turn_id'], []), 'delivered_observation': obs.get(sl['turn_id']), 'note_occurrence': note}
            slots.append(rec)
            incoming = [f"{x['other_node']} pays actor {x['actor_points']}" for x in options.get(sl['turn_id'], []) if x['type'] == 'live_incoming']
            legal = [x['other_node'] for x in options.get(sl['turn_id'], []) if x['type'] == 'legal_recipient']
            offer = next((o for o in tables['offers'] if d and o['offer_uid'] == d['created_offer_uid']), None)
            deal = next((o for o in tables['deals'] if d and o['accepted_turn_id'] == d['turn_id']), None)
            action = sl['disposition'] if not d or not d['requested_decision'] else f"{d['applied']}" + (f" to {d['requested']['to']}" if d['applied'] in ['offer', 'accept'] else '')
            division = f"{offer['maker']} {offer['maker_points']}; {offer['recipient']} {offer['recipient_points']}" if offer else f"{deal['maker']} {deal['maker_points']}; {deal['recipient']} {deal['recipient_points']}" if deal else ''
            display.append({'case_id': case, 'phase': sl['phase'], 'slot': sl['slot'], 'node': sl['node'], 'display_name': names[sl['node']], 'disposition': sl['disposition'], 'action': action, 'division_points': division, 'legal_recipients': '; '.join(legal), 'incoming_actor_payoffs': '; '.join(incoming), 'raw_note': d['raw_note'] if d else None, 'turn_id': sl['turn_id'], 'source_event_id': sl['source_event_id'], 'before_state_id': sl['before_state_id']})
        needed = {r['source_event_id'] for rr in tables.values() for r in rr if r.get('source_event_id')}
        needed |= {r['metadata_source_event_id'] for r in tables['decisions'] if r.get('metadata_source_event_id')}
        needed |= {r['effective_source_event_id'] for r in tables['researcher_states']}
        for r in tables['offers']:
            needed.add(r['terminal_source_event_id'])
        sources = [r for r in STORE.iter_table('source_events', **args) if r['source_event_id'] in needed or r['payload'].get('round') == round_]
        source_by_id = {r['source_event_id']: r['payload'] for r in sources}
        for row in slots:
            decision = row['decision']
            if decision is not None and decision['requested_decision']:
                original = source_by_id[decision['source_event_id']]
                require(decision['requested'] == original['requested'], 'Case action equals its saved source event')
                require(decision['raw_note'] == original['requested']['note'] == row['note_occurrence']['raw_note'],
                        'Case quotation equals its saved source note')
        cumulative = {node: sum((r['points'] for r in STORE.iter_table('node_rounds', **args) if r['node'] == node and r['round'] <= round_)) for node in names}
        trace = {'case_id': case, 'selection': sel, 'selection_lock_sha256': hashlib.sha256(canonical(lock)).hexdigest(), 'original_names': names, 'original_source': {k: epmeta[k] for k in ['source_path', 'source_sha256', 'original_path', 'source_episode_id']}, 'phase_orders': tables['phase_orders'], 'slots': slots, 'round_tables': {k: v for k, v in tables.items() if k not in ['phase_orders', 'scheduled_slots', 'decisions', 'researcher_states', 'decision_options', 'note_occurrences']}, 'raw_source_events': sources, 'round_outcomes': tables['node_rounds'], 'cumulative_points_through_round': cumulative, 'private_notes_are_exchanged_messages': False, 'abridgment': 'No scheduled slot or requested action omitted; exact archived prompts include complete permitted history.'}
        save(stage_out / 'cases' / f'{case}_trace.json', trace)
        csvwrite(stage_out / 'cases' / f'{case}_all_slots.csv', display)
        lines = [f'# {case}: complete selected-round display', '', f"Network: {n}; information setting: {s}; episode {sel['episode_index']:03}; round {round_}.", '', f'Original names: {json.dumps(names, ensure_ascii=False)}', '', 'All 15 scheduled slots are retained. Skipped slots are not fabricated actions. Divisions name each node and its points. Private notes are exact co-generated output, not exchanged dialogue. Full observations, history, options and source lines are in the JSON trace.', '']
        for order in tables['phase_orders']:
            lines.append(f"Phase {order['phase']} order: " + ', '.join(order['order']) + '.')
        lines += ['', '| Phase.slot | Actor (original name) | Action / disposition | Division | Live incoming terms to actor | Exact private note |', '|---|---|---|---|---|---|']
        for r in display:
            note = (r['raw_note'] or '').replace('|', '\\|').replace('\n', '<br>')
            lines.append(f"| {r['phase']}.{r['slot']} | {r['node']} ({r['display_name']}) | {r['action']} | {r['division_points']} | {r['incoming_actor_payoffs']} | {note} |")
        lines += ['', 'Round earnings: ' + ', '.join((f"{r['node']} {r['points']}" for r in tables['node_rounds'])) + '.', 'Cumulative points through round: ' + ', '.join((f'{a} {b}' for a, b in cumulative.items())) + '.']
        textwrite(stage_out / 'cases' / f'{case}_display.md', '\n'.join(lines) + '\n')
        summary.append({'case_id': case, 'slots': len(slots), 'requested': sum((r['disposition'] == 'requested' for r in display)), 'automatic': sum((r['disposition'] == 'automatic_pass' for r in display)), 'skipped': sum((r['disposition'].startswith('skipped') for r in display)), 'deals': len(tables['deals']), 'offers': len(tables['offers']), 'notes': len(notes), 'full_trace': str(stage_out / 'cases' / f'{case}_trace.json')})
    save(stage_out / 'trace_inventory.json', {'cases': summary, 'selection_lock_sha256': hashlib.sha256(canonical(lock)).hexdigest(), 'complete_rounds': True})
    print(summary)
