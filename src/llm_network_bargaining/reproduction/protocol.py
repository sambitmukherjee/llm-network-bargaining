"""Saved request audit and exact scripted examples of the task."""
def run(ctx):

    from collections import Counter
    from llm_network_bargaining.engine import Episode
    from llm_network_bargaining.actions import Action,Decision
    from llm_network_bargaining.networks import get_network
    from llm_network_bargaining.prompts import render_prompt
    from llm_network_bargaining.quiz import render_quiz,quiz_response_format
    from llm_network_bargaining.schema import response_format
    from .core import canonical,sha
    from .records import ReconstructionStore
    import hashlib,json
    NAMES={'A':'Talin','B':'Orsa','C':'Pell','D':'Vash'}
    def capture_early(knowledge):
        game = Episode(get_network('stem'), knowledge=knowledge, n_rounds=24, episode_seed=0, turn_order=lambda r, p: ('B', 'A', 'C', 'D'))
        turn = game.next_turn()
        assert (turn.agent, turn.round, turn.phase) == ('B', 1, 1)
        return render_prompt(turn.observation, NAMES)

    def capture_late():
        game = Episode(get_network('line3'), knowledge='own_links', n_rounds=24, episode_seed=0, turn_order=lambda r, p: ('A', 'B', 'C'))
        while (turn := game.next_turn()) is not None:
            r, p, node = (turn.round, turn.phase, turn.agent)
            if (r, p, node) == (24, 2, 'A'):
                assert turn.observation.total_points == 120
                assert sum((past.deal is not None for past in turn.observation.history)) == 15
                text = render_prompt(turn.observation, {k: NAMES[k] for k in 'ABC'})
                assert 'Pell' not in text
                return text
            action = Action('pass')
            if r == 24:
                if p == 1 and node == 'A':
                    action = Action('offer', 'B', 8)
                elif p == 1 and node == 'B':
                    action = Action('offer', 'A', 16)
            elif r % 3 == 1:
                if p == 1 and node == 'A':
                    action = Action('offer', 'B', 8)
                elif p == 1 and node == 'B':
                    action = Action('accept', 'A')
            elif r % 3 == 2:
                if p == 1 and node == 'A':
                    action = Action('offer', 'B', 8)
                elif p == 1 and node == 'B':
                    action = Action('offer', 'C', 16)
                elif p == 1 and node == 'C':
                    action = Action('accept', 'B')
            elif p == 1 and node == 'B':
                action = Action('offer', 'A', 16)
            elif p == 2 and node == 'A':
                action = Action('accept', 'B')
            game.submit(Decision(action))
        raise RuntimeError('Late prompt was not reached')
    out=ctx.folder('protocol')
    stimuli={'early_full_map.txt':capture_early('full_map'),'early_own_links.txt':capture_early('own_links'),
             'late_own_links.txt':capture_late(),'quiz_full_map.txt':render_quiz(get_network('stem'),'B',NAMES,knowledge='full_map',n_rounds=24,episode_seed=0)}
    for name,value in stimuli.items():ctx.text(out/name,value+'\n')
    ctx.save(out/'response_format.json',response_format())
    ctx.save(out/'quiz_response_format.json',quiz_response_format())
    counts=Counter();models=Counter();completion=[];configs={};quiz_scores=Counter();phase_orders=Counter()
    for ref in ctx.data.iter_llm():
        log=ctx.data.read(ref);counts['episodes']+=1;configs[log.header['config_name']]=log.header
        for q in log.quizzes:
            quiz_scores[q['score']]+=1;counts['quizzes']+=1
        for event in log.events:
            kind=event['type'];counts[kind]+=1
            if kind=='turn':counts['automatic_passes' if event['auto'] else 'asked_turns']+=1
            if kind=='phase_start':phase_orders[ref.knowledge]+=1
        for row in log.quizzes+[e for e in log.events if e['type']=='turn' and not e['auto']]:
            meta=row['meta'];models[meta.get('returned_model')]+=1
            for attempt in meta['attempts']:counts['api_attempts']+=1;counts['attempt_'+attempt['outcome']]+=1
            def tokens(obj):
                if isinstance(obj,dict):
                    for key,value in obj.items():
                        if key in ('completion_tokens','output_tokens') and isinstance(value,int):completion.append(value)
                        else:tokens(value)
                elif isinstance(obj,list):
                    for value in obj:tokens(value)
            tokens(meta)
    ctx.save(out/'audit.json',{'counts':dict(counts),'models':dict(models),'quiz_scores':dict(quiz_scores),'phase_orders':dict(phase_orders),
        'maximum_recorded_completion_tokens':max(completion) if completion else None,
        'stimuli':{name:{'sha256_without_file_newline':hashlib.sha256(value.encode()).hexdigest(),'scripted_not_observed':True} for name,value in stimuli.items()},
        'recorded_settings':{name:{'models':header['models'],'settings':header['settings'],'config_sha256':header['config_sha256']} for name,header in configs.items()},
        'new_model_calls':False})
    print('Rebuilt task examples and audited all saved request records',flush=True)

