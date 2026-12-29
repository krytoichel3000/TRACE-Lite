"""One immutable analysis per upload. Scores, UI and results.csv use the same records."""
from collections import defaultdict
from functools import lru_cache
from decimal import Decimal
import csv, io, json, gzip, hashlib, math
import numpy as np
from features import features,load,FIELDS,NAMES
from risk import predict,matrix,HERE

VERSION='8.0-dev'
RELATED_LIMIT=48
LIMIT_BYTES=12*1024*1024
REVIEW_REASONS={
    'independent_evidence':'Независимое основание защищает исходную оценку.',
    'overlap':'Есть пересекающиеся группы, поэтому исходная оценка сохранена.',
    'limited':'Часть графа не проверена. Исходная оценка сохранена.',
    'no_eligible_payout':'Нет более поздней выплаты с достаточным покрытием.',
    'shortfall':'Суммы допустимых выплат недостаточно для этого взноса.',
    'partial_batch':'Последующие выплаты покрыты только частично.',
    'one_recipient':'Только один адресат. Повтор не даёт второго подтверждения.',
    'unknown_history':'Для части адресатов нет прежних плательщиков. История неизвестна.',
    'insufficient_support':'Недостаточно согласованных признаков для изменения балла.',
    'last_alert_guard':'Сохранён последний высокий сигнал по взносам в наблюдаемой группе.',
    'increase':'Оценка взноса повышена с учётом последующих выплат.',
    'decrease':'Оценка взноса снижена с учётом последующих выплат.'}
TITLES={'funded':'Один вход и несколько ветвей','split':'Дробление и повторный сбор','chain':'Цепочка посредников','cycle':'Возврат по кругу',
        'fork':'Похожие ветви перевода','relay':'Быстрая пересылка','switch':'Смена города по карте',
        'settlement':'Сбор с выплатами','payment':'Сбор с выводом','coincidence':'Совпадение без связи',
        'novel':'Необычная последовательность'}
LABELS=dict(zip(NAMES,[
'Доля меньших сумм','Сумма к медиане канала','Час операции','Ночное время','Доля канала',
'Сумма к личной медиане','Сумма к недавней медиане','Других исходящих','Первый контакт','Пауза в часах',
'Редкий для счёта канал','Смена города за час','Редкое время суток','Переводов рядом','Адресатов рядом',
'Дней между первым и последним переводом','Часы между городами по карте','Два разовых адресата по карте',
'Близость предыдущего звена','Близость следующего звена','Сходство быстрого звена','Сходство сумм',
'Цепочка из трёх звеньев','Замкнутый путь','Повторный сбор','Сходство взносов с выплатой',
'Покрытие одной выплаты','Сходство выплаты со сбором','Плательщиков получателя','Адресатов отправителя',
'Сходящиеся пути','Покрытие движения','Доля доступных поступлений','Участников сбора','Выплат из сбора',
'Сходство следующего платежа','Роль в сборе','Операций с такой суммой','Совпадений суммы и времени',
'Одинаковых сумм на этот счёт','Сумм в пределах 1%','Платежей этой паре','Волн поступлений',
'Наибольший интервал между взносами в часах','Встречных платежей','Повторяемость',
'Входящие к числу исходящих плюс один','Возможна массовая выплата','Входящих у отправителя',
'Получателей у адресата','Похожий возврат','Доля знакомых плательщиков','Доля контактов внутри группы',
'Доля получателей с потоком покупок','Доля пересечения сторон'], strict=True))

def level(s): return 'высокий' if s>=70 else 'средний' if s>=40 else 'низкий'
def export(records):
    buf=io.StringIO()
    w=csv.writer(buf,lineterminator='\n')
    w.writerow(['transaction_id','risk_score'])
    w.writerows((r['transaction_id'],r['risk_score']) for r in records)
    return buf.getvalue()

@lru_cache(maxsize=1)
def forest():
    return json.loads(gzip.decompress((HERE/'novelty.json.gz').read_bytes()))

