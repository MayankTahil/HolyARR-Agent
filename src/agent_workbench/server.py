"""Optional sidecar: authenticated snapshots and a fixed-route chat relay."""
import hmac
import json
import os
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlsplit
from urllib.request import Request, urlopen
from .snapshot import Reader, identifier


class Cache:
    def __init__(self, reader):
        self.reader, self.lock, self.entries = reader, threading.Lock(), {}

    def get(self, session, project, run):
        key = (session, project, run)
        with self.lock:
            value = self.entries.get(key)
            if value and time.monotonic()-value[0] < 2:
                return value[1]
            result = self.reader.snapshot(*key)
            self.entries = {key:(time.monotonic(),result)}
            return result


def make_server(host='0.0.0.0', port=8790, reader=None, token=None, upstream=None):
    token = token or os.environ.get('WORKBENCH_TOKEN','')
    if len(token) < 24:
        raise ValueError('Run ./agent init to create WORKBENCH_TOKEN')
    reader = reader or Reader()
    cache = Cache(reader)

    def relay(data):
        request = Request('http://agent:8787/v1/chat', data=json.dumps(data).encode(),
                          headers={'Content-Type':'application/json','Authorization':'Bearer '+os.environ['AGENT_API_TOKEN']})
        with urlopen(request,timeout=int(os.environ.get('AGENT_TIMEOUT_SECONDS','600'))+60) as response:
            return json.load(response)
    upstream = upstream or relay

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def send(self, status, data):
            raw = json.dumps(reader.clean(data)).encode()
            self.send_response(status)
            self.send_header('Content-Type','application/json')
            self.send_header('Content-Length',str(len(raw)))
            self.send_header('Cache-Control','no-store')
            self.end_headers()
            try:
                self.wfile.write(raw)
            except (BrokenPipeError,ConnectionResetError):
                pass

        def authorized(self):
            return hmac.compare_digest(self.headers.get('Authorization',''),'Bearer '+token)

        def do_GET(self):
            parsed = urlsplit(self.path)
            if parsed.path == '/healthz':
                return self.send(200,{'ok':True})
            if not self.authorized():
                return self.send(401,{'error':'Authentication required'})
            if parsed.path != '/v1/snapshot':
                return self.send(404,{'error':'Not found'})
            try:
                query = parse_qs(parsed.query, max_num_fields=3)
                if set(query)-{'session','project','run'} or any(len(v)!=1 for v in query.values()):
                    raise ValueError()
                values = [identifier(query.get(k,[default])[0]) for k,default in [('session','sandbox'),('project','default'),('run','latest')]]
                self.send(200,cache.get(*values))
            except ValueError:
                self.send(400,{'error':'Invalid selection'})
            except Exception as error:
                self.send(503,{'error':'Snapshot unavailable: '+type(error).__name__})

        def do_POST(self):
            if not self.authorized():
                return self.send(401,{'error':'Authentication required'})
            if self.path != '/v1/chat':
                return self.send(404,{'error':'Not found'})
            try:
                self.connection.settimeout(15)
                size = int(self.headers.get('Content-Length','0'))
                if not 0 < size <= 400000:
                    return self.send(413,{'error':'Body too large or empty'})
                data = json.loads(self.rfile.read(size))
                if not isinstance(data,dict) or set(data)-{'message','session_id'}:
                    raise ValueError()
                if not isinstance(data.get('message'),str) or not 1 <= len(data['message']) <= 100000:
                    raise ValueError()
                data['session_id'] = identifier(data.get('session_id','sandbox'))
            except (ValueError,TypeError):
                return self.send(400,{'error':'Invalid message or session'})
            try:
                result = upstream(data)
                self.send(200,result)
            except HTTPError as error:
                status = 409 if error.code==409 else 502
                error.close()
                self.send(status,{'error':'Agent busy; no turn started.' if status==409 else
                                      'Agent request failed. Inspect the trace before retrying; actions may have occurred.'})
            except Exception:
                self.send(502,{'error':'Connection ended with an unknown outcome. Inspect the trace before retrying.'})
    server = ThreadingHTTPServer((host,port),Handler)
    server.daemon_threads = True
    return server


if __name__ == '__main__':
    make_server().serve_forever()
