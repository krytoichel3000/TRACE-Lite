"""Offline reconstruction of decisions only. Targets remain in the evaluator."""
import hashlib,csv,json
from pathlib import Path
import numpy as np
from review12 import review,groups
from adaptive12 import decide12
from profile12 import profile
def get(f,keys):
    with f.open('rb') as stream:
        if hashlib.file_digest(stream,'sha256').hexdigest()!=f.with_suffix('.npz.sha256').read_text('ascii'):raise ValueError(str(f))
    with np.load(f,allow_pickle=False) as raw:return {k:raw[k] for k in keys}
def run(root):
    root=Path(root).resolve();target=root/'12_app';target.mkdir(exist_ok=True)
    for n in ['hack','synthfin','amlnet']:
        base=get(root/f'00_base/{n}.npz',['ten','donor'] if n=='hack' else ['ten'])
        earlier=get(root.parent/f'v11/00_base/{n}.npz',['ids','w']+(['anchor','dual','eligible','citygap'] if n=='hack' else []))
        w=earlier['w'];m=base['ten'];e=m.copy()
        if n=='hack':
            x=get(root/'data/hack.npz',['s','r','a','t','geo','channel','w'])
            assert np.array_equal(x['w'],w)
            p={k:np.zeros(len(w)) for k in ['N','BFNM','stack','v11']}
            for j in groups((w-w.min())//30):
                z=profile({k:v[j] for k,v in x.items()})
                for i in groups(w[j]):
                    u=j[i]
                    values=decide12({k:v[u] for k,v in x.items()},{k:v[i] for k,v in z.items()})
                    for k in p:p[k][u]=values[k]
            previous=get(root/'adaptive/hack.npz',list(p))
            drift={k:float(np.max(abs(p[k]-previous[k]))) for k in p}
            (target/'parity.json').write_text(json.dumps(drift))
            print(drift,flush=True)
            cfg=json.loads(Path(__file__).with_name('policy12.json').read_bytes())
            m=review(earlier,base,p,**cfg)[0]
            for i in groups((w-w.min())//10):
                e[i]=False
                e[i[np.argsort(-p['v11'][i],kind='stable')[:int(base['ten'][i].sum())]]]=True
        active=m|e|base['ten']
        with (target/(n+'.csv')).open('w',encoding='utf-8-sig',newline='') as f:
            writer=csv.writer(f);writer.writerow(['transaction_id','prior','conservative','exploratory'])
            writer.writerows(zip(earlier['ids'][active],base['ten'][active].astype(int),m[active].astype(int),e[active].astype(int)))
        print(n,int(m.sum()),int(e.sum()),flush=True)
