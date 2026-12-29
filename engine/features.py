"""Retrospective, label-free features. Each list index is local to a single upload."""
from collections import Counter, defaultdict
from bisect import bisect_left, bisect_right
from datetime import datetime
from decimal import Decimal, InvalidOperation
from statistics import median
import csv, io, math, re

FIELDS='transaction_id timestamp sender_account receiver_account amount channel city sender_account_age_days'.split()
H=3600
DAY=24*H
GROUPS={
    'A': 'tail peer hour night rare',
    'B': 'base jump history first gap fresh change shift burst recipients activity card_gap card_new',
    'C': 'before after relay decay chain cycle split fund payment balance fanin fanout fork cover portion payers exits onward role',
    'D': 'same sync similar density repeats waves spacing',
    'E': 'reciprocal regular merchant salary multi common return_flow familiar shared shops reciprocal_group'
}
GROUPS={k:s.split() for k,s in GROUPS.items()}
NAMES=sum(GROUPS.values(),[])
CHANNEL_OUT={'cash_out','cash withdrawal','withdrawal','atm withdrawal','cash out'}
CHANNEL_MOVE={'transfer','wire','bank transfer','ach','p2p','bank_transfer','faster payments'}

def load(raw,partial=False):
    try: text=raw.decode('utf-8-sig')
    except UnicodeError: raise ValueError('Сохраните CSV в UTF-8.') from None
    rows=[]
    seen=set()
    reader=csv.reader(io.StringIO(text,newline=''),strict=True)
    try:
        header=next(reader,[])
        if len(header)!=len(set(header)): raise ValueError('В заголовке повторяется колонка. Оставьте каждое имя один раз.')
        missing=[k for k in FIELDS[:5 if partial else 8] if k not in header]
        if missing: raise ValueError('Добавьте колонки через запятую. Отсутствуют '+', '.join(missing))
        for line in reader:
            n=reader.line_num
            if not line: continue
            if len(line)!=len(header): raise ValueError(f'Строка {n}. Проверьте число колонок и запятые.')
            data=dict(zip(header,line))
            r={k:data.get(k,'').strip() for k in FIELDS}
            for k in FIELDS[:5 if partial else 8]:
                if not r[k]: raise ValueError(f'Строка {n}. Заполните поле {k}.')
            if any(data[k]!=r[k] for k in [FIELDS[0],FIELDS[2],FIELDS[3]]):
                raise ValueError(f'Строка {n}. Уберите пробелы по краям идентификаторов.')
            key=r[FIELDS[0]]
            if key in seen: raise ValueError(f'Строка {n}. Повтор transaction_id, нужен уникальный ID.')
            seen.add(key)
            if not re.fullmatch(r'\d{4}-\d\d-\d\d[ T]\d\d:\d\d(:\d\d)?',r['timestamp']):
                raise ValueError(f'Строка {n}. timestamp ожидается в формате ГГГГ-ММ-ДД ЧЧ:ММ:СС.')
            try: datetime.fromisoformat(r['timestamp'])
            except ValueError: raise ValueError(f'Строка {n}. Исправьте дату или время timestamp.') from None
            if not re.fullmatch(r'\d{1,16}(\.\d{1,8})?',r['amount']) or Decimal(r['amount'])<=0:
                raise ValueError(f'Строка {n}. Укажите положительную amount с точкой и до 8 дробных знаков.')
            age=r[FIELDS[7]]
            if age and not re.fullmatch(r'[0-9]{1,9}',age):
                raise ValueError(f'Строка {n}. Возраст sender_account_age_days должен быть целым и неотрицательным.')
            rows.append(r)
    except csv.Error as exc:
        raise ValueError(f'Строка {reader.line_num}. Исправьте кавычки в CSV. {exc}') from None
    if not rows: raise ValueError('Добавьте строки с переводами после заголовка.')
    return rows

def window(times,ids,lo,hi):
    return ids[bisect_left(times,lo):bisect_right(times,hi)]

