import json,os,sys,tempfile,time,unittest,subprocess
from pathlib import Path
from unittest.mock import patch
from agent_runtime.gemini_auth import GeminiLogin
from agent_runtime.provider_auth import ProviderConnections
from agent_runtime.provider_settings import account_env,configure_provider,route,select_mode,provider_catalog
from pi_os_admin.delegates import run_cli

FAKE=r'''
import json,sys,os,time
from pathlib import Path
print('https://accounts.google.com/o/oauth2/v2/auth?state=private-fixture',flush=True)
code=sys.stdin.readline().strip()
if code:
 path=Path(os.environ['GEMINI_CLI_HOME'])/'.gemini/oauth_creds.json'
 path.parent.mkdir(parents=True,exist_ok=True)
 path.write_text(json.dumps({'access_token':'synthetic-private-access','refresh_token':'synthetic-private-refresh','expiry_date':time.time()*1000+600000}))
 time.sleep(20)
'''

class GeminiOnboardingTests(unittest.TestCase):
 def test_private_pty_login_wrong_session_stale_input_and_restart(self):
  with tempfile.TemporaryDirectory() as temp:
   root=Path(temp);script=root/'fake.py';script.write_text(FAKE)
   login=GeminiLogin(root,[sys.executable,str(script)])
   data={'action':'start','session_id':'owner'}
   try:
    login.control(data)
    for _ in range(100):
     view=login.control({'action':'view','session_id':'owner'})
     if view['state']=='awaiting_browser':break
     time.sleep(.02)
    self.assertEqual(view['state'],'awaiting_browser')
    self.assertNotIn('verification_url',login.control({'action':'status','session_id':'owner'}))
    wrong=login.control({'action':'view','session_id':'other'})
    self.assertEqual(wrong['state'],'pending_elsewhere');self.assertNotIn('login_id',wrong)
    with self.assertRaises(ValueError):login.control({'action':'submit','session_id':'owner','login_id':'stale','value':'4/synthetic-code'})
    login.control({'action':'submit','session_id':'owner','login_id':view['login_id'],'value':'4/synthetic-code'})
    with self.assertRaises(ValueError):login.control({'action':'submit','session_id':'owner','login_id':view['login_id'],'value':'4/synthetic-code'})
    for _ in range(100):
     state=login.control({'action':'view','session_id':'owner'})
     if state['state']=='connected':break
     time.sleep(.02)
    self.assertEqual(state['state'],'connected');self.assertNotIn('verification_url',state)
   finally:login.close()
   resumed=GeminiLogin(root,[sys.executable,str(script)])
   try:self.assertEqual(resumed.control({'action':'status','session_id':'owner'})['state'],'connected')
   finally:resumed.close()
   credential=root/'provider-auth/gemini/.gemini/oauth_creds.json'
   self.assertEqual(credential.stat().st_mode&0o777,0o600)
 def test_cancel_clears_challenge_and_stops_cli(self):
  with tempfile.TemporaryDirectory() as temp:
   root=Path(temp);script=root/'fake.py';script.write_text(FAKE)
   login=GeminiLogin(root,[sys.executable,str(script)])
   login.control({'action':'start','session_id':'owner'});child=login.process
   result=login.control({'action':'cancel','session_id':'owner'})
   self.assertEqual(result['state'],'cancelled');self.assertNotIn('verification_url',result)
   self.assertIsNotNone(child.poll());login.close()
 def test_account_environment_and_nonsecret_settings_keep_billing_route(self):
  with tempfile.TemporaryDirectory() as temp,patch.dict(os.environ,{'GEMINI_API_KEY':'ambient-secret','GOOGLE_API_KEY':'other-secret','GOOGLE_GENAI_USE_VERTEXAI':'true'}):
   select_mode(temp,'gemini','account')
   configure_provider(temp,{'provider':'gemini','action':'update','model':'test-model','timeout_seconds':45,'project_id':'example-project'})
   env=account_env(temp,'gemini')
   for key in ('GEMINI_API_KEY','GOOGLE_API_KEY','GOOGLE_GENAI_USE_VERTEXAI'):self.assertNotIn(key,env)
   self.assertEqual(env['GOOGLE_CLOUD_PROJECT'],'example-project')
   selected=route(temp,'gemini');self.assertEqual(selected['mode'],'account');self.assertEqual(selected['model'],'test-model');self.assertEqual(selected['timeout_seconds'],45)
   for extra in ({'api_key':'never-save'},{'base_url':'https://evil.example'},{'timeout_seconds':True},{'model':'-bad'}):
    with self.assertRaises(ValueError):configure_provider(temp,{'provider':'gemini','action':'update',**extra})
   self.assertEqual(route(temp,'gemini')['mode'],'account')
 def test_real_terminal_result_and_restricted_read_or_edit_tools(self):
  for edits in (False,True):
   with tempfile.TemporaryDirectory() as temp:
    root=Path(temp);run=root/'run';run.mkdir();(root/'provider-auth/gemini').mkdir(parents=True)
    config={'auth_mode':'account','gemini':{'model':''},'timeout_seconds':30}
    captured={}
    class Child:
     pid=12345;returncode=0
     def communicate(self,*args,**kwargs):(run/'events.jsonl').write_text(json.dumps({'response':'fixture result','stats':{}}))
    def spawn(command,**kwargs):captured.update(command=command,**kwargs);return Child()
    with patch('pi_os_admin.delegates.subprocess.Popen',side_effect=spawn):
     result=run_cli('gemini',root,config,'',root,run,'Synthetic read-only brief',edits)
    self.assertEqual(result['answer'],'fixture result');self.assertTrue(result['complete']);self.assertFalse(result['artifact_verified'])
    settings_path=Path(captured['env']['GEMINI_CLI_SYSTEM_SETTINGS_PATH'])
    self.assertEqual(settings_path.parent.name,'gemini');self.assertNotIn(str(run),str(settings_path))
    self.assertEqual(captured['env']['GEMINI_CLI_TRUST_WORKSPACE'],'true')
    settings=json.loads(settings_path.read_text())
    self.assertNotIn('run_shell_command',settings['tools']['core']);self.assertEqual('write_file' in settings['tools']['core'],edits)
    self.assertFalse(settings['admin']['mcp']['enabled']);self.assertFalse(settings['hooksConfig']['enabled'])
    self.assertNotIn('--yolo',captured['command']);self.assertNotIn('Synthetic read-only brief',captured['command'])
 def test_google_eligibility_error_is_actionable_without_leaking_trace(self):
  with tempfile.TemporaryDirectory() as temp:
   root=Path(temp);run=root/'run';run.mkdir();(root/'provider-auth/gemini').mkdir(parents=True)
   class Child:
    pid=12345;returncode=1
    def communicate(self,*args,**kwargs):(run/'stderr.log').write_text('IneligibleTierError private-untrusted-content')
   with patch('pi_os_admin.delegates.subprocess.Popen',return_value=Child()):
    with self.assertRaisesRegex(RuntimeError,'eligible Google Cloud project ID') as failure:
     run_cli('gemini',root,{'auth_mode':'account','gemini':{'model':''},'timeout_seconds':30},'',root,run,'fixture',False)
   self.assertNotIn('private-untrusted-content',str(failure.exception))
 def test_catalog_and_nlp_route_share_provider_and_persist(self):
  self.assertIn('gemini',[p['id'] for p in provider_catalog()])
  with tempfile.TemporaryDirectory() as temp:
   configure_provider(temp,{'provider':'codex','action':'update','timeout_seconds':60})
   self.assertEqual(configure_provider(temp,{'provider':'codex','action':'status'})['settings']['timeout_seconds'],60)
   self.assertEqual(configure_provider(temp,{'provider':'codex','action':'reset'})['settings'],{})

