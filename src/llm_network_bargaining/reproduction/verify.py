"""Independent output checks. Estimators never import reference targets."""

import csv
import gzip
import hashlib
import json
import math
from pathlib import Path
import re

from .core import load, readcsv, require, rows

IDENTITIES=('estimate_id','summary_id','rmse_id','contrast_id','episode_uid','analysis_episode_id',
    'window','config_name','condition_key','network_id','knowledge','node_class','source_id','cohort_id',
    'run_id','aggregation_level','role','metric','information_setting','agent','comparison_id',
    'predictor','configuration_id','comparator','benchmark','class_id','sample','test','measure','label')


def number(value):
    if type(value) in (int,float):return float(value)
    if isinstance(value,str) and re.fullmatch(r'-?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?',value):
        return float(value)
    return None


def numeric_signature(records):
    """Compact complete-output check at nine decimal places, with row identities.

    This supplements the explicit 1e-10 retained-value checks below. The original
    migration audit compared every scalar directly at 1e-10. Fingerprints use
    nine decimals so insignificant differences in floating-point representations
    do not require shipping millions of redundant expected values.
    """
    digest=hashlib.sha256();count=0;n=0
    for record in records:
        n+=1;values={}
        for key,value in record.items():
            numeric=number(value)
            if numeric is not None and math.isfinite(numeric):
                values[key]=int(numeric) if numeric.is_integer() else round(numeric,9)
                if values[key]==0:values[key]=0
        count+=len(values)
        identity={k:str(record[k]) for k in IDENTITIES if k in record}
        digest.update(json.dumps([identity,values],sort_keys=True,separators=(',',':')).encode()+b'\n')
    return {'rows':n,'numeric_fields':count,'numeric_identity_sha256':digest.hexdigest(),'fingerprint_rounding_decimals':9}


def read(path):
    return readcsv(path) if path.suffix=='.csv' else list(rows(path))


def close(actual,expected,path='value'):
    a,b=number(actual),number(expected)
    if a is not None or b is not None:
        require(a is not None and b is not None and math.isclose(a,b,rel_tol=0,abs_tol=1e-10),f'{path}: {actual!r} differs from {expected!r}')
    elif isinstance(expected,dict):
        require(set(actual)==set(expected),path+': mapping keys differ')
        for key,value in expected.items():close(actual[key],value,path+'/'+str(key))
    elif isinstance(expected,list):
        require(len(actual)==len(expected),path+': sequence length differs')
        for i,(a,b) in enumerate(zip(actual,expected)):close(a,b,path+'/'+str(i))
    elif expected in ('',None):require(actual in ('',None),path+': missingness differs')
    else:require(actual==expected,f'{path}: {actual!r} differs from {expected!r}')


def output_path(ctx,value):
    path=(ctx.output/value).resolve()
    require(path.is_relative_to(ctx.output),'Verification path escapes this output')
    return path


def select(records,selector):
    return [r for r in records if all(str(r.get(k,''))==str(v) for k,v in selector.items())]


def pdf_box(path):
    # Matplotlib emits a direct MediaBox array. No third-party PDF reader is
    # needed for this numerical geometry check; visual QA is separate.
    match=re.search(rb'/MediaBox\s*\[\s*([-+\d.]+)\s+([-+\d.]+)\s+([-+\d.]+)\s+([-+\d.]+)\s*\]',path.read_bytes())
    require(match is not None,'Cannot read generated PDF MediaBox: '+str(path))
    return [float(v) for v in match.groups()]


def check_case_sources(trace):
    """Validate complete selected-round coverage and quotations against raw events."""
    slots=trace['slots']
    positions={(r['scheduled_slot']['phase'],r['scheduled_slot']['slot']) for r in slots}
    expected={(phase,slot) for phase in range(1,4) for slot in range(1,len(trace['original_names'])+1)}
    require(len(slots)==len(positions) and positions==expected,'Complete scheduled case round')
    sources={r['source_event_id']:r['payload'] for r in trace['raw_source_events']}
    for row in slots:
        require('frozen_note_coding' not in row,'Case traces contain source notes without coding annotations')
        decision=row['decision']
        if decision is None or not decision['requested_decision']:continue
        original=sources[decision['source_event_id']]
        close(decision['requested'],original['requested'],'Saved case action')
        close(decision['raw_note'],original['requested']['note'],'Exact source quotation')
        close(row['note_occurrence']['raw_note'],decision['raw_note'],'Source note occurrence')
        require(set(row['note_occurrence'])<=set(('analysis_episode_id','source_episode_id','network_id',
            'information_setting','episode_index','source_sha256','note_occurrence_id','turn_id','turn_index',
            'round','phase','slot','node','class_id','raw_note','source_event_id')),'Only source metadata accompanies case notes')


