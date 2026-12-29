"""Retrospective transfer experiment. Personal profiles use t' < t only.
Neither dataset name, node IDs, label history nor absolute currency enter the learner.
"""
from pathlib import Path
import json
import numpy as np
from scipy.stats import rankdata
from profile12 import profile,grouped
from signals11 import infer
HERE=Path(__file__).resolve().parent
PARTS=('size','relative','pulse','collective','general')
def mid(a,mask=None):
    # Mid-distribution function makes equal observations interchangeable.
    a=np.asarray(a)
    if mask is None:mask=np.isfinite(a)
    n=np.count_nonzero(mask);o=np.full(len(mask),.5,'f')
    if n>1:o[mask]=(rankdata(a[mask],method='average')-.5)/n
    return o
def grouped_value(a,grp,ok):
    valid=ok&(grp>=0)
    ans=np.full(len(a),.5,'f');c=np.zeros(len(a),'f')
    if valid.any():
        pos=np.flatnonzero(valid)
        u,i,counts=np.unique(grp[pos],return_inverse=True,return_counts=True)
        cnt=counts[i];start=np.cumsum(counts)-counts
        # Numeric stacks avoid unstable order on repeated amounts.
        ix=np.lexsort((a[pos],i))
        first=np.r_[True,(np.diff(i[ix])!=0)|(np.diff(a[pos[ix]])!=0)]
        ind=np.flatnonzero(first)
        rr=np.repeat((ind+np.r_[ind[1:],len(pos)])*.5,np.diff(np.r_[ind,len(pos)]))
        r=(rr-start[i[ix]])/cnt[ix]
        ans[pos[ix]]=.5+(r-.5)*cnt[ix]/(cnt[ix]+8)
        c[pos]=cnt
    return ans,c
def features(x,z=None):
    if z is None:z=profile(x)
    s,r,t,a=(x[k] for k in 'srta')
    n=len(a);cash=np.isfinite(a)&(a>0)
    ok=cash&(s>=0)&(r>=0)&(t>=0)
    valid=cash&(t>=0)&((s>=0)|(r>=0))
    pers=(z['owner_known']>0)&(z['time_known']>0)&cash
    hist=pers&(z['median']>0)
    rel=mid(z['ewma'],hist)
    dev=mid(z['deviation'],hist)
    size=mid(a,valid)
    cat=x.get('category',np.full(n,-1))
    rc,nr=grouped_value(a,r,ok)
    cv,nc=grouped_value(a,cat,valid)
    act=(z['hour1']>=2)|(z['rhythm']>2)
    actions=np.column_stack([np.maximum(z['new_ip'],z['new_device']),
        z['new_geo'],np.maximum(z['new_channel'],z['new_category']),z['new_peer'],
        (z['oddtime']>1.45)|(z['absent']>0),act])
    nov=actions.sum(1)
    confidence=np.sqrt(np.minimum(z['day90']/10,1))*pers
    size_vs_peer=mid(z['peer_dev'],pers&(z['peer_median']>0))
    relscore=(rel+dev+size_vs_peer+rc+cv)/5
    momentum=(mid(z['surge'],hist)+mid(z['rhythm'],hist)+mid(z['oddtime'],hist))/3
    pulse=.5+confidence*(mid(nov,hist)*.55+momentum*.45-.5)
    # Account-level topology, conditional on observing BOTH ends.
    geo=np.zeros((n,10),'f')
    if ok.any():
        pos=np.flatnonzero(ok);u,inv=np.unique(np.r_[s[pos],r[pos]],return_inverse=True)
        l,h=np.split(inv,2);nu=len(u)
        cin=np.bincount(h,minlength=nu);cout=np.bincount(l,minlength=nu)
        amounts=a[pos]
        incoming=np.bincount(h,weights=amounts,minlength=nu)
        outgoing=np.bincount(l,weights=amounts,minlength=nu)
        edges,back,counts=np.unique(np.column_stack((l,h)),axis=0,return_inverse=True,return_counts=True)
        pre=np.bincount(edges[:,1],minlength=nu)
        post=np.bincount(edges[:,0],minlength=nu)
        # Relative mass, fan-in spread, commonality of terminal nodes.
        through=lambda i:np.minimum(incoming[i],outgoing[i])/np.maximum(np.maximum(incoming[i],outgoing[i]),1e-12)
        lo=np.full(nu,np.inf);hi=np.full(nu,-np.inf)
        np.minimum.at(lo,h,t[pos]);np.maximum.at(hi,h,t[pos])
        geo[ok]=np.column_stack([np.log1p(pre[h]),np.log1p(post[l]),pre[h]/cin[h],post[l]/cout[l],
             through(l),through(h),amounts/incoming[h],amounts/outgoing[l],
             np.log1p(counts[back]),np.log1p((hi[h]-lo[h])/cin[h])])
    collective=(mid(geo[:,0],ok)+mid(geo[:,2],ok)+mid(geo[:,4],ok)+mid(geo[:,5],ok)+mid(-geo[:,9],ok))/5
    # Missing observations are excluded from the relevant rank, with no synthetic edges.
    sig=np.column_stack((size,rel,dev,rc,cv,size_vs_peer,relscore,pulse,confidence,nov,
         np.log1p(z['day1']),np.log1p(z['hour1']),z['new_geo'],z['new_channel'],
         z['new_peer'],z['oddtime'],np.clip(z['rhythm'],-8,8),z['new_share'],
         z['ratio_in'],z['familiar_peer'],z['familiar_category'],z['surge'],z['spend'],
         np.log1p(nr),np.log1p(nc),geo)).astype('f')
    parts=dict(size=size,relative=relscore,pulse=pulse,collective=collective)
    return sig,parts,valid,ok
def blend(parts,valid,ok,cfg,details=False):
    # Renormalize only across varying experts that have evidence.
    n=len(ok);votes=[];active=[]
    for k in PARTS:
        v=ok if k=='collective' else valid
        u=parts[k][v]
        active.append(v&(len(u)>1 and np.ptp(u)>1.e-8))
        votes.append(mid(parts[k],v))
    weight=np.column_stack(active)*np.array(cfg['weights'])
    weights=weight/np.maximum(1.e-12,weight.sum(1,keepdims=True))
    values=np.column_stack(votes)
    contributions=weights*values
    out=contributions.sum(1)
    if not details:return out
    return dict(consensus=out,votes=values,weights=weights,contributions=contributions,
        available=weight.sum(1)>0,agreement=1-np.sqrt(((values-out[:,None])**2*weights).sum(1))*2)
def consensus(x,z=None,cfg=None):
    f,p,valid,ok=features(x,z)
    p['general']=infer('universal12',f)
    if cfg is None:cfg=json.loads((HERE/'consensus12.json').read_bytes())
    out=blend(p,valid,ok,cfg,True)
    return out|p
