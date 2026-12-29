"""Local acceptance checks. No network connection required."""
import csv,io,hashlib,json
from app import assess,EXAMPLE,HERE,level
from flow11 import flow
import numpy as np
def test():
    raw=EXAMPLE.read_bytes();obj=assess(raw)
    assert len(obj['rows'])==1000 and len(obj['accounts'])==205 and float(obj['total'])==52570190
    x=list(csv.DictReader(io.StringIO(raw.decode('utf-8-sig'))))
    rows=obj['rows'];external=list(csv.DictReader(io.StringIO(obj['csv'])))
    assert list(external[0])==['transaction_id','risk_score']
    assert len(set(r['transaction_id'] for r in external))==len(rows)==len(external)
    for before,r,out in zip(x,rows,external):
        assert before['transaction_id']==r['transaction_id']==out['transaction_id']
        assert type(r['risk_score'])==int and r['risk_score']==int(out['risk_score'])
        assert all(0<=r[k]<=100 for k in ['flow','network','memory','risk_score','confidence'])
        assert all(0<=r[k]<=100 for k in ['before','after'])
    for item,col in [(rows,'risk_score'),(obj['accounts'],'score')]:
        for r in item:
            assert r['level']==level(r[col]) and 1<=len(r['reasons'])<=3 and all(r['reasons'])
    assert obj['csv'].encode()==(HERE/'results.csv').read_bytes()
    chains=[]
    for path in obj['paths']:
        chain=[rows[i] for i in path]
        if all(a['receiver_account']==b['sender_account'] and a['timestamp']<b['timestamp'] for a,b in zip(chain,chain[1:])):
            chains.append([r['transaction_id'] for r in chain])
    longest=max(chains,key=len);assert len(longest)>=3
    header,first=raw.splitlines()[:2]
    invalid=[b'',b'foo\n123',header+b'\n'+first+b'\n'+first,header+b'\nX,2020-01-01 12:00,S,R,-2,x,c,1',
             header+b'\nX,2020-01-43 12:00,S,R,2,x,c,1',header+b',currency\n'+first+b',']
    for item in invalid:
        try:assess(item)
        except ValueError:continue
        raise AssertionError('invalid CSV accepted')
    for mode in ['fifo','match','proportional']:
        s=np.array([0,1,1,1,2,3]);r=np.array([1,2,3,4,5,5]);t=np.array([1,2,2,3,4,4]);a=np.array([100,70,60,10,70,60],float)
        d={};f=flow(s,r,t,a,mode=mode,details=d)
        assert np.isclose(d['b'][d['i']==0].sum(),100) and f['rejoin'][0]==1
        assert f['funded'][3]==0 and f['split'][0]==2
        assert flow(s,r,np.zeros_like(t),a,mode=mode)['funded'].sum()==0
    return dict(transactions=len(rows),accounts=len(obj['accounts']),total=obj['total'],alerts=obj['alerts'],
        chains=len(chains),path_fragments=len(obj['paths']),example=longest,invalid_rejected=len(invalid),
        changed_scores=sum(r['risk_score']!=r['legacy'] for r in rows),
        changed_level=sum(level(r['legacy'])!=r['level'] for r in rows),sha256=hashlib.sha256(raw).hexdigest())
if __name__=='__main__':print(json.dumps(test()))
