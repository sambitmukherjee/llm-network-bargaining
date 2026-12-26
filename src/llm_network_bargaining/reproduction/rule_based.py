"""Original rule-based outcome, coupled-bootstrap and robustness calculations."""

from collections import Counter,defaultdict
from fractions import Fraction
from itertools import combinations,permutations
from pathlib import Path
import gzip,hashlib,json,math,time
import numpy as np
from .core import require,sha,canonical as encoded,load,rows as read_lines
from ..rule_based_records import read_episode
def mean_and_mcse(values, main=False):
    x = np.asarray(values, dtype=np.float64)
    require(not np.isinf(x).any(), 'Infinite measurement')
    finite = x[np.isfinite(x)]
    k = len(finite)
    if k == 0:
        return (None, None, k)
    constant = bool(np.all(finite == finite[0]))
    point = float(finite[0]) if constant else math.fsum(map(float, finite)) / k
    se = (0.0 if constant else float(np.std(finite, ddof=1)) / math.sqrt(k)) if main and k >= 2 else None
    return (point, se, k)

def bootstrap_means(values, indices, chunk=64):
    """Select complete episode rows and recompute each marginal's eligibility."""
    x = np.asarray(values, dtype=np.float64)
    require(x.ndim == 2 and (not np.isinf(x).any()), 'Finite-or-missing episode matrix')
    require(indices.ndim == 2 and indices.shape[1] == len(x) and (indices.min() >= 0) and (indices.max() < len(x)), 'Episode index matrix')
    result = np.full((len(indices), x.shape[1]), np.nan, dtype=np.float64)
    for start in range(0, len(indices), chunk):
        selected = x[indices[start:start + chunk]]
        valid = np.isfinite(selected)
        count = valid.sum(axis=1)
        numerator = np.where(valid, selected, 0.0).sum(axis=1)
        np.divide(numerator, count, out=result[start:start + chunk], where=count > 0)
    for j in range(x.shape[1]):
        finite = x[np.isfinite(x[:, j]), j]
        if len(finite) and np.all(finite == finite[0]):
            result[np.isfinite(result[:, j]), j] = finite[0]
    return result

def interval(point, draws):
    x = np.asarray(draws, dtype=np.float64)
    require(not np.isinf(x).any(), 'Infinite bootstrap statistic')
    finite = x[np.isfinite(x)]
    undefined = len(x) - len(finite)
    status = 'available'
    if point is None:
        status = 'withheld_undefined_point'
    elif undefined > 100:
        status = 'withheld_too_many_undefined_draws'
    low = high = None
    if status == 'available':
        require(len(finite) > 0, 'No defined bootstrap values')
        low, high = map(float, np.quantile(finite, [0.025, 0.975], method='linear'))
    return {'bootstrap_draws': len(x), 'defined_draws': len(finite), 'undefined_draws': undefined, 'ci_lower': low, 'ci_upper': high, 'interval_status': status}

def clean_values(values):
    return [float(v) if np.isfinite(v) else None for v in values]

def write_rows(path, rows):
    with Path(path).open('wb') as stream:
        for row in rows:
            stream.write(encoded(row) + b'\n')

def write_gzip(path, rows):
    path = Path(path)
    with path.open('xb') as raw:
        with gzip.GzipFile(filename='', fileobj=raw, mode='wb', compresslevel=6, mtime=0) as stream:
            for row in rows:
                stream.write(encoded(row) + b'\n')
    return {'path': str(path), 'sha256': sha(path), 'bytes': path.stat().st_size}

def feature_list(network_id, cfg, node_map):
    features = []
    for c in node_map:
        if c['network_id'] == network_id:
            for metric in cfg['primary_node_metrics']:
                features.append({'aggregation_level': 'node_class', 'class_id': c['class_id'], 'metric': metric, 'unit': 'points_per_agent_per_round' if metric == 'earnings_24' else 'proportion'})
    for metric in cfg['network_metrics']:
        features.append({'aggregation_level': 'network', 'class_id': None, 'metric': metric, 'unit': 'points_per_network_round' if metric == 'created_points_per_round' else 'deals_per_network_round' if metric == 'completed_deals_per_round' else 'proportion'})
    return features

def ordered_matrix(cell, features, expected_ids, build):
    columns = {(f['aggregation_level'], f['class_id'], f['metric']): j for j, f in enumerate(features)}
    positions = {eid: i for i, eid in enumerate(expected_ids)}
    require(len(positions) == len(expected_ids) == cell['episode_count'], 'Unique source population')
    matrix = np.full((len(positions), len(features)), np.nan, dtype=np.float64)
    seen = set()
    coverage = {}
    for table, level in [('episode_class_windows', 'node_class'), ('episode_network_windows', 'network')]:
        for row in read_lines(build / cell['tables'][table]['path']):
            if row['window'] != 'primary':
                continue
            eid = row['analysis_episode_id']
            require(eid in positions, 'Episode outside fixed stratum')
            cl = row['class_id'] if level == 'node_class' else None
            metrics = [f['metric'] for f in features if f['aggregation_level'] == level and f['class_id'] == cl]
            for metric in metrics:
                key = (eid, level, cl, metric)
                require(key not in seen, 'Duplicate episode/feature')
                seen.add(key)
                value = row[metric]
                require(value is None or math.isfinite(value), 'Invalid episode statistic')
                matrix[positions[eid], columns[level, cl, metric]] = np.nan if value is None else value
            if level == 'node_class':
                c = coverage.setdefault(cl, {'participant_deals': 0, 'participant_opportunities': 0, 'defined_node_share_values': 0, 'nominal_node_share_values': 0, 'unique_deals_touching_class': 0})
                for target, source in [('participant_deals', 'deal_participations'), ('participant_opportunities', 'opportunities'), ('defined_node_share_values', 'defined_node_shares'), ('nominal_node_share_values', 'n_members'), ('unique_deals_touching_class', 'unique_deals_touching_class')]:
                    c[target] += row[source]
            else:
                c = coverage.setdefault('__network__', {'network_round_opportunities': 0, 'completed_deals_total': 0, 'maximum_matching_rounds': 0, 'created_points_total': 0})
                for target, source in [('network_round_opportunities', 'rounds'), ('completed_deals_total', 'completed_deals'), ('maximum_matching_rounds', 'maximum_matching_rounds'), ('created_points_total', 'created_points')]:
                    c[target] += row[source]
    require(len(seen) == len(expected_ids) * len(features), 'Complete episode feature grid')
    return (matrix, coverage)

def canonical_matching(edges):
    return tuple(sorted((tuple(sorted(edge)) for edge in edges)))

def matching_features(registry):
    patterns = [canonical_matching(m) for m in registry['legal_matchings']]
    sequences = sorted({tuple(seq) for m in patterns for seq in permutations(m)})
    features = [{'metric': 'matching_pattern_frequency', 'pattern': [list(e) for e in m]} for m in patterns] + [{'metric': 'edge_trade_rate', 'edge': e} for e in registry['canonical_edges']] + [{'metric': 'agreement_sequence_frequency', 'sequence': [list(e) for e in seq]} for seq in sequences] + [{'metric': 'round_capacity_category_frequency', 'category': label} for label in ('maximum_completed', 'no_deal', 'first_agreement_precludes_maximum', 'incomplete_despite_remaining_graph_capacity')]
    return (features, patterns, sequences)

def classify_round(sequence, capacity, legal_patterns):
    if not sequence:
        return ('no_deal', None)
    removed = set(sequence[0])
    residual = max((len(m) for m in legal_patterns if not removed.intersection((v for edge in m for v in edge))))
    if len(sequence) == capacity:
        return ('maximum_completed', residual)
    if 1 + residual < capacity:
        return ('first_agreement_precludes_maximum', residual)
    return ('incomplete_despite_remaining_graph_capacity', residual)

def advance_targets(targets, points, traded):
    require(np.all(points[traded == 1] >= targets[traded == 1]), 'Adaptive trade below round target')
    return np.clip(np.where(traded == 0, targets - 1, np.where(points > targets, targets + 1, targets)), 0, 24)

def complete_bootstrap(values, weights):
    require(np.isfinite(values).all(), 'Phase 4 complete-valued metric matrix')
    result = weights @ values / values.shape[0]
    for j in range(values.shape[1]):
        if np.all(values[:, j] == values[0, j]):
            result[:, j] = values[0, j]
    return result

def summary_rows(gid, values, draws, features, base, component):
    rows = []
    for j, feature in enumerate(features):
        point, mcse, k = mean_and_mcse(values[:, j], main=base['sample'] == 'main')
        rows.append({'group_id': gid, 'feature_index': j, 'analysis_component': component, 'summary_id': component + '::' + gid + '/feature/' + str(j), **base, **feature, 'window': 'primary', 'point_estimate': point, 'nominal_episodes': len(values), 'contributing_episodes': k, 'MCSE': mcse, **interval(point, draws[:, j])})
    return rows

def exact_ordering(class_rows, class_ids, n):
    by_class = {}
    for cl in class_ids:
        rows = [r for r in class_rows if r['class_id'] == cl]
        require(len(rows) == n and len({r['opportunities'] for r in rows}) == 1, 'Fixed class earnings denominator')
        by_class[cl] = Fraction(sum((r['points_sum'] for r in rows)), n * rows[0]['opportunities'])
    order = []
    for value in sorted(set(by_class.values()), reverse=True):
        order.append(sorted((cl for cl, v in by_class.items() if v == value)))
    return (order, {cl: {'point_estimate': float(v), 'numerator': v.numerator, 'denominator': v.denominator} for cl, v in by_class.items()})

def group_id(cell, window):
    return '/'.join((cell['sample'], cell['network_id'], cell['agent'], cell['information_setting'], window))

def summary_id(gid, f):
    return gid + '/' + f['aggregation_level'] + '/' + (f['class_id'] or 'all') + '/' + f['metric']

