"""Verify demo evidence for pages 2 and 3. Does not modify scores or weights."""
import os
os.environ.setdefault('OMP_NUM_THREADS','1')
from datetime import datetime
from analysis12 import assess
from legacy11 import EXAMPLE
from rank11 import score

def check():
    raw=EXAMPLE.read_bytes()
    data=assess(raw)
    rows=data['rows']
    path=next(p for p in data['paths'] if rows[p[0]]['transaction_id']=='T000552')
    first=rows[path[0]]
    _,_,z,trace,_,internal=score(raw)
    assert [rows[i]['transaction_id'] for i in path]==['T000552','T000554','T000555','T000556','T000558']
    ts=[datetime.fromisoformat(rows[i]['timestamp']) for i in path]
    assert (ts[1]-ts[0]).total_seconds()==965 and (ts[-1]-ts[0]).total_seconds()==4988
    for i,j in zip(path,path[1:]):
        used=trace['b'][(trace['i']==i)&(trace['j']==j)].sum()
        print(rows[i]['transaction_id'],rows[j]['transaction_id'],round(used,2))
        assert abs(used-float(rows[j]['amount']))<1e-6
        assert trace['b'][trace['i']==i].sum()<=float(rows[i]['amount'])+1e-6
    shares=[round(z['F'][key][path[0]]*100,2) for key in ('exit','next2','next3','next4')]
    assert shares==[94.58,92.04,88.35,83.5]
    parts=first['contribution']
    assert round(parts['Flow'],2)==2.07 and abs(sum(parts.values())-internal[path[0]])<1e-5
    assert first['legacy']==first['risk_score']==98
    print('Flow shares',list(map(float,shares)),'group',parts['Flow'],'internal',first['internal'])
if __name__=='__main__':check()
