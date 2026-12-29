from signals11 import *
def gates(P,n,h,f):
    # Observability of flow, local graph evidence, history depth.
    return np.column_stack((np.clip(f[:,0]+f[:,1],0,1),
                np.clip((n[:,0]+n[:,1]-2)/8,0,1),np.clip(h[:,0]/5,0,1)))
def design(P,n,h,f):
    g=gates(P,n,h,f)
    return np.column_stack((P,g,P[:,1:4]*g,np.abs(P[:,1:4]-P[:,4,None]),n[:,[4,17,18]],h[:,[7,15]]))
def adaptive(P,n,h,f):
    g=gates(P,n,h,f)
    return (P[:,0]+(P[:,1:4]*g).sum(1))/(1+g.sum(1))
def predict(z,all_models=False):
    X={k:table(v) for k,v in z.items()}
    a=np.column_stack([X[k] for k in 'BFNM'])
    out={k:infer(k,X[k]) for k in 'BFNM'}
    out['BFNM']=infer('BFNM',a)
    P=np.column_stack(list(out.values()));args=(P,X['N'],X['M'],X['F'])
    Z=design(*args)
    out['adaptive']=adaptive(*args)
    out['trust']=infer('trust',Z)
    out['fp']=infer('fp',Z)
    if all_models:
        for k in ['FN','FM','NM','FNM']:out[k]=infer(k,np.column_stack([X[t] for t in k]))
    return out
