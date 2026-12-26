"""Exact fixed-benchmark sensitivity, ordering and structural diagnostics."""
def matrices(ctx):

    from pathlib import Path
    from fractions import Fraction
    from collections import Counter
    from itertools import combinations
    import csv,hashlib,json
    import numpy as np
    import pandas as pd
    import networkx as nx
    from .core import require,load,sha,readcsv as rows,canonical
    from ..seeds import derive_seed,make_rng
    from ..networks import get_network
    from ..analysis.stats import bootstrap_ci
    from ..analysis.predictions import class_predictions
    stage_out=ctx.folder('exploratory/base')
    OUT=ctx.folder('exploratory/base/results')
    SPEC_SHA=hashlib.sha256(canonical(ctx.config['exploratory'])).hexdigest()
    save=ctx.save
    def contained(path):
        require(Path(path).resolve().is_relative_to(ctx.output),'Output escapes this run')
        Path(path).parent.mkdir(parents=True,exist_ok=True)
        return path
    def scientific_rows(name,records):
        records=[dict(r,specification_id=SPEC_SHA,provenance_id=f'exploratory/base/{name}/{i:04d}') for i,r in enumerate(records)]
        converted=[{k:json.dumps(v,ensure_ascii=False,separators=(',',':')) if isinstance(v,(list,dict,bool)) else v for k,v in r.items()} for r in records]
        ctx.csv(OUT/(name+'.csv'),converted)
    def array_record(a):return {'shape':list(a.shape),'dtype':str(a.dtype),'sha256':hashlib.sha256(a.tobytes()).hexdigest()}
    def csvsave(path,records,columns):
        ctx.csv(path,[{k:json.dumps(v,ensure_ascii=False,separators=(',',':')) if isinstance(v,(list,dict,bool)) else v for k,v in r.items()} for r in records])

    from ..analysis.data import load_dataset
    from ..analysis.metrics import episode_class_metrics
    s=ctx.config['exploratory']['sample_specification']
    dataset=load_dataset([ctx.root/'data/llm/minimum_study',ctx.root/'data/llm/own_links_arm'],configs=['minimum_study','own_links_arm'])
    matrices={};regenerated={};groups=[];summaries=[];allocations=[]
    for window in s['windows']:
        frame=episode_class_metrics(dataset,window['source_selector'])
        for st in s['ordered_strata']:
            key=st['condition_key'];network=st['network'];columns=st['node_class_columns_sorted']
            selected=frame[frame['condition_key']==key]
            pivot=selected.pivot(index='episode_uid',columns='node_class',values='points_mean').sort_index(axis=1)
            require(list(pivot.index)==st['episode_uids_in_order'] and list(pivot.columns)==columns,'Original episode/class axes')
            matrix=pivot.to_numpy(dtype=float)
            seed=derive_seed(1,'grouped_bootstrap',key);indices=make_rng(seed).integers(10,size=(2000,10))
            means=matrix[indices].mean(axis=1);observed=matrix.mean(axis=0)
            tag=window['source_selector']+'__'+key.replace('/','__')
            regenerated[tag+'__indices']=indices.astype(np.uint8);regenerated[tag+'__means']=means
            matrices[tag+'__matrix']=matrix;matrices[tag+'__observed']=observed
            groups.append({'tag':tag,'window':window['id'],'source_selector':window['source_selector'],'condition_key':key,'network':network,'information_setting':st['information_setting'],'episode_uids':list(pivot.index),'class_columns':columns,'stream_id':'H2_grouped/'+key,'seed':seed})
            for j,c in enumerate(columns):summaries.append({'information_setting':st['information_setting'],'window':window['id'],'network_id':network,'node_class':c,'n_episodes':10,'points_mean':float(observed[j])})
    for network in s['analysis_network_order']:
        for r in class_predictions(network).itertuples():
            for benchmark in s['benchmark_order']:
                value=float(getattr(r,benchmark));defined=bool(np.isfinite(value))
                allocations.append({'network_id':network,'node_class':r.node_class,'members':r.node_class.split('|'),'benchmark':benchmark,'allocation':value if defined else None,'defined':defined,'missing_reason':'' if defined else 'empty_core_balanced_unavailable'})
    scientific_rows('class_means',summaries);scientific_rows('allocations',allocations)
    np.savez_compressed(stage_out/'episode_matrices.npz',**matrices)
    np.savez_compressed(stage_out/'h2_regenerated.npz',**regenerated)
    ctx.save(stage_out/'shared_data_manifest.json',{'groups':groups,'archives':{'h2_regenerated.npz':{k:array_record(v) for k,v in regenerated.items()},'episode_matrices.npz':{k:array_record(v) for k,v in matrices.items()}}})
    print('Regenerated 32 exploratory matrix groups from saved LLM episodes',flush=True)


