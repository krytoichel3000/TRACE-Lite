"""Run in the same environment as check_demo.py. Never write to results.csv."""
import csv
import io
import unittest
from pathlib import Path
from analysis12 import assess
from scenario import simulate

class TestScenario(unittest.TestCase):
    def test_replay(self):
        root=Path(__file__).parent
        raw=(root/'transactions.csv').read_bytes()
        original=assess(raw)
        records=list(csv.DictReader(io.StringIO(raw.decode('utf-8-sig'))))
        for tx,amount in [('T000552','20000'),('T000001','523.78')]:
            i=next(i for i,r in enumerate(records) if r['transaction_id']==tx)
            result=simulate(raw,str(i),amount)
            stream=io.StringIO(newline='')
            writer=csv.DictWriter(stream,fieldnames=records[0].keys(),lineterminator='\n')
            writer.writeheader()
            writer.writerows(dict(r,amount=amount) if j==i else r for j,r in enumerate(records))
            answer=assess(stream.getvalue().encode())['rows'][i]
            self.assertEqual(result,{k:answer[k] for k in result})
            print(tx,original['rows'][i]['risk_score'],'->',result['risk_score'])
        self.assertEqual(original,assess(raw))
        self.assertEqual(original['csv'].encode(),(root/'results.csv').read_bytes())
        for pos,amount in [('0',''),('0','-1'),('0','0'),('0','1e5'),('1','1.000000000'),('-1','5'),('1000','5')]:
            with self.assertRaises(ValueError):
                simulate(raw,pos,amount)

if __name__=='__main__':
    unittest.main()
