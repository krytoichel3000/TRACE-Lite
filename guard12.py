"""Bounded, optional queue for closed merchant statements. No dataset switch."""
import numpy as np
from velocity12 import urgency
def inspect_batch(x,z):
    s=x['s'];r=x['r'];t=x['t']
    valid=(t>=0)&(s>=0)&(r>=0)&(x['a']>0)&np.isfinite(x['a'])
    mostly_terminals=0.;resolution=0.
    if valid.any():
        terminal=~np.isin(r[valid],s[valid])
        mostly_terminals=float(terminal.sum()/len(valid))
        resolution=len(np.unique(t[valid]))/int(valid.sum())
    # Require a majority of terminal-destination payments and meaningful timestamp precision.
    active=mostly_terminals>.5 and resolution>=.1
    multi=np.maximum(z['new_device'],z['new_ip'])+z['new_geo']+z['new_channel']+z['new_peer']
    keep=(z['day90']==0)|(multi>=2)
    u=urgency(x,z)
    return dict(**u,guard=keep,retail=np.full(len(t),active,bool),
                terminal_share=np.full(len(t),mostly_terminals,'f'),resolution=np.full(len(t),resolution,'f'))
def guarded(score,g,k,share=.2):
    ordered=np.argsort(-score,kind='stable')
    chosen=np.zeros(len(score),bool);chosen[ordered[:k]]=True
    eligible=g['eligible']&g['retail']
    allowed=int(share*k)
    if allowed and eligible.any():
        # Keep the entire protected core and at least the first 80% of the initial ranking.
        tail=ordered[k-allowed:k]
        donors=tail[~g['guard'][tail]&~eligible[tail]][::-1]
        above=ordered[:k-allowed]
        free=eligible.copy();free[above]=False
        ids=np.flatnonzero(free)
        group=ids[np.argsort(-g['velocity'][ids],kind='stable')[:allowed]]
        candidates=group[~chosen[group]]
        count=min(len(candidates),len(donors))
        chosen[donors[:count]]=False;chosen[candidates[:count]]=True
    assert chosen.sum()==k and chosen[ordered[:k][g['guard'][ordered[:k]]]].all()
    return chosen,score+2*chosen
