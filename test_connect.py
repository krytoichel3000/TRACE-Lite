"""Exercise optional desktop connection without a window, credentials or Google."""
import http.client
import json
import threading
import unittest
from unittest.mock import patch
from app import Handler, Server
from gemini_gateway import Gemini, Issue


class TestConnect(unittest.TestCase):
    def test_desktop(self):
        with Server(("127.0.0.1",0),Handler) as srv:
            srv.gemini=Gemini()
            srv.enable_connect()
            origin="http://127.0.0.1:"+str(srv.server_port)
            def request(path="/ai/connect",body=None,site=origin):
                c=http.client.HTTPConnection("127.0.0.1",srv.server_port,timeout=6)
                try:
                    c.request("GET" if path=="/ai/status" else "POST",path,body,
                              {"Origin":site,"X-Trace-Action":"analyst"})
                    r=c.getresponse()
                    return r.status,json.loads(r.read())
                finally:
                    c.close()

            def check(api,count,analyze):
                self.assertEqual(count,2)
                api.verified=True
                return iter([{},{}])

            with patch("app.private_prompt",side_effect=["","mock-input","mock-input"]) as prompt, \
                 patch("app.probes",side_effect=[Issue("offline"),iter(())]) as probes:
                runner=threading.Thread(target=srv.serve_desktop,daemon=True)
                runner.start()
                try:
                    self.assertFalse(request("/ai/status")[1]["configured"])
                    self.assertEqual(request(site="https://example.org")[0],403)
                    self.assertEqual(request(body="rejected")[0],403)
                    prompt.assert_not_called()
                    self.assertFalse(request()[1]["configured"])
                    probes.assert_not_called()
                    self.assertEqual(request()[1]["code"],"offline")
                    self.assertFalse(srv.gemini.configured)
                    probes.side_effect=check
                    self.assertEqual(request(),(200,{"configured":True,"verified":True}))
                    self.assertTrue(request()[1]["verified"])
                    self.assertEqual(prompt.call_count,3)
                    self.assertEqual(probes.call_count,2)
                finally:
                    srv.shutdown()
                    runner.join(3)
