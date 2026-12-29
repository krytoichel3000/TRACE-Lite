"""TRACE Lite. Local-only analyst view. No data is persisted by the HTTP server."""
from pathlib import Path
import csv,io,itertools,json,sys,os
from collections import defaultdict,deque
from datetime import datetime
from decimal import Decimal
from http.server import BaseHTTPRequestHandler,HTTPServer
import numpy as np
HERE=Path(__file__).resolve().parent
ENGINE=HERE/'engine' if (HERE/'engine').is_dir() else HERE.parent/'TRACE_v8'
sys.path.insert(0,str(ENGINE))
from analysis_core import analyze,level,export,LIMIT_BYTES
from review_v8 import QUEUE
from decision import decide,points
EXAMPLE=HERE/'transactions.csv' if (HERE/'transactions.csv').exists() else ENGINE/'transactions.csv'
def movement(rows):
    before=defaultdict(deque);res=[Decimal(r['amount']) for r in rows];amt=res.copy()
    times=[datetime.fromisoformat(r['timestamp']) for r in rows]
    n=len(rows);flow=np.zeros((n,10),np.float32);links=[[] for _ in rows]
    for time,batch in itertools.groupby(sorted(range(n),key=times.__getitem__),key=times.__getitem__):
        items=list(batch)
        for i in items:
            need=amt[i];queue=before[rows[i]['sender_account']]
            while queue and need>0:
                j=queue[0];lag=(time-times[j]).total_seconds()
                if lag>604800:queue.popleft();continue
                used=min(res[j],need);need-=used;res[j]-=used
                if res[j]<=0:queue.popleft()
                frac=float(used/amt[i]);back=float(used/amt[j]);refund=rows[i]['receiver_account']==rows[j]['sender_account']
                flow[i,1]+=frac;flow[i,2]+=1;flow[i,4]+=frac*refund
                flow[j,5]+=back;flow[j,6]+=1;flow[j,8]+=back*refund
                links[i].append(dict(index=j,direction='in',amount=str(used),hours=round(lag/3600,3)))
                links[j].append(dict(index=i,direction='out',amount=str(used),hours=round(lag/3600,3)))
        for i in items:before[rows[i]['receiver_account']].append(i)
    return flow,links
def legacy(raw):
    if len(raw)>LIMIT_BYTES:raise ValueError('Файл больше 12 МБ.')
    head=next(csv.reader(io.StringIO(raw.decode('utf-8-sig'))),[])
    if any('currency' in k.lower() or 'валют' in k.lower() for k in head):raise ValueError('Требуется отдельная выписка в одной валюте без валютных полей.')
    obj=analyze(raw,partial=True,profile=QUEUE)
    rows=obj['rows'];base=np.array([r['risk_score'] for r in rows])/100
    if any(r[k].startswith(('=','+','-','@')) or any(c in r[k] for c in '\r\n\t') for r in rows for k in ['transaction_id','sender_account','receiver_account']):
        raise ValueError('Укажите безопасные буквенно-цифровые идентификаторы.')
    prob=np.array([r['scoring']['model_p'] for r in rows])
    covered=np.zeros(len(rows),bool)
    for ep in obj['queue']:covered[ep['indices']]=True
    k=int(sum(base>=.7));flow,links=movement(rows)
    q=decide(base,prob,k,covered,flow);sc=points(base,q,k)
    return obj,sc
