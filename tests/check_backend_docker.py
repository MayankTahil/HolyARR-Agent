#!/usr/bin/env python3
"""Explicit Docker integration check; uses an isolated synthetic gateway, never a real model."""
import argparse
import importlib.util
import json
from pathlib import Path
import subprocess
import tempfile
import uuid

spec = importlib.util.spec_from_file_location('backend', Path(__file__).resolve().parents[1]/'scripts/backend.py')
backend = importlib.util.module_from_spec(spec); spec.loader.exec_module(backend)

SERVER = '''import json,os
from pathlib import Path
from http.server import BaseHTTPRequestHandler,HTTPServer
p=Path('/data');(p/'sessions').mkdir(exist_ok=True)
for file,content in [('identity.md','Fixture identity'),('sessions/retained.jsonl','Retained conversation\\n')]:
 if not (p/file).exists():(p/file).write_text(content)
class Handler(BaseHTTPRequestHandler):
 def log_message(self,*args):pass
 def reply(self,value):
  raw=json.dumps(value).encode();self.send_response(200);self.send_header('Content-Length',str(len(raw)));self.end_headers();self.wfile.write(raw)
 def do_GET(self):self.reply({'data':[{'id':'fixture-old'},{'id':'fixture-new'}]} if self.path=='/v1/models' else {'ok':True})
 def do_POST(self):
  data=json.loads(self.rfile.read(int(self.headers['Content-Length'])));assert data['model'] in ('fixture-old','fixture-new')
  self.reply({'model':data['model'],'choices':[{'message':{'content':'READY'},'finish_reason':'stop'}]})
HTTPServer(('127.0.0.1',8787),Handler).serve_forever()
'''


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--image', required=True, help='already installed runtime image; never pulled')
    args = parser.parse_args()
    project = 'agent-backend-check-'+uuid.uuid4().hex[:10]
    with tempfile.TemporaryDirectory(prefix=project+'-') as directory:
        root = Path(directory).resolve()
        (root/'server.py').write_text(SERVER)
        (root/'.env').write_text('COMPOSE_PROJECT_NAME='+project+'\nCOMPOSE_FILE=compose.yaml\n')
        environment = {'LLM_MODEL':'fixture-old','LLM_THINKING':'off','LLM_REASONING':'true',
                       'LLM_COMPAT_JSON':'{}','LLM_CONTEXT_WINDOW':'32768','LLM_MAX_TOKENS':'4096',
                       'LLM_BASE_URL':'http://127.0.0.1:8787/v1','LLM_API_KEY':'synthetic-fixture-key'}
        composition = {'services':{
            'agent':{'image':args.image,'entrypoint':['python3','/fixture/server.py'],
                     'network_mode':'none','cap_drop':['ALL'],'security_opt':['no-new-privileges:true'],
                     'environment':environment,'volumes':['state:/data',str(root)+':/fixture:ro'],
                     'healthcheck':{'test':['CMD','python3','-c','import urllib.request; urllib.request.urlopen("http://127.0.0.1:8787/healthz")'],
                                    'interval':'1s','timeout':'2s','retries':20}},
            'memory':{'image':args.image,'entrypoint':['python3','-c','import time; time.sleep(300)'],
                      'network_mode':'none','cap_drop':['ALL']}},'volumes':{'state':{}}}
        (root/'compose.yaml').write_text(json.dumps(composition))
        def compose(*parts):
            subprocess.run(['docker','compose','-p',project,*parts],cwd=root,check=True,
                           stdout=subprocess.DEVNULL,timeout=90)
        try:
            compose('up','-d','--no-build','--pull','never','--wait')
            manager = backend.Backend(root)
            before = manager.inventory()
            old = manager.current()[1]
            assert manager.remote('models')['models'] == ['fixture-new','fixture-old']
            assert manager.switch(old)['status'] == 'unchanged'
            assert manager.inventory() == before
            changed = manager.switch({**old,'LLM_MODEL':'fixture-new'})
            after = manager.inventory()
            assert changed['status'] == 'switched' and before['agent'] != after['agent']
            assert before['memory'] == after['memory']
            receipt = json.loads(Path(changed['receipt']).read_text())
            assert receipt['before']['identity'] == receipt['after']['identity']
            assert receipt['after']['history_preserved']
            assert manager.current()[1]['LLM_MODEL'] == 'fixture-new'
            restored = manager.switch(json.loads((Path(changed['receipt']).parent/'previous-profile.json').read_text()))
            assert restored['status'] == 'switched'
            assert manager.current()[1] == old
            assert manager.inventory()['memory'] == before['memory']
            print('PASS real Docker: no-op, checked switch, retained history/identity, unchanged auxiliary, guarded switch back.')
        finally:
            compose('down','--volumes')


if __name__ == '__main__': main()
