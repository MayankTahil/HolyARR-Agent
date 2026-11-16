"""Real subprocess protocol tests with a synthetic CLI; no provider accounts required."""
import json
import os
from pathlib import Path
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from unittest.mock import patch
from agent_runtime.provider_auth import ClaudeLogin, PerplexityLogin, ProviderConnections
from agent_runtime.provider_settings import route, select_mode, account_env
from agent_runtime.http import serve
from pi_os_admin.delegates import cli_command

FAKE_CLAUDE = '''import os,json,sys,pathlib,time
root=pathlib.Path(os.environ['CLAUDE_CONFIG_DIR'])
if sys.argv[2]=='status':
 print(json.dumps({'loggedIn':(root/'approved').exists(),'authMethod':'claude.ai'}))
else:
 print('Opening browser https://claude.com/cai/oauth/authorize?state=PRIVATE_STATE',flush=True)
 print('Paste code here if prompted > ',end='',flush=True)
 code=sys.stdin.readline().strip()
 if code=='synthetic-approved-code':
  (root/'approved').write_text('ok')
  (root/'secret-received').write_text(code)
 else:sys.exit(1)
'''


def wait_for(predicate):
    until=time.monotonic()+4
    while time.monotonic()<until:
        if predicate(): return
        time.sleep(.02)
    raise AssertionError('Timed out waiting for protocol transition')


class ConnectionsTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        fake=self.root/'claude.py';fake.write_text(FAKE_CLAUDE)
        self.login=ClaudeLogin(self.root,[sys.executable,str(fake)])
        self.addCleanup(self.login.close)
    def call(self,action='start',session='one',**kw):
        return self.login.control({'action':action,'session_id':session,**kw})
    def test_manual_callback_is_private_and_persists(self):
        self.call(); wait_for(lambda:self.call('view')['state']=='awaiting_browser')
        public=self.call('status'); self.assertNotIn('PRIVATE_STATE',json.dumps(public))
        ui=self.call('view'); self.assertIn('PRIVATE_STATE',ui['verification_url'])
        self.assertEqual(self.call('view','other')['state'],'pending_elsewhere')
        self.assertNotIn('verification_url',self.call('view','other'))
        with self.assertRaises(ValueError):self.call('submit','other',login_id=ui['login_id'],value='synthetic-approved-code')
        self.call('submit',login_id=ui['login_id'],value='synthetic-approved-code')
        with self.assertRaises(ValueError):self.call('submit',login_id=ui['login_id'],value='synthetic-approved-code')
        wait_for(lambda:self.call('status')['state']=='connected')
        self.assertNotIn('verification_url',self.call('view'))
        self.login.close()
        restored=ClaudeLogin(self.root,self.login.command);self.addCleanup(restored.close)
        self.assertEqual(restored.control({'action':'status','session_id':'one'})['state'],'connected')
    def test_cancel_and_expiration_reject_stale_input(self):
        self.call();wait_for(lambda:self.call('view')['state']=='awaiting_browser')
        ui=self.call('view');pid=self.login.process.pid
        self.call('start');self.assertEqual(self.login.process.pid,pid)
        self.call('cancel');self.assertEqual(self.call('view')['state'],'cancelled')
        with self.assertRaises(ValueError):self.call('submit',login_id=ui['login_id'],value='synthetic-approved-code')
        self.call();wait_for(lambda:self.call('view')['state']=='awaiting_browser')
        self.login._expire(self.login.login_id)
        self.assertEqual(self.call('view')['state'],'expired')
        self.assertIsNone(self.login.url)
    def test_failed_login_is_not_connected(self):
        self.call();wait_for(lambda:self.call('view')['state']=='awaiting_browser')
        self.call('submit',login_id=self.login.login_id,value='invalid-synthetic-code')
        wait_for(lambda:self.call('view')['state']=='failed')
        self.assertIsNone(self.login.url)
    def test_untrusted_browser_url_is_never_exposed(self):
        fake=self.root/'untrusted.py'
        fake.write_text(FAKE_CLAUDE.replace('https://claude.com/cai/oauth/authorize', 'https://untrusted.example/oauth/authorize'))
        self.login.command=[sys.executable,str(fake)]
        self.call()
        # Let the child emit its URL before inspecting both response channels.
        time.sleep(.15)
        for action in ('view','status'):
            result=self.call(action)
            self.assertNotIn('untrusted.example',json.dumps(result))
            self.assertNotIn('PRIVATE_STATE',json.dumps(result))
            self.assertNotEqual(result['state'],'awaiting_browser')
    def test_account_route_never_inherits_gateway_secrets(self):
        with patch.dict(os.environ,{'CLAUDE_API_KEY':'gateway-key','ANTHROPIC_API_KEY':'other-secret',
                                    'ANTHROPIC_AUTH_TOKEN':'other-token','CLAUDE_MODEL':'gateway/alias'}):
            self.assertEqual(route(self.root,'claude')['key'],'gateway-key')
            select_mode(self.root,'claude','account')
            selected=route(self.root,'claude')
            self.assertEqual(selected['mode'],'account');self.assertEqual(selected['key'],'')
            self.assertEqual(selected['model'],'')
            env=account_env(self.root,'claude')
            self.assertFalse(any('KEY' in k or 'TOKEN' in k for k in env))
            command=cli_command('claude',self.root,{'auth_mode':'account','claude':{'model':''},'claude_max_turns':12},self.root,self.root,False)
            self.assertNotIn('--bare',command);self.assertNotIn('--restricted',command)
            self.assertIn('dontAsk',command);self.assertIn('Read,Glob,Grep',command)
            self.assertNotIn('gateway/alias',command)
    def test_facade_only_selects_account_after_explicit_start(self):
        with patch('agent_runtime.provider_auth.CodexLogin'):
            facade=ProviderConnections(self.root)
            facade.providers['claude'].close();facade.providers['claude']=self.login
            self.addCleanup(facade.close)
            self.login.folder.joinpath('approved').write_text('ok')
            self.assertEqual(facade.control({'provider':'claude','action':'status'})['selected_mode'],'configured')
            self.assertEqual(facade.control({'provider':'claude','action':'start'})['selected_mode'],'account')
            facade.control({'provider':'claude','action':'use_configured'})
            self.assertEqual(facade.control({'provider':'claude','action':'status'})['selected_mode'],'configured')
            for data in ({'provider':'unknown'},{'provider':'claude','session_id':'../secret'},
                         {'provider':'claude','value':'secret'},{'provider':'claude','endpoint':'https://evil.example'}):
                with self.assertRaises(ValueError):facade.control(data)
    def test_pending_start_cannot_be_stolen_and_configured_cancels_it(self):
        facade=ProviderConnections(self.root)
        facade.providers['claude'].close();facade.providers['claude']=self.login
        self.addCleanup(facade.close)
        def call(action,session='one'):
            return facade.control({'provider':'claude','action':action,'session_id':session})
        call('start');wait_for(lambda:call('view')['state']=='awaiting_browser')
        self.assertEqual(call('start','other')['state'],'pending_elsewhere')
        self.assertEqual(facade.activation['claude'],'one')
        with self.assertRaises(ValueError):call('use_configured','other')
        self.assertEqual(call('use_configured')['selected_mode'],'configured')
        self.assertIsNone(self.login.process)
        self.assertNotIn('claude',facade.activation)
        self.assertNotIn('verification_url',call('view'))

    def test_http_manual_step_uses_authenticated_private_contract(self):
        facade=ProviderConnections(self.root)
        facade.providers['claude'].close();facade.providers['claude']=self.login
        self.addCleanup(facade.close)
        def dispatch(path,data):
            if path!='/v1/provider-auth': raise ValueError('Unknown endpoint')
            return facade.control(data)
        server=serve('127.0.0.1',0,'test-service-token-at-least-24',dispatch,capabilities=['provider_auth_v1'])
        worker=threading.Thread(target=server.serve_forever,daemon=True);worker.start()
        self.addCleanup(server.server_close);self.addCleanup(server.shutdown)
        base='http://127.0.0.1:'+str(server.server_port)
        def post(action,authorized=True,**fields):
            request=urllib.request.Request(base+'/v1/provider-auth',json.dumps(
                {'provider':'claude','action':action,'session_id':'one',**fields}).encode(),
                {'Content-Type':'application/json',**({'Authorization':'Bearer test-service-token-at-least-24'} if authorized else {})})
            with urllib.request.urlopen(request,timeout=5) as response:
                self.assertEqual(response.headers['Cache-Control'],'no-store')
                return json.load(response)
        with urllib.request.urlopen(base+'/healthz') as response:
            self.assertIn('provider_auth_v1',json.load(response)['capabilities'])
        with self.assertRaises(urllib.error.HTTPError) as error:post('view',authorized=False)
        self.assertEqual(error.exception.code,401)
        error.exception.close()
        post('start');wait_for(lambda:post('view')['state']=='awaiting_browser')
        ui=post('view');self.assertIn('PRIVATE_STATE',ui['verification_url'])
        self.assertNotIn('PRIVATE_STATE',json.dumps(post('status')))
        with self.assertRaises(urllib.error.HTTPError) as error:post('status',value='synthetic-private-secret')
        self.assertEqual(error.exception.code,400)
        self.assertNotIn(b'synthetic-private-secret',error.exception.read())
        error.exception.close()
        post('submit',login_id=ui['login_id'],value='synthetic-approved-code')
        wait_for(lambda:post('view')['state']=='connected')
        self.assertEqual(post('status')['selected_mode'],'account')


class PerplexityTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name); self.calls=[]
        self.login=PerplexityLogin(self.root,checker=lambda key:self.calls.append(key))
        self.addCleanup(self.login.close)
    def call(self,action='start',session='one',**kw):
        return self.login.control({'action':action,'session_id':session,**kw})
    def test_key_input_verification_and_persistence(self):
        self.call();ui=self.call('view')
        self.assertEqual(ui['input_kind'],'api_key')
        self.assertEqual(self.call('view','other')['state'],'pending_elsewhere')
        self.assertNotIn('login_id',self.call('status'))
        with self.assertRaises(ValueError):self.call('submit','other',login_id=ui['login_id'],value='synthetic-private-key')
        self.call('submit',login_id=ui['login_id'],value='synthetic-private-key')
        wait_for(lambda:self.call('status')['state']=='connected')
        with self.assertRaises(ValueError):self.call('submit',login_id=ui['login_id'],value='synthetic-private-key')
        self.assertEqual(self.calls,['synthetic-private-key'])
        self.assertNotIn('synthetic-private-key',json.dumps(self.call('view')))
        self.assertEqual((self.login.folder/'credential.json').stat().st_mode & 0o777,0o600)
        select_mode(self.root,'perplexity','api_key')
        with patch.dict(os.environ,{'PERPLEXITY_BASE_URL':'https://gateway.invalid','PERPLEXITY_API_KEY':'gateway-secret'}):
            selected=route(self.root,'perplexity')
            self.assertEqual(selected['base_url'],'https://api.perplexity.ai')
            self.assertEqual(selected['key'],'synthetic-private-key')
        restored=PerplexityLogin(self.root,checker=lambda key:None);self.addCleanup(restored.close)
        self.assertEqual(restored.control({'action':'status','session_id':'one'})['state'],'credential_saved')
        restored.control({'action':'start','session_id':'one'})
        wait_for(lambda:restored.control({'action':'status','session_id':'one'})['state']=='connected')
        self.assertNotIn('input_kind',restored.control({'action':'view','session_id':'one'}))
    def test_facade_selection_is_explicit_and_verification_cannot_race_it(self):
        facade=ProviderConnections(self.root)
        facade.providers['perplexity'].close();facade.providers['perplexity']=self.login
        self.addCleanup(facade.close)
        gate=threading.Event();self.addCleanup(gate.set)
        self.login.checker=lambda key:gate.wait(2)
        def call(action,**kw):
            return facade.control({'provider':'perplexity','action':action,'session_id':'one',**kw})
        call('start');ui=call('view')
        call('submit',login_id=ui['login_id'],value='synthetic-private-key')
        with self.assertRaises(ValueError):call('use_configured')
        gate.set();wait_for(lambda:call('status')['state']=='connected')
        self.assertEqual(call('status')['selected_mode'],'api_key')
        call('use_configured');call('check')
        wait_for(lambda:call('status')['state']=='connected')
        self.assertEqual(call('status')['selected_mode'],'configured')
        self.assertEqual(call('start')['selected_mode'],'api_key')
    def test_failed_verification_does_not_save_or_echo_secret(self):
        def fail(key):raise ValueError(key)
        self.login.checker=fail
        self.call();ui=self.call('view')
        self.call('submit',login_id=ui['login_id'],value='synthetic-private-key')
        wait_for(lambda:self.call('view')['state']=='failed')
        self.assertFalse((self.login.folder/'credential.json').exists())
        self.assertNotIn('synthetic-private-key',json.dumps(self.call('view')))
    def test_cancel_expiry_and_shutdown(self):
        self.call();ui=self.call('view');self.call('cancel')
        with self.assertRaises(ValueError):self.call('submit',login_id=ui['login_id'],value='synthetic-private-key')
        self.call();self.login.expires=time.time()-1
        self.assertEqual(self.call('view')['state'],'expired')
        gate=threading.Event();self.addCleanup(gate.set)
        self.login.checker=lambda key:gate.wait(2)
        self.call();ui=self.call('view')
        self.call('submit',login_id=ui['login_id'],value='synthetic-private-key')
        self.login.close();gate.set();time.sleep(.03)
        self.assertFalse((self.login.folder/'credential.json').exists())

if __name__=='__main__':unittest.main()