def novelty(x):
    obj=forest()
    sums=np.zeros(len(x))
    for tree in obj['trees']:
        arr=np.asarray(tree,dtype=float)
        idx=np.zeros(len(x),int)
        active=np.arange(len(x))
        while len(active):
            node=arr[idx[active]]
            leaf=node[:,0]==-1
            sums[active[leaf]]+=node[leaf,4]
            active=active[~leaf]
            node=node[~leaf]
            sums[active]+=1
            idx[active]=np.where(x[active,node[:,2].astype(int)].astype(float)<=node[:,3],node[:,0],node[:,1]).astype(int)
    return 2**(-sums/(len(obj['trees'])*obj['norm']))>obj['cut']

def describe(z,info,v,i,meta,related):
    score=int(v['final'][i])
    why=[]; caveats=[]
    if i in meta['entries']:
        why.append(f"В течение часа распределено {meta['entries'][i]:.1%} поступления. Ветви сходятся у общего получателя.")
    if i in meta['limited']: caveats.append('В плотном окне исчерпан лимит поиска. Часть путей не проверена.')
    if not z['history']: caveats.append('Нет других исходящих. Сравнение только с группой.')
    if meta['quality']['time']=='hour': caveats.append('В пределах часа порядок переводов неизвестен.')
    if v['pairs'][i]:
        why.append('Два вида операций с редкой точной суммой в один момент. Общих счетов нет.')
    for flag,text in [('split','Деньги сходятся через разных посредников, на каждой ветви переслано 90–100%.'),
                      ('cycle','Три последовательных перевода возвращаются к исходному счёту.'),
                      ('chain','За три часа видны три звена с близкими суммами.'),
                      ('fork','Две ветви приводят к одному получателю в расширенном временном окне.')]:
        if z[flag]: why.append(text);break
    if z['cover']>.38 and 'hub' in info:
        why.append(f"Через {info['hub']} прошли взносы от {z['payers']} сторон и {z['exits']} выплат. Покрытие {z['cover']:.0%}.")
    if z['card_gap']<=1:
        why.append(f"Два карточных платежа в разных городах за {z['card_gap']*60:.1f} мин. Проверьте дистанционную оплату.")
    if z['base']>=3:
        why.append(f"Сумма в {z['base']:.1f} раза выше медианы остальных {z['history']} переводов отправителя.")
    elif z['peer']>=3:
        why.append(f"Сумма в {z['peer']:.1f} раза выше медианы сопоставимых операций.")
    if z['relay'] and not why:
        why.append(f"Ближайшие звенья за два часа сходны по сумме на {z['relay']:.0%}.")
    if z['burst']>=3:
        why.append(f"В пределах получаса в обе стороны есть {z['burst']} исходящих платежей.")
    positives=[]
    for j in np.argsort(-v['contrib'][i,:-1]):
        name=NAMES[j]
        value=z[name]
        if name=='card_gap' and value>1: continue
        if v['contrib'][i,j]>0:
            positives.append(dict(feature=LABELS[name],value=round(value,4),impact=round(float(v['contrib'][i,j]),4)))
            if len(positives)==3: break
    if v['learned'][i]==score and score>=40 and positives:
        fact=positives[0]
        desc=f"Вклад в исходную модель. {fact['feature']} — {fact['value']:g}."
        if len(why)>=3: why=why[:2]
        why.append(desc)
    if not why:
        why.append(f"Сумма составляет {z['peer']:.2f} медианы сопоставимых операций.")
        if not related: why.append('В проверенных окнах совпадений с маршрутами не найдено.')
    counter=[]
    if z['regular']: counter.append('Эта пара уже совершала повторяющиеся платежи.')
    if z['return_flow']: counter.append('Есть встречный платёж похожего размера.')
    if z['merchant']>=5: counter.append('Получатель принимает много платежей и редко переводит дальше.')
    if z['familiar']>=.5: counter.append('Многие участники взаимодействовали вне этого эпизода.')
    if z['salary']: counter.append('Распределение между многими адресатами совместимо с выплатой зарплаты.')
    if v['pairs'][i]: alt='Независимые платежи могли случайно совпасть. Связь владельцев неизвестна.'
    elif z['return_flow'] or z['cycle']: alt='Возможны возврат покупки или расчёт долга.'
    elif z['card_gap']<=1: alt='Город обработки интернет-платежа может отличаться от места покупки.'
    elif z['cover'] or z['fund'] or z['payment']: alt='Совместная покупка, учебный или благотворительный сбор.'
    elif i in meta['entries'] or z['chain'] or z['split'] or z['fork'] or z['relay']: alt='Возможны расчёты посредника с поставщиками.'
    elif z['regular'] or z['merchant']>=5: alt='Возможны регулярный платёж, семейный перевод или оплата магазина.'
    else: alt='Возможны личный перевод или разовая покупка.'
    action=('Сверьте источник поступлений, назначение выплат и время по выписке.' if related
            else 'Сверьте назначение, историю за пределами файла и подтверждение клиента.')
    if score<40: action='Сохраните контекст. Уточняйте детали при поступлении дополнительных сведений.'
    uncertainty='ограниченная' if caveats or v['weight']<.8 or v['pairs'][i] else 'только в пределах выписки'
    return dict(reasons=why[:3],against=counter[:2],alternative=alt,check=action,
                limits=caveats+['Недоступны назначение и подтверждение клиента.'],confidence=uncertainty,
                contributions=positives,source='совпадение' if v['pairs'][i]==score and score else
                'вход в маршрут' if v['entries'][i]==score and score else 'граф' if v['network'][i]==score and score else 'профиль' if v['single'][i]==score and score else 'модель',
                facts=info)

