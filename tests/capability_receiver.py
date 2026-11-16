"""Disposable loopback receiver in memory; its generated credential never leaves it."""
import hmac,json,os,secrets,sys,threading
from pathlib import Path
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from pi_os_admin.capabilities import identifier
from agent_runtime.configure import private_write
os.umask(0o077);name=identifier(sys.argv[1])
if not name.startswith('eval-m3-'):raise ValueError('Synthetic namespace required')
path=Path('/data/connectors.json');old=json.loads(path.read_text()) if path.exists() else {'version':1,'connectors':[]}
if any(x['name']==name for x in old['connectors']):raise ValueError('Fixture already exists')
secret=secrets.token_urlsafe(32);received=[];receipt=Path('/data/capability-tests')/(name+'.json')
class Receiver(BaseHTTPRequestHandler):
    def log_message(self,*args):pass
    def do_POST(self):
        size=int(self.headers.get('Content-Length','0'))
        if not 0<size<=16000:self.send_error(413);return
        valid=hmac.compare_digest(self.headers.get('Authorization',''),'Bearer '+secret)
        received.append({'authorized':valid,'payload':json.loads(self.rfile.read(size)),'request_key':self.headers.get('Idempotency-Key')})
        private_write(receipt,json.dumps(received));self.send_response(202 if valid else 401);self.end_headers()
server=ThreadingHTTPServer(('127.0.0.1',0),Receiver)
item={'name':name,'url':f'http://127.0.0.1:{server.server_port}/fixture','allow_loopback_http':True,'bearer_token':secret}
private_write(path,json.dumps({**old,'connectors':old['connectors']+[item]}));private_write(receipt,'[]')
threading.Thread(target=server.serve_forever,daemon=True).start();print(json.dumps({'ready':True,'name':name}),flush=True)
try:sys.stdin.read()
finally:
    server.shutdown();server.server_close()
    current=json.loads(path.read_text());current['connectors']=[x for x in current['connectors'] if x!=item]
    private_write(path,json.dumps(current))
