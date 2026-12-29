"""Capability masks. Never group unknown IDs, never impute cash."""
import numpy as np
from profile12 import profile,numeric
from experts12 import availability,specialist
def structure_only(s,r):
    valid=(s>=0)&(r>=0)
    score=np.zeros(len(s))
    if valid.any():
        u,i=np.unique(s[valid],return_inverse=True);v,j=np.unique(r[valid],return_inverse=True)
        edges=np.unique(np.column_stack((i,j)),axis=0)
        di=np.bincount(edges[:,1]);do=np.bincount(edges[:,0])
        score[valid]=1-1/np.sqrt(1+np.maximum(0,di[j]-1)*np.maximum(0,do[i]-1))
    return score
def reliability(x,z):
    s=x['s']>=0;r=x['r']>=0;t=x['t']>=0;cash=np.isfinite(x['a'])&(x['a']>0)
    weights=availability(z)
    paired=s&r
    usable=((s|r)&t&cash)|paired
    info=np.column_stack((s,r,t,cash,z['known_device'],z['known_geo'],z['balance_known'],z['known_channel'],z['known_category'],z['day90']>0))
    return weights,usable,paired&cash&t,info.mean(1)
def limited(x,z=None,parts=None):
    if z is None:z=profile(x)
    if parts is None:parts=specialist(z)
    weights,usable,full,quality=reliability(x,z)
    denom=sum(weights.values())
    ratio=sum(weights[k]*parts[k] for k in weights)/np.maximum(denom,1e-9)
    structural=structure_only(x['s'],x['r'])
    # First use and no monetary evidence are separate outputs.
    pred=np.where(denom>0,ratio,0)
    cash=np.isfinite(x['a'])&(x['a']>0)
    pred=np.where(~cash,0.,pred)
    ok=(denom>0)&cash&usable
    return dict(score=pred,coverage=ok,structural=structural,full=full,quality=quality,weights=weights)