def read_matrix(cell, features, ids, dataset, window):
    pos = {eid: i for i, eid in enumerate(ids)}
    require(len(pos) == len(ids) == cell['episode_count'], 'Unique complete source population')
    columns = {(f['aggregation_level'], f['class_id'], f['metric']): j for j, f in enumerate(features)}
    x = np.full((len(ids), len(features)), np.nan)
    seen, coverage, classes = (set(), {}, [])
    for table, level in (('episode_class_windows', 'node_class'), ('episode_network_windows', 'network')):
        for row in read_lines(dataset / cell['tables'][table]['path']):
            if row['window'] != window:
                continue
            eid = row['analysis_episode_id']
            require(eid in pos, 'Source outside declared stratum')
            cl = row['class_id'] if level == 'node_class' else None
            if cl is not None:
                classes.append(row)
            metrics = [f['metric'] for f in features if (f['aggregation_level'], f['class_id']) == (level, cl)]
            for m in metrics:
                key = (eid, level, cl, m)
                require(key not in seen, 'Duplicate window feature')
                seen.add(key)
                x[pos[eid], columns[level, cl, m]] = np.nan if row[m] is None else row[m]
            c = coverage.setdefault(cl or '__network__', Counter())
            pairs = [('participant_deals', 'deal_participations'), ('participant_opportunities', 'opportunities'), ('defined_node_share_values', 'defined_node_shares'), ('nominal_node_share_values', 'n_members'), ('unique_deals_touching_class', 'unique_deals_touching_class')] if cl is not None else [('network_round_opportunities', 'rounds'), ('completed_deals_total', 'completed_deals'), ('maximum_matching_rounds', 'maximum_matching_rounds'), ('created_points_total', 'created_points')]
            for target, source in pairs:
                c[target] += row[source]
    require(len(seen) == x.size and (not np.isinf(x).any()), 'Complete finite-or-missing grid')
    return (x, coverage, classes)

def weighted_means(x, weights):
    """Retain multiplicity and recompute marginal eligibility in each draw."""
    valid = np.isfinite(x)
    denominator = weights @ valid.astype(float)
    numerator = weights @ np.where(valid, x, 0.0)
    result = np.full_like(numerator, np.nan)
    np.divide(numerator, denominator, out=result, where=denominator > 0)
    for j in range(x.shape[1]):
        v = x[valid[:, j], j]
        if len(v) and np.all(v == v[0]):
            result[np.isfinite(result[:, j]), j] = v[0]
    return result

def marginal_difference(left, right):
    a = mean_and_mcse(left)[0]
    b = mean_and_mcse(right)[0]
    return a - b if a is not None and b is not None else None

def block_coverage(left, right):
    l, r = (np.isfinite(left), np.isfinite(right))
    require(l.shape == r.shape, 'Paired block coverage shape')
    return {'both_defined_blocks': int(np.sum(l & r)), 'left_only_defined_blocks': int(np.sum(l & ~r)), 'right_only_defined_blocks': int(np.sum(~l & r)), 'neither_defined_blocks': int(np.sum(~l & ~r))}

def rms(x, axis=None):
    require(np.isfinite(x).all(), 'Complete earnings vector for RMSE')
    return np.sqrt(np.mean(np.square(x), axis=axis))

def sign(value):
    return None if value is None else 0 if abs(value) <= 1e-10 else 1 if value > 0 else -1

def interval_position(row):
    if row['interval_status'] != 'available':
        return row['interval_status']
    return 'positive' if row['ci_lower'] > 0 else 'negative' if row['ci_upper'] < 0 else 'includes_zero'

def change_row(first, second, first_draws, second_draws, kind):
    a, b = (first['point_estimate'], second['point_estimate'])
    point = a - b if a is not None and b is not None else None
    return {'change_id': kind + '::' + (first.get('summary_id') or first['contrast_id']) + '::minus::' + (second.get('summary_id') or second['contrast_id']), 'change_kind': kind, 'network_id': first['network_id'], 'metric': first['metric'], 'aggregation_level': first['aggregation_level'], 'class_id': first['class_id'], 'unit': first['unit'], 'first_id': first.get('summary_id') or first['contrast_id'], 'second_id': second.get('summary_id') or second['contrast_id'], 'first_point': a, 'second_point': b, 'point_estimate': point, 'first_sign': sign(a), 'second_sign': sign(b), 'opposite_nonzero_point_signs': sign(a) is not None and sign(a) * sign(b or 0) == -1, 'first_interval_position': interval_position(first), 'second_interval_position': interval_position(second), **interval(point, first_draws - second_draws)}

def summary_key(group, feature):
    return group + '/' + feature['aggregation_level'] + '/' + (feature['class_id'] or 'all') + '/' + feature['metric']

def display_number(value, metric):
    percentage = metric in ('participation', 'share_agent_first', 'maximum_matching_frequency', 'matching_fraction')
    x, decimals = (100 * value, 1) if percentage else (value, 2)
    return f'{x:.3g}' if x != 0 and round(x, decimals) == 0 else f'{x:.{decimals}f}'

def display_interval(row):
    if row['point_estimate'] is None:
        return 'undefined'
    point = display_number(row['point_estimate'], row['metric'])
    if row['interval_status'] != 'available':
        return point + ' [CI withheld]'
    return point + ' [' + display_number(row['ci_lower'], row['metric']) + ', ' + display_number(row['ci_upper'], row['metric']) + ']'

def readable_tables(out, cfg, node_map, summaries, primary):
    means = {(r['network_id'], r['agent'], r['information_setting'], r['aggregation_level'], r['class_id'], r['metric']): r for r in summaries}
    text = ['# Primary estimates, rounds 13–24', '', 'Each entry is a mean followed by its descriptive pointwise 95% whole-episode interval. Rule-based agents have 1,000 main episodes per network; LLM settings each have ten original episodes. There is one main sample per policy/network, reused for both LLM comparisons. Rates/shares are percentages; earnings and created value are points. Missing values are undefined, and withheld intervals are labeled explicitly. These are analysis tables, not appendix prose.', '']
    labels = [('equal_split', 'full_map', 'Equal split'), ('zero_intelligence', 'full_map', 'Zero intelligence'), ('adaptive_aspiration', 'full_map', 'Adaptive aspiration'), ('llm', 'full_map', 'LLM: full map'), ('llm', 'own_links', 'LLM: own links')]
    for metric in cfg['primary_node_metrics'] + cfg['network_metrics']:
        level = 'node_class' if metric in cfg['primary_node_metrics'] else 'network'
        text += ['## ' + metric, '', '| Network | Class | ' + ' | '.join((x[2] for x in labels)) + ' |', '| --- | --- | ' + ' | '.join(['---:'] * 5) + ' |']
        scopes = [(r['network_id'], r['class_id']) for r in node_map] if level == 'node_class' else [(n, None) for n in cfg['networks']]
        for n, cl in scopes:
            cells = [display_interval(means[n, a, k, level, cl, metric]) for a, k, _ in labels]
            text.append('| ' + n + ' | ' + (cl or 'all') + ' | ' + ' | '.join(cells) + ' |')
        text.append('')
    (out / 'PRIMARY_ESTIMATES.md').write_text('\n'.join(text) + '\n')
    lookup = {(r['network_id'], r['information_setting'], r['right_agent'], r['aggregation_level'], r['class_id'], r['metric']): r for r in primary}
    text = ['# Primary LLM-minus-agent differences, rounds 13–24', '', 'Positive values mean a larger LLM outcome. Each entry shows the difference and its descriptive pointwise 95% interval from independent LLM and main-agent episode resampling. Rate/share differences are percentage points; earnings/value differences are points. The same main estimate and bootstrap draws are reused across LLM settings. Intervals are calculated for the difference, not by subtracting marginal interval limits.', '']
    for metric in cfg['primary_node_metrics'] + cfg['network_metrics']:
        level = 'node_class' if metric in cfg['primary_node_metrics'] else 'network'
        text += ['## ' + metric, '', '| Network | Class | LLM setting | Equal split | Zero intelligence | Adaptive aspiration |', '| --- | --- | --- | ---: | ---: | ---: |']
        scopes = [(r['network_id'], r['class_id']) for r in node_map] if level == 'node_class' else [(n, None) for n in cfg['networks']]
        for n, cl in scopes:
            for setting in cfg['information_settings']:
                cells = [display_interval(lookup[n, setting, a, level, cl, metric]) for a in cfg['agents']]
                text.append('| ' + n + ' | ' + (cl or 'all') + ' | ' + setting + ' | ' + ' | '.join(cells) + ' |')
        text.append('')
    (out / 'PRIMARY_CONTRASTS.md').write_text('\n'.join(text) + '\n')

def cache_file(out, path, rows):
    info = write_gzip(out / path, rows)
    info['path'] = str(Path(info['path']).relative_to(out))
    return info

