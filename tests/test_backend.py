import fcntl
import importlib.util
import json
import os
from pathlib import Path
import select
import subprocess
import sys
import tempfile
import unittest
from contextlib import contextmanager
from copy import deepcopy
from unittest.mock import patch

spec = importlib.util.spec_from_file_location('backend', Path(__file__).resolve().parents[1]/'scripts/backend.py')
backend = importlib.util.module_from_spec(spec); spec.loader.exec_module(backend)


def example(model='old'):
    return backend.profile({'LLM_MODEL':model, 'LLM_THINKING':'off', 'LLM_REASONING':'true',
                            'LLM_COMPAT_JSON':{}, 'LLM_CONTEXT_WINDOW':'32768', 'LLM_MAX_TOKENS':'4096'})


class FixtureBackend(backend.Backend):
    def __init__(self, root):
        super().__init__(root)
        self.active = example(); self.calls = []; self.fail_probe = False; self.fail_up = False
        self.hash = 'same'; self.container = 'original'; self.guard_lost = False
        self.item = {'Id':self.container, 'Image':'image-id', 'Config':{
            'Env':[k+'='+v for k,v in self.active.items()], 'Labels':{
                'com.docker.compose.config-hash':'same',
                'com.docker.compose.project.working_dir':str(root),
                'com.docker.compose.project.config_files':str(root/'compose.yaml')}}}
        self.cfg = {'services':{'agent':{'environment':deepcopy(self.active),'image':'fixture'},
                                'memory':{'environment':{'LLM_MODEL':'auxiliary'}}}}
        self.state = {'identity':'identity-hash', 'sessions':{'sessions/saved.jsonl':{'bytes':5,'sha256':'hash'}},
                      'history_preserved':True}

    def current(self): return deepcopy(self.item), deepcopy(self.active)
    def inspect(self): return deepcopy(self.item)
    def inventory(self): return {'agent':self.item['Id'], 'memory':'unchanged', 'workbench':'unchanged'}
    def run(self, args, **kwargs):
        self.calls.append(args)
        if args[:3] == ['docker','image','inspect']: return json.dumps([{'Id':'image-id'}])
        raise AssertionError(args)

    def compose(self, *args, files=None):
        self.calls.append(args)
        if args == ('config','--hash','agent'): return 'agent '+self.hash
        if args == ('config','--format','json'):
            cfg = deepcopy(self.cfg)
            if files:
                cfg['services']['agent']['environment'].update(json.loads(files[-1].read_text())['services']['agent']['environment'])
            return json.dumps(cfg)
        if args[0] == 'up':
            if self.fail_up: raise backend.SwitchError('fixture deployment failed')
            self.active = json.loads((self.root/backend.OVERLAY).read_text())['services']['agent']['environment']
            self.item['Id'] = 'new-agent'
            return ''
        raise AssertionError(args)

    def remote(self, *args):
        self.calls.append(('probe',))
        if self.fail_probe: raise backend.SwitchError('fixture provider failed')
        return {'ok':True}

    @contextmanager
    def guard(self, wait, expected=None):
        class Child:
            def poll(inner): return 1 if self.guard_lost else None
        yield deepcopy(self.state), Child()


class BackendTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(); self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        (self.root/'.env').write_text('SECRET=preserve-this\nCOMPOSE_FILE=compose.yaml\n')
        (self.root/'compose.yaml').write_text('services: {}\n')
        self.original = (self.root/'.env').read_bytes()
        self.fixture = FixtureBackend(self.root)
        self.env_patch = patch.dict(os.environ, {'COMPOSE_FILE':'', 'COMPOSE_PROJECT_NAME':''})
        self.env_patch.start(); self.addCleanup(self.env_patch.stop)

    def test_profile_rejects_credentials_and_invalid_limits(self):
        for update in ({'LLM_API_KEY':'do-not-copy'}, {'LLM_MODEL':'x;touch bad'},
                       {'LLM_MAX_TOKENS':'50000'}, {'LLM_REASONING':'maybe'}):
            with self.subTest(update=update), self.assertRaises(backend.SwitchError):
                backend.profile({**example(), **update})

    def test_noop_does_not_probe_write_configuration_or_restart(self):
        result = self.fixture.switch(example())
        self.assertEqual(result['status'], 'unchanged')
        self.assertEqual((self.root/'.env').read_bytes(), self.original)
        self.assertFalse((self.root/backend.OVERLAY).exists())
        self.assertNotIn(('probe',), self.fixture.calls)
        self.assertFalse(any(c[0]=='up' for c in self.fixture.calls))

    def test_guarded_switch_is_scoped_and_preserves_backups(self):
        result = self.fixture.switch(example('new'))
        self.assertEqual(result['status'], 'switched')
        up = [x for x in self.fixture.calls if x[0]=='up']
        self.assertEqual(up, [('up','-d','--no-deps','--no-build','--pull','never','--wait','--wait-timeout','60','agent')])
        self.assertIn('SECRET=preserve-this\n', (self.root/'.env').read_text())
        receipt = Path(result['receipt'])
        self.assertEqual(receipt.stat().st_mode & 0o777, 0o600)
        self.assertEqual((receipt.parent/'env.before').read_bytes(), self.original)
        self.assertEqual(json.loads((receipt.parent/'previous-profile.json').read_text()), example())
        self.assertEqual(set(json.loads((self.root/backend.OVERLAY).read_text())['services']), {'agent'})

    def test_failed_probe_and_config_drift_do_not_mutate(self):
        for mode in ('probe','drift','guard'):
            self.fixture = FixtureBackend(self.root)
            self.fixture.fail_probe = mode=='probe'
            self.fixture.hash = 'changed' if mode=='drift' else 'same'
            self.fixture.guard_lost = mode=='guard'
            with self.subTest(mode=mode), self.assertRaises(backend.SwitchError):
                self.fixture.switch(example('new'))
            self.assertEqual((self.root/'.env').read_bytes(), self.original)
            self.assertFalse((self.root/backend.OVERLAY).exists())
            self.assertFalse(any(c[0]=='up' for c in self.fixture.calls))

    def test_failed_recreation_retains_recovery_receipt_without_retry(self):
        self.fixture.fail_up = True
        with self.assertRaisesRegex(backend.SwitchError, 'needs_review'):
            self.fixture.switch(example('new'))
        self.assertEqual(len([x for x in self.fixture.calls if x[0]=='up']), 1)
        receipt = next((self.root/'private/backend-switches').glob('*/receipt.json'))
        self.assertEqual(json.loads(receipt.read_text())['status'], 'needs_review')
        self.assertEqual((receipt.parent/'env.before').read_bytes(), self.original)

    def test_dotenv_retains_other_lines_and_rejects_duplicate_assignment(self):
        original = b'# keep\nSECRET="a$b"\nexport COMPOSE_FILE=compose.yaml\nAFTER=yes\n'
        updated = backend.dotenv_with_overlay(original, [self.root/'compose.yaml'], self.root)
        self.assertTrue(updated.startswith(b'# keep\nSECRET="a$b"\n'))
        self.assertTrue(updated.endswith(b'AFTER=yes\n'))
        self.assertEqual(updated.count(b'COMPOSE_FILE='), 1)
        with self.assertRaises(backend.SwitchError):
            backend.dotenv_with_overlay(b'COMPOSE_FILE=a\nCOMPOSE_FILE=b\n', [], self.root)


class RealGuardTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(); self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        (self.root/'identity.md').write_text('persistent identity')
        (self.root/'sessions').mkdir()
        (self.root/'sessions/one.jsonl').write_text('first\n')

    def start_guard(self, seconds=2, expected=None):
        process = subprocess.Popen([sys.executable, '-c', backend.GUARD, str(seconds)],
                                   env={**os.environ, 'PI_OS_ADMIN_HOME':str(self.root)},
                                   stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        process.stdin.write(json.dumps(expected or {})+'\n'); process.stdin.flush()
        def cleanup():
            if process.poll() is None: process.kill(); process.wait()
            for stream in (process.stdin, process.stdout, process.stderr): stream.close()
        self.addCleanup(cleanup)
        return process

    def test_guard_waits_for_active_turn_and_releases_on_eof(self):
        with (self.root/'turn.lock').open('a') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            child = self.start_guard()
            self.assertFalse(select.select([child.stdout], [], [], .2)[0])
            fcntl.flock(lock, fcntl.LOCK_UN)
        self.assertTrue(select.select([child.stdout], [], [], 2)[0])
        self.assertIn('identity', json.loads(child.stdout.readline()))
        with (self.root/'turn.lock').open('a') as lock:
            with self.assertRaises(BlockingIOError): fcntl.flock(lock, fcntl.LOCK_EX|fcntl.LOCK_NB)
        child.stdin.close(); child.wait(timeout=2)
        with (self.root/'turn.lock').open('a') as lock: fcntl.flock(lock, fcntl.LOCK_EX|fcntl.LOCK_NB)

    def test_guard_also_waits_for_specialist_and_times_out(self):
        path = self.root/'delegation-runs/.active.lock'; path.parent.mkdir()
        with path.open('a') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            child = self.start_guard(seconds=0)
            self.assertEqual(json.loads(child.stdout.readline()), {'error':'busy'})
            self.assertEqual(child.wait(timeout=2), 1)

    def test_history_check_allows_appends_but_detects_rewrites(self):
        child = self.start_guard(); before = json.loads(child.stdout.readline()); child.stdin.close(); child.wait(timeout=2)
        path = self.root/'sessions/one.jsonl'; path.write_text('first\nnew message\n')
        child = self.start_guard(expected=before); after = json.loads(child.stdout.readline()); child.stdin.close(); child.wait(timeout=2)
        self.assertTrue(after['history_preserved'])
        path.write_text('rewritten\n')
        child = self.start_guard(expected=before)
        self.assertFalse(json.loads(child.stdout.readline())['history_preserved'])


if __name__ == '__main__': unittest.main()
