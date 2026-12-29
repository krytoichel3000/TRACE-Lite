"""Review queue adapters. Label-free at inference. Research inputs are explicit."""
import numpy as np
def windows(w):
    return np.split(np.arange(len(w)),np.flatnonzero(np.diff(w))+1)
def protect(x,p,limit=.003,entry=.20,span=1,style='trust'):
    old=x['selected'];w=x['w'];j=x['anchor']
    locked=old&~x['dual'];locked[j[locked]]=True
    # Never drop an anchor for a new review. Unsupported populations abstain.
    candidate=x['eligible']&~old&old[j]
    valid=np.zeros(len(p),bool)
    for ix in windows(w):
        # Applicability envelope of kit: a small dense closed graph
        if len(ix)<=3000 and 2*len(ix)/len(np.unique(np.r_[x['s'][ix],x['r'][ix]]))>=3:
            valid[ix]=True
    donor=old&~locked&valid&np.isfinite(p)
    quality=np.clip(x['cost'],0,1)
    risk=p.copy();value=p.copy()
    if style=='trust':
        risk=p*(1+quality+np.clip(x['safety'],0,1))
        value=(2*p+np.clip(x['benefit'],0,1)+np.clip(x['trust'],0,1))/4
    if style=='consensus':
        risk=p+quality*.02
        value=np.sqrt(np.maximum(0,p*x['benefit']))
    out=old.copy();slots=np.zeros(len(p),int);order=slots.copy()
    for ix in windows((w-w.min())//span):
        pool=ix[donor[ix]&(risk[ix]<limit)]
        offers=ix[candidate[ix]&valid[ix]&(value[ix]>=entry)]
        give=pool[np.argsort(-risk[pool],kind='stable')].tolist()
        bids=offers[np.argsort(-value[offers],kind='stable')]
        order[bids]=1+np.arange(len(bids));slots[ix]=len(give)
        protected=set()
        for i in bids:
            if not out[j[i]]:continue
            protected.add(j[i])
            while give and give[-1] in protected:give.pop()
            if not give:break
            out[give.pop()]=False;out[i]=True
        assert out[ix].sum()==old[ix].sum()
    return out,slots,order,value,risk