def trajectory_data(cell, expected_ids, network, classes, phase2, full_match_counts):
    positions = {eid: i for i, eid in enumerate(expected_ids)}
    nodes = network['nodes']
    node_index = {v: i for i, v in enumerate(nodes)}
    shape = (len(expected_ids), 24, len(nodes))
    y, d, a = (np.zeros(shape, dtype=np.int16), np.zeros(shape, dtype=np.int8), np.full(shape, -1, dtype=np.int16))
    visited = np.zeros(shape, dtype=bool)
    no_act = 0
    for row in read_lines(phase2 / cell['tables']['round_nodes']['path']):
        pos = (positions[row['analysis_episode_id']], row['round'] - 1, node_index[row['node']])
        require(not visited[pos], 'Duplicate adaptive node/round')
        visited[pos] = True
        y[pos], d[pos], a[pos] = (row['points'], row['participated'], row['aspiration_round_start'])
        require(a[pos] == row['round_start_target'] and 0 <= a[pos] <= 24, 'Recorded adaptive target')
        no_act += row['requested_turns'] == 0
    require(visited.all() and np.all(a[:, 0] == 12), 'Complete adaptive histories and initial targets')
    for t in range(1, 24):
        require(np.array_equal(a[:, t], advance_targets(a[:, t - 1], y[:, t - 1], d[:, t - 1])), 'Adaptive update across every round')
    vectors, features = ([], [])
    for t in range(24):
        for c in classes:
            cols = [node_index[v] for v in c['members']]
            for metric, data in [('aspiration_round_start', a), ('earnings_24', y), ('participation', d)]:
                vectors.append(data[:, t, cols].mean(axis=1))
                features.append({'aggregation_level': 'node_class', 'class_id': c['class_id'], 'round': t + 1, 'metric': metric, 'unit': 'proportion' if metric == 'participation' else 'points'})
        for metric, data in [('matching_fraction', full_match_counts[:, t] / network['maximum_deals_per_round']), ('maximum_matching_frequency', (full_match_counts[:, t] == network['maximum_deals_per_round']).astype(float))]:
            vectors.append(data)
            features.append({'aggregation_level': 'network', 'class_id': None, 'round': t + 1, 'metric': metric, 'unit': 'proportion'})
    return (np.column_stack(vectors), features, {'node_rounds': int(visited.sum()), 'node_rounds_without_requested_turn': no_act})

def star_identity(cell, expected_ids, classes, primary_class_rows, phase2):
    member = defaultdict(dict)
    node_checks = 0
    for row in read_lines(phase2 / cell['tables']['episode_node_windows']['path']):
        if row['window'] != 'primary':
            continue
        y = Fraction(row['points_sum'], row['opportunities'])
        if row['deal_participations']:
            product = 24 * Fraction(row['deal_participations'], row['opportunities']) * Fraction(row['points_sum'], 24 * row['deal_participations'])
            require(y == product and row['share_agent_first'] is not None, 'Individual star earnings identity')
        else:
            require(y == 0 and row['share_agent_first'] is None, 'Star no-deal share remains undefined')
        member[row['analysis_episode_id']][row['node']] = y
        node_checks += 1
    index = {(r['analysis_episode_id'], r['class_id']): r for r in primary_class_rows}
    class_checks = 0
    for eid in expected_ids:
        for c in classes:
            row = index[eid, c['class_id']]
            require(sum((member[eid][v] for v in c['members'])) / len(c['members']) == Fraction(row['points_sum'], row['opportunities']), 'Star class equal-member identity')
            class_checks += 1
    return {'node_checks': node_checks, 'class_checks': class_checks}

def stream_indices(catalogue):
    result = {}
    for s in catalogue['streams']:
        x = np.random.Generator(np.random.PCG64(s['seed'])).integers(0, s['shape'][1], size=tuple(s['shape']), dtype=np.int32)
        require(hashlib.sha256(x.astype('<i4', copy=False).tobytes(order='C')).hexdigest() == s['indices_sha256'], 'Frozen stream fingerprint')
        result[s['stream_id']] = x
    return result

def check_pairing(cells, dataset, strata):
    by_episode, rounds = ({}, {})
    for cell in cells:
        if cell['sample'] == 'main':
            continue
        for row in read_lines(dataset / cell['tables']['episodes']['path']):
            source = row['source']
            eid = source['analysis_episode_id']
            require(eid not in by_episode, 'Unique matched/LLM physical source')
            by_episode[eid] = source
            rounds[eid] = {}
        for r in read_lines(dataset / cell['tables']['round_network']['path']):
            rounds[r['analysis_episode_id']][r['round']] = r['phase_orders']
    n = 0
    receipts = []
    for sid, s in strata.items():
        if not sid.startswith('llm/'):
            continue
        for block in s['units']:
            llm = block['members']['llm']
            l = by_episode[llm]
            require(l['sample'] == 'llm_original' and l['network_id'] == s['network_id'] and (l['information_setting'] == s['information_setting']), 'Original source stratum')
            require(set(rounds[llm]) == set(range(1, 25)), 'All source phase orders')
            for agent, eid in block['members'].items():
                if agent == 'llm':
                    continue
                r = by_episode[eid]
                require(r['sample'] == 'matched' and r['agent'] == agent and (r['network_id'] == l['network_id']) and (r['information_setting'] == l['information_setting']) and (r['environment_seed'] == l['environment_seed']), 'Matched source seed/identity')
                require(rounds[eid] == rounds[llm], 'Exact original realized phase-order environment')
                n += 1
            receipts.append({'stream_id': sid, 'environment_group_id': block['environment_group_id'], 'members': block['members'], 'environment_seed': l['environment_seed'], 'phase_orders_sha256': hashlib.sha256(encoded(rounds[llm])).hexdigest()})
    require(len(receipts) == 160 and n == 480 and (len(by_episode) == 640), 'Matched scientific sample boundary')
    return {'passed': True, 'source_blocks': 160, 'matched_episodes': n, 'original_LLM_episodes': 160, 'paired_round_checks': n * 24, 'paired_phase_permutations': n * 72, 'blocks': receipts, 'full_map_and_own_links_paired': False}