def features(rows,details=False):
    n=len(rows)
    src=[r['sender_account'] for r in rows]
    dst=[r['receiver_account'] for r in rows]
    times=[int((datetime.fromisoformat(r['timestamp'])-datetime(1970,1,1)).total_seconds()) for r in rows]
    channels=[r['channel'].strip().casefold() for r in rows]
    cities=[r['city'].casefold() for r in rows]
    precision=max(len(r['amount'].split('.')[-1]) if '.' in r['amount'] else 0 for r in rows)
    unit=10**precision
    amounts=[int(Decimal(r['amount'])*unit) for r in rows]
    chcount=Counter(channels)
    channelval=defaultdict(list)
    out,inc,pairs,clocks=map(lambda _:defaultdict(list),range(4))
    amtcount=Counter(amounts)
    local=Counter()
    for i in sorted(range(n),key=times.__getitem__):
        s,d,t,a=src[i],dst[i],times[i],amounts[i]
        out[s].append(i); inc[d].append(i); pairs[s,d].append(i)
        clocks[t,a].append(i)
        local[d,a]+=1
        channelval[channels[i]].append(a)
    center=median(amounts)
    peermed={c:median(v) if len(v)>=25 else center for c,v in channelval.items()}
    allamt=sorted(amounts)
    outt={s:[times[i] for i in ids] for s,ids in out.items()}
    inct={s:[times[i] for i in ids] for s,ids in inc.items()}
    uniquein={s:len({src[i] for i in ids}) for s,ids in inc.items()}
    uniqueout={s:len({dst[i] for i in ids}) for s,ids in out.items()}
    coarse=all(t%H==0 for t in times)
    quality=dict(n=n,accounts=len(set(src)|set(dst)),precision=precision,
                 time='hour' if coarse else ('minute' if all(t%60==0 for t in times) else 'second'),
                 avg_degree=round(2*n/len(set(src)|set(dst)),3),
                 active=sum(d in out for d in dst)/n,
                 cold=sum(len(out[s])==1 for s in src)/n,limited=0,
                 missing={k:sum(not r[k] for r in rows) for k in FIELDS[5:]})
    f=[dict.fromkeys(NAMES,0.) for i in range(n)]
    evidence=defaultdict(dict)
    groups={}
    limited=set()
    def record(kind,ii,strength=1.):
        ids=frozenset(ii)
        for j in ids:
            f[j][kind]=max(f[j][kind],strength)
        if details:
            groups[kind,ids]=strength
    # Leave the operation itself out. Same timestamp events are never "previous".
    for s,idx in out.items():
        ot=outt[s]
        ordered=sorted(amounts[j] for j in idx)
        count=len(idx)
        channel_freq=Counter(channels[j] for j in idx)
        daynight=Counter(times[j]//H%24<6 for j in idx)
        for pos,i in enumerate(idx):
            d,t,a,c=dst[i],times[i],amounts[i],channels[i]
            z=f[i]
            hist=count-1
            if hist:
                k=bisect_left(ordered,a)
                l=(hist-1)//2; h=hist//2
                typical=(ordered[l+(l>=k)]+ordered[h+(h>=k)])/2
            else: typical=peermed[c]
            if details: evidence[i].update(typical=typical/unit,peer=peermed[c]/unit)
            before=bisect_left(ot,t)
            after=bisect_right(ot,t)
            hour=t//H%24
            t1=bisect_left(ot,t-1800); t2=bisect_right(ot,t+1800)
            near=idx[t1:t2]
            if len(near)>256: limited.add(i)
            new_count=len({dst[j] for j in near}) if len(near)<=256 else 0
            bound=bisect_left(ot,ot[before-10]) if before>10 else 0
            old=idx[bound:before] if before-bound<=256 else []
            if before-bound>256: limited.add(i)
            lo=bisect_left(ot,t-H); hi=bisect_right(ot,t+H)
            neighbors=idx[lo:before]+idx[after:hi] if hi-lo<=256 else []
            if hi-lo>256: limited.add(i)
            switch=[j for j in neighbors if channels[j]==c=='card' and cities[i] and cities[j] and
                    cities[j]!=cities[i] and dst[j]!=d]
            z['card_gap']=min((abs(t-times[j])/H for j in switch),default=2.)
            z['card_new']=int(bool(switch) and all(len(pairs[s,dst[j]])==1 for j in switch) and len(pairs[s,d])==1)
            if details:
                for j in switch: groups['switch',frozenset((i,j))]=1.
            gap=(t-ot[before-1])/H if before else 0
            history=median([amounts[j] for j in old]) if old else typical
            z.update(tail=bisect_left(allamt,a)/n,peer=a/peermed[c],hour=hour,
                     night=int(hour<6),rare=chcount[c]/n if c else 0,
                     base=a/typical if hist else 0,jump=a/history if old else 0,
                     history=hist,first=int(times[pairs[s,d][0]]==t),gap=gap,
                     fresh=int(channel_freq[c]==1 and count>=4 and bool(c)),
                     change=int(bool(cities[i]) and any(cities[j] and cities[j]!=cities[i] and
                        abs(times[j]-t)<=H and times[j]!=t for j in neighbors)),
                     shift=int(hist>=4 and daynight[hour<6]==1),
                     burst=len(near),recipients=new_count,activity=(ot[-1]-ot[0])/DAY,
                     fanin=uniquein[d],fanout=uniqueout[s],
                     same=amtcount[a],sync=len(clocks[t,a]),similar=local[d,a],
                     density=bisect_right(allamt,a*101//100)-bisect_left(allamt,(a*99+99)//100),
                     repeats=len(pairs[s,d]),reciprocal=len(pairs.get((d,s),[])),
                     regular=int(len(pairs[s,d])>=3 and times[pairs[s,d][-1]]-times[pairs[s,d][0]]>=DAY),
                     merchant=len(inc[d])/(1+len(out.get(d,[]))),
                     salary=int(new_count>=4 and len(inc.get(s,[]))<=1),
                     multi=len(inc.get(s,[])),common=uniqueout.get(d,0))
            if d==s: continue
            if (d,s) in pairs:
                z['return_flow']=int(any(0<abs(times[j]-t)<=DAY and 95*a<=100*amounts[j]<=105*a for j in pairs[d,s][:64])) if len(pairs[d,s])<=64 else 0
    # Candidate graph, strictly increasing in time. Limits are explicit, symmetric on ties.
    forward=defaultdict(list)
    branches=defaultdict(list)
    paths=defaultdict(list)
    amount_index={}
    for i in range(n):
        s,d,t,a=src[i],dst[i],times[i],amounts[i]
        if s==d or d not in out: continue
        it=outt[d]; ids=out[d]
        left=bisect_right(it,t); right=bisect_right(it,t+DAY)
        if right-left<=128:
            candidates=ids[left:right]
        else:
            # A busy hub may have hundreds of unrelated payments. Range-filter
            # by exact minor units before refusing an ambiguous, dense interval.
            if d not in amount_index:
                order=sorted(ids,key=amounts.__getitem__)
                amount_index[d]=([amounts[j] for j in order],order)
            amounts_sorted,order=amount_index[d]
            lo=bisect_left(amounts_sorted,(60*a+99)//100)
            hi=bisect_right(amounts_sorted,110*a//100)
            if hi-lo>2048:
                limited.add(i); continue
            candidates=[j for j in order[lo:hi] if t<times[j]<=t+DAY and dst[j] not in (s,d)]
            if len(candidates)>128:
                limited.add(i); continue
        for j in candidates:
            if dst[j] in (s,d): continue
            b=amounts[j]; lag=times[j]-t
            if not 60*a<=100*b<=110*a: continue
            r=min(b/a,a/b)
            v=(r**3)*math.exp(-lag/(8*H))
            f[i]['after']=max(f[i]['after'],v)
            f[j]['before']=max(f[j]['before'],v)
            for k in (i,j): f[k]['decay']=max(f[k]['decay'],r)
            if lag<=4*H and 75*a<=100*b<=105*a:
                paths[s,dst[j]].append((i,j))
            if lag<=2*H and 85*a<=100*b<=103*a:
                forward[i].append(j)
                record('relay',(i,j),r)
                if lag<=H and 90*a<=100*b<=100*a:
                    branches[s,dst[j]].append((i,j))
    for i,edges in forward.items():
        for j in edges:
            if len(forward.get(j,[]))>40: limited.add(j); continue
            for k in forward.get(j,[]):
                if times[k]-times[i]>3*H or dst[k] in (dst[i],dst[j]): continue
                record('cycle' if dst[k]==src[i] else 'chain',(i,j,k))
    entries={}
    for (hub,end),branch in branches.items():
        if len(branch)>96:
            limited.update(i for i,j in branch)
            continue
        for ix,(i,j) in enumerate(branch):
            for u,v in branch[ix+1:]:
                if dst[i]!=dst[u] and abs(times[i]-times[u])<=2700:
                    record('split',(i,j,u,v))
        # Match a preceding credit only when each intermediary has one unambiguous
        # pair of legs. Alternative explanations may share rows but never add scores.
        for start in sorted({times[i] for i,j in branch}):
            legs=[(i,j) for i,j in branch if start<=times[i]<=start+2700]
            mids={dst[i] for i,j in legs}
            if len(mids)<2 or len(mids)!=len(legs) or hub not in inc: continue
            total=sum(amounts[i] for i,j in legs)
            cand=window(inct[hub],inc[hub],start-H,start-1)
            entries_here=[j for j in cand if src[j] not in mids|{hub,end} and 90*amounts[j]<=100*total<=100*amounts[j]]
            if len(entries_here)!=1: continue
            entry=entries_here[0]
            ids=frozenset([entry]+[k for pair in legs for k in pair])
            entries[entry]=max(entries.get(entry,0),total/amounts[entry])
            if details: groups['funded',ids]=total/amounts[entry]
    for branch in paths.values():
        if len(branch)>96:
            limited.update(i for i,j in branch)
            continue
        for ix,(i,j) in enumerate(branch):
            for u,v in branch[ix+1:]:
                if dst[i]!=dst[u] and abs(times[i]-times[u])<=2*H:
                    record('fork',(i,j,u,v))
    # For each debit test the preceding collection with two predeclared windows.
    for i in range(n):
        s,d,t,a=src[i],dst[i],times[i],amounts[i]
        if s==d or uniquein.get(s,0)<3: continue
        for period in (2*H,DAY):
            ix=inct[s]; b=bisect_left(ix,t); l=bisect_left(ix,t-period)
            if b-l<3: continue
            if b-l>160: limited.add(i); continue
            part=[j for j in inc[s][l:b] if src[j] not in (s,d)]
            if len({src[j] for j in part})<3: continue
            total=sum(amounts[j] for j in part)
            ratio=min(a/total,total/a)
            f[i]['balance']=max(f[i]['balance'],ratio)
            for j in part: f[j]['fund']=max(f[j]['fund'],ratio)
            if 80*total<=100*a<=103*total:
                record('payment',part+[i],ratio)
    # A settlement can involve more than one debit and several waves. Test the whole
    # set, preserving one best explanation per edge instead of summing overlaps.
    contacts=defaultdict(set)
    for i in range(n):
        contacts[src[i]].add(dst[i]);contacts[dst[i]].add(src[i])
    best=[()] * n
    for hub in inc.keys() & out.keys():
        if uniquein[hub]<3: continue
        ledger=sorted((j for j in inc[hub]+out[hub] if src[j]!=dst[j]),key=times.__getitem__)
        seen=set()
        for space in (90*60,6*H,18*H):
            blocks=[]
            for j in ledger:
                if not blocks or times[j]-times[blocks[-1][-1]]>space: blocks.append([])
                blocks[-1].append(j)
            for block in blocks:
                if len(block)<4: continue
                if len(block)>120:
                    limited.update(block); continue
                incoming=[j for j in block if dst[j]==hub]
                outgoing=[j for j in block if src[j]==hub]
                if len(incoming)<3 or not outgoing: continue
                incoming=[j for j in incoming if times[j]<times[outgoing[-1]]]
                if len(incoming)<3: continue
                outgoing=[j for j in outgoing if times[j]>times[incoming[0]]]
                if not outgoing or times[outgoing[-1]]-times[incoming[0]]>3*DAY: continue
                send={src[j] for j in incoming}; ends={dst[j] for j in outgoing}
                if len(send)<3: continue
                episode=frozenset(incoming+outgoing)
                if episode in seen: continue
                seen.add(episode)
                # Conservative money available immediately BEFORE each timestamp.
                offset=0; reserve=0; covered=0
                for j in outgoing:
                    while offset<len(incoming) and times[incoming[offset]]<times[j]:
                        reserve+=amounts[incoming[offset]]; offset+=1
                    used=min(amounts[j],reserve); covered+=used; reserve-=used
                received=sum(amounts[j] for j in incoming);paid=sum(amounts[j] for j in outgoing)
                cover=covered/max(paid,received)
                if cover<.38: continue
                share=covered/received
                repeated=sum(any(z not in episode for z in pairs[s,hub]) or bool(pairs.get((hub,s))) for s in send)
                cross=sum(bool(contacts[s] & (send-{s})) for s in send)
                retailers=sum(uniquein.get(s,0)>=5 and uniqueout.get(s,0)<=1 for s in ends)
                downstream=max(f[j]['after'] for j in outgoing)
                gaps=[times[b]-times[a] for a,b in zip(incoming,incoming[1:])]
                # This merit only selects the explanation. No negative label is inferred.
                strength=cover*(1+.05*min(len(send),8))*(1+.04*min(len(outgoing),4))
                for j in episode:
                    merit=(strength,src[j]==hub,cover,share,len(send),len(outgoing),downstream,
                           sum(g>1800 for g in gaps),max(gaps),repeated,cross,retailers/len(ends),len(send&ends))
                    if merit<=best[j]: continue
                    best[j]=merit
                    f[j].update(cover=cover,portion=share,payers=len(send),exits=len(outgoing),
                                role=1 if src[j]==hub else -1,onward=downstream,
                                waves=1+sum(g>1800 for g in gaps),spacing=max(gaps)/H,
                                familiar=repeated/len(send),shared=cross/len(send),shops=retailers/len(ends),
                                reciprocal_group=len(send&ends)/len(send))
                    if details: evidence[j].update(hub=hub,received=received/unit,paid=paid/unit,covered=covered/unit)
                if details and cover>.55: groups['settlement',episode]=cover
    for (t,a),ids in clocks.items():
        if len(ids)==2 and amtcount[a]==2 and len({v for j in ids for v in (src[j],dst[j])})==4:
            ch={channels[j] for j in ids}
            if ch&CHANNEL_MOVE and ch&CHANNEL_OUT and a%unit:
                groups['coincidence',frozenset(ids)]=1.
    quality['limited']=len(limited)
    return f,dict(src=src,dst=dst,times=times,amounts=amounts,unit=unit,info=evidence,groups=groups,entries=entries,
                  limited=limited,quality=quality,inc=inc,out=out,channels=channels,clocks=clocks)
