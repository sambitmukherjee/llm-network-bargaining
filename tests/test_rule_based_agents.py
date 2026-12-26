"""Behavioral fixtures, deterministic distribution bounds and observation privacy."""

from collections import Counter
from dataclasses import replace

import pytest

from llm_network_bargaining.actions import Action, Decision
from llm_network_bargaining.bots import ScriptedBot
from llm_network_bargaining.engine import Episode, run_episode
from llm_network_bargaining.networks import get_network
from llm_network_bargaining.observation import (MyDeal, NeighbourDeal, OfferView, PastRound)
from llm_network_bargaining.rule_based_agents import (AGENTS, KeyedDraws, RuleBasedAgent,
    aspiration_from_history, node_seed)
from llm_network_bargaining.seeds import derive_seed


def obs():
    episode = Episode(get_network('star3'), knowledge='full_map', n_rounds=24,
                      episode_seed=0, turn_order=lambda r, p: ('H', 'L1', 'L2', 'L3'))
    return episode.next_turn().observation


def agent(family, identity=0, node='H'):
    return RuleBasedAgent(family, KeyedDraws(node_seed('technical-test', 'star3', identity, node)))


def offered(maker, payoff, phase=1, status='open', recipient='H'):
    return OfferView(1, phase, maker, recipient, 24-payoff, payoff, status)


def past(r, points=None):
    deal = None if points is None else MyDeal('L1', 1, points, 24-points, False)
    return PastRound(r, (), (), (), (), deal, 0 if points is None else points)


@pytest.mark.parametrize('family', AGENTS)
def test_acceptance_priority_with_outgoing_and_phase3(family):
    o = obs()
    incoming = (offered('L1', 0), offered('L2', 16), offered('L3', 16))
    current = replace(o.current, offers_received=incoming,
                      offers_made=(offered('H', 12, recipient='L1'),))
    o = replace(o, current=current, legal=replace(o.legal, can_accept_from=('L1','L2','L3')))
    for final in (False, True):
        modified = replace(o, phase=3 if final else 1,
                           legal=replace(o.legal, final_phase=final, can_offer_to=() if final else o.legal.can_offer_to))
        choices = Counter(agent(family, i).act(modified).action.to for i in range(1200))
        assert set(choices) == ({'L1','L2','L3'} if family == 'zero_intelligence' else {'L2','L3'})
        expected = 1200 / len(choices)
        assert all(abs(n - expected) < expected * .2 for n in choices.values())
        assert all(agent(family, i).act(modified).action.kind == 'accept' for i in range(5))


def test_zero_offer_is_a_deal_not_nonparticipation():
    for own in (0, 24):
        net = get_network('pair')
        agents = {'A': ScriptedBot({(1,1): Action('offer', 'B', own)}),
                  'B': RuleBasedAgent('zero_intelligence', KeyedDraws(4))}
        result = run_episode(net, agents, knowledge='own_links', n_rounds=1, episode_seed=0,
                             turn_order=lambda r,p: ('A','B'))
        assert len(result.deals) == 1
        assert result.totals == {'A': own, 'B':24-own}
        assert result.offers[0].status == 'accepted'
        assert len([t for t in result.turns if t.agent == 'B']) == 1


@pytest.mark.parametrize('family', AGENTS)
def test_uniform_partners_amounts_and_no_random_pass(family):
    o = obs()
    decisions = [agent(family, i).act(o) for i in range(5000)]
    assert all(d.action.kind == 'offer' for d in decisions)
    partners = Counter(d.action.to for d in decisions)
    assert set(partners) == {'L1','L2','L3'}
    assert all(1400 < n < 1950 for n in partners.values())
    amounts = Counter(d.action.my_points for d in decisions)
    if family == 'zero_intelligence':
        assert set(amounts) == set(range(25))
        assert all(140 < n < 270 for n in amounts.values())
        # Independently keyed streams, no fixed recipient/amount association.
        assert len({(d.meta['draws'][0]['seed'], d.meta['draws'][1]['seed']) for d in decisions}) == 5000
        assert all(d.meta['draws'][0]['seed'] != d.meta['draws'][1]['seed'] for d in decisions)
    else:
        assert amounts == {12: 5000}