def grid(ctx):

    from pathlib import Path
    from fractions import Fraction
    from collections import Counter
    from itertools import combinations
    import csv,hashlib,json
    import numpy as np
    import pandas as pd
    import networkx as nx
    from .core import require,load,sha,readcsv as rows,canonical
    from ..seeds import derive_seed,make_rng
    from ..networks import get_network
    from ..analysis.stats import bootstrap_ci
    from ..analysis.predictions import class_predictions
    stage_out=ctx.folder('exploratory/grid')
    OUT=ctx.folder('exploratory/grid/results')
    SPEC_SHA=hashlib.sha256(canonical(ctx.config['exploratory'])).hexdigest()
    save=ctx.save
    def contained(path):
        require(Path(path).resolve().is_relative_to(ctx.output),'Output escapes this run')
        Path(path).parent.mkdir(parents=True,exist_ok=True)
        return path
    def scientific_rows(name,records):
        records=[dict(r,specification_id=SPEC_SHA,provenance_id=f'exploratory/grid/{name}/{i:04d}') for i,r in enumerate(records)]
        converted=[{k:json.dumps(v,ensure_ascii=False,separators=(',',':')) if isinstance(v,(list,dict,bool)) else v for k,v in r.items()} for r in records]
        ctx.csv(OUT/(name+'.csv'),converted)
    def array_record(a):return {'shape':list(a.shape),'dtype':str(a.dtype),'sha256':hashlib.sha256(a.tobytes()).hexdigest()}
    def csvsave(path,records,columns):
        ctx.csv(path,[{k:json.dumps(v,ensure_ascii=False,separators=(',',':')) if isinstance(v,(list,dict,bool)) else v for k,v in r.items()} for r in records])
    grid = ctx.config['exploratory']['sensitivity_grid']['configurations']

    s = ctx.config['exploratory']['sample_specification']

    shared = load(ctx.output / 'exploratory/base/shared_data_manifest.json')

    groups = {(g['information_setting'], g['window'], g['network']): g for g in shared['groups']}

    bench = s['benchmark_order']

    comparators = s['comparator_order']

    mi = bench.index('myerson')

    alloc = {(r['network_id'], r['node_class'], r['benchmark']): float(r['allocation']) if r['allocation'] else None for r in rows(ctx.output / 'exploratory/base/results/allocations.csv')}

    errors = []

    contrasts = []

    weights = []

    contributions = []

    configs = []

    point_errors = []

    draw_errors = []

    draw_differences = []

    identities = []

    with np.load(ctx.output / 'exploratory/base/episode_matrices.npz', allow_pickle=False) as matrices, np.load(ctx.output / 'exploratory/base/h2_regenerated.npz', allow_pickle=False) as bootstrap:
        for index, cfg in enumerate(grid):
            infos = [groups[cfg['information_setting'], cfg['window'], n] for n in cfg['networks']]
            class_order = [(g['network'], c) for g in infos for c in g['class_columns']]
            require(class_order == [(w['network'], w['node_class']) for w in cfg['class_weights']], 'Frozen class/weight order')
            observed = np.concatenate([matrices[g['tag'] + '__observed'] for g in infos])
            boot = np.concatenate([bootstrap[g['tag'] + '__means'] for g in infos], axis=1)
            p = np.array([[alloc[n, c, b] for b in bench] for n, c in class_order], dtype=float)
            require(np.isfinite(p).all() and len(observed) == cfg['n_classes'], 'Same complete benchmark sample')
            w = np.array([r['numerator'] / r['denominator'] for r in cfg['class_weights']], dtype=float)
            require(sum((Fraction(r['numerator'], r['denominator']) for r in cfg['class_weights']), Fraction()) == 1, 'Exact rational unit weights')
            require(abs(float(w.sum()) - 1) <= 1e-14, 'Float weight sum')
            for r, w_float in zip(cfg['class_weights'], w):
                weights.append({'configuration_id': cfg['configuration_id'], 'network_id': r['network'], 'node_class': r['node_class'], 'members': r['members'], 'n_members': len(r['members']), 'weight_numerator': r['numerator'], 'weight_denominator': r['denominator'], 'weight_float': float(w_float)})
            points = []
            draws = []
            for bi, b in enumerate(bench):
                residual = (observed - p[:, bi]) ** 2
                draw_residual = (boot - p[:, bi]) ** 2
                if cfg['weighting'] == 'equal_class':
                    point = float(np.sqrt(np.mean(residual)))
                    samples = np.sqrt(np.mean(draw_residual, axis=1))
                else:
                    point = float(np.sqrt(np.sum(w * residual)))
                    samples = np.sqrt(np.sum(w * draw_residual, axis=1))
                require(np.isfinite(samples).all(), 'All 2,000 error draws finite')
                lo, hi = np.quantile(samples, [0.025, 0.975], method='linear')
                points.append(point)
                draws.append(samples)
                errors.append({'configuration_id': cfg['configuration_id'], 'benchmark': b, 'rmse': point, 'ci_low': float(lo), 'ci_high': float(hi), 'n_boot': 2000, 'n_defined': 2000, 'n_networks': cfg['n_networks'], 'n_classes': cfg['n_classes'], 'n_agent_positions': cfg['n_agent_positions'], 'n_episodes': cfg['n_episodes'], 'array_index': [index, ':', bi]})
            points = np.array(points)
            draws = np.stack(draws, axis=1)
            deltas = np.stack([draws[:, bench.index(b)] - draws[:, mi] for b in comparators], axis=1)
            for ci, b in enumerate(comparators):
                vals = deltas[:, ci]
                lo, hi = np.quantile(vals, [0.025, 0.975], method='linear')
                contrasts.append({'configuration_id': cfg['configuration_id'], 'comparator': b, 'reference_benchmark': 'myerson', 'difference': float(points[bench.index(b)] - points[mi]), 'ci_low': float(lo), 'ci_high': float(hi), 'units': 'points per agent per round', 'positive_direction': 'Myerson has smaller RMSE', 'n_boot': 2000, 'n_defined': int(np.isfinite(vals).sum()), 'array_index': [index, ':', ci]})
                per_graph = []
                for network in cfg['networks']:
                    ix = [j for j, (n, c) in enumerate(class_order) if n == network]
                    term = float(np.sum(w[ix] * ((observed[ix] - p[ix, bench.index(b)]) ** 2 - (observed[ix] - p[ix, mi]) ** 2)))
                    per_graph.append(term)
                    contributions.append({'configuration_id': cfg['configuration_id'], 'network_id': network, 'comparator': b, 'weighted_squared_error_difference': term, 'units': 'squared points'})
                lhs = float(sum(per_graph))
                rhs = float(points[bench.index(b)] ** 2 - points[mi] ** 2)
                require(abs(lhs - rhs) <= 1e-10, 'Additive MSE-difference identity')
                identities.append({'configuration_id': cfg['configuration_id'], 'comparator': b, 'sum_contributions': lhs, 'squared_error_difference': rhs, 'absolute_difference': abs(lhs - rhs)})
            point_errors.append(points)
            draw_errors.append(draws)
            draw_differences.append(deltas)
            configs.append({'array_index': index, 'configuration_id': cfg['configuration_id'], 'information_setting': cfg['information_setting'], 'window': cfg['window'], 'weighting': cfg['weighting'], 'scope': cfg['id'], 'omitted_network': cfg['omitted_network'], 'retained_networks': cfg['networks'], 'class_order': [{'network': n, 'node_class': c} for n, c in class_order], 'n_networks': cfg['n_networks'], 'n_classes': cfg['n_classes'], 'n_agent_positions': cfg['n_agent_positions'], 'n_episodes': cfg['n_episodes'], 'group_tags': [g['tag'] for g in infos], 'stream_ids': [g['stream_id'] for g in infos], 'class_weights': cfg['class_weights']})

    require([len(errors), len(contrasts), len(weights), len(contributions)] == [384, 288, 1260, 1764], 'Complete output row counts')

    for name, records in [('errors', errors), ('contrasts', contrasts), ('weights', weights), ('network_contributions', contributions)]:
        scientific_rows(name, records)

    arrays = {'point_errors': np.stack(point_errors), 'error_draws': np.stack(draw_errors), 'contrast_draws': np.stack(draw_differences)}

    require(arrays['error_draws'].shape == (96, 2000, 4) and arrays['contrast_draws'].shape == (96, 2000, 3), 'Frozen full-grid array dimensions')

    np.savez_compressed(contained(OUT / 'sensitivity_draws.npz'), **arrays)

    save(stage_out / 'configuration_axes_and_provenance.json', {'specification_sha256': SPEC_SHA, 'producer_sha256': sha(ctx.root / 'src/llm_network_bargaining/reproduction/exploratory.py'), 'configuration_order': [c['configuration_id'] for c in grid], 'benchmark_order': bench, 'comparator_order': comparators, 'draw_index_base': 0, 'n_boot': 2000, 'configurations': configs, 'arrays': {k: array_record(v) for k, v in arrays.items()}, 'analysis_lane': 'Unchanged Phase 3 independent validated-CSV class means/resamples. Precision disclosure and exact original-producer evidence remain sealed in Phase 3.', 'resamples_regenerated': False, 'new_seed_or_draw_budget': False, 'allocations_recomputed_or_fitted': False, 'source_payloads': load(ctx.output / 'exploratory/base/shared_data_manifest.json')['archives']})

    save(stage_out / 'network_contribution_identities.json', {'passed': True, 'identities': identities, 'rows': 1764, 'units': 'squared points', 'maximum_identity_difference': max((r['absolute_difference'] for r in identities)), 'warning': 'Contributions sum to the difference in MSE, not to the difference in RMSE. No uncertainty intervals are added to this point decomposition.'})

    print(json.dumps({'configurations': 96, 'errors': 384, 'paired_contrasts': 288, 'weight_rows': 1260, 'network_contributions': 1764, 'draws_per_configuration': 2000, 'new_RNG_draws': 0}))
    primary_ids=set(ctx.config['exploratory']['sensitivity_grid']['phase3_configurations'])
    base_out=ctx.folder('exploratory/base/results')
    for filename,rr in [('errors',errors),('contrasts',contrasts)]:
        ctx.csv(base_out/(filename+'.csv'),[{k:json.dumps(v,separators=(',',':')) if isinstance(v,(list,dict,bool)) else v for k,v in r.items()} for r in rr if r['configuration_id'] in primary_ids])


