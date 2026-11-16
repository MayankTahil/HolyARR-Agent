"""Run inside the pinned runtime image with candidate source mounted read-only.

An isolated local streaming provider deliberately ignores tool selection in the
failure control. No external provider, deployed container or user data is used.
"""
import json
import os
from pathlib import Path
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from agent_runtime.configure import initialize
from agent_runtime.turns import run_turn
from pi_os_admin.memory import server
from pi_os_admin.store import Store

mode = 'normal'
requests = []

class Provider(BaseHTTPRequestHandler):
    def log_message(self,*_): pass
    def do_POST(self):
        data=json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        if self.path == '/v1/control':
            self.send_response(200);self.end_headers();self.wfile.write(b'{"items":[]}');return
        if data.get('tools') == []:
            self.send_response(400);self.end_headers();self.wfile.write(b'{"error":"tools must not be empty"}');return
        requests.append(data)
        if len(requests)>30:raise RuntimeError('Fixture request budget exhausted')
        call=None
        forced=data.get('tool_choice',{});forced=forced.get('function',{}).get('name') if isinstance(forced,dict) else None
        if mode in ('normal','wrong-scope-once') and forced=='memory_recall':
            project='demo'
            if mode=='wrong-scope-once':
                project='wrong' if not any(m['role']=='tool' for m in data['messages']) else 'demo'
                declaration=next(t['function'] for t in data['tools'] if t.get('function',{}).get('name')=='memory_recall')
                assert declaration['parameters']['properties']['project']['enum']==['demo']
            call={'id':'call-'+str(len(requests)),'type':'function','function':{'name':'memory_recall',
                  'arguments':json.dumps({'project':project,'query':'fixture'})}}
        content=json.dumps({'record_id':'aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa','result':'unverified old claim'})
        if mode in ('normal','wrong-scope-once') and not call:
            for m in reversed(data['messages']):
                if m['role']=='tool':
                    try:r=json.loads(m['content'])
                    except (ValueError,TypeError):continue
                    if r.get('journal'):
                        content=json.dumps({'record_id':r['journal'][0]['id'],'result':r['journal'][0]['result']});break
        self.send_response(200);self.send_header('Content-Type','text/event-stream');self.end_headers()
        delta={'role':'assistant','content':content} if not call else {'role':'assistant','tool_calls':[{'index':0,**call}]}
        for d,finish in [(delta,None),({},'tool_calls' if call else 'stop')]:
            e={'id':'fixture','object':'chat.completion.chunk','created':int(time.time()),'model':'fixture-model',
               'choices':[{'index':0,'delta':d,'finish_reason':finish}]}
            self.wfile.write(('data: '+json.dumps(e)+'\n\n').encode())
        self.wfile.write(b'data: [DONE]\n\n')

with tempfile.TemporaryDirectory() as temp:
    root=Path(temp);work=root/'work';work.mkdir()
    provider=ThreadingHTTPServer(('127.0.0.1',0),Provider)
    threading.Thread(target=provider.serve_forever,daemon=True).start()
    base='http://127.0.0.1:'+str(provider.server_port)+'/v1'
    os.environ.update(PI_OS_ADMIN_HOME=str(root/'agent'),AGENT_REPOSITORY='/app',AGENT_WORKSPACE=str(work),
        LLM_BASE_URL=base,LLM_MODEL='fixture-model',LLM_API_KEY='synthetic-key',
        MEMORY_TOKEN='synthetic-memory-token-0000000000',LETTA_ENABLED='false',GRAPH_ENABLED='false',
        LLM_THINKING='off',LLM_REASONING='false',DREAMING_URL=base.rsplit('/v1',1)[0])
    agent,cfg=initialize();cfg['memory'].update(port=0,host='127.0.0.1')
    store=Store(root/'memory.sqlite3');memory=server(cfg,store)
    threading.Thread(target=memory.serve_forever,daemon=True).start()
    cfg['memory']['base_url']='http://127.0.0.1:'+str(memory.server_port)
    (agent/'config.json').write_text(json.dumps(cfg));(agent/'pi/mcp.json').write_text('{"mcpServers":{}}')
    old=store.record({'project':'demo','goal':'fixture','result':'old'})['id']
    prompt='Recall fixture in memory project demo. Return only JSON with record_id and result.'
    try:
        first=run_turn(agent,prompt,'memory-fixture',timeout=50)
        assert json.loads(first['answer'])=={'record_id':old,'result':'old'}, first
        new=store.record({'project':'demo','goal':'fixture','result':'new','supersedes':old})['id']
        second=run_turn(agent,prompt,'memory-fixture',timeout=50)
        assert json.loads(second['answer'])=={'record_id':new,'result':'new'}, second
        assert second['memory_validation']['validation']=='fresh_evidence',second
        mode='ignore-tool-choice'
        failure=run_turn(agent,prompt,'memory-failure',timeout=50)
        assert failure['answer'].startswith('I could not verify current memory'),failure
        assert failure['memory_validation']['validation']=='unverified',failure
        assert failure['memory_validation']['read_only_repair'] is True,failure
        assert len(store.recall('demo','fixture'))==1
        mode='wrong-scope-once'
        recovered=run_turn(agent,'Recall fixture; return only JSON with record_id and result.',
                           'memory-scope-recovery',memory_project='demo',timeout=50)
        assert json.loads(recovered['answer'])=={'record_id':new,'result':'new'},recovered
        assert recovered['memory_validation']['recall_attempts']==2,recovered
        assert recovered['memory_validation']['validation']=='fresh_evidence',recovered
        memory.shutdown();memory.server_close();mode='normal'
        outage=run_turn(agent,prompt,'memory-outage',timeout=50)
        assert outage['answer'].startswith('I could not verify current memory'),outage
        assert outage['memory_validation']['recall_attempts']==2,outage
        assert outage['memory_validation']['validation']=='unverified',outage
        print('PASS real Pi: extension loading, forced fresh tool call, resumed correction, finalized-answer rejection, bounded repair, wrong-scope recovery, real journal outage, no extra writes')
    except Exception:
        for path in (agent/'runs').glob('*/stderr.log'):
            print(path.read_text()[-3500:]) # Synthetic isolated fixture only.
        raise
    finally:
        provider.shutdown();memory.shutdown();provider.server_close();memory.server_close()
