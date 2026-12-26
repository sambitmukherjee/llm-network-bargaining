"""Approved post-review policies; no legacy factories or LLM code are imported."""

from dataclasses import dataclass

from .actions import Action, Decision
from .observation import Observation
from .seeds import derive_seed, make_rng

AGENTS = ('equal_split', 'zero_intelligence', 'adaptive_aspiration')
POLICY_VERSION = 'approved-v1'
STUDY_SEED = 20261216
STUDY_ID = 'rule_based_baselines_v1'


def node_seed(block: str, network: str, identity: str | int, node: str) -> int:
    """Resolve an opaque node key; agent and information setting are omitted."""
    if block not in ('main', 'matched', 'technical-test'):
        raise ValueError('Unknown simulation namespace')
    return derive_seed(STUDY_SEED, STUDY_ID, block, 'policy', network, identity, node)


@dataclass(frozen=True)
class KeyedDraws:
    """Stateless purpose-specific latent uniforms; no game state is supplied."""

    base_seed: int

    def choose(self, round_number: int, phase: int, purpose: str, candidates: list):
        if not candidates:
            raise ValueError('Cannot choose from an empty candidate set')
        seed = derive_seed(self.base_seed, round_number, phase, purpose)
        u = float(make_rng(seed).random())
        index = int(u * len(candidates))
        return candidates[index], {'purpose': purpose, 'seed': seed, 'u': u,
                                   'candidates': candidates, 'index': index}


def aspiration_from_history(observation: Observation) -> int:
    """Completed own deals, including zero, determine the round-start target."""
    target = 12
    for past in observation.history:
        if past.deal is None:
            target = max(0, target - 1)
        elif past.deal.my_points > target:
            target = min(24, target + 1)
        elif past.deal.my_points < target:
            raise ValueError('An adaptive deal paid below its round aspiration')
    return target


class RuleBasedAgent:
    """Only the permitted Observation and an opaque keyed draw provider are used."""

    def __init__(self, family: str, draws: KeyedDraws):
        if family not in AGENTS:
            raise ValueError(f'Unknown rule-based family: {family}')
        self.family = family
        self.draws = draws

    def act(self, observation: Observation) -> Decision:
        if observation.pie != 24 or observation.n_phases != 3:
            raise ValueError('Approved policies require pie 24 and three phases')
        target = (None if self.family == 'zero_intelligence' else
                  aspiration_from_history(observation) if self.family == 'adaptive_aspiration' else 12)
        meta = {'policy': self.family, 'version': POLICY_VERSION, 'threshold': target, 'draws': []}
        incoming = list(observation.open_offers_to_me)
        if target is not None:
            incoming = [offer for offer in incoming if offer.recipient_points >= target]
            if incoming:
                best = max(offer.recipient_points for offer in incoming)
                incoming = [offer for offer in incoming if offer.recipient_points == best]
        if incoming:
            maker, draw = self.draws.choose(observation.round, observation.phase, 'incoming',
                                            sorted(offer.maker for offer in incoming))
            meta['draws'].append(draw)
            return Decision(Action('accept', to=maker), meta)
        if (not observation.legal.final_phase and observation.legal.can_offer_to
                and (self.family == 'zero_intelligence' or observation.my_open_offer is None)):
            recipient, draw = self.draws.choose(observation.round, observation.phase, 'recipient',
                                                sorted(observation.legal.can_offer_to))
            meta['draws'].append(draw)
            amount = target
            if self.family == 'zero_intelligence':
                amount, draw = self.draws.choose(observation.round, observation.phase,
                                                 'zero_intelligence_amount', list(range(25)))
                meta['draws'].append(draw)
            return Decision(Action('offer', to=recipient, my_points=amount), meta)
        return Decision(Action('pass'), meta)
