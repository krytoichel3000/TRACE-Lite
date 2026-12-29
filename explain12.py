"""Exact signed accounting of the frozen v11 within-band adjustment."""
import numpy as np
from signals11 import table,infer
from fusion11 import design

NAMES=('База','Flow','Network','Memory','Совместный сигнал')
def shap_parts(name,matrix,prob,keys):
    # TreeSHAP is additive in log-odds. Project the changes along the common
    # straight path back to probability scale for exact summation.
    score=infer(name,matrix,contrib=True)
    root=score[:,-1];initial=1/(1+np.exp(-np.clip(root,-500,500)))
    raw=score[:,:-1];delta=raw.sum(1)
    scale=np.divide(prob-initial,delta,out=initial*(1-initial),where=np.abs(delta)>1e-10)
    alloc=np.zeros((len(score),5))
    assert len(keys)==raw.shape[1]
    for j,key in enumerate('BFNMJ'):alloc[:,j]=raw[:,np.array(keys)==key].sum(1)*scale
    assert np.allclose(initial+alloc.sum(1),prob,atol=1e-6)
    return initial,alloc
def explain(old,z,p,internal):
    lo=np.select([old>=70,old>=40],[70.,40.],0.)
    hi=np.select([old>=70,old>=40],[100.,69.],39.)
    if len(old)<3:
        return [{'Конкурсное ядро':float(internal[i])} for i in range(len(old))]
    X={k:table(z[k]) for k in 'BFNM'}
    features=np.column_stack(list(X.values()))
    keys=[k for k in 'BFNM' for _ in range(X[k].shape[1])]
    P=np.column_stack([p[k] for k in ['B','F','N','M','BFNM']])
    joined=design(P,X['N'],X['M'],X['F'])
    # trust input groups: raw experts, observability, reliability products,
    # disagreements versus BFNM, three network and two memory columns.
    k2=list('BFNMJ'+'FNM'+'FNM'+'JJJ'+'NNN'+'MM')
    a,A=shap_parts('BFNM',features,p['BFNM'],keys)
    b,B=shap_parts('trust',joined,p['trust'],k2)
    anchors=.25*(lo+(hi-lo)*.5*(a+b))
    add=.125*(hi-lo)[:,None]*(A+B)
    combined=.75*old+anchors+add.sum(1)
    if not np.allclose(combined,internal,atol=1.e-5):raise ArithmeticError('Ошибка суммы вкладов.')
    return [{'Конкурсное ядро':float(.75*old[i]),'Опора уровня':float(anchors[i]),
             **{name:float(add[i,j]) for j,name in enumerate(NAMES)}} for i in range(len(old))]
