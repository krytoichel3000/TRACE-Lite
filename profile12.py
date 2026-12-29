"""Causal per-account histories. -1 means unavailable for every categorical field."""
import numpy as np,warnings
WINDOWS=(3600,21600,86400,259200,604800,1209600,2592000,5184000,7776000)
CLOCK=('hour1','hour6','day1','day3','day7','day14','day30','day60','day90')
FIELDS=('device','geo','channel','category','kind','currency','ip','peer')
def keys(x,n):
    return np.asarray(x if x is not None else np.full(n,-1),dtype=np.int64)
def grouped(*cols):
    return np.unique(np.rec.fromarrays(cols),return_inverse=True)[1]
def prior_index(node,t):
    # Integer key order is used only for grouping, never for prediction.
    group=np.unique(node,return_inverse=True)[1].astype('int64')
    stride=max(1,int(np.ptp(t))+2*WINDOWS[-1]+2)
    if len(t)*stride>=2**62:raise ValueError('Слишком широкий диапазон времени.')
    code=group*stride+t-t.min()+WINDOWS[-1]
    ix=np.argsort(code,kind='stable')
    return ix,code,np.searchsorted(code[ix],code)
def prior_count(owner,value,t):
    ok=(owner>=0)&(value>=0)&(t>=0)
    ix,code,start=prior_index(grouped(owner,value),t)
    size=start-np.searchsorted(code[ix],code-WINDOWS[-1])
    return np.where(ok,size,0)
def prefix(owner,t,v):
    p,code,start=prior_index(owner,t)
    out={}
    c=np.r_[0,np.cumsum(v[p],dtype='float64')]
    for name,span in zip(CLOCK,WINDOWS):
        left=np.searchsorted(code[p],code-span)
        out[name]=start-left
        if name in ('hour1','day1','day7','day30','day90'):out['sum_'+name]=np.maximum(0,c[start]-c[left])
    return out,p,code,start
def past(q,p,code,start,limit=24):
    h=start[q,None]-np.arange(1,limit+1)
    ix=p[np.maximum(0,h)]
    dt=code[q,None]-code[ix]
    use=(h>=0)&(dt>0)&(dt<=WINDOWS[-1])
    extra=p[(start[q]-limit-1).clip(min=0)]
    cut=(start[q]>limit)&(code[extra]==code[ix[:,-1]])
    use&=~(cut[:,None]&(code[ix]==code[extra,None]))
    return ix,dt,use
def numeric(v):
    return np.nan_to_num(v,nan=0.,posinf=0.,neginf=0.).astype('f')
