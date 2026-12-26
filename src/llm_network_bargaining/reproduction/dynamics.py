"""Whole-episode temporal estimates with original shared resampling."""
def run(ctx):

    from collections import Counter
    from pathlib import Path
    import csv,gzip,hashlib,json,platform
    import numpy as np
    stage_out=ctx.folder('dynamics')
    DATA=ctx.folder('dynamics/data')
    record_root=ctx.output/'records'
    CONFIG=ctx.config['decision']
    NETS=CONFIG['sample']['networks'];SETTINGS=CONFIG['sample']['settings']
    CLASSES=ctx.config['decision_map']['node_classes']
    save=ctx.save;save_rows=ctx.json_rows;csv_write=ctx.csv
    def index_matrices():return {(n,s):ctx.indices('llm/'+n+'/'+s) for n in NETS for s in SETTINGS}
    TIMES=[{'time_id':f'round_{r:02}','time_kind':'round','start':r,'end':r} for r in range(1,25)]
    TIMES += [{'time_id':k,'time_kind':'window','start':v[0],'end':v[1]} for k,v in CONFIG['windows'].items() if k in ('all','primary','no_last','early')]
    TIMES += [{'time_id':f'block_{a:02}_{b:02}','time_kind':'block','start':a,'end':b} for a,b in CONFIG['windows']['blocks']]
    def require(ok, message):
        if not ok:
            raise ValueError(message)

    def sha(path):
        h = hashlib.sha256()
        with Path(path).open('rb') as f:
            for b in iter(lambda: f.read(1048576), b''):
                h.update(b)
        return h.hexdigest()

    def load(path):
        return json.loads(Path(path).read_text())

    def canonical(x):
        return json.dumps(x, sort_keys=True, ensure_ascii=False, allow_nan=False, separators=(',', ':')).encode()

    def rows(path):
        with (gzip.open if str(path).endswith('.gz') else open)(path, 'rt') as f:
            for s in f:
                yield json.loads(s)

    def read_cell(net, setting, table):
        return list(rows(record_root / 'records' / net / setting / f'{table}.jsonl.gz'))

    def mean_defined(v, axis=None):
        v = np.asarray(v, dtype=float)
        n = np.isfinite(v).sum(axis=axis)
        return np.divide(np.nansum(v, axis=axis), n, out=np.full(np.shape(n), np.nan), where=n > 0)

    def finite(x):
        return None if not np.isfinite(x) else float(x)

    def intervals(values, indices, before=None):
        v = np.asarray(values, float)
        point = mean_defined(v)
        draws = mean_defined(v[indices], axis=1)
        if before is not None:
            b = np.asarray(before, float)
            point -= mean_defined(b)
            draws -= mean_defined(b[indices], axis=1)
        good = draws[np.isfinite(draws)]
        missing = 2000 - len(good)
        reason = 'point_undefined' if not np.isfinite(point) else 'more_than_100_undefined_draws' if missing > 100 else None
        low, high = (None, None) if reason else [float(x) for x in np.quantile(good, [0.025, 0.975], method='linear')]
        return {'estimate': finite(point), 'ci_low': low, 'ci_high': high, 'observed_episodes': int(np.isfinite(v).sum()), 'before_observed_episodes': None if before is None else int(np.isfinite(b).sum()), 'valid_draws': len(good), 'undefined_draws': missing, 'interval_null_reason': reason}

    def make_id(meta):
        fields = ('family', 'network_id', 'information_setting', 'scope', 'entity', 'metric', 'time_id', 'amount')
        return 't_' + hashlib.sha256(canonical({k: meta[k] for k in fields if k in meta})).hexdigest()[:20]

    def main():
        DATA.mkdir(exist_ok=True)
        indices = index_matrices()
        vectors, estimates, source_map = ([], [], [])
        registry = load(record_root / 'table_registry.json')
        global_counts = Counter()

        def add(meta, values, details, before=None, before_details=None):
            eid = make_id(meta)
            v = {'estimate_id': eid, **meta, 'values': [finite(x) for x in values], 'episode_coverage': details}
            if before is not None:
                v.update(before_values=[finite(x) for x in before], before_episode_coverage=before_details)
            result = {'estimate_id': eid, **meta, **intervals(values, indices[meta['network_id'], meta['information_setting']], before)}
            result.update(eligible_episodes=10, observed_members=sum((d.get('defined_members', 0) for d in details)), possible_members=sum((d.get('possible_members', 0) for d in details)), observed_events=sum((d.get('events', 0) for d in details)), observed_deals=sum((d.get('deals', 0) for d in details)), observed_points=sum((d.get('points', 0) for d in details)), pooled_amount_count=sum((d.get('amount_count', 0) for d in details)))
            if before_details is not None:
                result.update(before_observed_members=sum((d.get('defined_members', 0) for d in before_details)), before_observed_events=sum((d.get('events', 0) for d in before_details)), before_observed_deals=sum((d.get('deals', 0) for d in before_details)))
            vectors.append(v)
            estimates.append(result)
            return v

        def changes(base):
            keyed = {}
            for v in base:
                if v['family'] == 'star_amount_distribution':
                    continue
                if v['time_id'] not in ('early', 'primary'):
                    continue
                k = (v['family'], v['scope'], v['entity'], v['metric'])
                keyed.setdefault(k, {})[v['time_id']] = v
            for pair in keyed.values():
                early, later = (pair['early'], pair['primary'])
                meta = {k: later[k] for k in ('family', 'network_id', 'information_setting', 'scope', 'entity', 'metric', 'unit')}
                meta.update(time_id='later_minus_early', time_kind='contrast', start=1, end=24, after_time_id='primary', before_time_id='early')
                a, b = (np.asarray(later['values'], float), np.asarray(early['values'], float))
                conditional = later['metric'] in ('conditional_share', 'hub_made_hub_share', 'leaf_made_hub_share', 'leaf_made_retained_points', 'completed_hub_share', 'leaf_made_retained_points_member_first', 'leaf_made_hub_share_member_first')
                if conditional:
                    meta['contrast_averaging'] = 'difference_of_marginal_means_joint_draw'
                    add(meta, a, later['episode_coverage'], b, early['episode_coverage'])
                else:
                    meta['contrast_averaging'] = 'mean_within_episode_difference'
                    add(meta, a - b, later['episode_coverage'])
        for net in NETS:
            classes = [x for x in CLASSES if x['network_id'] == net]
            nodes = [n for x in classes for n in x['members']]
            for setting in SETTINGS:
                begin = len(vectors)
                base = {'network_id': net, 'information_setting': setting}
                nr = read_cell(net, setting, 'node_rounds')
                rm = read_cell(net, setting, 'round_matchings')
                ep = sorted(read_cell(net, setting, 'episodes'), key=lambda r: r['episode_index'])
                require([r['episode_index'] for r in ep] == list(range(10)), 'Episode order')
                node_idx = {n: i for i, n in enumerate(nodes)}
                points = np.zeros((10, len(nodes), 24), int)
                traded = np.zeros_like(points)
                for r in nr:
                    z = (r['episode_index'], node_idx[r['node']], r['round'] - 1)
                    points[z] = r['points']
                    traded[z] = r['participated']
                require(len(nr) == points.size, 'Complete node grid')
                matches = np.zeros((10, 24), int)
                maximum = np.zeros_like(matches)
                for r in rm:
                    z = (r['episode_index'], r['round'] - 1)
                    matches[z] = r['completed_deals']
                    maximum[z] = r['maximum_deals']
                global_counts.update(node_rounds=len(nr), network_rounds=len(rm), episodes=len(ep))
                selected_tables = ['episodes', 'node_rounds', 'round_matchings']
                if net in ('star3', 'star4'):
                    selected_tables += ['offers', 'deals']
                cell_reg = next((r for r in registry['cells'] if r['network_id'] == net and r['information_setting'] == setting))
                for table in selected_tables:
                    record = cell_reg['tables'][table]
                    path = record_root / record['path']
                    require(sha(path) == record['sha256'], 'Shard identity')
                    source_map.append({**base, 'table': table, 'path': str(path), 'rows': record['rows'], 'sha256': record['sha256']})
                for r in ep:
                    source_map.append({**base, 'table': 'raw_episode', 'episode_index': r['episode_index'], 'analysis_episode_id': r['analysis_episode_id'], 'source_sha256': r['source_sha256'], 'header_source_event_id': r.get('header_source_event_id'), 'footer_source_event_id': r['footer_source_event_id']})
                groups = [('node', n, [n]) for n in nodes] + [('class', x['class_id'], x['members']) for x in classes]
                for t in TIMES:
                    sl = slice(t['start'] - 1, t['end'])
                    R = t['end'] - t['start'] + 1
                    sums = points[:, :, sl].sum(axis=2)
                    deals = traded[:, :, sl].sum(axis=2)
                    nodevalues = {'earnings': sums / R, 'participation': deals / R, 'conditional_share': np.divide(sums, 24 * deals, out=np.full(sums.shape, np.nan), where=deals > 0)}
                    for scope, entity, members in groups:
                        jj = [node_idx[n] for n in members]
                        for metric, matrix in nodevalues.items():
                            defined = np.isfinite(matrix[:, jj]).sum(axis=1)
                            details = [{'episode_index': i, 'points': int(sums[i, jj].sum()), 'deals': int(deals[i, jj].sum()), 'defined_members': int(defined[i]), 'possible_members': len(jj), 'rounds_per_member': R} for i in range(10)]
                            add({'family': 'outcome', **base, 'scope': scope, 'entity': entity, 'metric': metric, 'unit': 'points_per_agent_per_round' if metric == 'earnings' else 'fraction', **t}, mean_defined(matrix[:, jj], axis=1), details)
                    for metric, matrix in [('maximum_matching_frequency', matches == maximum), ('matching_fraction', matches / maximum)]:
                        add({'family': 'matching', **base, 'scope': 'network', 'entity': net, 'metric': metric, 'unit': 'fraction', **t}, matrix[:, sl].mean(axis=1), [{'episode_index': i, 'deals': int(matches[i, sl].sum()), 'points': 24 * int(matches[i, sl].sum()), 'events': R, 'defined_members': 1, 'possible_members': 1, 'rounds': R} for i in range(10)])
                    if net == 'line5':
                        for metric, left, right in [('earnings_endpoint_minus_centre', ['A', 'E'], ['C']), ('participation_endpoint_minus_centre', ['A', 'E'], ['C']), ('earnings_offcentre_minus_endpoint', ['B', 'D'], ['A', 'E'])]:
                            src = nodevalues['participation' if metric.startswith('participation') else 'earnings']
                            vals = src[:, [node_idx[n] for n in left]].mean(axis=1) - src[:, [node_idx[n] for n in right]].mean(axis=1)
                            add({'family': 'line5_gap', **base, 'scope': 'class_difference', 'entity': '|'.join(left) + ' minus ' + '|'.join(right), 'metric': metric, 'unit': 'fraction_difference' if metric.startswith('participation') else 'points_per_agent_per_round', **t}, vals, [{'episode_index': i, 'defined_members': len(left + right), 'possible_members': len(left + right)} for i in range(10)])
                if net in ('star3', 'star4'):
                    offers = read_cell(net, setting, 'offers')
                    dealsrows = read_cell(net, setting, 'deals')
                    leaves = [n for n in nodes if n != 'H']
                    for t in TIMES:
                        selected = [r for r in offers if t['start'] <= r['round'] <= t['end']]
                        completed = [r for r in dealsrows if t['start'] <= r['round'] <= t['end']]
                        categories = [('hub_made_hub_share', [r for r in selected if r['maker'] == 'H'], False, False, 'H', 'fraction'), ('leaf_made_hub_share', [r for r in selected if r['maker'] != 'H'], False, False, 'all_leaves', 'fraction'), ('leaf_made_retained_points', [r for r in selected if r['maker'] != 'H'], True, False, 'all_leaves', 'points'), ('completed_hub_share', completed, False, False, 'H', 'fraction'), ('leaf_made_retained_points_member_first', [r for r in selected if r['maker'] != 'H'], True, True, 'all_leaves', 'points'), ('leaf_made_hub_share_member_first', [r for r in selected if r['maker'] != 'H'], False, True, 'all_leaves', 'fraction')]
                        categories += [('leaf_made_retained_points', [r for r in selected if r['maker'] == n], True, False, n, 'points') for n in leaves]
                        for metric, rr, retained, memberfirst, entity, unit in categories:
                            vals, details = ([], [])
                            hist_values = []
                            for i in range(10):
                                rs = [r for r in rr if r['episode_index'] == i]

                                def amount(r):
                                    return r['maker_points'] if retained or r['maker'] == 'H' else r['recipient_points']
                                amounts = [amount(r) for r in rs]
                                counts = np.bincount(amounts, minlength=25)
                                if memberfirst:
                                    member_amounts = [[amount(r) for r in rs if r['maker'] == n] for n in leaves]
                                    defined_lists = [a for a in member_amounts if a]
                                    v = np.mean([np.mean(a) for a in defined_lists]) if defined_lists else np.nan
                                    h = np.mean([np.bincount(a, minlength=25) / len(a) for a in defined_lists], axis=0) if defined_lists else np.full(25, np.nan)
                                    nm = len(defined_lists)
                                else:
                                    v = np.mean(amounts) if amounts else np.nan
                                    h = counts / len(amounts) if amounts else np.full(25, np.nan)
                                    nm = len({r['maker'] for r in rs}) if entity != 'H' else int(bool(rs))
                                vals.append(v / 24 if unit == 'fraction' else v)
                                hist_values.append(h)
                                possible = len(leaves) if entity == 'all_leaves' else 1
                                details.append({'episode_index': i, 'events': len(rs), 'deals': len(rs) if metric == 'completed_hub_share' else 0, 'defined_members': nm, 'possible_members': possible, 'amount_sum': sum(amounts), 'amount_counts': counts.tolist()})
                            meta = {'family': 'star_terms', **base, 'scope': 'offer_category', 'entity': entity, 'metric': metric, 'unit': unit, **t}
                            add(meta, vals, details)
                            if (metric, entity) in [('hub_made_hub_share', 'H'), ('leaf_made_retained_points', 'all_leaves'), ('completed_hub_share', 'H'), ('leaf_made_retained_points_member_first', 'all_leaves')]:
                                hist_values = np.asarray(hist_values)
                                for a in range(25):
                                    ds = [{**d, 'amount_count': d['amount_counts'][a]} for d in details]
                                    ds = [{k: v for k, v in d.items() if k != 'amount_counts'} for d in ds]
                                    add({**meta, 'family': 'star_amount_distribution', 'amount': a, 'unit': 'probability_at_integer_points'}, hist_values[:, a], ds)
                changes(vectors[begin:])
                print(f'{net}/{setting}: {len(vectors) - begin} estimates', flush=True)
        require(len({r['estimate_id'] for r in estimates}) == len(estimates), 'Unique estimates')
        save_rows(DATA / 'episode_vectors.jsonl.gz', vectors)
        save_rows(DATA / 'estimates.jsonl.gz', estimates)
        csv_write(DATA / 'estimates.csv', estimates)
        save(DATA / 'time_grid.json', TIMES)
        save(stage_out / 'analysis_run.json', {'python': platform.python_version(), 'numpy': np.__version__, 'counts': dict(global_counts), 'estimates': len(estimates), 'families': dict(Counter((r['family'] for r in estimates))), 'observed_point_nulls': sum((r['estimate'] is None for r in estimates)), 'intervals_withheld': dict(Counter((r['interval_null_reason'] for r in estimates if r['interval_null_reason']))), 'bootstrap_draws': 2000, 'bootstrap_unit': 'whole_episode', 'phase4_sample': 160, 'paper_edited': False})
    main()

