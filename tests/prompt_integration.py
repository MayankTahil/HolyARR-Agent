"""Run in the built agent image; real Pi, synthetic model, no external services."""
import json
import os
from pathlib import Path
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from agent_runtime.configure import initialize
from agent_runtime.turns import run_turn

requests = []


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        if self.path == '/v1/control':
            self.send_response(200)
            self.send_header('Content-Type', 'application/json')
            self.end_headers()
            self.wfile.write(json.dumps({'items':[{'text':'Keep useful context.', 'enabled':True}]}).encode())
            return
        requests.append(body)
        self.send_response(200)
        self.send_header('Content-Type', 'text/event-stream' if body.get('stream') else 'application/json')
        self.end_headers()
        if body.get('stream'):
            for delta, finish in [({'role':'assistant','content':'Fixture response.'}, None), ({}, 'stop')]:
                event = {'id':'fixture','object':'chat.completion.chunk','created':int(time.time()),'model':'fixture-model',
                         'choices':[{'index':0,'delta':delta,'finish_reason':finish}]}
                self.wfile.write(('data: '+json.dumps(event)+'\n\n').encode())
            self.wfile.write(b'data: [DONE]\n\n')
        else:
            self.wfile.write(json.dumps({'id':'fixture','object':'chat.completion','model':'fixture-model',
                'choices':[{'index':0,'message':{'role':'assistant','content':'Fixture response.'},'finish_reason':'stop'}],
                'usage':{'prompt_tokens':10,'completion_tokens':4,'total_tokens':14}}).encode())


server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
threading.Thread(target=server.serve_forever, daemon=True).start()
with tempfile.TemporaryDirectory() as folder:
    os.environ.update(PI_OS_ADMIN_HOME=folder, LLM_BASE_URL=f'http://127.0.0.1:{server.server_port}/v1',
                      LLM_MODEL='fixture-model', LLM_API_KEY='fixture', MEMORY_TOKEN='synthetic-token-000000000000',
                      GRAPH_ENABLED='false', LETTA_ENABLED='false', HERDSMAN_ENABLED='false',
                      DREAMING_URL=f'http://127.0.0.1:{server.server_port}', LLM_THINKING='off')
    root, _ = initialize()
    # This test exercises prompt assembly, not the independent knowledge service.
    (root / 'pi/mcp.json').unlink()
    try:
        for preference in ('STYLE_PROBE_A: use short sentences.', 'STYLE_PROBE_B: use a formal tone.', ''):
            result = run_turn(root, 'Exact unchanged user message.', 'prompt-check',
                              response_instructions=preference, timeout=60)
            assert result['answer'] == 'Fixture response.', result
            messages = requests[-1]['messages']
            system = '\n'.join(json.dumps(m.get('content')) for m in messages if m['role'] in ('system','developer'))
            assert "owner's persistent workspace agent" in system, 'Original system addendum was lost'
            assert 'Remembered user preferences' in system, 'Memory preferences were lost'
            assert ('STYLE_PROBE_A' in system) == ('STYLE_PROBE_A' in preference)
            assert ('STYLE_PROBE_B' in system) == ('STYLE_PROBE_B' in preference)
            user = [m for m in messages if m['role'] == 'user'][-1]['content']
            expected = 'Exact unchanged user message.'
            assert user == expected or user == [{'type':'text','text':expected}], user
        print('PASS: real Pi receives current conversational preferences, retains core/memory context, and clears old preferences.')
    except Exception:
        for log in Path(folder).glob('runs/*/stderr.log'):
            print(log.read_text()[-4000:])
        raise
    finally:
        server.shutdown()