def ordering(ctx):

    from pathlib import Path
    from fractions import Fraction
    from collections import Counter
    from itertools import combinations
    import csv,hashlib,json
    import numpy as np
    import pandas as pd
    import networkx as nx
    from .core import require,load,sha,readcsv as rows,canonical
    from ..seeds import derive_seed,make_rng
    from ..networks import get_network
    from ..analysis.stats import bootstrap_ci
    from ..analysis.predictions import class_predictions
    stage_out=ctx.folder('exploratory/ordering')
    OUT=ctx.folder('exploratory/ordering/results')
    SPEC_SHA=hashlib.sha256(canonical(ctx.config['exploratory'])).hexdigest()
    save=ctx.save
    def contained(path):
        require(Path(path).resolve().is_relative_to(ctx.output),'Output escapes this run')
        Path(path).parent.mkdir(parents=True,exist_ok=True)
        return path
    def scientific_rows(name,records):
        records=[dict(r,specification_id=SPEC_SHA,provenance_id=f'exploratory/ordering/{name}/{i:04d}') for i,r in enumerate(records)]
        converted=[{k:json.dumps(v,ensure_ascii=False,separators=(',',':')) if isinstance(v,(list,dict,bool)) else v for k,v in r.items()} for r in records]
        ctx.csv(OUT/(name+'.csv'),converted)
    def array_record(a):return {'shape':list(a.shape),'dtype':str(a.dtype),'sha256':hashlib.sha256(a.tobytes()).hexdigest()}
    def csvsave(path,records,columns):
        ctx.csv(path,[{k:json.dumps(v,ensure_ascii=False,separators=(',',':')) if isinstance(v,(list,dict,bool)) else v for k,v in r.items()} for r in records])
    rule = ctx.config['exploratory']['ordering_specification']

    s = ctx.config['exploratory']['sample_specification']

    eps = rule['tie']['absolute_tolerance']

    bench = rule['benchmarks']

    networks = rule['networks']

    views = rule['views']

    categories = [r['name'] for r in rule['categories']]

    reasons = rule['reason_codes']

    alloc = {(r['network_id'], r['node_class'], r['benchmark']): float(r['allocation']) if r['allocation'] else None for r in rows(ctx.output / 'exploratory/base/results/allocations.csv')}

    groups = load(ctx.output / 'exploratory/base/shared_data_manifest.json')['groups']

    gm = {(g['information_setting'], g['window'], g['network']): g for g in groups}

    def signs(values):
        x = np.asarray(values)
        return np.where(np.abs(x) <= eps, 0, np.sign(x)).astype(np.int8)

    def check_equivalence(vectors, label):
        a = np.atleast_2d(np.asarray(vectors, dtype=float))
        relation = np.abs(a[:, :, None] - a[:, None, :]) <= eps
        for i in range(a.shape[1]):
            for j in range(a.shape[1]):
                for k in range(a.shape[1]):
                    require(not np.any(relation[:, i, j] & relation[:, j, k] & ~relation[:, i, k]), 'Non-transitive ties: ' + label)
        return {'label': label, 'vectors_checked': len(a), 'columns': a.shape[1], 'transitive': True}

    def evaluate(observed, predicted):
        a = np.atleast_2d(observed)
        n = len(a)
        pairs = list(combinations(range(a.shape[1]), 2))
        counts = np.zeros((n, 5), dtype=np.int64)
        cats = np.empty((n, len(pairs)), dtype=np.int8)
        for k, (i, j) in enumerate(pairs):
            os = signs(a[:, i] - a[:, j])
            ps = int(signs(np.array([predicted[i] - predicted[j]]))[0])
            if ps == 0:
                kind = np.where(os == 0, 4, 2)
            else:
                kind = np.where(os == 0, 3, np.where(os == ps, 0, 1))
            cats[:, k] = kind
            for c in range(5):
                counts[:, c] += kind == c
        tau = np.full(n, np.nan, dtype=np.float64)
        status = np.zeros(n, dtype=np.int8)
        if not pairs:
            status[:] = reasons['no_class_pairs']
        else:
            C, D, Tb, To, _ = counts.T
            denominator = np.sqrt((C + D + Tb) * (C + D + To))
            defined = denominator > 0
            tau[defined] = (C[defined] - D[defined]) / denominator[defined]
            obs_constant = np.array([np.all(signs(row - row[0]) == 0) for row in a])
            pred_constant = bool(np.all(signs(predicted - predicted[0]) == 0))
            for r in np.flatnonzero(~defined):
                status[r] = reasons['constant_both'] if obs_constant[r] and pred_constant else reasons['constant_observed'] if obs_constant[r] else reasons['constant_benchmark']
        return (counts, cats, tau, status)

    rows_out = []

    pairs_out = []

    equivalence = []

    tau_draws = np.full((4, 8, 4, 2000), np.nan, dtype=np.float64)

    reason_draws = np.zeros((4, 8, 4, 2000), dtype=np.int8)

    category_arrays = {}

    cell_metadata = []

    with np.load(ctx.output / 'exploratory/base/episode_matrices.npz', allow_pickle=False) as matrices, np.load(ctx.output / 'exploratory/base/h2_regenerated.npz', allow_pickle=False) as bootstrap:
        for vi, (setting, window) in enumerate(views):
            for ni, network in enumerate(networks):
                group = gm[setting, window, network]
                cols = group['class_columns']
                pairs = list(combinations(range(len(cols)), 2))
                observed = matrices[group['tag'] + '__observed']
                boot = bootstrap[group['tag'] + '__means']
                equivalence.append(check_equivalence(np.vstack([observed, boot]), f'{setting}/{window}/{network}/observed'))
                for bi, b in enumerate(bench):
                    raw = [alloc[network, c, b] for c in cols]
                    missing = any((v is None for v in raw))
                    tag = '__'.join([setting, window, network, b])
                    if missing:
                        require(network == 'triangle' and b == 'balanced', 'Only expected missing benchmark')
                        counts = np.zeros((1, 5), dtype=np.int64)
                        point_tau = None
                        point_status = 'missing_benchmark'
                        cats = np.empty((2000, 0), dtype=np.int8)
                        reasons_this = np.full(2000, reasons['missing_benchmark'], dtype=np.int8)
                        tau = np.full(2000, np.nan)
                        n_evaluated = 0
                        n_unavailable = 2000
                        n_defined = n_undefined = 0
                        lo = hi = None
                        interval_status = 'missing_benchmark'
                    else:
                        predicted = np.asarray(raw, dtype=float)
                        if vi == 0:
                            equivalence.append(check_equivalence(predicted, f'{network}/{b}/allocation'))
                        counts, point_cats, pt, pr = evaluate(observed, predicted)
                        _, cats, tau, reasons_this = evaluate(boot, predicted)
                        code_name = {v: k for k, v in reasons.items()}
                        point_status = code_name[int(pr[0])]
                        point_tau = float(pt[0]) if np.isfinite(pt[0]) else None
                        n_defined = int(np.isfinite(tau).sum())
                        n_evaluated = 2000
                        n_unavailable = 0
                        n_undefined = 2000 - n_defined
                        eligible = point_tau is not None and n_defined >= rule['tau_interval']['minimum_defined_draws']
                        if eligible:
                            lo, hi = map(float, np.quantile(tau[np.isfinite(tau)], [0.025, 0.975], method='linear'))
                            interval_status = 'reported_conditional_on_defined_statistic'
                        else:
                            lo = hi = None
                            interval_status = 'point_undefined' if point_tau is None else 'fewer_than_1900_defined_draws'
                        for pi, (i, j) in enumerate(pairs):
                            count = np.bincount(cats[:, pi], minlength=5)
                            require(int(count.sum()) == 2000, 'Complete pair-category frequency denominator')
                            pairs_out.append({'information_setting': setting, 'window': window, 'network_id': network, 'benchmark': b, 'class_first': cols[i], 'class_second': cols[j], 'observed_difference': float(observed[i] - observed[j]), 'benchmark_difference': float(predicted[i] - predicted[j]), 'point_category': categories[int(point_cats[0, pi])], **{'count_' + categories[c]: int(count[c]) for c in range(5)}, 'n_boot': 2000, 'frequency_denominator': 2000})
                    tau_draws[vi, ni, bi] = tau
                    reason_draws[vi, ni, bi] = reasons_this
                    category_arrays[tag] = cats
                    rcounts = {name: int(np.sum(reasons_this == code)) for name, code in reasons.items() if code != 0 and np.any(reasons_this == code)}
                    require(n_evaluated + n_unavailable == 2000 and n_defined + n_undefined == n_evaluated, 'Distinct evaluated/undefined/unavailable denominators')
                    require(int(counts.sum()) == len(pairs), 'Point categories exhaust unordered class pairs')
                    rows_out.append({'information_setting': setting, 'window': window, 'network_id': network, 'benchmark': b, 'n_classes': len(cols), 'n_pairs': len(pairs), **{categories[k]: int(counts[0, k]) for k in range(5)}, 'tau_b': point_tau, 'point_status': point_status, 'ci_low': lo, 'ci_high': hi, 'interval_status': interval_status, 'n_requested': 2000, 'n_evaluated': n_evaluated, 'n_defined': n_defined, 'n_undefined': n_undefined, 'n_unavailable': n_unavailable, 'undefined_reason_counts': rcounts})
                    cell_metadata.append({'information_setting': setting, 'window': window, 'network': network, 'benchmark': b, 'axes': [vi, ni, bi, ':'], 'category_member': tag, 'class_columns': cols, 'class_pairs': [[cols[i], cols[j]] for i, j in pairs], 'original_stream_id': group['stream_id'], 'original_group_tag': group['tag']})

    require(len(rows_out) == 128 and len(pairs_out) == 160, 'Frozen complete A4 table dimensions')

    scientific_rows('ordering', rows_out)

    scientific_rows('class_pair_ordering', pairs_out)

    np.savez_compressed(contained(OUT / 'ordering_draws.npz'), tau_b=tau_draws, reason_code=reason_draws)

    np.savez_compressed(contained(OUT / 'pair_category_draws.npz'), **category_arrays)

    save(stage_out / 'tie_equivalence_validation.json', {'passed': True, 'checks': equivalence, 'absolute_tolerance': eps, 'relative_tolerance': 0, 'no_rounding_or_chain_merges': True})

    save(stage_out / 'ordering_axes_and_provenance.json', {'specification_sha256': SPEC_SHA, 'producer_sha256': sha(ctx.root / 'src/llm_network_bargaining/reproduction/exploratory.py'), 'view_order': views, 'network_order': networks, 'benchmark_order': bench, 'draw_index_base': 0, 'reason_codes': reasons, 'category_codes': {c['name']: c['id'] for c in rule['categories']}, 'cells': cell_metadata, 'arrays': {'ordering_draws.npz': {'tau_b': array_record(tau_draws), 'reason_code': array_record(reason_draws)}, 'pair_category_draws.npz': {k: array_record(v) for k, v in category_arrays.items()}}, 'new_resampling_operations': 0, 'missing_or_constant_statistics_never_zeroed': True, 'overall_average_rank_score_or_correlation_p_values': False})

    save(stage_out / 'ordering_status_summary.json', {'point_status_counts': dict(Counter((r['point_status'] for r in rows_out))), 'interval_status_counts': dict(Counter((r['interval_status'] for r in rows_out))), 'draw_reason_counts': {name: int(np.sum(reason_draws == code)) for name, code in reasons.items()}, 'note': 'These are coverage counts, not pooled rank accuracy or independent experiments.'})

    print(json.dumps({'ordering_rows': 128, 'class_pair_rows': 160, 'point_statuses': load(stage_out / 'ordering_status_summary.json')['point_status_counts'], 'interval_statuses': load(stage_out / 'ordering_status_summary.json')['interval_status_counts'], 'figures_generated': False}))