def reconstruct(ctx):
    TABLES = ('episodes', 'deals', 'round_network', 'round_nodes', 'episode_node_windows', 'episode_class_windows', 'episode_network_windows')

    def node_window(points, participation):
        require(len(points) == len(participation) and len(points) > 0, 'Node window length')
        require(all((type(y) is int and 0 <= y <= 24 for y in points)), 'Integer node payments')
        require(all((type(d) is int and d in (0, 1) for d in participation)), 'Participation indicator')
        require(all((d or y == 0 for y, d in zip(points, participation))), 'Payment without a deal')
        length, deals, total = (len(points), sum(participation), sum(points))
        return {'opportunities': length, 'points_sum': total, 'deal_participations': deals, 'earnings_24': total / length, 'participation': deals / length, 'share_agent_first': total / (24 * deals) if deals else None, 'share_defined': deals > 0, 'share_denominator': 24 * deals if deals else None, 'zero_payoff_participant_deals': sum((d == 1 and y == 0 for y, d in zip(points, participation)))}

    def class_window(member_rows):
        require(bool(member_rows), 'Empty node class')
        n = len(member_rows)
        require(len({r['opportunities'] for r in member_rows}) == 1, 'Class opportunity denominators')
        shares = [r['share_agent_first'] for r in member_rows if r['share_agent_first'] is not None]
        total, opportunities = (sum((r['points_sum'] for r in member_rows)), sum((r['opportunities'] for r in member_rows)))
        deals = sum((r['deal_participations'] for r in member_rows))
        return {'n_members': n, 'opportunities': opportunities, 'points_sum': total, 'deal_participations': deals, 'earnings_24': total / opportunities, 'participation': deals / opportunities, 'share_agent_first': math.fsum(shares) / len(shares) if shares else None, 'defined_node_shares': len(shares), 'undefined_node_shares': n - len(shares), 'share_sum_node_means': math.fsum(shares), 'share_defined': bool(shares), 'zero_payoff_participant_deals': sum((r['zero_payoff_participant_deals'] for r in member_rows))}

    def network_window(round_rows, capacity):
        require(bool(round_rows) and capacity > 0, 'Network window')
        length = len(round_rows)
        counts = [r['completed_deals'] for r in round_rows]
        require(all((type(m) is int and 0 <= m <= capacity for m in counts)), 'Network feasible matching')
        total = sum(counts)
        maxima = sum((m == capacity for m in counts))
        return {'rounds': length, 'maximum_deals_per_round': capacity, 'completed_deals': total, 'maximum_matching_rounds': maxima, 'maximum_matching_frequency': maxima / length, 'matching_fraction': total / (capacity * length), 'completed_deals_per_round': total / length, 'created_points': 24 * total, 'created_points_per_round': 24 * total / length, 'zero_payoff_deals': sum((r['zero_payoff_deals'] for r in round_rows))}

    def read_source(source, network):
        """Separate raw schemas, preserving original JSONL line provenance."""
        path = Path(source['path'])
        require(sha(path) == source['sha256'] and path.stat().st_size == source['bytes'], 'Source checksum/size')
        if source['source_kind'] == 'rule_based_scientific':
            h, events, targets, footer = read_episode(path)
            require(h['job']['job_id'] == source['job_id'] and h['manifest_sha256'] == ctx.config['rule_based']['engineering_manifest_sha256'], 'Rule-based header identity')
            numbered = enumerate(events, 2)
            target_map = {r['round']: r['targets'] for r in targets}
            require(sorted(target_map) == list(range(1, 25)), 'All-node target rounds')
        else:
            h, footer, selected = (None, None, [])
            with gzip.open(path, 'rt') as stream:
                for line_number, line in enumerate(stream, 1):
                    record = json.loads(line)
                    kind = record['type']
                    if kind == 'header':
                        require(h is None and line_number == 1, 'LLM header framing')
                        h = record
                    elif kind == 'footer':
                        footer = record
                    elif kind in ('phase_start', 'turn', 'deal', 'round_end'):
                        if kind == 'turn':
                            record = {k: record[k] for k in ('type', 'round', 'phase', 'agent', 'auto', 'valid')}
                        selected.append((line_number, record))
            require(h['log_schema'] == 1 and h['network_id'] == source['network_id'] and (h['knowledge'] == source['information_setting']) and (h['episode_seed'] == source['environment_seed']), 'LLM header identity')
            numbered = iter(selected)
            target_map = {r: {v: None for v in network['nodes']} for r in range(1, 25)}
        require(footer['status'] == 'completed', 'Source completion')
        nodes = network['nodes']
        node_set = set(nodes)
        edges = {tuple(e) for e in network['edges']}
        deals, ends, phases = (defaultdict(list), {}, defaultdict(dict))
        turns = Counter()
        for line_number, e in numbered:
            kind = e['type']
            if kind == 'deal':
                r = e['round']
                require({e['maker'], e['recipient']} <= node_set and e['maker'] != e['recipient'], 'Deal participants')
                require(tuple(sorted((e['maker'], e['recipient']))) in edges, 'Deal edge')
                require(type(e['maker_points']) is int and type(e['recipient_points']) is int and (0 <= e['maker_points'] <= 24) and (0 <= e['recipient_points'] <= 24) and (e['maker_points'] + e['recipient_points'] == 24), 'Deal integer points')
                deals[r].append({k: e[k] for k in ('round', 'phase', 'offer_id', 'maker', 'recipient', 'maker_points', 'recipient_points')} | {'agreement_order': len(deals[r]) + 1, 'source_record_line': line_number})
            elif kind == 'round_end':
                require(e['round'] not in ends, 'Repeated round end')
                require(set(e['points']) == node_set and all((type(y) is int and 0 <= y <= 24 for y in e['points'].values())), 'Round points schema')
                ends[e['round']] = {'points': e['points'], 'source_record_line': line_number}
            elif kind == 'phase_start':
                require(e['phase'] not in phases[e['round']] and sorted(e['order']) == sorted(nodes), 'Phase permutation')
                phases[e['round']][e['phase']] = {'order': e['order'], 'source_record_line': line_number}
            elif kind == 'turn':
                require(e['valid'], 'Invalid requested action in input')
                turns[e['round'], e['agent'], 'automatic' if e['auto'] else 'requested'] += 1
        require(sorted(ends) == sorted(phases) == list(range(1, 25)), 'Complete 24-round record')
        expected_target = {v: None if source['agent'] in ('zero_intelligence', 'llm') else 12 for v in nodes}
        totals, result = (dict.fromkeys(nodes, 0), [])
        for r in range(1, 25):
            require(sorted(phases[r]) == [1, 2, 3] and target_map[r] == expected_target, 'Phase/target completeness')
            payments = {}
            for deal in deals[r]:
                for v, pay in ((deal['maker'], deal['maker_points']), (deal['recipient'], deal['recipient_points'])):
                    require(v not in payments, 'Two deals for one node')
                    payments[v] = pay
            require(len(deals[r]) <= network['maximum_deals_per_round'], 'Matching capacity')
            expected_points = {v: payments.get(v, 0) for v in nodes}
            require(expected_points == ends[r]['points'] and sum(expected_points.values()) == 24 * len(deals[r]), 'Round/deal reconciliation')
            for v in nodes:
                totals[v] += expected_points[v]
                require(turns[r, v, 'automatic'] + turns[r, v, 'requested'] <= 3, 'Turn slots')
            result.append({'round': r, 'points': expected_points, 'deals': deals[r], 'targets': dict(target_map[r]), 'phase_orders': [phases[r][p]['order'] for p in (1, 2, 3)], 'phase_source_lines': [phases[r][p]['source_record_line'] for p in (1, 2, 3)], 'source_record_line': ends[r]['source_record_line'], 'turn_counts': {v: {'requested': turns[r, v, 'requested'], 'automatic': turns[r, v, 'automatic']} for v in nodes}})
            if source['agent'] == 'adaptive_aspiration':
                for v in nodes:
                    if v not in payments:
                        expected_target[v] = max(0, expected_target[v] - 1)
                    elif payments[v] > expected_target[v]:
                        expected_target[v] = min(24, expected_target[v] + 1)
                    else:
                        require(payments[v] == expected_target[v], 'Deal below aspiration')
        require(footer['totals'] == totals, 'Footer totals reconciliation')
        return {'rounds': result, 'totals': totals, 'header_schema': h.get('schema', h.get('log_schema'))}

    def derive_tables(source, network, classes, cfg):
        episode = read_source(source, network)
        eid = source['analysis_episode_id']
        base = {k: source[k] for k in ('analysis_episode_id', 'sample', 'agent', 'network_id', 'information_setting')}
        tables = {k: [] for k in TABLES}
        class_of = {node: row['class_id'] for row in classes for node in row['members']}
        tables['episodes'].append({'source': source, 'header_schema': episode['header_schema'], 'rounds': 24, 'phase_orders': 72, 'n_nodes': len(network['nodes']), 'totals': episode['totals'], 'completed_deals': sum((len(r['deals']) for r in episode['rounds'])), 'source_hash_verified': True, 'all_rounds_reconciled': True, 'all_targets_verified': True if source['agent'] != 'llm' else None})
        for r in episode['rounds']:
            round_number = r['round']
            matching = sorted((sorted((d['maker'], d['recipient'])) for d in r['deals']))
            zero = sum((d['maker_points'] == 0 or d['recipient_points'] == 0 for d in r['deals']))
            nr = {'analysis_episode_id': eid, 'round': round_number, 'completed_deals': len(r['deals']), 'maximum_deals_per_round': network['maximum_deals_per_round'], 'matching_fraction': len(r['deals']) / network['maximum_deals_per_round'], 'maximum_matching': int(len(r['deals']) == network['maximum_deals_per_round']), 'created_points': sum(r['points'].values()), 'zero_payoff_deals': zero, 'matching': matching, 'phase_orders': r['phase_orders'], 'phase_source_lines': r['phase_source_lines'], 'source_record_line': r['source_record_line']}
            tables['round_network'].append(nr)
            for d in r['deals']:
                tables['deals'].append({'analysis_episode_id': eid, **d, 'maker_class': class_of[d['maker']], 'recipient_class': class_of[d['recipient']]})
            for node in network['nodes']:
                d = next((d for d in r['deals'] if node in (d['maker'], d['recipient'])), None)
                requested, automatic = (r['turn_counts'][node]['requested'], r['turn_counts'][node]['automatic'])
                tables['round_nodes'].append({'analysis_episode_id': eid, 'round': round_number, 'node': node, 'class_id': class_of[node], 'points': r['points'][node], 'participated': int(d is not None), 'received_share': r['points'][node] / 24 if d is not None else None, 'partner': (d['recipient'] if node == d['maker'] else d['maker']) if d is not None else None, 'my_deal_role': ('maker' if node == d['maker'] else 'recipient') if d is not None else None, 'agreement_phase': d['phase'] if d is not None else None, 'agreement_order': d['agreement_order'] if d is not None else None, 'offer_id': d['offer_id'] if d is not None else None, 'round_start_target': r['targets'][node], 'aspiration_round_start': r['targets'][node] if source['agent'] == 'adaptive_aspiration' else None, 'requested_turns': requested, 'automatic_passes': automatic, 'skipped_slots': 3 - requested - automatic, 'source_round_end_line': r['source_record_line'], 'source_deal_line': d['source_record_line'] if d is not None else None})
        for window in ('primary', 'no_last'):
            w = cfg['windows'][window]
            selected = [r for r in tables['round_nodes'] if w['first_round'] <= r['round'] <= w['last_round']]
            pernode = {}
            for node in network['nodes']:
                rows = [r for r in selected if r['node'] == node]
                value = node_window([r['points'] for r in rows], [r['participated'] for r in rows])
                pernode[node] = value
                tables['episode_node_windows'].append({**base, 'window': window, 'node': node, 'class_id': class_of[node], **value})
            for c in classes:
                value = class_window([pernode[node] for node in c['members']])
                touching = {(r['round'], d['offer_id']) for r in episode['rounds'] if w['first_round'] <= r['round'] <= w['last_round'] for d in r['deals'] if d['maker'] in c['members'] or d['recipient'] in c['members']}
                tables['episode_class_windows'].append({**base, 'window': window, 'class_id': c['class_id'], **value, 'unique_deals_touching_class': len(touching)})
            rounds = [r for r in tables['round_network'] if w['first_round'] <= r['round'] <= w['last_round']]
            tables['episode_network_windows'].append({**base, 'window': window, **network_window(rounds, network['maximum_deals_per_round'])})
        return tables

    class GzipRows:

        def __init__(self, path):
            self.path = Path(path)
            self.raw = self.path.open('xb')
            self.stream = gzip.GzipFile(filename='', fileobj=self.raw, mode='wb', compresslevel=6, mtime=0)
            self.rows = 0

        def write(self, row):
            self.stream.write(encoded(row) + b'\n')
            self.rows += 1

        def close(self):
            self.stream.close()
            self.raw.close()
            return {'rows': self.rows, 'bytes': self.path.stat().st_size, 'sha256': sha(self.path)}

    def build_cell(args):
        key, sources, out, cfg, network, classes = args
        sample, net, agent, setting = key
        relative = Path('processed') / sample / net / agent / setting
        folder = Path(out) / relative
        folder.mkdir(parents=True)
        writers = {name: GzipRows(folder / (name + '.jsonl.gz')) for name in TABLES}
        counts, coverage, llm_values = (Counter(), {}, [])
        try:
            for source in sources:
                try:
                    tables = derive_tables(source, network, classes, cfg)
                except Exception as error:
                    raise ValueError(source['analysis_episode_id'] + ': ' + str(error)) from error
                for name, rows in tables.items():
                    for row in rows:
                        writers[name].write(row)
                    counts[name] += len(rows)
                counts['node_rounds_with_zero_payoff_trade'] += sum((r['participated'] == 1 and r['points'] == 0 for r in tables['round_nodes']))
                if agent == 'adaptive_aspiration':
                    counts['adaptive_node_rounds'] += len(tables['round_nodes'])
                    counts['adaptive_node_rounds_without_requested_turn'] += sum((r['requested_turns'] == 0 for r in tables['round_nodes']))
                for row in tables['episode_class_windows']:
                    ck = (row['window'], row['class_id'])
                    r = coverage.setdefault(ck, {'sample': sample, 'network_id': net, 'agent': agent, 'information_setting': setting, 'window': row['window'], 'class_id': row['class_id'], 'n_members': row['n_members'], 'candidate_episodes': 0, 'defined_conditional_episodes': 0, 'undefined_conditional_episodes': 0, 'defined_node_share_values': 0, 'nominal_node_share_values': 0, 'participant_opportunities': 0, 'participant_deals': 0, 'unique_deals_touching_class': 0, 'zero_payoff_participant_deals': 0})
                    r['candidate_episodes'] += 1
                    r['defined_conditional_episodes'] += int(row['share_defined'])
                    r['undefined_conditional_episodes'] += int(not row['share_defined'])
                    r['defined_node_share_values'] += row['defined_node_shares']
                    r['nominal_node_share_values'] += row['n_members']
                    r['participant_opportunities'] += row['opportunities']
                    r['participant_deals'] += row['deal_participations']
                    r['unique_deals_touching_class'] += row['unique_deals_touching_class']
                    r['zero_payoff_participant_deals'] += row['zero_payoff_participant_deals']
                    if sample == 'llm_original' and row['window'] == 'primary':
                        llm_values.append({k: row[k] for k in ('analysis_episode_id', 'network_id', 'information_setting', 'class_id', 'earnings_24', 'participation', 'share_agent_first')})
            table_info = {}
            for name, writer in writers.items():
                table_info[name] = {'path': str(relative / writer.path.name), **writer.close()}
            return {'sample': sample, 'network_id': net, 'agent': agent, 'information_setting': setting, 'episode_count': len(sources), 'tables': table_info, 'counts': dict(counts), 'coverage': [coverage[k] for k in sorted(coverage)], 'LLM_primary_values': llm_values}
        except BaseException:
            for writer in writers.values():
                if not writer.raw.closed:
                    writer.close()
            raise
    cfg=ctx.config['rule_based']
    node_map=ctx.config['rule_map']['node_classes']
    classes={n:[r for r in node_map if r['network_id']==n] for n in cfg['networks']}
    manifest=load(ctx.root/'data/rule_based/provenance/manifests/master_v1_20261217T083722.json')
    sources=ctx.sources();grouped=defaultdict(list)
    for row in sources:grouped[row['sample'],row['network_id'],row['agent'],row['information_setting']].append(row)
    require(len(sources)==24640 and len(grouped)==88,'Complete independent samples')
    out=ctx.folder('rule_based/records');cells=[]
    for key,selected in sorted(grouped.items()):
        selected.sort(key=lambda r:r['identity'])
        result=build_cell((key,selected,out,cfg,manifest['networks'][key[1]],classes[key[1]]))
        cells.append(result)
        print('Reconstructed rule comparison cell: '+ '/'.join(key),flush=True)
    ctx.save(out/'output_inventory.json',{'cells':cells})


