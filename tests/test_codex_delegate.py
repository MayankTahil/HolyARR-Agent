from pathlib import Path
import signal
import sys
import tempfile
import unittest
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src'))
from pi_os_admin.delegates import run_cli

class DelegateResultTests(unittest.TestCase):
    def run_fixture(self,key,answer,interrupted=False):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder); run=root/'job'; run.mkdir(); (root/'provider-auth/codex').mkdir(parents=True)
            config={'codex':{'model':'test-model'},'router_url':'https://provider.example','timeout_seconds':10}
            if not key: config['auth_mode']='account'
            (run/'answer.txt').write_text(answer)
            captured={}
            class Child:
                pid=12345; returncode=0
                def communicate(self,*args,**kwargs):
                    if interrupted: raise KeyboardInterrupt
                    (run/'events.jsonl').write_text('{"type":"turn.completed","usage":{}}\n')
                def wait(self,**kwargs): return 0
            def spawn(*args,**kwargs): captured.update(kwargs); return Child()
            previous=signal.getsignal(signal.SIGTERM)
            with patch('pi_os_admin.delegates.subprocess.Popen',side_effect=spawn), patch('pi_os_admin.delegates.os.killpg') as kill, patch('pi_os_admin.delegates.subprocess.run') as preflight:
                preflight.return_value.returncode=0; preflight.return_value.stdout=''; preflight.return_value.stderr=''
                if interrupted:
                    with self.assertRaises(RuntimeError): run_cli('codex',root,config,key,root,run,'Synthetic test',False)
                    kill.assert_called_once_with(12345,signal.SIGTERM)
                    self.assertEqual(signal.getsignal(signal.SIGTERM),previous)
                    return
                result=run_cli('codex',root,config,key,root,run,'Synthetic test',False)
            self.assertEqual(signal.getsignal(signal.SIGTERM),previous)
            if not key: self.assertEqual(captured['env']['CODEX_HOME'],str(root/'provider-auth/codex'))
            return result
    def test_account_answer_is_not_corrupted_by_empty_key_redaction(self):
        result=self.run_fixture('','CODEX_READY')
        self.assertEqual(result['answer'],'CODEX_READY'); self.assertTrue(result['complete'])
    def test_api_key_answers_still_redact_the_real_key(self):
        result=self.run_fixture('synthetic-key','Result synthetic-key')
        self.assertEqual(result['answer'],'Result [REDACTED]')
    def test_cancellation_stops_child_and_restores_signal_handler(self):
        self.run_fixture('','Synthetic',interrupted=True)

if __name__=='__main__': unittest.main()
