"""Portable experts. All model files and feature specifications are local."""
from pathlib import Path
import numpy as np
from signals11 import infer
from profile12 import profile,CLOCK,numeric
BASE=list(CLOCK)+['deviation','multiple','ewma','change','gap','rhythm','oddtime','new_share',
    'turn','peer_dev','peer_depth','sequence','out_ratio','balance_shift','absent','spend','context_shift',
    'inbound','hour','weekday','balance_use','surge','prior_in','ratio_in','familiar_peer','familiar_category','familiar_channel']
IDENTITY=['new_device','new_ip','new_geo','new_channel','new_category','new_peer','new_kind','oddtime','surge',
          'rhythm','absent','new_share','turn','familiar_device','familiar_geo','familiar_channel','confidence']
CONTEXT=['balance_use','balance_shift','context_shift','familiar_kind','familiar_category','familiar_currency',
         'familiar_channel','familiar_peer','new_peer','new_geo','new_channel','sequence','turn','ratio_in',
         'prior_in','inbound','weekday','hour','peer_dev','spend','surge','oddtime','multiple']
def matrix(z,keys):
    return np.column_stack([z[k] for k in keys]).astype('f')
def evidence(z):
    groups=np.column_stack([np.maximum(z['new_device'],z['new_ip']),z['new_geo'],
        np.maximum(z['new_channel'],z['new_category']),z['new_peer'],
        (z['oddtime']>1.5)|(z['surge']>=3)|(z['absent']>0)])
    multi=groups.sum(1)
    cls=(z['new_channel']+z['new_peer']+z['new_geo']+(z['surge']>2))
    ctx=matrix(z,CONTEXT)
    return np.column_stack((matrix(z,IDENTITY),multi,groups[:,0]*groups[:,1],multi*z['absent'])),np.column_stack((ctx,cls,cls*z['new_peer'],z['balance_use']*z['new_channel'])),multi
def specialist(z):
    i,c,multi=evidence(z)
    bi=infer('behavior12',matrix(z,BASE))
    pi=infer('identity12',i)
    pc=infer('context12',c)
    # Isolated novelty never provides high identity support by itself.
    return dict(behavior=bi,identity=np.minimum(pi,np.where(multi<2,.39,1)),context=pc)
def availability(z):
    party=z['owner_known']*z['time_known'];history=party*(z['day90']>0)
    attr=np.column_stack([z['known_'+k] for k in ['device','ip','geo','channel','category','peer','kind']])
    amount=z['amount_known']
    reliable=(history*(.25+.75*z['confidence']))
    return dict(behavior=party*amount*np.where(history>0,.4+.6*z['confidence'],.2*(z['peer_depth']>0)),
        identity=reliable*np.minimum(1,attr.sum(1)/3),
        context=party*(.25+.75*z['confidence'])*np.minimum(1,(attr.sum(1)+z['balance_known'])/3))
