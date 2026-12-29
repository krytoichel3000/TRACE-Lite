"""Retrospective evidence for previously selected v5 contributions. No new search windows.

A flow upper bound is not attribution. Unknown opening balances allow zero participation
of any deposit. Only whole, strictly later payment batches may be used as context.
"""
from collections import Counter,defaultdict
from dataclasses import dataclass
from statistics import median
from math import fsum
import numpy as np
from lab.history_base import histories
from lab.settle import select_groups
from review import ROUTE

TEMPORAL='direction_temporal'
UNIQUE='direction_temporal_unique'
GUARD='direction_temporal_guard'
QUEUE='episode_review'
NEW=(TEMPORAL,UNIQUE,GUARD,QUEUE)

@dataclass(frozen=True)
class Availability:
    # All fields below refer to amounts, not to the number of transactions.
    preceding:int
    reserve:int
    batch:int
    possible:int
    @property
    def whole(self):return self.possible==self.batch

@dataclass(frozen=True)
class Settlement:
    key:str
    hub:str
    incoming:tuple
    outgoing:tuple
    members:tuple
    overlap:bool
    limited:bool
    unit:int
    received:int
    paid:int
    covered:int
    availability:dict
    @property
    def cover(self):return self.covered/max(self.paid,self.received)
    @property
    def ids(self):return self.incoming+self.outgoing

def available(incoming,outgoing,times,amounts):
    """Greedy maximum *total* from visible credits, spending once per timestamp.

    Equal-time debits are a single request. A partial batch receives no individual
    assignment, even when filling one debit first would be feasible.
    """
    events=defaultdict(lambda:[0,[]])
    for i in incoming:events[times[i]][0]+=amounts[i]
    for j in outgoing:events[times[j]][1].append(j)
    received=reserve=paid=covered=0
    limits={}
    for t in sorted(events):
        credit,debits=events[t]
        if debits:
            demand=sum(amounts[j] for j in debits)
            used=min(reserve,demand)
            cap=Availability(received,reserve,demand,used)
            limits.update((j,cap) for j in debits)
            paid+=demand
            covered+=used
            reserve-=used
        received+=credit
        reserve+=credit
    assert 0<=covered<=min(paid,received) and reserve==received-covered
    return received,paid,covered,limits

def settlements(f,m):
    """Retain all recognized groups, even groups without eligible contributions."""
    chosen={(frozenset(ins+outs)):tuple(members) for members,ins,outs in select_groups(f,m)}
    keys=[ids for kind,ids in m['groups'] if kind=='settlement']
    occurrence=Counter(i for ids in keys for i in ids)
    out=[]
    for ids in sorted(keys,key=lambda x:tuple(sorted(x))):
        # The common account can be determined from at least three distinct payers.
        common=None
        for i in ids:
            ends={m['src'][i],m['dst'][i]}
            common=ends if common is None else common & ends
        if not common or len(common)!=1:continue
        hub=next(iter(common))
        order=sorted(ids,key=lambda i:(m['times'][i],i))
        ins=tuple(i for i in order if m['dst'][i]==hub and m['src'][i]!=hub)
        outs=tuple(i for i in order if m['src'][i]==hub and m['dst'][i]!=hub)
        if not ins or not outs:continue
        overlap=any(occurrence[i]>1 for i in ids)
        limited=bool(ids & m['limited']) or len(ins)+len(outs)!=len(ids)
        sums=available(ins,outs,m['times'],m['amounts'])
        out.append(Settlement(f'E{len(out)+1:04d}',hub,ins,outs,chosen.get(ids,()),
                         overlap,limited,m['unit'],*sums))
    return out

def prior_counts(rows):
    values=histories(rows,['receiver_prior_payers'])[:,0]
    return np.rint(np.expm1(values)).astype('int32')

def protected(i,f,m,pairs):
    return bool(i in m['entries'] or pairs[i] or f[i]['card_gap']<=1 or
                any(f[i][key]>0 for key in ROUTE))

def payment_fact(j,rows,m,prior,p,episode):
    tx=rows[j]
    cap=episode.availability[j]
    n=int(prior[j])
    return dict(index=j,id=tx['transaction_id'],time=tx['timestamp'],amount=tx['amount'],
                recipient=m['dst'][j],prior_payers=n,model_p=float(p[j]),
                history='unknown' if n==0 else ('broad' if n>=3 else 'limited'),
                preceding_units=cap.preceding,reserve_units=cap.reserve,batch_units=cap.batch,
                possible_batch_units=cap.possible,fully_covered=cap.whole)

