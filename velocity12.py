"""Velocity as supporting evidence, valid in past-only profiles.
Queue assignment always uses a closed batch. No raw identifiers, labels or source names.
"""
import numpy as np
def urgency(x,z):
    t=x['t'];cash=(x['a']>0)&np.isfinite(x['a'])
    gap=z['gap'].astype(float);depth=z['day90']
    support=(t>=0)&(gap>0)&(depth>0)&(z['owner_known']>0)&cash
    # Smooth the reference frequency with a weak prior of one payment per day.
    origin=np.min(t[t>=0],initial=2**62-1) if t.dtype.itemsize==8 else np.min(t[t>=0],initial=2**31-1)
    exposure=np.clip(t.astype(float)-origin,0,30*86400)
    hazard=(z['day30']+1)/(exposure+86400)
    truncated=np.maximum(1e-9,-np.expm1(-hazard*(gap+1)))
    surprise=-np.log10(truncated)
    # A rapid return with young counterparty, changed access or atypical amount.
    identity=np.maximum(z['new_device'],z['new_ip'])+z['new_geo']
    altered=(np.abs(z['ewma'])>1.1)|(z['deviation']>=4)
    repeat=np.minimum(np.maximum(z['hour1']-1,0)/3,1)
    corroboration=(identity>0)|(z['new_peer']>0)|altered|(repeat>0)|(z['new_channel']>0)
    strength=surprise+.35*(identity>0)+.25*altered+.55*repeat+.25*z['new_peer']
    eligible=support&corroboration&(gap<=3600)&(surprise>=1.5)
    return dict(velocity=np.where(support,strength,0),eligible=eligible,
        surprise=np.where(support,surprise,0),velocity_available=support)
def reserve_priority(score,urgent,eligible,k,share=.20):
    # Keep original order except for a bounded number of high-urgency exceptions.
    base=np.argsort(-score,kind='stable')
    allowed=int(k*share);chosen=np.zeros(len(base),bool)
    chosen[base[:k-allowed]]=True
    ids=np.flatnonzero(eligible&~chosen)
    if len(ids)>0 and allowed>0:
        pos=ids[np.argsort(-urgent[ids],kind='stable')[:allowed]]
        chosen[pos]=True
    chosen[base[~chosen[base]][:k-int(chosen.sum())]]=True
    assert chosen.sum()==k
    # Scores keep their original order on either side of this one decision boundary.
    return chosen,score+2*chosen
