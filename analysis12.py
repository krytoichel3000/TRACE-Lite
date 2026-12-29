"""Explicit separation of contest scoring, limited evidence and a research queue."""
from decimal import Decimal,localcontext
from collections import defaultdict
from math import ceil
from intake12 import parse,frame,clean_csv,csv_text,REQUIRED
from scoring12 import score_complete
from legacy11 import level
from profile12 import profile,CLOCK,prior_count,grouped
from experts12 import availability,evidence
from adaptive12 import decide12
from consensus12 import consensus
from guard12 import guarded,inspect_batch
from explain12 import explain
import numpy as np
ATTR={'device':'устройство','ip':'IP','geo':'география','channel':'канал','category':'категория','peer':'получатель','kind':'тип'}
def accounts(rows):
    info=defaultdict(list)
    for i,r in enumerate(rows):
        for side in ['sender_account','receiver_account']:
            if r[side]:info[r[side]].append((i,side=='sender_account'))
    result=[]
    for key,links in info.items():
        sent=sum(s for i,s in links);received=len(links)-sent
        ok=[(i,s) for i,s in links if rows[i]['risk_score'] is not None]
        reasons=[f'Входящих переводов {received}, исходящих {sent}.']
        sc=None
        if ok:
            idx,send=max(ok,key=lambda h:rows[h[0]]['risk_score']*(1 if h[1] else .35))
            r=rows[idx];sc=round(r['risk_score']*(1 if send else .35))
            reasons+=['Наибольший вклад у '+r['transaction_id']+(' (исходящий).' if send else ' (входящий с весом 35%).'),r['reasons'][0]]
        else:reasons.append('Для оценки операций этого счёта недостаточно данных.')
        result.append(dict(id=key,received=received,sent=sent,score=sc,level=level(sc) if sc is not None else 'нет оценки',
            reasons=reasons,alternative='Оценка зависит от доступного фрагмента истории.',check='Запросите сведения о второй стороне.'))
    return result
