import importlib.util
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock,patch
from urllib.error import HTTPError,URLError

spec=importlib.util.spec_from_file_location('interact',Path(__file__).resolve().parents[1]/'scripts/interact.py')
client=importlib.util.module_from_spec(spec);spec.loader.exec_module(client)


class InteractionTests(unittest.TestCase):
    def setUp(self):
        temporary=tempfile.TemporaryDirectory();self.addCleanup(temporary.cleanup)
        self.root=Path(temporary.name)
        self.token='synthetic-api-token-00000000000000'
        (self.root/'.env').write_text('AGENT_PORT=8788\nAGENT_API_TOKEN='+self.token+'\n')

    def test_one_attributed_request_and_private_receipt(self):
        response={'answer':'done','session_id':'test','run_id':'turn-test'}
        opener=Mock();opener.open.return_value=io.BytesIO(json.dumps(response).encode())
        with patch.object(client,'build_opener',return_value=opener):
            result=client.send('Read the fixture.','test',root=self.root)
        self.assertEqual(result['status'],'answered')
        opener.open.assert_called_once()
        request=opener.open.call_args.args[0]
        payload=json.loads(request.data)
        self.assertEqual(payload['session_id'],'test')
        self.assertTrue(payload['message'].startswith(client.PREFIX))
        self.assertNotIn(self.token,str(payload))
        path=Path(result['receipt'])
        self.assertEqual(path.stat().st_mode&0o777,0o600)
        self.assertEqual(json.loads(path.read_text())['origin'],'operator')

    def test_rejections_and_uncertain_failures_are_not_retried(self):
        for error,status in [(HTTPError('http://test',409,'busy',{},None),'not_started'),
                             (HTTPError('http://test',502,'failed',{},None),'uncertain'),
                             (URLError('broken connection'),'uncertain')]:
            with self.subTest(status=status):
                opener=Mock();opener.open.side_effect=error
                with patch.object(client,'build_opener',return_value=opener):
                    result=client.send('Do the fixture.','test',root=self.root)
                self.assertEqual(result['status'],status);opener.open.assert_called_once()
                self.assertNotIn('answer',result)

    def test_invalid_inputs_are_not_sent_and_response_token_is_scrubbed(self):
        with patch.object(client,'build_opener') as opener:
            for message,session in [('x','../bad'),('','test'),(self.token,'test')]:
                with self.assertRaises(ValueError):client.send(message,session,root=self.root)
            opener.assert_not_called()
        opener=Mock();opener.open.return_value=io.BytesIO(json.dumps({'answer':self.token,'run_id':'turn-x'}).encode())
        with patch.object(client,'build_opener',return_value=opener):
            result=client.send('x','test',root=self.root)
        self.assertNotIn(self.token,json.dumps(result))
        self.assertNotIn(self.token,Path(result['receipt']).read_text())