def distinctness(ctx):

    from pathlib import Path
    from fractions import Fraction
    from collections import Counter
    from itertools import combinations
    import csv,hashlib,json
    import numpy as np
    import pandas as pd
    import networkx as nx
    from .core import require,load,sha,readcsv as rows,canonical
    from ..seeds import derive_seed,make_rng
    from ..networks import get_network
    from ..analysis.stats import bootstrap_ci
    from ..analysis.predictions import class_predictions
    stage_out=ctx.folder('exploratory/distinctness')
    OUT=ctx.folder('exploratory/distinctness/results')
    SPEC_SHA=hashlib.sha256(canonical(ctx.config['exploratory'])).hexdigest()
    save=ctx.save
    def contained(path):
        require(Path(path).resolve().is_relative_to(ctx.output),'Output escapes this run')
        Path(path).parent.mkdir(parents=True,exist_ok=True)
        return path
    def scientific_rows(name,records):
        records=[dict(r,specification_id=SPEC_SHA,provenance_id=f'exploratory/distinctness/{name}/{i:04d}') for i,r in enumerate(records)]
        converted=[{k:json.dumps(v,ensure_ascii=False,separators=(',',':')) if isinstance(v,(list,dict,bool)) else v for k,v in r.items()} for r in records]
        ctx.csv(OUT/(name+'.csv'),converted)
    def array_record(a):return {'shape':list(a.shape),'dtype':str(a.dtype),'sha256':hashlib.sha256(a.tobytes()).hexdigest()}
    def csvsave(path,records,columns):
        ctx.csv(path,[{k:json.dumps(v,ensure_ascii=False,separators=(',',':')) if isinstance(v,(list,dict,bool)) else v for k,v in r.items()} for r in records])
    rule = ctx.config['exploratory']['distinctness_specification']

    atlas = ctx.config['exploratory']['atlas_specification']

    rank = ctx.config['exploratory']['ordering_specification']

    eps = rank['tie']['absolute_tolerance']

    bench = ctx.config['exploratory']['sample_specification']['benchmark_order']

    records = rows(ctx.output / 'exploratory/base/results/allocations.csv')

    values = {(r['network_id'], r['node_class'], r['benchmark']): float(r['allocation']) if r['allocation'] else None for r in records}

    row_ids = {(r['network_id'], r['node_class'], r['benchmark']): r['provenance_id'] for r in records}

    geom = {'panels': ctx.config['exploratory']['atlas_specification']['panels']}

    require(atlas['panels'] == geom['panels'], 'Original eight-graph geometry/membership')

    geometry_hash = sha(ctx.root / 'configs/paper/analysis.json')

    panels = {p['network']: p for p in atlas['panels']}

    def sign(x):
        return 0 if abs(x) <= eps else 1 if x > 0 else -1

    def category(a, b):
        if a == b:
            return 'both_tied' if a == 0 else 'same_strict_order'
        if a == 0:
            return 'A_only_tied'
        if b == 0:
            return 'B_only_tied'
        return 'opposite_strict_order'

    def groups_of(items, equal, label):
        relation = {(a, b): equal(a, b) for a in items for b in items}
        for a in items:
            for b in items:
                for c in items:
                    require(not (relation[a, b] and relation[b, c] and (not relation[a, c])), 'Non-transitive allocation equality: ' + label)
        pending = list(items)
        groups = []
        while pending:
            group = [b for b in pending if relation[pending[0], b]]
            groups.append(group)
            pending = [b for b in pending if b not in group]
        return groups

    def display(value):
        text = f'{value:.3f}'.rstrip('0').rstrip('.')
        return '0' if text in {'-0', ''} else text

    separation = []

    coordinates = []

    orderrows = []

    class_values = []

    node_values = []

    annotations = []

    vector_groups = []

    for network in rule['networks']:
        panel = panels[network]
        classes = sorted(panel['classes'])
        pairs = list(combinations(classes, 2))
        available = [b for b in bench if all((values[network, c, b] is not None for c in classes))]
        vg = groups_of(available, lambda a, b: all((abs(values[network, c, a] - values[network, c, b]) <= eps for c in classes)), network + '/vectors')
        if pairs:
            ordergroups = groups_of(available, lambda a, b: all((sign(values[network, c, a] - values[network, d, a]) == sign(values[network, c, b] - values[network, d, b]) for c, d in pairs)), network + '/orderings')
        else:
            ordergroups = None
        vector_groups.append({'network': network, 'class_columns': classes, 'available_benchmarks': available, 'allocation_vector_groups': vg, 'n_distinct_vectors': len(vg), 'predicted_order_groups': ordergroups, 'n_distinct_orderings': len(ordergroups) if ordergroups is not None else None, 'ordering_assessable': bool(pairs), 'missing_benchmarks': [b for b in bench if b not in available]})
        for a, b in rule['benchmark_pairs']:
            defined = a in available and b in available
            if defined:
                va = np.array([values[network, c, a] for c in classes])
                vb = np.array([values[network, c, b] for c in classes])
                equal = np.abs(va - vb) <= eps
                counts = {k: 0 for k in ['same_strict_order', 'opposite_strict_order', 'A_only_tied', 'B_only_tied', 'both_tied']}
                signs_equal = True
                for c, d in pairs:
                    da = values[network, c, a] - values[network, d, a]
                    db = values[network, c, b] - values[network, d, b]
                    kind = category(sign(da), sign(db))
                    counts[kind] += 1
                    signs_equal &= sign(da) == sign(db)
                    orderrows.append({'network_id': network, 'benchmark_A': a, 'benchmark_B': b, 'class_first': c, 'class_second': d, 'difference_A': da, 'difference_B': db, 'ordering_category': kind})
                separation.append({'network_id': network, 'benchmark_A': a, 'benchmark_B': b, 'n_classes': len(classes), 'defined': True, 'missing_reason': '', 'equal_class_RMS_distance': float(np.sqrt(np.mean((va - vb) ** 2))), 'whole_vector_equal': bool(equal.all()), 'n_equal_coordinates': int(equal.sum()), 'ordering_assessable': bool(pairs), 'ordering_equal': bool(signs_equal) if pairs else None, **counts})
            else:
                separation.append({'network_id': network, 'benchmark_A': a, 'benchmark_B': b, 'n_classes': len(classes), 'defined': False, 'missing_reason': 'balanced_triangle_not_defined', 'equal_class_RMS_distance': None, 'whole_vector_equal': None, 'n_equal_coordinates': None, 'ordering_assessable': None, 'ordering_equal': None, **{k: None for k in ['same_strict_order', 'opposite_strict_order', 'A_only_tied', 'B_only_tied', 'both_tied']}})
            for c in classes:
                ca = values[network, c, a]
                cb = values[network, c, b]
                ok = ca is not None and cb is not None
                coordinates.append({'network_id': network, 'node_class': c, 'benchmark_A': a, 'benchmark_B': b, 'defined': ok, 'equal': abs(ca - cb) <= eps if ok else None, 'difference': ca - cb if ok else None, 'missing_reason': '' if ok else 'balanced_triangle_not_defined'})
        for c in classes:
            available_here = [b for b in bench if values[network, c, b] is not None]
            equalgroups = groups_of(available_here, lambda a, b: abs(values[network, c, a] - values[network, c, b]) <= eps, network + '/' + c + '/atlas')
            annotation_map = {}
            for gi, members in enumerate(equalgroups):
                gid = f'{network}/{c}/g{gi:02d}'
                value = values[network, c, members[0]]
                label = '/'.join((atlas['encoding'][b]['code'] for b in members)) + ': ' + display(value)
                for b in members:
                    annotation_map[b] = (gid, label)
                annotations.append({'annotation_id': gid, 'network': network, 'panel': panel['panel'], 'node_class': c, 'member_nodes': panel['classes'][c], 'benchmarks': members, 'allocation': value, 'defined': True, 'label': label, 'unit': 'points per agent per round', 'source_allocation_rows': [row_ids[network, c, b] for b in members], 'source_allocation_file_sha256': sha(ctx.output / 'exploratory/base/results/allocations.csv'), 'geometry_source_sha256': geometry_hash})
            for b in bench:
                v = values[network, c, b]
                defined = v is not None
                if defined:
                    gid, label = annotation_map[b]
                else:
                    gid = f'{network}/{c}/missing_{b}'
                    label = atlas['encoding'][b]['code'] + ': not defined'
                    annotations.append({'annotation_id': gid, 'network': network, 'panel': panel['panel'], 'node_class': c, 'member_nodes': panel['classes'][c], 'benchmarks': [b], 'allocation': None, 'defined': False, 'label': label, 'missing_reason': 'balanced_triangle_not_defined', 'unit': 'points per agent per round', 'source_allocation_rows': [row_ids[network, c, b]], 'source_allocation_file_sha256': sha(ctx.output / 'exploratory/base/results/allocations.csv'), 'geometry_source_sha256': geometry_hash})
                class_values.append({'network_id': network, 'panel': panel['panel'], 'node_class': c, 'members': panel['classes'][c], 'benchmark': b, 'allocation': v, 'defined': defined, 'missing_reason': '' if defined else 'balanced_triangle_not_defined', 'equality_group_id': gid, 'display_value': display(v) if defined else 'not defined', 'display_group_label': label, 'geometry_source_sha256': geometry_hash})
                for node in panel['classes'][c]:
                    x, y = panel['positions_pt'][node]
                    node_values.append({'network_id': network, 'node': node, 'node_class': c, 'benchmark': b, 'allocation': v, 'defined': defined, 'original_x_pt': x, 'original_y_pt': y, 'annotation_id': gid, 'geometry_source_sha256': geometry_hash})

    require([len(x) for x in [separation, coordinates, orderrows, class_values, node_values]] == [48, 96, 60, 64, 120], 'Complete D1/atlas counts')

    for name, data in [('allocation_separation', separation), ('coordinate_coincidences', coordinates), ('allocation_pair_ordering', orderrows), ('atlas_class_values', class_values), ('atlas_node_membership', node_values)]:
        scientific_rows(name, data)

    save(stage_out / 'allocation_vector_groups.json', {'specification_sha256': SPEC_SHA, 'networks': vector_groups, 'equality_absolute_tolerance': eps, 'relative_tolerance': 0, 'no_jitter_or_display_rounding_for_equality': True})

    save(stage_out / 'atlas_annotation_records.json', {'specification_sha256': SPEC_SHA, 'producer_sha256': sha(ctx.root / 'src/llm_network_bargaining/reproduction/exploratory.py'), 'annotations': annotations, 'panels_in_original_order': atlas['panels'], 'encoding': atlas['encoding'], 'geometry_source_sha256': geometry_hash, 'caption_contract': 'Theoretical allocations only. Values are points per agent per round. Coincident benchmark identities grouped. Triangle balanced not defined. No sampling intervals.', 'figure_generated': False, 'original_observed_earnings_annotations_excluded': True, 'rendering_phase': 7})

    save(stage_out / 'distinctness_provenance.json', {'specification_sha256': SPEC_SHA, 'producer_sha256': sha(ctx.root / 'src/llm_network_bargaining/reproduction/exploratory.py'), 'allocation_source_sha256': sha(ctx.output / 'exploratory/base/results/allocations.csv'), 'geometry_source_sha256': geometry_hash, 'benchmark_pairs': rule['benchmark_pairs'], 'distance_rows': 48, 'defined_distance_rows': 45, 'unavailable_distance_rows': 3, 'coordinate_rows': 96, 'class_pair_order_rows': 60, 'atlas_class_rows': 64, 'atlas_node_memberships': 120, 'atlas_missing_class_values': 1, 'atlas_missing_node_memberships': 3, 'no_new_allocations_or_fitted_mixtures': True})

    print(json.dumps({'allocation_distances': 48, 'defined_distances': 45, 'coordinate_comparisons': 96, 'theoretical_order_pairs': 60, 'atlas_class_values': 64, 'atlas_node_memberships': 120, 'annotations': len(annotations), 'figures_generated': False}))

