#!/usr/bin/env python3
"""Offline reproduction of the submitted Social Sim 2027 paper."""

import argparse
from contextlib import redirect_stderr, redirect_stdout
from datetime import datetime, timezone
import importlib
from importlib.metadata import version
import json
import os
from pathlib import Path
import platform
import shutil
import sys
import time

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'src'))

from llm_network_bargaining.reproduction.core import Workspace,load,require,sha

STAGES=['theory','planned','records','protocol','exploratory','dynamics','offers','cases','rule_based','human']
DEPENDENCIES={'theory':[],'planned':[],'records':[],'protocol':[],
    'exploratory':['planned'],'dynamics':['records'],'offers':['records'],'cases':['records'],
    'rule_based':[],'human':['planned']}
RECIPE_STAGE={'protocol':'protocol','theory':'theory','teaching_examples':'theory',
    'llm_outcomes':'planned','exploratory_errors':'exploratory','exploratory_ordering':'exploratory',
    'decisions':'records','temporal':'dynamics','offers':'offers','cases':'cases','rule_based':'rule_based','human':'human'}


def stages_for(item,registry):
    if item is None:return STAGES
    entry=next((r for r in registry['displays']+registry['prose'] if r['id']==item),None)
    require(entry is not None,'Unknown submitted item: '+item)
    recipes=entry.get('recipes',[entry.get('recipe')])
    selected={RECIPE_STAGE[r] for r in recipes if r in RECIPE_STAGE}
    def add_dependencies(stage):
        for parent in DEPENDENCIES[stage]:
            selected.add(parent);add_dependencies(parent)
    for stage in list(selected):add_dependencies(stage)
    return [stage for stage in STAGES if stage in selected]


def check_inputs(ctx,include_human=False,verify_all=False):
    counts={'llm':0,'main':0,'matched':0};total_bytes=0
    for name,records in [('llm',ctx.data.iter_llm()),('main',ctx.data.iter_rule_based('main')),('matched',ctx.data.iter_rule_based('matched'))]:
        for record in records:
            if verify_all:ctx.data.verify(record)
            counts[name]+=1;total_bytes+=record.bytes
    require(counts=={'llm':160,'main':24000,'matched':480},'Exact saved scientific sample')
    human=ctx.data.human_inputs(ctx.human_directory) if include_human else None
    return {'counts':counts,'compressed_episode_bytes':total_bytes,'all_compressed_hashes_verified':verify_all,
            'human_inputs_verified':len(human) if human else 0,'network_requests':0,'new_model_calls':False}


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command',choices=['all','check','verify','stage','inputs'])
    parser.add_argument('--root',type=Path,default=ROOT,help='Repository directory; defaults to this checkout')
    parser.add_argument('--output',type=Path,help='Fresh output for calculations; existing output for verify')
    parser.add_argument('--human-inputs',type=Path,help='Directory containing the four exact external human files')
    parser.add_argument('--item',help='Focused submitted figure/table/prose ID, e.g. fig:reader-maximum-matchings')
    parser.add_argument('--stage',choices=STAGES,help='Calculation to run with its prerequisites')
    parser.add_argument('--verbose',action='store_true',help='Show detailed calculation progress')
    args=parser.parse_args(argv)
    root=args.root.resolve()
    output=(args.output or root/'outputs/reproduction'/('run_'+str(time.time_ns()))).resolve()
    ctx=Workspace(root,output,args.human_inputs)
    if args.command=='inputs':
        require(args.human_inputs is not None,'Provide --human-inputs with existing exact files')
        sources=ctx.data.human_inputs(args.human_inputs)
        destination=root/'outputs/acquired/human';destination.mkdir(parents=True,exist_ok=True)
        for name,path in sources.items():
            target=destination/name
            if target.exists():require(sha(target)==sha(path),'Existing acquired file differs: '+name)
            else:shutil.copyfile(path,target)
        print('Verified four human inputs at '+str(destination));return 0
    if args.command=='verify':
        require(args.output is not None and output.is_dir(),'Provide --output for an existing calculation')
        from llm_network_bargaining.reproduction.verify import run
        run(ctx,only=args.item);return 0
    if args.command=='check':
        result=check_inputs(ctx,include_human=args.human_inputs is not None,verify_all=True)
        print(json.dumps(result,indent=2));return 0
    require(not output.exists(),'Use a fresh output directory; existing results are preserved: '+str(output))
    registry=load(root/'reproduction/paper_items.json')
    selected=stages_for(args.item,registry)
    if args.command=='stage':
        require(args.stage is not None,'Provide --stage')
        requested={args.stage}
        def add(stage):
            for parent in DEPENDENCIES[stage]:requested.add(parent);add(parent)
        add(args.stage);selected=[stage for stage in STAGES if stage in requested]
    preflight=check_inputs(ctx,include_human='human' in selected,verify_all=False)
    output.mkdir(parents=True)
    os.environ['MPLCONFIGDIR']=str(ctx.folder('cache/matplotlib'))
    os.environ['MPLBACKEND']='Agg'
    manifest={'status':'RUNNING','scope':args.item or ('stage:'+args.stage if args.command=='stage' else 'all'),
        'started_utc':datetime.now(timezone.utc).isoformat(),'python':platform.python_version(),
        'environment':{name:version(name) for name in ['numpy','pandas','scipy','networkx','matplotlib','pydantic','PyYAML','openai','statsmodels','fonttools','Pillow']},
        'preflight':preflight,'stages':[],'new_model_calls':False,'network_requests':0,
        'source_files':{str(p.relative_to(root)):sha(p) for base in [root/'src/llm_network_bargaining/reproduction',root/'configs/paper'] for p in sorted(base.rglob('*')) if p.is_file() and p.suffix in ('.py','.json')}}
    manifest_path=output/'run.json';ctx.save(manifest_path,manifest)
    def execute(name,function):
        print('Starting '+name,flush=True);started=time.perf_counter();ctx.folder('logs')
        manifest['current_stage']=name;ctx.save(manifest_path,manifest)
        if args.verbose:function()
        else:
            with (output/'logs'/(name+'.log')).open('w') as log,redirect_stdout(log),redirect_stderr(log):function()
        seconds=time.perf_counter()-started
        manifest['stages'].append({'name':name,'seconds':seconds,'status':'COMPLETE'});ctx.save(manifest_path,manifest)
        print(f'Completed {name} ({seconds:.1f} seconds)',flush=True)
    try:
        for name in selected:
            module=importlib.import_module('llm_network_bargaining.reproduction.'+name)
            execute(name,lambda module=module:module.run(ctx))
        if args.command=='all':
            from llm_network_bargaining.reproduction import render,verify
            if args.item is None or args.item.startswith('fig:'):execute('figures',lambda:render.render_figures(ctx,only=args.item))
            if args.item is None or args.item.startswith('tab:'):execute('tables',lambda:render.render_tables(ctx,only=args.item))
            execute('verification',lambda:verify.run(ctx,only=args.item))
        manifest.update(status='COMPLETE',completed_utc=datetime.now(timezone.utc).isoformat())
        manifest.pop('current_stage',None);ctx.save(manifest_path,manifest)
        print('Results: '+str(output),flush=True);return 0
    except Exception as error:
        manifest.update(status='FAILED',error=str(error));ctx.save(manifest_path,manifest)
        print(str(error),file=sys.stderr);print('Preserved partial results and logs at '+str(output),file=sys.stderr)
        return 1


if __name__=='__main__':raise SystemExit(main())
