"""Offline integration fixture for the built agent image, using its real Pi runtime.

Exercises discovery, chat correlation, private/manual state, resumed tool selection,
and named delegation. The model and delegate are synthetic; no account is accessed.
"""
import json
import os
from pathlib import Path
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from agent_runtime.configure import initialize
from agent_runtime.http import serve
from agent_runtime.provider_auth import ProviderConnections
from agent_runtime.turns import run_turn

requests=[]


class Model(BaseHTTPRequestHandler):
    def log_message(self,*_): pass
    def do_POST(self):
        data=json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        requests.append(data)
        assert len(requests)<=10, 'Fixture request budget exceeded'
        declarations={tool['function']['name']:tool['function'] for tool in data['tools']}
        assert {'provider_login','codex_delegate','claude_delegate','perplexity_research'}<=declarations.keys()
        schema=declarations['provider_login']['parameters']
        assert set(schema['properties'])=={'provider','action'}
        assert 'submit' not in json.dumps(schema) and 'view' not in json.dumps(schema)
        last=max(i for i,m in enumerate(data['messages']) if m['role']=='user')
        prompt=data['messages'][last]['content']
        if isinstance(prompt,list): prompt='\n'.join(part.get('text','') for part in prompt)
        tool_messages=[m for m in data['messages'][last+1:] if m['role']=='tool']
        if tool_messages:
            value=json.loads(tool_messages[-1]['content'])
            assert not {'value','verification_url','login_id','user_code'}&value.keys()
            if 'delegate fixture' in prompt: assert value.get('complete') is True,value
            content='CONFIG_READY' if 'config fixture' in prompt else value.get('state','DELEGATE_READY')
            delta={'role':'assistant','content':content};finish='stop'
        else:
            name='provider_configure' if 'config fixture' in prompt else 'gemini_delegate' if 'Gemini delegate fixture' in prompt else 'claude_delegate' if 'delegate fixture' in prompt else 'provider_login'
            arguments={'provider':'gemini','action':'update','timeout_seconds':45} if name=='provider_configure' else {'prompt':'synthetic bounded brief'} if name in ('claude_delegate','gemini_delegate') else {
                'provider':'perplexity','action':'status' if 'Check' in prompt else 'start'}
            delta={'role':'assistant','tool_calls':[{'index':0,'id':'fixture-'+str(len(requests)),
                'type':'function','function':{'name':name,'arguments':json.dumps(arguments)}}]};finish='tool_calls'
        self.send_response(200);self.send_header('Content-Type','text/event-stream');self.end_headers()
        for item,end in ((delta,None),({},finish)):
            event={'id':'fixture','object':'chat.completion.chunk','created':int(time.time()),'model':'fixture-model',
                   'choices':[{'index':0,'delta':item,'finish_reason':end}]}
            self.wfile.write(('data: '+json.dumps(event)+'\n\n').encode())
        self.wfile.write(b'data: [DONE]\n\n')


with tempfile.TemporaryDirectory() as folder:
    root=Path(folder);work=root/'work';work.mkdir();binary=root/'bin';binary.mkdir()
    delegate=binary/'pi-delegate'
    delegate.write_text('''#!/usr/bin/env python3
import json,sys,pathlib,os
args=sys.argv[1:]; assert args[0] in ('claude','gemini')
brief=pathlib.Path(args[args.index('--prompt-file')+1])
assert brief.read_text()=='synthetic bounded brief'
assert brief.stat().st_mode & 0o777 == 0o600
assert '--allow-edits' not in args
pathlib.Path(os.environ['AGENT_WORKSPACE'],'observed-brief.txt').write_text(str(brief))
print(json.dumps({'complete':True,'answer':'DELEGATE_READY','artifact_verified':False}))
''');delegate.chmod(0o700)
    model=ThreadingHTTPServer(('127.0.0.1',0),Model)
    threading.Thread(target=model.serve_forever,daemon=True).start()
    os.environ.update(PI_OS_ADMIN_HOME=str(root/'agent'),AGENT_REPOSITORY='/app',AGENT_WORKSPACE=str(work),
        LLM_BASE_URL=f'http://127.0.0.1:{model.server_port}/v1',LLM_MODEL='fixture-model',LLM_API_KEY='synthetic',
        MEMORY_TOKEN='synthetic-memory-token-0000000000',AGENT_API_TOKEN='synthetic-api-token-0000000000',
        LETTA_ENABLED='false',GRAPH_ENABLED='false',PATH=str(binary)+os.pathsep+os.environ['PATH'])
    agent,_=initialize();(agent/'pi/mcp.json').write_text('{"mcpServers":{}}')
    connections=ProviderConnections(agent)
    def dispatch(path,data):
        if path=='/v1/provider-config':
            from agent_runtime.provider_settings import configure_provider
            return configure_provider(agent,data)
        assert path=='/v1/provider-auth'
        return connections.control(data)
    api=serve('127.0.0.1',0,os.environ['AGENT_API_TOKEN'],dispatch)
    threading.Thread(target=api.serve_forever,daemon=True).start()
    os.environ['AGENT_API_URL']=f'http://127.0.0.1:{api.server_port}'
    try:
        for prompt in ('Connect Perplexity.','Check Perplexity.'):
            result=run_turn(agent,prompt,'provider-fixture',timeout=30)
            assert result['answer']=='awaiting_input',result
        view=connections.control({'provider':'perplexity','action':'view','session_id':'provider-fixture'})
        assert view['requested_here'] and view['input_kind']=='api_key' and view['login_id']
        delegated=run_turn(agent,'Run delegate fixture.','delegate-fixture',timeout=30)
        assert delegated['answer']=='DELEGATE_READY',delegated
        assert not Path((work/'observed-brief.txt').read_text()).exists(), 'Brief was not cleaned up'
        gemini=run_turn(agent,'Run Gemini delegate fixture.','gemini-fixture',timeout=30)
        assert gemini['answer']=='DELEGATE_READY',gemini
        configured=run_turn(agent,'Run config fixture.','gemini-fixture',timeout=30)
        assert configured['answer']=='CONFIG_READY',configured
        print('PASS packaged Pi: registry tools discovered, private onboarding, Gemini delegation/configuration, chat correlation, resumed tools, named delegation, brief cleanup')
    except Exception:
        for path in (agent/'runs').glob('*/stderr.log'):
            print(path.read_text()[-3500:])  # Synthetic fixture only.
        print(json.dumps(requests[-1].get('messages',[])[-3:]))
        raise
    finally:
        connections.close();api.shutdown();api.server_close();model.shutdown();model.server_close()
