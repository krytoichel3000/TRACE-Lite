"""TRACE v12 • local CSV analysis and explicit research replay."""
import os,sys
os.environ.setdefault('OMP_NUM_THREADS','1')
os.environ.setdefault('OPENBLAS_NUM_THREADS','1')
if __name__=='__main__' and '--research' in sys.argv:
    from replay12 import run
    run(sys.argv[sys.argv.index('--research')+1])
    raise SystemExit
from rank11 import score
from legacy11 import EXAMPLE,HERE,LIMIT_BYTES,level,export
from http.server import BaseHTTPRequestHandler,HTTPServer,ThreadingHTTPServer
from collections import defaultdict
import numpy as np,json,csv
from gemini_gateway import Issue, ERRORS, MODEL
from ai_analyst import investigate, probes, FOCI
from ai_setup import setup
from functools import lru_cache
from threading import RLock, Thread, Lock
from concurrent.futures import Future
from queue import Queue, Empty
from ai_setup import private_prompt
from gemini_gateway import Gemini

from analysis12 import assess
# Keep the LightGBM evaluation serialized. A slow cloud request cannot block
# local analysis, status or file downloads.
analysis_lock=RLock()

def local_assess(raw,tolerant=False):
    with analysis_lock:
        return assess(raw,tolerant)

def respond(raw,tolerant=False):
    return json.dumps(local_assess(raw,tolerant),ensure_ascii=False,allow_nan=False,separators=(',',':')).encode('utf8')


# The only cached statement is the bundled synthetic example.
@lru_cache(maxsize=1)
def demo_data(raw):
    return local_assess(raw)

class Server(ThreadingHTTPServer):
    prompts=None

    def enable_connect(self):
        self.prompts=Queue()
        self.connect_lock=Lock()

    def connect_gemini(self):
        if not self.connect_lock.acquire(blocking=False):
            raise Issue("busy")
        try:
            if self.gemini.configured:
                return
            reply=Future()
            self.prompts.put(reply)
            key=reply.result()
            if key is None:
                raise Issue("dialog")
            if not key:
                return
            candidate=Gemini(key)
            for _ in probes(candidate,2,local_assess):
                pass
            self.gemini=candidate
        finally:
            self.connect_lock.release()

    def serve_desktop(self):
        # Tk needs the main thread. Local requests continue during key entry.
        worker=Thread(target=self.serve_forever,daemon=True)
        worker.start()
        try:
            while worker.is_alive():
                try:
                    reply=self.prompts.get(timeout=.25)
                except Empty:
                    continue
                try:
                    reply.set_result(private_prompt())
                except Exception:
                    reply.set_exception(Issue("dialog"))
                finally:
                    del reply
        finally:
            self.shutdown()

    def handle_error(self,request,client_address):
        # HTTP input and provider messages must not appear in console logs.
        pass

