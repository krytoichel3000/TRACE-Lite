"""Retrospective reconciliation only. Never an input to the past-feature extractor."""
from collections import defaultdict
import math
import numpy as np

def select_groups(f,m):
    """Use existing v5 evidence only. Require a unique payout set for each contribution."""
    opts=defaultdict(set)
    for (kind,ids),cover in m['groups'].items():
        if kind!='settlement': continue
        # The shared node of a collection is unique because there are >=3 payers.
        a=next(iter(ids))
        shared={m['src'][a],m['dst'][a]}
        for j in ids: shared.intersection_update((m['src'][j],m['dst'][j]))
        if len(shared)!=1: continue
        hub=next(iter(shared))
        debit=tuple(sorted(j for j in ids if m['src'][j]==hub))
        incoming=tuple(sorted(set(ids)-set(debit)))
        if not debit or not incoming: continue
        if len({m['src'][j] for j in incoming})<3: continue
        for j in incoming:
            if (f[j]['role']==-1 and f[j]['cover']==cover and
                m['info'][j].get('hub')==hub and len(debit)==f[j]['exits']):
                opts[j].add((incoming,debit))
    groups=defaultdict(list)
    for j,choices in opts.items():
        if len(choices)==1: groups[next(iter(choices))].append(j)
    # IDs and iteration order have no influence on membership or values.
    return [(tuple(sorted(members)),credit,debit) for (credit,debit),members in groups.items()]

def targets(p,groups,mode):
    updated=p.copy()
    for members,ins,outs in groups:
        if mode=='all': use=ins+outs
        else: use=outs
        vals=p[list(use)]
        if mode=='median': central=float(np.median(vals))
        elif mode in ('pay','all'): central=math.fsum(float(v) for v in vals)/len(vals)
        else: raise ValueError(mode)
        updated[list(members)]=central
    return updated
def reconcile(p,groups,mode='pay',share=.5):
    other=targets(p,groups,mode)
    out=p.copy()
    mask=p!=other
    out[mask]=(1-share)*p[mask]+share*other[mask]
    return out
