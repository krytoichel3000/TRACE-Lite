"""Frozen admission policy. No target, identifiers, scenario, or future period inputs."""
import numpy as np
from scipy.stats import rankdata
def desc(a):return np.argsort(-np.array(a,dtype=float),kind='stable')
def rank(v):return np.argsort(desc(v))+1
def guard9(base,extra,k,covered):
    b=desc(base)
    if covered is None or extra is None or not k:return b
    # Replicate prior consensus and protect observed active memberships.
    r=np.array([rank(base),rank(extra)])
    common=r.max(0)<=k;candidate=r.min(0)<=2*k
    score=-np.log1p(rankdata(-np.array([base,extra]),axis=1)/k).mean(0)
    q=desc(score)
    q=np.r_[q[common[q]],q[(candidate&~common)[q]],q[(~candidate)[q]]]
    required=covered&(r[0]<=k)
    keep=np.zeros(len(q),bool);keep[np.r_[q[required[q]],q[~required[q]]][:k]]=True
    return np.r_[b[keep[b]],b[~keep[b]]]
def decide(base,extra,k,covered,flow,active=True):
    b=np.asarray(base,float)
    if b.ndim!=1 or np.any((b<0)|(b>1)) or not np.isfinite(b).all() or not 0<=k<=len(b):raise ValueError('Invalid base score or K')
    if not active or extra is None or not k or len(b)==0:return desc(b)
    x=np.asarray(extra,float)
    if x.shape!=b.shape or not np.isfinite(x).all() or np.any((x<0)|(x>1)):return desc(b)
    original=guard9(b,x,k,covered)
    if flow is None or np.shape(flow)!=(len(b),10) or not np.isfinite(flow).all() or k<5:return original
    # Evidence of a many-to-one or one-to-many movement at the time the window closes.
    incoming=(flow[:,1]>=.8)&(flow[:,2]>=2)&(flow[:,4]<.1)
    outgoing=(flow[:,5]>=.8)&(flow[:,6]>=2)&(flow[:,8]<.1)
    active_mask=np.zeros(len(b),bool);active_mask[original[:k]]=True
    immutable=(rank(x)<=k)|(rank(b)<=round(.85*k))|(flow[:,1]>=.25)|(flow[:,5]>=.25)
    if covered is not None:immutable|=covered
    eligible=(~active_mask)&(rank(x)<=k)&(rank(b)<=2*k)&(incoming|outgoing)
    drop=original[:k][~immutable[original[:k]]][::-1]
    offer=desc(x);offer=offer[eligible[offer]]
    for a,d in zip(offer[:max(1,round(.02*k))],drop):
        if x[a]-x[d]>=.2:active_mask[a]=True;active_mask[d]=False
    return np.r_[desc(b)[active_mask[desc(b)]],desc(b)[~active_mask[desc(b)]]]
def points(base,order,k):
    score=np.minimum(69,np.rint(np.array(base)*100)).astype(int)
    q=order[:k];score[q]=np.maximum(70,np.rint(np.array(base)[q]*100).astype(int))
    return score