def percent(v):return round(100*float(v),2)
def assess(raw,tolerant=False):
    data=parse(raw,tolerant);rows=data['rows'];n=len(rows);x=frame(rows)
    z=profile(x)
    # A field observed for the first time after missing values cannot establish a change.
    group=grouped(x['owner'],x['currency'])
    for name in ATTR:
        present=x[name]>=0
        if present.any() and not present.all():
            comparable=prior_count(group,np.where(present,0,-1),x['t'])>0
            z['new_'+name]*=comparable
    weights=availability(z);multi=evidence(z)[2]
    full=(x['s']>=0)&(x['r']>=0)&(x['t']>=0)&np.isfinite(x['a'])
    # Legacy financial ledgers see only supported payments. Reindex all paths to the upload.
    ix=np.flatnonzero(full);res=[None]*n;paths=[];splits=[{} for r in rows]
    if len(ix):
        payload,old,legacy,parts,internal=score_complete(clean_csv([rows[j] for j in ix]))
        decomp=explain(old,legacy,parts,internal)
        for j,idx in enumerate(ix):
            v=payload['rows'][j];res[idx]=v;splits[idx]=decomp[j]
            for link in v['links']:link['index']=int(ix[link['index']])
        paths=[[int(ix[j]) for j in path] for path in payload['paths']]
        data['warnings'].extend(payload['warnings'])
    pred=decide12(x,z,legacy if len(ix)==n else None)
    lab=consensus(x,z);g=inspect_batch(x,z)
    # Abstention is not a zero-risk classification. Unscored rows cannot enter this queue.
    possible=np.flatnonzero(lab['available']);chosen=np.zeros(n,bool);original=chosen.copy()
    k=ceil(.05*len(possible))
    if k:
        score=lab['consensus'][possible];original[possible[np.argsort(-score,kind='stable')[:k]]]=True
        chosen[possible]=guarded(score,{key:v[possible] for key,v in g.items()},k)[0]
    quality=[];details=[];covered=0
    for i,r in enumerate(rows):
        prior=int(z['day90'][i]);isfull=bool(full[i]);value=r['amount']
        probs={key:percent(pred[key][i]) if wt[i]>0 and value else None for key,wt in weights.items()}
        attrs=[name for key,name in ATTR.items() if z['known_'+key][i]]
        changed=[name for key,name in ATTR.items() if z['new_'+key][i]]
        if x['s'][i]<0:attrs=[v for v in attrs if v!='получатель']
        missing=[name for key,name in ATTR.items() if not z['known_'+key][i]]
        if not z['balance_known'][i]:missing.append('доля баланса')
        if not prior:missing.append('личная история')
        if not isfull:missing.append('денежный путь')
        issues=list(r['faults'])
        paired=x['s'][i]>=0 and x['r'][i]>=0
        if not isfull:
            usable=bool(pred['supported'][i]) and not r['quarantine']
            if usable:
                total=sum(w[i] for w in weights.values())
                splits[i]={key:float(weights[key][i]*pred[key][i]*100/total) for key in weights}
                internal=sum(splits[i].values());sc=round(internal)
                reasons=['Взвешенная оценка по доступным признакам владельца.']
                if prior:reasons.append(f'Ранее за 90 дней встречалось операций — {prior}.')
                if changed:reasons.append('Ранее не наблюдались в истории — '+', '.join(changed)+'.')
            else:
                internal=-1.;sc=None
                reasons=['Недостаточно сведений для финансовой оценки.']
                if paired:reasons.append('Можно проверить направление связи между известными счетами.')
                issues.append('Нет финансовой оценки')
            res[i]=dict(**{k:r[k] for k in REQUIRED},risk_score=sc,level=level(sc) if sc is not None else 'нет оценки',
                internal=internal,legacy=None,reasons=reasons,links=[],link_count=0,flow=None,network=None,memory=None,
                confidence=None,joint=None,alternative='пропуски в источнике данных.',check='Уточните реквизиты исходной записи.')
        v=res[i];supported=v['risk_score'] is not None
        covered+=int(supported)
        method='Конкурсный расчёт' if isfull else 'Ограниченный профиль' if supported else 'Только структура' if paired else 'Без оценки'
        if not isfull:why='Недоступные поля исключены. '+('Остались признаки владельца.' if supported else 'Нет оснований для денежного балла.')
        else:why='Обе стороны, время и сумма известны. Граф и история уточняют балл внутри прежнего уровня.'
        if not prior:why+=' Личная норма пока неизвестна.'
        if x['s'][i]<0 and x['r'][i]>=0:why+=' Профиль получателя основан на его доступной истории.'
        # The prototype's confidence is an evidence indicator only. Cap certainty by observed history.
        support=min(float(pred['confidence'][i]),float(pred['quality'][i]),.35+.65*float(z['confidence'][i])) if supported else 0.
        v.update(line=r['line'],faults=issues,method=method,choice=why,full=isfull,paired=bool(paired),
            support=percent(support),data_score=percent(pred['quality'][i]),missing=missing,available=attrs,
            contribution=splits[i],**probs,history90=prior,personal=percent(z['confidence'][i]),
            windows=[int(z[key][i]) for key in CLOCK],baseline=float(z['median'][i]) or None,
            multiple=round(float(z['multiple'][i]),2) if value and z['median'][i]>0 else None,
            gap=int(z['gap'][i]) if prior else None,changes=changed,change_count=int(multi[i]),
            channel=r['optional']['channel'],category=r['optional']['category'],city=r['city'],kind=r['optional']['kind'],
            ratio=percent(z['balance_use'][i]) if z['balance_known'][i] and value else None,
            adaptive=percent(pred['adaptive'][i]) if supported else None,
            disagreement=percent(pred['conflict'][i]) if isfull else None,ood=percent(pred['ood'][i]) if isfull else None,
            structure=percent(pred['structural'][i]) if paired else None,
            adaptive_route=('Личный профиль' if pred['thin'][i] else 'Граф и совместная модель') if isfull else method,
            rank_lab=percent(lab['consensus'][i]) if lab['available'][i] else None,
            rank_parts=[round(float(q)*100,4) for q in lab['contributions'][i][[0,4]]] if lab['available'][i] else [],
            lab_pick=bool(chosen[i]),original_pick=bool(original[i]),guarded=bool(g['guard'][i] and original[i]),
            fast=bool(g['eligible'][i]),velocity=round(float(g['velocity'][i]),3) if g['velocity_available'][i] else None)
        if issues or missing:
            quality.append([r['line'],r['transaction_id'],method,' | '.join(issues),', '.join(missing)])
        details.append([r['line'],v['transaction_id'],*[v[k] if v[k] is not None else '' for k in ('risk_score','flow','network','memory','behavior','identity','context','adaptive','support','rank_lab')],int(chosen[i])])
    if len(quality) and not data['clean']:data['warnings'].append('Есть неполные данные. Конкурсная выгрузка заблокирована до исправления файла.')
    with localcontext() as ctx:
        ctx.prec=42
        total=sum((Decimal(r['amount']) for r in rows if r['amount']),Decimal(0))
    cash=sum(bool(r['amount']) for r in rows)
    report=csv_text(['line','transaction_id','analysis','issues','limitations'],quality)
    csv=payload['csv'] if data['clean'] and len(ix)==n else None
    return dict(rows=res,accounts=payload['accounts'] if len(ix)==n else accounts(res),paths=paths,
        csv=csv,total=str(total) if cash else None,cash=cash,unit=data['unit'],covered=covered,complete=len(ix),
        alerts=sum(v['level']=='высокий' for v in res),warnings=data['warnings'],quality=report,errors=sum(bool(v['faults']) for v in res),
        lab_k=k,retail=bool(g['retail'][0]),swaps=int((chosen&~original).sum()),
        details=csv_text(['line','transaction_id','risk_score','flow','network','memory','behavior','identity','context','adaptive','support','consensus','lab_review'],details))
