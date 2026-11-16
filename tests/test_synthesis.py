import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch
from pi_os_admin.config import defaults
from pi_os_admin.store import Store
from pi_os_admin.synthesis import synthesize


class SynthesisTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup);self.root=Path(tmp.name)
        self.cfg=defaults();self.cfg['letta'].update(enabled=True,agent_id='fixture')
        self.cfg['model']['auxiliary_extra_body']={}
        self.store=Store(self.root/'journal.sqlite3')
        self.id=self.store.record({'project':'demo','goal':'fixture','result':'Mira maintains Atlas.'})['id']
        self.record=self.store.recall('demo','')[0]
        self.file=self.root/'letta-backend/memfs/fixture/memory/projects/demo'/f'{self.id}.md'
        self.file.parent.mkdir(parents=True);self.file.write_text('# Projection\n'+json.dumps(self.store.get(self.id)))

    def call(self, content=None, finish='stop'):
        value=content or {'answer':'Mira maintains Atlas.','citations':[{'id':self.id,'quote':'Mira maintains Atlas.'}]}
        response=Mock();response.__enter__=Mock(return_value=response);response.__exit__=Mock(return_value=False)
        response.read.return_value=json.dumps({'choices':[{'finish_reason':finish,'message':{'content':json.dumps(value)}}],
                                             'usage':{'prompt_tokens':100,'completion_tokens':30}}).encode()
        opener=Mock();opener.open.return_value=response
        with patch('pi_os_admin.synthesis.build_opener',return_value=opener):
            result=synthesize(self.cfg,'demo','Who maintains Atlas?',[self.record],root=self.root)
        return result,json.loads(opener.open.call_args.args[0].data)

    def test_single_call_has_no_tools_or_history_and_checks_citations(self):
        result,body=self.call()
        self.assertEqual(result['model_calls'],1);self.assertEqual(result['tool_calls'],0)
        self.assertNotIn('tools',body);self.assertEqual(len(body['messages']),2)
        self.assertLess(body['max_tokens'],8192);self.assertEqual(result['citations'][0]['id'],self.id)

    def test_missing_stale_or_wrong_scope_projection_fails_before_inference(self):
        with patch('pi_os_admin.synthesis.build_opener') as network:
            for record in [{**self.record,'generation':99},{**self.record,'project':'other'}]:
                with self.assertRaises(ValueError):synthesize(self.cfg,'demo','',[record],root=self.root)
            self.file.unlink()
            with self.assertRaises(FileNotFoundError):synthesize(self.cfg,'demo','',[self.record],root=self.root)
            network.assert_not_called()

    def test_invented_citation_and_truncated_completion_cannot_pass(self):
        for content in [{'answer':'invented','citations':[{'id':self.id,'quote':'Tomas maintains Atlas.'}]},
                        {'answer':'invented','citations':[{'id':'other','quote':'Mira maintains Atlas.'}]}]:
            with self.assertRaises(ValueError):self.call(content)
        with self.assertRaises(ValueError):self.call(finish='length')

    def test_empty_evidence_needs_no_model(self):
        with patch('pi_os_admin.synthesis.build_opener') as network:
            result=synthesize(self.cfg,'demo','',[],root=self.root)
            self.assertEqual(result['model_calls'],0);network.assert_not_called()

    def test_timeout_is_not_retried(self):
        opener=Mock();opener.open.side_effect=TimeoutError
        with patch('pi_os_admin.synthesis.build_opener',return_value=opener):
            with self.assertRaises(TimeoutError):synthesize(self.cfg,'demo','',[self.record],root=self.root)
        self.assertEqual(opener.open.call_count,1)

    def test_projected_symlink_is_rejected_before_inference(self):
        other=self.root/'other.md';self.file.rename(other);self.file.symlink_to(other)
        with patch('pi_os_admin.synthesis.build_opener') as network:
            with self.assertRaises(ValueError):
                synthesize(self.cfg,'demo','',[self.record],root=self.root)
            network.assert_not_called()