@pytest.mark.parametrize('family', AGENTS)
def test_replacement_retention_and_round_lapse(family):
    net = get_network('pair')
    a = RuleBasedAgent(family, KeyedDraws(9))
    result = run_episode(net, {'A': a, 'B': ScriptedBot({})}, knowledge='full_map', n_rounds=1,
                         episode_seed=1, turn_order=lambda r,p: ('A','B'))
    own = [offer for offer in result.offers if offer.maker == 'A']
    assert len(own) == (2 if family == 'zero_intelligence' else 1)
    assert [offer.status for offer in own] == (['withdrawn','lapsed'] if family == 'zero_intelligence' else ['lapsed'])
    if family != 'zero_intelligence':
        assert next(t for t in result.turns if t.agent=='A' and t.phase==2).applied == 'pass'
    assert not [e for e in result.events if e['type']=='offer' and e['phase']==3]


@pytest.mark.parametrize('family', ['equal_split', 'adaptive_aspiration'])
def test_no_final_concession_and_passing_preserves_both_offers(family):
    result = run_episode(get_network('pair'), {
        'A': ScriptedBot({(1,1): Action('offer','B',13)}),
        'B': RuleBasedAgent(family, KeyedDraws(99))}, knowledge='full_map', n_rounds=1,
        episode_seed=0, turn_order=lambda r,p: ('A','B'))
    assert result.deals == ()
    assert [o.status for o in result.offers] == ['lapsed','lapsed']
    final = next(t for t in result.turns if t.agent == 'B' and t.phase == 3)
    assert final.requested == Action('pass') and final.meta['threshold'] == 12
    assert all(t.valid for t in result.turns)


@pytest.mark.parametrize('family', ['equal_split', 'adaptive_aspiration'])
def test_phase3_accepts_still_open_offer(family):
    # B has already passed in phase 2 when A sends its first offer.
    orders = {1:('A','B'), 2:('B','A'), 3:('B','A')}
    # Construct the actual final-phase pending state and submit the policy.
    episode = Episode(get_network('pair'), knowledge='full_map', n_rounds=1, episode_seed=0,
                      turn_order=lambda r,p: orders[p])
    while (p := episode.next_turn()) is not None:
        if p.agent == 'B' and p.phase == 3:
            decision = RuleBasedAgent(family, KeyedDraws(0)).act(p.observation)
            assert decision.action == Action('accept','A')
        else:
            decision = Decision(Action('offer','B',10) if p.agent=='A' and p.phase==2 else Action('pass'))
        episode.submit(decision)
    assert episode.result().deals[0].phase == 3


@pytest.mark.parametrize('family', ['equal_split', 'adaptive_aspiration'])
def test_expired_partner_allows_new_proposal(family):
    class PreferC(KeyedDraws):
        def choose(self, r,p,purpose,candidates):
            return ('C' if 'C' in candidates else candidates[0]), {}
    net = get_network('line4')
    result = run_episode(net, {
        'A': ScriptedBot({}), 'B': RuleBasedAgent(family, PreferC(0)),
        'C': ScriptedBot({(1,1): Action('offer','D',12)}),
        'D': ScriptedBot({(1,1): Action('accept','C')})}, knowledge='full_map', n_rounds=1,
        episode_seed=0, turn_order=lambda r,p: ('B','C','D','A'))
    b = [offer for offer in result.offers if offer.maker == 'B']
    assert [(v.recipient, v.status) for v in b] == [('C','recipient_dealt'),('A','lapsed')]
    assert all(t.valid for t in result.turns)


