"""Acceptance tests with network forbidden. The API boundary uses artificial fixtures only."""
import copy,csv,hashlib,http.client,io,json,os,socket,sys,threading,unittest
from pathlib import Path
from unittest.mock import patch
from datetime import datetime
from decimal import Decimal
from app import Handler,Server,EXAMPLE,assess
from ai_analyst import evidence,investigate,probes
from gemini_gateway import Gemini,MODEL,HOST,PATH,Issue,build_request,validate,take_environment
TEST_SECRET="test-only-"+("x"*19)

def fixture(obj,finish="STOP",version=MODEL):
    return json.dumps({"modelVersion":version,"candidates":[{"finishReason":finish,
            "content":{"parts":[{"text":json.dumps(obj)}]}}]}).encode()

class FakeResponse:
    status=200
    def __init__(self,body): self.body=body
    def read(self,n):return self.body[:n]

class Acceptance(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.raw=EXAMPLE.read_bytes()
        cls.data=assess(cls.raw)
        cls.before=copy.deepcopy(cls.data)
        cls.rows=list(csv.DictReader(io.StringIO(cls.raw.decode("utf-8-sig"))))
        cls.pos=next(i for i,r in enumerate(cls.rows) if r["transaction_id"]=="T000552")
        cls.ev=evidence(cls.data,cls.pos,"risk")

    def test_all_scores_routes_and_offline(self):
        saved=(EXAMPLE.parent/"results.csv").read_bytes()
        self.assertEqual(self.data["csv"].encode(),saved)
        self.assertEqual(hashlib.sha256(saved).hexdigest(),"cf7b3d8a6705a65a185f7e1975a1799510ad7fc77fb1ba7ea6d99c80dd3de2cd")
        official=list(csv.DictReader(io.StringIO(saved.decode())))
        self.assertEqual(list(official[0]),["transaction_id","risk_score"])
        self.assertEqual(len(set(x["transaction_id"] for x in official)),1000)
        original={r["transaction_id"]:r for r in self.rows}
        with patch("socket.create_connection",side_effect=AssertionError("no network permitted")) as network:
            for i,(r,target) in enumerate(zip(self.rows,official,strict=True)):
                a=investigate(self.data,i,"report",Gemini(TEST_SECRET))
                self.assertEqual((a["id"],a["risk"],a["source"]),(r["transaction_id"],int(target["risk_score"]),"local"))
                self.assertEqual(a["reasons"],self.data["rows"][i]["reasons"])
                self.assertTrue(all(a[k] for k in ["check","hypothesis","alternative","limits","decision"]))
                for j,step in enumerate(a["steps"]):
                    source=original[step["transaction_id"]]
                    for k in ("sender_account","receiver_account","timestamp","amount"):
                        self.assertEqual(step[k],source[k])
                    if j:
                        prev=a["steps"][j-1]
                        self.assertEqual(prev["receiver_account"],step["sender_account"])
                        self.assertGreater(step["seconds"],0)
                        self.assertEqual(step["seconds"],(datetime.fromisoformat(step["timestamp"])-datetime.fromisoformat(prev["timestamp"])).total_seconds())
            network.assert_not_called()
        self.assertEqual(self.data,self.before)
        print("1000 reports verified offline, zero score mismatches")

    def test_investigation(self):
        report=investigate(self.data,self.pos,"route",Gemini())
        self.assertEqual(report["risk"],98)
        self.assertEqual([s["transaction_id"] for s in report["steps"]],["T000552","T000554","T000555","T000556","T000558"])
        self.assertEqual([Decimal(s["amount"]) for s in report["steps"]],[683000,646000,628600,603400,570300])
        self.assertEqual([s["seconds"] for s in report["steps"]],[None,965,1038,1290,1695])
        self.assertIn("94,58%",report["summary"])
        self.assertIn("1 ч 23 мин 08 с",report["summary"])
        self.assertEqual(sum(s["seconds"] or 0 for s in report["steps"]),4988)
        unknown=investigate(self.data,self.pos,"unknown",Gemini())
        self.assertIn("недостаточно",unknown["answer"])
        with self.assertRaises(ValueError):
            evidence(self.data,-1,"report")

    def test_incomplete(self):
        obj=assess(b"transaction_id,timestamp,sender_account,receiver_account,amount\nX,2026-01-01 10:00:00,A,,100\n",True)
        answer=investigate(obj,0,"risk",Gemini(TEST_SECRET),external=True,consent=True)
        self.assertTrue(answer["insufficient"]);self.assertEqual(answer["source"],"local")

    def test_only_closed_categories(self):
        ev=self.ev
        self.assertEqual(set(ev["features"]),{"focus","risk","flow","network","memory","matched_share","route","inbound_diversity","history"})
        encoded=build_request(ev["features"],ev["options"]).decode()
        for name in ("ACC0054","T000552","683000","2026-11","19:14","city","device_id","transaction_id","csv",TEST_SECRET):
            self.assertNotIn(name,encoded)
        selected={k:v[0] for k,v in ev["options"].items()}
        self.assertEqual(validate(fixture(selected),ev["options"]),selected)
        for broken in [dict(selected,check="ACC5555 sent 999"),dict(selected,amount=123),dict(selected,lead=[]),{},dict(selected,hypothesis="collection")]:
            with self.assertRaises(Issue):
                validate(fixture(broken),ev["options"])
        for bad in [fixture(selected,"MAX_TOKENS"),fixture(selected,version="other")]:
            with self.assertRaises(Issue):validate(bad,ev["options"])

    def test_local_first_and_consent(self):
        with patch("gemini_gateway.request_once") as call:
            for args in ({},{"external":True},{"external":True,"consent":True,"raw":b"private"}):
                a=investigate(self.data,self.pos,"risk",Gemini(TEST_SECRET),**args)
                self.assertEqual(a["source"],"local")
            res=investigate(self.data,self.pos,"risk",Gemini(),external=True,consent=True,raw=self.raw)
            self.assertIn("Ключ",res["notice"]);call.assert_not_called()
        with patch.dict(os.environ,{"GEMINI_API_KEY":TEST_SECRET}):
            self.assertEqual(take_environment(),TEST_SECRET)
            self.assertNotIn("GEMINI_API_KEY",os.environ)

    def test_sanitized_transport_and_synthetic_probes(self):
        with patch("gemini_gateway.http.client.HTTPSConnection") as connection:
            c=connection.return_value
            def reply():
                args,kwargs=c.request.call_args
                self.assertEqual(args,("POST",PATH))
                self.assertNotIn(TEST_SECRET,PATH)
                self.assertEqual(kwargs["headers"]["x-goog-api-key"],TEST_SECRET)
                schema=json.loads(kwargs["body"])["generationConfig"]["responseJsonSchema"]
                return FakeResponse(fixture({k:v["enum"][0] for k,v in schema["properties"].items()}))
            c.getresponse.side_effect=reply
            self.assertEqual(len(list(probes(Gemini(TEST_SECRET)))),2)
            self.assertEqual(connection.call_args.args[0],HOST)
            self.assertEqual(c.request.call_count,2)
            print("Two mock fixtures, no Google requests")

    def test_recorded_choices_offline(self):
        # The selections came from the two real checks. The HTTP envelope here is a fixture.
        sample=json.loads((EXAMPLE.parent/"docs/gemini_examples.json").read_bytes())
        self.assertEqual(sample["model"],MODEL)
        self.assertEqual([v["test"] for v in sample["checks"]],["route","network"])
        with patch("gemini_gateway.http.client.HTTPSConnection") as http:
            http.return_value.getresponse.side_effect=[
                FakeResponse(fixture(v["result"])) for v in sample["checks"]]
            answers=list(probes(Gemini(TEST_SECRET)))
        self.assertEqual([{k:v[k] for k in ("test","result")} for v in answers],sample["checks"])

    def test_rate_limiter(self):
        client=Gemini(TEST_SECRET)
        with patch("gemini_gateway.request_once",side_effect=Issue("limit")) as req:
            for _ in range(2):
                a=investigate(self.data,self.pos,"risk",client,external=True,consent=True,raw=self.raw)
                self.assertEqual(a["source"],"local")
                self.assertIn("Лимит",a["notice"])
            self.assertEqual(req.call_count,1)
            self.assertFalse(client.verified)

    def test_independent_numeric_facts(self):
        from statistics import median
        from decimal import ROUND_HALF_UP
        def visible(x):
            return format(Decimal(x),"f").replace(".",",")
        by_sender={}
        payers={}
        payees={}
        for r in self.rows:
            a,b=r["sender_account"],r["receiver_account"]
            by_sender.setdefault(a,[]).append(r)
            payers.setdefault(b,set()).add(a)
            payees.setdefault(a,set()).add(b)
        for i,r in enumerate(self.rows):
            a,b=r["sender_account"],r["receiver_account"]
            prev=[x for x in by_sender[a] if x["timestamp"]<r["timestamp"]]
            ev=evidence(self.data,i,"report")
            facts={k:v.replace("\u202f","") for k,v in ev["facts"].items()}
            self.assertIn("сумма "+visible(r["amount"])+", время "+r["timestamp"]+".",facts["score"])
            self.assertIn(f"у получателя — {len(payers[b])}.",facts["network"])
            self.assertIn(f"у отправителя — {len(payees[a])}.",facts["network"])
            self.assertIn(f"в выписке — {len(prev)}.",facts["memory"])
            for key in ("flow","network","memory"):
                self.assertIn(visible(str(self.data["rows"][i][key]))+" из 100",facts[key])
            if prev:
                base=median(Decimal(x["amount"]) for x in prev)
                ratio=(Decimal(r["amount"])/base).quantize(Decimal(".01"),rounding=ROUND_HALF_UP)
                self.assertIn("— "+visible(base)+".",facts["amount"])
                self.assertIn("величине — "+visible(ratio)+".",facts["amount"])
            else:
                self.assertIn("Нет предыдущих",facts["amount"])
            if ev["steps"]:
                first,second=ev["steps"][:2]
                ratio=(Decimal(second["amount"])*100/Decimal(first["amount"])).quantize(Decimal(".01"),rounding=ROUND_HALF_UP)
                self.assertIn(visible(ratio)+"%",ev["summary"].replace("\u202f",""))

    def test_failed_transport(self):
        cases=[(401,"key"),(403,"denied"),(404,"model"),(429,"limit"),(503,"service"),(400,"request"),(302,"service"),(200,"invalid")]
        for status,code in cases:
            with patch("gemini_gateway.http.client.HTTPSConnection") as connection:
                r=FakeResponse(TEST_SECRET.encode());r.status=status
                connection.return_value.getresponse.return_value=r
                client=Gemini(TEST_SECRET)
                with self.assertRaises(Issue) as issue:client.choose(self.ev["features"],self.ev["options"])
                self.assertEqual(issue.exception.code,code)
                self.assertNotIn(TEST_SECRET,str(issue.exception));self.assertFalse(client.verified)
        for error in [TimeoutError(TEST_SECRET),OSError(TEST_SECRET)]:
            with patch("gemini_gateway.http.client.HTTPSConnection",side_effect=error):
                a=investigate(self.data,self.pos,"report",Gemini(TEST_SECRET),external=True,consent=True,raw=self.raw)
                self.assertEqual(a["source"],"local");self.assertNotIn(TEST_SECRET,str(a))
                self.assertTrue(a["notice"])

    def test_loopback_boundary(self):
        with Server(("127.0.0.1",0),Handler) as srv:
            srv.gemini=Gemini(TEST_SECRET)
            thread=threading.Thread(target=srv.serve_forever,daemon=True);thread.start()
            try:
                def submit(origin,body=b"",extra=None):
                    headers={"Origin":origin,"X-Trace-Action":"analyst","X-Trace-Mode":"external","X-Trace-Input":"demo","X-Index":str(self.pos),"X-Trace-Focus":"risk"}
                    headers.update(extra or {})
                    conn=http.client.HTTPConnection("127.0.0.1",srv.server_port,timeout=30)
                    conn.request("POST","/ai/analyst",body,headers)
                    r=conn.getresponse();b=r.read();conn.close()
                    self.assertNotIn(TEST_SECRET.encode(),b)
                    return r.status,json.loads(b)
                origin=f"http://127.0.0.1:{srv.server_port}"
                with patch("gemini_gateway.request_once") as call:
                    self.assertEqual(submit("https://untrusted.invalid")[0],403)
                    self.assertEqual(submit(origin,extra={"Host":"untrusted.invalid"})[0],403)
                    self.assertEqual(submit(origin)[1]["source"],"local")
                    res=submit(origin,self.raw,{"X-Trace-Input":"upload","X-Trace-Consent":"one-free-tier-request"})
                    self.assertEqual(res[1]["source"],"local")
                    call.assert_not_called()
                    # One approved request, with an in-memory test double. Consent is never sticky.
                    call.return_value={k:options[0] for k,options in self.ev["options"].items()}
                    answer=submit(origin,extra={"X-Trace-Consent":"one-free-tier-request"})[1]
                    self.assertEqual((answer["source"],answer["risk"],answer["id"]),("gemini",98,"T000552"))
                    self.assertEqual(answer["steps"],self.ev["steps"])
                    self.assertEqual(submit(origin)[1]["source"],"local")
                    self.assertEqual(call.call_count,1)
                    self.assertEqual(call.call_args.args[1:],(self.ev["features"],self.ev["options"]))
            finally:srv.shutdown();thread.join()

    def test_boundary_rejects_arbitrary_strings(self):
        ev=self.ev
        for f,c in [(dict(ev["features"],question="a question"),ev["options"]),
                    (dict(ev["features"],focus="real customer"),ev["options"]),
                    (dict(ev["features"],risk=98),ev["options"]),
                    (ev["features"],dict(ev["options"],lead=["T000552"])),
                    (ev["features"],dict(ev["options"],check=["city"])),
                    (ev["features"],dict(ev["options"],participant=["local only"]))]:
            with self.assertRaises(Issue) as bad:
                build_request(f,c)
            self.assertEqual(bad.exception.code,"private")

    def test_setup_diagnostic_never_records_a_key(self):
        import ai_setup
        safe=[]
        with patch.dict(os.environ,{"GEMINI_API_KEY":TEST_SECRET}),\
             patch("ai_setup.sys.stdin.isatty",return_value=True),\
             patch("ai_setup.sys.stdout.isatty",return_value=True),\
             patch("ai_setup.getpass.getpass",return_value="1"),\
             patch("ai_setup.record",side_effect=lambda p:safe.append(json.dumps(p))),\
             patch("gemini_gateway.http.client.HTTPSConnection",side_effect=TimeoutError(TEST_SECRET)),\
             patch("builtins.print") as output:
            client=ai_setup.setup(interactive=True,diagnostic=True)
            self.assertFalse(client.verified)
            self.assertNotIn(TEST_SECRET," ".join(safe))
            self.assertNotIn(TEST_SECRET,str(output.call_args_list))
            self.assertNotIn("GEMINI_API_KEY",os.environ)
            self.assertEqual(json.loads(safe[-1])["status"],"timeout")
        with patch.dict(os.environ,{"GEMINI_API_KEY":"no spaces allowed"}):
            with self.assertRaises(Issue) as bad:take_environment()
            self.assertEqual(bad.exception.code,"format")
            self.assertNotIn("GEMINI_API_KEY",os.environ)

    def test_provider_errors_are_classified_without_body(self):
        from gemini_gateway import rejection
        for reason,expected in [("API_KEY_INVALID","rejected"),("API_KEY_IP_ADDRESS_BLOCKED","restricted"),
                                ("ACCESS_TOKEN_TYPE_UNSUPPORTED","key_type")]:
            resp=FakeResponse(json.dumps({"error":{"details":[{"reason":reason}],"message":TEST_SECRET}}).encode())
            resp.status=401
            self.assertEqual(rejection(resp),expected)

    def test_low_risk_and_weak_history(self):
        sample=assess(b"transaction_id,timestamp,sender_account,receiver_account,amount\nX,2026-01-01 10:00:00,A,B,40\n")
        one=evidence(sample,0,"memory")
        self.assertFalse(one["steps"])
        self.assertIn("Нет предыдущих",one["facts"]["memory"])
        self.assertEqual(one["options"]["hypothesis"],["insufficient"])
        self.assertNotIn("unusual_payment",self.ev["options"]["hypothesis"])
        self.assertIn("31,77",self.ev["facts"]["amount"])
        self.assertIn("Истории мало",self.ev["facts"]["amount"])
        for i,r in enumerate(self.data["rows"]):
            if r["risk_score"]<40:
                self.assertEqual(evidence(self.data,i,"scheme")["options"]["hypothesis"],["insufficient"])

    def test_every_named_chain_is_explicit(self):
        self.assertEqual(len(self.data["paths"]),20)
        for j,path in enumerate(self.data["paths"]):
            for i in path:
                ev=evidence(self.data,i,"route",preferred=j)
                self.assertEqual([step["transaction_id"] for step in ev["steps"]],
                                 [self.rows[k]["transaction_id"] for k in path])

    def test_malformed_or_fabricated_reply(self):
        for payload in [b'{"candidates":[]}',b'{"bad":0,"bad":1}',b'not json',b'x'*65537,
                        fixture({"amount":"9999","sender_account":"unseen"})]:
            with patch("gemini_gateway.http.client.HTTPSConnection") as connection:
                connection.return_value.getresponse.return_value=FakeResponse(payload)
                client=Gemini(TEST_SECRET)
                r=investigate(self.data,self.pos,"risk",client,external=True,consent=True,raw=self.raw)
                self.assertEqual(r["source"],"local")
                self.assertEqual(r["risk"],98)
                self.assertFalse(client.verified)
                self.assertNotIn("unseen",str(r))

    def test_parallel_local_during_slow_provider(self):
        entered=threading.Event()
        release=threading.Event()
        def held(key,f,choices):
            entered.set()
            release.wait(6)
            raise Issue("timeout")
        with Server(("127.0.0.1",0),Handler) as srv,patch("gemini_gateway.request_once",side_effect=held):
            srv.gemini=Gemini(TEST_SECRET)
            thread=threading.Thread(target=srv.serve_forever,daemon=True);thread.start()
            url=f"http://127.0.0.1:{srv.server_port}"
            answers=[]
            def call(mode):
                conn=http.client.HTTPConnection("127.0.0.1",srv.server_port,timeout=30)
                conn.request("POST","/ai/analyst",b"",{"Origin":url,"X-Trace-Action":"analyst","X-Trace-Mode":mode,
                    "X-Trace-Consent":"one-free-tier-request","X-Trace-Input":"demo","X-Index":str(self.pos),"X-Trace-Focus":"risk"})
                answers.append(json.loads(conn.getresponse().read()))
                conn.close()
            cloud=threading.Thread(target=call,args=("external",),daemon=True)
            try:
                cloud.start()
                self.assertTrue(entered.wait(30))
                call("local")
                self.assertTrue(cloud.is_alive())
                self.assertEqual(answers[0]["source"],"local")
            finally:
                release.set();cloud.join(timeout=10);srv.shutdown();thread.join(timeout=10)
            self.assertEqual(len(answers),2)
            self.assertEqual(answers[1]["risk"],98)
            self.assertTrue(answers[1]["notice"])

if __name__=="__main__":unittest.main(verbosity=2)
