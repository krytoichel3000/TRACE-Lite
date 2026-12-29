"""Observation-driven experts. No source switch or raw identity values."""
from experts12 import *
from incomplete12 import limited
from fusion11 import components,predict,table
import json
HERE=Path(__file__).resolve().parent
EKEY=['B','F','N','M','BFNM','behavior','identity','context']
def observed(z):
    f,n,m=(z[k] for k in 'FNM')
    return np.column_stack([f['exit'],f['funded'],n['donors'],n['payees'],n['sync'],n['target_out'],
        n['origin_in'],n['repeat_group'],n['common'],m['history']]).astype('f')
def gate_features(P,O):
    return np.column_stack((P,np.log1p(O),np.std(P[:,:5],axis=1),P[:,2]-P[:,4],
       P[:,2]*np.minimum(O[:,4]/3,1))).astype('f')
def sigmoid(s):
    return 1/(1+np.exp(-np.clip(s,-35,35)))
def machine(P,O,qual,config=None):
    cfg=config or json.loads((HERE/'gate12.json').read_bytes())
    X=gate_features(P,O)
    h=np.tanh(X@np.array(cfg['u'])+cfg['b'])
    gate=sigmoid((h@np.array(cfg['v'])+cfg['c']).ravel())
    stack=infer('stack12',X)
    calibrated=sigmoid(cfg['slope']*np.log((stack+1e-8)/(1-stack+1e-8))+cfg['offset'])
    ood=np.mean((X<cfg['low'])|(X>cfg['high']),axis=1)
    # A largely two-sided merchant file has little transport evidence.
    local=np.maximum(O[:,0],O[:,1])
    trade=(O[:,5]==0)&(O[:,6]==0)
    closed=(O[:,5]+O[:,6]>0)
    no_graph=(O[:,2]==0)&(O[:,3]==0)
    group=(O[:,2]>=2)&(O[:,2]<=5)&(O[:,4]>=2)
    alpha=np.minimum(1,local+.2*closed)
    support=np.column_stack([np.ones(len(P)),alpha,np.minimum(1,(O[:,2]+O[:,3])/5),np.minimum(1,O[:,9]/5),
                             np.ones(len(P)),qual])
    dynamic=(support*P).sum(1)/np.maximum(support.sum(1),1)
    market=(qual*P[:,5:]).sum(1)/np.maximum(qual.sum(1),1e-9)
    # Trained neural gate learns when N beats the multi-expert student.
    neural=gate*P[:,2]+(1-gate)*stack
    defended=np.where(group,np.maximum(neural,P[:,2]),neural)
    available=(qual.sum(1)>0)
    thin=(trade|no_graph)&available
    final=np.where(thin,market,defended)
    conflict=np.max(P[:,:5],axis=1)-np.min(P[:,:5],axis=1)
    evidence=np.where(thin,np.mean(qual,axis=1),np.mean(support[:,:5],axis=1))
    certainty=np.clip(evidence*(1-ood)*(1-.5*conflict),0,1)
    return dict(dynamic=dynamic,stack=stack,calibrated=calibrated,neural=neural,
        adaptive=final,protect=defended,market=market,weight=gate,ood=ood,confidence=certainty,
        conflict=conflict,group=group,thin=thin)
def decide12(x,profile_data=None,legacy=None):
    z=profile_data if profile_data is not None else profile(x)
    part=specialist(z)
    inc=limited(x,z,part);n=len(x['a'])
    complete=inc['full'];out={k:np.zeros(n) for k in EKEY[:5]+['trust','v11']}
    O=np.zeros((n,10),dtype='f')
    if legacy is not None:
        before=legacy;complete=np.ones(n,bool)
    elif complete.any():
        subset={k:a[complete] for k,a in x.items()}
        if 'geo' in subset:subset['c']=subset['geo']
        before=components(subset)
    if complete.any():
        a=predict(before)
        for k in EKEY[:5]+['trust']:out[k][complete]=a[k]
        O[complete]=observed(before);out['v11'][complete]=(a['trust']+a['BFNM'])/2
    out.update(part)
    quality=np.column_stack([inc['weights'][k] for k in EKEY[5:]])
    P=np.column_stack([out[k] for k in EKEY])
    meta=machine(P,O,quality);out.update(meta)
    out['adaptive']=np.where(complete,out['adaptive'],inc['score'])
    out['supported']=inc['coverage']|complete
    out['quality']=inc['quality']
    out['full']=inc['full']
    out['structural']=inc['structural']
    out['confidence']=np.where(out['supported'],out['confidence'],0.)
    return out
