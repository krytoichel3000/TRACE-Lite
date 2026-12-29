"""A separate analyst queue. Never changes the transaction score."""
from collections import defaultdict
import numpy as np

def review_queue(groups,rows,meta,base,prior):
    queue=[]
    for g in groups:
        ids=sorted(g.ids,key=lambda i:(meta['times'][i],i))
        high=[i for i in ids if base[i]>=70]
        peak=int(max(base[ids]))
        recipients=set()
        votes=set()
        payouts=[]
        for j in g.outgoing:
            r=meta['dst'][j]
            recipients.add(r)
            cap=g.availability[j]
            if cap.whole and base[j]>=70:votes.add(r)
            payouts.append(dict(index=j,recipient=r,prior_payers=int(prior[j]),
                before_units=cap.reserve,batch_units=cap.batch,possible_batch_units=cap.possible,
                fully_covered=cap.whole,earlier_inputs=sum(meta['times'][i]<meta['times'][j] for i in g.incoming)))
        queue.append(dict(episode_id=g.key,hub=g.hub,indices=ids,inputs=list(g.incoming),
            payouts=payouts,overlap=g.overlap,limited=g.limited,unique_recipients=len(recipients),
            active=bool(high),alert_indices=high,base_max=peak,supported_recipients=len(votes),
            unit=g.unit,received_units=g.received,paid_units=g.paid,possible_units=g.covered,cover=g.cover,
            alternative='Совместная покупка, возврат расходов или оплата поставщикам.',
            limitation='Начальный остаток неизвестен. Порядок и суммы не устанавливают источник денег.'))
    queue.sort(key=lambda ep:(-ep['base_max'],-ep['supported_recipients'],-ep['cover'],min(ep['indices']),ep['indices']))
    for rank,ep in enumerate(queue,1):ep['rank']=rank
    return queue