def test_aspiration_exact_strict_no_deal_bounds_repeated_calls_and_reset():
    o = obs()
    learner = agent('adaptive_aspiration')
    history = (past(1), past(2,11), past(3,15))
    o = replace(o, round=4, history=history)
    assert aspiration_from_history(o) == 12
    assert learner.act(o).meta['threshold'] == 12
    assert learner.act(o).meta['threshold'] == 12
    assert learner.act(replace(o, phase=2)).meta['threshold'] == 12
    assert learner.act(obs()).meta['threshold'] == 12  # reuse cannot leak episodes
    down = tuple(past(r) for r in range(1,14))
    assert aspiration_from_history(replace(o, round=14, history=down)) == 0
    # A completed zero trade at zero does not reduce the target or become a nontrade.
    assert aspiration_from_history(replace(o, history=down + (past(14,0),))) == 0
    assert learner.act(replace(o, history=down)).action.my_points == 0
    up = tuple(past(r,24) for r in range(1,14))
    assert aspiration_from_history(replace(o, history=up)) == 24
    assert learner.act(replace(o, history=up)).action.my_points == 24
    with pytest.raises(ValueError, match='below'):
        learner.act(replace(o, history=(past(1,11),)))


def test_rounds_without_calls_are_in_history_exactly_once():
    # C-D trade before B acts; A-B also trade, leaving E automatic for the full
    # first round. E's first second-round call must have aspiration 11.
    net = get_network('line5')
    class Recorder:
        def __init__(self): self.observations=[]
        def act(self,o):
            self.observations.append(o)
            return RuleBasedAgent('adaptive_aspiration',KeyedDraws(4)).act(o)
    e = Recorder()
    result = run_episode(net, {'A': ScriptedBot({(1,1):Action('offer','B',12)}),
        'B': ScriptedBot({(1,1):Action('accept','A')}),
        'C': ScriptedBot({(1,1):Action('offer','D',12)}),
        'D': ScriptedBot({(1,1):Action('accept','C')}), 'E':e},
        knowledge='own_links', n_rounds=2, episode_seed=0,
        turn_order=lambda r,p: ('C','D','A','B','E'))
    assert all(t.auto for t in result.turns if t.round==1 and t.agent=='E')
    assert e.observations[0].round == 2
    assert aspiration_from_history(e.observations[0]) == 11


@pytest.mark.parametrize('family', ['equal_split', 'adaptive_aspiration'])
def test_pair_analytic_fixture(family):
    net = get_network('pair')
    for identity in range(4):
        agents = {n:RuleBasedAgent(family,KeyedDraws(node_seed('technical-test','pair',identity,n))) for n in net.nodes}
        result = run_episode(net, agents, knowledge='full_map', n_rounds=24,
                             episode_seed=derive_seed(12,'technical',identity))
        assert result.points == {'A':(12,)*24, 'B':(12,)*24}
        assert len(result.deals) == 24 and len(result.turn_orders) == 72
        assert all(t.meta['threshold']==12 for t in result.turns if not t.auto)


@pytest.mark.parametrize('family', AGENTS)
def test_key_reproducibility_common_choices_and_ignored_fields(family):
    o = obs()
    changed = replace(o, knowledge='own_links', network_edges=None, total_points=999,
        current=replace(o.current, neighbour_deals=(NeighbourDeal('L1',None),)))
    for identity in range(20):
        a = agent(family, identity)
        first = a.act(o)
        a.act(replace(o, phase=2))
        assert a.act(o) == first == a.act(changed)
        if family != 'zero_intelligence':
            assert first.action == agent('equal_split',identity).act(o).action
            assert first.meta['draws'] == agent('adaptive_aspiration',identity).act(o).meta['draws']
    bases = [node_seed(b,'star3',0,'H') for b in ('main','matched','technical-test')]
    assert len(set(bases))==3
    assert node_seed('main','star3',0,'H') != node_seed('main','star3',0,'L1')
