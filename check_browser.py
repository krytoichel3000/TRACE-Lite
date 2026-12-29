"""Optional. Runs keyless acceptance in an isolated local server on an ephemeral port."""
import json
import os
import sys
import hashlib
from pathlib import Path
import subprocess
from datetime import datetime

ROOT=Path(__file__).resolve().parent
ENV={k:v for k,v in os.environ.items() if k.upper() not in {
    "GEMINI_API_KEY","GOOGLE_API_KEY","GOOGLE_APPLICATION_CREDENTIALS","SSLKEYLOGFILE","BROWSER"}}
ENV.update(TRACE_PORT="0",OMP_NUM_THREADS="1",OPENBLAS_NUM_THREADS="1",PYTHONUTF8="1")
INPUT=Path(sys.argv[1]).resolve() if len(sys.argv)>1 else ROOT/'transactions.csv'
OUTPUT=Path(sys.argv[2]).resolve() if len(sys.argv)>2 else ROOT/'.ui-check'/datetime.now().strftime('%Y%m%d-%H%M%S')

def run():
    # Only the organizer's fictional example is allowed in test screenshots.
    if hashlib.sha256(INPUT.read_bytes()).hexdigest()!='f57d66c7ef8f2e77e64d79e9f879df2b64f2c5d379cda4788beb7a5a9ce6ef98':
        raise SystemExit('Use the original fictional transactions.csv only.')
    if OUTPUT==ROOT or (OUTPUT.exists() and any(OUTPUT.iterdir())):
        raise SystemExit('Choose a new, empty directory for the screenshots.')
    OUTPUT.mkdir(parents=True,exist_ok=True)
    job=subprocess.Popen([sys.executable,'-B','-X','utf8','-u','app.py'],cwd=ROOT,env=ENV,
                         stdin=subprocess.DEVNULL,stdout=subprocess.PIPE)
    try:
        url=job.stdout.readline().decode('ascii').strip()
        if not url.startswith('http://127.0.0.1:'):
            raise SystemExit('Local server did not start.')
        for script in ('test_core_ui.cjs','test_tools_ui.cjs','test_analyst_ui.cjs'):
            print(script,flush=True)
            subprocess.run(['node',script,str(ROOT),url,str(OUTPUT),str(INPUT),'offline'],env=ENV,
                           cwd=ROOT,timeout=240,check=True)
        for filename in ('browser.json','analyst-ui.json'):
            result=json.loads((OUTPUT/filename).read_bytes())
            if result['errors'] or result.get('external_requests') or result.get('external'):
                raise SystemExit('Browser failure')
        if (OUTPUT/'results.csv').read_bytes()!=(ROOT/'results.csv').read_bytes():
            raise SystemExit('Unexpected results.csv change')
        print('Passed. Evidence in',OUTPUT)
    finally:
        job.terminate()
        job.wait()

if __name__=='__main__':
    run()
