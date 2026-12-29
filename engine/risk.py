"""Only model code deployed to the workstation. All file I/O is Unicode-safe."""
import os
from pathlib import Path
from dataclasses import dataclass
from review_v8 import NEW,TEMPORAL,UNIQUE,GUARD,QUEUE,settlements,prior_counts,revise,restore_last
from episode_review import review_queue

PROFILES=('v5',*NEW)
os.environ.setdefault('OMP_NUM_THREADS','1')
import numpy as np
from features import NAMES,GROUPS
from functools import lru_cache
HERE=Path(__file__).resolve().parent
IX={k:i for i,k in enumerate(NAMES)}
def matrix(f):
    return np.asarray([[z[k] for k in NAMES] for z in f],dtype='float32')

@lru_cache(maxsize=1)
def model():
    import lightgbm as lgb
    b=lgb.Booster(model_str=(HERE/'model.txt').read_text(encoding='utf8'))
    if b.feature_name()!=NAMES: raise ValueError('Схема модели не соответствует признакам.')
    return b

def points(p,cut=.40):
    """Retain the pre-rounding boundary. Resolve small scores before integer export."""
    center=69.5/30.5
    odds=(p/np.maximum(1-p,1e-12))/((3/7)*cut/(1-cut))
    adjusted=center*(odds/center)**(1/1.7)
    return np.rint(100*adjusted/(1+adjusted)).astype('int16')

def fuse(X,p,weight=1.,pairs=None,disabled=(),*,individual_max=False,diagnostic=None):
    def col(name):
        if any(name in GROUPS[g] for g in disabled): return np.zeros(len(X))
        return X[:,IX[name]]
    learned=points(p*weight)
    # Independent high-risk paths each require a financial or behaviour observation.
    strong=(col('tail')>=.94)|(col('peer')>=3)|(col('base')>=3)|(col('jump')>=4)
    pattern=(col('before')>.25)|(col('after')>.25)|(col('fund')>.3)|(col('balance')>.3)|(
        (col('burst')>=3)&(col('recipients')>1))|((col('change')>0)&(col('card_gap')<=1))|(
        col('relay')>0)|(col('cover')>.38)|(col('fork')>0)
    learned=np.where(strong|pattern,learned,np.minimum(learned,55))
    structure=np.select([col('split')>0,col('cycle')>0,col('chain')>0,col('relay')>0],
                        [96,92,87,26],default=0)
    isolated=(col('peer')>=60)&(col('tail')>=.995)&(col('night')>0)&(col('rare')<.15)&(col('rare')>0)
    behavior=(col('base')>=25)&(col('history')>=7)&(col('first')>0)&(col('peer')>=12)&(col('merchant')<4)
    individual=np.select([isolated,behavior,col('peer')>10,col('base')>6],[76,78,35,31],default=0)
    if diagnostic is not None:diagnostic['dual_rule']=isolated & behavior
    if individual_max:
        # Pre-registered ablation. The shipped v5 first-match precedence stays intact.
        individual=np.where(behavior & isolated,78,individual)
    result=np.maximum.reduce([learned,structure,individual])
    if pairs is not None and 'D' not in disabled: result=np.maximum(result,pairs)
    return result.astype('int16'),learned,structure,individual

def reliability(q):
    reasons=[]
    if q['time']=='hour': reasons.append('точность до часа')
    if q['cold']>.70: reasons.append('мало повторных отправителей')
    if q['avg_degree']>60 or q['avg_degree']<2.5: reasons.append('непривычная плотность сети')
    if q['n']<80: reasons.append('малая выборка')
    if q['limited']: reasons.append('есть ограниченные окна поиска')
    missing=q['missing']
    if missing['channel'] or missing['city']: reasons.append('неполный контекст')
    return max(.35,1-.15*len(reasons)),reasons