def profiles(ctx):

    cfg=ctx.config['rule_based'];catalogue=ctx.stream_catalogue()
    node_map=ctx.config['rule_map'];classes_all=node_map
    strata={s['stream_id']:s for s in ctx.strata()['strata']}
    streams={s['stream_id']:s for s in catalogue['streams']}
    dataset=ctx.output/'rule_based/records'
    cells=load(dataset/'output_inventory.json')['cells']
    save=ctx.save
    started=timer=time.perf_counter()
    node_map=node_map['node_classes']
    cells=[c for c in cells if c['sample'] in ('main','llm_original')]
    out=ctx.folder('rule_based/profiles')
    for name in ['episode_vectors','bootstrap_draws']:(out/name).mkdir(exist_ok=True)
    index_cache, groups, summaries, row_lookup = ({}, {}, [], {})

    for cell in cells:
        main = cell['sample'] == 'main'
        net, agent, setting = (cell['network_id'], cell['agent'], cell['information_setting'])
        sid = 'main/' + net if main else 'llm/' + net + '/' + setting
        if sid not in index_cache:
            stream = streams[sid]
            idx = np.random.Generator(np.random.PCG64(stream['seed'])).integers(0, stream['shape'][1], size=tuple(stream['shape']), dtype=np.int32)
            require(hashlib.sha256(idx.astype('<i4', copy=False).tobytes(order='C')).hexdigest() == stream['indices_sha256'], 'Frozen bootstrap fingerprint')
            index_cache[sid] = idx
        expected_ids = [u['members'][agent] for u in strata[sid]['units']]
        features = feature_list(net, cfg, node_map)
        values, coverage = ordered_matrix(cell, features, expected_ids, dataset)
        draws = bootstrap_means(values, index_cache[sid])
        gid = cell['sample'] + '/' + net + '/' + agent + '/' + setting
        name = gid.replace('/', '__')
        vector_path = out / 'episode_vectors' / (name + '.jsonl.gz')
        draw_path = out / 'bootstrap_draws' / (name + '.jsonl.gz')
        vector_info = write_gzip(vector_path, ({'index': i, 'analysis_episode_id': eid, 'values': clean_values(values[i])} for i, eid in enumerate(expected_ids)))
        draw_info = write_gzip(draw_path, ({'replicate': b, 'values': clean_values(draws[b])} for b in range(2000)))
        for info in (vector_info, draw_info):
            info['path'] = str(Path(info['path']).relative_to(out))
        order_hash = hashlib.sha256(encoded(expected_ids)).hexdigest()
        group = {'group_id': gid, 'sample': cell['sample'], 'network_id': net, 'agent': agent, 'information_setting': setting, 'n_episodes': len(expected_ids), 'stream_id': sid, 'indices_sha256': streams[sid]['indices_sha256'], 'episode_order_sha256': order_hash, 'features': features, 'episode_vectors': vector_info, 'bootstrap_draws': draw_info}
        groups[gid] = {'metadata': group, 'values': values, 'draws': draws}
        for j, f in enumerate(features):
            point, mcse, k = mean_and_mcse(values[:, j], main=main)
            row = {'summary_id': summary_key(gid, f), 'group_id': gid, 'sample': cell['sample'], 'network_id': net, 'agent': agent, 'information_setting': setting, 'window': 'primary', **f, 'point_estimate': point, 'nominal_episodes': len(values), 'contributing_episodes': k, 'undefined_episodes': len(values) - k, 'MCSE': mcse, 'MCSE_status': 'not_applicable_original_LLM' if not main else 'available' if mcse is not None else 'fewer_than_two_defined_episodes', **interval(point, draws[:, j]), 'bootstrap_stream_id': sid, 'indices_sha256': streams[sid]['indices_sha256'], 'episode_order_sha256': order_hash, 'bootstrap_feature_index': j, 'source_counts': coverage[f['class_id'] if f['aggregation_level'] == 'node_class' else '__network__']}
            summaries.append(row)
            row_lookup[row['summary_id']] = row
        print(json.dumps({'groups_complete': len(groups), 'group': gid, 'elapsed_seconds': round(time.perf_counter() - started, 2)}), flush=True)

    primary, secondary = ([], [])

    def contrast(left_id, right_id, kind):
        left, right = (groups[left_id], groups[right_id])
        require(left['metadata']['features'] == right['metadata']['features'], 'Matched feature meanings')
        for j, f in enumerate(left['metadata']['features']):
            l = row_lookup[summary_key(left_id, f)]
            r = row_lookup[summary_key(right_id, f)]
            point = l['point_estimate'] - r['point_estimate'] if l['point_estimate'] is not None and r['point_estimate'] is not None else None
            paired = kind == 'secondary_policy_difference'
            mcse = None
            if paired and f['metric'] != 'share_agent_first':
                mcse = mean_and_mcse(left['values'][:, j] - right['values'][:, j], main=True)[1]
            yield {'contrast_id': kind + '::' + l['summary_id'] + '::minus::' + r['summary_id'], 'contrast_kind': kind, 'network_id': l['network_id'], 'information_setting': l['information_setting'], 'window': 'primary', **f, 'left_agent': l['agent'], 'right_agent': r['agent'], 'left_summary_id': l['summary_id'], 'right_summary_id': r['summary_id'], 'left_point': l['point_estimate'], 'right_point': r['point_estimate'], 'point_estimate': point, 'left_nominal_episodes': l['nominal_episodes'], 'right_nominal_episodes': r['nominal_episodes'], 'left_contributing_episodes': l['contributing_episodes'], 'right_contributing_episodes': r['contributing_episodes'], 'MCSE': mcse, 'MCSE_status': 'paired_main_simulation_precision' if mcse is not None else 'not_computed_for_this_comparison', **interval(point, left['draws'][:, j] - right['draws'][:, j]), 'resampling_relation': 'shared_main_replica_draws' if paired else 'independent_LLM_and_main_samples', 'left_bootstrap_stream': l['bootstrap_stream_id'], 'right_bootstrap_stream': r['bootstrap_stream_id'], 'main_baseline_reused_between_LLM_settings': not paired}

    for n in cfg['networks']:
        for setting in cfg['information_settings']:
            for agent in cfg['agents']:
                primary.extend(contrast(f'llm_original/{n}/llm/{setting}', f'main/{n}/{agent}/full_map', 'primary_LLM_minus_main'))
        for i, right_agent in enumerate(cfg['agents']):
            for left_agent in cfg['agents'][i + 1:]:
                secondary.extend(contrast(f'main/{n}/{left_agent}/full_map', f'main/{n}/{right_agent}/full_map', 'secondary_policy_difference'))

    require((len(summaries), len(primary), len(secondary)) == (400, 480, 240), 'Complete summary/contrast grids')

    require(len(index_cache) == 24 and len({r['summary_id'] for r in summaries}) == 400, 'Stream and summary uniqueness')

    write_rows(out / 'summary_estimates.jsonl', summaries)

    write_rows(out / 'primary_contrasts.jsonl', primary)

    write_rows(out / 'secondary_policy_contrasts.jsonl', secondary)

    write_rows(out / 'monte_carlo_precision.jsonl', [r for r in summaries if r['sample'] == 'main'])

    status = []

    for kind, rows in [('summary', summaries), ('primary_contrast', primary), ('secondary_contrast', secondary)]:
        for r in rows:
            status.append({'statistic_kind': kind, 'statistic_id': r.get('summary_id', r.get('contrast_id')), **{k: r[k] for k in ('point_estimate', 'defined_draws', 'undefined_draws', 'interval_status')}})

    write_rows(out / 'undefined_draws.jsonl', status)

    save(out / 'bootstrap_inventory.json', {'draws': 2000, 'catalogue_sha256': hashlib.sha256(encoded(catalogue)).hexdigest(), 'groups': [g['metadata'] for g in groups.values()]})

    readable_tables(out, cfg, node_map, summaries, primary)
    print('Completed primary rule-based profiles',flush=True)


