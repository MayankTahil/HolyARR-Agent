"""Deterministic protocol fixture. Never use as a real backend."""
import json
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


def has_durable_write(messages):
    """Read protocol JSON, independent of the serializer's whitespace."""
    for message in messages:
        if message.get('role') != 'tool': continue
        content = message.get('content', '')
        if isinstance(content, list):
            content = '\n'.join(p.get('text', '') for p in content if isinstance(p, dict))
        try: receipt = json.loads(content)
        except (ValueError, TypeError): continue
        if isinstance(receipt, dict) and receipt.get('durable') is True: return True
    return False


class Handler(BaseHTTPRequestHandler):
    def log_message(self,*_): pass
    def do_GET(self):
        self.send_response(200);self.send_header('Content-Type','application/json');self.end_headers()
        self.wfile.write(json.dumps({'data':[{'id':'fixture-model','object':'model'}]}).encode())
    def do_POST(self):
        body=json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        messages=body.get('messages',[])
        user=next((m.get('content','') for m in reversed(messages) if m.get('role')=='user'),'')
        if not isinstance(user,str): user='\n'.join(p.get('text','') for p in user if isinstance(p,dict))
        content='Fixture response.'
        call=None
        forced=body.get('tool_choice',{})
        forced=forced.get('function',{}).get('name') if isinstance(forced,dict) else None
        if forced=='memory_recall':
            call={'id':'fixture-recall-'+str(time.time_ns()),'type':'function','function':{'name':'memory_recall',
                  'arguments':json.dumps({'project':'default','query':''})}}
        elif 'SOURCES:\n' in user:
            sources=json.loads(user.split('SOURCES:\n',1)[1])
            source=next((s for s in sources if s['actor']=='user' and 'I prefer concise answers.' in s['text']),None)
            content=json.dumps({'proposals': [] if not source else [
                {'kind':'preference','text':'Concise answers','evidence':[{'source_id':source['id'],'quote':'I prefer concise answers.'}]},
                {'kind':'experience','text':'The user explicitly requested concise answers.','evidence':[{'source_id':source['id'],'quote':'I prefer concise answers.'}]}]})
        elif 'SMOKE_RECORD' in user and not has_durable_write(messages):
            names=[t.get('function',{}).get('name') for t in body.get('tools',[])]
            if 'memory_record' in names:
                call={'id':'fixture-call','type':'function','function':{'name':'memory_record','arguments':json.dumps({
                    'project':'default','goal':'Synthetic integration check','action':'Exercise durable tool call',
                    'result':'Synthetic record saved','evidence':'Protocol fixture','lesson':'Preserve source evidence',
                    'environment':'smoke','status':'observed','request_key':'smoke-record'})}}
        elif 'SMOKE_SCHEDULE' in user and not any(m.get('role')=='tool' for m in messages):
            names=[t.get('function',{}).get('name') for t in body.get('tools',[])]
            if 'schedule_control' in names:
                call={'id':'fixture-schedule','type':'function','function':{'name':'schedule_control','arguments':json.dumps({
                    'action':'create','task':{'name':'Synthetic scheduled task','prompt':'PREFERENCE_CHECK',
                    'schedule':'0 0 1 1 *','timezone':'UTC','enabled':False}})}}
        elif 'PREFERENCE_CHECK' in user:
            content='PREFERENCE_APPLIED' if 'Remembered user preferences' in json.dumps(messages) else 'PREFERENCE_MISSING'
        if body.get('stream'):
            self.send_response(200);self.send_header('Content-Type','text/event-stream');self.end_headers()
            delta={'role':'assistant','content':content} if not call else {'role':'assistant','tool_calls':[{'index':0,**call}]}
            for d,finish in [(delta,None),({},'tool_calls' if call else 'stop')]:
                event={'id':'fixture','object':'chat.completion.chunk','created':int(time.time()),'model':'fixture-model',
                    'choices':[{'index':0,'delta':d,'finish_reason':finish}]}
                self.wfile.write(('data: '+json.dumps(event)+'\n\n').encode())
            self.wfile.write(b'data: [DONE]\n\n')
        else:
            self.send_response(200);self.send_header('Content-Type','application/json');self.end_headers()
            self.wfile.write(json.dumps({'id':'fixture','object':'chat.completion','model':'fixture-model',
                'choices':[{'index':0,'message':{'role':'assistant','content':content},'finish_reason':'stop'}],
                'usage':{'prompt_tokens':10,'completion_tokens':10,'total_tokens':20}}).encode())


if __name__ == '__main__':
    ThreadingHTTPServer(('0.0.0.0',8000),Handler).serve_forever()