def analyze(raw,partial=False,disabled=(),*,profile='v5'):
    if len(raw)>LIMIT_BYTES:raise ValueError('Превышен лимит CSV в 12 МБ. Файл отклонён целиком.')
    rows=load(raw,partial)
    if len(rows)>25000: raise ValueError('Для интерактивного графа доступно до 25 000 строк. Весь файл отклонён, частичного результата нет.')
    f,meta=features(rows,True)
    v=predict(f,meta,True,disabled,profile=profile,rows=rows)
    rare=novelty(matrix(f))
    t=meta['times']; groups=meta['groups']; links=defaultdict(set)
    for a in set(meta['out'])|set(meta['inc']):
        ids=sorted({j for j in meta['out'].get(a,[])+meta['inc'].get(a,[]) if rare[j]},key=t.__getitem__)
        seq=[]
        for j in ids:
            if seq and t[j]-t[seq[-1]]>86400:
                if len(seq)>=2: groups['novel',frozenset(seq)]=0
                seq=[]
            seq.append(j)
        if len(seq)>=2: groups['novel',frozenset(seq)]=0
    # Join overlapping, strictly timed route fragments solely for inspection.
    # Exactly matching the shared two edges prevents mere neighbour propagation.
    paths=[tuple(sorted(ids,key=t.__getitem__)) for (kind,ids) in groups if kind=='chain']
    by_head=defaultdict(list)
    for path in paths: by_head[path[:2]].append(path[-1])
    for path in paths:
        while len(path)<10 and len(by_head[path[-2:]])==1:
            nxt=by_head[path[-2:]][0]
            if t[nxt]-t[path[0]]>8*3600 or t[nxt]<=t[path[-1]]: break
            path+=nxt,
            if meta['src'][path[0]]==meta['dst'][nxt]:
                groups['cycle',frozenset(path)]=1.
                break
        if len(path)>3 and meta['src'][path[0]]!=meta['dst'][path[-1]]:
            groups['chain',frozenset(path)]=1.
    episodes=[]
    truncated=set()
    for (kind,ids),value in groups.items():
        ordered=sorted(ids,key=lambda i:(t[i],rows[i]['transaction_id']))
        sc=int(round(float(np.median(v['final'][ordered]))))
        if kind=='novel': sc=min(sc,60)
        episodes.append(dict(kind=kind,name=TITLES[kind],indices=ordered,score=sc,level=level(sc),
                             strength=round(value,4),start=rows[ordered[0]]['timestamp']))
        # The complete group remains addressable. Never form a quadratic
        # clique from a long sequence for the small related-row preview.
        first=ordered[:RELATED_LIMIT+1]
        for j in ids:
            shown=links[j]
            if len(ids)-1>RELATED_LIMIT:truncated.add(j)
            if len(shown)>=RELATED_LIMIT and j in truncated:continue
            for u in first:
                if u==j or u in shown:continue
                if len(shown)==RELATED_LIMIT:
                    truncated.add(j)
                    break
                shown.add(u)
    episodes.sort(key=lambda g:(-g['score'],-len(g['indices']),g['start'],g['name']))
    for i,(r,z) in enumerate(zip(rows,f)):
        related=sorted(links[i],key=lambda j:(t[j],rows[j]['transaction_id']))
        risk=int(v['final'][i])
        r.update(index=i,risk_score=risk,level=level(risk),novel=bool(rare[i]),related=related,
                 **describe(z,meta['info'][i],v,i,meta,related))
        r.update(scoring=v.evidence(i),related_truncated=i in truncated,
                 search_limited=i in meta['limited'])
        if i in truncated:r['limits'].append('Показана часть связей. Полный состав доступен в эпизодах.')
        if i in v.reviews:
            a=v.reviews[i]
            changed=i in v.adjustments
            a['explanation']=('Сигнал учтён, итоговый балл без изменения.' if a['no_effect']
                            else REVIEW_REASONS[a['reason']])
            r['review_adjustment' if changed else 'review_evidence']=a
            if changed and r['source']=='модель' and not a['no_effect']:r['source']='модель с проверкой выплат'
            why=a['explanation']+f" Итог после всех правил — {a['previous']} → {a['current']}."
            r['reasons']=(r['reasons'][:1]+[why]+r['reasons'][1:])[:3]
            r['limits'].append('Проверка по всей выписке. Неизвестен исходный баланс. Связь по времени не доказывает источник средств.')
            r['confidence']='ограниченная'
            r['check']='Сопоставьте выплаты с чеками, назначением и составом участников сбора.'
    accounts=[]
    for account in sorted(set(meta['src'])|set(meta['dst'])):
        inc=meta['inc'].get(account,[]);out=meta['out'].get(account,[])
        # A passive receipt never inherits the counterparty's rating.
        own=[j for j in out if meta['dst'][j]!=account and
             (f[j]['before']>.35 or f[j]['role']==1 or f[j]['split'] or f[j]['cycle'] or f[j]['fork'])]
        active=max([int(.94*v['final'][j]) for j in own] or [0])
        sent=max([int(.67*v['final'][j]) for j in out] or [0])
        got=max([int(.32*v['final'][j]) for j in inc] or [0])
        sc=max(active,sent,got)
        involved=sorted(set(inc+out),key=lambda j:(-rows[j]['risk_score'],t[j],rows[j]['transaction_id']))
        reasons=[f'Входящих операций {len(inc)}, исходящих {len(out)}.']
        if own: reasons.append(f'Исходящих с признаками участия в движении средств — {len(own)}.')
        else: reasons.append('Нет подтверждённой активной роли в проверенных маршрутах.')
        accounts.append(dict(id=account,score=sc,level=level(sc),reasons=reasons,related=involved[:RELATED_LIMIT],
                         related_total=len(involved),related_truncated=len(involved)>RELATED_LIMIT,
                         sent=len(out),received=len(inc),active=own,
                         confidence='ограниченная' if len(out)<3 or v['weight']<.8 else 'средняя',
                         limits=['Владелец и цель перевода неизвестны. История ограничена выпиской.'],
                         alternative='Обычный получатель платежей или поставщик.' if not own else 'Расчёты с подрядчиками или возврат.',
                         check='Сверьте роль в каждом эпизоде отдельно. Получение средств не доказывает участие.'))
    accounts.sort(key=lambda a:(-a['score'],a['id']))
    quality=meta['quality']
    quality.update(related_limit=RELATED_LIMIT,related_truncated=len(truncated),
                   account_truncated=sum(a['related_truncated'] for a in accounts))
    warnings=list(v.warnings)
    if truncated or quality['account_truncated']:warnings.append('списки соседей сокращены только для просмотра')
    return dict(version=VERSION,mode='RETROSPECTIVE',profile=profile,sha256=hashlib.sha256(raw).hexdigest(),rows=rows,accounts=accounts,
                groups=episodes,queue=v.episodes,quality=quality,warnings=warnings,weight=v['weight'],
                total=str(sum(Decimal(r['amount']) for r in rows)),start=min(r['timestamp'] for r in rows),
                end=max(r['timestamp'] for r in rows),csv=export(rows))
