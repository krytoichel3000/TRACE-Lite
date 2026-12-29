"""Additional research seats. This module never accepts a label."""
import numpy as np
def groups(w):
    return np.split(np.arange(len(w)),np.flatnonzero(np.diff(w))+1)
def review(x,base,p,span=10,limit=.006,rule='stack',carry=False,reserve=False):
    old=base['ten'];take=old.copy();w=x['w'];j=x['anchor']
    lock=old&~x['dual'];lock[j[lock]]=True
    # Preserve history and approved anchors, even when a new expert disagrees.
    lock|=old&(x['citygap']<=2400)
    possible=x['eligible']&~old&old[j]
    caution=np.maximum.reduce([base['donor'],p['stack'],p['BFNM']])
    donor=old&~lock&(caution<limit)
    val=np.sqrt(p['stack']*p['adaptive']) if rule=='agree' else p[rule].copy()
    if reserve:val=p['novel']
    available=possible&(val>.1);left=[];slots=np.zeros(len(w),int);rank=np.zeros(len(w),int)
    for ix in groups((w-w.min())//span):
        offers=ix[available[ix]]
        offers=offers[np.argsort(-val[offers],kind='stable')]
        rank[offers]=np.arange(1,len(offers)+1)
        give=left+list(ix[donor[ix]]);give.sort(key=lambda i:-caution[i]);left=[]
        slots[ix]=len(give);held=set()
        for i in offers:
            if not take[j[i]]:continue
            held.add(j[i])
            while give and give[-1] in held:give.pop()
            if not give:break
            take[give.pop()]=False;take[i]=True
        if carry:left=[i for i in give if i not in held]
    assert take.sum()==old.sum()
    if not carry:
        assert all(take[i].sum()==old[i].sum() for i in groups((w-w.min())//span))
    return take,slots,rank,caution,val
