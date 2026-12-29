"""Explicit research mode. This module never imports evaluation targets."""
from fusion11 import components,predict
from policy11 import protect,windows
from pathlib import Path
import numpy as np,json,csv,hashlib
def run(root):
    root=Path(root).resolve()
    cfg=json.loads(Path(__file__).with_name('research.json').read_bytes())
    assert cfg.pop('model')=='ensemble'
    for name in ['hack','synthfin','amlnet']:
        path=root/'00_base'/(name+'.npz')
        with path.open('rb') as f:assert hashlib.file_digest(f,'sha256').hexdigest()==path.with_suffix('.npz.sha256').read_text()
        with np.load(path) as raw:x=dict(raw)
        # These are the original source metadata, including optional city.
        with np.load(root.parent/'v10/data'/(name+'_events.npz')) as events:
            x['c']=events['c'][-len(x['s']):]
        pred=np.empty(len(x['s']))
        for ix in windows(x['w']):
            signals=components({k:x[k][ix] for k in 'srtac'})
            p=predict(signals)
            pred[ix]=.5*(p['BFNM']+p['trust'])
        out,_,_,priority,_=protect(x,pred,**cfg)
        target=root/'08_app';target.mkdir(exist_ok=True)
        with (target/(name+'.csv')).open('w',encoding='utf-8-sig',newline='') as out_file:
            writer=csv.writer(out_file);writer.writerow(['id','score','review','priority'])
            writer.writerows(zip(x['ids'],pred,out.astype(int),priority))
        print(name,out.sum(),flush=True)