def run(ctx, only=None):
    reference=ctx.root/'reproduction/reference'
    expected=load(reference/'expected_items.json');graphics=load(reference/'expected_graphics.json')
    registry=load(ctx.root/'reproduction/paper_items.json')
    checks=[];cache={}
    def check(id,action):
        try:action();checks.append({'id':id,'passed':True})
        except Exception as error:checks.append({'id':id,'passed':False,'error':str(error)})
    for target in expected['artifact_contracts']:
        if only is not None and not output_path(ctx,target['path']).exists():continue
        def audit(target=target):
            path=output_path(ctx,target['path']);actual=numeric_signature(read(path))
            for key in ['rows','numeric_fields','numeric_identity_sha256']:close(actual[key],target[key],target['path']+'/'+key)
        check('artifact/'+target['path'],audit)
    import numpy as np
    array_files={}
    try:
        for target in expected.get('array_contracts',[]):
            if only is not None and not output_path(ctx,target['path']).exists():continue
            def audit(target=target):
                name=target['path']
                if name not in array_files:array_files[name]=np.load(output_path(ctx,name),allow_pickle=False)
                value=array_files[name][target['member']]
                close(list(value.shape),target['shape'],target['member']+'/shape')
                close(str(value.dtype),target['dtype'],target['member']+'/dtype')
                close(hashlib.sha256(value.tobytes()).hexdigest(),target['sha256'],target['member']+'/payload')
            check('array/'+target['path']+'/'+target['member'],audit)
    finally:
        for archive in array_files.values():archive.close()
    for i,binding in enumerate(expected['direct_bindings']):
        if only is not None and binding['id'].split('/r')[0]!=only:continue
        def audit(binding=binding):
            name=binding['path']
            if name not in cache:cache[name]=read(output_path(ctx,name))
            chosen=select(cache[name],binding['selector']);require(len(chosen)==1,'Unique retained-value selector: '+str(binding['selector']))
            for field,value in binding['values'].items():close(chosen[0][field],value,binding['id']+'/'+field)
        check(f"binding/{binding['id']}/{i}",audit)
    for binding in expected['case_bindings']:
        if only is not None and binding['id'].split('/r')[0]!=only:continue
        def audit(binding=binding):
            trace=load(ctx.output/'cases/cases'/(binding['case']+'_trace.json'))
            chosen=[r for r in trace['slots'] if r['scheduled_slot']['phase']==binding['phase'] and r['scheduled_slot']['slot']==binding['slot']]
            require(len(chosen)==1,'One selected scheduled slot')
            row=chosen[0];close(row['scheduled_slot']['node'],binding['actor'])
            close(row['decision']['requested'],binding['requested_action'])
            normalize=lambda value:value.replace('’',"'")
            close(normalize(row['decision']['raw_note']),normalize(binding['source_note']))
        check('case/'+binding['id'],audit)
    selected_cases={r['case'] for r in expected['case_bindings'] if only is None or r['id'].split('/r')[0]==only}
    for name in sorted(selected_cases):
        check('cases/'+name+'/source_events',lambda name=name:check_case_sources(load(ctx.output/'cases/cases'/(name+'_trace.json'))))
    if selected_cases:
        def submitted_case_scope():
            require(not (ctx.output/'cases/notes').exists(),'Auxiliary notes analyses are outside the submitted paper workflow')
            close(load(ctx.output/'records/table_registry.json')['global_tables'],{},'No global coding tables')
        check('cases/submitted_scope_only',submitted_case_scope)
    shared_streams=only is None or any((ctx.output/name).exists() for name in ['dynamics','offers','cases','rule_based'])
    stream_by={r['stream_id']:r for r in ctx.stream_catalogue()['streams']} if shared_streams else {}
    for stream in (expected['bootstrap_streams'] if shared_streams else []):
        check('stream/'+stream['stream_id'],lambda stream=stream:close(stream_by[stream['stream_id']]['indices_sha256'],stream['indices_sha256']))
    protocol=load(ctx.output/'protocol/audit.json') if (ctx.output/'protocol/audit.json').exists() else None
    for name,sha256 in (expected['stimuli'].items() if protocol else []):
        check('stimulus/'+name,lambda name=name,sha256=sha256:close(protocol['stimuli'][name]['sha256_without_file_newline'],sha256))
    allocations={(r['network_id'],r['node_class']):r for r in load(ctx.output/'theory/allocations.json')} if (ctx.output/'theory/allocations.json').exists() else {}
    for target in (expected['theory_allocations'] if allocations else []):
        key=(target['network_id'],target['node_class'])
        check('theory/'+str(key)+'/'+target['benchmark'],lambda key=key,target=target:close(allocations[key][target['benchmark']],target['allocation'],'fixed allocation'))
    if (ctx.output/'theory/worked_examples.json').exists():
        worked=load(ctx.output/'theory/worked_examples.json')
        check('theory/worked_earnings',lambda:close([worked['four_round'][n]['earnings'] for n in ['A','B','C']],[4.5,15,4.5]))
        check('theory/worked_conditional_shares',lambda:close([worked['four_round'][n]['conditional_share'] for n in ['A','B','C']],[.25,.625,.75]))
        check('theory/product_is_not_earnings',lambda:close([worked['end_class_earnings'],worked['product_of_separate_class_means']],[4.5,6]))
        check('theory/bootstrap_example_count',lambda:close(len(worked['bootstrap_example_draws']),27))
    if (ctx.output/'records/table_registry.json').exists():
        record_registry=load(ctx.output/'records/table_registry.json')
        check('records/complete_replays',lambda:close(sum(r['episodes'] for r in record_registry['cells'] if r['passed']),160))
    for kind,targets in graphics['series'].items():
        if only is not None and not (ctx.output/'render_inputs'/kind/'plotted_series.csv').exists():continue
        series=readcsv(ctx.output/'render_inputs'/kind/'plotted_series.csv')
        index={}
        if targets:
            keys=tuple(targets[0]['selector'])
            for record in series:index.setdefault(tuple(str(record.get(k,'')) for k in keys),record)
        for i,target in enumerate(targets):
            def audit(target=target):
                key=tuple(str(target['selector'][k]) for k in keys)
                chosen=index[key]
                for field,value in target['values'].items():close(chosen.get(field),value,kind+'/'+str(key)+'/'+field)
            check(f'figure_series/{kind}/{i}',audit)
    actual_human=load(ctx.output/'render_inputs/human.json') if (ctx.output/'render_inputs/human.json').exists() else None
    for i,target in enumerate(graphics['human'] if actual_human is not None else []):
        def audit(i=i,target=target):
            actual=actual_human[i]
            for key in ['figure','panel','series','source_selector','estimate','ci_lower','ci_upper','n_complete','n_candidate']:close(actual[key],target[key],'human marker '+str(i)+'/'+key)
            close(json.loads(actual['raw_values']),json.loads(target['raw_values']),'individual human/LLM markers '+str(i))
        check('human_figure/'+str(i),audit)
    for figure in graphics['figures']:
        if only is not None and figure['id']!=only:continue
        check('figure_geometry/'+figure['id'],lambda figure=figure:close(pdf_box(ctx.output/'figures'/figure['filename']),figure['media_box_bp'],figure['id']+'/MediaBox'))
    tables=load(ctx.output/'tables/inventory.json') if (ctx.output/'tables/inventory.json').exists() else None
    # Check displayed numerical cells against the submitted table independently
    # of the unrounded source-field checks. Decorative group rows are mapped
    # explicitly; identifiers and descriptive wording are not numerical data.
    table_cache={}
    declared=set(load(ctx.root/'configs/paper/figure_layout.json')['declared_table_text'])
    def tokens(value):
        value=value.replace('--',',').replace('−','-')
        return [float(v) for v in re.findall(r'(?<![A-Za-z0-9_])[-+]?(?:\d+\.\d+|\d+)(?![A-Za-z0-9_])',value)]
    for cell in expected['table_cells']:
        parent=cell['parent'];old_row=cell['row'];column=cell['column']-1
        if only is not None and parent!=only:continue
        if parent in declared or old_row==0 or parent.startswith('tab:seq-'):continue
        row=old_row
        if parent=='tab:op-recipients':
            if row==1:continue
            row-=1
        if parent=='tab:hc:published_deals':
            if row in (1,6):continue
            row={2:1,3:2,4:3,5:4,7:5,8:6}[row]
        if parent=='tab:dyn-star-windows' and row in (1,6):continue
        label_columns=2 if parent in ['tab:pc-class-earnings','tab:pc-h1-constituents','tab:pc-index-anchors','tab:dyn-star-windows'] else 3 if parent=='tab:rb-rmse-windows' else 1
        if column<label_columns:continue
        if parent=='tab:pc-tests' and row==1 and column in (1,2):continue
        expected_tokens=tokens(cell['expected_latex'])
        if not expected_tokens:continue
        def audit(parent=parent,row=row,column=column,cell=cell,expected_tokens=expected_tokens):
            if parent not in table_cache:table_cache[parent]=load(ctx.output/'tables'/(parent.replace(':','_')+'.json'))['rows']
            actual=table_cache[parent][row][column]
            close(tokens(str(actual)),expected_tokens,cell['id']+'/displayed numbers')
        check('table_cell/'+cell['id'],audit)
    if only is None:
        check('table_count',lambda:close(tables['count'],26))
        check('figure_count',lambda:close(len(list((ctx.output/'figures').glob('*.pdf'))),23))
        check('required_definition_outputs',lambda:require(bool(allocations) and protocol is not None,'Theory and protocol outputs are required'))
    elif only.startswith('tab:'):check('focused_table_count',lambda:close(tables['count'],1))
    elif only.startswith('fig:'):check('focused_figure_count',lambda:close(len(list((ctx.output/'figures').glob('*.pdf'))),1))
    if protocol is not None:
        check('study_counts',lambda:close(protocol['counts']['episodes'],160))
        check('requested_actions',lambda:close(protocol['counts']['asked_turns'],expected['protocol']['asked_turns']))
        check('automatic_actions',lambda:close(protocol['counts']['automatic_passes'],expected['protocol']['automatic_passes']))
        check('perfect_quizzes',lambda:close(protocol['quiz_scores'],{'3':600}))
    selected_prose=[r for r in registry['prose'] if only is None or r['id']==only]
    external_ids={r['id'] for r in selected_prose if r['classification']=='published_external_facts'}
    if external_ids:
        from .core import sha
        declaration=expected['declared_literature_input']
        source=ctx.root/declaration['path']
        declared={r['id']:r for r in load(source)}
        def external_audit(id):
            close(sha(source),declaration['sha256'],'Attributed literature input bytes')
            require(id in declared and declared[id]['classification']=='published_external_facts',
                    'Missing attributed literature declaration: '+id)
            require(bool(declared[id]['citation_keys']) and bool(declared[id]['verification_scope']),
                    'Missing attribution or source-access limitation: '+id)
        for id in sorted(external_ids):
            check('declared_external/'+id,lambda id=id:external_audit(id))
    checks_by_recipe={key:[] for key in registry['recipes']}
    recipe_prefixes={'protocol':['stimulus/','study_counts','requested_actions','automatic_actions','perfect_quizzes'],
        'theory':['theory/'],'teaching_examples':['theory/'],
        'llm_outcomes':['artifact/planned/'],'exploratory_errors':['artifact/exploratory/'],
        'exploratory_ordering':['artifact/exploratory/'],'decisions':['artifact/records/','records/'],
        'temporal':['artifact/dynamics/'],'offers':['artifact/offers/'],'cases':['artifact/cases/','case/'],
        'rule_based':['artifact/rule_based/'],'human':['artifact/human/']}
    for recipe,prefixes in recipe_prefixes.items():
        checks_by_recipe[recipe]=[c['id'] for c in checks if any(c['id'].startswith(prefix) for prefix in prefixes)]
    # The source registry routes assertions through complete producer-output
    # checks and declared definitions. It does not treat numbers inside node
    # labels/model names as empirical values, or lexical matches as evidence.
    prose=[{'id':r['id'],'classification':r['classification'],'recipes':r['recipes'],
            'validation_mode':'declared_external_input' if r['classification']=='published_external_facts' else 'traced_producer_outputs_and_definitions',
            'checks':['declared_external/'+r['id']] if r['classification']=='published_external_facts'
                     else sorted({id for recipe in r['recipes'] for id in checks_by_recipe.get(recipe,[])})}
           for r in selected_prose]
    if prose:
        check('prose_routes_complete',lambda:require(all(r['checks'] for r in prose),
            'Every selected assertion needs a nonempty computation/declared-input check route'))
    result={'passed':all(c['passed'] for c in checks),'checks':checks,'total_checks':len(checks),
        'failed_checks':sum(not c['passed'] for c in checks),'coverage':registry['coverage_counts'],
        'scope':'all' if only is None else only,
        'prose_assertions':prose,'known_limits':registry['known_limits'],
        'verification_targets_used_as_calculation_inputs':False,'new_model_calls':False}
    ctx.save(ctx.output/'verification.json',result)
    require(result['passed'],f"{result['failed_checks']} independent checks failed; see {ctx.output/'verification.json'}")
    print(f"Verified {len(checks)} checks; "+('23 figures, 26 tables and source-located assertion routes' if only is None else only),flush=True)
    return result
