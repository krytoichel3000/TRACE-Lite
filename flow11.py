"""Observed-credit ledger. A link is an attribution, never proof of ownership."""
import math
from collections import defaultdict
import numpy as np

def counts(i,v=None,n=0):
    return np.bincount(i,weights=v,minlength=n).astype(float)

def allocate(s,r,t,a,seconds,mode):
    # One inventory per receiving account. Debits at the same instant
    # share the same mix. Credits at t enter only AFTER all debits at t.
    order=np.lexsort((a,t,s))
    incoming=np.lexsort((a,t,r))
    bynode=defaultdict(list)
    for i in incoming:bynode[r[i]].append(i)
    balance=a.astype(float).copy()
    out=[];start=0;n=len(s)
    for end in np.r_[np.flatnonzero((np.diff(t[order])!=0)|(np.diff(s[order])!=0))+1,n]:
        j=order[start];node=s[j];now=t[j]
        if start==0 or node!=last:lo=hi=0;pool=bynode.get(node,())
        last=node
        while hi<len(pool) and t[pool[hi]]<now:hi+=1
        while lo<hi and (now-t[pool[lo]]>seconds or balance[pool[lo]]<=1e-10):lo+=1
        batch=order[start:end];start=end
        if lo==hi:continue
        # Cap graph size at mass hubs. Skipped inventory remains unattributed.
        choices=[i for i in pool[max(lo,hi-128):hi] if balance[i]>1e-10]
        total=float(a[j]) if len(batch)==1 else math.fsum(a[batch])
        if not choices or len(batch)*len(choices)>8192:continue
        if mode=='proportional':key=lambda i:0
        elif mode=='fifo':key=lambda i:t[i]
        else:key=lambda i:abs(math.log(a[i]/total))+(now-t[i])/min(seconds,86400)
        if mode=='match':choices.sort(key=key)
        need=total;p=0
        while need>1e-10 and p<len(choices):
            q=p+1
            while q<len(choices) and key(choices[q])==key(choices[p]):q+=1
            avail=math.fsum(balance[i] for i in choices[p:q])
            coeff=min(1.,need/avail)
            for i in choices[p:q]:
                used=coeff*balance[i];balance[i]-=used
                for k in batch:out.append((i,k,used*a[k]/total))
            need-=min(need,avail);p=q
    if not out:return np.array([],int),np.array([],int),np.array([],float)
    i,j,b=zip(*out)
    return np.asarray(i),np.asarray(j),np.asarray(b)

def flow(s,r,t,a,days=1,mode='match',depth=6,details=None):
    n=len(a);i,j,b=allocate(s,r,t,a,int(days*86400),mode)
    lag=t[j]-t[i]
    fw=lambda v: counts(i,v,n)
    bw=lambda v: counts(j,v,n)
    assert np.all(lag>0) and np.all(fw(b)<=a*1.0000001) and np.all(bw(b)<=a*1.0000001)
    forward=fw(b)/a;back=bw(b)/a
    wait=fw(lag*b)/np.maximum(1e-12,fw(b))
    age=bw(lag*b)/np.maximum(1e-12,bw(b))
    share=b/np.maximum(a[i],a[j])
    conf=share*np.exp(-lag/86400)
    fast=np.exp(-lag/3600)
    # Kish effective counts and reverse edges. Independent = distinct account IDs.
    def branches(origin,other,money):
        key=origin.astype(np.int64)*(int(other.max(initial=0))+1)+other
        _,p,u=np.unique(key,return_index=True,return_inverse=True)
        w=counts(u,money)
        src=origin[p]
        return counts(src,None,n),counts(src,w*w,n)/np.maximum(1e-10,counts(src,w,n)**2)
    fan,con=branches(i,r[j],b)
    many,conc=branches(j,s[i],b)
    feat=dict(exit=forward,funded=back,hold=np.log1p(wait),age=np.log1p(age),
        velocity=fw(b*fast)/a,rapid=bw(b*fast)/a,split=fan,mix=many,
        in_hhi=conc,out_hhi=con,preserve=fw(b*share)/a,similar=bw(b*share)/a,
        backflow=fw(b*(s[i]==r[j]))/a,refund=bw(b*(s[i]==r[j]))/a,
        confidence=np.maximum(fw(conf*b),bw(conf*b))/a)
    prev=forward;before=back
    for d in range(2,depth+1):
        prev=fw(b*prev[j])/a;before=bw(b*before[i])/a
        feat['next'+str(d)]=prev;feat['prev'+str(d)]=before
    # Split and convergence at a shared second-hop destination.
    # Each credited transaction carries a distinct set of next beneficiaries.
    paths=defaultdict(dict);repeat=defaultdict(int)
    for u,v in zip(i,j):
        paths[u][r[v]]=v;repeat[(s[u],r[u],r[v])]+=1
    join=np.zeros(n);rep=np.zeros(n);cycle=np.zeros(n)
    reached=defaultdict(dict)
    for u,v in zip(i,j):
        rep[u]=max(rep[u],repeat[s[u],r[u],r[v]]-1)
        if s[u] in paths.get(v,{}):cycle[u]=1.
        if fan[u]<2:continue
        for node in paths.get(v,{}):
            prior=reached[u].get(node)
            if prior is not None and prior!=r[v]:join[u]=1.;break
            reached[u][node]=r[v]
    feat.update(rejoin=join,repeat=rep,cycle=cycle)
    if details is not None:details.update(i=i,j=j,b=b,lag=lag,edge_confidence=conf,wait=wait)
    return feat
