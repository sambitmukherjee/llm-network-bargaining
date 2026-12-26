"""Recompute matching-game definitions, benchmark allocations and worked examples."""

from collections import defaultdict
from fractions import Fraction
from itertools import combinations, permutations, product
import json
from math import factorial

import networkx as nx

from ..analysis.predictions import class_predictions
from ..networks import get_network
from ..structure import max_deals
from .core import load
from .data import NETWORKS


def run(ctx):
    output=ctx.folder('theory')
    allocations=[];games=[]
    for identifier in NETWORKS:
        network=get_network(identifier);nodes=list(network.nodes);edges=list(network.edges)
        def worth(coalition):
            return 24*len(nx.max_weight_matching(network.graph().subgraph(coalition),maxcardinality=True))
        def link_worth(links):
            graph=nx.Graph();graph.add_nodes_from(nodes);graph.add_edges_from(links)
            return 24*len(nx.max_weight_matching(graph,maxcardinality=True))
        credits=dict.fromkeys(nodes,Fraction(0))
        for order in permutations(nodes):
            present=set()
            for node in order:
                increment=worth(present|{node})-worth(present)
                credits[node]+=Fraction(increment,factorial(len(nodes)));present.add(node)
        links=dict.fromkeys(edges,Fraction(0))
        for order in permutations(edges):
            present=set()
            for edge in order:
                increment=link_worth(present|{edge})-link_worth(present)
                links[edge]+=Fraction(increment,factorial(len(edges)));present.add(edge)
        positions={node:sum((value/2 for edge,value in links.items() if node in edge),Fraction()) for node in nodes}
        matchings=[m for m in combinations(edges,max_deals(network)) if len({v for e in m for v in e})==2*len(m)]
        equal={node:Fraction(12*sum(any(node in e for e in m) for m in matchings),len(matchings)) for node in nodes}
        prediction=class_predictions(identifier)
        for row in prediction.itertuples():
            members=row.node_class.split('|')
            exact={'myerson':sum((credits[n] for n in members),Fraction())/len(members),
                   'position_value':sum((positions[n] for n in members),Fraction())/len(members),
                   'equal_split':sum((equal[n] for n in members),Fraction())/len(members)}
            for benchmark,value in exact.items():
                assert abs(float(value)-getattr(row,benchmark))<1e-10
            allocations.append({'network_id':identifier,'node_class':row.node_class,'members':members,
                                **{k:float(v) for k,v in exact.items()},
                                'balanced':None if row.balanced!=row.balanced else float(row.balanced),
                                'exact':{k:str(v) for k,v in exact.items()}})
        games.append({'network_id':identifier,'nodes':nodes,'edges':edges,'maximum_deals':max_deals(network),
                      'maximum_matchings':matchings,'full_worth':worth(nodes),
                      'coalitions':[{'members':list(s),'worth':worth(s)} for k in range(len(nodes)+1) for s in combinations(nodes,k)]})
    ctx.save(output/'allocations.json',allocations);ctx.save(output/'games.json',games)
    premises=load(ctx.root/'configs/paper/teaching_examples.json')
    payments=defaultdict(list);deal_values=defaultdict(list)
    for maker,recipient,a,b in premises['four_round_example']:
        for node in ['A','B','C']:payments[node].append(a if node==maker else b if node==recipient else 0)
        deal_values[maker].append(a);deal_values[recipient].append(b)
    worked={n:{'earnings':sum(p)/len(p),'participation':len(deal_values[n])/len(p),
               'conditional_share':sum(deal_values[n])/(24*len(deal_values[n])) if deal_values[n] else None}
            for n,p in payments.items()}
    end=(worked['A']['earnings']+worked['C']['earnings'])/2
    pooled=24*((worked['A']['participation']+worked['C']['participation'])/2)*((worked['A']['conditional_share']+worked['C']['conditional_share'])/2)
    bootstrap=[{'indices':list(indices),'end_mean':sum(premises['bootstrap_episode_end_class'][i] for i in indices)/3,
                'centre_mean':sum(premises['bootstrap_episode_centre'][i] for i in indices)/3} for indices in product(range(3),repeat=3)]
    link_orders=[]
    for order in permutations([('A','B'),('B','C')]):
        present=[];values={}
        for edge in order:
            before=24*len(nx.max_weight_matching(nx.Graph(present),maxcardinality=True)) if present else 0
            present.append(edge);after=24*len(nx.max_weight_matching(nx.Graph(present),maxcardinality=True))
            values['-'.join(edge)]=after-before
        link_orders.append({'order':['-'.join(e) for e in order],'contributions':values})
    ctx.save(output/'worked_examples.json',{'four_round':worked,'end_class_earnings':end,'product_of_separate_class_means':pooled,
        'bootstrap_example_draws':bootstrap,'link_order_contributions':link_orders,
        'outside_option_allocation':premises['outside_option_allocation']})