def focus(ctx):

    cfg=ctx.config['rule_based'];catalogue=ctx.stream_catalogue()
    node_map=ctx.config['rule_map'];classes_all=node_map
    strata={s['stream_id']:s for s in ctx.strata()['strata']}
    streams={s['stream_id']:s for s in catalogue['streams']}
    dataset=ctx.output/'rule_based/records'
    cells=load(dataset/'output_inventory.json')['cells']
    save=ctx.save
    started=timer=time.perf_counter()

    p2=dataset;p3=ctx.output/'rule_based/profiles';out=ctx.folder('rule_based/focus');(out/'groups').mkdir(exist_ok=True)
    registry={r['network_id']:r for r in classes_all['legal_matching_registry']}
    networks=load(ctx.root/'data/rule_based/provenance/manifests/master_v1_20261217T083722.json')['networks']
    cells=[c for c in cells if c['sample'] in ('main','llm_original')]
    p3_groups={g['group_id']:g for g in load(p3/'bootstrap_inventory.json')['groups']}
    profiles=list(read_lines(p3/'summary_estimates.jsonl'))
    profile_index={(r['group_id'],r['aggregation_level'],r['class_id'],r['metric']):r for r in profiles}
    weights, group_metadata, five_data = ({}, [], {})

    patterns_out, five_out, trajectories, orderings = ([], [], [], [])

    star_checks, trajectory_checks = (Counter(), Counter())

    for cell in cells:
        net, agent, setting = (cell['network_id'], cell['agent'], cell['information_setting'])
        gid = cell['sample'] + '/' + net + '/' + agent + '/' + setting
        sid = 'main/' + net if cell['sample'] == 'main' else 'llm/' + net + '/' + setting
        if sid not in weights:
            spec = streams[sid]
            indices = np.random.Generator(np.random.PCG64(spec['seed'])).integers(0, spec['shape'][1], size=tuple(spec['shape']), dtype=np.int32)
            require(hashlib.sha256(indices.astype('<i4', copy=False).tobytes(order='C')).hexdigest() == spec['indices_sha256'], 'Bootstrap fingerprint')
            weights[sid] = np.stack([np.bincount(row, minlength=spec['shape'][1]) for row in indices]).astype(float)
        expected_ids = [u['members'][agent] for u in strata[sid]['units']]
        position = {eid: i for i, eid in enumerate(expected_ids)}
        n = len(expected_ids)
        classes = [c for c in classes_all['node_classes'] if c['network_id'] == net]
        class_of = {v: c['class_id'] for c in classes for v in c['members']}
        features, legal, sequences = matching_features(registry[net])
        for f in features:
            if f['metric'] == 'edge_trade_rate':
                f['endpoint_classes'] = [class_of[v] for v in f['edge']]
        pindex = {m: i for i, m in enumerate(legal)}
        eindex = {tuple(e): len(legal) + i for i, e in enumerate(registry[net]['canonical_edges'])}
        sindex = {s: len(legal) + len(eindex) + i for i, s in enumerate(sequences)}
        cindex = {f['category']: i for i, f in enumerate(features) if 'category' in f}
        counts = np.zeros((n, len(features)), dtype=np.int16)
        round_records, deal_records = ({}, defaultdict(list))
        all_match = np.full((n, 24), -1, dtype=np.int16)
        for r in read_lines(p2 / cell['tables']['round_network']['path']):
            i = position[r['analysis_episode_id']]
            require(all_match[i, r['round'] - 1] == -1, 'Duplicate network round')
            all_match[i, r['round'] - 1] = r['completed_deals']
            if 13 <= r['round'] <= 24:
                round_records[r['analysis_episode_id'], r['round']] = r
        require((all_match >= 0).all(), 'All network rounds present')
        for r in read_lines(p2 / cell['tables']['deals']['path']):
            if 13 <= r['round'] <= 24:
                deal_records[r['analysis_episode_id'], r['round']].append(r)
        contexts = []
        for eid in expected_ids:
            i = position[eid]
            for t in range(13, 25):
                r = round_records[eid, t]
                deals = sorted(deal_records[eid, t], key=lambda d: d['agreement_order'])
                sequence = tuple((tuple(sorted((d['maker'], d['recipient']))) for d in deals))
                matching = canonical_matching(r['matching'])
                require(canonical_matching(sequence) == matching and len(sequence) == r['completed_deals'], 'Accepted sequence/matching agreement')
                category, residual = classify_round(sequence, networks[net]['maximum_deals_per_round'], legal)
                counts[i, pindex[matching]] += 1
                counts[i, sindex[sequence]] += 1
                counts[i, cindex[category]] += 1
                for edge in matching:
                    counts[i, eindex[edge]] += 1
                contexts.append({'analysis_episode_id': eid, 'index': i, 'round': t, 'environment_group_id': strata[sid]['units'][i]['environment_group_id'], 'matching': [list(e) for e in matching], 'sequence': [list(e) for e in sequence], 'completed_deals': len(sequence), 'capacity_category': category, 'residual_graph_capacity_after_first': residual, 'first_agreement_phase': deals[0]['phase'] if deals else None, 'source_deal_lines': [d['source_record_line'] for d in deals], 'source_round_end_line': r['source_record_line']})
        require(np.all(counts[:, :len(legal)].sum(axis=1) == 12) and np.all(counts[:, list(cindex.values())].sum(axis=1) == 12), 'Partition of primary-window rounds')
        freq = counts.astype(float) / 12
        draws = complete_bootstrap(freq, weights[sid])
        base = {'sample': cell['sample'], 'network_id': net, 'agent': agent, 'information_setting': setting, 'bootstrap_stream_id': sid, 'indices_sha256': streams[sid]['indices_sha256']}
        estimates = summary_rows(gid, freq, draws, features, base, 'matching')
        for j, row in enumerate(estimates):
            row['event_count'], row['round_opportunities'] = (int(counts[:, j].sum()), n * 12)
        patterns_out.extend(estimates)
        folder = out / 'groups' / gid.replace('/', '__')
        folder.mkdir()
        meta = {'group_id': gid, **base, 'n_episodes': n, 'episode_order_sha256': hashlib.sha256(encoded(expected_ids)).hexdigest(), 'matching_features': features, 'matching_vectors': cache_file(out, folder.relative_to(out) / 'matching_vectors.jsonl.gz', ({'index': i, 'analysis_episode_id': eid, 'counts': counts[i].astype(int).tolist()} for i, eid in enumerate(expected_ids))), 'matching_draws': cache_file(out, folder.relative_to(out) / 'matching_draws.jsonl.gz', ({'replicate': b, 'values': clean_values(draws[b])} for b in range(2000))), 'sequence_context': cache_file(out, folder.relative_to(out) / 'sequence_context.jsonl.gz', contexts)}
        primary_class = [r for r in read_lines(p2 / cell['tables']['episode_class_windows']['path']) if r['window'] == 'primary']
        ordering, exact = exact_ordering(primary_class, [c['class_id'] for c in classes], n)
        for cl, value in exact.items():
            require(abs(value['point_estimate'] - profile_index[gid, 'node_class', cl, 'earnings_24']['point_estimate']) < 1e-10, 'Ordering/profile reconciliation')
        orderings.append({'group_id': gid, **base, 'window': 'primary', 'ordered_classes_descending': ordering, 'exact_class_earnings': exact, 'point_ordering_only': True})
        if net == 'line5':
            rows = {(r['analysis_episode_id'], r['class_id']): r for r in primary_class}
            x = np.array([[rows[eid, 'A|E']['earnings_24'] - rows[eid, 'C']['earnings_24'], rows[eid, 'B|D']['earnings_24'] - rows[eid, 'A|E']['earnings_24']] for eid in expected_ids])
            f = [{'metric': metric, 'left_class': detail['left_class'], 'right_class': detail['right_class'], 'unit': 'points_per_agent_per_round'} for metric, detail in cfg['focused_contrasts'].items()]
            bs = complete_bootstrap(x, weights[sid])
            five_out.extend(summary_rows(gid, x, bs, f, base, 'five_node'))
            five_data[agent, setting] = {'base': base, 'points': x.mean(axis=0), 'draws': bs}
            old = p3_groups[gid]
            old_draw = np.array([r['values'] for r in read_lines(p3 / old['bootstrap_draws']['path'])], dtype=float)
            for j, feature in enumerate(f):
                ix = [next((k for k, v in enumerate(old['features']) if v['class_id'] == cl and v['metric'] == 'earnings_24')) for cl in (feature['left_class'], feature['right_class'])]
                require(np.allclose(bs[:, j], old_draw[:, ix[0]] - old_draw[:, ix[1]], atol=1e-10, rtol=0), 'Five-node shared class covariance')
            meta.update(five_features=f, five_vectors=cache_file(out, folder.relative_to(out) / 'five_vectors.jsonl.gz', ({'index': i, 'analysis_episode_id': eid, 'values': clean_values(x[i])} for i, eid in enumerate(expected_ids))), five_draws=cache_file(out, folder.relative_to(out) / 'five_draws.jsonl.gz', ({'replicate': b, 'values': clean_values(bs[b])} for b in range(2000))))
        if net in ('star3', 'star4'):
            star_checks.update(star_identity(cell, expected_ids, classes, primary_class, p2))
        if agent == 'adaptive_aspiration' and cell['sample'] == 'main':
            x, f, qc = trajectory_data(cell, expected_ids, networks[net], classes, p2, all_match)
            bs = complete_bootstrap(x, weights[sid])
            rows = summary_rows(gid, x, bs, f, base, 'adaptive_trajectory')
            for j, row in enumerate(rows):
                row['window'] = 'trajectory'
                row['iqr_kind'] = 'across_episode_class_mean_targets' if row['metric'] == 'aspiration_round_start' else None
                q = np.quantile(x[:, j], [0.25, 0.5, 0.75], method='linear') if row['iqr_kind'] else [None] * 3
                row.update(q25=float(q[0]) if q[0] is not None else None, median=float(q[1]) if q[1] is not None else None, q75=float(q[2]) if q[2] is not None else None)
            trajectories.extend(rows)
            old = p3_groups[gid]
            old_draw = np.array([r['values'] for r in read_lines(p3 / old['bootstrap_draws']['path'])], dtype=float)
            for k, previous in enumerate(old['features']):
                if previous['metric'] not in ('earnings_24', 'participation', 'matching_fraction', 'maximum_matching_frequency'):
                    continue
                js = [j for j, f0 in enumerate(f) if f0['metric'] == previous['metric'] and f0['class_id'] == previous['class_id'] and (13 <= f0['round'] <= 24)]
                require(len(js) == 12 and np.allclose(bs[:, js].mean(axis=1), old_draw[:, k], atol=1e-10, rtol=0), 'Late-window trajectory/bootstrap reconciliation')
                trajectory_checks['primary_feature_reconciliations'] += 1
            trajectory_checks.update(qc)
            meta.update(trajectory_features=f, trajectory_vectors=cache_file(out, folder.relative_to(out) / 'trajectory_vectors.jsonl.gz', ({'index': i, 'analysis_episode_id': eid, 'values': clean_values(x[i])} for i, eid in enumerate(expected_ids))), trajectory_draws=cache_file(out, folder.relative_to(out) / 'trajectory_draws.jsonl.gz', ({'replicate': b, 'values': clean_values(bs[b])} for b in range(2000))))
        group_metadata.append(meta)
        print(json.dumps({'groups_complete': len(group_metadata), 'group': gid, 'elapsed_seconds': round(time.perf_counter() - timer, 2)}), flush=True)

    cross_gap = []

    for setting in cfg['information_settings']:
        for agent in cfg['agents']:
            left, right = (five_data['llm', setting], five_data[agent, 'full_map'])
            for j, metric in enumerate(cfg['focused_contrasts']):
                point = float(left['points'][j] - right['points'][j])
                cross_gap.append({'summary_id': f'five_node_gap_difference::{setting}/{agent}/{metric}', 'network_id': 'line5', 'LLM_setting': setting, 'right_agent': agent, 'metric': metric, 'window': 'primary', 'direction': 'LLM gap minus main-agent gap', 'point_estimate': point, 'left_n': 10, 'right_n': 1000, **interval(point, left['draws'][:, j] - right['draws'][:, j])})

    concordance = []

    group_index = {g['group_id']: g for g in group_metadata}

    for net in cfg['networks']:
        a = group_index[f'main/{net}/equal_split/full_map']
        b = group_index[f'main/{net}/zero_intelligence/full_map']
        counts = Counter()
        for left, right in zip(read_lines(out / a['sequence_context']['path']), read_lines(out / b['sequence_context']['path']), strict=True):
            require((left['environment_group_id'], left['round']) == (right['environment_group_id'], right['round']), 'Control concordance pairing')
            counts['rounds'] += 1
            counts['different_matchings'] += left['matching'] != right['matching']
            counts['different_accepted_edge_sequences'] += left['sequence'] != right['sequence']
            counts['different_first_agreement_phase'] += left['first_agreement_phase'] != right['first_agreement_phase']
        concordance.append({'network_id': net, 'label': 'post-Phase3 descriptive concordance diagnostic', **counts})

    star_profiles = [r for r in profiles if r['network_id'] in ('star3', 'star4') and r['aggregation_level'] == 'node_class']

    require((len(patterns_out), len(five_out), len(cross_gap), len(trajectories), len(star_profiles), len(orderings)) == (675, 10, 12, 1536, 60, 40), 'Complete Phase 4 result grids')

    for name, rows in [('matching_and_relation_estimates.jsonl', patterns_out), ('five_node_contrasts.jsonl', five_out), ('five_node_LLM_minus_main.jsonl', cross_gap), ('adaptive_trajectories.jsonl', trajectories), ('star_profiles.jsonl', star_profiles), ('earnings_orderings.jsonl', orderings), ('control_concordance.jsonl', concordance)]:
        write_rows(out / name, rows)

    save(out / 'cache_inventory.json', {'groups': group_metadata, 'bootstrap_draws': 2000})

    save(out / 'measurement_checks.json', {'passed': True, 'star_identities': dict(star_checks), 'adaptive_trajectories': dict(trajectory_checks), 'five_node_bootstrap_class_reconciliations': 10})
    print('Completed focused rule-based comparisons',flush=True)