def profile(x):
    a=np.asarray(x['a'],float);n=len(a);t=x['t'].astype('int64')
    own=keys(x.get('owner',x.get('s')),n);peer=keys(x.get('peer',x.get('r')),n)
    valid=(t>=0)&(own>=0)
    unit=keys(x.get('currency'),n)
    # Unknown accounts and missing time are excluded from personal histories.
    idn=grouped(np.where(valid,own,-np.arange(n)-2),unit)
    amount_ok=np.isfinite(a)&(a>0)
    money=np.where(amount_ok,a,0.);a=np.where(amount_ok,a,np.nan)
    flags={k:keys(x.get(k),n) for k in FIELDS};flags['peer']=peer
    inbound=numeric(x.get('inbound',np.zeros(n)))
    raw_bal=np.asarray(x.get('balance',np.full(n,np.nan)),float)
    frac=np.where((raw_bal>0)&(inbound==0)&amount_ok,a/np.maximum(raw_bal,.01),np.nan)
    z,p,code,start=prefix(idn,t,money)
    z.update(amount_known=amount_ok,owner_known=own>=0,time_known=t>=0,
         balance_use=frac,balance_known=np.isfinite(frac),inbound=inbound,
         hour=np.where(t>=0,np.cos(2*np.pi*t/86400),0),weekday=np.where(t>=0,(t//86400+3)%7,-1))
    for k,col in flags.items():
        count=prior_count(idn,col,t);known=(col>=0)&valid
        z['known_'+k]=col>=0
        z['new_'+k]=(count==0)&(z['day90']>0)&known
        z['familiar_'+k]=np.where(known,count/(1+z['day90']),0)
    # Peers share a known channel, direction and currency, otherwise broad reference.
    peergrp=grouped(flags['channel'],inbound,unit)
    pp,cc,ss=prior_index(np.where(t>=0,peergrp,-np.arange(n)-2),t)
    material=['median','mad','multiple','deviation','ewma','change','gap','rhythm','oddtime','new_share',
        'turn','peer_dev','peer_depth','peer_median','sequence','out_ratio','balance_shift','absent','spend','context_shift']
    for k in material:z[k]=np.zeros(n,np.float32)
    def med(v):return np.nanmedian(v,axis=1)
    with warnings.catch_warnings():
        warnings.simplefilter('ignore',RuntimeWarning)
        for begin in range(0,n,8192):
            u=np.arange(begin,min(n,begin+8192));ix,dt,use=past(u,p,code,start)
            av=np.where(use,a[ix],np.nan);mu=med(av);mad=med(abs(av-mu[:,None]))
            weight=np.exp(-np.minimum(dt,90*86400)/604800)*use*np.isfinite(av)
            avg=np.nansum(av*weight,axis=1)/weight.sum(1)
            h,g,ok=past(u,pp,cc,ss,32)
            ok&=(own[h]!=own[u,None])|(own[u,None]<0)
            pe=med(np.where(ok,a[h],np.nan))
            gaps=np.where(use[:,1:]&use[:,:-1],np.diff(dt,axis=1),np.nan)
            gap=np.where(use[:,0],dt[:,0],np.nan)
            near=np.where((flags['category'][ix]==flags['category'][u,None])&(flags['category'][u,None]>=0),av,np.nan)
            # How often the last category previously led to the current one.
            c=flags['category'];transition=(c[ix[:,1:]]==c[ix[:,0],None])&use[:,1:]&(gaps>0)&(c[ix[:,1:]]>=0)
            seq=(1+((c[ix[:,:-1]]==c[u,None])&transition).sum(1))/(1+transition.sum(1))
            rec=med(av[:,:4]);baseline=med(av[:,4:])
            val=dict(median=mu,mad=mad,multiple=a[u]/mu,deviation=np.minimum(100,abs(a[u]-mu)/np.maximum(.03*mu,1.4826*mad)),
                ewma=np.log(a[u]/avg),change=abs(np.log(rec/baseline)),gap=gap,rhythm=np.log((1+med(gaps))/(1+gap)),
                oddtime=np.nanmean(np.where(use,1-np.cos(2*np.pi*dt/86400),np.nan),1),
                new_share=np.nanmean(np.where(use,z['new_peer'][ix],np.nan),axis=1),
                turn=abs(inbound[u]-np.nanmean(np.where(use,inbound[ix],np.nan),axis=1)),
                peer_dev=np.log(a[u]/pe),peer_depth=ok.sum(1),peer_median=pe,
                sequence=np.where(c[u]>=0,1-seq,0),out_ratio=np.nanmean(np.where(use,1-inbound[ix],np.nan),1),
                balance_shift=frac[u]-med(np.where(use,frac[ix],np.nan)),absent=(gap>86400*14),
                spend=np.log1p(z['sum_hour1'][u]/mu),context_shift=abs(np.log(a[u]/med(near))))
            for k,v in val.items():z[k][u]=numeric(v)
    # For a transfer file, count prior incoming payments to the sender as well.
    s=keys(x.get('s'),n);r=keys(x.get('r'),n)
    people=np.r_[own,r];time=np.tile(t,2)
    g=grouped(np.where((people>=0)&(time>=0),people,-np.arange(n*2)-2),np.tile(unit,2))
    q,key,sta=prior_index(g,time)
    d=np.r_[np.zeros(n),np.ones(n)]
    cs=np.r_[0,d[q].cumsum()]
    inc=cs[sta[:n]]-cs[np.searchsorted(key[q],key[:n]-86400*30)]
    z['prior_in']=inc;z['ratio_in']=inc/(inc+z['day30']+1)
    z['confidence']=np.where(valid,np.minimum(z['day90']/10,1)*.8+.2*np.minimum(z['peer_depth']/12,1),0)
    z['surge']=np.maximum(0,z['hour1']-(z['day1']-z['hour1'])/23)
    return {k:numeric(v) for k,v in z.items()}
