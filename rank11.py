from legacy11 import legacy
from fusion11 import components,predict
import numpy as np
from datetime import datetime
def encode(rows):
    lookup={};cities={}
    def key(v):return lookup.setdefault(v,len(lookup))
    t=np.array([int((datetime.fromisoformat(r['timestamp'])-datetime(1970,1,1)).total_seconds()) for r in rows])
    return dict(t=t,a=np.array([float(r['amount']) for r in rows]),
      s=np.array([key(r['sender_account']) for r in rows]),r=np.array([key(r['receiver_account']) for r in rows]),
      c=np.array([cities.setdefault(r['city'].casefold(),len(cities)) if r['city'] else -1 for r in rows]))
def refine(old,p,weight=.25):
    # Monotone within the evidence component, bounded inside prior risk strata.
    low=np.select([old>=70,old>=40],[70.,40.],0.)
    high=np.select([old>=70,old>=40],[100.,69.],39.)
    return (1-weight)*old+weight*(low+(high-low)*p)
def score(raw):
    obj,old=legacy(raw)
    x=encode(obj['rows']);details={}
    feats=components(x,details=details)
    parts=predict(feats)
    p=.5*(parts['trust']+parts['BFNM'])
    if len(old)<3:p=old/100
    parts['combined']=p
    return obj,old,feats,details,parts,refine(old,p)
