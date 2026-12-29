"""Competition scoring kept inside the original risk bands."""
from rank11 import score
from legacy11 import EXAMPLE,HERE,LIMIT_BYTES,level,export
from http.server import BaseHTTPRequestHandler,HTTPServer
from collections import defaultdict
import numpy as np,json,csv

def select_reasons(base, facts):
    """Keep the primary explanation and at most one amount-to-median comparison."""
    selected = []
    seen = set()
    for text in [*base[:1], *facts, *base[1:]]:
        # The whole-statement and past-only baselines can differ. In the short
        # card use one comparison and leave the history in the detailed profile.
        key = 'amount_median' if 'сумм' in text.lower() and 'медиан' in text.lower() else text
        if key in seen:
            continue
        seen.add(key)
        selected.append(text)
        if len(selected) == 3:
            break
    return selected

def score_complete(raw):
    obj,old,z,trace,o,internal=score(raw)
    rows=obj['rows'];counts=defaultdict(list)
    points=np.rint(internal).astype(int);res=[];links=[[] for _ in rows]
    for i,j,b,lag,cf in zip(*(trace[k] for k in ['i','j','b','lag','edge_confidence'])):
        for u,v,d in [(i,j,'out'),(j,i,'in')]:
            links[u].append(dict(index=int(v),direction=d,amount=float(b),seconds=int(lag),confidence=round(float(cf)*100,2)))
    for k,r in enumerate(rows):
        for side in ['sender_account','receiver_account']:counts[r[side]].append(k)
        f,n,m=[{j:float(v[k]) for j,v in z[key].items()} for key in 'FNM']
        fact=[]
        if f['rejoin']:fact.append('После дробления обнаружен общий конечный получатель.')
        if f['backflow']>0 or f['cycle']:fact.append('После перевода есть обратный путь к отправителю.')
        if f['exit']>.2:fact.append(f"По оценке, дальше ушло {f['exit']:.0%} поступления. Среднее удержание {trace['wait'][k]/60:.1f} мин.")
        if f['funded']>.5:fact.append(f"Ранее полученные суммы могут объяснить {f['funded']:.0%} платежа.")
        if n['sync']>=3:fact.append(f"В серии у получателя {int(n['sync'])} разных отправителей.")
        elif n['donors']>=5:fact.append(f"У получателя {int(n['donors'])} разных отправителей за период.")
        if m['history']>=3 and m['typical']>0:
            multiple=float(r['amount'])/m['typical']
            if multiple>1.5:
                ratio=f"{multiple:.1f}".replace('.', ',')
                fact.append(f"Сумма в {ratio} раза выше медианы предыдущих исходящих платежей отправителя.")
        if m['new']:fact.append('Получатель ранее не встречался в доступной истории отправителя.')
        if not fact:fact=[f"Разных получателей у отправителя за период — {int(n['payees'])}."]
        why=select_reasons(r['reasons'],fact)
        v={name:r[name] for name in ['transaction_id','timestamp','sender_account','receiver_account','amount','alternative','check']}
        v.update(risk_score=int(points[k]),internal=float(internal[k]),level=level(points[k]),legacy=int(old[k]),
            reasons=why,flow=round(float(o['F'][k])*100,2),network=round(float(o['N'][k])*100,2),
            memory=round(float(o['M'][k])*100,2),joint=round(float(o['combined'][k])*100,2),
            before=round(f['funded']*100,2),after=round(f['exit']*100,2),wait=float(trace['wait'][k]),
            confidence=round(100*f['confidence'],2),split=int(f['split']),mix=int(f['mix']),rejoin=bool(f['rejoin']),
            senders=int(n['donors']),sync=int(n['sync']),similarity=round(n['overlap_r']*100,1),
            neighbors=int(n['related_r']),bridge=round(n['bridge']*100,1),partners=int(n['payees']),
            history=int(m['history']),median=m['typical'],new=bool(m['new']),location=bool(m['location']),
            recent=int(m['recency']),role=round(m['role'],3),links=sorted(links[k],key=lambda x:-x['amount'])[:48],
            link_count=len(links[k]))
        res.append(v)
    for a in obj['accounts']:
        key=a['id'];indices=counts[key]
        j=max(indices,key=lambda j:points[j]*(1 if rows[j]['sender_account']==key else .35))
        outgoing=rows[j]['sender_account']==key
        sc=round(int(points[j])*(1 if outgoing else .35))
        a.update(score=sc,level=level(sc),reasons=[
            f"Входящих переводов {a['received']}, исходящих {a['sent']}.",
            ('Учитывается исходящий ' if outgoing else 'С весом 35% учтён входящий ')+rows[j]['transaction_id']+'.',
            res[j]['reasons'][0]])
    paths=[g['indices'] for g in obj['groups'] if g['kind']=='chain']
    paths.sort(key=lambda ids:-sum(points[j] for j in ids))
    payload=dict(rows=res,accounts=[{k:a[k] for k in ['id','received','sent','score','level','reasons','alternative','check']} for a in obj['accounts']],
        paths=paths,csv=export(res),total=obj['total'],alerts=int((points>=70).sum()),warnings=obj['warnings'])
    return payload,old,z,o,internal