def robustness(ctx):

    cfg=ctx.config['rule_based'];catalogue=ctx.stream_catalogue()
    node_map=ctx.config['rule_map'];classes_all=node_map
    strata={s['stream_id']:s for s in ctx.strata()['strata']}
    streams={s['stream_id']:s for s in catalogue['streams']}
    dataset=ctx.output/'rule_based/records'
    cells=load(dataset/'output_inventory.json')['cells']
    save=ctx.save
    started=timer=time.perf_counter()

    out=ctx.folder('rule_based/robustness')
    for name in ['episode_vectors','bootstrap_draws']:(out/name).mkdir(exist_ok=True)
    indices=stream_indices(catalogue)
    weights={sid:np.stack([np.bincount(r,minlength=x.shape[1]) for r in x]).astype(float) for sid,x in indices.items()}
    save(out / 'pairing_checks.json', check_pairing(cells, dataset, strata))

    groups, summaries, lookup, orderings = ({}, [], {}, [])

    for cell in cells:
        net, agent, setting = (cell['network_id'], cell['agent'], cell['information_setting'])
        sid = 'main/' + net if cell['sample'] == 'main' else 'llm/' + net + '/' + setting
        ids = [u['members'][agent] for u in strata[sid]['units']]
        regular = feature_list(net, cfg, node_map['node_classes'])
        for window in ('primary', 'no_last'):
            gid = group_id(cell, window)
            x, coverage, class_rows = read_matrix(cell, regular, ids, dataset, window)
            features = list(regular)
            if net == 'line5':
                for label, f in cfg['focused_contrasts'].items():
                    left = next((j for j, z in enumerate(regular) if z['class_id'] == f['left_class'] and z['metric'] == 'earnings_24'))
                    right = next((j for j, z in enumerate(regular) if z['class_id'] == f['right_class'] and z['metric'] == 'earnings_24'))
                    x = np.column_stack((x, x[:, left] - x[:, right]))
                    features.append({'aggregation_level': 'focused_contrast', 'class_id': f['left_class'] + '-minus-' + f['right_class'], 'left_class': f['left_class'], 'right_class': f['right_class'], 'metric': label, 'unit': 'points_per_agent_per_round'})
            draws = weighted_means(x, weights[sid])
            name = gid.replace('/', '__') + '.jsonl.gz'
            vector_info = write_gzip(out / 'episode_vectors' / name, ({'index': i, 'analysis_episode_id': eid, 'values': clean_values(x[i])} for i, eid in enumerate(ids)))
            draw_info = write_gzip(out / 'bootstrap_draws' / name, ({'replicate': b, 'values': clean_values(draws[b])} for b in range(2000)))
            for info in (vector_info, draw_info):
                info['path'] = str(Path(info['path']).relative_to(out))
            base = {k: cell[k] for k in ('sample', 'network_id', 'agent', 'information_setting')}
            meta = {'group_id': gid, **base, 'window': window, 'n_episodes': len(ids), 'stream_id': sid, 'indices_sha256': streams[sid]['indices_sha256'], 'episode_order_sha256': hashlib.sha256(encoded(ids)).hexdigest(), 'features': features, 'episode_vectors': vector_info, 'bootstrap_draws': draw_info}
            grows = []
            for j, f in enumerate(features):
                point, mcse, k = mean_and_mcse(x[:, j], main=cell['sample'] == 'main')
                r = {'summary_id': summary_id(gid, f), 'group_id': gid, **base, 'window': window, **f, 'point_estimate': point, 'nominal_episodes': len(ids), 'contributing_episodes': k, 'undefined_episodes': len(ids) - k, 'MCSE': mcse, 'MCSE_status': 'main_simulation_precision' if cell['sample'] == 'main' else 'not_main_simulation_sample', **interval(point, draws[:, j]), 'bootstrap_stream_id': sid, 'feature_index': j, 'source_counts': dict(coverage[f['class_id'] or '__network__']) if f['aggregation_level'] != 'focused_contrast' else {'within_episode_contrasts': len(ids)}}
                summaries.append(r)
                lookup[r['summary_id']] = r
                grows.append(r)
            groups[gid] = {'metadata': meta, 'values': x, 'draws': draws, 'rows': grows}
            classes = [c['class_id'] for c in node_map['node_classes'] if c['network_id'] == net]
            order, exact = exact_ordering(class_rows, classes, len(ids))
            orderings.append({'group_id': gid, **base, 'window': window, 'ordered_classes_descending': order, 'exact_earnings': exact})
        if len(groups) % 16 == 0:
            print(json.dumps({'groups_complete': len(groups), 'elapsed_seconds': round(time.perf_counter() - started, 2)}), flush=True)

    contrasts, draw_stats, by_comparison = ([], {}, {})

    for window in ('primary', 'no_last'):
        for net in cfg['networks']:
            for setting in cfg['information_settings']:
                left = groups[f'llm_original/{net}/llm/{setting}/{window}']
                for design in ('main', 'matched'):
                    for agent in cfg['agents']:
                        right_setting = 'full_map' if design == 'main' else setting
                        right = groups[f'{design}/{net}/{agent}/{right_setting}/{window}']
                        require(left['metadata']['features'] == right['metadata']['features'], 'Comparison feature order')
                        for j, f in enumerate(left['metadata']['features']):
                            l, r = (left['rows'][j], right['rows'][j])
                            point = l['point_estimate'] - r['point_estimate'] if l['point_estimate'] is not None and r['point_estimate'] is not None else None
                            d = left['draws'][:, j] - right['draws'][:, j]
                            cid = design + '::' + l['summary_id'] + '::minus::' + r['summary_id']
                            row = {'contrast_id': cid, 'comparison_design': design, 'network_id': net, 'information_setting': setting, 'window': window, **f, 'left_agent': 'llm', 'right_agent': agent, 'left_summary_id': l['summary_id'], 'right_summary_id': r['summary_id'], 'left_point': l['point_estimate'], 'right_point': r['point_estimate'], 'point_estimate': point, 'left_nominal_episodes': l['nominal_episodes'], 'right_nominal_episodes': r['nominal_episodes'], 'left_contributing_episodes': l['contributing_episodes'], 'right_contributing_episodes': r['contributing_episodes'], 'resampling_relation': 'joint_original_environment_blocks' if design == 'matched' else 'independent_LLM_and_main_samples', 'left_bootstrap_stream': left['metadata']['stream_id'], 'right_bootstrap_stream': right['metadata']['stream_id'], **interval(point, d)}
                            if design == 'matched':
                                row['block_coverage'] = block_coverage(left['values'][:, j], right['values'][:, j])
                            contrasts.append(row)
                            draw_stats[cid] = d
                            by_comparison[design, net, setting, agent, window, j] = row

    comparison_changes = []

    for key, m in by_comparison.items():
        design, net, setting, agent, window, j = key
        if design != 'matched':
            continue
        base = by_comparison['main', net, setting, agent, window, j]
        r = change_row(m, base, draw_stats[m['contrast_id']], draw_stats[base['contrast_id']], 'matched_minus_main_comparison')
        r.update({'information_setting': setting, 'agent': agent, 'window': window, 'resampling_relation': 'shared_original_LLM_draws; independent_fresh_main_and_original_environment_blocks'})
        comparison_changes.append(r)

    window_changes = []

    for gid, g in groups.items():
        if g['metadata']['window'] != 'no_last':
            continue
        old = groups[gid.rsplit('/', 1)[0] + '/primary']
        for j, row in enumerate(g['rows']):
            r = change_row(row, old['rows'][j], g['draws'][:, j], old['draws'][:, j], 'no_last_minus_primary_summary')
            r.update({k: g['metadata'][k] for k in ('sample', 'agent', 'information_setting')})
            window_changes.append(r)

    for key, row in by_comparison.items():
        design, net, setting, agent, window, j = key
        if window != 'no_last':
            continue
        old = by_comparison[design, net, setting, agent, 'primary', j]
        r = change_row(row, old, draw_stats[row['contrast_id']], draw_stats[old['contrast_id']], 'no_last_minus_primary_comparison')
        r.update({'comparison_design': design, 'agent': agent, 'information_setting': setting})
        window_changes.append(r)

    fit, fit_components, fit_draws = ([], [], [])

    for window in ('primary', 'no_last'):
        for scope, spec in node_map['rmse_scopes'].items():
            require(len(spec['class_keys']) == spec['denominator'], 'Declared equal-class denominator')
            for setting in cfg['information_settings']:
                for agent in cfg['agents']:
                    diffs, draws = ([], [])
                    rid = '/'.join((window, scope, setting, agent))
                    for class_key in spec['class_keys']:
                        net, cl = class_key.split(':')
                        l = groups[f'llm_original/{net}/llm/{setting}/{window}']
                        r = groups[f'main/{net}/{agent}/full_map/{window}']
                        j = next((j for j, f in enumerate(l['metadata']['features']) if f['class_id'] == cl and f['metric'] == 'earnings_24'))
                        d = l['rows'][j]['point_estimate'] - r['rows'][j]['point_estimate']
                        diffs.append(d)
                        draws.append(l['draws'][:, j] - r['draws'][:, j])
                        fit_components.append({'rmse_id': rid, 'class_key': class_key, 'LLM_summary_id': l['rows'][j]['summary_id'], 'agent_summary_id': r['rows'][j]['summary_id'], 'earnings_difference': d, 'squared_difference': d * d, 'class_weight': 1 / spec['denominator'], 'weighted_squared_difference': d * d / spec['denominator']})
                    point = float(rms(np.array(diffs)))
                    bd = rms(np.array(draws).T, axis=1)
                    fit.append({'rmse_id': rid, 'sample': 'main', 'window': window, 'scope': scope, 'information_setting': setting, 'agent': agent, 'class_keys': spec['class_keys'], 'n_classes': spec['denominator'], 'n_networks': len({c.split(':')[0] for c in spec['class_keys']}), 'weighting': 'equal_node_class', 'unit': 'points_per_agent_per_round', 'point_estimate': point, **interval(point, bd)})
                    fit_draws.extend(({'rmse_id': rid, 'replicate': b, 'value': float(v)} for b, v in enumerate(bd)))

    orders = {r['group_id']: r for r in orderings}

    rank_checks = []

    for window in ('primary', 'no_last'):
        for net in cfg['networks']:
            for setting in cfg['information_settings']:
                left = orders[f'llm_original/{net}/llm/{setting}/{window}']
                for agent in cfg['agents']:
                    right = orders[f'main/{net}/{agent}/full_map/{window}']
                    pairs = []
                    from fractions import Fraction
                    for a, b in combinations(left['exact_earnings'], 2):

                        def relation(r):
                            x, y = (Fraction(r['exact_earnings'][c]['numerator'], r['exact_earnings'][c]['denominator']) for c in (a, b))
                            return int(x > y) - int(x < y)
                        ls, rs = (relation(left), relation(right))
                        pairs.append({'left_class': a, 'right_class': b, 'LLM_relation': ls, 'agent_relation': rs, 'reversed_nonzero_ordering': ls * rs == -1, 'same_relation': ls == rs})
                    rank_checks.append({'window': window, 'network_id': net, 'information_setting': setting, 'agent': agent, 'LLM_group_id': left['group_id'], 'agent_group_id': right['group_id'], 'exact_ordering_matches': left['ordered_classes_descending'] == right['ordered_classes_descending'], 'class_pair_comparisons': pairs})

    prior = ctx.output / 'rule_based/profiles'

    p3_rows = {r['summary_id']: r for r in read_lines(prior / 'summary_estimates.jsonl')}

    p3_inventory = load(prior / 'bootstrap_inventory.json')['groups']

    reused_points = 0

    max_draw_difference = 0.0

    for g in p3_inventory:
        now = groups[g['group_id'] + '/primary']
        for j, f in enumerate(g['features']):
            r = p3_rows[summary_id(g['group_id'], f)]
            require(abs(now['rows'][j]['point_estimate'] - r['point_estimate']) < 1e-10 if r['point_estimate'] is not None else now['rows'][j]['point_estimate'] is None, 'Reused Phase 3 means')
            require(now['rows'][j]['source_counts'] == r['source_counts'], 'Reused coverage counts')
            reused_points += 1
        cache = np.array([r['values'] for r in read_lines(prior / g['bootstrap_draws']['path'])], dtype=float)
        current = now['draws'][:, :len(g['features'])]
        require(np.array_equal(np.isnan(current), np.isnan(cache)), 'Reused draw eligibility')
        delta = float(np.nanmax(np.abs(current - cache)))
        require(delta < 1e-10, 'Reused Phase 3 joint draws')
        max_draw_difference = max(max_draw_difference, delta)

    old_gaps = list(read_lines(ctx.output / 'rule_based/focus' / 'five_node_contrasts.jsonl'))

    for r in old_gaps:
        gid = r['group_id'] + '/primary'
        current = next((x for x in groups[gid]['rows'] if x['metric'] == r['metric']))
        require(abs(current['point_estimate'] - r['point_estimate']) < 1e-10 and abs(current['ci_lower'] - r['ci_lower']) < 1e-10 and (abs(current['ci_upper'] - r['ci_upper']) < 1e-10), 'Reused Phase 4 gaps')

    require(len(groups) == 176 and len(summaries) == 1804 and (len(contrasts) == 1968) and (len(comparison_changes) == 984) and (len(window_changes) == 1886) and (len(fit) == 24), 'Complete Phase 5 grids')

    for name, rows in [('summary_estimates', summaries), ('LLM_minus_agent', contrasts), ('matched_minus_main_comparisons', comparison_changes), ('window_changes', window_changes), ('earnings_orderings', orderings), ('rmse_estimates', fit), ('rmse_components', fit_components), ('rank_comparisons', rank_checks)]:
        write_rows(out / (name + '.jsonl'), rows)

    write_gzip(out / 'rmse_draws.jsonl.gz', fit_draws)

    save(out / 'cache_inventory.json', {'groups': [g['metadata'] for g in groups.values()], 'bootstrap_catalogue_sha256': hashlib.sha256(encoded(catalogue)).hexdigest()})

    save(out / 'reconciliation_checks.json', {'Phase3_reused_means': reused_points, 'maximum_Phase3_draw_difference': max_draw_difference, 'Phase4_reused_gap_summaries': len(old_gaps), 'tolerance': 1e-10})
    print('Completed matched/window/fit robustness comparisons',flush=True)


def run(ctx):
    reconstruct(ctx)
    profiles(ctx)
    focus(ctx)
    robustness(ctx)
