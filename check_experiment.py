"""Verify the presentation totals from anonymous aggregate counts, without rescoring."""
import csv
from pathlib import Path
with open(Path(__file__).resolve().parent/'docs/experiment.csv',encoding='utf8') as f:
    rows=[{key:int(v) for key,v in r.items()} for r in csv.DictReader(f)]
assert [r['seed'] for r in rows]==[1,2,3,4]
for r in rows:
    assert r['k']==(r['n']+19)//20
    assert r['reserve']==r['consensus']+r['added']-r['lost']
s={key:sum(r[key] for r in rows) for key in rows[0] if key!='seed'}
assert [s[k] for k in ('k','targets','consensus','reserve','added','lost')]==[39875,3988,1470,2220,847,97]
print(s, 'relative TP change',format(s['reserve']/s['consensus']-1,'+.2%'))
