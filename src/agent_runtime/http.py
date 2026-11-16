"""Small authenticated JSON service. Payloads and tokens are never access logged."""
import hmac
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from .turns import BusyError
from .goals import GoalError


def serve(host, port, token, dispatch, *, capabilities=()):
    if len(token) < 24:
        raise ValueError('A generated service token is required')
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def reply(self, code, body):
            raw = json.dumps(body, ensure_ascii=False).encode()
            self.send_response(code)
            self.send_header('Content-Type', 'application/json')
            self.send_header('Content-Length', str(len(raw)))
            self.send_header('Cache-Control', 'no-store')
            self.end_headers()
            self.wfile.write(raw)

        def authorized(self):
            return hmac.compare_digest(self.headers.get('Authorization', ''), 'Bearer ' + token)

        def do_GET(self):
            if self.path != '/healthz':
                return self.reply(404, {'error': 'not found'})
            return self.reply(200, {'ok': True, 'capabilities': list(capabilities)})

        def do_POST(self):
            if not self.authorized():
                return self.reply(401, {'error': 'authentication required'})
            try:
                self.connection.settimeout(15)
                size = int(self.headers.get('Content-Length', '0'))
                if not 0 < size <= 400000:
                    return self.reply(413, {'error': 'body must be 1–400000 bytes'})
                data = json.loads(self.rfile.read(size))
                if not isinstance(data, dict):
                    raise ValueError('body must be an object')
                self.reply(200, dispatch(self.path, data))
            except BusyError as exc:
                self.reply(409, {'error': str(exc)})
            except GoalError as exc:
                self.reply(400, {'error': str(exc)})
            except (ValueError, KeyError, TypeError):
                self.reply(400, {'error': 'Invalid request; check documented fields and limits'})
            except Exception:
                self.reply(502, {'error': 'Operation failed; inspect private service state'})
    server = ThreadingHTTPServer((host, port), Handler)
    server.daemon_threads = True
    return server
