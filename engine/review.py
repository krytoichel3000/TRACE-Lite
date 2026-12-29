"""Optional retrospective review of selected deposits. No refit and no cross-file state."""
from statistics import median
from math import fsum
import numpy as np
from lab.history_base import histories
from lab.settle import select_groups

ROUTE=('chain','cycle','split','fork','relay','before','after')

def direction(rows,f,meta,p,pairs):
    """Read previous payers at each payout, then revisit the group's unambiguous deposits."""
    prior=histories(rows,['receiver_prior_payers'])[:,0]
    known=np.rint(np.expm1(prior))>=3
    out=p.copy()
    reasons={}
    for members,credits,debits in select_groups(f,meta):
        incoming=[float(p[j]) for j in credits]
        typical=median(incoming)
        low=typical-3*median(abs(a-typical) for a in incoming)
        payments=sorted(float(p[j]) for j in debits)
        count=len(payments)
        frequent=sum(int(known[j]) for j in debits)
        sample=payments[1:] if count>=3 else payments
        center=fsum(sample)/len(sample)
        for i in members:
            if (i in meta['entries'] or pairs[i] or f[i]['card_gap']<=1 or
                any(f[i][key]>0 for key in ROUTE)):
                continue
            this=float(p[i])
            increase=(this<center and this>=low and count>=2 and payments[-2]>this and 2*frequent<=count)
            decrease=this>center and 2*frequent>=count
            if not (increase or decrease): continue
            value=.5*(this+center)
            if value==this: continue
            out[i]=value
            reasons[i]=dict(transfer_count=count,frequent=frequent,payout_indices=list(debits),
                            higher=sum(a>this for a in payments),input_value=this,payout_value=center,
                            adjusted_value=value,omitted_lowest=count>=3,raised=bool(increase))
    return out,reasons