@dataclass
class ScoreResult:
    model_p:np.ndarray
    corrected_p:np.ndarray
    final_before:np.ndarray
    final:np.ndarray
    learned:np.ndarray
    network:np.ndarray
    single:np.ndarray
    pairs:np.ndarray
    entries:np.ndarray
    weight:float
    warnings:list
    contrib:object
    reviews:dict
    adjustments:dict
    settlements:list
    episodes:list
    dual_rule:np.ndarray

    def __getitem__(self,name):
        return getattr(self,name)

    def evidence(self,i):
        floors={k:int(v[i]) for k,v in (('graph',self.network),('individual',self.single),
                ('pair',self.pairs),('entry',self.entries)) if v[i]>0}
        return dict(model_p=float(self.model_p[i]),corrected_p=float(self.corrected_p[i]),
                    reliability=self.weight,model_points=int(self.learned[i]),floors=floors,
                    applied_floors=[k for k,n in floors.items() if n==self.final[i]],
                    final_before=int(self.final_before[i]),final_after=int(self.final[i]),
                    dual_rule=bool(self.dual_rule[i]),shap_for='base_model',
                    episode_id=self.reviews.get(i,{}).get('episode_id'))

def score_ledger(rows,f,meta,p,profile='v5',*,X=None,disabled=(),contrib=None):
    """Only place where UI, CLI, fixed boosters and research controls apply corrections."""
    if profile not in (*PROFILES,'one','direction','individual_max'):
        raise ValueError('Неизвестный профиль оценки.')
    if profile!='v5' and (rows is None or disabled):
        raise ValueError('Для эксперимента нужны все блоки признаков и исходные строки.')
    if X is None:X=matrix(f)
    p=np.asarray(p,dtype=float)
    if p.shape!=(len(f),) or not np.isfinite(p).all() or p.min()<0 or p.max()>1:
        raise ValueError('Проверьте значения модели.')
    weight,warnings=reliability(meta['quality'])
    pairs=np.zeros(len(f),dtype='int16')
    for kind,ids in meta['groups']:
        if kind=='coincidence':pairs[list(ids)]=86
    entries=np.zeros_like(pairs)
    if 'C' not in disabled:entries[list(meta['entries'])]=88
    diagnostic={}
    def combine(q,maximum=False):
        score,learner,graph,single=fuse(X,q,weight,pairs,disabled,individual_max=maximum,diagnostic=diagnostic)
        return np.maximum(score,entries),learner,graph,single
    before=combine(p)
    q=p.copy()
    reviews={}
    groups=[]
    episodes=[]
    if profile in NEW or profile=='one':
        if '_review_groups' not in meta:
            meta['_review_groups']=settlements(f,meta)
        groups=meta['_review_groups']
    if profile in NEW:
        if '_review_prior' not in meta:meta['_review_prior']=prior_counts(rows)
        prior=meta['_review_prior']
        if profile==QUEUE:
            episodes=review_queue(groups,rows,meta,before[0],prior)
        else:
            q,reviews=revise(rows,f,meta,p,pairs,profile,groups,prior)
    if profile in ('direction','one'):
        # Historical controls are internal, not exposed in the application.
        from review import direction
        q,reviews=direction(rows,f,meta,p,pairs)
    after=combine(q,profile=='individual_max') if profile=='individual_max' or np.any(p!=q) else before
    if profile in (GUARD,'one'):
        restored=restore_last(groups,p,q,before[0],after[0],reviews,legacy=profile=='one')
        if restored:after=combine(q)
    final,learned,network,single=after
    changes={}
    for i,z in reviews.items():
        z.update(previous=int(before[0][i]),current=int(final[i]),corrected_p=float(q[i]),
                 no_effect=bool(p[i]!=q[i] and before[0][i]==final[i]))
        if p[i]!=q[i]:changes[i]=z
    return ScoreResult(p,q,before[0],final,learned,network,single,pairs,entries,weight,warnings,
                       contrib,reviews,changes,groups,episodes,diagnostic['dual_rule'])

def predict(f,meta,explain=False,disabled=(),*,profile='v5',rows=None):
    if profile not in PROFILES:raise ValueError('Неизвестный профиль оценки.')
    X=matrix(f)
    for g in disabled:X[:,[IX[v] for v in GROUPS[g]]]=0
    m=model()
    p=m.predict(X,num_threads=1)
    contrib=m.predict(X,pred_contrib=True,num_threads=1) if explain else None
    return score_ledger(rows,f,meta,p,profile,X=X,disabled=disabled,contrib=contrib)
