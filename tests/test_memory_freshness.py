import concurrent.futures
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import AsyncMock, Mock, patch

from agent_runtime.services import letta_setup, memory_service
from pi_os_admin.config import defaults
from pi_os_admin.memory import dispatch
from pi_os_admin.store import Store


class FreshnessTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.store = Store(self.root/'memory.sqlite3')
        self.cfg = defaults()
        self.record = {'project':'one','goal':'fixture','result':'old','request_key':'once'}

    def test_revision_is_persistent_scoped_and_idempotent(self):
        self.assertEqual(self.store.revision('one')['revision'], 0)
        old = self.store.record(self.record)['id']
        first = self.store.revision('one')['revision']
        self.store.record(self.record)
        self.assertEqual(self.store.revision('one')['revision'], first)
        self.store.record({**self.record,'project':'two'})
        self.assertEqual(self.store.revision('one')['revision'], first)
        self.store.record({**self.record,'result':'new','request_key':'next','supersedes':old})
        self.assertGreater(self.store.revision('one')['revision'], first)
        snapshot = Store(self.store.path).recall_snapshot('one','fixture')
        self.assertEqual([x['result'] for x in snapshot['journal']], ['new'])
        self.assertTrue(snapshot['journal'][0]['digest'])
        self.assertEqual(snapshot['journal'][0]['generation'], 1)
        self.assertEqual(snapshot['revision'], self.store.revision('one')['revision'])

    def test_every_maintenance_transition_invalidates_snapshot(self):
        identity = self.store.record(self.record)['id']
        revision = self.store.revision('one')['revision']
        result = self.store.maintain('one',identity,'archive','archive-one',1)
        self.assertGreater(self.store.revision('one')['revision'], revision)
        revision = self.store.revision('one')['revision']
        self.store.undo('one', result['id'])
        self.assertGreater(self.store.revision('one')['revision'], revision)
        revision = self.store.revision('one')['revision']
        self.store.forget('one',identity)
        self.assertGreater(self.store.revision('one')['revision'], revision)
        self.assertEqual(self.store.recall('one',''), [])

    def test_stale_write_and_wrong_project_reject_before_mutation(self):
        old = self.store.record(self.record)['id']
        revision = self.store.revision('one')['revision']
        self.store.record({**self.record,'request_key':'next','result':'new','supersedes':old})
        before = self.store.revision('one')
        for operation, payload in [
            ('record', {**self.record,'request_key':'stale','expected_revision':revision}),
            ('forget', {'project':'one','id':old,'expected_revision':revision}),
            ('record', {**self.record,'project':'two','scope_project':'one','request_key':'wrong'}),
            ('record', {**self.record,'project':'two','request_key':'wrong','supersedes':old})]:
            with self.subTest(operation=operation,payload=payload), self.assertRaises(ValueError):
                dispatch(self.cfg,self.store,operation,payload)
        self.assertEqual(self.store.revision('one'), before)
        self.assertEqual(self.store.revision('two')['revision'], 0)
        self.assertEqual([r['result'] for r in self.store.recall('one','')], ['new'])

    def test_concurrent_corrections_allow_only_one_matching_revision(self):
        old = self.store.record(self.record)['id']
        revision = self.store.revision('one')['revision']
        def correct(i):
            try:
                return self.store.record({**self.record,'request_key':str(i),'result':str(i),
                                          'supersedes':old,'expected_revision':revision})['id']
            except ValueError:
                return None
        with concurrent.futures.ThreadPoolExecutor(4) as pool:
            results = list(pool.map(correct, range(4)))
        self.assertEqual(sum(x is not None for x in results),1)
        self.assertEqual(len(self.store.recall('one','')),1)

    def test_snapshot_and_revision_are_read_from_one_transaction(self):
        self.store.record(self.record)
        # Repeated reads around concurrent writes must never claim revision zero
        # for a nonempty journal, or return records from another project.
        def write(i):
            return self.store.record({**self.record,'request_key':str(i),'result':str(i)})
        with concurrent.futures.ThreadPoolExecutor(2) as pool:
            future=pool.submit(lambda:list(map(write,range(20))))
            for _ in range(20):
                value=self.store.recall_snapshot('one','')
                self.assertGreaterEqual(value['revision'],len(value['journal']))
                self.assertTrue(all(x['project']=='one' for x in value['journal']))
            future.result()

    def test_oversized_retrieval_is_bounded_and_explicit(self):
        self.store.record({**self.record,**{k:'x'*12000 for k in ('goal','action','result','evidence','lesson','environment')}})
        result = self.store.recall_snapshot('one','')
        self.assertTrue(result['bounded'])
        self.assertEqual(result['journal'], [])
        self.assertLess(len(json.dumps(result)),48000)

    def test_auxiliary_failures_preserve_authoritative_results_and_warnings(self):
        identity = self.store.record(self.record)['id']
        self.cfg['graph']['enabled']=True
        self.cfg['letta'].update(enabled=True,agent_id='fixture')
        with patch('pi_os_admin.graph.recall',new=AsyncMock(side_effect=TimeoutError)), \
             patch('pi_os_admin.synthesis.synthesize',side_effect=ConnectionError):
            result=dispatch(self.cfg,self.store,'recall',{'project':'one','query':'fixture','include_letta':True})
        self.assertEqual(result['journal'][0]['id'],identity)
        self.assertEqual(len(result['warnings']),2)
        self.assertTrue(result['degraded'])

    def test_slow_auxiliary_result_is_discarded_after_concurrent_correction(self):
        old=self.store.record(self.record)['id']
        self.cfg['letta'].update(enabled=True,agent_id='fixture')
        def synthesize(*args,**kwargs):
            self.store.record({**self.record,'request_key':'new','result':'new','supersedes':old})
            return {'answer':'old synthesis'}
        with patch('pi_os_admin.synthesis.synthesize',side_effect=synthesize):
            result=dispatch(self.cfg,self.store,'recall',{'project':'one','query':'fixture','include_letta':True})
        self.assertEqual(result['journal'][0]['result'],'new')
        self.assertNotIn('letta_synthesis',result)
        self.assertTrue(result['degraded'])

    def test_letta_uses_configured_budget_instead_of_hidden_1024_cap(self):
        self.cfg['repository']='/app'
        self.cfg['model'].update(id='fixture',max_tokens=8192,context_window=32768,auxiliary_extra_body={})
        self.cfg['letta']['agent_id']='fixture-agent'
        proc=Mock(returncode=0,stdout='{}')
        with patch('agent_runtime.services.subprocess.run',return_value=proc) as run:
            letta_setup(self.root,self.cfg)
        args=next(c.args[0] for c in run.call_args_list if '--model-settings' in c.args[0])
        settings=json.loads(args[args.index('--model-settings')+1])
        self.assertEqual(settings['max_tokens'],8192)

    def test_letta_startup_failure_keeps_journal_server_running(self):
        self.cfg['letta']['enabled']=True
        http=Mock(); worker=Mock();worker.poll.return_value=None
        with patch('agent_runtime.services.server',return_value=http) as server, \
             patch('agent_runtime.services.letta_setup',side_effect=RuntimeError), \
             patch('agent_runtime.services.subprocess.Popen',return_value=worker), \
             patch('agent_runtime.services.time.sleep',side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt): memory_service(self.root,self.cfg)
        http.serve_forever.assert_called_once()
        state=server.call_args.args[2]
        self.assertEqual(state['journal'],'ready')
        self.assertEqual(state['letta'],'unavailable:RuntimeError')

    def test_correction_idempotency_includes_its_target_and_preserves_lineage(self):
        first=self.store.record(self.record)['id']
        other=self.store.record({**self.record,'request_key':'other'})['id']
        correction={**self.record,'result':'new','request_key':'correction','supersedes':first}
        result=self.store.record(correction)
        self.assertTrue(self.store.record(correction)['duplicate'])
        with self.assertRaises(ValueError):self.store.record({**correction,'supersedes':other})
        self.assertEqual(self.store.get(result['id'])['payload']['supersedes'],first)
        self.assertTrue(self.store.get(other)['active'])