class BlueprintTests(unittest.TestCase):
 def test_template_creates_reviewable_skill_without_activating_provider(self):
  repo=Path(__file__).resolve().parents[1];skill=repo/'skills/bilbo-specialist-onboarding'
  with tempfile.TemporaryDirectory() as temp:
   root=Path(temp);spec=json.loads((skill/'assets/gemini-example.json').read_text());spec.update(id='nova',label='Nova CLI',tool='nova_delegate',service='nova',package='@example/nova',version='1.2.3',login_adapter='src/agent_runtime/nova_auth.py')
   path=root/'spec.json';path.write_text(json.dumps(spec));out=root/'blueprint'
   result=subprocess.run([sys.executable,str(skill/'scripts/onboard.py'),'scaffold','--spec',str(path),'--output',str(out)],capture_output=True,text=True)
   self.assertEqual(result.returncode,0,result.stderr);self.assertFalse(json.loads(result.stdout)['activated'])
   self.assertIn('nova_delegate',(out/'SKILL.md').read_text());self.assertEqual(json.loads((out/'provider.json').read_text())['id'],'nova')
   self.assertFalse((repo/'pi/skills/nova').exists())
   again=subprocess.run([sys.executable,str(skill/'scripts/onboard.py'),'scaffold','--spec',str(path),'--output',str(out)],capture_output=True,text=True)
   self.assertNotEqual(again.returncode,0)

if __name__=='__main__':unittest.main()
