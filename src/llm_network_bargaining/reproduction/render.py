'Build figure inputs exclusively from freshly computed scientific outputs.'

from collections import defaultdict

from copy import deepcopy

import json

from .core import load, readcsv, require, rows

def prepare_inputs(ctx, kinds=None):
    kinds = set(kinds or ['main', 'dynamics', 'offers', 'rule_based', 'human', 'exploratory'])
    layout = load(ctx.root / 'configs/paper/figure_layout.json')
    out = ctx.folder('render_inputs')

    def csv(path, records):
        converted = [{k: json.dumps(v, ensure_ascii=False) if isinstance(v, (dict, list)) else v for k, v in r.items()} for r in records]
        ctx.csv(out / path, converted)

    def scaled(value, scale):
        return None if value is None else value * scale
    dynamics = {r['estimate_id']: r for r in rows(ctx.output / 'dynamics/data/estimates.jsonl.gz')} if 'dynamics' in kinds else {}
    vectors = {r['estimate_id']: r for r in rows(ctx.output / 'dynamics/data/episode_vectors.jsonl.gz')} if 'dynamics' in kinds else {}
    offers = {r['estimate_id']: r for r in rows(ctx.output / 'offers/data/estimates.jsonl.gz')} if 'offers' in kinds else {}
    for kind, lookup in [('dynamics', dynamics), ('offers', offers)]:
        if kind not in kinds:
            continue
        series = []
        for definition in layout['series'][kind]:
            d = dict(definition)
            r = lookup[d['estimate_id']]
            scale = float(d['display_scale'])
            value = r['estimate']
            if d.get('episode_index', '') != '':
                value = vectors[d['estimate_id']]['values'][int(d['episode_index'])]
            individual = d.get('episode_index', '') != ''
            d.update(source_value=value, display_value=scaled(value, scale), ci_low=None if individual else scaled(r['ci_low'], scale), ci_high=None if individual else scaled(r['ci_high'], scale))
            for key in ['observed_episodes', 'observed_members', 'observed_events', 'undefined_draws', 'eligible_events', 'pooled_numerator', 'pooled_denominator']:
                if key in r:
                    d[key] = r[key]
            series.append(d)
        csv(kind + '/plotted_series.csv', series)
        csv(kind + '/estimates.csv', lookup.values())
    if 'rule_based' in kinds:
        rule_index = {}
        for directory in ['profiles', 'focus', 'robustness']:
            for path in sorted((ctx.output / 'rule_based' / directory).glob('*.jsonl')):
                for row in rows(path):
                    for key, value in row.items():
                        if key in ('summary_id', 'contrast_id', 'trajectory_id', 'pattern_id', 'ordering_id', 'profile_id', 'rmse_id') and isinstance(value, str):
                            rule_index.setdefault(value, row)
        rule_series = []
        for definition in layout['series']['rule_based']:
            d = dict(definition)
            r = rule_index[d['source_statistic_id']]
            scale = float(d['scale'])
            d.update({k: v for k, v in r.items() if k not in d})
            d.update(point_estimate=r['point_estimate'], ci_lower=r.get('ci_lower'), ci_upper=r.get('ci_upper'), display_point=scaled(r['point_estimate'], scale), display_lower=scaled(r.get('ci_lower'), scale), display_upper=scaled(r.get('ci_upper'), scale))
            if d['uncertainty_kind']=='episode_class_target_IQR':
                d['display_lower']=scaled(r['q25'],scale)
                d['display_upper']=scaled(r['q75'],scale)
            rule_series.append(d)
        csv('rule_based/plotted_series.csv', rule_series)
    if 'offers' in kinds:
        star_terms = []
        for definition in layout['star_terms']:
            d = dict(definition)
            share = offers[d.pop('share_id')]
            points = offers[d.pop('points_id')]
            d.update(count=share['pooled_numerator'], share_pct=scaled(share['estimate'], 100), share_ci_pct=[scaled(share[k], 100) for k in ['ci_low', 'ci_high']], mean_hub_points=points['estimate'], hub_point_episodes=points['observed_episodes'], share_episodes=share['observed_episodes'], source_share=share, source_hub_points=points)
            star_terms.append(d)
        ctx.save(out / 'star_terms.json', star_terms)
    if 'human' in kinds:
        human = []
        cache = {}
        human_folder = ctx.output / 'human/reconstruction'
        comparisons = ctx.output / 'human/comparisons'
        for definition in layout['human']:
            d = dict(definition)
            name = d['source_file']
            if name not in cache:
                source = (human_folder if name.startswith('human_') else comparisons) / name
                cache[name] = readcsv(source)
            selector = json.loads(d['source_selector'])
            selected = [r for r in cache[name] if all((r.get(k) == v for k, v in selector.items()))]
            require(len(selected) == 1, 'Unique human figure selector: ' + str(selector))
            r = selected[0]
            scale = float(d['scale_factor'])

            def number(key):
                return None if r.get(key, '') == '' else float(r[key]) * scale
            raw = json.loads(r.get('run_values', r.get('episode_values', '{}')))
            raw = {k: v * scale for k, v in raw.items() if v is not None}
            d.update(estimate=number('estimate'), ci_lower=number('ci_lower') if d.pop('show_interval') else None, ci_upper=number('ci_upper') if definition['show_interval'] else None, n_complete=r.get('contributing_runs', r.get('contributing_episodes')), n_candidate=r.get('candidate_runs', r.get('candidate_episodes')), raw_values=json.dumps(raw, sort_keys=True))
            human.append(d)
        ctx.save(out / 'human.json', human)
    if 'main' in kinds:
        classes = readcsv(ctx.output / 'planned/data/section_6/class_earnings.csv')
        full = {(r['network_id'], r['node_class']): r for r in classes if r['knowledge'] == 'full_map'}
        atlas = deepcopy(layout['atlas'])
        for panel in atlas['panels']:
            for cls in panel['node_classes']:
                cls['display_mean'] = f"{float(full[panel['network_id'], cls['id']]['points_mean']):.2f}"
        ctx.save(out / 'atlas.json', atlas)
        csv('atlas_earnings.csv', [r for r in classes if r['knowledge'] == 'full_map'])
        benchmark = []
        for definition in layout['benchmark_plot']:
            d = dict(definition)
            r = full[d['network_id'], d['node_class']]
            d['value'] = float(r['points_mean' if d['series'] == 'observed' else d['series']])
            benchmark.append(d)
        csv('figure_2_data.csv', benchmark)
        ctx.save(out / 'markers.json', layout['markers'])
    if 'exploratory' in kinds:
        for name, folder in [('contrasts', 'grid'), ('network_contributions', 'grid'), ('ordering', 'ordering'), ('focal_indices', 'diagnostics')]:
            csv('exploratory/' + name + '.csv', readcsv(ctx.output / 'exploratory' / folder / 'results' / (name + '.csv')))
        ctx.save(out / 'atlas_annotation_records.json', load(ctx.output / 'exploratory/distinctness/atlas_annotation_records.json'))
        csv('atlas_class_values.csv', readcsv(ctx.output / 'exploratory/distinctness/results/atlas_class_values.csv'))
    if 'offers' in kinds:
        categories = ctx.config['decision']['C_exclusion_partition']['categories_in_priority_order']
        counts = []
        for category in categories:
            counts.append([next((r['pooled_numerator'] for r in offers.values() if r['family'] == 'C_exclusion' and r['metric'] == 'partition_fraction' and (r['time_id'] == 'primary') and (r['information_setting'] == setting) and (r['category'] == category))) for setting in ['full_map', 'own_links']])
        counts.append([sum((r[j] for r in counts)) for j in range(2)])
        ctx.text(out / 'offers/C_exclusion.tex', '\n'.join(('category & ' + str(a) + ' & ' + str(b) + ' \\\\' for a, b in counts)) + '\n')
    return out

def render_tables(ctx, only=None):

    def read_csv_available(path):
        return readcsv(path) if path.exists() else []

    def rows_available(path):
        return rows(path) if path.exists() else []
    'Generate all retained tables from fresh estimates or declared definitions.'
    import re
    from .data import POLICIES
    layout = load(ctx.root / 'configs/paper/figure_layout.json')
    tables = {key: [list(row) for row in value] for key, value in layout['declared_table_text'].items()}
    planned = ctx.output / 'planned/data'
    classes = read_csv_available(planned / 'section_6/class_earnings.csv')
    rmse = read_csv_available(planned / 'section_6/h2_overall_both_windows.csv')
    h1 = read_csv_available(planned / 'section_6/h1_networks.csv')
    tests = read_csv_available(planned / 'section_6/hypothesis_summary.csv')
    effects = read_csv_available(planned / 'section_6/effect_intervals.csv')
    dynamic = list(rows_available(ctx.output / 'dynamics/data/estimates.jsonl.gz'))
    offers = list(rows_available(ctx.output / 'offers/data/estimates.jsonl.gz'))
    rb = list(rows_available(ctx.output / 'rule_based/robustness/summary_estimates.jsonl'))
    fit = list(rows_available(ctx.output / 'rule_based/robustness/rmse_estimates.jsonl'))
    human = read_csv_available(ctx.output / 'human/comparisons/comparison_estimates.csv')
    published = read_csv_available(ctx.root / 'data/human/published_estimates.csv')

    def pick(records, **selector):
        selected = [r for r in records if all((str(r.get(k, '')) == str(v) for k, v in selector.items()))]
        require(len(selected) == 1, 'Unique table selector: ' + str(selector))
        return selected[0]

    def f(value, d=2, scale=1):
        return 'Undefined' if value in ('', None) else f'{float(value) * scale:.{d}f}'

    def interval(row, point='estimate', low='ci_low', high='ci_high', d=2, scale=1):
        value = f(row[point], d, scale)
        if row.get(low) in ('', None):
            return value + ' [withheld]' if value != 'Undefined' else value
        return value + ' [' + f(row[low], d, scale) + ', ' + f(row[high], d, scale) + ']'

    def hyp_interval(window, measure, scale):
        return interval(pick(effects, window=window, measure='H5_difference' if measure == 'H5' else measure), d=3, scale=scale)
    names = {'pair': 'Pair', 'line3': 'Three-node line', 'line4': 'Four-node line', 'line5': 'Five-node line', 'star3': 'Three-leaf star', 'star4': 'Four-leaf star', 'stem': 'Stem', 'triangle': 'Triangle'}
    knowledge = {'full_map': 'Full map', 'own_links': 'Own links'}
    benchmarks = {'myerson': 'Myerson', 'balanced': 'Balanced outcome', 'equal_split': 'Equal split', 'position_value': 'Position value'}
    tables = {k: v for k, v in tables.items() if only is None or k == only}
    premises = load(ctx.root / 'configs/paper/teaching_examples.json') if (ctx.root / 'configs/paper/teaching_examples.json').exists() else []
    worked = load(ctx.output / 'theory/worked_examples.json') if (ctx.output / 'theory/worked_examples.json').exists() else {}
    theoretical = load(ctx.output / 'theory/allocations.json') if (ctx.output / 'theory/allocations.json').exists() else []
    contrasts = read_csv_available(ctx.output / 'exploratory/grid/results/contrasts.csv')
    if only is None or only in ['tab:rmse']:
        tables['tab:rmse'] = [['Benchmark', 'RMSE', '95% interval']]
        for benchmark in ['myerson', 'balanced', 'equal_split', 'position_value']:
            r = pick(rmse, window='second_half', knowledge='full_map', predictor=benchmark)
            tables['tab:rmse'].append([benchmarks[benchmark], f(r['rmse'], 3), f(r['ci_low'], 3) + '--' + f(r['ci_high'], 3)])
        pass
    if only is None or only in ['tab:reader-four-round']:
        tables['tab:reader-four-round'] = [['Round', 'Deal', 'A', 'B', 'C']]
        for i, (a, b, pa, pb) in enumerate(premises['four_round_example'], 1):
            tables['tab:reader-four-round'].append([str(i), a + '--' + b, *[str(pa if n == a else pb if n == b else 0) for n in ['A', 'B', 'C']]])
        pass
    if only is None or only in ['tab:reader-link-contributions']:
        tables['tab:reader-link-contributions'] = [['Link order', 'A--B contribution', 'B--C contribution']] + [[' then '.join(r['order']), str(r['contributions']['A-B']), str(r['contributions']['B-C'])] for r in worked['link_order_contributions']]
    if only is None or only in ['tab:pc-bootstrap-example']:
        tables['tab:pc-bootstrap-example'] = [['Episode', 'Endpoint-class mean', 'Centre mean']] + [[str(i + 1), str(a), str(b)] for i, (a, b) in enumerate(zip(premises['bootstrap_episode_end_class'], premises['bootstrap_episode_centre']))]
    if only is None or only in ['tab:pc-class-earnings']:
        tables['tab:pc-class-earnings'] = [['Network', 'Node class', 'Full-map mean [95% interval]', 'Own-links mean [95% interval]']]
        for definition in ctx.config['decision_map']['node_classes']:
            net, cl = (definition['network_id'], definition['class_id'])
            tables['tab:pc-class-earnings'].append([names[net], cl.replace('|', ', '), *[interval(pick(classes, network_id=net, node_class=cl, knowledge=k), point='points_mean', low='points_mean_ci_low', high='points_mean_ci_high', d=3) for k in ['full_map', 'own_links']]])
    if only is None or only in ['tab:pc-h1-constituents']:
        tables['tab:pc-h1-constituents'] = [['Network', 'Node class', '13--24 share (%) [95% interval]', '13--23 share (%) [95% interval]']]
        for net, cl in [('line3', 'B'), ('line5', 'B|D'), ('star3', 'H'), ('star4', 'H')]:
            tables['tab:pc-h1-constituents'].append([names[net], cl.replace('|', ', '), *[interval(pick(h1, network_id=net, window=w), point='mean', d=2, scale=100) for w in ['primary', 'no_last']]])
        pass
    if only is None or only in ['tab:pc-index-anchors']:
        tables['tab:pc-index-anchors'] = [['Network', 'Advantaged class', 'Balanced benchmark b']]
        for net, cl in [('line3', 'B'), ('line4', 'B|C'), ('line5', 'B|D'), ('star3', 'H'), ('star4', 'H'), ('stem', 'B')]:
            tables['tab:pc-index-anchors'].append([names[net], cl.replace('|', ', '), f(pick(theoretical, network_id=net, node_class=cl)['balanced'], 0)])
    if only is None or only in ['tab:pc-tests']:
        tables['tab:pc-tests'] = [['Test', '13--24 estimate [95% interval]', '13--23 estimate [95% interval]', 'n', 'Raw p-value', 'Main-family Holm p-value']]
        for test in ['H1', 'H3', 'H4', 'H5']:
            r = pick(tests, window='primary', test=test)
            cells = ['Four constituent shares: Table pc-h1-constituents'] * 2 if test == 'H1' else [hyp_interval(w, test, 100 if test == 'H3' else 1) for w in ['primary', 'no_last']]
            raw = 'approx ' + f(r['p_value'], 6) if r['method'] == 'monte_carlo' else f(r['p_value'], 9)
            adjusted = ('<0.0001' if float(r['p_adjusted']) < 0.0001 else f(r['p_adjusted'], 6)) if test == 'H5' else 'approx ' + f(r['p_adjusted'], 6) if r['method'] == 'monte_carlo' else f(r['p_adjusted'], 9)
            tables['tab:pc-tests'].append([test, *cells, str(r['n_episodes']), raw, adjusted])
    if only is None or only in ['tab:pc-benchmark-fit']:
        tables['tab:pc-benchmark-fit'] = [['Information', 'Benchmark', '13--24 RMSE [95% interval]', '13--23 RMSE [95% interval]']]
        for setting in ['full_map', 'own_links']:
            for benchmark in ['equal_split', 'myerson', 'position_value', 'balanced']:
                tables['tab:pc-benchmark-fit'].append([knowledge[setting], benchmarks[benchmark], *[interval(pick(rmse, knowledge=setting, predictor=benchmark, window=w), point='rmse', d=3) for w in ['second_half', 'second_half_no_last']]])
        pass
    if only is None or only in ['tab:eb:h3']:
        tables['tab:eb:h3'] = [['Weighting', 'Equal split minus Myerson', 'Position value minus Myerson', 'Balanced outcome minus Myerson']]
        for weighting, title in [('equal_class', 'Equal node-class weight'), ('equal_network', 'Equal network weight'), ('individual_agent', 'Individual-agent weight')]:
            tables['tab:eb:h3'].append([title, *[interval(pick(contrasts, configuration_id='full_map__primary__' + weighting + '__all', comparator=b), point='difference', d=3) for b in ['equal_split', 'position_value', 'balanced']]])
    if only is None or only in ['tab:dyn-star-windows']:
        tables['tab:dyn-star-windows'] = [['Star', 'Information', 'Rounds 1--12', 'Rounds 13--24', 'Later minus early']]
        for metric, scope, entity, title in [('earnings', 'class', 'H', 'Hub earnings'), ('leaf_made_retained_points', 'offer_category', 'all_leaves', 'Leaf-proposed retained points')]:
            tables['tab:dyn-star-windows'].append([title])
            for net in ['star3', 'star4']:
                for setting in ['full_map', 'own_links']:
                    selected = [r for r in dynamic if r['network_id'] == net and r['information_setting'] == setting and (r['metric'] == metric) and (r['entity'] == entity) and (r['scope'] == 'class' if metric == 'earnings' else r['family'] == 'star_terms')]
                    r = [pick(selected, time_id=w) for w in ['early', 'primary', 'later_minus_early']]
                    tables['tab:dyn-star-windows'].append([names[net], knowledge[setting], f(r[0]['estimate']), f(r[1]['estimate']), interval(r[2])])
    if only is None or only in ['tab:op-recipients']:
        tables['tab:op-recipients'] = [['B/D action question', 'Full-map counts', 'Full-map mean (%) [95% interval]', 'Own-links counts', 'Own-links mean (%) [95% interval]']]
        for metric, category, title in [('availability_given_proposal_eligible', 'both', 'Both partners available when an offer was possible'), ('action_fraction', 'offer', 'Made an offer when both partners were available'), ('target_given_offer', 'endpoint', 'Chose endpoint when offering with both partners available')]:
            cells = []
            for setting in ['full_map', 'own_links']:
                r = pick(offers, network_id='line5', scope='BD', entity='B/D', metric=metric, time_id='primary', phase='all', information_setting=setting, category=category, metric_id={'availability_given_proposal_eligible': 'O14', 'action_fraction': 'O15', 'target_given_offer': 'O16'}[metric])
                cells += [f(r['pooled_numerator'], 0) + ' of ' + f(r['pooled_denominator'], 0), interval(r, d=1, scale=100)]
            tables['tab:op-recipients'].append([title, *cells])
    if only is None or only in ['tab:op-dual-offers', 'tab:seq-']:
        tables['tab:op-dual-offers'] = [['Information', 'Payoff to B/D', 'All decisions', 'Endpoint accepted', 'C accepted', 'Endpoint among acceptances (%)']]
        for setting in ['full_map', 'own_links']:
            for stratum, title in [('endpoint_pays_more', 'Endpoint pays more'), ('C_pays_more', 'C pays more'), ('equal_recipient_payoff', 'Equal payoff')]:
                ss = [r for r in offers if r['network_id'] == 'line5' and r['information_setting'] == setting and (r['time_id'] == 'primary') and (r['scope'] == 'BD') and (r['entity'] == 'B/D') and (r['phase'] == 'all') and (r.get('stratum') == stratum)]
                endpoint = pick(ss, metric_id='O18', category='accept_endpoint')
                centre = pick(ss, metric_id='O18', category='accept_C')
                ratio = pick(ss, metric_id='O19', category='endpoint')
                tables['tab:op-dual-offers'].append([knowledge[setting], title, f(endpoint['pooled_denominator'], 0) + ' (n=' + str(endpoint['observed_episodes']) + ')', f(endpoint['pooled_numerator'], 0), f(centre['pooled_numerator'], 0), interval(ratio, d=1, scale=100) + ' (n=' + str(ratio['observed_episodes']) + ')'])
    if only is None or only in ['tab:seq-L1', 'tab:seq-L2', 'tab:seq-S1']:
        for case in ['S1', 'L1', 'L2']:
            slots = read_csv_available(ctx.output / 'cases/cases' / (case + '_all_slots.csv'))
            tables['tab:seq-' + case] = [['Phase.slot', 'Actor', 'Action / named points', 'Exact private note']] + [[r['phase'] + '.' + r['slot'], r['node'] + ' (' + r['display_name'] + ')', r['action'] + ('; ' + r['division_points'] if r['division_points'] else ''), r['raw_note']] for r in slots if r['disposition'] == 'requested']
    if only is None or only in ['tab:rb-completion']:
        tables['tab:rb-completion'] = [['Sample and network', 'Equal split', 'Zero intelligence', 'Adaptive aspiration', 'Original full-map LLM']]
        for sample in ['main', 'matched']:
            for net in ['line4', 'stem']:
                values = [interval(pick(rb, sample=sample, network_id=net, agent=p, information_setting='full_map', window='primary', aggregation_level='network', metric='maximum_matching_frequency'), point='point_estimate', low='ci_lower', high='ci_upper', d=1, scale=100) for p in POLICIES]
                llm = pick(rb, sample='llm_original', network_id=net, agent='llm', information_setting='full_map', window='primary', aggregation_level='network', metric='maximum_matching_frequency')
                tables['tab:rb-completion'].append([('Main sample: ' if sample == 'main' else 'Matched full map: ') + names[net], *values, interval(llm, point='point_estimate', low='ci_lower', high='ci_upper', d=1, scale=100)])
    if only is None or only in ['tab:rb-rmse-windows']:
        tables['tab:rb-rmse-windows'] = [['Rounds', 'Scope', 'LLM setting', 'Equal split', 'Zero intelligence', 'Adaptive aspiration']]
        for setting in ['full_map', 'own_links']:
            tables['tab:rb-rmse-windows'].append(['13--24', '16 classes / 8 networks', knowledge[setting], *[interval(pick(fit, window='primary', scope='all8_classes16', information_setting=setting, agent=p), point='point_estimate', low='ci_lower', high='ci_upper', d=3) for p in POLICIES]])
    if only is None or only in ['tab:hc:published_deals']:
        tables['tab:hc:published_deals'] = [['Payment recipient and partner', 'Human payment', 'Human observations', 'LLM payment [95% interval]', 'LLM deals']]
        for id in ['SW_STAR_BA', 'SW_P4_BA', 'SW_STEM_BA', 'SW_STEM_BC', 'WE_P4_BA', 'WE_STEM_BA']:
            p = pick(published, estimate_id=id)
            r = pick(human, comparison_id='PUB_' + id, llm_information_setting='full_map', llm_window='13–24')
            dispersion = 'SE' if p['uncertainty_type'].startswith('SE') else 'SD'
            counts = p['participant_group_count'] + ' groups; ' + p['transaction_count'] + ' trades' if id.startswith('SW') else p['participant_group_count'] + ' sessions; ' + p['reported_n'] + ' position-period averages'
            tables['tab:hc:published_deals'].append([p['source_position_or_relation'] + ' (' + names[p['study_network']] + ')', f(p['value'], 3) + ' (' + dispersion + ' ' + f(p['uncertainty'], 3) + ')', counts, interval(r, point='llm_estimate', low='llm_ci_lower', high='llm_ci_upper', d=3), f(r['llm_qualifying_focal_deals'], 0)])
    if only is None or only in ['tab:hc:published_participation']:
        tables['tab:hc:published_participation'] = [['Network', 'Human mean (%)', 'Human SD (percentage points)', 'LLM mean (%)']]
        for id in ['TLY_P3_exchange_frequency', 'TLY_P4_exchange_frequency', 'TLY_STAR_exchange_frequency', 'TLY_TRI_exchange_frequency']:
            p = pick(published, estimate_id=id)
            r = pick(human, comparison_id='PUB_' + id, llm_information_setting='full_map', llm_window='13–24')
            tables['tab:hc:published_participation'].append([names[p['study_network']], f(p['value'], 2, 100), f(p['uncertainty'], 2, 100), f(r['llm_estimate'], 2, 100)])
    tables = {k: v for k, v in tables.items() if only is None or k == only}
    require(len(tables) == (26 if only is None else 1), 'Requested submitted tables generated')
    folder = ctx.folder('tables')
    for id, table in tables.items():
        stem = id.replace(':', '_')
        width = max(map(len, table))
        header = [f'column_{i + 1}' for i in range(width)]
        ctx.csv(folder / (stem + '.csv'), [{header[i]: row[i] if i < len(row) else '' for i in range(width)} for row in table])
        ctx.save(folder / (stem + '.json'), {'id': id, 'rows': table})

        def clean(value):
            return str(value).replace('|', '\\|').replace('\n', ' ')
        md = ['| ' + ' | '.join((clean(v) for v in table[0])) + ' |', '|' + '---|' * width] + ['| ' + ' | '.join((clean(row[i]) if i < len(row) else '' for i in range(width))) + ' |' for row in table[1:]]
        ctx.text(folder / (stem + '.md'), '\n'.join(md) + '\n')
    ctx.save(folder / 'inventory.json', {'tables': list(tables), 'count': len(tables)})
# Extracted drawing programs use fresh renderer inputs.