def diagnostics(ctx):

    from pathlib import Path
    from fractions import Fraction
    from collections import Counter
    from itertools import combinations
    import csv,hashlib,json
    import numpy as np
    import pandas as pd
    import networkx as nx
    from .core import require,load,sha,readcsv as rows,canonical
    from ..seeds import derive_seed,make_rng
    from ..networks import get_network
    from ..analysis.stats import bootstrap_ci
    from ..analysis.predictions import class_predictions
    stage_out=ctx.folder('exploratory/diagnostics')
    OUT=ctx.folder('exploratory/diagnostics/results')
    SPEC_SHA=hashlib.sha256(canonical(ctx.config['exploratory'])).hexdigest()
    save=ctx.save
    def contained(path):
        require(Path(path).resolve().is_relative_to(ctx.output),'Output escapes this run')
        Path(path).parent.mkdir(parents=True,exist_ok=True)
        return path
    def scientific_rows(name,records):
        records=[dict(r,specification_id=SPEC_SHA,provenance_id=f'exploratory/diagnostics/{name}/{i:04d}') for i,r in enumerate(records)]
        converted=[{k:json.dumps(v,ensure_ascii=False,separators=(',',':')) if isinstance(v,(list,dict,bool)) else v for k,v in r.items()} for r in records]
        ctx.csv(OUT/(name+'.csv'),converted)
    def array_record(a):return {'shape':list(a.shape),'dtype':str(a.dtype),'sha256':hashlib.sha256(a.tobytes()).hexdigest()}
    def csvsave(path,records,columns):
        ctx.csv(path,[{k:json.dumps(v,ensure_ascii=False,separators=(',',':')) if isinstance(v,(list,dict,bool)) else v for k,v in r.items()} for r in records])
    rule = ctx.config['exploratory']['matching_and_anchors_specification']

    s = ctx.config['exploratory']['sample_specification']

    bc = ctx.config['exploratory']['bootstrap_contract']

    geom = {'panels': ctx.config['exploratory']['atlas_specification']['panels']}

    panels = {p['network']: p for p in geom['panels']}

    alloc = {(r['network_id'], r['node_class'], r['benchmark']): float(r['allocation']) if r['allocation'] else None for r in rows(ctx.output / 'exploratory/base/results/allocations.csv')}

    means = {(r['information_setting'], r['window'], r['network_id'], r['node_class']): float(r['points_mean']) for r in rows(ctx.output / 'exploratory/base/results/class_means.csv')}

    groups = load(ctx.output / 'exploratory/base/shared_data_manifest.json')['groups']

    gm = {(g['information_setting'], g['window'], g['network']): g for g in groups}

    coverage = []

    graph_receipts = []

    graph_source = ctx.root / 'src/llm_network_bargaining/networks.py'

    for network in rule['networks']:
        net = get_network(network)
        panel = panels[network]
        require(list(net.nodes) == panel['nodes'] and set(map(frozenset, net.edges)) == set(map(frozenset, panel['edges'])), 'Exact original topology')
        matching = nx.max_weight_matching(net.graph(), maxcardinality=True)
        size = len(matching)
        feasible = [subset for k in range(len(net.edges) + 1) for subset in combinations(net.edges, k) if len({n for edge in subset for n in edge}) == 2 * k]
        require(max(map(len, feasible)) == size, 'Enumeration agrees with graph-library maximum')
        unmatched = len(net.nodes) - 2 * size
        perfect = unmatched == 0
        label = rule['display_groups'][0 if perfect else 1]
        coverage.append({'network_id': network, 'node_count': len(net.nodes), 'maximum_matching_size': size, 'maximum_covered_positions': 2 * size, 'minimum_unmatched_positions': unmatched, 'has_perfect_matching': perfect, 'display_group': label, 'enumerated_matching_count': len(feasible), 'graph_source_sha256': sha(graph_source)})
        graph_receipts.append({'network': network, 'nodes': list(net.nodes), 'edges': [list(e) for e in net.edges], 'maximum_matching_example': [list(sorted(e)) for e in sorted(matching, key=lambda e: sorted(e))], 'all_feasible_matchings': [[list(e) for e in subset] for subset in feasible], 'class_membership': panel['classes'], 'group_chosen_from_structure_only': True})

    scientific_rows('matching_coverage', coverage)

    coverage_by = {r['network_id']: r for r in coverage}

    save(stage_out / 'graph_coverage_evidence.json', {'specification_sha256': SPEC_SHA, 'graphs': graph_receipts, 'matching_count_definition': 'All feasible matchings including the empty matching.', 'graph_source_sha256': sha(graph_source)})

    targets = rows(ctx.output / 'planned/data/appendices/knowledge/power_use_summary.csv')

    recipes = bc['H5_setting_mean_streams']

    focals = rule['focal_classes']

    views = [(setting, w['id']) for setting in s['settings'] for w in s['windows']]

    indices_cache = {}

    stream_records = []

    for focus in focals:
        for setting in s['settings']:
            identifier = f"H5_setting_summary/{focus['network']}/{setting}"
            recipe = next((r for r in recipes if r['id'] == identifier))
            parent = 1
            for step in recipe['seed_chain']:
                require(parent == step['parent_seed'], 'Original H5 typed seed chain')
                parent = derive_seed(parent, *step['typed_labels'])
                require(parent == step['resolved_seed'], 'Exact H5 seed integer')
            ind = make_rng(parent).integers(10, size=(2000, 10))
            require(ind.dtype == np.dtype('int64'), 'Default original H5 index dtype')
            indices_cache[identifier] = ind
            stream_records.append({'id': identifier, 'resolved_seed': parent, 'indices': array_record(ind), 'seed_chain': recipe['seed_chain']})

    index_rows = []

    episode_values = []

    reproduction = []

    axis_cells = []

    native_values = np.empty((4, 6, 10), dtype=np.float64)

    index_values = np.empty_like(native_values)

    bootstrap_means = np.empty((4, 6, 2000), dtype=np.float64)

    with np.load(ctx.output / 'exploratory/base/episode_matrices.npz', allow_pickle=False) as native, np.load(ctx.output / 'exploratory/base/episode_matrices.npz', allow_pickle=False) as independent:
        for vi, (setting, window) in enumerate(views):
            for fi, focus in enumerate(focals):
                network = focus['network']
                c = focus['node_class']
                b = float(focus['balanced_anchor'])
                require(alloc[network, c, 'balanced'] == b and alloc[network, c, 'equal_split'] == 12 and (b > 12), 'Original focal class and anchors')
                g = gm[setting, window, network]
                col = g['class_columns'].index(c)
                points = native[g['tag'] + '__matrix'][:, col]
                require(len(points) == 10 and np.isfinite(points).all(), 'Ten finite original native focal earnings')
                require(np.max(np.abs(points - independent[g['tag'] + '__matrix'][:, col])) <= 1e-10, 'Inherited independent representation matches native values')
                values = np.array([(float(x) - 12) / (b - 12) for x in points], dtype=np.float64)
                identifier = f'H5_setting_summary/{network}/{setting}'
                ind = indices_cache[identifier]
                draws = values[ind].mean(axis=1)
                lo, hi = np.quantile(draws, [(1 - 0.95) / 2, (1 + 0.95) / 2], method='linear')
                recipe = next((r for r in recipes if r['id'] == identifier))
                helper_seed = recipe['seed_chain'][-1]['parent_seed']
                helper_bounds = bootstrap_ci(values, n_boot=2000, seed=helper_seed, level=0.95)
                require(np.array_equal(np.array([lo, hi]), np.array(helper_bounds)), 'Exact original bootstrap_ci quantile arithmetic')
                point = float(values.mean())
                observed = float(np.asarray(points, dtype=float).mean())
                target_index = next((i for i, r in enumerate(targets) if (r['knowledge'], r['window'], r['network_id']) == (setting, window, network)))
                target = targets[target_index]
                old = np.array([float(target[k]) for k in ['mean', 'ci_low', 'ci_high']])
                fresh = np.array([point, float(lo), float(hi)])
                require(np.max(np.abs(fresh - old)) <= 1e-10, 'Original H5 setting summary reproduced')
                reproduction.append({'information_setting': setting, 'window': window, 'network': network, 'node_class': c, 'original': old.tolist(), 'recomputed': fresh.tolist(), 'bit_exact': bool(np.array_equal(fresh, old)), 'maximum_absolute_difference': float(np.max(np.abs(fresh - old))), 'source_target_line': target_index + 2, 'helper_interval_exact': True, 'n_defined_draws': int(np.isfinite(draws).sum())})
                index_rows.append({'information_setting': setting, 'window': window, 'network_id': network, 'node_class': c, 'n_episodes': 10, 'observed_earnings': observed, 'equal_split_anchor': 12.0, 'balanced_anchor': b, 'power_use': point, 'ci_low': float(lo), 'ci_high': float(hi), 'original_H5_stream_id': identifier, 'comparison_target_row': target_index + 2, 'matching_group': coverage_by[network]['display_group']})
                for i, uid in enumerate(g['episode_uids']):
                    episode_values.append({'episode_uid': uid, 'information_setting': setting, 'window': window, 'network_id': network, 'node_class': c, 'observed_earnings': float(points[i]), 'balanced_anchor': b, 'power_use': float(values[i]), 'original_H5_stream_id': identifier, 'source_group_tag': g['tag'], 'source_matrix_row': i, 'source_matrix_column': col, 'specification_id': SPEC_SHA, 'provenance_id': f'phase6/focal_episode_values/{len(episode_values):04d}'})
                native_values[vi, fi] = points
                index_values[vi, fi] = values
                bootstrap_means[vi, fi] = draws
                axis_cells.append({'view_index': vi, 'focal_index': fi, 'information_setting': setting, 'window': window, 'network': network, 'node_class': c, 'episode_uids': g['episode_uids'], 'source_group_tag': g['tag'], 'source_matrix_column': col, 'original_H5_stream_id': identifier, 'n_defined_draws': 2000})

    require(len(index_rows) == 24 and len(episode_values) == 240, 'Original six focal classes and complete four views')

    scientific_rows('focal_indices', index_rows)

    csvsave(OUT / 'focal_episode_values.csv', episode_values, list(episode_values[0]))

    np.savez_compressed(contained(OUT / 'H5_setting_mean_draws.npz'), native_episode_earnings=native_values, episode_power_use=index_values, setting_mean_power_use=bootstrap_means)

    np.savez_compressed(contained(OUT / 'H5_original_indices.npz'), **{key.replace('/', '__'): value for key, value in indices_cache.items()})

    save(stage_out / 'original_H5_reproduction.json', {'passed': True, 'rows': reproduction, 'exact_rows': sum((r['bit_exact'] for r in reproduction)), 'mean_interval_cells': 72, 'streams': stream_records, 'quantile_arguments_expression': '[(1-0.95)/2,(1+0.95)/2]', 'no_new_tests_or_setting_contrasts': True, 'not_H2_streams': True, 'no_index_or_interval_clipping': True, 'original_native_matrices_used_for_identical_H5_estimator': True})

    save(stage_out / 'H5_axes_and_provenance.json', {'specification_sha256': SPEC_SHA, 'producer_sha256': sha(ctx.root / 'src/llm_network_bargaining/reproduction/exploratory.py'), 'view_order': views, 'focal_order': focals, 'cells': axis_cells, 'n_boot': 2000, 'streams': stream_records, 'array_axes': {'native_episode_earnings': ['view', 'focal_class', 'episode'], 'episode_power_use': ['view', 'focal_class', 'episode'], 'setting_mean_power_use': ['view', 'focal_class', 'draw']}, 'arrays': {'native_episode_earnings': array_record(native_values), 'episode_power_use': array_record(index_values), 'setting_mean_power_use': array_record(bootstrap_means)}, 'original_function': 'bootstrap_ci in exact copied original analysis/stats.py, no hypothesis driver.', 'original_stats_source_sha256': sha(ctx.root / 'src/llm_network_bargaining/analysis/stats.py'), 'seed_source_sha256': sha(ctx.root / 'src/llm_network_bargaining/seeds.py'), 'new_seed_or_budget': False, 'paired_across_settings': False, 'windows_reuse_their_original_H5_indices': True})

    def bracket(value, equal, balanced):
        low, high = (min(equal, balanced), max(equal, balanced))
        status = 'below' if value < low - 1e-10 else 'above' if value > high + 1e-10 else 'within'
        return (low, high, status)

    obs = []

    theory = []

    for c in s['aggregate_class_order']:
        network = c['network']
        cl = c['node_class']
        equal = alloc[network, cl, 'equal_split']
        balanced = alloc[network, cl, 'balanced']
        require(equal is not None and balanced is not None, 'Common-sample bracket anchors all defined')
        for setting, window in views:
            value = means[setting, window, network, cl]
            require(np.isfinite(value), 'No missing unconditional class mean')
            low, high, status = bracket(value, equal, balanced)
            obs.append({'information_setting': setting, 'window': window, 'network_id': network, 'node_class': cl, 'observed_mean': value, 'equal_split_anchor': equal, 'balanced_anchor': balanced, 'lower_bound': low, 'upper_bound': high, 'status': status, 'tolerance': 1e-10})
        for b in s['benchmark_order']:
            value = alloc[network, cl, b]
            require(value is not None, 'All common allocations available')
            _, _, status = bracket(value, equal, balanced)
            theory.append({'network_id': network, 'node_class': cl, 'benchmark': b, 'allocation': value, 'equal_split_anchor': equal, 'balanced_anchor': balanced, 'status': status, 'tolerance': 1e-10})

    require(len(obs) == len(theory) == 60, 'Full observed/fixed allocation bracketing scope')

    scientific_rows('observed_bracketing', obs)

    scientific_rows('allocation_bracketing', theory)

    save(stage_out / 'bracketing_summary.json', {'specification_sha256': SPEC_SHA, 'observed_status_counts': dict(Counter((r['status'] for r in obs))), 'observed_exceptions': [r for r in obs if r['status'] != 'within'], 'allocation_status_counts': dict(Counter((r['status'] for r in theory))), 'allocation_exceptions': [r for r in theory if r['status'] != 'within'], 'index_intervals_below_zero': [r for r in index_rows if r['ci_low'] < 0], 'index_intervals_above_one': [r for r in index_rows if r['ci_high'] > 1], 'scope': 'Class point means and fixed allocation coordinates only; no claim about every episode, round or bootstrap draw.', 'no_truncation_or_new_blended_allocation': True})

    print(json.dumps({'graph_rows': 8, 'focal_summary_rows': 24, 'original_H5_rows_exact': sum((r['bit_exact'] for r in reproduction)), 'observed_bracketing_counts': dict(Counter((r['status'] for r in obs))), 'allocation_bracketing_counts': dict(Counter((r['status'] for r in theory))), 'observed_exceptions': [{'setting': r['information_setting'], 'window': r['window'], 'network': r['network_id'], 'class': r['node_class'], 'status': r['status']} for r in obs if r['status'] != 'within']}))

def run(ctx):
    matrices(ctx)
    grid(ctx)
    ordering(ctx)
    distinctness(ctx)
    diagnostics(ctx)
