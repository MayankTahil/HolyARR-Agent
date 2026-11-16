import concurrent.futures
import json
import os
from pathlib import Path
import sys
import tempfile
import time
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src'))
from agent_runtime.provider_auth import CodexLogin
from pi_os_admin.delegates import cli_command

FAKE='''import json,os,sys,pathlib
root=pathlib.Path(os.environ['CODEX_HOME'])
for line in sys.stdin:
 m=json.loads(line)
 if 'id' not in m: continue
 method=m['method']; result={}
 if method=='account/read': result={'account':{'type':'chatgpt'} if (root/'auth.json').exists() else None}
 if method=='account/login/start':
  count=root/'starts'; count.write_text(str(int(count.read_text())+1 if count.exists() else 1))
  result={'type':'chatgptDeviceCode','loginId':'fixture-login','verificationUrl':'https://evil.example/device' if '--bad-url' in sys.argv else 'https://auth.openai.com/codex/device','userCode':'DEMO-1234'}
 if method=='account/login/cancel':
  print(json.dumps({'method':'account/login/completed','params':{'loginId':'fixture-login','success':False,'error':'DEMO-1234 private provider detail'}}),flush=True)
 print(json.dumps({'id':m['id'],'result':result}),flush=True)
'''

class ProviderLoginTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name); fake=self.root/'fake.py'; fake.write_text(FAKE)
        self.command=[sys.executable,str(fake)]
        self.login=CodexLogin(self.root,command=self.command); self.addCleanup(self.login.close)
    def request(self,action='start',session='default'):
        return self.login.control({'action':action,'session_id':session})
    def test_device_code_is_ui_only_and_session_scoped(self):
        result=self.request()
        self.assertEqual(result['state'],'awaiting_browser')
        self.assertNotIn('DEMO-1234',json.dumps(result))
        ui=self.request('view'); self.assertEqual(ui['user_code'],'DEMO-1234')
        self.assertEqual(ui['verification_url'],'https://auth.openai.com/codex/device')
        other=self.request('view','other')
        self.assertEqual(other['state'],'pending_elsewhere'); self.assertNotIn('user_code',other)
        with self.assertRaises(ValueError): self.request('cancel','other')
    def test_overlapping_starts_do_not_create_duplicate_cli_logins(self):
        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
            values=list(pool.map(lambda _:self.request(),range(4)))
        self.assertTrue(all(x['state']=='awaiting_browser' for x in values))
        self.assertEqual((self.login.folder/'starts').read_text(),'1')
    def test_cancel_clears_code_and_keeps_chat_unblocked(self):
        self.request(); result=self.request('cancel')
        self.assertEqual(result['state'],'cancelled')
        self.assertNotIn('user_code',self.request('view'))
        self.assertEqual(self.request()['state'],'awaiting_browser')
    def test_login_home_survives_service_recreation(self):
        self.request()
        (self.login.folder/'auth.json').write_text('{"synthetic":true}')
        self.assertEqual(self.request('check')['state'],'connected')
        self.login.close()
        restored=CodexLogin(self.root,command=self.command); self.addCleanup(restored.close)
        self.assertEqual(restored.control({'action':'status'})['state'],'connected')
        self.assertEqual(restored.folder.stat().st_mode & 0o777,0o700)
    def test_reject_untrusted_url_without_echoing_provider_output(self):
        bad=CodexLogin(self.root/'bad',command=self.command+['--bad-url']); self.addCleanup(bad.close)
        result=bad.control({'action':'start'})
        self.assertEqual(result['state'],'failed')
        self.assertNotIn('evil.example',json.dumps(result)); self.assertNotIn('DEMO-1234',json.dumps(result))
    def test_dead_cli_does_not_leave_a_stale_code(self):
        self.request(); self.login.process.kill(); self.login.process.wait()
        deadline=time.monotonic()+2
        while self.login.state!='interrupted' and time.monotonic()<deadline: time.sleep(.01)
        result=self.login.snapshot('default',ui=True)
        self.assertEqual(result['state'],'interrupted'); self.assertNotIn('user_code',result)
    def test_unknown_actions_and_provider_are_rejected(self):
        for data in ({'provider':'other'}, {'action':'exec'}, {'session_id':'../escape'}):
            with self.assertRaises(ValueError): self.login.control(data)
    def test_account_delegate_uses_real_provider_not_router_override(self):
        command=cli_command('codex',self.root,{'codex':{'model':'','enabled':True},'auth_mode':'account'},self.root,self.root,False)
        self.assertNotIn('pi_router',' '.join(command))
        self.assertIn('read-only',command)
        self.assertIn('forced_login_method="chatgpt"',command)

if __name__=='__main__': unittest.main()
