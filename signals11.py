"""Portable scoring interface for closed windows."""
from pathlib import Path
import numpy as np
import lightgbm as gb
from flow11 import flow
HERE=Path(__file__).resolve().parent
MODELS={}
def local(x):
    s,r,t,a=(x[k] for k in 'srta')
    u,inv=np.unique(np.r_[s,r],return_inverse=True)
    return inv[:len(a)],inv[len(a):],t.astype(np.int64),a.astype(float)
def basic(s,r,t,a):
    med=np.median(a);hr=(t%86400)/86400
    return dict(relative=np.log1p(a/med),round100=(a%100==0)*1.,minute=np.cos(2*np.pi*hr),phase=np.sin(2*np.pi*hr))
def components(x,what='BFNM',opt=None,details=None):
    s,r,t,a=local(x);opt=opt or {}
    z={}
    if 'B' in what:z['B']=basic(s,r,t,a)
    if 'F' in what:z['F']=flow(s,r,t,a,details=details,**opt.get('F',{}))
    if 'N' in what:
        from network11 import network
        z['N']=network(s,r,t,a,**opt.get('N',{}))
    if 'M' in what:
        from memory11 import memory
        z['M']=memory(s,r,t,a,x.get('c'),**opt.get('M',{}))
    return z
def table(z):
    return np.nan_to_num(np.column_stack(list(z.values())).astype('f'),posinf=1e6,neginf=-1e6)
def infer(name,X,contrib=False):
    if name not in MODELS:MODELS[name]=gb.Booster(model_str=(HERE/'models'/(name+'.txt')).read_text('utf8'))
    return MODELS[name].predict(X,num_threads=1,pred_contrib=contrib)
