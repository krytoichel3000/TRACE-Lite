"""One ledger at a time. Only events strictly before a timestamp enter its counters."""
from collections import Counter, defaultdict
from datetime import datetime
from itertools import groupby
from math import log, log1p
import numpy as np

COUNTS = ['sender_past_out','sender_past_in','receiver_past_out','receiver_past_in','pair_past']
PARTICIPANTS = ['sender_prior_payers','sender_repeat_share','receiver_prior_payers',
                'receiver_repeat_share','sender_seen_by_receiver']
PROFILE = ['receiver_past_in_out_ratio','receiver_past_unique_payer_share',
           'receiver_past_log_mean','receiver_past_return_share']
EXTRA = COUNTS + PARTICIPANTS + PROFILE

def histories(rows, columns=None):
    """The optional subset used at inference returns columns in model order."""
    cols = EXTRA if columns is None else columns
    ix = [EXTRA.index(n) for n in cols]
    out = np.empty((len(rows),len(cols)),dtype='float32')
    counts_only = all(n in COUNTS for n in cols)
    outgoing,incoming,edges,amount,returned = [Counter() for _ in range(5)]
    payers = defaultdict(set)
    times = [datetime.fromisoformat(t['timestamp']) for t in rows]
    key = times.__getitem__
    for _, group in groupby(sorted(range(len(rows)),key=key),key):
        pending = []
        for i in group:
            tx = rows[i]
            s,r = tx['sender_account'],tx['receiver_account']
            values = [log1p(outgoing[s]),log1p(incoming[s]),log1p(outgoing[r]),
                      log1p(incoming[r]),log1p(edges[s,r])]
            if not counts_only:
                us,ur = len(payers[s]),len(payers[r])
                values.extend([log1p(us),(incoming[s]-us)/max(1,incoming[s]),
                               log1p(ur),(incoming[r]-ur)/max(1,incoming[r]),int(s in payers[r]),
                               log((1+incoming[r])/(1+outgoing[r])),ur/max(1,incoming[r]),
                               log1p(amount[r]/(100_000_000*incoming[r])) if incoming[r] else -1,
                               returned[r]/max(1,outgoing[r])])
            out[i] = [values[j] for j in ix]
            # The return indicator is also frozen before any writes in this batch.
            pending.append((s,r,i,not counts_only and r in payers[s]))
        for s,r,i,was_payer in pending:
            outgoing[s] += 1
            incoming[r] += 1
            edges[s,r] += 1
            if not counts_only:
                payers[r].add(s)
                returned[s] += int(was_payer)
                whole,_,frac = rows[i]['amount'].partition('.')
                amount[r] += int(whole + frac.ljust(8,'0'))
    return out