def _draw_00(ctx):

    from pathlib import Path
    from types import SimpleNamespace
    import shutil
    from matplotlib.font_manager import findfont
    jobdir=ctx.folder('render_jobs/job_00')
    inputs=ctx.output/'render_inputs';series_root=inputs/'main'
    REV=WORK=OUT=EDIT=SHORT=DEST=E=D=STAGE=PHASE=ROOT=C=PROJECT=RESULTS=FIGURES=jobdir
    I=inputs;SRC=inputs/'exploratory';FONT=FONTS=ctx.folder('render_fonts')
    SOURCE=series_root
    DATA=ctx.output/'planned/data'
    LINK_DATA=DATA/'completed_links';EARN_DATA=DATA/'section_6'
    options=SimpleNamespace(without_ranges=True,destination=str(jobdir))
    args=SimpleNamespace(variant='revised');REVISED=True
    font_path=Path(findfont('DejaVu Sans'))
    (jobdir/'figures').mkdir(exist_ok=True);(jobdir/'checks').mkdir(exist_ok=True)
    def _font(value):
        name=Path(value).name.lower()
        family='DejaVu Serif' if 'times' in name else 'DejaVu Sans'
        from matplotlib.font_manager import FontProperties
        return findfont(FontProperties(family=family,weight='bold' if 'bold' in name else 'normal'))
    def _relpath(value):
        value=Path(value).resolve()
        return value.relative_to(ctx.output) if value.is_relative_to(ctx.output) else value.relative_to(ctx.root)
    def _savefig(figure,path,**kwargs):
        from matplotlib.transforms import Bbox
        crop=json.loads((ctx.root/'configs/paper/figure_layout.json').read_text())['pdf_crops'].get(Path(path).stem,[0,0,0,0])
        if any(crop):
            left,bottom,right,top=crop;width,height=figure.get_size_inches()*72
            kwargs['bbox_inches']=Bbox.from_extents(left/72,bottom/72,(width-right)/72,(height-top)/72)
            kwargs['pad_inches']=0
        return figure.savefig(path,**kwargs)
    import hashlib

    import json

    import os

    from pathlib import Path

    for key, relative in {'MPLCONFIGDIR': '.cache/matplotlib', 'XDG_CACHE_HOME': '.cache', 'TMPDIR': '.cache/tmp', 'TMP': '.cache/tmp', 'TEMP': '.cache/tmp'}.items():
        path = REV / relative
        path.mkdir(parents=True, exist_ok=True)
        os.environ[key] = str(path)

    import matplotlib

    matplotlib.use('Agg')

    from matplotlib import pyplot as plt

    from matplotlib.font_manager import FontProperties

    from matplotlib.patches import Circle, PathPatch

    from matplotlib.textpath import TextPath

    from matplotlib.transforms import Affine2D

    spec = json.loads((inputs / 'atlas.json').read_text())

    WIDTH, HEIGHT = (504, 180)

    regular = FontProperties(fname=_font(str(REV / 'figures/assets/DejaVuSans.ttf')))

    bold = FontProperties(fname=_font(str(REV / 'figures/assets/DejaVuSans-Bold.ttf')))

    fig = plt.figure(figsize=(WIDTH / 72, HEIGHT / 72))

    ax = fig.add_axes([0, 0, 1, 1])

    ax.set(xlim=(0, WIDTH), ylim=(0, HEIGHT), aspect='equal')

    ax.axis('off')

    labels = []

    panels = []

    def text(x, y, value, size=9.25, heavy=False, kind='label', panel=None):
        assert size >= 9
        path = TextPath((0, 0), value, size=size, prop=bold if heavy else regular, usetex=False)
        box = path.get_extents()
        dx = x - (box.x0 + box.x1) / 2
        dy = y - (box.y0 + box.y1) / 2
        bounds = [box.x0 + dx, box.y0 + dy, box.x1 + dx, box.y1 + dy]
        ax.add_patch(PathPatch(path, transform=Affine2D().translate(dx, dy) + ax.transData, facecolor='black', edgecolor='none', linewidth=0, zorder=5))
        labels.append(dict(text=value, nominal_font_pt=size, bounds_pt=bounds, kind=kind, panel=panel))
        assert 0 <= bounds[0] < bounds[2] <= WIDTH and 0 <= bounds[1] < bounds[3] <= HEIGHT, (value, bounds)
        return bounds

    for i, p in enumerate(spec['panels']):
        col, row = (i % 4, i // 4)
        xbase = col * 126
        shift = 98 if row == 0 else 0
        title_y = 172 if row == 0 else 94
        center_y = 151 if row == 0 else 66
        bounds = text(xbase + 63, title_y, f"({p['panel']}) {p['name']}", size=9.25, heavy=True, kind='panel title', panel=p['network_id'])
        assert bounds[0] >= xbase + 3 and bounds[2] <= xbase + 123
        net = p['network_id']
        if net == 'pair' or net.startswith('line'):
            n = len(p['nodes'])
            spacing = min(28, 98 / (n - 1))
            start = 63 - spacing * (n - 1) / 2
            positions = {node: (xbase + start + j * spacing, center_y) for j, node in enumerate(p['nodes'])}
        elif net == 'star3':
            positions = {'H': (63, 66), 'L1': (34, 80), 'L2': (92, 80), 'L3': (63, 47)}
            positions = {n: (xbase + x, y + shift) for n, (x, y) in positions.items()}
        elif net == 'star4':
            positions = {'H': (63, 66), 'L1': (34, 80), 'L2': (92, 80), 'L3': (34, 50), 'L4': (92, 50)}
            positions = {n: (xbase + x, y + shift) for n, (x, y) in positions.items()}
        elif net == 'stem':
            positions = {'A': (26, 66), 'B': (50, 66), 'C': (87, 80), 'D': (87, 50)}
            positions = {n: (xbase + x, y + shift) for n, (x, y) in positions.items()}
        else:
            assert net == 'triangle'
            positions = {'A': (40, 76), 'B': (86, 76), 'C': (63, 49)}
            positions = {n: (xbase + x, y + shift) for n, (x, y) in positions.items()}
        for a, b in p['edges']:
            ax.plot([positions[a][0], positions[b][0]], [positions[a][1], positions[b][1]], color='black', linewidth=0.85, zorder=1)
        for node, (x, y) in positions.items():
            ax.add_patch(Circle((x, y), 7.5, facecolor='white', edgecolor='black', linewidth=0.85, zorder=2))
            text(x, y, node, size=9, kind='node', panel=net)
        earnings = []
        for j, cls in enumerate(p['node_classes']):
            label = cls['label'].replace(', ', '/')
            if net == 'triangle':
                label += ' mean'
            value = f"{label}: {cls['display_mean']}"
            bounds = text(xbase + 63, 35 + shift - 12 * j, value, size=9.25, kind='class mean', panel=net)
            assert bounds[0] >= xbase + 3 and bounds[2] <= xbase + 123
            earnings.append(dict(node_class=cls['id'], members=cls['members'], display_mean=cls['display_mean'], label=value))
        panels.append(dict(network_id=net, panel=p['panel'], nodes=p['nodes'], edges=p['edges'], positions_pt=positions, node_radius_pt=7.5, class_means=earnings))

    ax.plot([4, 500], [102, 102], color='0.82', linewidth=0.45, zorder=0)

    for x in [126, 252, 378]:
        ax.plot([x, x], [4, 176], color='0.88', linewidth=0.4, zorder=0)

    assert not ax.texts

    assert len(panels) == 8 and sum((len(p['class_means']) for p in panels)) == 16

    outputs = []

    for suffix in ['pdf', 'png']:
        target = REV / f'figures/figure_1_eight_network_atlas_compact.{suffix}'
        assert not target.exists(), target
        kwargs = dict(bbox_inches=None, pad_inches=0)
        if suffix == 'pdf':
            kwargs['metadata'] = {'Title': '', 'Author': '', 'Creator': '', 'CreationDate': None, 'ModDate': None}
        else:
            kwargs.update(dpi=300, metadata={'Software': ''})
        _savefig(fig, target, **kwargs)
        outputs.append(target)

    plt.close(fig)

    record = dict(size_points=[WIDTH, HEIGHT], minimum_nominal_font_pt=min((x['nominal_font_pt'] for x in labels)), actual_print_width_pt=504, scale_in_paper=1, lettering='Vector glyph outlines; no font/text resources or raster lettering', labels=labels, panels=panels, earnings_variant='all_earnings', label_geometry_bounds_passed=True, spec_sha256=hashlib.sha256((inputs / 'atlas.json').read_bytes()).hexdigest(), source_data_sha256=hashlib.sha256((inputs / 'atlas_earnings.csv').read_bytes()).hexdigest(), output_sha256={p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in outputs})

    (REV / 'checks/atlas_generation_compact.json').write_text(json.dumps(record, indent=2) + '\n')

    print(json.dumps({k: v for k, v in record.items() if k in ['size_points', 'minimum_nominal_font_pt', 'output_sha256']}, indent=2))


def _draw_01(ctx):

    from pathlib import Path
    from types import SimpleNamespace
    import shutil
    from matplotlib.font_manager import findfont
    jobdir=ctx.folder('render_jobs/job_01')
    inputs=ctx.output/'render_inputs';series_root=inputs/'main'
    REV=WORK=OUT=EDIT=SHORT=DEST=E=D=STAGE=PHASE=ROOT=C=PROJECT=RESULTS=FIGURES=jobdir
    I=inputs;SRC=inputs/'exploratory';FONT=FONTS=ctx.folder('render_fonts')
    SOURCE=series_root
    DATA=ctx.output/'planned/data'
    LINK_DATA=DATA/'completed_links';EARN_DATA=DATA/'section_6'
    options=SimpleNamespace(without_ranges=True,destination=str(jobdir))
    args=SimpleNamespace(variant='revised');REVISED=True
    font_path=Path(findfont('DejaVu Sans'))
    (jobdir/'figures').mkdir(exist_ok=True);(jobdir/'checks').mkdir(exist_ok=True)
    def _font(value):
        name=Path(value).name.lower()
        family='DejaVu Serif' if 'times' in name else 'DejaVu Sans'
        from matplotlib.font_manager import FontProperties
        return findfont(FontProperties(family=family,weight='bold' if 'bold' in name else 'normal'))
    def _relpath(value):
        value=Path(value).resolve()
        return value.relative_to(ctx.output) if value.is_relative_to(ctx.output) else value.relative_to(ctx.root)
    def _savefig(figure,path,**kwargs):
        from matplotlib.transforms import Bbox
        crop=json.loads((ctx.root/'configs/paper/figure_layout.json').read_text())['pdf_crops'].get(Path(path).stem,[0,0,0,0])
        if any(crop):
            left,bottom,right,top=crop;width,height=figure.get_size_inches()*72
            kwargs['bbox_inches']=Bbox.from_extents(left/72,bottom/72,(width-right)/72,(height-top)/72)
            kwargs['pad_inches']=0
        return figure.savefig(path,**kwargs)
    import csv

    import hashlib

    import json

    import os

    from pathlib import Path

    OUT.mkdir(parents=True, exist_ok=True)

    for key, value in {'MPLCONFIGDIR': WORK / 'cache/matplotlib', 'XDG_CACHE_HOME': WORK / 'cache', 'TMPDIR': WORK / 'cache/tmp', 'TMP': WORK / 'cache/tmp', 'TEMP': WORK / 'cache/tmp'}.items():
        value.mkdir(parents=True, exist_ok=True)
        os.environ[key] = str(value)

    import matplotlib

    matplotlib.use('Agg')

    from matplotlib import pyplot as plt

    from matplotlib.font_manager import FontProperties

    from matplotlib.patches import Circle, PathPatch

    from matplotlib.textpath import TextPath

    from matplotlib.transforms import Affine2D

    regular = FontProperties(fname=_font(str(REV / 'figures/assets/DejaVuSans.ttf')))

    bold = FontProperties(fname=_font(str(REV / 'figures/assets/DejaVuSans-Bold.ttf')))

    WIDTH = 238.5

    records = []

    def data(name):
        with (inputs / name).open(newline='') as f:
            return list(csv.DictReader(f))

    def canvas(height):
        fig = plt.figure(figsize=(WIDTH / 72, height / 72))
        ax = fig.add_axes([0, 0, 1, 1])
        ax.set(xlim=(0, WIDTH), ylim=(0, height), aspect='equal')
        ax.axis('off')
        return (fig, ax, [])

    def label(ax, ledger, x, y, text, *, size=9.5, heavy=False, align='center'):
        assert size >= 9
        glyphs = TextPath((0, 0), text, size=size, prop=bold if heavy else regular, usetex=False)
        box = glyphs.get_extents()
        dx = x - {'center': (box.x0 + box.x1) / 2, 'left': box.x0, 'right': box.x1}[align]
        dy = y - (box.y0 + box.y1) / 2
        ax.add_patch(PathPatch(glyphs, transform=Affine2D().translate(dx, dy) + ax.transData, facecolor='black', edgecolor='none', linewidth=0, zorder=5))
        ledger.append(dict(text=text, nominal_font_pt=size, bounds_pt=[box.x0 + dx, box.y0 + dy, box.x1 + dx, box.y1 + dy], rendering='vector glyph outlines'))

    def graph(ax, ledger, positions, edges):
        for a, b in edges:
            x1, y1 = positions[a]
            x2, y2 = positions[b]
            ax.plot([x1, x2], [y1, y2], color='black', linewidth=1, zorder=1)
        for node, (x, y) in positions.items():
            ax.add_patch(Circle((x, y), 8.5, facecolor='white', edgecolor='black', linewidth=1, zorder=2))
            label(ax, ledger, x, y, node)

    def save(fig, ax, ledger, height, stem, source, extra):
        assert not ax.texts, 'Every label must use vector outlines'
        bad = [r for r in ledger if r['bounds_pt'][0] < 0 or r['bounds_pt'][1] < 0 or r['bounds_pt'][2] > WIDTH or (r['bounds_pt'][3] > height)]
        assert not bad, bad
        pdf = OUT / (stem + '.pdf')
        assert not pdf.exists()
        png = pdf.with_suffix('.png')
        _savefig(fig, pdf, metadata={'Title': stem.replace('_', ' '), 'Author': '', 'Creator': '', 'CreationDate': None, 'ModDate': None}, bbox_inches=None, pad_inches=0)
        _savefig(fig, png, dpi=300, metadata={'Software': ''}, bbox_inches=None, pad_inches=0)
        plt.close(fig)
        records.append(dict(figure=stem, size_points=[WIDTH, height], size_inches=[WIDTH / 72, height / 72], minimum_nominal_font_pt=min((r['nominal_font_pt'] for r in ledger)), lettering='all vector glyph outlines; no PDF text objects/font dependencies', label_geometry_bounds_passed=True, labels=ledger, source=str(_relpath(source)), source_sha256=hashlib.sha256(source.read_bytes()).hexdigest(), output_sha256={p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in [pdf, png]}, **extra))

    height = 185

    vertical_extra = height - 201.6

    fig, ax, labels = canvas(height)

    label(ax, labels, WIDTH / 2, 194 + vertical_extra, 'Mean points per agent per round', size=9)

    styles = {'observed': dict(marker='o', face='black', label='Observed', offset=-12), 'equal_split': dict(marker='s', face='white', label='Equal-split earnings', offset=-6), 'myerson': dict(marker='D', face='white', label='Myerson value', offset=0), 'position_value': dict(marker='^', face='white', label='Position value', offset=6), 'balanced': dict(marker='x', face='black', label='Selected balanced', offset=12)}

    reference_styles = json.loads((inputs / 'markers.json').read_text())

    marker_checks = []

    for series, style in styles.items():
        style['series'] = series
        style['marker'] = reference_styles['plot'][series]['marker']
        style['face'] = reference_styles['plot'][series]['facecolor']

    def marker(x, y, style, *, legend=False):
        target = reference_styles['legend' if legend else 'plot'][style['series']]
        line = ax.plot([x], [y], linestyle='None', marker=target['marker'], markersize=target['size_pt'], markerfacecolor=target['facecolor'], markeredgecolor=target['edgecolor'], markeredgewidth=target['edgewidth_pt'], color=target['color'], zorder=4)[0]
        actual = dict(marker=line.get_marker(), size_pt=line.get_markersize(), facecolor=line.get_markerfacecolor(), edgecolor=line.get_markeredgecolor(), edgewidth_pt=line.get_markeredgewidth(), color=line.get_color())
        assert actual == target
        marker_checks.append(dict(series=style['series'], legend=legend, position_pt=[x, y], style=actual))

    legend = [('observed', 11, 180), ('equal_split', 132, 180), ('myerson', 11, 168), ('position_value', 132, 168), ('balanced', 11, 156)]

    for key, x, y in legend:
        y += vertical_extra
        marker(x, y, styles[key], legend=True)
        label(ax, labels, x + 9, y, styles[key]['label'], size=9, align='left')

    ycoord = lambda value: 45 + float(value) * (92 + vertical_extra) / 24

    for tick in [0, 6, 12, 18, 24]:
        y = ycoord(tick)
        ax.plot([37, 232], [y, y], color='0.85', linewidth=0.5, zorder=0)
        label(ax, labels, 30, y, str(tick), size=9, align='right')

    ax.plot([37, 37], [42, 140 + vertical_extra], color='black', linewidth=0.7)

    classes = [('A|E', 65, 'A/E', 'Endpoints'), ('B|D', 133, 'B/D', 'Inner'), ('C', 201, 'C', 'Center')]

    points = data('figure_2_data.csv')

    plotted = []

    for cls, x, name, description in classes:
        label(ax, labels, x, 30, name, size=9.5)
        label(ax, labels, x, 17, description, size=9)
        for r in points:
            if r['node_class'] == cls:
                style = styles[r['series']]
                position = [x + style['offset'], ycoord(r['value'])]
                marker(*position, style)
                plotted.append(dict(node_class=cls, series=r['series'], value=r['value'], position_pt=position, marker=style['marker']))

    assert len(plotted) == 15

    save(fig, ax, labels, height, 'figure_2_five_node_benchmarks_compact', inputs / 'figure_2_data.csv', dict(plotted_values=plotted, grayscale=False, uncertainty_added=False, horizontal_offsets='Series offsets separate overlapping categorical markers; vertical positions alone encode points.'))

    (OUT / 'figure_2_generation_compact.json').write_text(json.dumps(records, indent=2) + '\n')

    print(json.dumps([{k: r[k] for k in ['figure', 'size_inches', 'minimum_nominal_font_pt', 'label_geometry_bounds_passed', 'output_sha256']} for r in records], indent=2))

    assert len(marker_checks) == 20

    (OUT / 'marker_checks.json').write_text(json.dumps({'all_20_markers_match_Figure_4': True, 'markers': marker_checks}, indent=2) + '\n')


def _draw_02(ctx):

    from pathlib import Path
    from types import SimpleNamespace
    import shutil
    from matplotlib.font_manager import findfont
    jobdir=ctx.folder('render_jobs/job_02')
    inputs=ctx.output/'render_inputs';series_root=inputs/'definitions'
    REV=WORK=OUT=EDIT=SHORT=DEST=E=D=STAGE=PHASE=ROOT=C=PROJECT=RESULTS=FIGURES=jobdir
    I=inputs;SRC=inputs/'exploratory';FONT=FONTS=ctx.folder('render_fonts')
    SOURCE=series_root
    DATA=ctx.output/'planned/data'
    LINK_DATA=DATA/'completed_links';EARN_DATA=DATA/'section_6'
    options=SimpleNamespace(without_ranges=True,destination=str(jobdir))
    args=SimpleNamespace(variant='revised');REVISED=True
    font_path=Path(findfont('DejaVu Sans'))
    (jobdir/'figures').mkdir(exist_ok=True);(jobdir/'checks').mkdir(exist_ok=True)
    def _font(value):
        name=Path(value).name.lower()
        family='DejaVu Serif' if 'times' in name else 'DejaVu Sans'
        from matplotlib.font_manager import FontProperties
        return findfont(FontProperties(family=family,weight='bold' if 'bold' in name else 'normal'))
    def _relpath(value):
        value=Path(value).resolve()
        return value.relative_to(ctx.output) if value.is_relative_to(ctx.output) else value.relative_to(ctx.root)
    def _savefig(figure,path,**kwargs):
        from matplotlib.transforms import Bbox
        crop=json.loads((ctx.root/'configs/paper/figure_layout.json').read_text())['pdf_crops'].get(Path(path).stem,[0,0,0,0])
        if any(crop):
            left,bottom,right,top=crop;width,height=figure.get_size_inches()*72
            kwargs['bbox_inches']=Bbox.from_extents(left/72,bottom/72,(width-right)/72,(height-top)/72)
            kwargs['pad_inches']=0
        return figure.savefig(path,**kwargs)
    from pathlib import Path

    from itertools import combinations

    import os, sys, json, hashlib

    import sys

    OUT.mkdir(exist_ok=True)

    import matplotlib

    matplotlib.use('Agg')

    import matplotlib.pyplot as plt

    from matplotlib.lines import Line2D

    import networkx as nx

    from llm_network_bargaining.networks import get_network

    plt.rcParams.update({'font.family': 'DejaVu Sans', 'font.sans-serif': ['DejaVu Sans'], 'pdf.fonttype': 42, 'ps.fonttype': 42, 'svg.fonttype': 'none'})

    cases = {'line3': [(('A', 'B'),), (('B', 'C'),)], 'line5': [(('A', 'B'), ('C', 'D')), (('A', 'B'), ('D', 'E')), (('B', 'C'), ('D', 'E'))]}

    records = []

    fig = plt.figure(figsize=(6.5, 2.3))

    fig.text(0.5, 0.95, 'Three-node line: one deal per matching', ha='center', fontsize=10)

    fig.text(0.5, 0.52, 'Five-node line: two deals per matching', ha='center', fontsize=10)

    for name, sets in cases.items():
        net = get_network(name)
        nodes = list(net.nodes)
        edges = list(net.edges)
        allowed = [s for k in range(len(edges) + 1) for s in combinations(edges, k) if len({v for e in s for v in e}) == 2 * k]
        maximum = max(map(len, allowed))
        best = {frozenset(s) for s in allowed if len(s) == maximum}
        assert best == {frozenset(s) for s in sets}
        for i, chosen in enumerate(sets):
            n = len(sets)
            x = (i + 0.08) / n
            w = 0.84 / n
            y = 0.67 if name == 'line3' else 0.24
            ax = fig.add_axes([x, y, w, 0.18])
            pos = {v: (j, 0) for j, v in enumerate(nodes)}
            active = {v for e in chosen for v in e}
            absent = sorted(set(nodes) - active)
            inactive = [e for e in edges if e not in chosen]
            if inactive:
                nx.draw_networkx_edges(net.graph(), pos, ax=ax, edgelist=inactive, edge_color='#858585', width=1, style='dashed')
            nx.draw_networkx_edges(net.graph(), pos, ax=ax, edgelist=chosen, edge_color='#0072B2', width=3)
            nx.draw_networkx_nodes(net.graph(), pos, ax=ax, nodelist=nodes, node_color=['#dceaf3' if v in active else 'white' for v in nodes], node_size=180, edgecolors='#222222', linewidths=0.8)
            nx.draw_networkx_labels(net.graph(), pos, ax=ax, font_size=9)
            ax.set(xlim=(-0.35, len(nodes) - 0.65), ylim=(-0.35, 0.35))
            ax.axis('off')
            fig.text(x + w / 2, y - 0.045, 'Excluded: ' + ', '.join(absent), ha='center', fontsize=9)
            records.append(dict(network=name, matching=[list(e) for e in chosen], excluded=absent))

    fig.legend(handles=[Line2D([], [], color='#0072B2', linewidth=3, label='Completed deal'), Line2D([], [], color='#858585', linestyle='--', linewidth=1, label='Available link without a completed deal')], loc='lower center', bbox_to_anchor=(0.5, -0.01), ncol=2, frameon=False, fontsize=8.5)

    base = FIGURES / 'figure_i1_maximum_matchings'

    for ext in ['png', 'svg', 'pdf']:
        metadata = {'Date': None} if ext == 'svg' else {'CreationDate': None, 'ModDate': None} if ext == 'pdf' else {}
        _savefig(fig, base.with_suffix('.' + ext), dpi=300, facecolor='white', metadata=metadata)

    plt.close(fig)

    report = dict(width_inches=6.5, height_inches=2.3, min_label_pt=8.5, matchings=records, source='sources/phase4/paper/build_appendix_g_figures.py:maximum_matching_panels', outputs={str(base.with_suffix('.' + e).name): hashlib.sha256(base.with_suffix('.' + e).read_bytes()).hexdigest() for e in ['png', 'svg', 'pdf']})

    (OUT / 'figure_d1_manifest.json').write_text(json.dumps(report, indent=2) + '\n')

    print(json.dumps(report, indent=2))


def _draw_03(ctx):

    from pathlib import Path
    from types import SimpleNamespace
    import shutil
    from matplotlib.font_manager import findfont
    jobdir=ctx.folder('render_jobs/job_03')
    inputs=ctx.output/'render_inputs';series_root=inputs/'definitions'
    REV=WORK=OUT=EDIT=SHORT=DEST=E=D=STAGE=PHASE=ROOT=C=PROJECT=RESULTS=FIGURES=jobdir
    I=inputs;SRC=inputs/'exploratory';FONT=FONTS=ctx.folder('render_fonts')
    SOURCE=series_root
    DATA=ctx.output/'planned/data'
    LINK_DATA=DATA/'completed_links';EARN_DATA=DATA/'section_6'
    options=SimpleNamespace(without_ranges=True,destination=str(jobdir))
    args=SimpleNamespace(variant='revised');REVISED=True
    font_path=Path(findfont('DejaVu Sans'))
    (jobdir/'figures').mkdir(exist_ok=True);(jobdir/'checks').mkdir(exist_ok=True)
    def _font(value):
        name=Path(value).name.lower()
        family='DejaVu Serif' if 'times' in name else 'DejaVu Sans'
        from matplotlib.font_manager import FontProperties
        return findfont(FontProperties(family=family,weight='bold' if 'bold' in name else 'normal'))
    def _relpath(value):
        value=Path(value).resolve()
        return value.relative_to(ctx.output) if value.is_relative_to(ctx.output) else value.relative_to(ctx.root)
    def _savefig(figure,path,**kwargs):
        from matplotlib.transforms import Bbox
        crop=json.loads((ctx.root/'configs/paper/figure_layout.json').read_text())['pdf_crops'].get(Path(path).stem,[0,0,0,0])
        if any(crop):
            left,bottom,right,top=crop;width,height=figure.get_size_inches()*72
            kwargs['bbox_inches']=Bbox.from_extents(left/72,bottom/72,(width-right)/72,(height-top)/72)
            kwargs['pad_inches']=0
        return figure.savefig(path,**kwargs)
    from pathlib import Path

    from collections import Counter

    import hashlib

    import json

    import os

    import re

    import xml.etree.ElementTree as ET

    import matplotlib

    matplotlib.use('Agg')

    import matplotlib.pyplot as plt

    from matplotlib.font_manager import FontProperties

    from matplotlib.patches import Circle

    from fontTools.ttLib import TTCollection

    plt.rcParams.update({'font.size': 10, 'pdf.fonttype': 42, 'ps.fonttype': 42, 'svg.fonttype': 'none', 'svg.hashsalt': 'shorter-appendix-c-approved', 'axes.unicode_minus': False, 'savefig.facecolor': 'white'})

    WIDTH, HEIGHT = (238.5, 153)

    fig = plt.figure(figsize=(WIDTH / 72, HEIGHT / 72), dpi=300)

    ax = fig.add_axes([0, 0, 1, 1])

    ax.set_xlim(0, WIDTH)

    ax.set_ylim(HEIGHT, 0)

    ax.axis('off')

    artists = []

    def text(x, y, value, size=10, align='center', color='#222222'):
        artist = ax.text(x, y, value, ha=align, va='center', color=color, fontproperties=FontProperties(fname=_font(str(font_path)), size=size), linespacing=1.12, clip_on=False)
        artist.set_gid(f'c2-text-{len(artists):02d}')
        artists.append(artist)
        return artist

    positions = dict(zip('ABCD', [108, 144, 180, 216]))

    edges = [('A', 'B', '#0072b2', 3.0), ('B', 'C', '#222222', 1.25), ('C', 'D', '#0072b2', 3.0)]

    for a, b, color, width in edges:
        ax.plot([positions[a], positions[b]], [79, 79], color=color, linewidth=width, zorder=1)

    for node, x in positions.items():
        ax.add_patch(Circle((x, 79), radius=6.5, facecolor='#dceaf3', edgecolor='#222222', linewidth=0.9, zorder=2))
        text(x, 79, node).set_zorder(3)

    text(WIDTH / 2, 17, 'Four-node line: equal gains\nabove unequal outside options', size=12)

    text(WIDTH / 2, 48, 'A–B and C–D trade;\nB–C remains an alternative.')

    rows = [('Payoff', [8, 16, 16, 8], 103), ('Outside option', [0, 8, 8, 0], 119), ('Gain above option', [8, 8, 8, 8], 135)]

    for label, values, y in rows:
        text(4, y, label, align='left')
        for x, value in zip(positions.values(), values):
            text(x, y, str(value))

    normal = lambda value: ' '.join(value.split())

    pass

    fig.canvas.draw()

    renderer = fig.canvas.get_renderer()

    geometry = []

    for artist in artists:
        box = artist.get_window_extent(renderer)
        bounds = [float(v * 72 / fig.dpi) for v in [box.x0, box.y0, box.x1, box.y1]]
        assert bounds[0] >= 0 and bounds[1] >= 0 and (bounds[2] <= WIDTH) and (bounds[3] <= HEIGHT), (artist.get_text(), bounds)
        geometry.append({'text': artist.get_text(), 'font_size_bp': artist.get_fontsize(), 'bounds_bp': bounds})

    for label, values, y in rows:
        group = [a for a in artists if abs(a.get_position()[1] - y) < 0.001]
        for a, b in zip(group, group[1:]):
            assert a.get_window_extent(renderer).x1 + 4 * fig.dpi / 72 < b.get_window_extent(renderer).x0

    basename = 'figure_i2_outside_options_compact'

    paths = []

    for suffix in ['pdf', 'svg', 'png']:
        path = DEST / (basename + '.' + suffix)
        if suffix == 'pdf':
            _savefig(fig, path, metadata={'Title': 'Four-node line: outside options and equal gains', 'Author': 'Sambit Mukherjee', 'CreationDate': None, 'ModDate': None})
        else:
            _savefig(fig, path, dpi=300)
        paths.append(path)

    plt.close(fig)


def _draw_04(ctx):

    from pathlib import Path
    from types import SimpleNamespace
    import shutil
    from matplotlib.font_manager import findfont
    jobdir=ctx.folder('render_jobs/job_04')
    inputs=ctx.output/'render_inputs';series_root=inputs/'main'
    REV=WORK=OUT=EDIT=SHORT=DEST=E=D=STAGE=PHASE=ROOT=C=PROJECT=RESULTS=FIGURES=jobdir
    I=inputs;SRC=inputs/'exploratory';FONT=FONTS=ctx.folder('render_fonts')
    SOURCE=series_root
    DATA=ctx.output/'planned/data'
    LINK_DATA=DATA/'completed_links';EARN_DATA=DATA/'section_6'
    options=SimpleNamespace(without_ranges=True,destination=str(jobdir))
    args=SimpleNamespace(variant='revised');REVISED=True
    font_path=Path(findfont('DejaVu Sans'))
    (jobdir/'figures').mkdir(exist_ok=True);(jobdir/'checks').mkdir(exist_ok=True)
    def _font(value):
        name=Path(value).name.lower()
        family='DejaVu Serif' if 'times' in name else 'DejaVu Sans'
        from matplotlib.font_manager import FontProperties
        return findfont(FontProperties(family=family,weight='bold' if 'bold' in name else 'normal'))
    def _relpath(value):
        value=Path(value).resolve()
        return value.relative_to(ctx.output) if value.is_relative_to(ctx.output) else value.relative_to(ctx.root)
    def _savefig(figure,path,**kwargs):
        from matplotlib.transforms import Bbox
        crop=json.loads((ctx.root/'configs/paper/figure_layout.json').read_text())['pdf_crops'].get(Path(path).stem,[0,0,0,0])
        if any(crop):
            left,bottom,right,top=crop;width,height=figure.get_size_inches()*72
            kwargs['bbox_inches']=Bbox.from_extents(left/72,bottom/72,(width-right)/72,(height-top)/72)
            kwargs['pad_inches']=0
        return figure.savefig(path,**kwargs)
    from pathlib import Path

    import csv

    import hashlib

    import json

    import os

    import sys

    import matplotlib

    matplotlib.use('Agg')

    import matplotlib.pyplot as plt

    from matplotlib.lines import Line2D

    from matplotlib.text import Text

    import numpy as np

    import pandas as pd

    from llm_network_bargaining.networks import get_network

    OUT.mkdir(parents=True, exist_ok=True)

    NETS = ['pair', 'line3', 'line4', 'line5', 'star3', 'star4', 'stem', 'triangle']

    TITLES = dict(zip(NETS, ['Pair', 'Three-node line', 'Four-node line', 'Five-node line', 'Three-leaf star', 'Four-leaf star', 'Stem', 'Triangle']))

    ARMS = {'full_map': ('Full map', '#242424'), 'own_links': ('Own links', '#A64B21')}

    LINK_DATA = DATA / 'completed_links'

    EARN_DATA = DATA / 'section_6'

    edges = pd.read_csv(LINK_DATA / 'edge_summary.csv').query("window == 'primary'")

    edge_refs = pd.read_csv(LINK_DATA / 'edge_references.csv')

    summary = pd.read_csv(EARN_DATA / 'main_earnings_summary.csv')

    episodes = pd.read_csv(EARN_DATA / 'main_earnings_episodes.csv')

    plt.rcParams.update({'font.family': 'DejaVu Sans', 'svg.fonttype': 'none', 'pdf.fonttype': 42, 'ps.fonttype': 42, 'font.size': 9, 'svg.hashsalt': 'sprint-phase2', 'figure.facecolor': 'white', 'axes.spines.top': False, 'axes.spines.right': False})

    coordinates = []

    dimensions = []

    def sha(path):
        return hashlib.sha256(Path(path).read_bytes()).hexdigest()

    def save(fig, name, minimum_label):
        fig.canvas.draw()
        width, height = fig.get_size_inches()
        renderer = fig.canvas.get_renderer()
        bounds = fig.bbox
        outside = []
        visible_text = list(fig.texts)
        for ax in fig.axes:
            visible_text.extend(ax.texts)
            visible_text.append(ax.title)
            if ax.axison:
                visible_text.extend(ax.get_xticklabels())
                visible_text.extend(ax.get_yticklabels())
        for text in visible_text:
            if not text.get_visible() or not text.get_text():
                continue
            box = text.get_window_extent(renderer)
            if box.x0 < bounds.x0 - 1 or box.y0 < bounds.y0 - 1 or box.x1 > bounds.x1 + 1 or (box.y1 > bounds.y1 + 1):
                outside.append(text.get_text())
        for ext in ('png', 'svg', 'pdf'):
            metadata = {'Software': None} if ext == 'png' else {'Creator': None, 'Date': None} if ext == 'svg' else {'Creator': None, 'CreationDate': None, 'ModDate': None}
            _savefig(fig, OUT / f'{name}.{ext}', dpi=240, metadata=metadata)
        dimensions.append(dict(figure=name, width_inches=float(width), height_inches=float(height), minimum_label_pt=minimum_label, text_outside_canvas=outside))
        plt.close(fig)

    def topology(net):
        if net in ('pair', 'line3', 'line4', 'line5'):
            nodes = get_network(net).nodes
            return {node: (x, 0.5) for node, x in zip(nodes, np.linspace(0.075, 0.925, len(nodes)))}
        if net == 'star3':
            return {'H': (0.48, 0.5), 'L1': (0.88, 0.87), 'L2': (0.08, 0.5), 'L3': (0.88, 0.13)}
        if net == 'star4':
            return {'H': (0.5, 0.5), 'L1': (0.9, 0.87), 'L2': (0.1, 0.87), 'L3': (0.1, 0.13), 'L4': (0.9, 0.13)}
        if net == 'stem':
            return {'A': (0.075, 0.5), 'B': (0.43, 0.5), 'C': (0.89, 0.87), 'D': (0.89, 0.13)}
        return {'A': (0.1, 0.13), 'B': (0.5, 0.87), 'C': (0.9, 0.13)}

    def label_position(net, a, b, i, positions):
        x = (positions[a][0] + positions[b][0]) / 2
        y = (positions[a][1] + positions[b][1]) / 2
        if net in ('pair', 'line3'):
            return (x, 0.77)
        if net in ('line4', 'line5'):
            return (x, 0.79 if i % 2 == 0 else 0.21)
        if net == 'star3':
            return {'L1': (0.63, 0.84), 'L2': (0.23, 0.75), 'L3': (0.63, 0.16)}[b]
        if net == 'star4':
            return {'L1': (0.78, 0.62), 'L2': (0.22, 0.62), 'L3': (0.22, 0.38), 'L4': (0.78, 0.38)}[b]
        if net == 'stem':
            return {('A', 'B'): (0.15, 0.77), ('B', 'C'): (0.57, 0.84), ('B', 'D'): (0.57, 0.16), ('C', 'D'): (0.9, 0.5)}[a, b]
        return {('A', 'B'): (0.23, 0.57), ('A', 'C'): (0.5, 0.12), ('B', 'C'): (0.77, 0.57)}[a, b]

    def completed_links():
        fig = plt.figure(figsize=(7.0, 7.0))
        fig.text(0.5, 0.983, 'Which links carry completed deals?', ha='center', va='top', fontsize=11, weight='bold')
        fig.text(0.5, 0.946, 'Rounds 13–24 · 120 rounds per panel (10 episodes × 12 rounds)', ha='center', va='top', fontsize=9)
        fig.text(0.5, 0.913, 'Labels: observed % above (uniform maximum matching benchmark %) · width = observed frequency', ha='center', va='top', fontsize=9)
        grid = fig.add_gridspec(4, 4, left=0.015, right=0.985, top=0.825, bottom=0.04, hspace=0.27, wspace=0.16, height_ratios=[0.83, 0.93, 1.32, 1.27])
        for index, net in enumerate(NETS):
            row, pair = divmod(index, 2)
            for arm_index, (arm, (title, colour)) in enumerate(ARMS.items()):
                ax = fig.add_subplot(grid[row, pair * 2 + arm_index])
                pos = topology(net)
                group = edges[edges.network_id.eq(net) & edges.knowledge.eq(arm)].sort_values('edge')
                for i, entry in enumerate(group.itertuples()):
                    a, b = entry.edge.split('–')
                    frequency = float(entry.deal_frequency)
                    reference = float(edge_refs[edge_refs.network_id.eq(net) & edge_refs.edge.eq(entry.edge)].frequency_reference.iloc[0])
                    ax.plot([pos[a][0], pos[b][0]], [pos[a][1], pos[b][1]], lw=0.65 + 2.65 * frequency if frequency else 0.65, color=colour if frequency else '#707070', ls='-' if frequency else (0, (3, 2)), zorder=1)
                    x, y = label_position(net, a, b, i, pos)
                    ax.text(x, y, f'{100 * frequency:.1f}%\n({100 * reference:.1f}%)', ha='center', va='center', fontsize=9, linespacing=1.05, bbox=dict(facecolor='white', edgecolor='none', pad=0.15), zorder=3)
                    coordinates.append(dict(figure='completed_links', network_id=net, knowledge=arm, edge=entry.edge, observed=frequency, reference=reference))
                for node, (x, y) in pos.items():
                    ax.plot(x, y, 'o', ms=16.0, mfc='white', mec=colour, mew=0.9, zorder=4)
                    ax.text(x, y, node, ha='center', va='center', fontsize=9, zorder=5)
                ax.set_title(f'{TITLES[net]}\n{title}', fontsize=9, linespacing=1.2, color=colour, pad=4)
                ax.set(xlim=(-0.045, 1.045), ylim=(-0.02, 1.02))
                ax.axis('off')
        fig.text(0.5, 0.014, 'Black: full map · orange: own links · dashed grey: permitted link with no completed deal', ha='center', va='bottom', fontsize=9)
        save(fig, 'figure_1_completed_links', 9)

    completed_links()


def _draw_05(ctx):

    from pathlib import Path
    from types import SimpleNamespace
    import shutil
    from matplotlib.font_manager import findfont
    jobdir=ctx.folder('render_jobs/job_05')
    inputs=ctx.output/'render_inputs';series_root=inputs/'main'
    REV=WORK=OUT=EDIT=SHORT=DEST=E=D=STAGE=PHASE=ROOT=C=PROJECT=RESULTS=FIGURES=jobdir
    I=inputs;SRC=inputs/'exploratory';FONT=FONTS=ctx.folder('render_fonts')
    SOURCE=series_root
    DATA=ctx.output/'planned/data'
    LINK_DATA=DATA/'completed_links';EARN_DATA=DATA/'section_6'
    options=SimpleNamespace(without_ranges=True,destination=str(jobdir))
    args=SimpleNamespace(variant='revised');REVISED=True
    font_path=Path(findfont('DejaVu Sans'))
    (jobdir/'figures').mkdir(exist_ok=True);(jobdir/'checks').mkdir(exist_ok=True)
    def _font(value):
        name=Path(value).name.lower()
        family='DejaVu Serif' if 'times' in name else 'DejaVu Sans'
        from matplotlib.font_manager import FontProperties
        return findfont(FontProperties(family=family,weight='bold' if 'bold' in name else 'normal'))
    def _relpath(value):
        value=Path(value).resolve()
        return value.relative_to(ctx.output) if value.is_relative_to(ctx.output) else value.relative_to(ctx.root)
    def _savefig(figure,path,**kwargs):
        from matplotlib.transforms import Bbox
        crop=json.loads((ctx.root/'configs/paper/figure_layout.json').read_text())['pdf_crops'].get(Path(path).stem,[0,0,0,0])
        if any(crop):
            left,bottom,right,top=crop;width,height=figure.get_size_inches()*72
            kwargs['bbox_inches']=Bbox.from_extents(left/72,bottom/72,(width-right)/72,(height-top)/72)
            kwargs['pad_inches']=0
        return figure.savefig(path,**kwargs)
    from pathlib import Path

    import csv

    import hashlib

    import json

    import os

    import sys

    import matplotlib

    matplotlib.use('Agg')

    import matplotlib.pyplot as plt

    from matplotlib.lines import Line2D

    from matplotlib.text import Text

    import numpy as np

    import pandas as pd

    from llm_network_bargaining.networks import get_network

    OUT.mkdir(parents=True, exist_ok=True)

    NETS = ['pair', 'line3', 'line4', 'line5', 'star3', 'star4', 'stem', 'triangle']

    TITLES = dict(zip(NETS, ['Pair', 'Three-node line', 'Four-node line', 'Five-node line', 'Three-leaf star', 'Four-leaf star', 'Stem', 'Triangle']))

    ARMS = {'full_map': ('Full map', '#242424'), 'own_links': ('Own links', '#A64B21')}

    LINK_DATA = DATA / 'completed_links'

    EARN_DATA = DATA / 'section_6'

    edges = pd.read_csv(LINK_DATA / 'edge_summary.csv').query("window == 'primary'")

    edge_refs = pd.read_csv(LINK_DATA / 'edge_references.csv')

    summary = pd.read_csv(EARN_DATA / 'main_earnings_summary.csv')

    episodes = pd.read_csv(EARN_DATA / 'main_earnings_episodes.csv')

    plt.rcParams.update({'font.family': 'DejaVu Sans', 'svg.fonttype': 'none', 'pdf.fonttype': 42, 'ps.fonttype': 42, 'font.size': 9, 'svg.hashsalt': 'sprint-phase2', 'figure.facecolor': 'white', 'axes.spines.top': False, 'axes.spines.right': False})

    coordinates = []

    dimensions = []

    def sha(path):
        return hashlib.sha256(path.read_bytes()).hexdigest()

    def save(fig, name, minimum_label):
        fig.canvas.draw()
        width, height = fig.get_size_inches()
        renderer = fig.canvas.get_renderer()
        bounds = fig.bbox
        outside = []
        visible_text = list(fig.texts)
        for ax in fig.axes:
            visible_text.extend(ax.texts)
            visible_text.append(ax.title)
            if ax.axison:
                visible_text.extend(ax.get_xticklabels())
                visible_text.extend(ax.get_yticklabels())
        for text in visible_text:
            if not text.get_visible() or not text.get_text():
                continue
            box = text.get_window_extent(renderer)
            if box.x0 < bounds.x0 - 1 or box.y0 < bounds.y0 - 1 or box.x1 > bounds.x1 + 1 or (box.y1 > bounds.y1 + 1):
                outside.append(text.get_text())
        for ext in ('png', 'svg', 'pdf'):
            metadata = {'Software': None} if ext == 'png' else {'Creator': None, 'Date': None} if ext == 'svg' else {'Creator': None, 'CreationDate': None, 'ModDate': None}
            _savefig(fig, OUT / f'{name}.{ext}', dpi=240, metadata=metadata)
        dimensions.append(dict(figure=name, width_inches=float(width), height_inches=float(height), minimum_label_pt=minimum_label, text_outside_canvas=outside))
        plt.close(fig)

    def topology(net):
        if net in ('pair', 'line3', 'line4', 'line5'):
            nodes = get_network(net).nodes
            return {node: (x, 0.5) for node, x in zip(nodes, np.linspace(0.075, 0.925, len(nodes)))}
        if net == 'star3':
            return {'H': (0.48, 0.5), 'L1': (0.88, 0.87), 'L2': (0.08, 0.5), 'L3': (0.88, 0.13)}
        if net == 'star4':
            return {'H': (0.5, 0.5), 'L1': (0.9, 0.87), 'L2': (0.1, 0.87), 'L3': (0.1, 0.13), 'L4': (0.9, 0.13)}
        if net == 'stem':
            return {'A': (0.075, 0.5), 'B': (0.43, 0.5), 'C': (0.89, 0.87), 'D': (0.89, 0.13)}
        return {'A': (0.1, 0.13), 'B': (0.5, 0.87), 'C': (0.9, 0.13)}

    def label_position(net, a, b, i, positions):
        x = (positions[a][0] + positions[b][0]) / 2
        y = (positions[a][1] + positions[b][1]) / 2
        if net in ('pair', 'line3'):
            return (x, 0.77)
        if net in ('line4', 'line5'):
            return (x, 0.79 if i % 2 == 0 else 0.21)
        if net == 'star3':
            return {'L1': (0.63, 0.84), 'L2': (0.23, 0.75), 'L3': (0.63, 0.16)}[b]
        if net == 'star4':
            return {'L1': (0.78, 0.62), 'L2': (0.22, 0.62), 'L3': (0.22, 0.38), 'L4': (0.78, 0.38)}[b]
        if net == 'stem':
            return {('A', 'B'): (0.15, 0.77), ('B', 'C'): (0.57, 0.84), ('B', 'D'): (0.57, 0.16), ('C', 'D'): (0.9, 0.5)}[a, b]
        return {('A', 'B'): (0.23, 0.57), ('A', 'C'): (0.5, 0.12), ('B', 'C'): (0.77, 0.57)}[a, b]

    def completed_links():
        fig = plt.figure(figsize=(7.0, 7.0))
        fig.text(0.5, 0.983, 'Which links carry completed deals?', ha='center', va='top', fontsize=11, weight='bold')
        fig.text(0.5, 0.946, 'Rounds 13–24 · 120 rounds per panel (10 episodes × 12 rounds)', ha='center', va='top', fontsize=9)
        fig.text(0.5, 0.913, 'Labels: observed % above (uniform maximum matching benchmark %) · width = observed frequency', ha='center', va='top', fontsize=9)
        grid = fig.add_gridspec(4, 4, left=0.015, right=0.985, top=0.825, bottom=0.04, hspace=0.27, wspace=0.16, height_ratios=[0.83, 0.93, 1.32, 1.27])
        for index, net in enumerate(NETS):
            row, pair = divmod(index, 2)
            for arm_index, (arm, (title, colour)) in enumerate(ARMS.items()):
                ax = fig.add_subplot(grid[row, pair * 2 + arm_index])
                pos = topology(net)
                group = edges[edges.network_id.eq(net) & edges.knowledge.eq(arm)].sort_values('edge')
                for i, entry in enumerate(group.itertuples()):
                    a, b = entry.edge.split('–')
                    frequency = float(entry.deal_frequency)
                    reference = float(edge_refs[edge_refs.network_id.eq(net) & edge_refs.edge.eq(entry.edge)].frequency_reference.iloc[0])
                    ax.plot([pos[a][0], pos[b][0]], [pos[a][1], pos[b][1]], lw=0.65 + 2.65 * frequency if frequency else 0.65, color=colour if frequency else '#707070', ls='-' if frequency else (0, (3, 2)), zorder=1)
                    x, y = label_position(net, a, b, i, pos)
                    ax.text(x, y, f'{100 * frequency:.1f}%\n({100 * reference:.1f}%)', ha='center', va='center', fontsize=9, linespacing=1.05, bbox=dict(facecolor='white', edgecolor='none', pad=0.15), zorder=3)
                    coordinates.append(dict(figure='completed_links', network_id=net, knowledge=arm, edge=entry.edge, observed=frequency, reference=reference))
                for node, (x, y) in pos.items():
                    ax.plot(x, y, 'o', ms=16.0, mfc='white', mec=colour, mew=0.9, zorder=4)
                    ax.text(x, y, node, ha='center', va='center', fontsize=9, zorder=5)
                ax.set_title(f'{TITLES[net]}\n{title}', fontsize=9, linespacing=1.2, color=colour, pad=4)
                ax.set(xlim=(-0.045, 1.045), ylim=(-0.02, 1.02))
                ax.axis('off')
        fig.text(0.5, 0.014, 'Black: full map · orange: own links · dashed grey: permitted link with no completed deal', ha='center', va='bottom', fontsize=9)
        save(fig, 'figure_1_completed_links', 9)

    def earnings():
        nets = ['line3', 'line4', 'line5', 'star3', 'star4', 'stem']
        classes = {'line3': ['A|C', 'B'], 'line4': ['A|D', 'B|C'], 'line5': ['A|E', 'B|D', 'C'], 'star3': ['H', 'L1|L2|L3'], 'star4': ['H', 'L1|L2|L3|L4'], 'stem': ['A', 'B', 'C|D']}
        refs = [('equal_split', 'Equal-split earnings benchmark', '#707070', 'x'), ('myerson', 'Myerson value', '#0072B2', '^'), ('position_value', 'Position value', '#AA3377', 'D'), ('balanced', 'Balanced outcome benchmark', '#00765D', '*')]
        fig, axes = plt.subplots(3, 2, figsize=(7.0, 5.4), sharey=True)
        fig.suptitle('Observed earnings and four allocation benchmarks', fontsize=11, y=0.985, weight='bold')
        fig.text(0.5, 0.935, 'Full map · rounds 13–24 · ten episodes per network', ha='center', fontsize=9)
        handles = [Line2D([], [], color='#242424', marker='o', ls='none', ms=4, label='Observed mean'), Line2D([], [], color='#242424', alpha=0.65, marker='o', ls='none', ms=2.5, label='Individual episode')]
        handles += [Line2D([], [], color=c, marker=m, ls='none', ms=5 if m == '*' else 4, label=label) for _, label, c, m in refs]
        fig.legend(handles=handles, loc='upper center', bbox_to_anchor=(0.5, 0.905), ncol=3, frameon=False, fontsize=9, columnspacing=1.0, handletextpad=0.5)
        for ax, net in zip(axes.flat, nets):
            for i, node_class in enumerate(classes[net]):
                group = episodes[episodes.network_id.eq(net) & episodes.node_class.eq(node_class)].sort_values('episode_uid')
                entry = summary[summary.network_id.eq(net) & summary.node_class.eq(node_class)].iloc[0]
                ax.scatter(i - 0.22 + np.linspace(-0.065, 0.065, len(group)), group.points_mean, color='#242424', s=9, alpha=0.65, linewidths=0, zorder=3)
                ax.plot(i - 0.22, entry.points_mean, 'o', color='#242424', ms=4, zorder=5)
                for point in group.itertuples():
                    coordinates.append(dict(figure='earnings_episode', network_id=net, knowledge='full_map', node_class=node_class, episode_uid=point.episode_uid, value=float(point.points_mean)))
                coordinates.append(dict(figure='earnings_mean', network_id=net, knowledge='full_map', node_class=node_class, value=float(entry.points_mean)))
                for offset, (field, label, colour, marker) in zip([0.04, 0.17, 0.3, 0.43], refs):
                    ax.plot(i + offset, entry[field], color=colour, marker=marker, ls='none', ms=6 if marker == '*' else 4.5, mew=0.8)
                    coordinates.append(dict(figure='earnings_reference', network_id=net, node_class=node_class, reference=field, value=float(entry[field])))
            labels = ['Leaves' if cl.startswith('L1') else cl.replace('|', ', ') for cl in classes[net]]
            ax.set(title=TITLES[net], xticks=np.arange(len(labels)) + 0.1, xticklabels=labels, xlim=(-0.5, len(labels) - 0.38), ylim=(-0.7, 25.2), yticks=[0, 6, 12, 18, 24])
            ax.title.set_fontsize(9)
            ax.tick_params(labelsize=9)
            ax.grid(axis='y', color='#dddddd', lw=0.45)
        fig.text(0.012, 0.44, 'Mean points per agent per round', rotation=90, va='center', fontsize=9)
        fig.subplots_adjust(left=0.085, right=0.99, top=0.755, bottom=0.075, hspace=0.62, wspace=0.22)
        save(fig, 'figure_2_earnings', 9)

    completed_links()

    earnings()


def _draw_06(ctx):

    from pathlib import Path
    from types import SimpleNamespace
    import shutil
    from matplotlib.font_manager import findfont
    jobdir=ctx.folder('render_jobs/job_06')
    inputs=ctx.output/'render_inputs';series_root=inputs/'main'
    REV=WORK=OUT=EDIT=SHORT=DEST=E=D=STAGE=PHASE=ROOT=C=PROJECT=RESULTS=FIGURES=jobdir
    I=inputs;SRC=inputs/'exploratory';FONT=FONTS=ctx.folder('render_fonts')
    SOURCE=series_root
    DATA=ctx.output/'planned/data'
    LINK_DATA=DATA/'completed_links';EARN_DATA=DATA/'section_6'
    options=SimpleNamespace(without_ranges=True,destination=str(jobdir))
    args=SimpleNamespace(variant='revised');REVISED=True
    font_path=Path(findfont('DejaVu Sans'))
    (jobdir/'figures').mkdir(exist_ok=True);(jobdir/'checks').mkdir(exist_ok=True)
    def _font(value):
        name=Path(value).name.lower()
        family='DejaVu Serif' if 'times' in name else 'DejaVu Sans'
        from matplotlib.font_manager import FontProperties
        return findfont(FontProperties(family=family,weight='bold' if 'bold' in name else 'normal'))
    def _relpath(value):
        value=Path(value).resolve()
        return value.relative_to(ctx.output) if value.is_relative_to(ctx.output) else value.relative_to(ctx.root)
    def _savefig(figure,path,**kwargs):
        from matplotlib.transforms import Bbox
        crop=json.loads((ctx.root/'configs/paper/figure_layout.json').read_text())['pdf_crops'].get(Path(path).stem,[0,0,0,0])
        if any(crop):
            left,bottom,right,top=crop;width,height=figure.get_size_inches()*72
            kwargs['bbox_inches']=Bbox.from_extents(left/72,bottom/72,(width-right)/72,(height-top)/72)
            kwargs['pad_inches']=0
        return figure.savefig(path,**kwargs)
    SOURCE=ctx.output/'planned'
    from pathlib import Path

    import csv

    import hashlib

    import json

    import os

    import xml.etree.ElementTree as ET

    import matplotlib

    matplotlib.use('Agg')

    import matplotlib.pyplot as plt

    from matplotlib.text import Text

    plt.rcParams.update({'font.family': 'DejaVu Sans', 'font.size': 10, 'axes.labelsize': 10, 'xtick.labelsize': 10, 'ytick.labelsize': 10, 'pdf.fonttype': 42, 'ps.fonttype': 42, 'svg.fonttype': 'none', 'svg.hashsalt': 'shorter-appendix-d-approved', 'axes.unicode_minus': True, 'axes.spines.top': False, 'axes.spines.right': False, 'axes.axisbelow': True, 'figure.facecolor': 'white'})

    def rows(path):
        with path.open(newline='') as stream:
            return list(csv.DictReader(stream))

    differences = rows(SOURCE / 'data/appendices/knowledge/power_use_differences.csv')

    effects = rows(SOURCE / 'data/section_6/effect_intervals.csv')

    networks = ['line3', 'line4', 'line5', 'star3', 'star4', 'stem']

    names = ['Three-node line', 'Four-node line', 'Five-node line', 'Three-leaf star', 'Four-leaf star', 'Stem']

    WIDTH, HEIGHT = (504, 245)

    fig = plt.figure(figsize=(WIDTH / 72, HEIGHT / 72), dpi=300)

    ax = fig.add_axes([108 / WIDTH, 51 / HEIGHT, (WIDTH - 108 - 9) / WIDTH, (HEIGHT - 42 - 51) / HEIGHT])

    ledger = []

    def interval(row, y, name, color, marker):
        center = float(row['difference'] if 'difference' in row else row['estimate'])
        low, high = (float(row['ci_low']), float(row['ci_high']))
        assert low <= center <= high
        obj = ax.errorbar(center, y, xerr=[[center - low], [high - center]], fmt=marker, color=color, capsize=2, ms=3.5, lw=1, zorder=5)
        observed_mean = float(obj[0].get_xdata()[0])
        observed_bounds = [float(value) for value in obj[2][0].get_segments()[0][:, 0]]
        assert observed_mean == center and all((abs(a - b) < 1e-15 for a, b in zip(observed_bounds, [low, high])))
        ledger.append({'network_id': name, 'source_row': row, 'mean': center, 'interval': [low, high], 'actual_artist_mean': observed_mean, 'actual_artist_interval': observed_bounds, 'display_y': y, 'color': color, 'marker': marker, 'marker_size_bp': 3.5})

    for i, network in enumerate(networks):
        found = [row for row in differences if row['window'] == 'primary' and row['network_id'] == network]
        assert len(found) == 1
        interval(found[0], i, network, '#242424', 'o')

    average = [row for row in effects if row['window'] == 'primary' and row['measure'] == 'H5_difference']

    assert len(average) == 1

    interval(average[0], 7.25, 'six_network_average', '#0072B2', 'D')

    ax.axvline(0, color='#707070', ls='--', lw=0.8)

    ax.axhline(6.1, color='#cccccc', lw=0.7)

    ax.set_xlim(-0.11, 0.36)

    ax.set_ylim(8.7, -0.8)

    ax.set_xticks([-0.1, 0, 0.1, 0.2, 0.3])

    ax.set_xticklabels(['−0.1', '0.0', '0.1', '0.2', '0.3'])

    ax.set_yticks(list(range(6)) + [7.25])

    labels = names + ['Average difference\nacross the six\nnetworks']

    ax.set_yticklabels(labels)

    ax.tick_params(axis='both', pad=3, length=3)

    ax.set_xlabel('Difference in mean\npower-use index', labelpad=5)

    ax.grid(axis='x', color='#dddddd', lw=0.5)

    title = fig.text(0.5, 1 - 4 / HEIGHT, 'Full map minus own links:\ndifferences in mean power-use index', ha='center', va='top', fontsize=10, linespacing=1.12)

    semantic = {'d5-title': title, 'd5-xlabel': ax.xaxis.label}

    for i, artist in enumerate(ax.get_xticklabels()):
        semantic[f'd5-tick-{i}'] = artist

    for i, artist in enumerate(ax.get_yticklabels()):
        semantic[f'd5-network-{i}'] = artist

    for name, artist in semantic.items():
        artist.set_gid(name)

    fig.canvas.draw()

    renderer = fig.canvas.get_renderer()

    geometry = []

    for artist in fig.findobj(Text):
        if not artist.get_visible() or not artist.get_text():
            continue
        box = artist.get_window_extent(renderer)
        bounds = [float(value * 72 / fig.dpi) for value in [box.x0, box.y0, box.x1, box.y1]]
        assert bounds[0] >= 0 and bounds[1] >= 0 and (bounds[2] <= WIDTH) and (bounds[3] <= HEIGHT), (artist.get_text(), bounds)
        assert artist.get_fontsize() >= 10
        geometry.append({'text': artist.get_text(), 'font_size_bp': artist.get_fontsize(), 'bounds_bp': bounds})

    yticks = ax.get_yticklabels()

    for first, second in zip(yticks, yticks[1:]):
        assert first.get_window_extent(renderer).y0 > second.get_window_extent(renderer).y1

    paths = []

    basename = 'figure_c1_knowledge_differences_full_width'

    for suffix in ['pdf', 'svg', 'png']:
        path = DEST / (basename + '.' + suffix)
        if suffix == 'pdf':
            _savefig(fig, path, metadata={'Title': 'Information-setting differences in mean power-use index', 'Author': 'Sambit Mukherjee', 'CreationDate': None, 'ModDate': None})
        else:
            _savefig(fig, path, dpi=300)
        paths.append(path)

    root = ET.parse(DEST / (basename + '.svg')).getroot()

    actual_texts = {}

    for node in root.iter():
        if node.attrib.get('id') in semantic:
            actual_texts[node.attrib['id']] = ' '.join((''.join(child.itertext()) for child in node.iter() if child.tag.endswith('text')))

    normalize = lambda value: ' '.join(value.split())

    assert {name: normalize(artist.get_text()) for name, artist in semantic.items()} == {name: normalize(value) for name, value in actual_texts.items()}

    plt.close(fig)

    record = {'plotting_values': ledger, 'width_bp': WIDTH, 'height_bp': HEIGHT, 'body_font_bp': 10, 'original_body_font_bp': 10, 'all_7_means_and_14_interval_endpoints_preserved': True, 'x_axis_limits': [-0.11, 0.36], 'x_axis_tick_labels': ['−0.1', '0.0', '0.1', '0.2', '0.3'], 'semantic_texts': {name: normalize(value) for name, value in actual_texts.items()}, 'text_geometry': geometry, 'files': {str(_relpath(path)): hashlib.sha256(path.read_bytes()).hexdigest() for path in paths}, 'new_statistics_or_resampling': False, 'paper_PDF_rebuilt': False}

    (EDIT / 'FIGURE_VALUE_AND_LAYOUT_LEDGER.json').write_text(json.dumps(record, indent=2) + '\n')

    print(json.dumps({'files': list(record['files']), 'width_bp': WIDTH, 'height_bp': HEIGHT, 'means_retained': len(ledger), 'interval_endpoints': 14, 'font_bp': 10, 'paper_PDF_rebuilt': False}, indent=2))


def _draw_07(ctx):

    from pathlib import Path
    from types import SimpleNamespace
    import shutil
    from matplotlib.font_manager import findfont
    jobdir=ctx.folder('render_jobs/job_07')
    inputs=ctx.output/'render_inputs';series_root=inputs/'main'
    REV=WORK=OUT=EDIT=SHORT=DEST=E=D=STAGE=PHASE=ROOT=C=PROJECT=RESULTS=FIGURES=jobdir
    I=inputs;SRC=inputs/'exploratory';FONT=FONTS=ctx.folder('render_fonts')
    SOURCE=series_root
    DATA=ctx.output/'planned/data'
    LINK_DATA=DATA/'completed_links';EARN_DATA=DATA/'section_6'
    options=SimpleNamespace(without_ranges=True,destination=str(jobdir))
    args=SimpleNamespace(variant='revised');REVISED=True
    font_path=Path(findfont('DejaVu Sans'))
    (jobdir/'figures').mkdir(exist_ok=True);(jobdir/'checks').mkdir(exist_ok=True)
    def _font(value):
        name=Path(value).name.lower()
        family='DejaVu Serif' if 'times' in name else 'DejaVu Sans'
        from matplotlib.font_manager import FontProperties
        return findfont(FontProperties(family=family,weight='bold' if 'bold' in name else 'normal'))
    def _relpath(value):
        value=Path(value).resolve()
        return value.relative_to(ctx.output) if value.is_relative_to(ctx.output) else value.relative_to(ctx.root)
    def _savefig(figure,path,**kwargs):
        from matplotlib.transforms import Bbox
        crop=json.loads((ctx.root/'configs/paper/figure_layout.json').read_text())['pdf_crops'].get(Path(path).stem,[0,0,0,0])
        if any(crop):
            left,bottom,right,top=crop;width,height=figure.get_size_inches()*72
            kwargs['bbox_inches']=Bbox.from_extents(left/72,bottom/72,(width-right)/72,(height-top)/72)
            kwargs['pad_inches']=0
        return figure.savefig(path,**kwargs)
    from pathlib import Path

    import os, json, csv, hashlib, math

    D.mkdir(exist_ok=True)

    for name in ['cache/matplotlib', 'cache/xdg', 'tmp']:
        (E / name).mkdir(parents=True, exist_ok=True)

    import matplotlib

    matplotlib.use('Agg')

    import matplotlib.pyplot as plt

    from matplotlib.font_manager import FontProperties

    from matplotlib.patches import Circle

    from matplotlib.text import Text

    plt.rcParams.update({'font.size': 9.5, 'pdf.fonttype': 42, 'ps.fonttype': 42, 'svg.fonttype': 'path', 'svg.hashsalt': 'combined-eight-network-allocation-atlas', 'axes.unicode_minus': False, 'figure.facecolor': 'white'})

    W, H = (504, 540)

    R = 9.75

    SCALE = 1.3

    atlas = json.loads((inputs / 'atlas_annotation_records.json').read_text())

    rows = list(csv.DictReader((inputs / 'atlas_class_values.csv').open()))

    assert len(rows) == 64

    names = {'pair': 'Pair', 'line3': 'Three-node line', 'line4': 'Four-node line', 'line5': 'Five-node line', 'star3': 'Three-leaf star', 'star4': 'Four-leaf star', 'stem': 'Stem', 'triangle': 'Triangle'}

    bench = ['equal_split', 'myerson', 'position_value', 'balanced']

    colors = dict(zip(bench, ['#0072B2', '#D55E00', '#009E73', '#CC79A7']))

    markers = dict(zip(bench, ['o', 's', 'D', '^']))

    legend = ['E: Equal-split earnings benchmark', 'M: Myerson value', 'P: Position value', 'B: Balanced outcome benchmark']

    fig = plt.figure(figsize=(W / 72, H / 72), dpi=180)

    artists = []

    ledger = []

    geometry = []

    covered = []

    panel_records = []

    def text(ax, x, y, value, kind, network=None, size=9.5, bold=False, **kwargs):
        t = ax.text(x, y, value, fontsize=size, fontweight='bold' if bold else 'normal', fontproperties=FontProperties(fname=_font(str(I / ('DejaVuSans-Bold.ttf' if bold else 'DejaVuSans.ttf'))), size=size), **kwargs)
        artists.append({'artist': t, 'kind': kind, 'network': network})
        return t

    cursor = H - 6

    heights = [87, 101, 130, 140]

    panels = atlas['panels_in_original_order']

    assert [p['panel'] for p in panels] == list('abcdefgh')

    for row, height in enumerate(heights):
        bottom = cursor - height
        row_graphheight = max((SCALE * (max((x[1] for x in p['positions_pt'].values())) - min((x[1] for x in p['positions_pt'].values()))) + 2 * R for p in panels[row * 2:row * 2 + 2]))
        for col in range(2):
            p = panels[row * 2 + col]
            n = p['network']
            left = 18 + 243 * col
            ax = fig.add_axes([left / W, bottom / H, 225 / W, height / H])
            ax.set(xlim=(0, 225), ylim=(0, height))
            ax.axis('off')
            title = text(ax, 112.5, height - 6, f"({p['panel']}) {names[n]}", 'title', n, size=10.5, bold=True, ha='center', va='center')
            xs = [x[0] for x in p['positions_pt'].values()]
            ys = [x[1] for x in p['positions_pt'].values()]
            cx = (min(xs) + max(xs)) / 2
            cy = (min(ys) + max(ys)) / 2
            graphheight = SCALE * (max(ys) - min(ys)) + 2 * R
            center_y = height - 18 - row_graphheight / 2
            pos = {node: (112.5 + SCALE * (xy[0] - cx), center_y + SCALE * (xy[1] - cy)) for node, xy in p['positions_pt'].items()}
            for a, b in p['edges']:
                ax.plot([pos[a][0], pos[b][0]], [pos[a][1], pos[b][1]], color='#303030', lw=1.2, zorder=1)
            for node, (x, y) in pos.items():
                ax.add_patch(Circle((x, y), R, facecolor='white', edgecolor='#303030', lw=1.1, zorder=2))
                text(ax, x, y, node, 'node', n, ha='center', va='center', zorder=3)
                geometry.append({'network': n, 'node': node, 'source_position': p['positions_pt'][node], 'position_within_panel_bp': [x, y], 'scale': SCALE, 'node_radius_bp': R})
            hy = height - 18 - row_graphheight - 10
            headers = [text(ax, 6, hy, 'Node class', 'header', n, bold=True, va='center'), text(ax, 80, hy, 'Benchmark allocations', 'header', n, bold=True, va='center')]
            row_artists = []
            for j, (c, members) in enumerate(p['classes'].items()):
                y = hy - 15 - j * 14
                groups = [g for g in atlas['annotations'] if g['network'] == n and g['node_class'] == c]
                assert groups
                value = '; '.join((g['label'] for g in groups))
                l = text(ax, 6, y, c.replace('|', ', '), 'class', n, va='center')
                v = text(ax, 80, y, value, 'allocations', n, va='center')
                row_artists.append((l, v))
                for g in groups:
                    ledger.append(dict(g))
                    for b in g['benchmarks']:
                        match = [r for r in rows if (r['network_id'], r['node_class'], r['benchmark']) == (n, c, b)]
                        assert len(match) == 1
                        r = match[0]
                        assert r['display_group_label'] == g['label'] and (r['defined'] == 'true') == g['defined'] and (json.loads(r['members']) == g['member_nodes'])
                        if g['defined']:
                            assert float(r['allocation']) == g['allocation']
                        else:
                            assert n == 'triangle' and b == 'balanced' and (r['allocation'] == '')
                        covered.append(r['provenance_id'])
            panel_records.append({'network': n, 'panel': p['panel'], 'edges': p['edges'], 'classes': p['classes'], 'bounds_bp': [left, bottom, left + 225, bottom + height], 'diagram_top_bp': bottom + center_y + graphheight / 2, 'diagram_bottom_bp': bottom + center_y - graphheight / 2, 'title_artist': title, 'header_artists': headers, 'row_artists': row_artists})
        cursor = bottom - 6

    assert bottom == 58 and len(geometry) == 30 and (sum((len(p['edges']) for p in panel_records)) == 24)

    assert len(covered) == 64 == len(set(covered))

    assert {g['annotation_id'] for g in ledger} == {g['annotation_id'] for g in atlas['annotations']} and len(ledger) == 47

    for g in ledger:
        assert g == next((a for a in atlas['annotations'] if a['annotation_id'] == g['annotation_id']))

    text(fig, 0.5, 45 / H, 'Allocations: points per agent per round', 'units', size=9.5, ha='center', va='center', transform=fig.transFigure)

    for k, b in enumerate(bench):
        x = 22 if k in [0, 2] else 260
        y = 26 if k in [0, 1] else 10
        fig.add_artist(plt.Line2D([x / W], [y / H], transform=fig.transFigure, marker=markers[b], color=colors[b], linestyle='None', markersize=5))
        text(fig, (x + 10) / W, y / H, legend[k], 'legend', size=9.4, va='center', transform=fig.transFigure)

    fig.canvas.draw()

    renderer = fig.canvas.get_renderer()

    texts = []

    def bounds(t):
        b = t.get_window_extent(renderer)
        return [float(v * 72 / fig.dpi) for v in [b.x0, b.y0, b.x1, b.y1]]

    for r in artists:
        t = r['artist']
        b = bounds(t)
        assert b[0] >= 0 and b[1] >= 0 and (b[2] <= W) and (b[3] <= H), (t.get_text(), b)
        assert t.get_fontsize() >= 9.4
        texts.append({k: v for k, v in r.items() if k != 'artist'} | {'text': t.get_text(), 'font_size_bp': t.get_fontsize(), 'bounds_bp': b})

    for p in panel_records:
        assert bounds(p['title_artist'])[1] >= p['diagram_top_bp'] + 3
        assert all((bounds(t)[3] <= p['diagram_bottom_bp'] - 3 for t in p['header_artists']))
        for l, v in p['row_artists']:
            assert bounds(l)[2] + 1 <= bounds(v)[0], (p['network'], 'horizontal overlap')
        for a, b in zip(p['row_artists'], p['row_artists'][1:]):
            assert min((bounds(t)[1] for t in a)) > max((bounds(t)[3] for t in b)) + 2
        assert min((bounds(t)[1] for t in p['row_artists'][-1])) >= p['bounds_bp'][1] + 3
        for k in ['title_artist', 'header_artists', 'row_artists']:
            p.pop(k)

    asset = 'H1_H2_allocation_atlas_combined'

    paths = []

    for suffix in ['pdf', 'svg', 'png']:
        p = D / f'{asset}.{suffix}'
        meta = {'Title': 'Allocation benchmarks across eight study networks', 'Author': 'Sambit Mukherjee', 'CreationDate': None, 'ModDate': None} if suffix == 'pdf' else {'Creator': 'Combined allocation atlas; frozen input values', 'Date': None} if suffix == 'svg' else {'Software': 'Combined allocation atlas; frozen input values'}
        _savefig(fig, p, format=suffix, dpi=180, facecolor='white', metadata=meta)
        paths.append(p)

    plt.close(fig)

    record = {'passed': True, 'width_bp': W, 'height_bp': H, 'panels': panel_records, 'original_uniform_diagram_scale_preserved': SCALE, 'original_node_radius_bp_preserved': R, 'node_geometry': geometry, 'allocation_annotations': ledger, 'all_64_source_rows_covered': covered, 'all_47_display_groups_preserved': True, 'all_30_nodes_and_24_edges_preserved': True, 'all_text_in_canvas': True, 'no_table_label_or_vertical_row_overlap': True, 'text': texts, 'minimum_font_bp': min((t['font_size_bp'] for t in texts)), 'single_shared_legend': legend, 'font_sizes_unchanged': True, 'files': {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}, 'new_statistics_or_resampling': False, 'paper_PDF_rebuilt': False}

    (E / 'ATLAS_LEDGER_AND_LAYOUT.json').write_text(json.dumps(record, ensure_ascii=False, indent=2) + '\n')

    print(json.dumps({'width_bp': W, 'height_bp': H, 'panels': 8, 'nodes': 30, 'edges': 24, 'allocation_cells': 64, 'display_groups': 47, 'minimum_font_bp': record['minimum_font_bp'], 'paper_PDF_rebuilt': False}))


def _draw_08(ctx):

    from pathlib import Path
    from types import SimpleNamespace
    import shutil
    from matplotlib.font_manager import findfont
    jobdir=ctx.folder('render_jobs/job_08')
    inputs=ctx.output/'render_inputs';series_root=inputs/'exploratory'
    REV=WORK=OUT=EDIT=SHORT=DEST=E=D=STAGE=PHASE=ROOT=C=PROJECT=RESULTS=FIGURES=jobdir
    I=inputs;SRC=inputs/'exploratory';FONT=FONTS=ctx.folder('render_fonts')
    SOURCE=series_root
    DATA=ctx.output/'planned/data'
    LINK_DATA=DATA/'completed_links';EARN_DATA=DATA/'section_6'
    options=SimpleNamespace(without_ranges=True,destination=str(jobdir))
    args=SimpleNamespace(variant='revised');REVISED=True
    font_path=Path(findfont('DejaVu Sans'))
    (jobdir/'figures').mkdir(exist_ok=True);(jobdir/'checks').mkdir(exist_ok=True)
    def _font(value):
        name=Path(value).name.lower()
        family='DejaVu Serif' if 'times' in name else 'DejaVu Sans'
        from matplotlib.font_manager import FontProperties
        return findfont(FontProperties(family=family,weight='bold' if 'bold' in name else 'normal'))
    def _relpath(value):
        value=Path(value).resolve()
        return value.relative_to(ctx.output) if value.is_relative_to(ctx.output) else value.relative_to(ctx.root)
    def _savefig(figure,path,**kwargs):
        from matplotlib.transforms import Bbox
        crop=json.loads((ctx.root/'configs/paper/figure_layout.json').read_text())['pdf_crops'].get(Path(path).stem,[0,0,0,0])
        if any(crop):
            left,bottom,right,top=crop;width,height=figure.get_size_inches()*72
            kwargs['bbox_inches']=Bbox.from_extents(left/72,bottom/72,(width-right)/72,(height-top)/72)
            kwargs['pad_inches']=0
        return figure.savefig(path,**kwargs)
    from pathlib import Path

    import csv

    import hashlib

    import json

    import os

    import matplotlib

    matplotlib.use('Agg')

    import matplotlib.pyplot as plt

    from matplotlib.font_manager import FontProperties

    from matplotlib.patches import Rectangle

    from matplotlib.text import Text

    from matplotlib.ticker import MaxNLocator

    import numpy as np

    NETS = ['line3', 'line4', 'line5', 'pair', 'star3', 'star4', 'stem', 'triangle']

    NAMES = dict(zip(NETS, ['Three-node line', 'Four-node line', 'Five-node line', 'Pair', 'Three-leaf star', 'Four-leaf star', 'Stem', 'Triangle']))

    BENCH = ['equal_split', 'myerson', 'position_value', 'balanced']

    COMPS = ['equal_split', 'position_value', 'balanced']

    SHORT = dict(zip(BENCH, ['Equal split', 'Myerson', 'Position value', 'Balanced outcome']))

    COLORS = dict(zip(BENCH, ['#0072B2', '#D55E00', '#009E73', '#CC79A7']))

    MARKERS = dict(zip(BENCH, ['o', 's', 'D', '^']))

    BASE = 'full_map__primary__equal_class__all'

    plt.rcParams.update({'font.size': 9.5, 'axes.labelsize': 9.5, 'axes.titlesize': 10.5, 'xtick.labelsize': 9, 'ytick.labelsize': 9.5, 'legend.fontsize': 9.5, 'pdf.fonttype': 42, 'ps.fonttype': 42, 'svg.fonttype': 'path', 'svg.hashsalt': 'shorter-appendix-e-approved', 'axes.spines.top': False, 'axes.spines.right': False, 'axes.unicode_minus': False})

    COORDS = []

    FIGURES = []

    def rows(name):
        with (SRC / (name + '.csv')).open(newline='') as f:
            return list(csv.DictReader(f))

    def fmt(v):
        return f'{float(v):.3f}'

    def save(fig, name):
        for t in fig.findobj(Text):
            font = SRC / ('DejaVuSans-Bold.ttf' if t.get_fontweight() in ('bold', 'semibold', 700) else 'DejaVuSans.ttf')
            t.set_fontproperties(FontProperties(fname=_font(str(font)), size=t.get_fontsize()))
        fig.canvas.draw()
        renderer = fig.canvas.get_renderer()
        W, H = fig.canvas.get_width_height()
        text = []
        for t in fig.findobj(Text):
            if not t.get_visible() or not t.get_text():
                continue
            box = t.get_window_extent(renderer)
            assert t.get_fontsize() >= 9, (name, 'font', t.get_text())
            assert box.x0 >= -0.75 and box.y0 >= -0.75 and (box.x1 <= W + 0.75) and (box.y1 <= H + 0.75), (name, 'crop', t.get_text(), list(box.bounds), (W, H))
            text.append({'text': t.get_text(), 'font_pt': t.get_fontsize(), 'bounds_px': list(box.bounds)})
        for ext in ['pdf', 'svg', 'png']:
            meta = {'Creator': 'Approved shorter Appendix E; frozen result coordinates', 'CreationDate': None, 'ModDate': None} if ext == 'pdf' else {'Creator': 'Approved shorter Appendix E; frozen result coordinates', 'Date': None} if ext == 'svg' else {'Software': 'Approved shorter Appendix E'}
            _savefig(fig, DEST / (name + '.' + ext), format=ext, facecolor='white', dpi=180, metadata=meta)
        FIGURES.append({'asset': name, 'width_pt': fig.get_figwidth() * 72, 'height_pt': fig.get_figheight() * 72, 'minimum_font_pt': min((t['font_pt'] for t in text)), 'all_visible_text_in_canvas': True, 'text': text})
        plt.close(fig)

    contrasts = rows('contrasts')

    def contrast(config, b):
        return next((r for r in contrasts if r['configuration_id'] == config and r['comparator'] == b))

    def delta(ax, r, y, asset):
        b = r['comparator']
        x = float(r['difference'])
        lo = float(r['ci_low'])
        hi = float(r['ci_high'])
        artists = ax.errorbar(x, y, xerr=[[x - lo], [hi - x]], fmt=MARKERS[b], color=COLORS[b], markersize=4.5, elinewidth=1.2, capsize=2, capthick=1)
        segment = artists[2][0].get_segments()[0]
        assert float(artists[0].get_xdata()[0]) == x and np.allclose(segment[:, 0], [lo, hi], rtol=0, atol=1e-14)
        COORDS.append({'asset': asset, 'source_row': r['provenance_id'], 'x': x, 'interval': [float(z) for z in segment[:, 0]], 'source_interval': [lo, hi], 'comparator': b, 'y': y})

    scopes = ['all'] + ['omit_' + n for n in NETS if n != 'triangle']

    selected = [contrast('full_map__primary__equal_class__' + s, b) for b in COMPS for s in scopes]

    limits = (min(0, min((float(r['ci_low']) for r in selected))) - 0.2, max((float(r['ci_high']) for r in selected)) + 0.2)

    fig, axes = plt.subplots(1, 3, figsize=(7, 3.55), sharex=True, sharey=True, dpi=144)

    fig.subplots_adjust(left=0.237, right=0.985, bottom=0.19, top=0.83, wspace=0.21)

    for ax, b in zip(axes, COMPS):
        for y, s in enumerate(scopes):
            delta(ax, contrast('full_map__primary__equal_class__' + s, b), y, 'H5_network_omissions')
        ax.set_yticks(range(8), ['All seven networks'] + ['Omit ' + NAMES[n].lower() for n in NETS if n != 'triangle'])
        ax.set_ylim(7.55, -0.55)
        ax.set_xlim(limits)
        ax.axvline(0, color='#666666', lw=0.9, ls='--', zorder=0)
        ax.grid(axis='x', color='#ededed', lw=0.7)
        ax.set_axisbelow(True)
        ax.tick_params(axis='y', length=0)
        ax.xaxis.set_major_locator(MaxNLocator(nbins=4, steps=[1, 2, 2.5, 5, 10]))
        ax.set_xticks([x for x in ax.get_xticks() if limits[0] <= x <= limits[1]])
        ax.set_title(SHORT[b] + '\nminus Myerson', fontweight='bold', fontsize=10)

    fig.text(0.61, 0.065, 'RMSE difference (points per agent per round)', ha='center', fontsize=9.5)

    save(fig, 'H5_network_omissions')

    contrib = rows('network_contributions')

    selected = [r for r in contrib if r['configuration_id'] == BASE]

    ns = [n for n in NETS if n != 'triangle']

    extent = max((abs(float(r['weighted_squared_error_difference'])) for r in selected))

    fig, axes = plt.subplots(1, 3, figsize=(7, 3.2), sharex=True, sharey=True, dpi=144)

    fig.subplots_adjust(left=0.217, right=0.985, bottom=0.19, top=0.815, wspace=0.21)

    for ax, b in zip(axes, COMPS):
        for y, n in enumerate(ns):
            r = next((r for r in selected if r['network_id'] == n and r['comparator'] == b))
            x = float(r['weighted_squared_error_difference'])
            bar = ax.barh(y, x, height=0.58, color=COLORS[b], alpha=0.8)
            ax.plot(x, y, MARKERS[b], color=COLORS[b], markersize=3.7)
            assert float(bar.patches[0].get_width()) == x
            COORDS.append({'asset': 'H6_MSE_contributions', 'source_row': r['provenance_id'], 'x': x, 'comparator': b, 'y': y})
            if x == 0:
                ax.text(0.35, y, '0.000', va='center', fontsize=9)
        ax.set_yticks(range(7), [NAMES[n] for n in ns])
        ax.set_ylim(6.55, -0.55)
        ax.axvline(0, color='#666666', lw=0.9)
        ax.grid(axis='x', color='#ededed', lw=0.7)
        ax.set_axisbelow(True)
        ax.tick_params(axis='y', length=0)
        ax.set_title(SHORT[b] + '\nminus Myerson', fontweight='bold', fontsize=10)
        ax.set_xlim(min(0, min((float(r['weighted_squared_error_difference']) for r in selected))) - 0.65, extent * 1.07)
        ax.xaxis.set_major_locator(MaxNLocator(nbins=4, steps=[1, 2, 2.5, 5, 10]))
        low, high = ax.get_xlim()
        ax.set_xticks([x for x in ax.get_xticks() if low <= x <= high])

    fig.text(0.6, 0.065, 'Network contribution to MSE difference (squared points)', ha='center', fontsize=9.5)

    save(fig, 'H6_MSE_contributions')

    ordering = rows('ordering')

    primary = [r for r in ordering if (r['information_setting'], r['window']) == ('full_map', 'primary')]

    fig = plt.figure(figsize=(7, 5.1), dpi=144)

    ax = fig.add_axes([0.265, 0.035, 0.72, 0.86])

    ax.set_xlim(-0.5, 3.5)

    ax.set_ylim(7.5, -0.7)

    ax.axis('off')

    for j, b in enumerate(BENCH):
        ax.text(j, -0.68, SHORT[b].replace(' ', '\n', 1), ha='center', va='bottom', fontsize=9.5, fontweight='bold', color=COLORS[b])
        ax.plot(j, -0.46, MARKERS[b], color=COLORS[b], markersize=4, clip_on=False)

    for i, n in enumerate(NETS):
        nclass = next((r for r in primary if r['network_id'] == n))['n_classes']
        ax.text(-0.56, i, NAMES[n] + '\n' + nclass + ' node class' + ('es' if nclass != '1' else ''), ha='right', va='center', fontsize=9.5)
        for j, b in enumerate(BENCH):
            r = next((r for r in primary if (r['network_id'], r['benchmark']) == (n, b)))
            status = r['point_status']
            ax.add_patch(Rectangle((j - 0.49, i - 0.48), 0.98, 0.96, facecolor='#f7f7f7' if status == 'defined' else '#eaeaea', edgecolor='white'))
            if status == 'missing_benchmark':
                text = 'not defined\nempty core'
            elif status == 'no_class_pairs':
                text = 'not assessable\none node class\n0 class pairs'
            else:
                top = 'τ ' + fmt(r['tau_b']) if status == 'defined' else 'undefined'
                text = top + '\nC/R ' + r['concordant'] + '/' + r['reversed'] + '\nTb/To/T2 ' + r['benchmark_only_tie'] + '/' + r['observed_only_tie'] + '/' + r['both_tied']
            artist = ax.text(j, i, text, ha='center', va='center', fontsize=9, linespacing=1.35)
            COORDS.append({'asset': 'H8_ordering', 'source_row': r['provenance_id'], 'row': i, 'column': j, 'display_text': text, 'point_status': status})
            fig.canvas.draw()
            box = artist.get_window_extent(fig.canvas.get_renderer())
            bounds = ax.transData.transform([[j - 0.49, i - 0.48], [j + 0.49, i + 0.48]])
            assert box.x0 >= bounds[0, 0] and box.x1 <= bounds[1, 0] and (box.y0 >= bounds[1, 1]) and (box.y1 <= bounds[0, 1]), (n, b, 'cell overflow')

    save(fig, 'H8_ordering')

    focal = rows('focal_indices')

    foci = ['line4', 'stem', 'line3', 'line5', 'star3', 'star4']

    ys = [0.55, 1.55, 3.95, 4.95, 5.95, 6.95]

    fig, axes = plt.subplots(1, 2, figsize=(7, 4.25), sharex=True, sharey=True, dpi=144)

    fig.subplots_adjust(left=0.26, right=0.985, bottom=0.2, top=0.83, wspace=0.2)

    for ax, window in zip(axes, ['primary', 'no_last']):
        for n, y in zip(foci, ys):
            for setting, off, marker, color, fill in [('full_map', -0.16, 'o', '#111111', '#111111'), ('own_links', 0.16, 's', '#666666', 'white')]:
                r = next((r for r in focal if (r['network_id'], r['information_setting'], r['window']) == (n, setting, window)))
                x = float(r['power_use'])
                lo = float(r['ci_low'])
                hi = float(r['ci_high'])
                artists = ax.errorbar(x, y + off, xerr=[[x - lo], [hi - x]], fmt=marker, color=color, markerfacecolor=fill, markersize=4.5, elinewidth=1, capsize=2)
                segment = artists[2][0].get_segments()[0]
                assert float(artists[0].get_xdata()[0]) == x and np.allclose(segment[:, 0], [lo, hi], rtol=0, atol=1e-14)
                COORDS.append({'asset': 'H9_matching_and_indices', 'source_row': r['provenance_id'], 'x': x, 'interval': [float(z) for z in segment[:, 0]], 'source_interval': [lo, hi], 'window': window, 'information_setting': setting, 'y': y + off})
        ax.set_yticks(ys, [NAMES[n] + ' (' + next((r for r in focal if r['network_id'] == n))['node_class'].replace('|', '/') + ')' for n in foci])
        ax.set_ylim(7.5, -1.3)
        ax.set_xlim(-0.09, 1.05)
        ax.set_xticks(np.arange(0, 1.01, 0.2))
        ax.text(-0.065, -0.95, 'Perfect matching\navailable', fontsize=9.5, fontweight='bold', va='top')
        ax.text(-0.065, 2.4, 'At least one position\nmust remain unmatched', fontsize=9.5, fontweight='bold', va='top')
        ax.axvline(0, color='#888888', lw=0.9, ls='--')
        ax.axvline(1, color='#888888', lw=0.9, ls=':')
        ax.grid(axis='x', color='#ededed', lw=0.7)
        ax.set_axisbelow(True)
        ax.tick_params(axis='y', length=0)
        ax.set_title('Rounds 13–24' if window == 'primary' else 'Rounds 13–23', loc='left', fontweight='bold')

    fig.text(0.62, 0.055, 'Original focal index U = (X − 12)/(b − 12)\n(dimensionless; 0 and 1 are allocation anchors)', ha='center', fontsize=9.5)

    handles = [plt.Line2D([], [], color='#111111', marker='o', ls='-', markersize=4.5, label='Full-map information'), plt.Line2D([], [], color='#666666', marker='s', markerfacecolor='white', ls='-', markersize=4.5, label='Own-links information')]

    fig.legend(handles=handles, loc='upper center', bbox_to_anchor=(0.62, 0.99), ncol=2, frameon=False, fontsize=9.5)

    save(fig, 'H9_matching_and_indices')


def _draw_09(ctx):

    from pathlib import Path
    from types import SimpleNamespace
    import shutil
    from matplotlib.font_manager import findfont
    jobdir=ctx.folder('render_jobs/job_09')
    inputs=ctx.output/'render_inputs';series_root=inputs/'exploratory'
    REV=WORK=OUT=EDIT=SHORT=DEST=E=D=STAGE=PHASE=ROOT=C=PROJECT=RESULTS=FIGURES=jobdir
    I=inputs;SRC=inputs/'exploratory';FONT=FONTS=ctx.folder('render_fonts')
    SOURCE=series_root
    DATA=ctx.output/'planned/data'
    LINK_DATA=DATA/'completed_links';EARN_DATA=DATA/'section_6'
    options=SimpleNamespace(without_ranges=True,destination=str(jobdir))
    args=SimpleNamespace(variant='revised');REVISED=True
    font_path=Path(findfont('DejaVu Sans'))
    (jobdir/'figures').mkdir(exist_ok=True);(jobdir/'checks').mkdir(exist_ok=True)
    def _font(value):
        name=Path(value).name.lower()
        family='DejaVu Serif' if 'times' in name else 'DejaVu Sans'
        from matplotlib.font_manager import FontProperties
        return findfont(FontProperties(family=family,weight='bold' if 'bold' in name else 'normal'))
    def _relpath(value):
        value=Path(value).resolve()
        return value.relative_to(ctx.output) if value.is_relative_to(ctx.output) else value.relative_to(ctx.root)
    def _savefig(figure,path,**kwargs):
        from matplotlib.transforms import Bbox
        crop=json.loads((ctx.root/'configs/paper/figure_layout.json').read_text())['pdf_crops'].get(Path(path).stem,[0,0,0,0])
        if any(crop):
            left,bottom,right,top=crop;width,height=figure.get_size_inches()*72
            kwargs['bbox_inches']=Bbox.from_extents(left/72,bottom/72,(width-right)/72,(height-top)/72)
            kwargs['pad_inches']=0
        return figure.savefig(path,**kwargs)
    from pathlib import Path

    import csv

    import json

    import os

    BASE = EDIT.parent.parent

    for directory in ('cache/matplotlib', 'cache/xdg', 'tmp'):
        (EDIT / directory).mkdir(parents=True, exist_ok=True)

    import matplotlib

    matplotlib.use('Agg')

    import matplotlib.pyplot as plt

    from matplotlib.font_manager import FontProperties

    from matplotlib.text import Text

    import numpy as np

    with (SRC / 'focal_indices.csv').open(newline='') as stream:
        all_rows = list(csv.DictReader(stream))

    rows = [r for r in all_rows if r['information_setting'] == 'full_map' and r['window'] == 'primary']

    assert len(rows) == 6

    order = ['line4', 'stem', 'line3', 'line5', 'star3', 'star4']

    names = dict(zip(order, ['Four-node line (B/C)', 'Stem (B)', 'Three-node line (B)', 'Five-node line (B/D)', 'Three-leaf star (H)', 'Four-leaf star (H)']))

    plt.rcParams.update({'font.size': 10, 'axes.labelsize': 10, 'xtick.labelsize': 10, 'ytick.labelsize': 10, 'pdf.fonttype': 42, 'ps.fonttype': 42, 'svg.fonttype': 'path', 'svg.hashsalt': 'even-shorter-appendix-e-primary', 'axes.spines.top': False, 'axes.spines.right': False, 'axes.unicode_minus': False})

    fig, ax = plt.subplots(figsize=(238.5 / 72, 4), dpi=180)

    fig.subplots_adjust(left=0.5, right=0.975, bottom=0.2, top=0.85)

    ys = [0.55, 1.55, 4.05, 5.05, 6.05, 7.05]

    points = []

    for name, y in zip(order, ys):
        row = next((r for r in rows if r['network_id'] == name))
        x, low, high = [float(row[key]) for key in ('power_use', 'ci_low', 'ci_high')]
        drawn = ax.errorbar(x, y, xerr=[[x - low], [high - x]], fmt='o', color='#111111', markerfacecolor='#111111', markersize=4.5, elinewidth=1, capsize=2)
        actual_interval = drawn[2][0].get_segments()[0][:, 0]
        pass
        assert float(drawn[0].get_xdata()[0]) == x
        assert np.allclose(actual_interval, [low, high], rtol=0, atol=1e-14)
        pass
        assert row['n_episodes'] == '10'
        points.append({'source_row': row['provenance_id'], 'network_id': name, 'class': row['node_class'], 'n_episodes': 10, 'information_setting': 'full_map', 'window': 'primary', 'x': x, 'source_interval': [low, high], 'plotted_interval': actual_interval.tolist(), 'matches_original_point_and_interval': True})

    ax.set_yticks(ys, [names[name] for name in order])

    ax.set_ylim(7.65, -1.65)

    ax.set_xlim(-0.06, 1.04)

    ax.set_xticks([0, 0.5, 1])

    ax.tick_params(axis='y', length=0)

    ax.axvline(0, color='#888888', linewidth=0.9, linestyle='--')

    ax.axvline(1, color='#888888', linewidth=0.9, linestyle=':')

    ax.grid(axis='x', color='#ededed', linewidth=0.7)

    ax.set_axisbelow(True)

    fig.text(0.5, 0.97, 'Full-map information, rounds 13–24', ha='center', va='top', fontsize=10, fontweight='bold')

    for y, text in [(-1.25, 'Perfect matching\navailable'), (2.3, 'At least one position\nmust remain unmatched')]:
        figure_y = fig.transFigure.inverted().transform(ax.transData.transform((0, y)))[1]
        fig.text(0.02, figure_y, text, ha='left', va='top', fontsize=10, fontweight='bold', bbox={'facecolor': 'white', 'edgecolor': 'none', 'pad': 0.1})

    fig.text(0.5, 0.055, 'Power-use index U = (X - 12)/(b - 12)\n0: equal split; 1: balanced outcome', ha='center', va='bottom', fontsize=10)

    for text in fig.findobj(Text):
        font_name = 'DejaVuSans-Bold.ttf' if text.get_fontweight() in ('bold', 'semibold', 700) else 'DejaVuSans.ttf'
        text.set_fontproperties(FontProperties(fname=_font(str(SRC / font_name)), size=text.get_fontsize()))

    fig.canvas.draw()

    renderer = fig.canvas.get_renderer()

    width, height = fig.canvas.get_width_height()

    text_boxes = []

    for text in fig.findobj(Text):
        if not text.get_visible() or not text.get_text():
            continue
        box = text.get_window_extent(renderer)
        assert text.get_fontsize() >= 10
        assert box.x0 >= 0 and box.y0 >= 0 and (box.x1 <= width) and (box.y1 <= height), (text.get_text(), list(box.bounds), width, height)
        text_boxes.append({'text': text.get_text(), 'font_pt': text.get_fontsize(), 'bounds_px': list(box.bounds)})

    asset = 'E_primary_focal_indices'

    for extension in ('pdf', 'png', 'svg'):
        if extension == 'pdf':
            metadata = {'Creator': 'Approved Appendix E primary-view selection; frozen coordinates', 'CreationDate': None, 'ModDate': None}
        elif extension == 'svg':
            metadata = {'Creator': 'Approved Appendix E primary-view selection; frozen coordinates', 'Date': None}
        else:
            metadata = {'Software': 'Approved Appendix E primary-view selection'}
        _savefig(fig, DEST / f'{asset}.{extension}', format=extension, facecolor='white', dpi=220, metadata=metadata)

    plt.close(fig)

    (EDIT / 'FIGURE_COORDINATES.json').write_text(json.dumps(points, indent=2) + '\n')

    (EDIT / 'FIGURE_LAYOUT_CHECKS.json').write_text(json.dumps({'asset': asset, 'width_bp': 238.5, 'height_bp': 288, 'point_count': len(points), 'all_six_match_original': True, 'minimum_font_pt': min((t['font_pt'] for t in text_boxes)), 'all_visible_text_within_canvas': True, 'text': text_boxes, 'paper_pdf_built': False}, ensure_ascii=False, indent=2) + '\n')

    print('Rendered six primary points with unchanged intervals; 238.5 bp width, minimum 10 pt labels.')


def _draw_10(ctx):

    from pathlib import Path
    from types import SimpleNamespace
    import shutil
    from matplotlib.font_manager import findfont
    jobdir=ctx.folder('render_jobs/job_10')
    inputs=ctx.output/'render_inputs';series_root=inputs/'dynamics'
    REV=WORK=OUT=EDIT=SHORT=DEST=E=D=STAGE=PHASE=ROOT=C=PROJECT=RESULTS=FIGURES=jobdir
    I=inputs;SRC=inputs/'exploratory';FONT=FONTS=ctx.folder('render_fonts')
    SOURCE=series_root
    DATA=ctx.output/'planned/data'
    LINK_DATA=DATA/'completed_links';EARN_DATA=DATA/'section_6'
    options=SimpleNamespace(without_ranges=True,destination=str(jobdir))
    args=SimpleNamespace(variant='revised');REVISED=True
    font_path=Path(findfont('DejaVu Sans'))
    (jobdir/'figures').mkdir(exist_ok=True);(jobdir/'checks').mkdir(exist_ok=True)
    def _font(value):
        name=Path(value).name.lower()
        family='DejaVu Serif' if 'times' in name else 'DejaVu Sans'
        from matplotlib.font_manager import FontProperties
        return findfont(FontProperties(family=family,weight='bold' if 'bold' in name else 'normal'))
    def _relpath(value):
        value=Path(value).resolve()
        return value.relative_to(ctx.output) if value.is_relative_to(ctx.output) else value.relative_to(ctx.root)
    def _savefig(figure,path,**kwargs):
        from matplotlib.transforms import Bbox
        crop=json.loads((ctx.root/'configs/paper/figure_layout.json').read_text())['pdf_crops'].get(Path(path).stem,[0,0,0,0])
        if any(crop):
            left,bottom,right,top=crop;width,height=figure.get_size_inches()*72
            kwargs['bbox_inches']=Bbox.from_extents(left/72,bottom/72,(width-right)/72,(height-top)/72)
            kwargs['pad_inches']=0
        return figure.savefig(path,**kwargs)
    from pathlib import Path

    from collections import Counter

    import csv

    import json

    import os

    import matplotlib

    matplotlib.use('Agg')

    import matplotlib.pyplot as plt

    from matplotlib.font_manager import FontProperties

    from matplotlib.lines import Line2D

    from matplotlib.patches import Patch

    from matplotlib.text import Text

    import numpy as np

    with (series_root / 'plotted_series.csv').open(newline='') as f:
        ROWS = list(csv.DictReader(f))

    SETTINGS = ['full_map', 'own_links']

    SNAMES = {'full_map': 'Full-map information', 'own_links': 'Own-links information'}

    NAMES = {'pair': 'Pair', 'line3': 'Three-node line', 'line4': 'Four-node line', 'line5': 'Five-node line', 'star3': 'Three-leaf star', 'star4': 'Four-leaf star', 'stem': 'Stem', 'triangle': 'Triangle'}

    NETS = list(dict.fromkeys((r['network_id'] for r in ROWS if r['figure_id'] == 'figure_earnings_full_map')))

    COLORS = ['#0072B2', '#D55E00', '#009E73', '#CC79A7']

    STYLES = ['-', '--', '-.', ':']

    MARKERS = ['o', 's', '^', 'D']

    plt.rcParams.update({'font.family': 'DejaVu Serif', 'font.size': 10, 'axes.titlesize': 10, 'axes.labelsize': 9.5, 'xtick.labelsize': 9, 'ytick.labelsize': 9, 'legend.fontsize': 9, 'pdf.fonttype': 42, 'ps.fonttype': 42, 'svg.fonttype': 'path', 'svg.hashsalt': 'even-shorter-appendix-f-approved', 'axes.unicode_minus': False, 'axes.spines.top': False, 'axes.spines.right': False, 'lines.linewidth': 1.1})

    LEDGER = []

    LAYOUT = []

    def number(v):
        return float(v) if v != '' else np.nan

    def select(fid, **criteria):
        return [r for r in ROWS if r['figure_id'] == fid and all((r[k] == v for k, v in criteria.items()))]

    def rowkey(r):
        return (r['figure_id'], r['panel'], r['layer'], r['estimate_id'], r['episode_index'], r['amount'])

    def keep(asset, r, actual_value, actual_ci=None):
        expected = number(r['display_value'])
        assert np.isnan(actual_value) and np.isnan(expected) or actual_value == expected, (asset, rowkey(r), 'point')
        if actual_ci is not None:
            for actual, field in zip(actual_ci, ['ci_low', 'ci_high']):
                v = number(r[field])
                assert np.isnan(actual) and np.isnan(v) or actual == v, (asset, rowkey(r), field)
        LEDGER.append({'asset': asset, 'source_key': list(rowkey(r)), 'source_row': r.copy(), 'actual_value': None if np.isnan(actual_value) else float(actual_value), 'actual_interval': None if actual_ci is None else [None if np.isnan(x) else float(x) for x in actual_ci]})

    def save(fig, asset):
        for t in fig.findobj(Text):
            font = FONTS / ('Times-Bold.ttf' if t.get_fontweight() in ('bold', 'semibold', 700) else 'Times-Regular.ttf')
            t.set_fontproperties(FontProperties(fname=_font(str(font)), size=t.get_fontsize()))
        fig.canvas.draw()
        renderer = fig.canvas.get_renderer()
        W, H = fig.canvas.get_width_height()
        texts = []
        for t in fig.findobj(Text):
            if not t.get_visible() or not t.get_text():
                continue
            b = t.get_window_extent(renderer)
            assert t.get_fontsize() >= 9, (asset, 'font', t.get_text(), t.get_fontsize())
            assert b.x0 >= -0.75 and b.y0 >= -0.75 and (b.x1 <= W + 0.75) and (b.y1 <= H + 0.75), (asset, 'crop', t.get_text(), list(b.bounds), (W, H))
            texts.append({'text': t.get_text(), 'font_pt': t.get_fontsize(), 'bounds_px': list(b.bounds)})
        for ext in ['pdf', 'svg', 'png']:
            path = DEST / (asset + '.' + ext)
            assert path.resolve().is_relative_to(ROOT)
            meta = {'Creator': 'Approved even-shorter Appendix F; frozen display values', 'CreationDate': None, 'ModDate': None} if ext == 'pdf' else {'Creator': 'Approved even-shorter Appendix F; frozen display values', 'Date': None} if ext == 'svg' else {'Software': 'Approved even-shorter Appendix F'}
            _savefig(fig, path, format=ext, dpi=180, facecolor='white', metadata=meta)
        LAYOUT.append({'asset': asset, 'width_pt': fig.get_figwidth() * 72, 'height_pt': fig.get_figheight() * 72, 'minimum_font_pt': min((t['font_pt'] for t in texts)), 'all_visible_text_inside_canvas': True, 'texts': texts})
        plt.close(fig)

    def time_axes(ax, ylim, ticks=None):
        ax.set_xlim(0.5, 24.5)
        ax.set_ylim(*ylim)
        ax.set_xticks([1, 8, 16, 24])
        if ticks is not None:
            ax.set_yticks(ticks)
        ax.axvline(12.5, color='0.5', linewidth=0.75, linestyle=':', zorder=0)
        ax.grid(axis='y', alpha=0.18, linewidth=0.5)

    def line(ax, asset, rs, label, color, style='-', marker='o'):
        rs = sorted(rs, key=lambda r: r['time_id'])
        assert len(rs) == 24
        xx = np.array([int(r['time_id'].split('_')[1]) for r in rs])
        yy = np.array([number(r['display_value']) for r in rs])
        lo = np.array([number(r['ci_low']) for r in rs])
        hi = np.array([number(r['ci_high']) for r in rs])
        ns = [int(r['observed_episodes']) for r in rs]
        if min(ns) < 10:
            label += f' (n={min(ns)}–{max(ns)})'
        ax.fill_between(xx, lo, hi, color=color, alpha=0.12, linewidth=0)
        artist = ax.plot(xx, yy, color=color, linestyle=style, marker=marker, markersize=2.6, label=label)[0]
        hollow = np.isfinite(yy) & ~np.isfinite(lo)
        ax.scatter(xx[hollow], yy[hollow], s=22, facecolors='white', edgecolors=color, zorder=5, linewidths=0.8)
        assert np.array_equal(artist.get_xdata(), xx) and np.array_equal(artist.get_ydata(), yy, equal_nan=True)
        for j, r in enumerate(rs):
            keep(asset, r, float(artist.get_ydata()[j]), [float(lo[j]), float(hi[j])])
        bounds = np.r_[yy, lo, hi]
        bounds = bounds[np.isfinite(bounds)]
        return bounds

    def verify_bounds(ax, values):
        assert not len(values) or (values.min() >= ax.get_ylim()[0] - 1e-10 and values.max() <= ax.get_ylim()[1] + 1e-10)

    asset = 'figure_f_earnings_atlas'

    fig, axs = plt.subplots(4, 4, figsize=(7, 7.65), sharex=True, sharey=True, dpi=144)

    fig.subplots_adjust(left=0.11, right=0.985, top=0.955, bottom=0.065, hspace=0.58, wspace=0.24)

    PANEL_RECORDS = []

    for network_group in range(2):
        for setting_index, setting in enumerate(SETTINGS):
            row = 2 * network_group + setting_index
            fid = 'figure_earnings_' + setting
            for col, net in enumerate(NETS[network_group * 4:network_group * 4 + 4]):
                ax = axs[row, col]
                classes = list(dict.fromkeys((r['entity'] for r in select(fid, network_id=net))))
                for j, entity in enumerate(classes):
                    label = 'Leaves' if net in ('star3', 'star4') and entity != 'H' else entity.replace('|', '/')
                    bounds = line(ax, asset, select(fid, network_id=net, entity=entity), label, COLORS[j], STYLES[j], MARKERS[j])
                    time_axes(ax, (0, 24.5), [0, 6, 12, 18, 24])
                    verify_bounds(ax, bounds)
                if setting_index == 0:
                    ax.set_title(NAMES[net], fontsize=10, pad=4)
                focused = net in ['line3', 'star3', 'star4']
                legend_position = {'loc': 'center left', 'bbox_to_anchor': (0, 0.38)} if focused else {'loc': 'upper right'}
                ax.legend(**legend_position, ncol=len(classes), framealpha=0.85, fontsize=9, handlelength=1.1, handletextpad=0.25, columnspacing=0.35, borderpad=0.2, labelspacing=0.2)
                ax.tick_params(labelbottom=True)
                PANEL_RECORDS.append({'asset': asset, 'row': row, 'col': col, 'network': net, 'setting': setting, 'classes': classes})
            box = axs[row, 0].get_position()
            fig.text(0.046, (box.y0 + box.y1) / 2, SNAMES[setting], rotation=90, ha='center', va='center', fontsize=9.5)

    fig.supylabel('Points per agent per round', fontsize=10, x=0.005)

    fig.supxlabel('Round', fontsize=9.5, y=0.015)

    save(fig, asset)

    asset = 'figure_f_line5_earnings_shares'

    fig, axs = plt.subplots(2, 3, figsize=(7, 4.7), dpi=144)

    fig.subplots_adjust(left=0.105, right=0.985, top=0.87, bottom=0.14, hspace=0.5, wspace=0.34)

    gaps = [('earnings_endpoint_minus_centre', 'Endpoint minus C\nearnings (points)', (-12.5, 12.5), 0), ('earnings_offcentre_minus_endpoint', 'B/D minus endpoint\nearnings (points)', (-1, 16), 2)]

    for row, setting in enumerate(SETTINGS):
        for col, (metric, title, lim, style_index) in enumerate(gaps):
            ax = axs[row, col]
            bounds = line(ax, asset, select('figure_line5_dynamics', information_setting=setting, metric=metric), title, COLORS[style_index], STYLES[style_index], MARKERS[style_index])
            time_axes(ax, lim)
            verify_bounds(ax, bounds)
            ax.axhline(0, color='0.3', linewidth=0.6)
            if row == 0:
                ax.set_title(title, fontsize=10, pad=5)
            PANEL_RECORDS.append({'asset': asset, 'row': row, 'col': col, 'setting': setting, 'metric': metric})
        ax = axs[row, 2]
        for j, entity in enumerate(['A|E', 'B|D', 'C']):
            bounds = line(ax, asset, select('figure_conditional_share_' + setting, network_id='line5', entity=entity), entity.replace('|', '/'), COLORS[j], STYLES[j], MARKERS[j])
            time_axes(ax, (-2, 102), [0, 25, 50, 75, 100])
            verify_bounds(ax, bounds)
        if row == 0:
            ax.set_title('Conditional received\nshare (%)', fontsize=10, pad=5)
        ax.legend(loc='lower left', ncol=1, fontsize=9, framealpha=0.85, handlelength=1.2, handletextpad=0.3, borderpad=0.2, labelspacing=0.1)
        PANEL_RECORDS.append({'asset': asset, 'row': row, 'col': 2, 'setting': setting, 'metric': 'conditional_share', 'classes': ['A|E', 'B|D', 'C']})
        box = axs[row, 0].get_position()
        fig.text(0.025, (box.y0 + box.y1) / 2, SNAMES[setting], rotation=90, ha='center', va='center', fontsize=10)

    fig.supxlabel('Round', fontsize=9.5, y=0.025)

    save(fig, asset)

    assert len(LEDGER) == 1008, len(LEDGER)

    assert len({tuple(r['source_key']) for r in LEDGER}) == len(LEDGER)

    assert all((r['source_row']['metric'] != 'participation_endpoint_minus_centre' for r in LEDGER))

    (EDIT / 'FIGURE_VALUE_LEDGER.json').write_text(json.dumps(LEDGER, ensure_ascii=False, indent=2, allow_nan=False) + '\n')

    (EDIT / 'FIGURE_LAYOUT_CHECKS.json').write_text(json.dumps({'passed': True, 'figure_count': len(LAYOUT), 'retained_source_rows': len(LEDGER), 'figures': LAYOUT, 'panels': PANEL_RECORDS, 'paper_pdf_built': False}, ensure_ascii=False, indent=2) + '\n')

    print(json.dumps({'new_figure_assets': len(LAYOUT), 'retained_source_rows': len(LEDGER), 'per_asset_rows': dict(Counter((r['asset'] for r in LEDGER))), 'minimum_font_pt': min((f['minimum_font_pt'] for f in LAYOUT)), 'paper_pdf_built': False}, indent=2))


def _draw_11(ctx):

    from pathlib import Path
    from types import SimpleNamespace
    import shutil
    from matplotlib.font_manager import findfont
    jobdir=ctx.folder('render_jobs/job_11')
    inputs=ctx.output/'render_inputs';series_root=inputs/'dynamics'
    REV=WORK=OUT=EDIT=SHORT=DEST=E=D=STAGE=PHASE=ROOT=C=PROJECT=RESULTS=FIGURES=jobdir
    I=inputs;SRC=inputs/'exploratory';FONT=FONTS=ctx.folder('render_fonts')
    SOURCE=series_root
    DATA=ctx.output/'planned/data'
    LINK_DATA=DATA/'completed_links';EARN_DATA=DATA/'section_6'
    options=SimpleNamespace(without_ranges=True,destination=str(jobdir))
    args=SimpleNamespace(variant='revised');REVISED=True
    font_path=Path(findfont('DejaVu Sans'))
    (jobdir/'figures').mkdir(exist_ok=True);(jobdir/'checks').mkdir(exist_ok=True)
    def _font(value):
        name=Path(value).name.lower()
        family='DejaVu Serif' if 'times' in name else 'DejaVu Sans'
        from matplotlib.font_manager import FontProperties
        return findfont(FontProperties(family=family,weight='bold' if 'bold' in name else 'normal'))
    def _relpath(value):
        value=Path(value).resolve()
        return value.relative_to(ctx.output) if value.is_relative_to(ctx.output) else value.relative_to(ctx.root)
    def _savefig(figure,path,**kwargs):
        from matplotlib.transforms import Bbox
        crop=json.loads((ctx.root/'configs/paper/figure_layout.json').read_text())['pdf_crops'].get(Path(path).stem,[0,0,0,0])
        if any(crop):
            left,bottom,right,top=crop;width,height=figure.get_size_inches()*72
            kwargs['bbox_inches']=Bbox.from_extents(left/72,bottom/72,(width-right)/72,(height-top)/72)
            kwargs['pad_inches']=0
        return figure.savefig(path,**kwargs)
    from pathlib import Path

    from collections import Counter

    import csv

    import json

    import os

    import matplotlib

    matplotlib.use('Agg')

    import matplotlib.pyplot as plt

    from matplotlib.font_manager import FontProperties

    from matplotlib.lines import Line2D

    from matplotlib.patches import Patch

    from matplotlib.text import Text

    import numpy as np

    with (series_root / 'plotted_series.csv').open(newline='') as f:
        ROWS = list(csv.DictReader(f))

    import argparse

    assert DEST.is_relative_to(ROOT)

    DEST.mkdir(parents=True, exist_ok=True)

    SETTINGS = ['full_map', 'own_links']

    SNAMES = {'full_map': 'Full-map information', 'own_links': 'Own-links information'}

    NAMES = {'pair': 'Pair', 'line3': 'Three-node line', 'line4': 'Four-node line', 'line5': 'Five-node line', 'star3': 'Three-leaf star', 'star4': 'Four-leaf star', 'stem': 'Stem', 'triangle': 'Triangle'}

    NETS = list(dict.fromkeys((r['network_id'] for r in ROWS if r['figure_id'] == 'figure_earnings_full_map')))

    COLORS = ['#0072B2', '#D55E00', '#009E73', '#CC79A7']

    STYLES = ['-', '--', '-.', ':']

    MARKERS = ['o', 's', '^', 'D']

    plt.rcParams.update({'font.family': 'DejaVu Serif', 'font.size': 10, 'axes.titlesize': 10, 'axes.labelsize': 9.5, 'xtick.labelsize': 9, 'ytick.labelsize': 9, 'legend.fontsize': 9, 'pdf.fonttype': 42, 'ps.fonttype': 42, 'svg.fonttype': 'path', 'svg.hashsalt': 'shorter-appendix-f-approved', 'axes.unicode_minus': False, 'axes.spines.top': False, 'axes.spines.right': False, 'lines.linewidth': 1.1})

    LEDGER = []

    LAYOUT = []

    def number(v):
        return float(v) if v != '' else np.nan

    def select(fid, **criteria):
        return [r for r in ROWS if r['figure_id'] == fid and all((r[k] == v for k, v in criteria.items()))]

    def rowkey(r):
        return (r['figure_id'], r['panel'], r['layer'], r['estimate_id'], r['episode_index'], r['amount'])

    def keep(asset, r, actual_value, actual_ci=None):
        expected = number(r['display_value'])
        assert np.isnan(actual_value) and np.isnan(expected) or actual_value == expected, (asset, rowkey(r), 'point')
        if actual_ci is not None:
            for actual, field in zip(actual_ci, ['ci_low', 'ci_high']):
                v = number(r[field])
                assert np.isnan(actual) and np.isnan(v) or actual == v, (asset, rowkey(r), field)
        LEDGER.append({'asset': asset, 'source_key': list(rowkey(r)), 'source_row': r.copy(), 'actual_value': None if np.isnan(actual_value) else float(actual_value), 'actual_interval': None if actual_ci is None else [None if np.isnan(x) else float(x) for x in actual_ci]})

    def save(fig, asset):
        for t in fig.findobj(Text):
            font = FONTS / ('Times-Bold.ttf' if t.get_fontweight() in ('bold', 'semibold', 700) else 'Times-Regular.ttf')
            t.set_fontproperties(FontProperties(fname=_font(str(font)), size=t.get_fontsize()))
        fig.canvas.draw()
        renderer = fig.canvas.get_renderer()
        W, H = fig.canvas.get_width_height()
        texts = []
        for t in fig.findobj(Text):
            if not t.get_visible() or not t.get_text():
                continue
            b = t.get_window_extent(renderer)
            assert t.get_fontsize() >= 9, (asset, 'font', t.get_text(), t.get_fontsize())
            assert b.x0 >= -0.75 and b.y0 >= -0.75 and (b.x1 <= W + 0.75) and (b.y1 <= H + 0.75), (asset, 'crop', t.get_text(), list(b.bounds), (W, H))
            texts.append({'text': t.get_text(), 'font_pt': t.get_fontsize(), 'bounds_px': list(b.bounds)})
        for ext in ['pdf', 'svg', 'png']:
            path = DEST / (asset + '.' + ext)
            assert path.resolve().is_relative_to(ROOT)
            meta = {'Creator': 'Approved shorter Appendix F; frozen display values', 'CreationDate': None, 'ModDate': None} if ext == 'pdf' else {'Creator': 'Approved shorter Appendix F; frozen display values', 'Date': None} if ext == 'svg' else {'Software': 'Approved shorter Appendix F'}
            _savefig(fig, path, format=ext, dpi=180, facecolor='white', metadata=meta)
        LAYOUT.append({'asset': asset, 'width_pt': fig.get_figwidth() * 72, 'height_pt': fig.get_figheight() * 72, 'minimum_font_pt': min((t['font_pt'] for t in texts)), 'all_visible_text_inside_canvas': True, 'texts': texts})
        plt.close(fig)

    def time_axes(ax, ylim, ticks=None):
        ax.set_xlim(0.5, 24.5)
        ax.set_ylim(*ylim)
        ax.set_xticks([1, 8, 16, 24])
        if ticks is not None:
            ax.set_yticks(ticks)
        ax.axvline(12.5, color='0.5', linewidth=0.75, linestyle=':', zorder=0)
        ax.grid(axis='y', alpha=0.18, linewidth=0.5)

    def line(ax, asset, rs, label, color, style='-', marker='o'):
        rs = sorted(rs, key=lambda r: r['time_id'])
        assert len(rs) == 24
        xx = np.array([int(r['time_id'].split('_')[1]) for r in rs])
        yy = np.array([number(r['display_value']) for r in rs])
        lo = np.array([number(r['ci_low']) for r in rs])
        hi = np.array([number(r['ci_high']) for r in rs])
        ns = [int(r['observed_episodes']) for r in rs]
        if not options.without_ranges and min(ns) < 10:
            label += f' (n={min(ns)}–{max(ns)})'
        ax.fill_between(xx, lo, hi, color=color, alpha=0.12, linewidth=0)
        artist = ax.plot(xx, yy, color=color, linestyle=style, marker=marker, markersize=2.6, label=label)[0]
        hollow = np.isfinite(yy) & ~np.isfinite(lo)
        ax.scatter(xx[hollow], yy[hollow], s=22, facecolors='white', edgecolors=color, zorder=5, linewidths=0.8)
        assert np.array_equal(artist.get_xdata(), xx) and np.array_equal(artist.get_ydata(), yy, equal_nan=True)
        for j, r in enumerate(rs):
            keep(asset, r, float(artist.get_ydata()[j]), [float(lo[j]), float(hi[j])])
        bounds = np.r_[yy, lo, hi]
        bounds = bounds[np.isfinite(bounds)]
        return bounds

    def verify_bounds(ax, values):
        assert not len(values) or (values.min() >= ax.get_ylim()[0] - 1e-10 and values.max() <= ax.get_ylim()[1] + 1e-10)

    asset = 'figure_f_star_hub_terms'

    fig, axs = plt.subplots(2, 2, figsize=(7, 4.6), sharex=True, sharey=True, dpi=144)

    fig.subplots_adjust(left=0.09, right=0.985, top=0.86, bottom=0.12, hspace=0.42, wspace=0.2)

    for i, net in enumerate(['star3', 'star4']):
        for j, setting in enumerate(SETTINGS):
            ax = axs[i, j]
            cats = [('hub_made_hub_share', 'H', 'Hub-made proposal', COLORS[0]), ('leaf_made_hub_share', 'all_leaves', 'Leaf-made proposal', COLORS[1]), ('completed_hub_share', 'H', 'Completed deal', 'black')]
            for k, (metric, entity, label, color) in enumerate(cats):
                values = line(ax, asset, select('figure_star_hub_terms', network_id=net, information_setting=setting, metric=metric, entity=entity), label, color, STYLES[k], MARKERS[k])
                time_axes(ax, (-2, 102), [0, 25, 50, 75, 100])
                verify_bounds(ax, values)
            ax.set_title(NAMES[net] + ' | ' + ('Full map' if setting == 'full_map' else 'Own links'), fontsize=10)
            ax.legend(loc='lower left', fontsize=9, framealpha=0.85, handlelength=1.5, labelspacing=0.2, borderpad=0.3)
            if j == 0:
                ax.set_ylabel('Hub share (%)', fontsize=9.5)

    fig.supxlabel('Round', fontsize=9.5, y=0.025)

    save(fig, asset)

    (DEST / (asset + '_values.json')).write_text(json.dumps(LEDGER, ensure_ascii=False, indent=2, allow_nan=False) + '\n')

    (DEST / (asset + '_layout.json')).write_text(json.dumps(LAYOUT, ensure_ascii=False, indent=2) + '\n')

    print(json.dumps({'asset': asset, 'points': len(LEDGER), 'removed_ranges': options.without_ranges, 'destination': str(DEST)}))


def _draw_12(ctx):

    from pathlib import Path
    from types import SimpleNamespace
    import shutil
    from matplotlib.font_manager import findfont
    jobdir=ctx.folder('render_jobs/job_12')
    inputs=ctx.output/'render_inputs';series_root=inputs/'dynamics'
    REV=WORK=OUT=EDIT=SHORT=DEST=E=D=STAGE=PHASE=ROOT=C=PROJECT=RESULTS=FIGURES=jobdir
    I=inputs;SRC=inputs/'exploratory';FONT=FONTS=ctx.folder('render_fonts')
    SOURCE=series_root
    DATA=ctx.output/'planned/data'
    LINK_DATA=DATA/'completed_links';EARN_DATA=DATA/'section_6'
    options=SimpleNamespace(without_ranges=True,destination=str(jobdir))
    args=SimpleNamespace(variant='revised');REVISED=True
    font_path=Path(findfont('DejaVu Sans'))
    (jobdir/'figures').mkdir(exist_ok=True);(jobdir/'checks').mkdir(exist_ok=True)
    def _font(value):
        name=Path(value).name.lower()
        family='DejaVu Serif' if 'times' in name else 'DejaVu Sans'
        from matplotlib.font_manager import FontProperties
        return findfont(FontProperties(family=family,weight='bold' if 'bold' in name else 'normal'))
    def _relpath(value):
        value=Path(value).resolve()
        return value.relative_to(ctx.output) if value.is_relative_to(ctx.output) else value.relative_to(ctx.root)
    def _savefig(figure,path,**kwargs):
        from matplotlib.transforms import Bbox
        crop=json.loads((ctx.root/'configs/paper/figure_layout.json').read_text())['pdf_crops'].get(Path(path).stem,[0,0,0,0])
        if any(crop):
            left,bottom,right,top=crop;width,height=figure.get_size_inches()*72
            kwargs['bbox_inches']=Bbox.from_extents(left/72,bottom/72,(width-right)/72,(height-top)/72)
            kwargs['pad_inches']=0
        return figure.savefig(path,**kwargs)
    from pathlib import Path

    from collections import Counter

    import csv

    import json

    import os

    import matplotlib

    matplotlib.use('Agg')

    import matplotlib.pyplot as plt

    from matplotlib.font_manager import FontProperties

    from matplotlib.lines import Line2D

    from matplotlib.patches import Patch

    from matplotlib.text import Text

    import numpy as np

    with (series_root / 'plotted_series.csv').open(newline='') as f:
        ROWS = list(csv.DictReader(f))

    import argparse

    assert DEST.is_relative_to(ROOT)

    DEST.mkdir(parents=True, exist_ok=True)

    SETTINGS = ['full_map', 'own_links']

    SNAMES = {'full_map': 'Full-map information', 'own_links': 'Own-links information'}

    NAMES = {'pair': 'Pair', 'line3': 'Three-node line', 'line4': 'Four-node line', 'line5': 'Five-node line', 'star3': 'Three-leaf star', 'star4': 'Four-leaf star', 'stem': 'Stem', 'triangle': 'Triangle'}

    NETS = list(dict.fromkeys((r['network_id'] for r in ROWS if r['figure_id'] == 'figure_earnings_full_map')))

    COLORS = ['#0072B2', '#D55E00', '#009E73', '#CC79A7']

    STYLES = ['-', '--', '-.', ':']

    MARKERS = ['o', 's', '^', 'D']

    plt.rcParams.update({'font.family': 'DejaVu Serif', 'font.size': 10, 'axes.titlesize': 10, 'axes.labelsize': 9.5, 'xtick.labelsize': 9, 'ytick.labelsize': 9, 'legend.fontsize': 9, 'pdf.fonttype': 42, 'ps.fonttype': 42, 'svg.fonttype': 'path', 'svg.hashsalt': 'even-shorter-appendix-f-approved', 'axes.unicode_minus': False, 'axes.spines.top': False, 'axes.spines.right': False, 'lines.linewidth': 1.1})

    LEDGER = []

    LAYOUT = []

    def number(v):
        return float(v) if v != '' else np.nan

    def select(fid, **criteria):
        return [r for r in ROWS if r['figure_id'] == fid and all((r[k] == v for k, v in criteria.items()))]

    def rowkey(r):
        return (r['figure_id'], r['panel'], r['layer'], r['estimate_id'], r['episode_index'], r['amount'])

    def keep(asset, r, actual_value, actual_ci=None):
        expected = number(r['display_value'])
        assert np.isnan(actual_value) and np.isnan(expected) or actual_value == expected, (asset, rowkey(r), 'point')
        if actual_ci is not None:
            for actual, field in zip(actual_ci, ['ci_low', 'ci_high']):
                v = number(r[field])
                assert np.isnan(actual) and np.isnan(v) or actual == v, (asset, rowkey(r), field)
        LEDGER.append({'asset': asset, 'source_key': list(rowkey(r)), 'source_row': r.copy(), 'actual_value': None if np.isnan(actual_value) else float(actual_value), 'actual_interval': None if actual_ci is None else [None if np.isnan(x) else float(x) for x in actual_ci]})

    def save(fig, asset):
        for t in fig.findobj(Text):
            font = FONTS / ('Times-Bold.ttf' if t.get_fontweight() in ('bold', 'semibold', 700) else 'Times-Regular.ttf')
            t.set_fontproperties(FontProperties(fname=_font(str(font)), size=t.get_fontsize()))
        fig.canvas.draw()
        renderer = fig.canvas.get_renderer()
        W, H = fig.canvas.get_width_height()
        texts = []
        for t in fig.findobj(Text):
            if not t.get_visible() or not t.get_text():
                continue
            b = t.get_window_extent(renderer)
            assert t.get_fontsize() >= 9, (asset, 'font', t.get_text(), t.get_fontsize())
            assert b.x0 >= -0.75 and b.y0 >= -0.75 and (b.x1 <= W + 0.75) and (b.y1 <= H + 0.75), (asset, 'crop', t.get_text(), list(b.bounds), (W, H))
            texts.append({'text': t.get_text(), 'font_pt': t.get_fontsize(), 'bounds_px': list(b.bounds)})
        for ext in ['pdf', 'svg', 'png']:
            path = DEST / (asset + '.' + ext)
            assert path.resolve().is_relative_to(ROOT)
            meta = {'Creator': 'Approved even-shorter Appendix F; frozen display values', 'CreationDate': None, 'ModDate': None} if ext == 'pdf' else {'Creator': 'Approved even-shorter Appendix F; frozen display values', 'Date': None} if ext == 'svg' else {'Software': 'Approved even-shorter Appendix F'}
            _savefig(fig, path, format=ext, dpi=180, facecolor='white', metadata=meta)
        LAYOUT.append({'asset': asset, 'width_pt': fig.get_figwidth() * 72, 'height_pt': fig.get_figheight() * 72, 'minimum_font_pt': min((t['font_pt'] for t in texts)), 'all_visible_text_inside_canvas': True, 'texts': texts})
        plt.close(fig)

    def time_axes(ax, ylim, ticks=None):
        ax.set_xlim(0.5, 24.5)
        ax.set_ylim(*ylim)
        ax.set_xticks([1, 8, 16, 24])
        if ticks is not None:
            ax.set_yticks(ticks)
        ax.axvline(12.5, color='0.5', linewidth=0.75, linestyle=':', zorder=0)
        ax.grid(axis='y', alpha=0.18, linewidth=0.5)

    def line(ax, asset, rs, label, color, style='-', marker='o'):
        rs = sorted(rs, key=lambda r: r['time_id'])
        assert len(rs) == 24
        xx = np.array([int(r['time_id'].split('_')[1]) for r in rs])
        yy = np.array([number(r['display_value']) for r in rs])
        lo = np.array([number(r['ci_low']) for r in rs])
        hi = np.array([number(r['ci_high']) for r in rs])
        ns = [int(r['observed_episodes']) for r in rs]
        if not options.without_ranges and min(ns) < 10:
            label += f' (n={min(ns)}–{max(ns)})'
        ax.fill_between(xx, lo, hi, color=color, alpha=0.12, linewidth=0)
        artist = ax.plot(xx, yy, color=color, linestyle=style, marker=marker, markersize=2.6, label=label)[0]
        hollow = np.isfinite(yy) & ~np.isfinite(lo)
        ax.scatter(xx[hollow], yy[hollow], s=22, facecolors='white', edgecolors=color, zorder=5, linewidths=0.8)
        assert np.array_equal(artist.get_xdata(), xx) and np.array_equal(artist.get_ydata(), yy, equal_nan=True)
        for j, r in enumerate(rs):
            keep(asset, r, float(artist.get_ydata()[j]), [float(lo[j]), float(hi[j])])
        bounds = np.r_[yy, lo, hi]
        bounds = bounds[np.isfinite(bounds)]
        return bounds

    def verify_bounds(ax, values):
        assert not len(values) or (values.min() >= ax.get_ylim()[0] - 1e-10 and values.max() <= ax.get_ylim()[1] + 1e-10)

    PANEL_RECORDS = []

    asset = 'figure_f_line5_earnings_shares'

    fig, axs = plt.subplots(2, 3, figsize=(7, 4.7), dpi=144)

    fig.subplots_adjust(left=0.105, right=0.985, top=0.87, bottom=0.14, hspace=0.5, wspace=0.34)

    gaps = [('earnings_endpoint_minus_centre', 'Endpoint minus C\nearnings (points)', (-12.5, 12.5), 0), ('earnings_offcentre_minus_endpoint', 'B/D minus endpoint\nearnings (points)', (-1, 16), 2)]

    for row, setting in enumerate(SETTINGS):
        for col, (metric, title, lim, style_index) in enumerate(gaps):
            ax = axs[row, col]
            bounds = line(ax, asset, select('figure_line5_dynamics', information_setting=setting, metric=metric), title, COLORS[style_index], STYLES[style_index], MARKERS[style_index])
            time_axes(ax, lim)
            verify_bounds(ax, bounds)
            ax.axhline(0, color='0.3', linewidth=0.6)
            if row == 0:
                ax.set_title(title, fontsize=10, pad=5)
            PANEL_RECORDS.append({'asset': asset, 'row': row, 'col': col, 'setting': setting, 'metric': metric})
        ax = axs[row, 2]
        for j, entity in enumerate(['A|E', 'B|D', 'C']):
            bounds = line(ax, asset, select('figure_conditional_share_' + setting, network_id='line5', entity=entity), entity.replace('|', '/'), COLORS[j], STYLES[j], MARKERS[j])
            time_axes(ax, (-2, 102), [0, 25, 50, 75, 100])
            verify_bounds(ax, bounds)
        if row == 0:
            ax.set_title('Conditional received\nshare (%)', fontsize=10, pad=5)
        ax.legend(loc='lower left', ncol=1, fontsize=9, framealpha=0.85, handlelength=1.2, handletextpad=0.3, borderpad=0.2, labelspacing=0.1)
        PANEL_RECORDS.append({'asset': asset, 'row': row, 'col': 2, 'setting': setting, 'metric': 'conditional_share', 'classes': ['A|E', 'B|D', 'C']})
        box = axs[row, 0].get_position()
        fig.text(0.025, (box.y0 + box.y1) / 2, SNAMES[setting], rotation=90, ha='center', va='center', fontsize=10)

    fig.supxlabel('Round', fontsize=9.5, y=0.025)

    save(fig, asset)

    (DEST / (asset + '_values.json')).write_text(json.dumps(LEDGER, ensure_ascii=False, indent=2, allow_nan=False) + '\n')

    (DEST / (asset + '_layout.json')).write_text(json.dumps(LAYOUT, ensure_ascii=False, indent=2) + '\n')

    print(json.dumps({'asset': asset, 'points': len(LEDGER), 'removed_ranges': options.without_ranges, 'destination': str(DEST)}))


def _draw_13(ctx):

    from pathlib import Path
    from types import SimpleNamespace
    import shutil
    from matplotlib.font_manager import findfont
    jobdir=ctx.folder('render_jobs/job_13')
    inputs=ctx.output/'render_inputs';series_root=inputs/'offers'
    REV=WORK=OUT=EDIT=SHORT=DEST=E=D=STAGE=PHASE=ROOT=C=PROJECT=RESULTS=FIGURES=jobdir
    I=inputs;SRC=inputs/'exploratory';FONT=FONTS=ctx.folder('render_fonts')
    SOURCE=series_root
    DATA=ctx.output/'planned/data'
    LINK_DATA=DATA/'completed_links';EARN_DATA=DATA/'section_6'
    options=SimpleNamespace(without_ranges=True,destination=str(jobdir))
    args=SimpleNamespace(variant='revised');REVISED=True
    font_path=Path(findfont('DejaVu Sans'))
    (jobdir/'figures').mkdir(exist_ok=True);(jobdir/'checks').mkdir(exist_ok=True)
    def _font(value):
        name=Path(value).name.lower()
        family='DejaVu Serif' if 'times' in name else 'DejaVu Sans'
        from matplotlib.font_manager import FontProperties
        return findfont(FontProperties(family=family,weight='bold' if 'bold' in name else 'normal'))
    def _relpath(value):
        value=Path(value).resolve()
        return value.relative_to(ctx.output) if value.is_relative_to(ctx.output) else value.relative_to(ctx.root)
    def _savefig(figure,path,**kwargs):
        from matplotlib.transforms import Bbox
        crop=json.loads((ctx.root/'configs/paper/figure_layout.json').read_text())['pdf_crops'].get(Path(path).stem,[0,0,0,0])
        if any(crop):
            left,bottom,right,top=crop;width,height=figure.get_size_inches()*72
            kwargs['bbox_inches']=Bbox.from_extents(left/72,bottom/72,(width-right)/72,(height-top)/72)
            kwargs['pad_inches']=0
        return figure.savefig(path,**kwargs)
    from pathlib import Path

    from collections import Counter

    import csv

    import json

    import os

    import matplotlib

    matplotlib.use('Agg')

    import matplotlib.pyplot as plt

    from matplotlib.font_manager import FontProperties

    from matplotlib.lines import Line2D

    from matplotlib.patches import Patch

    from matplotlib.text import Text

    import numpy as np

    with (series_root / 'plotted_series.csv').open(newline='') as f:
        ROWS = list(csv.DictReader(f))

    with (series_root / 'estimates.csv').open(newline='') as f:
        ESTIMATES = {r['estimate_id']: r for r in csv.DictReader(f)}

    BLUE = '#0072B2'

    ORANGE = '#D55E00'

    GREEN = '#009E73'

    PURPLE = '#CC79A7'

    SETTINGS = ['full_map', 'own_links']

    SNAMES = {'full_map': 'Full map', 'own_links': 'Own links'}

    NAMES = {'pair': 'Pair', 'line3': 'Three-node line', 'line4': 'Four-node line', 'line5': 'Five-node line', 'star3': 'Three-leaf star', 'star4': 'Four-leaf star', 'stem': 'Stem', 'triangle': 'Triangle'}

    NETS = list(dict.fromkeys((ESTIMATES[r['estimate_id']]['network_id'] for r in ROWS if r['figure_id'] == 'figure_offer_lifecycle')))

    CASES = [(n, s) for n in NETS for s in SETTINGS]

    STARCASES = [(n, s) for n in ['star3', 'star4'] for s in SETTINGS]

    plt.rcParams.update({'font.family': 'DejaVu Serif', 'font.size': 10, 'axes.titlesize': 10, 'axes.labelsize': 9.5, 'xtick.labelsize': 9, 'ytick.labelsize': 9, 'legend.fontsize': 9, 'pdf.fonttype': 42, 'ps.fonttype': 42, 'svg.fonttype': 'path', 'svg.hashsalt': 'even-shorter-appendix-g-left-correction', 'axes.unicode_minus': False, 'axes.spines.top': False, 'axes.spines.right': False})

    LEDGER = []

    LAYOUT = []

    ANNOTATIONS = []

    def raw(r):
        return ESTIMATES[r['estimate_id']]

    def select(fid, **criteria):
        return [r for r in ROWS if r['figure_id'] == fid and all((raw(r)[k] == str(v) for k, v in criteria.items()))]

    def one(fid, **criteria):
        rows = select(fid, **criteria)
        assert len(rows) == 1, (fid, criteria, len(rows))
        return rows[0]

    def val(v):
        return float(v) if v != '' else np.nan

    def keep(asset, r, actual, interval=None):
        expected = val(r['display_value'])
        assert np.isnan(actual) and np.isnan(expected) or abs(actual - expected) < 1e-12, (asset, r['estimate_id'], 'point', actual, expected)
        intended = None
        if interval is not None:
            intended = [val(r[k]) for k in ['ci_low', 'ci_high']]
            assert all((np.isnan(x) and np.isnan(y) or abs(x - y) < 1e-12 for x, y in zip(interval, intended)))
        LEDGER.append({'asset': asset, 'source_key': [r[k] for k in ['figure_id', 'panel', 'estimate_id', 'layer']], 'source_row': r.copy(), 'actual_value': None if np.isnan(actual) else float(actual), 'intended_interval': None if intended is None else [None if np.isnan(x) else float(x) for x in intended], 'actual_artist_interval': None if interval is None else [None if np.isnan(x) else float(x) for x in interval]})

    def point(ax, asset, r, pos, color, marker='o', horizontal=True):
        value = val(r['display_value'])
        lo = val(r['ci_low'])
        hi = val(r['ci_high'])
        assert np.isfinite(value), r['estimate_id']
        if np.isfinite(lo):
            errors = np.array([[max(0, value - lo)], [max(0, hi - value)]])
            if horizontal:
                artist = ax.errorbar(value, pos, xerr=errors, fmt=marker, color=color, markersize=4, capsize=2, elinewidth=1)
            else:
                artist = ax.errorbar(pos, value, yerr=errors, fmt=marker, color=color, markersize=4, capsize=2, elinewidth=1)
            segment = artist[2][0].get_segments()[0]
            endpoints = segment[:, 0] if horizontal else segment[:, 1]
            keep(asset, r, float(artist[0].get_xdata()[0] if horizontal else artist[0].get_ydata()[0]), [float(x) for x in endpoints])
        else:
            ax.scatter([value] if horizontal else [pos], [pos] if horizontal else [value], marker=marker, facecolors='white', edgecolors=color, s=30)
            keep(asset, r, value, [np.nan, np.nan])

    def save(fig, asset):
        for t in fig.findobj(Text):
            path = FONT / ('Times-Bold.ttf' if t.get_fontweight() in ('bold', 'semibold', 700) else 'Times-Regular.ttf')
            t.set_fontproperties(FontProperties(fname=_font(str(path)), size=t.get_fontsize()))
        fig.canvas.draw()
        renderer = fig.canvas.get_renderer()
        W, H = fig.canvas.get_width_height()
        texts = []
        for t in fig.findobj(Text):
            if not t.get_visible() or not t.get_text():
                continue
            b = t.get_window_extent(renderer)
            assert t.get_fontsize() >= 9, (asset, 'font', t.get_text())
            assert b.x0 >= -0.75 and b.y0 >= -0.75 and (b.x1 <= W + 0.75) and (b.y1 <= H + 0.75), (asset, 'crop', t.get_text(), list(b.bounds), (W, H))
            texts.append({'text': t.get_text(), 'font_pt': t.get_fontsize(), 'bounds_px': list(b.bounds)})
        for ext in ['pdf', 'svg', 'png']:
            dest = DEST / (asset + '.' + ext)
            assert dest.resolve().is_relative_to(ROOT)
            metadata = {'Creator': 'Approved even-shorter Appendix G; frozen display records', 'CreationDate': None, 'ModDate': None} if ext == 'pdf' else {'Creator': 'Approved even-shorter Appendix G; frozen display records', 'Date': None} if ext == 'svg' else {'Software': 'Approved even-shorter Appendix G'}
            _savefig(fig, dest, format=ext, dpi=180, facecolor='white', metadata=metadata)
        LAYOUT.append({'asset': asset, 'width_pt': fig.get_figwidth() * 72, 'height_pt': fig.get_figheight() * 72, 'minimum_font_pt': min((t['font_pt'] for t in texts)), 'all_visible_text_inside_canvas': True, 'texts': texts})
        plt.close(fig)

    def style_rate(ax):
        ax.set_xlim(-2, 103)
        ax.set_xticks([0, 25, 50, 75, 100])
        ax.grid(axis='x', alpha=0.15, linewidth=0.5)
        ax.set_axisbelow(True)

    asset = 'figure_g_offer_terminal_states'

    fig, ax = plt.subplots(figsize=(7, 4.9), dpi=144)

    fig.subplots_adjust(left=0.285, right=0.98, bottom=0.14, top=0.83)

    categories = [('accepted', 'Accepted', BLUE), ('withdrawn', 'Replaced', ORANGE), ('maker_dealt', 'Maker dealt elsewhere', GREEN), ('recipient_dealt', 'Recipient dealt elsewhere', PURPLE), ('lapsed', 'Expired at round end', '0.65')]

    left = np.zeros(len(CASES))

    for category, label, color in categories:
        records = [one('figure_offer_lifecycle', network_id=net, information_setting=setting, category=category) for net, setting in CASES]
        values = [val(r['display_value']) for r in records]
        bars = ax.barh(range(len(CASES)), values, left=left, color=color, height=0.75, label=label)
        for r, bar in zip(records, bars.patches):
            keep(asset, r, float(bar.get_width()))
        left += values

    assert np.allclose(left, 100, rtol=0, atol=1e-10)

    ax.set_yticks(range(len(CASES)), [NAMES[net] + ' | ' + SNAMES[setting] for net, setting in CASES])

    ax.set_ylim(len(CASES) - 0.6, -0.6)

    ax.set_xlim(0, 100)

    ax.set_xticks([0, 25, 50, 75, 100])

    ax.set_xlabel('Fraction of created offers (%)', fontsize=9.5)

    ax.set_title('Offer terminal state', fontsize=10, pad=7)

    fig.legend(handles=[Patch(facecolor=color, label=label) for _, label, color in categories], loc='upper center', bbox_to_anchor=(0.61, 1.0), ncol=2, frameon=False, fontsize=9.5, handlelength=1.3, columnspacing=1.2, handletextpad=0.5, labelspacing=0.25)

    save(fig, asset)

    assert len(LEDGER) == 80

    assert len({tuple(x['source_key']) for x in LEDGER}) == 80

    (EDIT / 'FIGURE_VALUE_LEDGER.json').write_text(json.dumps(LEDGER, indent=2, ensure_ascii=False, allow_nan=False) + '\n')

    (EDIT / 'FIGURE_LAYOUT_CHECKS.json').write_text(json.dumps({'passed': True, 'figures': LAYOUT, 'cases': CASES, 'categories': [(c, l, color) for c, l, color in categories], 'all_sixteen_component_sums_percent': [float(x) for x in left], 'paper_pdf_built': False}, indent=2, ensure_ascii=False, allow_nan=False) + '\n')

    print(json.dumps({'new_figure': 'figure_g_offer_terminal_states', 'terminal_state_records': 80, 'case_bars': 16, 'categories': 5, 'minimum_font_pt': LAYOUT[0]['minimum_font_pt'], 'paper_pdf_built': False}))


def _draw_14(ctx):

    from pathlib import Path
    from types import SimpleNamespace
    import shutil
    from matplotlib.font_manager import findfont
    jobdir=ctx.folder('render_jobs/job_14')
    inputs=ctx.output/'render_inputs';series_root=inputs/'offers'
    REV=WORK=OUT=EDIT=SHORT=DEST=E=D=STAGE=PHASE=ROOT=C=PROJECT=RESULTS=FIGURES=jobdir
    I=inputs;SRC=inputs/'exploratory';FONT=FONTS=ctx.folder('render_fonts')
    SOURCE=series_root
    DATA=ctx.output/'planned/data'
    LINK_DATA=DATA/'completed_links';EARN_DATA=DATA/'section_6'
    options=SimpleNamespace(without_ranges=True,destination=str(jobdir))
    args=SimpleNamespace(variant='revised');REVISED=True
    font_path=Path(findfont('DejaVu Sans'))
    (jobdir/'figures').mkdir(exist_ok=True);(jobdir/'checks').mkdir(exist_ok=True)
    def _font(value):
        name=Path(value).name.lower()
        family='DejaVu Serif' if 'times' in name else 'DejaVu Sans'
        from matplotlib.font_manager import FontProperties
        return findfont(FontProperties(family=family,weight='bold' if 'bold' in name else 'normal'))
    def _relpath(value):
        value=Path(value).resolve()
        return value.relative_to(ctx.output) if value.is_relative_to(ctx.output) else value.relative_to(ctx.root)
    def _savefig(figure,path,**kwargs):
        from matplotlib.transforms import Bbox
        crop=json.loads((ctx.root/'configs/paper/figure_layout.json').read_text())['pdf_crops'].get(Path(path).stem,[0,0,0,0])
        if any(crop):
            left,bottom,right,top=crop;width,height=figure.get_size_inches()*72
            kwargs['bbox_inches']=Bbox.from_extents(left/72,bottom/72,(width-right)/72,(height-top)/72)
            kwargs['pad_inches']=0
        return figure.savefig(path,**kwargs)
    from pathlib import Path

    import json

    import os

    for key, relative in [('MPLCONFIGDIR', 'cache/matplotlib'), ('XDG_CACHE_HOME', 'cache/xdg'), ('TMPDIR', 'tmp')]:
        directory = STAGE / relative
        directory.mkdir(parents=True, exist_ok=True)
        os.environ[key] = str(directory)

    import matplotlib

    matplotlib.use('Agg')

    import matplotlib.pyplot as plt

    from matplotlib.font_manager import FontProperties

    from matplotlib.lines import Line2D

    from matplotlib.text import Text

    import numpy as np

    RECORDS = json.loads((inputs / 'star_terms.json').read_text())

    ASSET = 'figure_g_star_agreement_authorship_and_hub_points'

    CASES = [('star3', 'full_map', 'Three-leaf star\nFull map'), ('star3', 'own_links', 'Three-leaf star\nOwn links'), ('star4', 'full_map', 'Four-leaf star\nFull map'), ('star4', 'own_links', 'Four-leaf star\nOwn links')]

    ROLES = [('hub', '#0072B2', 'o', 'Offer proposed by hub', -0.16), ('leaf', '#D55E00', 's', 'Offer proposed by leaf', 0.16)]

    plt.rcParams.update({'font.family': 'DejaVu Serif', 'font.size': 10, 'axes.titlesize': 10.5, 'axes.labelsize': 10, 'xtick.labelsize': 10, 'ytick.labelsize': 10, 'legend.fontsize': 10, 'pdf.fonttype': 42, 'ps.fonttype': 42, 'svg.fonttype': 'path', 'svg.hashsalt': 'even-shorter-star-agreements', 'axes.unicode_minus': False, 'axes.spines.top': False, 'axes.spines.right': False, 'axes.linewidth': 0.6})

    fig = plt.figure(figsize=(7, 3.6), dpi=144)

    share_ax = fig.add_axes([0.2, 0.2, 0.27, 0.57])

    points_ax = fig.add_axes([0.54, 0.2, 0.22, 0.57], sharey=share_ax)

    for ax in [share_ax, points_ax]:
        ax.set_ylim(3.55, -0.55)
        ax.grid(axis='x', color='#dddddd', linewidth=0.5)
        ax.set_axisbelow(True)
        ax.axhline(1.5, color='#dddddd', linewidth=0.6)

    share_ax.set_xlim(-3, 103)

    share_ax.set_xticks([0, 50, 100])

    share_ax.set_yticks(range(4), [case[2] for case in CASES])

    share_ax.set_title('Who proposed the deal?', pad=9)

    share_ax.set_xlabel('Agreements (%)')

    points_ax.set_xlim(-0.6, 24.6)

    points_ax.set_xticks([0, 12, 24])

    points_ax.tick_params(axis='y', left=False, labelleft=False)

    points_ax.set_title('Points received by hub', pad=9)

    points_ax.set_xlabel('Points per deal')

    ledger = []

    count_annotations = []

    for i, (network, setting, _) in enumerate(CASES):
        for role, color, marker, _, offset in ROLES:
            candidates = [row for row in RECORDS if (row['network_id'], row['information_setting'], row['role']) == (network, setting, role)]
            assert len(candidates) == 1
            row = candidates[0]
            value = row['share_pct']
            low, high = row['share_ci_pct']
            artist = share_ax.errorbar(value, i + offset, xerr=[[value - low], [high - value]], fmt=marker, color=color, markersize=4.1, capsize=2, elinewidth=0.9, markeredgewidth=0.7)
            endpoints = artist[2][0].get_segments()[0][:, 0]
            assert np.allclose(endpoints, [low, high], atol=1e-12, rtol=0)
            assert float(artist[0].get_xdata()[0]) == value
            ledger.append({'network_id': network, 'setting': setting, 'role': role, 'metric': 'authorship_percentage', 'source_id': row['source_share']['estimate_id'], 'value': value, 'interval': [float(x) for x in endpoints]})
            point, = points_ax.plot([row['mean_hub_points']], [i + offset], linestyle='', marker=marker, color=color, markersize=4.1, markeredgewidth=0.7)
            assert float(point.get_xdata()[0]) == row['mean_hub_points']
            points_ax.annotate(f"{row['mean_hub_points']:.2f}", (row['mean_hub_points'], i + offset), xytext=(4, 0), textcoords='offset points', ha='left', va='center', fontsize=10, color=color, annotation_clip=False)
            ledger.append({'network_id': network, 'setting': setting, 'role': role, 'metric': 'mean_hub_points', 'source_id': row['source_hub_points']['estimate_id'], 'value': row['mean_hub_points'], 'display_label': f"{row['mean_hub_points']:.2f}"})
            row_y = fig.transFigure.inverted().transform(share_ax.transData.transform((0, i)))[1]
            x = 0.84 if role == 'hub' else 0.94
            fig.text(x, row_y, str(row['count']), ha='center', va='center', fontsize=10)
            count_annotations.append({'network_id': network, 'setting': setting, 'role': role, 'count': row['count']})

    fig.text(0.84, 0.8, 'Deals\nproposed\nby hub', ha='center', va='bottom', fontsize=10)

    fig.text(0.94, 0.8, 'Deals\nproposed\nby leaf', ha='center', va='bottom', fontsize=10)

    handles = [Line2D([], [], color=color, marker=marker, linestyle='', label=label, markersize=4.5) for _, color, marker, label, _ in ROLES]

    fig.legend(handles=handles, loc='upper center', bbox_to_anchor=(0.48, 0.995), ncol=2, frameon=False, handletextpad=0.4, columnspacing=1.5)

    for text in fig.findobj(Text):
        bold = text.get_fontweight() in ('bold', 'semibold', 700)
        text.set_fontproperties(FontProperties(fname=_font(str(FONT / ('Times-Bold.ttf' if bold else 'Times-Regular.ttf'))), size=text.get_fontsize()))

    fig.canvas.draw()

    renderer = fig.canvas.get_renderer()

    width, height = fig.canvas.get_width_height()

    text_checks = []

    for text in fig.findobj(Text):
        if not text.get_visible() or not text.get_text():
            continue
        box = text.get_window_extent(renderer)
        assert text.get_fontsize() >= 10
        assert box.x0 >= -0.75 and box.y0 >= -0.75
        assert box.x1 <= width + 0.75 and box.y1 <= height + 0.75, (text.get_text(), list(box.bounds), width, height)
        text_checks.append({'text': text.get_text(), 'font_pt': text.get_fontsize(), 'bounds_px': list(box.bounds)})

    assert len(ledger) == 16 and len(count_annotations) == 8

    for extension in ['pdf', 'svg', 'png']:
        metadata = {'Creator': 'Approved star agreement plot; frozen study estimates', 'CreationDate': None, 'ModDate': None} if extension == 'pdf' else {'Creator': 'Approved star agreement plot; frozen study estimates', 'Date': None} if extension == 'svg' else {'Software': 'Approved star agreement plot; frozen study estimates'}
        _savefig(fig, DEST / (ASSET + '.' + extension), format=extension, dpi=180, facecolor='white', metadata=metadata)

    plt.close(fig)

    for filename, contents in [('FIGURE_VALUE_LEDGER.json', ledger), ('FIGURE_COUNT_ANNOTATIONS.json', count_annotations), ('FIGURE_LAYOUT_CHECKS.json', {'width_bp': 504, 'height_bp': 259.2, 'minimum_font_pt': 10, 'all_visible_text_inside_canvas': True, 'text': text_checks})]:
        (STAGE / filename).write_text(json.dumps(contents, indent=2) + '\n')

    print(json.dumps({'plotted_estimates': len(ledger), 'deal_counts': len(count_annotations), 'minimum_font_pt': 10, 'paper_rebuilt': False}))


def _draw_15(ctx):

    from pathlib import Path
    from types import SimpleNamespace
    import shutil
    from matplotlib.font_manager import findfont
    jobdir=ctx.folder('render_jobs/job_15')
    inputs=ctx.output/'render_inputs';series_root=inputs/'offers'
    REV=WORK=OUT=EDIT=SHORT=DEST=E=D=STAGE=PHASE=ROOT=C=PROJECT=RESULTS=FIGURES=jobdir
    I=inputs;SRC=inputs/'exploratory';FONT=FONTS=ctx.folder('render_fonts')
    SOURCE=series_root
    DATA=ctx.output/'planned/data'
    LINK_DATA=DATA/'completed_links';EARN_DATA=DATA/'section_6'
    options=SimpleNamespace(without_ranges=True,destination=str(jobdir))
    args=SimpleNamespace(variant='revised');REVISED=True
    font_path=Path(findfont('DejaVu Sans'))
    (jobdir/'figures').mkdir(exist_ok=True);(jobdir/'checks').mkdir(exist_ok=True)
    def _font(value):
        name=Path(value).name.lower()
        family='DejaVu Serif' if 'times' in name else 'DejaVu Sans'
        from matplotlib.font_manager import FontProperties
        return findfont(FontProperties(family=family,weight='bold' if 'bold' in name else 'normal'))
    def _relpath(value):
        value=Path(value).resolve()
        return value.relative_to(ctx.output) if value.is_relative_to(ctx.output) else value.relative_to(ctx.root)
    def _savefig(figure,path,**kwargs):
        from matplotlib.transforms import Bbox
        crop=json.loads((ctx.root/'configs/paper/figure_layout.json').read_text())['pdf_crops'].get(Path(path).stem,[0,0,0,0])
        if any(crop):
            left,bottom,right,top=crop;width,height=figure.get_size_inches()*72
            kwargs['bbox_inches']=Bbox.from_extents(left/72,bottom/72,(width-right)/72,(height-top)/72)
            kwargs['pad_inches']=0
        return figure.savefig(path,**kwargs)
    from pathlib import Path

    from collections import Counter

    import csv

    import json

    import os

    import matplotlib

    matplotlib.use('Agg')

    import matplotlib.pyplot as plt

    from matplotlib.font_manager import FontProperties

    from matplotlib.lines import Line2D

    from matplotlib.patches import Patch

    from matplotlib.text import Text

    import numpy as np

    with (series_root / 'plotted_series.csv').open(newline='') as f:
        ROWS = list(csv.DictReader(f))

    with (series_root / 'estimates.csv').open(newline='') as f:
        ESTIMATES = {r['estimate_id']: r for r in csv.DictReader(f)}

    BLUE = '#0072B2'

    ORANGE = '#D55E00'

    GREEN = '#009E73'

    PURPLE = '#CC79A7'

    SETTINGS = ['full_map', 'own_links']

    SNAMES = {'full_map': 'Full map', 'own_links': 'Own links'}

    NAMES = {'pair': 'Pair', 'line3': 'Three-node line', 'line4': 'Four-node line', 'line5': 'Five-node line', 'star3': 'Three-leaf star', 'star4': 'Four-leaf star', 'stem': 'Stem', 'triangle': 'Triangle'}

    NETS = list(dict.fromkeys((ESTIMATES[r['estimate_id']]['network_id'] for r in ROWS if r['figure_id'] == 'figure_offer_lifecycle')))

    CASES = [(n, s) for n in NETS for s in SETTINGS]

    STARCASES = [(n, s) for n in ['star3', 'star4'] for s in SETTINGS]

    plt.rcParams.update({'font.family': 'DejaVu Serif', 'font.size': 10, 'axes.titlesize': 10, 'axes.labelsize': 9.5, 'xtick.labelsize': 9, 'ytick.labelsize': 9, 'legend.fontsize': 9, 'pdf.fonttype': 42, 'ps.fonttype': 42, 'svg.fonttype': 'path', 'svg.hashsalt': 'even-shorter-appendix-g-approved', 'axes.unicode_minus': False, 'axes.spines.top': False, 'axes.spines.right': False})

    LEDGER = []

    LAYOUT = []

    ANNOTATIONS = []

    def raw(r):
        return ESTIMATES[r['estimate_id']]

    def select(fid, **criteria):
        return [r for r in ROWS if r['figure_id'] == fid and all((raw(r)[k] == str(v) for k, v in criteria.items()))]

    def one(fid, **criteria):
        rows = select(fid, **criteria)
        assert len(rows) == 1, (fid, criteria, len(rows))
        return rows[0]

    def val(v):
        return float(v) if v != '' else np.nan

    def keep(asset, r, actual, interval=None):
        expected = val(r['display_value'])
        assert np.isnan(actual) and np.isnan(expected) or abs(actual - expected) < 1e-12, (asset, r['estimate_id'], 'point', actual, expected)
        intended = None
        if interval is not None:
            intended = [val(r[k]) for k in ['ci_low', 'ci_high']]
            assert all((np.isnan(x) and np.isnan(y) or abs(x - y) < 1e-12 for x, y in zip(interval, intended)))
        LEDGER.append({'asset': asset, 'source_key': [r[k] for k in ['figure_id', 'panel', 'estimate_id', 'layer']], 'source_row': r.copy(), 'actual_value': None if np.isnan(actual) else float(actual), 'intended_interval': None if intended is None else [None if np.isnan(x) else float(x) for x in intended], 'actual_artist_interval': None if interval is None else [None if np.isnan(x) else float(x) for x in interval]})

    def point(ax, asset, r, pos, color, marker='o', horizontal=True):
        value = val(r['display_value'])
        lo = val(r['ci_low'])
        hi = val(r['ci_high'])
        assert np.isfinite(value), r['estimate_id']
        if np.isfinite(lo):
            errors = np.array([[max(0, value - lo)], [max(0, hi - value)]])
            if horizontal:
                artist = ax.errorbar(value, pos, xerr=errors, fmt=marker, color=color, markersize=4, capsize=2, elinewidth=1)
            else:
                artist = ax.errorbar(pos, value, yerr=errors, fmt=marker, color=color, markersize=4, capsize=2, elinewidth=1)
            segment = artist[2][0].get_segments()[0]
            endpoints = segment[:, 0] if horizontal else segment[:, 1]
            keep(asset, r, float(artist[0].get_xdata()[0] if horizontal else artist[0].get_ydata()[0]), [float(x) for x in endpoints])
        else:
            ax.scatter([value] if horizontal else [pos], [pos] if horizontal else [value], marker=marker, facecolors='white', edgecolors=color, s=30)
            keep(asset, r, value, [np.nan, np.nan])

    def save(fig, asset):
        for t in fig.findobj(Text):
            path = FONT / ('Times-Bold.ttf' if t.get_fontweight() in ('bold', 'semibold', 700) else 'Times-Regular.ttf')
            t.set_fontproperties(FontProperties(fname=_font(str(path)), size=t.get_fontsize()))
        fig.canvas.draw()
        renderer = fig.canvas.get_renderer()
        W, H = fig.canvas.get_width_height()
        texts = []
        for t in fig.findobj(Text):
            if not t.get_visible() or not t.get_text():
                continue
            b = t.get_window_extent(renderer)
            assert t.get_fontsize() >= 9, (asset, 'font', t.get_text())
            assert b.x0 >= -0.75 and b.y0 >= -0.75 and (b.x1 <= W + 0.75) and (b.y1 <= H + 0.75), (asset, 'crop', t.get_text(), list(b.bounds), (W, H))
            texts.append({'text': t.get_text(), 'font_pt': t.get_fontsize(), 'bounds_px': list(b.bounds)})
        for ext in ['pdf', 'svg', 'png']:
            dest = DEST / (asset + '.' + ext)
            assert dest.resolve().is_relative_to(ROOT)
            metadata = {'Creator': 'Approved even-shorter Appendix G; frozen display records', 'CreationDate': None, 'ModDate': None} if ext == 'pdf' else {'Creator': 'Approved even-shorter Appendix G; frozen display records', 'Date': None} if ext == 'svg' else {'Software': 'Approved even-shorter Appendix G'}
            _savefig(fig, dest, format=ext, dpi=180, facecolor='white', metadata=metadata)
        LAYOUT.append({'asset': asset, 'width_pt': fig.get_figwidth() * 72, 'height_pt': fig.get_figheight() * 72, 'minimum_font_pt': min((t['font_pt'] for t in texts)), 'all_visible_text_inside_canvas': True, 'texts': texts})
        plt.close(fig)

    def style_rate(ax):
        ax.set_xlim(-2, 103)
        ax.set_xticks([0, 25, 50, 75, 100])
        ax.grid(axis='x', alpha=0.15, linewidth=0.5)
        ax.set_axisbelow(True)

    asset = 'figure_g_line5_offer_amounts_readable'

    fig, axs = plt.subplots(1, 2, figsize=(7, 3.55), dpi=144)

    fig.subplots_adjust(left=0.13, right=0.985, bottom=0.28, top=0.83, wspace=0.46)

    for ax, setting in zip(axs, SETTINGS):
        records = select('figure_offer_amounts_' + setting, network_id='line5')
        directions = list(dict.fromkeys((raw(r)['entity'] for r in records)))
        assert len(directions) == 8
        matrix = []
        labels = []
        for direction in directions:
            rr = sorted([r for r in records if raw(r)['entity'] == direction], key=lambda r: int(raw(r)['amount']))
            assert len(rr) == 25 and [int(raw(r)['amount']) for r in rr] == list(range(25))
            contributors = {r['observed_episodes'] for r in rr}
            assert len(contributors) == 1
            labels.append(direction.replace('>', '→'))
            matrix.append([val(r['display_value']) for r in rr])
        values = np.array(matrix)
        cm = matplotlib.colormaps['viridis'].copy()
        cm.set_bad('0.85')
        im = ax.imshow(np.ma.masked_invalid(values), aspect='auto', vmin=0, vmax=1, cmap=cm, extent=(-0.5, 24.5, 7.5, -0.5), interpolation='nearest')
        actual = np.asarray(im.get_array().filled(np.nan))
        assert np.array_equal(actual, values, equal_nan=True)
        for i, direction in enumerate(directions):
            rr = sorted([r for r in records if raw(r)['entity'] == direction], key=lambda r: int(raw(r)['amount']))
            for j, r in enumerate(rr):
                keep(asset, r, float(actual[i, j]))
        ax.set_yticks(range(8), labels)
        ax.set_xticks([0, 6, 12, 18, 24])
        ax.set_title('Full-map information' if setting == 'full_map' else 'Own-links information', fontsize=10)

    fig.text(0.55, 0.185, 'Points the maker proposes to keep', ha='center', fontsize=9.5)

    cax = fig.add_axes([0.25, 0.115, 0.58, 0.02])

    bar = fig.colorbar(im, cax=cax, orientation='horizontal', ticks=[0, 0.5, 1])

    bar.set_label('Average fraction of offers', fontsize=9.5, labelpad=2)

    save(fig, asset)

    assert len(LEDGER) == 400

    for name, value in [('FIGURE_VALUE_LEDGER.json', LEDGER), ('FIGURE_LAYOUT_CHECKS.json', LAYOUT)]:
        (EDIT / name).write_text(json.dumps(value, indent=2, ensure_ascii=False, allow_nan=False) + '\n')

    print(json.dumps({'retained_heatmap_values': len(LEDGER), 'paper_pdf_built': False}))


def _draw_16(ctx):

    from pathlib import Path
    from types import SimpleNamespace
    import shutil
    from matplotlib.font_manager import findfont
    jobdir=ctx.folder('render_jobs/job_16')
    inputs=ctx.output/'render_inputs';series_root=inputs/'offers'
    REV=WORK=OUT=EDIT=SHORT=DEST=E=D=STAGE=PHASE=ROOT=C=PROJECT=RESULTS=FIGURES=jobdir
    I=inputs;SRC=inputs/'exploratory';FONT=FONTS=ctx.folder('render_fonts')
    SOURCE=series_root
    DATA=ctx.output/'planned/data'
    LINK_DATA=DATA/'completed_links';EARN_DATA=DATA/'section_6'
    options=SimpleNamespace(without_ranges=True,destination=str(jobdir))
    args=SimpleNamespace(variant='revised');REVISED=True
    font_path=Path(findfont('DejaVu Sans'))
    (jobdir/'figures').mkdir(exist_ok=True);(jobdir/'checks').mkdir(exist_ok=True)
    def _font(value):
        name=Path(value).name.lower()
        family='DejaVu Serif' if 'times' in name else 'DejaVu Sans'
        from matplotlib.font_manager import FontProperties
        return findfont(FontProperties(family=family,weight='bold' if 'bold' in name else 'normal'))
    def _relpath(value):
        value=Path(value).resolve()
        return value.relative_to(ctx.output) if value.is_relative_to(ctx.output) else value.relative_to(ctx.root)
    def _savefig(figure,path,**kwargs):
        from matplotlib.transforms import Bbox
        crop=json.loads((ctx.root/'configs/paper/figure_layout.json').read_text())['pdf_crops'].get(Path(path).stem,[0,0,0,0])
        if any(crop):
            left,bottom,right,top=crop;width,height=figure.get_size_inches()*72
            kwargs['bbox_inches']=Bbox.from_extents(left/72,bottom/72,(width-right)/72,(height-top)/72)
            kwargs['pad_inches']=0
        return figure.savefig(path,**kwargs)
    from pathlib import Path

    from collections import Counter

    import csv

    import json

    import os

    import matplotlib

    matplotlib.use('Agg')

    import matplotlib.pyplot as plt

    from matplotlib.font_manager import FontProperties

    from matplotlib.lines import Line2D

    from matplotlib.patches import Patch

    from matplotlib.text import Text

    import numpy as np

    with (series_root / 'plotted_series.csv').open(newline='') as f:
        ROWS = list(csv.DictReader(f))

    with (series_root / 'estimates.csv').open(newline='') as f:
        ESTIMATES = {r['estimate_id']: r for r in csv.DictReader(f)}

    BLUE = '#0072B2'

    ORANGE = '#D55E00'

    GREEN = '#009E73'

    PURPLE = '#CC79A7'

    SETTINGS = ['full_map', 'own_links']

    SNAMES = {'full_map': 'Full map', 'own_links': 'Own links'}

    NAMES = {'pair': 'Pair', 'line3': 'Three-node line', 'line4': 'Four-node line', 'line5': 'Five-node line', 'star3': 'Three-leaf star', 'star4': 'Four-leaf star', 'stem': 'Stem', 'triangle': 'Triangle'}

    NETS = list(dict.fromkeys((ESTIMATES[r['estimate_id']]['network_id'] for r in ROWS if r['figure_id'] == 'figure_offer_lifecycle')))

    CASES = [(n, s) for n in NETS for s in SETTINGS]

    STARCASES = [(n, s) for n in ['star3', 'star4'] for s in SETTINGS]

    plt.rcParams.update({'font.family': 'DejaVu Serif', 'font.size': 10, 'axes.titlesize': 10, 'axes.labelsize': 9.5, 'xtick.labelsize': 9, 'ytick.labelsize': 9, 'legend.fontsize': 9, 'pdf.fonttype': 42, 'ps.fonttype': 42, 'svg.fonttype': 'path', 'svg.hashsalt': 'even-shorter-appendix-g-approved', 'axes.unicode_minus': False, 'axes.spines.top': False, 'axes.spines.right': False})

    LEDGER = []

    LAYOUT = []

    ANNOTATIONS = []

    def raw(r):
        return ESTIMATES[r['estimate_id']]

    def select(fid, **criteria):
        return [r for r in ROWS if r['figure_id'] == fid and all((raw(r)[k] == str(v) for k, v in criteria.items()))]

    def one(fid, **criteria):
        rows = select(fid, **criteria)
        assert len(rows) == 1, (fid, criteria, len(rows))
        return rows[0]

    def val(v):
        return float(v) if v != '' else np.nan

    def keep(asset, r, actual, interval=None):
        expected = val(r['display_value'])
        assert np.isnan(actual) and np.isnan(expected) or abs(actual - expected) < 1e-12, (asset, r['estimate_id'], 'point', actual, expected)
        intended = None
        if interval is not None:
            intended = [val(r[k]) for k in ['ci_low', 'ci_high']]
            assert all((np.isnan(x) and np.isnan(y) or abs(x - y) < 1e-12 for x, y in zip(interval, intended)))
        LEDGER.append({'asset': asset, 'source_key': [r[k] for k in ['figure_id', 'panel', 'estimate_id', 'layer']], 'source_row': r.copy(), 'actual_value': None if np.isnan(actual) else float(actual), 'intended_interval': None if intended is None else [None if np.isnan(x) else float(x) for x in intended], 'actual_artist_interval': None if interval is None else [None if np.isnan(x) else float(x) for x in interval]})

    def point(ax, asset, r, pos, color, marker='o', horizontal=True):
        value = val(r['display_value'])
        lo = val(r['ci_low'])
        hi = val(r['ci_high'])
        assert np.isfinite(value), r['estimate_id']
        if np.isfinite(lo):
            errors = np.array([[max(0, value - lo)], [max(0, hi - value)]])
            if horizontal:
                artist = ax.errorbar(value, pos, xerr=errors, fmt=marker, color=color, markersize=4, capsize=2, elinewidth=1)
            else:
                artist = ax.errorbar(pos, value, yerr=errors, fmt=marker, color=color, markersize=4, capsize=2, elinewidth=1)
            segment = artist[2][0].get_segments()[0]
            endpoints = segment[:, 0] if horizontal else segment[:, 1]
            keep(asset, r, float(artist[0].get_xdata()[0] if horizontal else artist[0].get_ydata()[0]), [float(x) for x in endpoints])
        else:
            ax.scatter([value] if horizontal else [pos], [pos] if horizontal else [value], marker=marker, facecolors='white', edgecolors=color, s=30)
            keep(asset, r, value, [np.nan, np.nan])

    def save(fig, asset):
        for t in fig.findobj(Text):
            path = FONT / ('Times-Bold.ttf' if t.get_fontweight() in ('bold', 'semibold', 700) else 'Times-Regular.ttf')
            t.set_fontproperties(FontProperties(fname=_font(str(path)), size=t.get_fontsize()))
        fig.canvas.draw()
        renderer = fig.canvas.get_renderer()
        W, H = fig.canvas.get_width_height()
        texts = []
        for t in fig.findobj(Text):
            if not t.get_visible() or not t.get_text():
                continue
            b = t.get_window_extent(renderer)
            assert t.get_fontsize() >= 9, (asset, 'font', t.get_text())
            assert b.x0 >= -0.75 and b.y0 >= -0.75 and (b.x1 <= W + 0.75) and (b.y1 <= H + 0.75), (asset, 'crop', t.get_text(), list(b.bounds), (W, H))
            texts.append({'text': t.get_text(), 'font_pt': t.get_fontsize(), 'bounds_px': list(b.bounds)})
        for ext in ['pdf', 'svg', 'png']:
            dest = DEST / (asset + '.' + ext)
            assert dest.resolve().is_relative_to(ROOT)
            metadata = {'Creator': 'Approved even-shorter Appendix G; frozen display records', 'CreationDate': None, 'ModDate': None} if ext == 'pdf' else {'Creator': 'Approved even-shorter Appendix G; frozen display records', 'Date': None} if ext == 'svg' else {'Software': 'Approved even-shorter Appendix G'}
            _savefig(fig, dest, format=ext, dpi=180, facecolor='white', metadata=metadata)
        LAYOUT.append({'asset': asset, 'width_pt': fig.get_figwidth() * 72, 'height_pt': fig.get_figheight() * 72, 'minimum_font_pt': min((t['font_pt'] for t in texts)), 'all_visible_text_inside_canvas': True, 'texts': texts})
        plt.close(fig)

    def style_rate(ax):
        ax.set_xlim(-2, 103)
        ax.set_xticks([0, 25, 50, 75, 100])
        ax.grid(axis='x', alpha=0.15, linewidth=0.5)
        ax.set_axisbelow(True)

    import re

    counts_path = inputs / 'offers/C_exclusion.tex'

    counts_text = counts_path.read_text()

    pairs = [tuple(map(int, x)) for x in re.findall('&\\s*(\\d+)\\s*&\\s*(\\d+)\\s*\\\\\\\\', counts_text)]

    assert pairs == [(9, 7), (0, 0), (26, 7), (27, 35), (62, 49)], pairs

    asset = 'figure_g_matchings_exclusion_counts'

    fig, axs = plt.subplots(2, 1, figsize=(7, 5.25), dpi=144, gridspec_kw={'height_ratios': [3, 4]})

    fig.subplots_adjust(left=0.31, right=0.8, bottom=0.2, top=0.82, hspace=0.82)

    matchings = list(dict.fromkeys((raw(r)['entity'] for r in select('figure_line5_matchings_and_exclusion', metric='exact_matching_fraction'))))

    categories = ['no_C_requested_decision_before_both_neighbours_dealt_or_round_end', 'C_had_requested_decision_but_made_no_valid_offer', 'C_made_offers_but_none_had_a_recipient_response_opportunity', 'at_least_one_C_offer_had_a_recipient_response_opportunity_but_no_C_deal']

    exlabels = ['C was not asked to act', 'C was asked to act,\nbut made no offer', 'C made offers;\nno recipient could respond', 'C made offers;\na recipient could respond']

    for ax, kind, items, labels, xlabel, title in [(axs[0], 'matching', matchings, [m.replace('-', '–').replace(';', ' + ') for m in matchings], 'Matching frequency (%)', 'Final matching'), (axs[1], 'exclusion', categories, exlabels, 'Share of C-excluded rounds (%)', 'Routes to C’s exclusion')]:
        for i, item in enumerate(items):
            for k, setting in enumerate(SETTINGS):
                if kind == 'matching':
                    r = one('figure_line5_matchings_and_exclusion', information_setting=setting, metric='exact_matching_fraction', entity=item)
                else:
                    r = one('figure_line5_matchings_and_exclusion', information_setting=setting, metric='partition_fraction', category=item)
                point(ax, asset, r, i + (k - 0.5) * 0.32, BLUE if k == 0 else ORANGE, 'o' if k == 0 else 's')
        ax.set_yticks(range(len(items)), labels)
        ax.set_ylim(len(items) - 0.55, -0.55)
        style_rate(ax)
        ax.set_xlabel(xlabel, fontsize=9.5)
        ax.set_title(title, fontsize=10, loc='left', pad=7)

    axs[0].axvline(100 / 3, color='0.5', linestyle=':', linewidth=0.8)

    fig.legend(handles=[Line2D([], [], color=BLUE, marker='o', ls='', label='Full-map information'), Line2D([], [], color=ORANGE, marker='s', ls='', label='Own-links information'), Line2D([], [], color='0.5', linestyle=':', label='Uniform maximum matching (top panel)')], loc='upper center', bbox_to_anchor=(0.59, 1.0), ncol=1, frameon=False, fontsize=9.5, labelspacing=0.2)

    box = axs[1].get_position()

    fig.text(0.9, box.y1 + 0.07, 'Total rounds', ha='center', va='bottom', fontsize=10)

    fig.text(0.845, box.y1 + 0.025, 'Full map', ha='center', va='bottom', fontsize=9.5)

    fig.text(0.946, box.y1 + 0.025, 'Own links', ha='center', va='bottom', fontsize=9.5)

    for i, (full, own) in enumerate(pairs[:4]):
        axs[1].text(1.09, i, str(full), transform=axs[1].get_yaxis_transform(), ha='center', va='center', fontsize=10, clip_on=False)
        axs[1].text(1.3, i, str(own), transform=axs[1].get_yaxis_transform(), ha='center', va='center', fontsize=10, clip_on=False)
        ANNOTATIONS.append({'asset': asset, 'row': i, 'texts': [str(full), str(own)], 'full_map': full, 'own_links': own, 'source': 'C_exclusion.tex pooled counts', 'population': 'C-excluded rounds, not offers or independent episodes'})

    total = f'Total C-excluded rounds: {pairs[4][0]} (full map), {pairs[4][1]} (own links)'

    fig.text(0.55, 0.055, total, ha='center', va='center', fontsize=10)

    ANNOTATIONS.append({'asset': asset, 'text': total, 'full_map': pairs[4][0], 'own_links': pairs[4][1], 'source': 'C_exclusion.tex pooled totals'})

    save(fig, asset)

    assert len(LEDGER) == 14

    for name, value in [('FIGURE_VALUE_LEDGER.json', LEDGER), ('FIGURE_LAYOUT_CHECKS.json', LAYOUT), ('FIGURE_COUNT_ANNOTATIONS.json', ANNOTATIONS)]:
        (EDIT / name).write_text(json.dumps(value, indent=2, ensure_ascii=False, allow_nan=False) + '\n')

    print(json.dumps({'retained_plotted_estimates': len(LEDGER), 'count_annotations': len(ANNOTATIONS), 'paper_pdf_built': False}))


def _draw_17(ctx):

    from pathlib import Path
    from types import SimpleNamespace
    import shutil
    from matplotlib.font_manager import findfont
    jobdir=ctx.folder('render_jobs/job_17')
    inputs=ctx.output/'render_inputs';series_root=inputs/'rule_based'
    REV=WORK=OUT=EDIT=SHORT=DEST=E=D=STAGE=PHASE=ROOT=C=PROJECT=RESULTS=FIGURES=jobdir
    I=inputs;SRC=inputs/'exploratory';FONT=FONTS=ctx.folder('render_fonts')
    SOURCE=series_root
    DATA=ctx.output/'planned/data'
    LINK_DATA=DATA/'completed_links';EARN_DATA=DATA/'section_6'
    options=SimpleNamespace(without_ranges=True,destination=str(jobdir))
    args=SimpleNamespace(variant='revised');REVISED=True
    font_path=Path(findfont('DejaVu Sans'))
    (jobdir/'figures').mkdir(exist_ok=True);(jobdir/'checks').mkdir(exist_ok=True)
    def _font(value):
        name=Path(value).name.lower()
        family='DejaVu Serif' if 'times' in name else 'DejaVu Sans'
        from matplotlib.font_manager import FontProperties
        return findfont(FontProperties(family=family,weight='bold' if 'bold' in name else 'normal'))
    def _relpath(value):
        value=Path(value).resolve()
        return value.relative_to(ctx.output) if value.is_relative_to(ctx.output) else value.relative_to(ctx.root)
    def _savefig(figure,path,**kwargs):
        from matplotlib.transforms import Bbox
        crop=json.loads((ctx.root/'configs/paper/figure_layout.json').read_text())['pdf_crops'].get(Path(path).stem,[0,0,0,0])
        if any(crop):
            left,bottom,right,top=crop;width,height=figure.get_size_inches()*72
            kwargs['bbox_inches']=Bbox.from_extents(left/72,bottom/72,(width-right)/72,(height-top)/72)
            kwargs['pad_inches']=0
        return figure.savefig(path,**kwargs)
    from pathlib import Path

    import csv

    import hashlib

    import json

    import os

    for variable, rel in [('MPLCONFIGDIR', 'cache/matplotlib'), ('XDG_CACHE_HOME', 'cache/xdg'), ('TMPDIR', 'tmp')]:
        location = STAGE / rel
        location.mkdir(parents=True, exist_ok=True)
        os.environ[variable] = str(location)

    import matplotlib

    matplotlib.use('Agg')

    import matplotlib.pyplot as plt

    from matplotlib.font_manager import FontProperties

    from matplotlib.lines import Line2D

    from matplotlib.text import Text

    import numpy as np

    with (series_root / 'plotted_series.csv').open(newline='') as stream:
        ROWS = list(csv.DictReader(stream))

    COHORTS = [('equal_split', 'full_map', 'Equal split'), ('zero_intelligence', 'full_map', 'Zero intelligence'), ('adaptive_aspiration', 'full_map', 'Adaptive aspiration'), ('llm', 'full_map', 'LLM: full map'), ('llm', 'own_links', 'LLM: own links')]

    COLORS = ['#000000', '#0072B2', '#D55E00', '#009E73', '#216340']

    MARKERS = ['o', 's', '^', 'D', 'v']

    NAMES = {'pair': 'Pair', 'line3': 'Three-node line', 'line4': 'Four-node line', 'line5': 'Five-node line', 'star3': 'Three-leaf star', 'star4': 'Four-leaf star', 'stem': 'Stem', 'triangle': 'Triangle'}

    plt.rcParams.update({'font.family': 'DejaVu Serif', 'font.size': 10, 'axes.titlesize': 10.5, 'axes.labelsize': 10, 'xtick.labelsize': 10, 'ytick.labelsize': 10, 'legend.fontsize': 10, 'pdf.fonttype': 42, 'ps.fonttype': 42, 'svg.fonttype': 'path', 'svg.hashsalt': 'even-shorter-appendix-i', 'axes.unicode_minus': False, 'axes.spines.top': False, 'axes.spines.right': False, 'axes.linewidth': 0.6, 'lines.linewidth': 1, 'xtick.major.width': 0.6, 'ytick.major.width': 0.6})

    LEDGER = []

    LAYOUT = []

    def select(fid, **criteria):
        return [r for r in ROWS if r['figure_id'] == fid and all((r[k] == str(v) for k, v in criteria.items()))]

    def one(fid, **criteria):
        matches = select(fid, **criteria)
        assert len(matches) == 1, (fid, criteria, len(matches))
        return matches[0]

    def keep(asset, row, value, interval):
        expected = [float(row[k]) for k in ['display_point', 'display_lower', 'display_upper']]
        assert np.allclose([value, *interval], expected, rtol=0, atol=1e-12), (asset, row['source_statistic_id'])
        LEDGER.append({'asset': asset, 'source_row': row.copy(), 'actual_value': float(value), 'actual_interval': [float(x) for x in interval]})

    def point(ax, asset, row, y, color, marker):
        value, lower, upper = [float(row[k]) for k in ['display_point', 'display_lower', 'display_upper']]
        artist = ax.errorbar(value, y, xerr=[[max(0, value - lower)], [max(0, upper - value)]], fmt=marker, color=color, markersize=3.3, capsize=1.5, elinewidth=0.8, markeredgewidth=0.6)
        keep(asset, row, artist[0].get_xdata()[0], artist[2][0].get_segments()[0][:, 0])

    def curve(ax, asset, records, color, marker, linestyle):
        records = sorted(records, key=lambda r: int(r['round']))
        assert [int(r['round']) for r in records] == list(range(1, 25))
        x = np.array([int(r['round']) for r in records])
        mean, lower, upper = [np.array([float(r[k]) for r in records]) for k in ['display_point', 'display_lower', 'display_upper']]
        band = ax.fill_between(x, lower, upper, color=color, alpha=0.16, linewidth=0)
        line, = ax.plot(x, mean, color=color, marker=marker, linestyle=linestyle, markersize=2.8, markevery=[0, 5, 11, 17, 23], linewidth=1, markeredgewidth=0.6)
        vertices = np.concatenate([path.vertices for path in band.get_paths()])
        for i, row in enumerate(records):
            values = vertices[np.isclose(vertices[:, 0], x[i], atol=1e-12, rtol=0), 1]
            keep(asset, row, line.get_ydata()[i], [values.min(), values.max()])

    def save(fig, asset):
        for text in fig.findobj(Text):
            bold = text.get_fontweight() in ['bold', 'semibold', 700]
            text.set_fontproperties(FontProperties(fname=_font(str(FONT / ('Times-Bold.ttf' if bold else 'Times-Regular.ttf'))), size=text.get_fontsize()))
        fig.canvas.draw()
        renderer = fig.canvas.get_renderer()
        width, height = fig.canvas.get_width_height()
        text_rows = []
        for text in fig.findobj(Text):
            if not text.get_visible() or not text.get_text():
                continue
            box = text.get_window_extent(renderer)
            assert text.get_fontsize() >= 10, (asset, 'small font', text.get_text())
            assert box.x0 >= -0.75 and box.y0 >= -0.75 and (box.x1 <= width + 0.75) and (box.y1 <= height + 0.75), (asset, 'clipped', text.get_text(), list(box.bounds))
            text_rows.append({'text': text.get_text(), 'font_pt': text.get_fontsize(), 'bounds_px': list(box.bounds)})
        for ext in ['pdf', 'svg', 'png']:
            path = DEST / (asset + '.' + ext)
            assert path.resolve().is_relative_to(ROOT)
            metadata = {'Creator': 'Approved Appendix I revision; frozen estimates', 'CreationDate': None, 'ModDate': None} if ext == 'pdf' else {'Creator': 'Approved Appendix I revision; frozen estimates', 'Date': None} if ext == 'svg' else {'Software': 'Approved Appendix I revision'}
            _savefig(fig, path, format=ext, dpi=180, facecolor='white', metadata=metadata)
        LAYOUT.append({'asset': asset, 'width_bp': fig.get_figwidth() * 72, 'height_bp': fig.get_figheight() * 72, 'axis_widths_bp': [ax.get_position().width * fig.get_figwidth() * 72 for ax in fig.axes], 'minimum_font_pt': min((t['font_pt'] for t in text_rows)), 'visible_text_inside_canvas': True, 'texts': text_rows})
        plt.close(fig)

    asset = 'figure_i_primary_profiles_full_map'

    classes = list(dict.fromkeys(((r['network_id'], r['class_id']) for r in select('figure_01_earnings'))))

    assert len(classes) == 16

    fig, axes = plt.subplots(1, 3, figsize=(7, 6.7), sharey=True, dpi=144)

    fig.subplots_adjust(left=0.22, right=0.985, bottom=0.105, top=0.89, wspace=0.13)

    for ax, fid, title, xlabel in zip(axes, ['figure_01_earnings', 'figure_02_participation', 'figure_03_conditional_share'], ['Mean earnings', 'Participation', 'Conditional share'], ['Points per agent\nper round', '% of rounds', '% of deal points']):
        for j, (agent, setting, _) in enumerate(COHORTS[:4]):
            for i, (network, cls) in enumerate(classes):
                row = one(fid, network_id=network, class_id=cls, agent=agent, information_setting=setting)
                point(ax, asset, row, i + (j - 1.5) * 0.15, COLORS[j], MARKERS[j])
        ax.set_ylim(15.65, -0.65)
        ax.set_xlim(-0.7, 24.7) if fid == 'figure_01_earnings' else ax.set_xlim(-3, 103)
        ax.set_xticks([0, 12, 24] if fid == 'figure_01_earnings' else [0, 50, 100])
        ax.set_title(title)
        ax.set_xlabel(xlabel)
        ax.grid(axis='x', color='#dddddd', linewidth=0.5)
        ax.set_axisbelow(True)
        for i in range(15):
            if classes[i][0] != classes[i + 1][0]:
                ax.axhline(i + 0.5, color='#dddddd', linewidth=0.5)

    axes[0].set_yticks(range(16), [NAMES[network] + '\n' + cls.replace('|', ', ') for network, cls in classes])

    handles = [Line2D([], [], color=COLORS[j], marker=MARKERS[j], linestyle='', label=cohort[2], markersize=4) for j, cohort in enumerate(COHORTS[:4])]

    fig.legend(handles=handles, loc='upper center', bbox_to_anchor=(0.6, 0.995), ncol=2, frameon=False, handletextpad=0.4, columnspacing=1.8, labelspacing=0.5)

    save(fig, asset)

    assert len(LEDGER) == 192

    for name, value in [('FIGURE_VALUE_LEDGER.json', LEDGER), ('FIGURE_LAYOUT_CHECKS.json', LAYOUT)]:
        (STAGE / name).write_text(json.dumps(value, indent=2) + '\n')

    print(json.dumps({'retained_records': len(LEDGER), 'minimum_font_pt': LAYOUT[0]['minimum_font_pt'], 'paper_rebuilt': False}))


def _draw_18(ctx):

    from pathlib import Path
    from types import SimpleNamespace
    import shutil
    from matplotlib.font_manager import findfont
    jobdir=ctx.folder('render_jobs/job_18')
    inputs=ctx.output/'render_inputs';series_root=inputs/'rule_based'
    REV=WORK=OUT=EDIT=SHORT=DEST=E=D=STAGE=PHASE=ROOT=C=PROJECT=RESULTS=FIGURES=jobdir
    I=inputs;SRC=inputs/'exploratory';FONT=FONTS=ctx.folder('render_fonts')
    SOURCE=series_root
    DATA=ctx.output/'planned/data'
    LINK_DATA=DATA/'completed_links';EARN_DATA=DATA/'section_6'
    options=SimpleNamespace(without_ranges=True,destination=str(jobdir))
    args=SimpleNamespace(variant='revised');REVISED=True
    font_path=Path(findfont('DejaVu Sans'))
    (jobdir/'figures').mkdir(exist_ok=True);(jobdir/'checks').mkdir(exist_ok=True)
    def _font(value):
        name=Path(value).name.lower()
        family='DejaVu Serif' if 'times' in name else 'DejaVu Sans'
        from matplotlib.font_manager import FontProperties
        return findfont(FontProperties(family=family,weight='bold' if 'bold' in name else 'normal'))
    def _relpath(value):
        value=Path(value).resolve()
        return value.relative_to(ctx.output) if value.is_relative_to(ctx.output) else value.relative_to(ctx.root)
    def _savefig(figure,path,**kwargs):
        from matplotlib.transforms import Bbox
        crop=json.loads((ctx.root/'configs/paper/figure_layout.json').read_text())['pdf_crops'].get(Path(path).stem,[0,0,0,0])
        if any(crop):
            left,bottom,right,top=crop;width,height=figure.get_size_inches()*72
            kwargs['bbox_inches']=Bbox.from_extents(left/72,bottom/72,(width-right)/72,(height-top)/72)
            kwargs['pad_inches']=0
        return figure.savefig(path,**kwargs)
    from pathlib import Path

    import csv

    import hashlib

    import json

    import os

    for variable, rel in [('MPLCONFIGDIR', 'cache/matplotlib'), ('XDG_CACHE_HOME', 'cache/xdg'), ('TMPDIR', 'tmp')]:
        location = STAGE / rel
        location.mkdir(parents=True, exist_ok=True)
        os.environ[variable] = str(location)

    import matplotlib

    matplotlib.use('Agg')

    import matplotlib.pyplot as plt

    from matplotlib.font_manager import FontProperties

    from matplotlib.lines import Line2D

    from matplotlib.text import Text

    import numpy as np

    with (series_root / 'plotted_series.csv').open(newline='') as stream:
        ROWS = list(csv.DictReader(stream))

    COHORTS = [('equal_split', 'full_map', 'Equal split'), ('zero_intelligence', 'full_map', 'Zero intelligence'), ('adaptive_aspiration', 'full_map', 'Adaptive aspiration'), ('llm', 'full_map', 'LLM: full map'), ('llm', 'own_links', 'LLM: own links')]

    COLORS = ['#555555', '#006880', '#925000', '#49318A', '#216340']

    MARKERS = ['o', 's', '^', 'D', 'v']

    NAMES = {'pair': 'Pair', 'line3': 'Three-node line', 'line4': 'Four-node line', 'line5': 'Five-node line', 'star3': 'Three-leaf star', 'star4': 'Four-leaf star', 'stem': 'Stem', 'triangle': 'Triangle'}

    plt.rcParams.update({'font.family': 'DejaVu Serif', 'font.size': 10, 'axes.titlesize': 10.5, 'axes.labelsize': 10, 'xtick.labelsize': 10, 'ytick.labelsize': 10, 'legend.fontsize': 10, 'pdf.fonttype': 42, 'ps.fonttype': 42, 'svg.fonttype': 'path', 'svg.hashsalt': 'even-shorter-appendix-i', 'axes.unicode_minus': False, 'axes.spines.top': False, 'axes.spines.right': False, 'axes.linewidth': 0.6, 'lines.linewidth': 1, 'xtick.major.width': 0.6, 'ytick.major.width': 0.6})

    LEDGER = []

    LAYOUT = []

    def select(fid, **criteria):
        return [r for r in ROWS if r['figure_id'] == fid and all((r[k] == str(v) for k, v in criteria.items()))]

    def one(fid, **criteria):
        matches = select(fid, **criteria)
        assert len(matches) == 1, (fid, criteria, len(matches))
        return matches[0]

    def keep(asset, row, value, interval):
        expected = [float(row[k]) for k in ['display_point', 'display_lower', 'display_upper']]
        assert np.allclose([value, *interval], expected, rtol=0, atol=1e-12), (asset, row['source_statistic_id'])
        LEDGER.append({'asset': asset, 'source_row': row.copy(), 'actual_value': float(value), 'actual_interval': [float(x) for x in interval]})

    def point(ax, asset, row, y, color, marker):
        value, lower, upper = [float(row[k]) for k in ['display_point', 'display_lower', 'display_upper']]
        artist = ax.errorbar(value, y, xerr=[[max(0, value - lower)], [max(0, upper - value)]], fmt=marker, color=color, markersize=3.3, capsize=1.5, elinewidth=0.8, markeredgewidth=0.6)
        keep(asset, row, artist[0].get_xdata()[0], artist[2][0].get_segments()[0][:, 0])

    def curve(ax, asset, records, color, marker, linestyle):
        records = sorted(records, key=lambda r: int(r['round']))
        assert [int(r['round']) for r in records] == list(range(1, 25))
        x = np.array([int(r['round']) for r in records])
        mean, lower, upper = [np.array([float(r[k]) for r in records]) for k in ['display_point', 'display_lower', 'display_upper']]
        band = ax.fill_between(x, lower, upper, color=color, alpha=0.16, linewidth=0)
        line, = ax.plot(x, mean, color=color, marker=marker, linestyle=linestyle, markersize=2.8, markevery=[0, 5, 11, 17, 23], linewidth=1, markeredgewidth=0.6)
        vertices = np.concatenate([path.vertices for path in band.get_paths()])
        for i, row in enumerate(records):
            values = vertices[np.isclose(vertices[:, 0], x[i], atol=1e-12, rtol=0), 1]
            keep(asset, row, line.get_ydata()[i], [values.min(), values.max()])

    def save(fig, asset):
        for text in fig.findobj(Text):
            bold = text.get_fontweight() in ['bold', 'semibold', 700]
            text.set_fontproperties(FontProperties(fname=_font(str(FONT / ('Times-Bold.ttf' if bold else 'Times-Regular.ttf'))), size=text.get_fontsize()))
        fig.canvas.draw()
        renderer = fig.canvas.get_renderer()
        width, height = fig.canvas.get_width_height()
        text_rows = []
        for text in fig.findobj(Text):
            if not text.get_visible() or not text.get_text():
                continue
            box = text.get_window_extent(renderer)
            assert text.get_fontsize() >= 10, (asset, 'small font', text.get_text())
            assert box.x0 >= -0.75 and box.y0 >= -0.75 and (box.x1 <= width + 0.75) and (box.y1 <= height + 0.75), (asset, 'clipped', text.get_text(), list(box.bounds))
            text_rows.append({'text': text.get_text(), 'font_pt': text.get_fontsize(), 'bounds_px': list(box.bounds)})
        for ext in ['pdf', 'svg', 'png']:
            path = DEST / (asset + '.' + ext)
            assert path.resolve().is_relative_to(ROOT)
            metadata = {'Creator': 'Approved Appendix I revision; frozen estimates', 'CreationDate': None, 'ModDate': None} if ext == 'pdf' else {'Creator': 'Approved Appendix I revision; frozen estimates', 'Date': None} if ext == 'svg' else {'Software': 'Approved Appendix I revision'}
            _savefig(fig, path, format=ext, dpi=180, facecolor='white', metadata=metadata)
        LAYOUT.append({'asset': asset, 'width_bp': fig.get_figwidth() * 72, 'height_bp': fig.get_figheight() * 72, 'axis_widths_bp': [ax.get_position().width * fig.get_figwidth() * 72 for ax in fig.axes], 'minimum_font_pt': min((t['font_pt'] for t in text_rows)), 'visible_text_inside_canvas': True, 'texts': text_rows})
        plt.close(fig)

    asset = 'figure_i_five_node_and_star_earnings'

    fig = plt.figure(figsize=(7, 4.3), dpi=144)

    gap_ax = fig.add_axes([0.215, 0.18, 0.275, 0.68])

    earn_ax = fig.add_axes([0.65, 0.18, 0.335, 0.68])

    positions = []

    headers = []

    cursor = 0

    for group, label in [(0, 'Main sample'), (1, 'Matched full map'), (2, 'Matched own links')]:
        headers.append((cursor, label))
        cohorts = COHORTS if group == 0 else [*COHORTS[:3], COHORTS[3 if group == 1 else 4]]
        for j, cohort in enumerate(cohorts):
            positions.append((cursor + 1 + j, group, cohort))
        cursor += len(cohorts) + 1.6

    for pos, group, cohort in positions:
        agent, info, name = cohort
        sample = 'main' if group == 0 and agent != 'llm' else 'matched' if agent != 'llm' else 'llm_original'
        setting = info if group == 0 or agent == 'llm' else 'full_map' if group == 1 else 'own_links'
        row = one('figure_04_five_node_contrasts', panel=f'{group}/line5_endpoint_minus_centre', sample=sample, agent=agent, information_setting=setting)
        j = next((j for j, cohort in enumerate(COHORTS) if cohort[0] == agent and (agent != 'llm' or cohort[1] == info)))
        point(gap_ax, asset, row, pos, COLORS[j], MARKERS[j])

    gap_ax.set_ylim(cursor - 0.9, -0.6)

    gap_ax.set_xlim(-2, 4.2)

    gap_ax.set_xticks([-2, 0, 2, 4])

    gap_ax.set_yticks([p[0] for p in positions], [p[2][2] for p in positions])

    gap_ax.axvline(0, color='#777777', linestyle=':', linewidth=0.8)

    gap_ax.set_title('Five-node line:\nEndpoints minus C')

    gap_ax.set_xlabel('Points per agent\nper round')

    gap_ax.grid(axis='x', color='#dddddd', linewidth=0.5)

    gap_ax.set_axisbelow(True)

    for y, label in headers:
        height = fig.transFigure.inverted().transform(gap_ax.transData.transform((0, y)))[1]
        fig.text(0.005, height, label, fontsize=10, fontweight='bold', va='center')

    earn_ax.set_xlim(0.5, 24.5)

    earn_ax.set_xticks([1, 12, 24])

    earn_ax.set_ylim(-0.7, 24.7)

    earn_ax.set_yticks([0, 12, 24])

    earn_ax.axvspan(12, 24.5, color='#eeeeee', zorder=0)

    earn_ax.axvline(12, color='#777777', linestyle=':', linewidth=0.7, zorder=1)

    earn_ax.grid(axis='y', color='#dddddd', linewidth=0.5)

    earn_ax.set_axisbelow(True)

    star_handles = []

    for cls, color, marker, linestyle in [('H', '#006880', 'o', 'solid'), ('L1|L2|L3|L4', '#925000', 's', 'dashed')]:
        records = select('figure_05b_adaptive_earnings', network_id='star4', class_id=cls)
        curve(earn_ax, asset, records, color, marker, linestyle)
        star_handles.append(Line2D([], [], color=color, marker=marker, linestyle=linestyle, label=cls.replace('|', ', '), markersize=3))

    earn_ax.set_title('Four-leaf star:\nAdaptive aspiration earnings')

    earn_ax.set_xlabel('Round')

    earn_ax.set_ylabel('Points per agent\nper round')

    earn_ax.legend(handles=star_handles, loc='center left', bbox_to_anchor=(0.44, 0.48), frameon=False, handlelength=1.5, handletextpad=0.35, borderaxespad=0)

    save(fig, asset)

    assert len(LEDGER) == 61

    for name, value in [('FIGURE_VALUE_LEDGER.json', LEDGER), ('FIGURE_LAYOUT_CHECKS.json', LAYOUT)]:
        (STAGE / name).write_text(json.dumps(value, indent=2) + '\n')

    print(json.dumps({'retained_records': len(LEDGER), 'minimum_font_pt': LAYOUT[0]['minimum_font_pt'], 'paper_rebuilt': False}))


def _draw_19(ctx):

    from pathlib import Path
    from types import SimpleNamespace
    import shutil
    from matplotlib.font_manager import findfont
    jobdir=ctx.folder('render_jobs/job_19')
    inputs=ctx.output/'render_inputs';series_root=inputs/'human'
    REV=WORK=OUT=EDIT=SHORT=DEST=E=D=STAGE=PHASE=ROOT=C=PROJECT=RESULTS=FIGURES=jobdir
    I=inputs;SRC=inputs/'exploratory';FONT=FONTS=ctx.folder('render_fonts')
    SOURCE=series_root
    DATA=ctx.output/'planned/data'
    LINK_DATA=DATA/'completed_links';EARN_DATA=DATA/'section_6'
    options=SimpleNamespace(without_ranges=True,destination=str(jobdir))
    args=SimpleNamespace(variant='revised');REVISED=True
    font_path=Path(findfont('DejaVu Sans'))
    (jobdir/'figures').mkdir(exist_ok=True);(jobdir/'checks').mkdir(exist_ok=True)
    def _font(value):
        name=Path(value).name.lower()
        family='DejaVu Serif' if 'times' in name else 'DejaVu Sans'
        from matplotlib.font_manager import FontProperties
        return findfont(FontProperties(family=family,weight='bold' if 'bold' in name else 'normal'))
    def _relpath(value):
        value=Path(value).resolve()
        return value.relative_to(ctx.output) if value.is_relative_to(ctx.output) else value.relative_to(ctx.root)
    def _savefig(figure,path,**kwargs):
        from matplotlib.transforms import Bbox
        crop=json.loads((ctx.root/'configs/paper/figure_layout.json').read_text())['pdf_crops'].get(Path(path).stem,[0,0,0,0])
        if any(crop):
            left,bottom,right,top=crop;width,height=figure.get_size_inches()*72
            kwargs['bbox_inches']=Bbox.from_extents(left/72,bottom/72,(width-right)/72,(height-top)/72)
            kwargs['pad_inches']=0
        return figure.savefig(path,**kwargs)
    from pathlib import Path

    import argparse

    import hashlib

    import json

    import os

    DEST.mkdir(parents=True, exist_ok=True)

    for name in ['cache/matplotlib', 'cache/xdg', 'tmp']:
        (PHASE / name).mkdir(parents=True, exist_ok=True)

    import matplotlib

    matplotlib.use('Agg')

    import matplotlib.pyplot as plt

    from matplotlib.font_manager import FontProperties

    from matplotlib.lines import Line2D

    from matplotlib.text import Text

    import numpy as np

    ROWS = json.loads((inputs / 'human.json').read_text())

    HUMAN, FULL, OWN, GRID = ('#964B00', '#17629D', '#65529B', '#dddddd')

    COLORS = {'human': HUMAN, 'full_map': FULL, 'own_links': OWN}

    MARKERS = {'human': 'o', 'full_map': 's', 'own_links': 'D'}

    plt.rcParams.update({'font.family': 'DejaVu Serif', 'font.size': 10, 'axes.titlesize': 10, 'axes.labelsize': 10, 'xtick.labelsize': 10, 'ytick.labelsize': 10, 'legend.fontsize': 10, 'pdf.fonttype': 42, 'ps.fonttype': 42, 'svg.fonttype': 'path', 'svg.hashsalt': 'shorter-appendix-j-approved', 'axes.unicode_minus': False, 'axes.spines.top': False, 'axes.spines.right': False, 'axes.linewidth': 0.6, 'lines.linewidth': 1, 'xtick.major.width': 0.6, 'ytick.major.width': 0.6})

    LEDGER, LAYOUT, ARTISTS = ([], [], [])

    def one(figure, panel, series):
        found = [r for r in ROWS if (r['figure'], r['panel'], r['series']) == (figure, panel, series)]
        assert len(found) == 1, (figure, panel, series)
        return found[0]

    def jitter(key, n, width):
        seed = int.from_bytes(hashlib.sha256(key.encode()).digest()[:8], 'big')
        return np.random.default_rng(seed).uniform(-width, width, n)

    def points(ax, asset, row, position, color, marker, raw=False, ci=False, horizontal=False):
        mean = float(row['estimate'])
        raw_values = json.loads(row['raw_values'])
        observed = None
        if raw:
            values = np.array(list(raw_values.values()), dtype=float)
            offsets = jitter(row['figure'] + row['panel'] + row['series'] + str(position), len(values), 0.08 if horizontal else 0.047)
            x, y = (values, position + offsets) if horizontal else (position + offsets, values)
            cloud = ax.scatter(x, y, s=8, marker=marker, facecolors='white', edgecolors=color, linewidths=0.6, zorder=3)
            observed = [float(v) for v in cloud.get_offsets()[:, 0 if horizontal else 1]]
            assert observed == list(raw_values.values())
        endpoints = None
        if ci:
            lower, upper = (float(row['ci_lower']), float(row['ci_upper']))
            assert lower <= mean <= upper
            error = [[mean - lower], [upper - mean]]
            if horizontal:
                artist = ax.errorbar(mean, position, xerr=error, fmt='none', ecolor=color, elinewidth=0.9, capsize=2, zorder=4)
            else:
                artist = ax.errorbar(position, mean, yerr=error, fmt='none', ecolor=color, elinewidth=0.9, capsize=2, zorder=4)
            endpoints = [float(v) for v in artist[2][0].get_segments()[0][:, 0 if horizontal else 1]]
            assert all((abs(a - b) < 1e-12 for a, b in zip(endpoints, [lower, upper])))
        x, y = (mean, position) if horizontal else (position, mean)
        point = ax.scatter([x], [y], s=24, marker=marker, facecolors=color, edgecolors='#222222', linewidths=0.4, zorder=5)
        actual = float(point.get_offsets()[0, 0 if horizontal else 1])
        assert actual == mean
        LEDGER.append({'asset': asset, 'source_key': [row[k] for k in ['figure', 'panel', 'series']], 'source_row': row.copy(), 'actual_mean': actual, 'actual_artist_interval': endpoints, 'raw_markers_drawn': raw, 'actual_raw_values': observed})

    def legend(labels):
        return [Line2D([], [], marker=marker, color='none', markerfacecolor=color, markeredgecolor='#222222', markeredgewidth=0.4, markersize=4.8, label=label) for label, color, marker in labels]

    def style(ax, percent=False):
        ax.grid(axis='y', color=GRID, linewidth=0.5)
        ax.set_axisbelow(True)
        ax.tick_params(length=3, pad=3)
        ax.set_ylim(-3, 103) if percent else ax.set_ylim(-0.6, 24.6)
        ax.set_yticks([0, 25, 50, 75, 100] if percent else [0, 12, 24])

    def save(fig, asset):
        for text in fig.findobj(Text):
            bold = text.get_fontweight() in ['bold', 'semibold', 700]
            text.set_fontproperties(FontProperties(fname=_font(str(FONT / ('Times-Bold.ttf' if bold else 'Times-Regular.ttf'))), size=text.get_fontsize()))
        fig.canvas.draw()
        renderer = fig.canvas.get_renderer()
        width, height = fig.canvas.get_width_height()
        texts = []
        for text in fig.findobj(Text):
            if not text.get_visible() or not text.get_text():
                continue
            box = text.get_window_extent(renderer)
            assert text.get_fontsize() >= 10, (asset, 'font', text.get_text())
            assert box.x0 >= -0.75 and box.y0 >= -0.75 and (box.x1 <= width + 0.75) and (box.y1 <= height + 0.75), (asset, 'crop', text.get_text(), list(box.bounds))
            texts.append({'text': text.get_text(), 'font_pt': text.get_fontsize(), 'bounds_px': list(box.bounds)})
        for ext in ['pdf', 'svg', 'png']:
            path = DEST / (asset + '.' + ext)
            assert path.resolve().is_relative_to(ROOT)
            pass
            metadata = {'Creator': 'Approved shorter Appendix J; frozen presentation records', 'CreationDate': None, 'ModDate': None} if ext == 'pdf' else {'Creator': 'Approved shorter Appendix J; frozen presentation records', 'Date': None} if ext == 'svg' else {'Software': 'Approved shorter Appendix J'}
            _savefig(fig, path, format=ext, dpi=180, facecolor='white', metadata=metadata)
        LAYOUT.append({'asset': asset, 'width_bp': fig.get_figwidth() * 72, 'height_bp': fig.get_figheight() * 72, 'minimum_font_pt': min((t['font_pt'] for t in texts)), 'all_visible_text_inside_canvas': True, 'texts': texts, 'axes': [{'title': ax.get_title(), 'xlim': list(ax.get_xlim()), 'ylim': list(ax.get_ylim()), 'xticks': [float(v) for v in ax.get_xticks()], 'yticks': [float(v) for v in ax.get_yticks()]} for ax in fig.axes]})
        plt.close(fig)

    original_save = save

    def save(fig, asset):
        axes = []
        for ax in fig.axes:
            records = []
            for collection in ax.collections:
                record = {'type': type(collection).__name__, 'offsets': collection.get_offsets().tolist(), 'facecolors': collection.get_facecolors().tolist(), 'edgecolors': collection.get_edgecolors().tolist(), 'linewidths': collection.get_linewidths().tolist()}
                if hasattr(collection, 'get_sizes'):
                    record['sizes'] = collection.get_sizes().tolist()
                    record['marker_paths'] = [p.vertices.tolist() for p in collection.get_paths()]
                if hasattr(collection, 'get_segments'):
                    record['segments'] = [p.tolist() for p in collection.get_segments()]
                records.append(record)
            lines = [{'x': list(line.get_xdata()), 'y': list(line.get_ydata()), 'color': line.get_color(), 'style': line.get_linestyle(), 'marker': line.get_marker(), 'markersize': line.get_markersize()} for line in ax.lines]
            axes.append({'xlim': list(ax.get_xlim()), 'ylim': list(ax.get_ylim()), 'collections': records, 'lines': lines})
        ARTISTS.append({'asset': asset, 'axes': axes})
        original_save(fig, asset)

    asset = 'figure_j_earnings_full_map'

    old_titles = ['Three-node line\nHuman n = 11/12', 'Four-node line\nHuman n = 8/8', 'Three-leaf star\nHuman n = 7/8', 'Five-node line\nConfirmation (4/5)', 'Five-node line\nBona fide (10/10)', 'Triangle\nHuman n = 2/2', 'Stem: novice\nHuman n = 4/4', 'Stem: experienced\nHuman n = 4/4', 'Stem: prior sequential\nHuman n = 3/3']

    new_titles = ['Three-node line\n11 of 12 human runs used', 'Four-node line\n8 of 8 human runs used', 'Three-leaf star\n7 of 8 human runs used', 'Five-node line\nAcceptance requires\nconfirmation\n4 of 5 human runs used', 'Five-node line\nAcceptance completes\nthe deal\n10 of 10 human runs used', 'Triangle\n2 of 2 human runs used', 'Stem: no prior experience\n4 of 4 human runs used', 'Stem: prior experiment\non a different network\n4 of 4 human runs used', 'Stem: prior task with\nordered exchanges\n3 of 3 human runs used']

    cohorts = [('SC_P3', ['A|C', 'B']), ('SC_P4', ['A|D', 'B|C']), ('SC_STAR3', ['H', 'L1|L2|L3']), ('SC_P5_LEGACY', ['A|E', 'B|D', 'C']), ('SC_P5_BONA', ['A|E', 'B|D', 'C']), ('SC_TRI', ['A|B|C']), ('SC_STEM_NOVICE', ['A', 'B', 'C|D']), ('SC_STEM_EXPERIENCED', ['A', 'B', 'C|D']), ('SC_STEM_AFTER_SEQ', ['A', 'B', 'C|D'])]

    fig, axes = plt.subplots(3, 3, figsize=(7, 6.3 if REVISED else 5.8), sharey=True, dpi=144)

    fig.subplots_adjust(left=0.085, right=0.985, bottom=0.085, top=0.86, wspace=0.19, hspace=1.0 if REVISED else 0.62)

    fig.legend(handles=legend([('Human', HUMAN, 'o'), ('LLM: full map' if REVISED else 'LLM full map', FULL, 's')]), loc='upper center', bbox_to_anchor=(0.54, 0.995), ncol=2, frameon=False, columnspacing=1.5, handletextpad=0.4)

    fig.supylabel('Mean earnings (points per agent per round)' if REVISED else 'Points per position per opportunity', x=0.008, fontsize=10)

    fig.supxlabel('Node class', y=0.005, fontsize=10)

    for k, (ax, (cohort, roles)) in enumerate(zip(axes.flat, cohorts)):
        style(ax)
        ax.set_title('(' + chr(97 + k) + ') ' + (new_titles[k] if REVISED else old_titles[k]), pad=5)
        for x, role in enumerate(roles):
            for series, offset in [('human', -0.14), ('full_map', 0.14)]:
                points(ax, asset, one('earnings_overview', cohort, series + ':' + role), x + offset, COLORS[series], MARKERS[series], raw=True)
        ax.set_xlim(-0.55, len(roles) - 0.45)
        ax.set_xticks(range(len(roles)), ['Leaves' if r.startswith('L1|') else r.replace('|', '/') for r in roles])

    save(fig, asset)

    asset = 'figure_j_charness_full_map'

    fig, axes = plt.subplots(1, 3, figsize=(7, 3.1 if REVISED else 2.55), sharey=True, dpi=144)

    fig.subplots_adjust(left=0.085, right=0.985, bottom=0.18 if REVISED else 0.22, top=0.65 if REVISED else 0.7, wspace=0.19)

    fig.legend(handles=legend([('Human: scaled gains', HUMAN, 'o'), ('LLM: full-map points' if REVISED else 'LLM full: points', FULL, 's')]), loc='upper center', bbox_to_anchor=(0.54, 1), ncol=2, frameon=False, columnspacing=1.0, handletextpad=0.35)

    fig.supylabel('Mean earnings' if REVISED else 'Human gains (24 units) / LLM points', x=0.008, fontsize=10)

    fig.supxlabel('Node class', y=0.005, fontsize=10)

    contexts = [('CCF_V_WITH_X', ['A|C', 'B']), ('CCF_V_WITH_N', ['A|C', 'B']), ('CCF_N_WITH_V', ['A|D', 'B|C'])]

    old_contexts = ['V beside four-cycle\nHuman sessions: 7/7', 'V beside N\nHuman sessions: 7/8', 'N beside V\nHuman sessions: 7/8']

    new_contexts = ['Three-node line\nBeside a four-cycle\n7 of 7 human sessions used', 'Three-node line\nBeside a four-node line\n7 of 8 human sessions used', 'Four-node line\nBeside a three-node line\n7 of 8 human sessions used']

    for k, (ax, (cohort, roles)) in enumerate(zip(axes, contexts)):
        style(ax)
        ax.set_title('(' + chr(97 + k) + ') ' + (new_contexts[k] if REVISED else old_contexts[k]), pad=5)
        for x, role in enumerate(roles):
            for series, offset in [('human', -0.14), ('full_map', 0.14)]:
                points(ax, asset, one('charness', cohort, series + ':' + role), x + offset, COLORS[series], MARKERS[series], ci=True)
        ax.set_xlim(-0.52, 1.52)
        ax.set_xticks([0, 1], [r.replace('|', '/') for r in roles])

    save(fig, asset)

    asset = 'figure_j_five_node'

    fig = plt.figure(figsize=(7, 5.8 if REVISED else 5.2), dpi=144)

    ax = fig.add_axes([0.35, 0.61 if REVISED else 0.62, 0.63, 0.34 if REVISED else 0.32])

    ax.spines[['top', 'right', 'left']].set_visible(False)

    ax.tick_params(axis='y', length=0, pad=8)

    ax.axvline(0, color='#555555', linewidth=0.8, linestyle='--', zorder=0)

    ax.set_title('(a) Endpoint-minus-centre earnings', pad=5)

    old_labels = ['Human confirmation\n4/5 runs', 'Human bona fide\n10/10 runs', 'LLM full map\n10 episodes', 'LLM own links\n10 episodes']

    new_labels = ['Human: acceptance\nrequires confirmation\n4 of 5 runs used', 'Human: acceptance\ncompletes the deal\n10 of 10 runs used', 'LLM: full map\n10 episodes', 'LLM: own links\n10 episodes']

    groups = [('SC_P5_LEGACY', 'archive source protocol', HUMAN, 'o'), ('SC_P5_BONA', 'archive source protocol', HUMAN, '^'), ('sprint_line5', 'full_map', FULL, 's'), ('sprint_line5', 'own_links', OWN, 'D')]

    for y, (cohort, setting, color, marker) in zip([3, 2, 1, 0], groups):
        points(ax, asset, one('five_node_gap', cohort, setting), y, color, marker, raw=True, ci=setting in ['full_map', 'own_links'], horizontal=True)

    ax.set_yticks([3, 2, 1, 0], new_labels if REVISED else old_labels)

    ax.set_ylim(-0.5, 3.5)

    ax.set_xlim(-3, 7)

    ax.set_xticks([-2, 0, 2, 4, 6])

    ax.set_xlabel('Endpoint earnings minus centre earnings (points)' if REVISED else 'Endpoint-minus-centre earnings (points)', labelpad=5)

    labels = [('Human: confirmation required' if REVISED else 'Human confirmation', HUMAN, 'o'), ('Human: acceptance completes deal' if REVISED else 'Human bona fide', HUMAN, '^'), ('LLM: full map' if REVISED else 'LLM full map', FULL, 's'), ('LLM: own links' if REVISED else 'LLM own links', OWN, 'D')]

    fig.legend(handles=legend(labels), loc='upper center', bbox_to_anchor=(0.53, 0.5), ncol=2 if REVISED else 4, frameon=False, columnspacing=0.8, handletextpad=0.3)

    axes = [fig.add_axes([0.085, 0.12 if REVISED else 0.14, 0.385, 0.26]), fig.add_axes([0.595, 0.12 if REVISED else 0.14, 0.385, 0.26])]

    for ax, metric, title in zip(axes, ['participation', 'conditional_received_share'], ['(b) Participation rate' if REVISED else '(b) Participation', '(c) Conditional received share']):
        style(ax, percent=True)
        ax.set_title(title, pad=5)
        ax.set_ylabel(('Rounds with a deal (%)' if metric == 'participation' else "Deal's points received (%)") if REVISED else 'Percent')
        for x, role in enumerate(['A|E', 'B|D', 'C']):
            for series, color, marker, offset in [('confirmation', HUMAN, 'o', -0.27), ('bona_fide', HUMAN, '^', -0.09), ('full_map', FULL, 's', 0.09), ('own_links', OWN, 'D', 0.27)]:
                points(ax, asset, one('five_node_division', metric, series + ':' + role), x + offset, color, marker)
        ax.set_xlim(-0.55, 2.55)
        ax.set_xticks([0, 1, 2], ['Endpoints\nA/E', 'Off-centre\nB/D', 'Centre\nC'])

    save(fig, asset)

    assert len(LEDGER) == 84

    assert sum((len(row['actual_raw_values'] or []) for row in LEDGER)) == 383

    assert sum((row['actual_artist_interval'] is not None for row in LEDGER)) == 14

    for name, value in [('FIGURE_VALUE_LEDGER.json', LEDGER), ('FIGURE_LAYOUT_CHECKS.json', LAYOUT), ('PLOT_ARTISTS.json', ARTISTS)]:
        (DEST / name).write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n')

    print(json.dumps({'variant': args.variant, 'figures': 3, 'mean_occurrences': 84, 'individual_marker_occurrences': 383, 'interval_pairs': 14, 'minimum_font_pt': 10, 'paper_rebuilt': False}, indent=2))


def render_figures(ctx, only=None):
    import shutil
    jobs=[{'function': '_draw_00', 'kind': 'main', 'figures': [{'id': 'fig:earnings', 'filename': '01_figure_1_eight_network_atlas_compact.pdf', 'crop': [0.0, 0.0, 0.0, 0.0]}]}, {'function': '_draw_01', 'kind': 'main', 'figures': [{'id': 'fig:benchmarks', 'filename': '02_figure_2_five_node_benchmarks_compact.pdf', 'crop': [0.0, 0.0, 0.0, 0.0]}]}, {'function': '_draw_02', 'kind': 'definitions', 'figures': [{'id': 'fig:reader-maximum-matchings', 'filename': '03_figure_i1_maximum_matchings.pdf', 'crop': [0.0, 0.0, 0.0, 0.0]}]}, {'function': '_draw_03', 'kind': 'definitions', 'figures': [{'id': 'fig:reader-outside-options', 'filename': '04_figure_i2_outside_options_compact.pdf', 'crop': [0.0, 0.0, 0.0, 0.0]}]}, {'function': '_draw_04', 'kind': 'main', 'figures': [{'id': 'fig:pc-completed-links', 'filename': '05_figure_1_completed_links.pdf', 'crop': [0.0, 0.0, 0.0, 0.0]}]}, {'function': '_draw_05', 'kind': 'main', 'figures': [{'id': 'fig:pc-earnings-benchmarks', 'filename': '06_figure_2_earnings.pdf', 'crop': [0.0, 8.0, 0.0, 0.0]}]}, {'function': '_draw_06', 'kind': 'main', 'figures': [{'id': 'fig:pc-information-differences', 'filename': '07_figure_c1_knowledge_differences_full_width.pdf', 'crop': [0.0, 0.0, 0.0, 0.0]}]}, {'function': '_draw_07', 'kind': 'main', 'figures': [{'id': 'fig:exploratory_allocation_atlas', 'filename': '08_H1_H2_allocation_atlas_combined.pdf', 'crop': [0.0, 0.0, 0.0, 0.0]}]}, {'function': '_draw_08', 'kind': 'exploratory', 'figures': [{'id': 'fig:exploratory_network_omissions', 'filename': '09_H5_network_omissions.pdf', 'crop': [0.0, 8.0, 0.0, 11.0]}, {'id': 'fig:exploratory_ordering', 'filename': '10_H8_ordering.pdf', 'crop': [0.0, 8.0, 0.0, 10.0]}]}, {'function': '_draw_09', 'kind': 'exploratory', 'figures': [{'id': 'fig:exploratory_matching_indices', 'filename': '11_E_primary_focal_indices.pdf', 'crop': [0.0, 11.0, 0.0, 2.0]}]}, {'function': '_draw_10', 'kind': 'dynamics', 'figures': [{'id': 'fig:dyn-earnings-atlas', 'filename': '12_figure_f_earnings_atlas.pdf', 'crop': [0.0, 3.0, 0.0, 7.0]}]}, {'function': '_draw_11', 'kind': 'dynamics', 'figures': [{'id': 'fig:dyn-star-terms', 'filename': '13_figure_f_star_hub_terms.pdf', 'crop': [0.0, 3.0, 0.0, 26.0]}]}, {'function': '_draw_12', 'kind': 'dynamics', 'figures': [{'id': 'fig:dyn-line5-gaps', 'filename': '14_figure_f_line5_earnings_shares.pdf', 'crop': [0.0, 3.0, 0.0, 14.0]}]}, {'function': '_draw_13', 'kind': 'offers', 'figures': [{'id': 'fig:op-overview', 'filename': '15_figure_g_offer_terminal_states.pdf', 'crop': [0.0, 15.0, 0.0, 1.0]}]}, {'function': '_draw_14', 'kind': 'offers', 'figures': [{'id': 'fig:op-star-terms', 'filename': '16_figure_g_star_agreement_authorship_and_hub_points.pdf', 'crop': [0.0, 17.0, 0.0, 4.0]}]}, {'function': '_draw_15', 'kind': 'offers', 'figures': [{'id': 'fig:op-five-node-amounts', 'filename': '17_figure_g_line5_offer_amounts_readable.pdf', 'crop': [0.0, 0.0, 0.0, 23.0]}]}, {'function': '_draw_16', 'kind': 'offers', 'figures': [{'id': 'fig:op-matching-sequences', 'filename': '18_figure_g_matchings_exclusion_counts.pdf', 'crop': [0.0, 10.0, 0.0, 1.0]}]}, {'function': '_draw_17', 'kind': 'rule_based', 'figures': [{'id': 'fig:rb-primary-profiles', 'filename': '19_figure_i_primary_profiles_full_map.pdf', 'crop': [0.0, 0.0, 0.0, 0.0]}]}, {'function': '_draw_18', 'kind': 'rule_based', 'figures': [{'id': 'fig:rb-focused-comparison', 'filename': '20_figure_i_five_node_and_star_earnings.pdf', 'crop': [0.0, 9.0, 0.0, 12.0]}]}, {'function': '_draw_19', 'kind': 'human', 'figures': [{'id': 'fig:hc:earnings_overview', 'filename': '21_figure_j_earnings_full_map.pdf', 'crop': [0.0, 0.0, 0.0, 0.0]}, {'id': 'fig:hc:five_node_gap', 'filename': '22_figure_j_five_node.pdf', 'crop': [0.0, 0.0, 0.0, 0.0]}, {'id': 'fig:hc:charness', 'filename': '23_figure_j_charness_full_map.pdf', 'crop': [0.0, 0.0, 0.0, 0.0]}]}]
    selected=[job for job in jobs if only is None or any(r['id']==only for r in job['figures'])]
    require(bool(selected),'Known figure identifier')
    prepare_inputs(ctx,kinds={job['kind'] for job in selected})
    output=ctx.folder('figures')
    for index,job in enumerate(jobs):
        if only is not None and not any(r['id']==only for r in job['figures']):continue
        globals()[job['function']](ctx)
        directory=ctx.output/'render_jobs'/f'job_{index:02d}'
        for figure in job['figures']:
            if only is not None and figure['id']!=only:continue
            stem=figure['filename'][3:]
            matches=list(directory.rglob(stem))
            require(len(matches)==1,'One regenerated graphic for '+figure['id']+': '+str(matches))
            shutil.copyfile(matches[0],output/figure['filename'])
        print('Rendered '+', '.join(r['id'] for r in job['figures']),flush=True)
