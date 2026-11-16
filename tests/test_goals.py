import copy
import io
import json
import os
from pathlib import Path
import tempfile
import threading
import time
import unittest
from unittest.mock import patch
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from agent_runtime.goals import operator_authorized, operator_token
from agent_runtime.tasks import TaskScheduler


class GoalTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.calls = []
        self.engine = TaskScheduler(self.root, self.invoke)
        self.fields = {'id': 'report-goal', 'name': 'Daily report', 'objective': 'Report changed fixture totals',
                       'success_criteria': 'Independent totals check passes', 'memory_project': 'report-scope'}
        self.engine.goal_control({'action': 'create', 'goal': self.fields})
        self.job = self.engine.control({'action': 'create', 'request_key': 'schedule-v1', 'task': {
            'name': 'Check totals', 'prompt': 'Check fixtures and save progress.', 'goal_id': self.fields['id'],
            'enabled': False, 'schedule': '* * * * *', 'timezone': 'UTC'}})['task']

    def invoke(self, run):
        self.calls.append(copy.deepcopy(run))
        return {'answer': 'Finished this step', 'run_id': 'turn-fixture', 'session_id': run['session_id']}

    def goal(self):
        return self.engine.goal_control({'action': 'get', 'id': self.fields['id']})['goal']

    def queue(self, key='step-one'):
        return self.engine.control({'action': 'run', 'id': self.job['id'], 'request_key': key})

    def wait(self):
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline:
            with self.engine.mutex:
                if self.engine.active is None:
                    return
            time.sleep(.005)
        self.fail('Run did not settle')

    def run_result(self, receipt):
        return self.engine.control({'action': 'result', 'run_id': receipt['run_id']})

    def checkpoint(self, key='cp-one', **fields):
        return self.engine.goal_control({'action': 'checkpoint', 'id': self.fields['id'],
            'expected_revision': self.goal()['revision'], 'request_key': key, 'checkpoint': {
                'summary': 'Fixture processed', 'next_step': 'Check another input', 'evidence': ['/workspace/report.json'],
                **fields}})

    def status(self, action):
        return self.engine.goal_control({'action': action, 'id': self.fields['id'],
                                         'expected_revision': self.goal()['revision']})

    def test_stable_goal_and_task_creation_and_changed_content_rejection(self):
        self.assertTrue(self.engine.goal_control({'action': 'create', 'goal': self.fields})['duplicate'])
        with self.assertRaises(ValueError):
            self.engine.goal_control({'action': 'create', 'goal': {**self.fields, 'objective': 'Other'}})
        task = {k: self.job[k] for k in ('name', 'prompt', 'goal_id', 'enabled', 'schedule', 'timezone')}
        self.assertTrue(self.engine.control({'action': 'create', 'request_key': 'schedule-v1', 'task': task})['duplicate'])
        with self.assertRaises(ValueError):
            self.engine.control({'action': 'create', 'request_key': 'schedule-v1', 'task': {**task, 'prompt': 'Changed'}})
        self.assertEqual(len(self.engine.state['goals']), 1)
        self.assertEqual(len(self.engine.state['jobs']), 1)

    def test_checkpoint_revision_and_idempotency_survive_restart(self):
        result = self.checkpoint()
        request = {'action': 'checkpoint', 'id': self.fields['id'], 'expected_revision': 1,
                   'request_key': 'cp-one', 'checkpoint': {k: result['checkpoint'][k] for k in
                                                        ('summary', 'next_step', 'evidence', 'status', 'run_id', 'signal')}}
        self.engine = TaskScheduler(self.root, self.invoke)
        self.assertTrue(self.engine.goal_control(request)['duplicate'])
        with self.assertRaises(ValueError):
            self.engine.goal_control({**request, 'request_key': 'another'})
        with self.assertRaises(ValueError):
            self.engine.goal_control({**request, 'checkpoint': {**request['checkpoint'], 'summary': 'Rewritten'}})
        self.assertEqual(self.goal()['revision'], 2)
        self.assertEqual((self.root/'tasks.json').stat().st_mode & 0o777, 0o600)

    def test_missing_conditional_fields_are_named_without_mutating_state(self):
        before = copy.deepcopy(self.engine.state)
        with self.assertRaisesRegex(ValueError, 'missing: id, expected_revision, request_key'):
            self.engine.goal_control({'action': 'checkpoint', 'checkpoint': {'summary': 'Start', 'next_step': 'Read'}})
        self.assertEqual(self.engine.state, before)

    def test_same_input_new_execution_needs_own_checkpoint_key(self):
        first = self.queue(); self.engine.tick(); self.wait()
        self.checkpoint(key=first['run_id'], run_id=first['run_id'])
        second = self.queue('next-scan'); self.engine.tick(); self.wait()
        with self.assertRaisesRegex(ValueError, 'key already binds different content'):
            self.checkpoint(key=first['run_id'], run_id=second['run_id'])
        self.checkpoint(key=second['run_id'], run_id=second['run_id'])
        self.assertEqual(self.goal()['checkpoint']['run_id'], second['run_id'])
        self.assertEqual(len(self.goal()['checkpoints']), 2)
        self.assertEqual(self.engine.goal_control({'action': 'inbox'})['notices'], [])

    def test_dispatch_resumes_latest_checkpoint_and_memory_project(self):
        receipt = self.queue()
        self.checkpoint(summary='Saved after queueing, before execution', next_step='Use new state')
        self.engine = TaskScheduler(self.root, self.invoke)
        self.engine.tick(); self.wait()
        sent = self.calls[0]
        self.assertEqual(sent['goal_context']['checkpoint']['next_step'], 'Use new state')
        self.assertEqual(sent['memory_project'], 'report-scope')
        with patch.dict(os.environ, {'AGENT_API_TOKEN': 'synthetic-token'}), patch('agent_runtime.tasks.urlopen') as transport:
            transport.return_value.__enter__.return_value = io.BytesIO(b'{}')
            TaskScheduler.agent_call(sent)
            body = json.loads(transport.call_args.args[0].data)
            self.assertEqual(body['memory_project'], 'report-scope')
            self.assertIn('Use new state', body['message'])
            self.assertEqual(body['session_id'], self.run_result(receipt)['session_id'])
        self.assertEqual(self.goal()['status'], 'active')
        self.assertIsNone(self.goal()['verification'])

    def test_duplicate_dispatch_before_after_execution_and_restart(self):
        receipt = self.queue()
        self.assertEqual(self.queue()['run_id'], receipt['run_id'])
        with self.assertRaises(ValueError): self.queue('competing')
        self.engine.tick(); self.wait()
        self.engine = TaskScheduler(self.root, self.invoke)
        self.assertEqual(self.queue()['status'], 'completed')
        self.engine.tick(); self.wait()
        self.assertEqual(len(self.calls), 1)
        self.engine.control({'action': 'update', 'id': self.job['id'], 'task': {'prompt': 'New brief'}})
        with self.assertRaises(ValueError): self.queue()

    def test_goal_pause_cancels_manual_work_and_busy_inflight_retry(self):
        receipt = self.queue()
        self.status('pause'); self.engine.tick()
        self.assertEqual(self.run_result(receipt)['status'], 'cancelled')
        self.status('resume')
        entered, release = threading.Event(), threading.Event()
        def busy(run):
            entered.set(); release.wait(2)
            raise HTTPError('http://agent', 409, 'busy', {}, None)
        self.engine.invoke = busy
        receipt = self.queue('step-two'); self.engine.tick()
        try:
            self.assertTrue(entered.wait(1)); self.status('pause')
        finally: release.set()
        self.wait()
        self.assertEqual(self.run_result(receipt)['status'], 'cancelled')
        self.assertEqual(self.calls, [])

    def test_goal_cron_slots_survive_restart_and_respect_goal_pause(self):
        self.engine.control({'action': 'resume', 'id': self.job['id']})
        stamp = int(time.time() // 60) * 60
        self.engine.tick(stamp); self.wait()
        self.engine = TaskScheduler(self.root, self.invoke)
        self.engine.tick(stamp + 10); self.wait()
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(self.calls[0]['trigger'], 'scheduled')
        self.status('pause')
        self.engine.tick(stamp + 60); self.wait()
        self.assertEqual(len(self.calls), 1)
        self.status('resume')
        self.engine.tick(stamp + 120); self.wait()
        self.assertEqual(len(self.calls), 2)
        self.assertNotEqual(self.calls[0]['request_key'], self.calls[1]['request_key'])
        self.assertEqual(self.calls[1]['goal_context']['id'], self.fields['id'])

    def test_uncertainty_blocks_new_keys_until_operator_inspection(self):
        def uncertain(run): raise URLError('accepted response lost')
        self.engine.invoke = uncertain
        receipt = self.queue(); self.engine.tick(); self.wait()
        self.assertEqual(self.goal()['status'], 'blocked')
        for key in ('same-intent-new-key', 'another'):
            with self.assertRaises(ValueError): self.queue(key)
        with self.assertRaises(ValueError): self.status('resume')
        request = {'action': 'reconcile', 'id': self.fields['id'], 'run_id': receipt['run_id'],
                   'evidence': 'Inspected the synthetic destination and original session; no replay authorized.'}
        with self.assertRaises(ValueError): self.engine.goal_control(request)
        self.engine.goal_control(request, operator=True)
        self.status('resume')
        self.assertEqual(self.queue()['status'], 'failed_unknown')
        self.assertEqual(self.run_result(receipt)['attempts'], 1)
        self.assertIsNone(self.goal()['verification'])

    def test_restart_retains_running_session_and_withholds_pending_signal(self):
        receipt = self.queue()
        run = self.engine.state['runs'][-1]
        run.update(status='running', session_id='scheduled-known', attempts=1)
        self.checkpoint(run_id=run['id'], signal={'key': 'change-one', 'text': 'Changed totals'})
        self.engine.save()
        self.engine = TaskScheduler(self.root, self.invoke)
        self.engine.tick()
        self.assertEqual(self.run_result(receipt)['status'], 'interrupted_unknown')
        self.assertEqual(self.run_result(receipt)['session_id'], 'scheduled-known')
        self.assertEqual(self.engine.goal_control({'action': 'inbox'})['notices'], [])
        self.assertEqual(next(iter(self.engine.state['notices'].values()))['delivery']['status'], 'withheld')
        self.assertEqual(self.calls, [])

    def test_inbox_no_signal_dedup_and_ack_separate_from_verification(self):
        receipt = self.queue(); self.engine.tick(); self.wait()
        self.checkpoint(run_id=receipt['run_id'])
        self.assertEqual(self.engine.goal_control({'action': 'inbox'})['notices'], [])
        signal = {'key': 'total-change', 'text': 'Total is 12; see report.'}
        self.checkpoint('cp-two', run_id=receipt['run_id'], signal=signal)
        self.checkpoint('cp-three', run_id=receipt['run_id'], signal=signal)
        notices = self.engine.goal_control({'action': 'inbox'})['notices']
        self.assertEqual(len(notices), 1)
        n = notices[0]
        request = {'action': 'ack', 'id': self.fields['id'], 'notice_id': n['id'], 'digest': n['digest']}
        with self.assertRaises(ValueError): self.engine.goal_control(request)
        with self.assertRaises(ValueError): self.engine.goal_control({**request, 'digest': 'wrong'}, operator=True)
        result = self.engine.goal_control(request, operator=True)['notice']
        self.assertEqual(result['delivery']['status'], 'acknowledged')
        self.assertFalse(result['delivery']['human_read_verified'])
        self.assertIsNone(self.goal()['verification'])
        self.assertEqual(self.goal()['status'], 'active')

    def test_failed_checkpoint_rolls_back_and_does_not_lose_executing_run(self):
        entered, release = threading.Event(), threading.Event()
        def work(run):
            entered.set(); release.wait(2)
            return self.invoke(run)
        self.engine.invoke = work
        receipt = self.queue(); self.engine.tick()
        try:
            self.assertTrue(entered.wait(1))
            self.checkpoint(run_id=receipt['run_id'], signal={'key': 'one', 'text': 'First'})
            before = copy.deepcopy(self.engine.state)
            with self.assertRaises(ValueError):
                self.checkpoint('cp-two', run_id=receipt['run_id'], signal={'key': 'one', 'text': 'Changed'})
            self.assertEqual(self.engine.state, before)
            self.assertEqual(self.engine.goal_control({'action': 'inbox'})['notices'], [])
        finally: release.set()
        self.wait()
        self.assertEqual(self.run_result(receipt)['status'], 'completed')
        self.assertEqual(len(self.engine.goal_control({'action': 'inbox'})['notices']), 1)

    def test_review_pins_current_checkpoint_and_cannot_be_self_granted(self):
        receipt = self.queue(); self.engine.tick(); self.wait()
        self.checkpoint(run_id=receipt['run_id'], status='ready_for_review')
        request = {'action': 'review', 'id': self.fields['id'], 'expected_revision': self.goal()['revision'],
                   'run_id': receipt['run_id'], 'passed': True, 'evidence': 'Independent fixture checker passed; sha256=synthetic'}
        with self.assertRaises(ValueError): self.engine.goal_control(request)
        with self.assertRaises(ValueError): self.engine.goal_control({**request, 'run_id': 'unrelated'}, operator=True)
        with self.assertRaises(ValueError): self.engine.goal_control({**request, 'expected_revision': 1}, operator=True)
        self.engine.goal_control(request, operator=True)
        self.assertEqual(self.goal()['status'], 'complete')
        self.assertEqual(self.goal()['verification']['kind'], 'operator_attestation')
        with self.assertRaises(ValueError): self.queue('new-after-complete')
        self.assertEqual(self.engine.goal_control({'action': 'inbox'})['notices'], [])

    def test_goal_linkage_and_capacity_are_not_silently_evicted(self):
        receipt = self.queue(); self.engine.tick(); self.wait()
        for i in range(205):
            self.engine.state['runs'].append({'id': 'legacy-'+str(i), 'status': 'completed'})
        self.engine.save()
        self.assertEqual(self.run_result(receipt)['status'], 'completed')
        self.assertEqual(len(self.engine.state['runs']), 201)
        before = copy.deepcopy(self.engine.state)
        with self.assertRaises(ValueError): self.checkpoint(run_id='other-goal-run')
        self.assertEqual(self.engine.state, before)
        self.goal()['checkpoint'] = 'caller cannot mutate server state'
        self.assertIsNone(self.goal()['checkpoint'])

    def test_legacy_upgrade_and_unknown_version_refusal(self):
        (self.root/'tasks.json').write_text(json.dumps({'jobs': {}, 'runs': []}))
        upgraded = TaskScheduler(self.root, self.invoke)
        self.assertEqual(upgraded.state['schema'], 2)
        self.assertEqual(upgraded.state['goals'], {})
        (self.root/'tasks.json').write_text(json.dumps({'schema': 99, 'jobs': {}, 'runs': []}))
        with self.assertRaises(ValueError): TaskScheduler(self.root, self.invoke)

    def test_operator_credential_is_persistent_private_and_not_in_goal_state(self):
        secret = operator_token(self.root)
        self.assertEqual(secret, operator_token(self.root))
        self.assertEqual((self.root/'goal-operator-token').stat().st_mode & 0o777, 0o600)
        self.assertTrue(operator_authorized(secret, secret))
        self.assertFalse(operator_authorized(secret, 'wrong'))
        self.assertFalse(operator_authorized(secret, None))
        self.assertNotIn(secret, json.dumps(self.engine.state))

    def test_deleted_goal_task_retains_creation_and_dispatch_keys(self):
        receipt = self.queue(); self.engine.tick(); self.wait()
        self.engine.control({'action': 'delete', 'id': self.job['id']})
        task = {k: self.job[k] for k in ('name', 'prompt', 'goal_id', 'enabled', 'schedule', 'timezone')}
        old = self.engine.control({'action': 'create', 'request_key': 'schedule-v1', 'task': task})
        self.assertTrue(old['duplicate'])
        self.assertTrue(old['task']['deleted'])
        with self.assertRaises(ValueError): self.queue('new-key')
        self.assertEqual(self.run_result(receipt)['status'], 'completed')

    def test_real_http_operator_path_requires_separate_credential(self):
        from agent_runtime.http import serve
        from agent_runtime.main import scheduler_dispatch
        server = serve('127.0.0.1', 0, 'synthetic-service-token-000000',
                       scheduler_dispatch(self.root, None, self.engine))
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close); self.addCleanup(server.shutdown)
        def request(path, data):
            req = Request('http://127.0.0.1:'+str(server.server_port)+path,
                          data=json.dumps(data).encode(), headers={
                              'Authorization': 'Bearer synthetic-service-token-000000', 'Content-Type': 'application/json'})
            with urlopen(req, timeout=3) as response: return json.load(response)
        self.assertEqual(len(request('/v1/goals', {'action': 'list'})['goals']), 1)
        with self.assertRaises(HTTPError) as invalid:
            request('/v1/goals', {'action': 'checkpoint', 'id': self.fields['id'], 'request_key': 'initial',
                                 'checkpoint': {'summary': 'Starting', 'next_step': 'Read input'}})
        detail = json.load(invalid.exception)['error']; invalid.exception.close()
        self.assertIn('expected_revision', detail)
        self.assertEqual(self.goal()['revision'], 1)
        for supplied in (None, 'synthetic-service-token-000000'):
            with self.assertRaises(HTTPError) as error:
                request('/v1/goals/operator', {'action': 'list', 'operator_token': supplied})
            self.assertEqual(error.exception.code, 400)
            error.exception.close()
        self.assertEqual(len(request('/v1/goals/operator', {
            'action': 'list', 'operator_token': operator_token(self.root)})['goals']), 1)
        with self.assertRaises(HTTPError) as error:
            request('/v1/goals', {'action': 'review', 'operator_token': operator_token(self.root)})
        error.exception.close()


if __name__ == '__main__': unittest.main()
