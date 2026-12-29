"""Strictly past history with bounded storage. No future profiles or simultaneous rows."""
import numpy as np
import warnings

def history(node,t,a,lookback,capacity):
    key=np.rec.fromarrays([node,t],names='account,time')
    order=np.lexsort((a,t,node))
    start=np.searchsorted(key[order],key,side='left')
    h=start[:,None]-np.arange(1,capacity+1)
    ids=order[h.clip(min=0)]
    dt=t[:,None]-t[ids]
    valid=(h>=0)&(node[ids]==node[:,None])&(dt>0)&(dt<=lookback)
    # If the history limit splits a timestamp, omit the incomplete batch.
    extra=order[(start-capacity-1).clip(min=0)]
    cut=(start>capacity)&(node[extra]==node)&(t[extra]==t[ids[:,-1]])
    valid&=~(cut[:,None]&(t[ids]==t[extra,None]))
    return ids,dt,valid

def memory(s,r,t,a,c=None,days=30,capacity=32):
    n=len(t);c=np.full(n,-1) if c is None else c
    with warnings.catch_warnings():
        warnings.simplefilter('ignore',RuntimeWarning)
        h,dt,mask=history(s,t,a,days*86400,capacity)
        count=mask.sum(1);past=np.where(mask,a[h],np.nan)
        med=np.nanmedian(past,axis=1)
        mad=np.nanmedian(abs(past-med[:,None]),axis=1)
        weight=mask*np.exp(-np.maximum(0,dt)/(max(1,days/4)*86400))
        ew=np.nansum(past*weight,axis=1)/np.maximum(1e-10,weight.sum(1))
        def shift(ref):return np.where(count>0,np.log((1+a)/(1+ref)),0.)
        known=((r[h]==r[:,None])&mask).sum(1)
        fresh=(known==0)&(count>0)
        loc=(c>=0)&((mask&(c[h]>=0)).any(1))&(~((c[h]==c[:,None])&mask).any(1))
        # Peer profile: up to 128 earlier transfers to the same receiver,
        # excluding previous payments of this sender.
        j,g,b=history(r,t,a,days*86400,capacity)
        peers=b&(s[j]!=s[:,None])
        peer=np.nanmedian(np.where(peers,a[j],np.nan),axis=1)
        vol=np.where(b,a[j],0).sum(1)
        rec=(b&(g<=86400)).sum(1)
        angle=(dt%86400)*2*np.pi/86400
        hour=((1-np.cos(angle))*mask).sum(1)/np.maximum(1,count)
        # Last credits to sender and past withdrawal delays for that account.
        node=np.r_[s,r];when=np.tile(t,2);amount=np.tile(a,2)
        jj,delay,bb=history(node,when,amount,days*86400,capacity)
        cr=bb[:n]&(jj[:n]>=n)
        lag=np.where(cr,delay[:n],10**12).min(1)
        prevlag=np.nanmedian(np.where(mask&(lag[h]<10**12),lag[h],np.nan),axis=1)
        speed=np.where((lag<10**12)&np.isfinite(prevlag),np.log((prevlag+1)/(lag+1)),0.)
        recent=bb[:n]&(delay[:n]<=86400)
        recent_cr=recent&cr
        role=recent_cr.sum(1)/np.maximum(1,recent.sum(1))-(cr&~recent).sum(1)/np.maximum(1,(bb[:n]&~recent).sum(1))
        freq=(mask&(dt<=86400)).sum(1)
        expected=np.where(mask,dt,0).max(1)/np.maximum(1,count)
        # Distinct counterparties observed by the sender within the history.
        sorted_r=np.sort(np.where(mask,r[h],-1),axis=1)
        uniq=(np.diff(sorted_r,axis=1)>0).sum(1)+(sorted_r[:,0]>=0)
        return dict(history=count,typical=np.nan_to_num(med),ratio=shift(med),
          z=np.nan_to_num(np.minimum(100,np.abs(a-med)/np.maximum(1,mad*1.4826+.03*med))),
          mean_gap=shift(np.nanmean(past,axis=1)),decay=shift(ew),new=fresh,old=known,location=loc,
          peer=np.nan_to_num(np.log((a+1)/(peer+1))),hour=hour,recency=freq,
          acceleration=np.where(count>1,np.log((expected+1)/(np.maximum(0,dt[:,0])+1)),0),
          traffic=rec,volume=np.log1p(a/(1+vol)),in_history=b.sum(1),role=role,
          credit=cr.sum(1),cashout=np.where(lag<10**12,np.exp(-lag/3600),0),
          accel=speed,turnover=uniq/np.maximum(1,count),change=(a+1)/(1+np.where(cr,amount[jj[:n]],0).sum(1)))