class Handler(BaseHTTPRequestHandler):
    timeout=30
    def local(self,post=False):
        host=self.headers.get("Host","")
        valid=host in ("127.0.0.1:"+str(self.server.server_port),"localhost:"+str(self.server.server_port))
        if post:
            valid=valid and self.headers.get("Origin")=="http://"+host and self.headers.get("X-Trace-Action")=="analyst"
        return valid

    def send_json(self,obj,status=200):
        self.send(json.dumps(obj,ensure_ascii=False,allow_nan=False).encode("utf8"),"application/json",status)

    def ai_post(self):
        if not self.local(post=True):
            return self.send_json({"error":"Доступ только из локального приложения."},403)
        client=self.server.gemini
        try:
            size=int(self.headers.get("Content-Length","0"))
            if self.path=="/ai/connect":
                if size!=0 or self.server.prompts is None:
                    return self.send_json({"error":"Подключение недоступно."},403)
                self.server.connect_gemini()
                api=self.server.gemini
                return self.send_json(dict(configured=api.configured,verified=api.verified))
            consent=self.headers.get("X-Trace-Consent")=="one-free-tier-request"
            if self.path=="/ai/check":
                if not consent or size!=0:
                    raise Issue("consent")
                if not client.configured:
                    raise Issue("no_key")
                next(probes(client,1,local_assess))
                return self.send_json({"ok":True,"model":MODEL})
            mode=self.headers.get("X-Trace-Mode")
            focus=self.headers.get("X-Trace-Focus")
            index=int(self.headers.get("X-Index","-1"))
            prefer=int(self.headers.get("X-Path","-1"))
            uploaded=self.headers.get("X-Trace-Input")=="upload"
            if mode not in ("local","external") or focus not in FOCI or not 0<=size<=LIMIT_BYTES:
                raise ValueError()
            if uploaded:
                raw=self.rfile.read(size)
                if not raw or len(raw)!=size:
                    raise ValueError()
                data=local_assess(raw,self.headers.get("X-Incomplete")=="1")
            else:
                if size or self.headers.get("X-Trace-Input")!="demo":
                    raise ValueError()
                raw=EXAMPLE.read_bytes()
                data=demo_data(raw)
            answer=investigate(data,index,focus,client,external=mode=="external",consent=consent,
                               raw=raw if not uploaded else None,preferred=prefer)
            return self.send_json(answer)
        except Issue as exc:
            return self.send_json({"ok":False,"error":ERRORS[exc.code],"code":exc.code},400)
        except (ValueError,UnicodeError,csv.Error,IndexError):
            return self.send_json({"error":"Проверьте выписку и выбранную строку."},400)
        except Exception:
            return self.send_json({"error":"Разбор недоступен. Проверьте исходные данные."},500)

    def log_message(self,*args):pass
    def send(self,content,mime,status=200):
        self.send_response(status);self.send_header('Content-Type',mime+'; charset=utf-8')
        self.send_header('Cache-Control','no-store');self.send_header('X-Content-Type-Options','nosniff')
        self.send_header('Content-Security-Policy',"default-src 'self'; connect-src 'self'; form-action 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; object-src 'none'; frame-ancestors 'none'; base-uri 'none'")
        self.send_header('Referrer-Policy','no-referrer')
        self.send_header('Content-Length',str(len(content)));self.end_headers();self.wfile.write(content)
    def do_GET(self):
        if self.path=='/ai/status':
            if not self.local():return self.send_error(403)
            api=self.server.gemini
            return self.send_json(dict(configured=api.configured,verified=api.verified,model=MODEL,canConnect=self.server.prompts is not None))
        if self.path in ('/analyst.js','/analyst.css'):
            return self.send((HERE/self.path[1:]).read_bytes(),'text/javascript' if self.path.endswith('.js') else 'text/css')
        if self.path=='/demo':return self.send_json(demo_data(EXAMPLE.read_bytes()))
        if self.path=='/example.csv':return self.send(EXAMPLE.read_bytes(),'text/csv')
        if self.path in ['/','/ui.js','/theme.css','/investigate.js']:
            path,mime={'/':('index-local.html','text/html'),'/ui.js':('ui.js','text/javascript'),'/investigate.js':('investigate.js','text/javascript'),'/theme.css':('theme.css','text/css')}[self.path]
            return self.send((HERE/path).read_bytes(),mime)
        self.send_error(404)
    def do_POST(self):
        if self.path in ('/ai/check','/ai/analyst','/ai/connect'):return self.ai_post()
        if self.path not in ('/review','/simulate'):return self.send_error(404)
        if self.headers.get('Origin') not in (None,'http://127.0.0.1:'+str(self.server.server_port),'http://localhost:'+str(self.server.server_port)):
            return self.send_error(403)
        try:
            size=int(self.headers.get('Content-Length',0))
            if not 0<size<=LIMIT_BYTES:raise ValueError('Пустой файл или превышен предел 12 МБ.')
            raw=self.rfile.read(size)
            if self.path=='/simulate':
                from scenario import simulate
                with analysis_lock:
                    result=simulate(raw,self.headers.get('X-Index',''),self.headers.get('X-Amount',''))
                return self.send(json.dumps(result,ensure_ascii=False,allow_nan=False).encode('utf8'),'application/json')
            return self.send(respond(raw,self.headers.get('X-Incomplete')=='1'),'application/json')
        except (ValueError,csv.Error,UnicodeError) as e:return self.send(json.dumps({'error':str(e)}).encode(),'application/json',400)
if __name__=='__main__':
    if '--export' in sys.argv:
        data=assess(EXAMPLE.read_bytes())
        (HERE/'results.csv').write_bytes(data['csv'].encode('utf8'))
        print(len(data['rows']),len(data['accounts']),data['alerts'],len(data['paths']))
    else:
        server=Server(('127.0.0.1',int(os.environ.get('TRACE_PORT',8812))),Handler)
        server.gemini=setup('--setup' in sys.argv,'--record-check' in sys.argv)
        if '--allow-connect' in sys.argv:
            server.enable_connect()
        if '--open' in sys.argv:
            import webbrowser
            webbrowser.open('http://127.0.0.1:'+str(server.server_port))
        print('http://127.0.0.1:'+str(server.server_port),flush=True)
        if server.prompts is None:
            server.serve_forever()
        else:
            server.serve_desktop()