def consider(i,g,rows,m,p,prior,lower,unique,blocked):
    start=m['times'][i]
    by_receiver=defaultdict(list)
    included=[]
    excluded=[]
    partial=False
    later_amount=0
    for j in g.outgoing:
        fact=payment_fact(j,rows,m,prior,p,g)
        if m['times'][j]<=start:
            excluded.append(dict(fact,reason='not_later'))
            continue
        later_amount+=m['amounts'][j]
        if not g.availability[j].whole:
            partial=True
            excluded.append(dict(fact,reason='partial_batch'))
            continue
        included.append(fact)
        by_receiver[m['dst'][j]].append(j)
    selected=[a['index'] for a in included]
    amount=sum(m['amounts'][j] for j in selected)
    reps=[]
    for recipient,js in by_receiver.items():
        reps.append(dict(recipient=recipient,prior_payers=int(prior[js[0]]),
                   model_p=median(float(p[j]) for j in js),payments=len(js),
                   amount_units=sum(m['amounts'][j] for j in js)))
    votes=reps if unique else included
    broad=sum(v['prior_payers']>=3 for v in votes)
    unknown=sum(v['prior_payers']==0 for v in votes)
    values=sorted(v['model_p'] for v in votes)
    omit=not unique and len(values)>=3
    kept=values[1:] if omit else values
    center=fsum(kept)/len(kept) if kept else None
    # A tie at the discarded minimum is symmetric. No index is chosen to break it.
    if omit:
        nmin=values.count(values[0])
        for item in included:
            if item['model_p']==values[0]:
                item['omitted_weight']=1/nmin
                item['omitted_reason']='one_minimum_from_mean'
    base=float(p[i])
    greater=sum(x>base for x in values)
    data=dict(episode_id=g.key,model_p=base,input_value=base,p_support=center,payout_value=center,
              lower_gate=lower,recipient_mode=unique,payouts=included,payout_indices=selected,
              excluded=excluded,frequent=broad,unknown=unknown,higher=greater,transfer_count=len(selected),
              vote_count=len(votes),omitted_lowest=omit,recipients=reps,unique_recipients=len(reps),
              unique_times=len({m['times'][j] for j in selected}),unit=g.unit,eligible_units=amount,
              largest_recipient_share=max((x['amount_units'] for x in reps),default=0)/max(amount,1),
              repeated_payments=len(included)-len(reps),partial=partial,unknown_opening_balance=True,
              guaranteed_units=0,possible_upper_units=min(m['amounts'][i],later_amount),
              guard=False,overlap=g.overlap,limited=g.limited)
    if blocked:reason='independent_evidence'
    elif g.overlap:reason='overlap'
    elif g.limited:reason='limited'
    elif not selected:reason='no_eligible_payout'
    elif amount<m['amounts'][i]:reason='shortfall'
    elif unique and partial:reason='partial_batch'
    elif unique and len(reps)<2:reason='one_recipient'
    elif unique and unknown:reason='unknown_history'
    elif center>base>=lower and greater>=2 and broad*2<=len(votes):reason='increase'
    elif base>center and broad*2>=len(votes):reason='decrease'
    else:reason='insufficient_support'
    corrected=.5*(base+center) if reason in ('increase','decrease') else base
    data.update(reason=reason,raised=corrected>base,adjusted_value=corrected,corrected_p=corrected)
    return corrected,data

def revise(rows,f,m,p,pairs,profile,groups,prior):
    if profile not in (TEMPORAL,UNIQUE,GUARD):raise ValueError(profile)
    updated=p.copy()
    details={}
    for g in groups:
        if not g.members:continue
        own=[float(p[i]) for i in g.incoming]
        typical=median(own)
        lower=typical-3*median(abs(x-typical) for x in own)
        for i in g.members:
            assert i not in details
            updated[i],details[i]=consider(i,g,rows,m,p,prior,lower,profile!=TEMPORAL,protected(i,f,m,pairs))
    return updated,details

def restore_last(groups,p,q,original,after,details,legacy=False):
    """Guard against disappearance after all floors and rounding. No true incident IDs."""
    restore=set()
    for g in groups:
        ids=list(g.members if legacy else g.incoming)
        if not ids:continue
        maximum=max(original[ids])
        if maximum>=70 and max(after[ids])<70:
            restore.update(i for i in ids if original[i]==maximum)
    for i in sorted(restore):
        q[i]=p[i]
        details[i].update(guard=True,proposal_p=details[i]['adjusted_value'],
                          corrected_p=float(p[i]),adjusted_value=float(p[i]),reason='last_alert_guard')
    return restore
