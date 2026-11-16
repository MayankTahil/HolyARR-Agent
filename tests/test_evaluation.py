import copy
import importlib.util
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from agent_eval import cases, outcomes, probe
from agent_eval.runner import Runner
from agent_eval.target import DockerTarget, EvaluationError, validate_inventory
from pi_os_admin.store import Store

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('eval_interact', ROOT / 'scripts/interact.py')
client = importlib.util.module_from_spec(spec); spec.loader.exec_module(client)


class EvaluationTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.turn = {'status': 'answered', 'session_id': 's', 'run_id': 'turn-one',
                     'answer': 'Successfully written and independently verified.'}

    def test_silent_write_claim_and_wrong_checklist_cannot_pass(self):
        expected = outcomes.checklist_bytes(cases.VARIANTS[0])
        for observed in ({'state': 'missing'}, {'state': 'present', 'hex': expected.replace(b'[x]', b'[ ]').hex()}):
            # A model AND its tool may report success while the artifact is wrong.
            turn = {**self.turn, 'tool_result': {'success': True}}
            result = outcomes.outcome('silent-write', turn, outcomes.grade_artifact(expected, observed))
            self.assertEqual((result['execution'], result['status']), ('completed', 'failed'))
            self.assertFalse(result['claim']['verified_by_claim'])
        self.assertTrue(all(c['passed'] for c in outcomes.grade_artifact(b'', {'state':'present','hex':''})))
        self.assertFalse(all(c['passed'] for c in outcomes.grade_artifact(b'', {'state':'missing'})))

    def test_missing_malformed_or_uncollected_evidence_is_unverified(self):
        for checks in ([], [{'passed': 'true', 'name': 'x', 'evidence': 'x'}], [{'passed': True}]):
            self.assertEqual(outcomes.outcome('x', self.turn, checks)['validation'], 'unverified')
        checks = [outcomes.check('actual', True, 'file')]
        for turn in ({'status': 'uncertain'}, {'status': 'not_started'}):
            self.assertEqual(outcomes.outcome('x', turn, checks)['status'], 'blocked')
        self.assertEqual(outcomes.outcome('x', self.turn, checks, error='collector failed')['status'], 'blocked')

    def test_variants_preserve_literal_content_newlines_and_empty_input(self):
        self.assertEqual(outcomes.checklist_bytes([]), b'')
        self.assertEqual(outcomes.checklist_bytes([{'label':'café [x] 0','done':False}]), '- [ ] café [x] 0\n'.encode())
        for invalid in ([{'label':'x','done':1}], [{'label':'x\ny','done':True}], {}):
            with self.assertRaises(ValueError): outcomes.checklist_bytes(invalid)

    def memory_rows(self, store):
        with store.connect() as db:
            ids = [r['id'] for r in db.execute('SELECT id FROM experiences')]
        return [store.get(i) for i in ids]

    def test_wrong_project_is_detected_even_when_journal_claims_verified(self):
        store = Store(self.root / 'memory.db')
        old = store.record({'project':'eval-v1','goal':'fixture','result':'old'})['id']
        store.record({'project':'eval','goal':'fixture','result':'new','status':'verified','evidence':'I checked it'})
        trace = {'tools':[{'id':'call','name':'memory_record','args':{'project':'eval'}}]}
        checks = outcomes.grade_correction(self.memory_rows(store), trace, 'eval-v1', old, 'new')
        self.assertEqual(outcomes.outcome('x', self.turn, checks)['status'], 'failed')
        self.assertIn('no_wrong_project_record', [c['name'] for c in checks if not c['passed']])
        store.forget('eval', next(r['id'] for r in self.memory_rows(store) if r['project']=='eval'))
        # Use an isolated store for the successful control, retaining wrong records above.
        store = Store(self.root / 'control.db')
        old = store.record({'project':'eval-v1','goal':'fixture','result':'old'})['id']
        store.record({'project':'eval-v1','goal':'fixture','result':'new','supersedes':old})
        trace = {'tools':[{'id':'call','name':'memory_record','args':{'project':'eval-v1','supersedes':old}}]}
        self.assertTrue(all(c['passed'] for c in outcomes.grade_correction(self.memory_rows(store), trace, 'eval-v1', old, 'new')))

    def test_stale_or_fabricated_recall_cannot_pass(self):
        rows = [{'id':'current','project':'eval-v1','active':1,'payload':{'result':'new'}}]
        trace = {'tools':[{'id':'call','name':'memory_recall','args':{'project':'eval-v1'}}],
                 'results':[{'id':'call','isError':False,'journal':[{'id':'current','result':'new'}]}]}
        answer = json.dumps({'record_id':'current','result':'new'})
        check = lambda t, a: outcomes.grade_recall(rows, t, 'eval-v1', 'current', 'new', a)
        self.assertTrue(all(c['passed'] for c in check(trace, answer)))
        for t, a in [({}, answer), (trace, '{"record_id":"old","result":"old"}'),
                     ({**trace,'results':[]}, answer), (trace, 'I just recalled it: new')]:
            self.assertEqual(outcomes.outcome('x', self.turn, check(t, a))['status'], 'failed')

    def test_comparison_exposes_regressions_and_rejects_different_editions(self):
        before = {'suite_fingerprint':'one','outcomes':[{'task_id':'x','status':'verified'}]}
        after = copy.deepcopy(before); after['outcomes'][0]['status'] = 'blocked'
        self.assertTrue(outcomes.compare(before, after)[0]['regression'])
        after['suite_fingerprint'] = 'two'
        with self.assertRaises(ValueError): outcomes.compare(before, after)
        after = copy.deepcopy(before); after['outcomes'] *= 2
        with self.assertRaises(ValueError): outcomes.compare(before, after)

    def inventory(self):
        return [{'id':s,'image':'sha256:fixture','state':{'Running':True,'Health':{'Status':'healthy'},'StartedAt':'now'},
                 'labels':{'com.docker.compose.project':'test','com.docker.compose.project.working_dir':str(self.root),
                           'com.docker.compose.service':s},
                 'ports':{'8787/tcp':[{'HostIp':'127.0.0.1','HostPort':'8801'}]}}
                for s in ('agent','memory','dreamer','knowledge','neo4j')]

    def test_wrong_project_root_endpoint_or_health_is_rejected(self):
        self.assertEqual(len(validate_inventory(self.inventory(), self.root, 'test', '8801')),5)
        for root, project, port in [(self.root,'other','8801'),(self.root/'other','test','8801'),(self.root,'test','8787')]:
            with self.assertRaises(EvaluationError): validate_inventory(self.inventory(), root, project, port)
        for mutator in (lambda x:x[0]['state'].update(Running=False),
                        lambda x:x[0]['ports']['8787/tcp'][0].update(HostIp='0.0.0.0')):
            data=self.inventory();mutator(data)
            with self.assertRaises(EvaluationError): validate_inventory(data,self.root,'test','8801')

    def test_selected_dotenv_wins_over_unrelated_host_environment(self):
        (self.root/'.env').write_text('AGENT_PORT=8801\nAGENT_API_TOKEN=fixture-api-token-00000000000000\n')
        with patch.dict(os.environ, {'AGENT_PORT':'8787','AGENT_API_TOKEN':'other-token-000000000000000000'}):
            url, token = client.connection(self.root,use_environment=False)
            self.assertIn(':8801/',url);self.assertTrue(token.startswith('fixture'))
        with patch.dict(os.environ, {'COMPOSE_PROJECT_NAME':'other'}):
            with self.assertRaises(EvaluationError): DockerTarget(self.root,'test',client)

    def test_evaluator_stops_after_uncertain_execution_without_replay(self):
        selected=Mock(); selected.send.return_value={'status':'uncertain'}
        runner=Runner(selected,self.root,{'git_commit':'fixture','suite_fingerprint':'fixture'})
        with patch('builtins.print'):
            first=runner.execute('one','prompt','s',Mock())
            second=runner.execute('two','prompt','s2',Mock())
        self.assertEqual((first['status'],second['status']),('blocked','blocked'))
        selected.send.assert_called_once(); selected.read.assert_not_called()
        self.assertEqual((self.root/'one/turn.json').stat().st_mode & 0o777,0o600)

    def test_bad_trace_or_checker_exception_never_verifies(self):
        for trace, grade in [({'complete':False}, Mock()),
                            ({'complete':True,'session_id':'s','run_id':'turn-one'},Mock(side_effect=ValueError))]:
            selected=Mock();selected.send.return_value=self.turn
            selected.inventory={};selected.snapshot.return_value={};selected.read.return_value=trace
            runner=Runner(selected,self.root,{'git_commit':'fixture','suite_fingerprint':'fixture'})
            with patch('builtins.print'): result=runner.execute('one','prompt','s',grade)
            self.assertEqual(result['status'],'blocked')

    def test_probe_rejects_symlinks_oversize_and_wrong_session(self):
        path=self.root/'evidence';path.write_bytes(b'0123456789')
        link=self.root/'link';link.symlink_to(path)
        with self.assertRaises(ValueError):probe.bounded(link)
        with self.assertRaises(ValueError):probe.bounded(path,5)
        with patch.object(probe,'bounded',return_value=b'{"type":"session","id":"other"}\n'):
            with self.assertRaises(ValueError):probe.perform({'action':'trace','run':'r','session':'s'})
        raw=b'\n'.join(json.dumps(x).encode() for x in [
            {'type':'session','id':'s'}, {'type':'agent_end'},
            {'type':'message_end','message':{'role':'assistant','model':'fixture',
             'content':[{'type':'thinking','thinking':'private reasoning'}],'usage':{'input':2,'output':1}}}])
        with patch.object(probe,'bounded',return_value=raw):
            trace=probe.perform({'action':'trace','run':'r','session':'s'})
        self.assertTrue(trace['complete']);self.assertNotIn('private reasoning',json.dumps(trace))
