"""Closed-window graph. No account IDs as numerical predictors."""
import numpy as np
from scipy.sparse import csr_matrix
from flow11 import counts

def adjacency(s,r,w,m):
    return csr_matrix((w,(s,r)),shape=(m,m))

def network(s,r,t,a):
    m=max(s.max(),r.max())+1
    one=np.ones(len(s));E=adjacency(s,r,one,m);G=E.copy();G.data[:]=1.
    I=G.T.tocsr();di=I@np.ones(m);do=G@np.ones(m)
    incoming=counts(r,a,m);out=counts(s,a,m)
    q=adjacency(s,r,a,m)
    def frac(v,w):return v/np.maximum(w,1.)
    def event(Z):return np.asarray(Z[s,r]).ravel()
    def peak(Z):return Z.max(axis=1).toarray().ravel()
    def shared(Z,d,col):
        # Bound projected edges at hubs.
        keep=col<=80
        small=Z[:,keep]
        H=(small@small.T).tocsr();H.setdiag(0);H.eliminate_zeros()
        i,j=H.nonzero()
        similarity=H.copy();similarity.data/=np.maximum(1,d[i]+d[j]-H.data)
        return peak(similarity),peak(H),np.diff(H.indptr)
    j1,c1,ind1=shared(G,do,di);j2,c2,ind2=shared(I,di,do)
    pr=np.ones(m)
    for _ in range(12):pr=.15+.85*(I@frac(pr,do)+pr[do==0].sum()/m)
    hhi_in=frac(q.power(2).T@np.ones(m),incoming**2)
    hhi_out=frac(q.power(2)@np.ones(m),out**2)
    # Synchrony and repetition amongst distinct senders to each destination.
    def burst(node,party):
        p=np.lexsort((party,t,node));time=t[p];idx=node[p]
        blocked=np.r_[True,(idx[1:]!=idx[:-1])|(np.diff(time)>1800)]
        gid=blocked.cumsum();num=np.unique(gid.astype('int64')*m+party[p])//m
        y=np.empty(len(t));y[p]=counts(num)[gid];return y
    crowd=burst(r,s);batch=burst(s,r)
    # Two-step paths, including alternative intermediaries and cycles.
    mid=(di*do<4096)
    two=G[:,mid]@G[mid,:]
    rev=np.asarray(two[r,s]).ravel()
    # Local propagation requires evidence at the event itself.
    bal=np.minimum(incoming,out)/np.maximum(incoming+out,1)*2
    own=(np.minimum(a/np.maximum(incoming[r],1),a/np.maximum(out[s],1))+
        (crowd>2)+(batch>2))/3
    vote=(G@bal+I@bal)/np.maximum(do+di,1)
    half=np.median(t);early=t<half
    def role(k):
        i=counts(r[k],None,m);o=counts(s[k],None,m)
        return (o-i)/np.maximum(1,i+o)
    delta=role(~early)-role(early)
    return dict(donors=di[r],payees=do[s],origin_in=di[s],target_out=do[r],
        independent=frac((I@(do==1).astype(float))[r],di[r]),
        frequency=event(E),reverse=np.asarray(G[r,s]).ravel(),triangle=rev,intermediaries=event(two),
        paths=peak(two)[s],overlap_s=j1[s],overlap_r=j2[r],cohort=c1[s],common=c2[r],
        related_s=ind1[s],related_r=ind2[r],sync=crowd,batch=batch,
        bridge=bal[r],gateway=bal[s],collection=hhi_in[r],dispersion=hhi_out[s],
        influence=pr[r],authority=pr[s],propagate=own*(vote[s]+vote[r])/2,
        role_s=delta[s],role_r=delta[r],part=a/incoming[r],share=a/out[s],
        repeat_group=frac(counts(r,None,m)[r],di[r]),
        alternate=frac((I@np.maximum(do-1,0))[r],di[r]),transit=frac((G@bal)[s],do[s]))
