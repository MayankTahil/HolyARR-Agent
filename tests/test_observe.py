import importlib.util
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

spec = importlib.util.spec_from_file_location('observe', Path(__file__).resolve().parents[1] / 'scripts/observe.py')
observe = importlib.util.module_from_spec(spec)
spec.loader.exec_module(observe)


class ObserverTests(unittest.TestCase):
    def test_session_filter_excludes_tool_results_and_tolerates_partial_record(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'sessions').mkdir()
            for identity in ('owner', 'other'):
                events = [{'type': 'session', 'id': identity},
                          {'type': 'message', 'message': {'role': 'user', 'content': 'hello ' + identity}},
                          {'type': 'message', 'message': {'role': 'toolResult', 'content': 'private tool output'}},
                          {'type': 'message', 'message': {'role': 'assistant', 'content': [{'type': 'text', 'text': 'done'}]}}]
                (root / 'sessions' / (identity + '.jsonl')).write_text('\n'.join(map(json.dumps, events)) + '\n{"partial":')
            result = observe.inspect(root, session_id='owner')
            self.assertEqual([m['text'] for m in result['sessions'][0]['messages']], ['hello owner', 'done'])
            self.assertNotIn('private tool output', json.dumps(result))
            self.assertEqual(len(observe.inspect(root)['sessions']), 2)

    def test_tool_summary_excludes_arguments_and_redacts_known_credentials(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            run = root / 'runs' / 'turn-test'
            run.mkdir(parents=True)
            events = [{'type': 'tool_execution_end', 'toolName': 'bash', 'isError': True, 'args': {'secret': 'hidden'}},
                      {'type': 'message_end', 'message': {'role': 'assistant', 'stopReason': 'stop', 'usage': {'totalTokens': 7}}}]
            (run / 'events.jsonl').write_text('\n'.join(map(json.dumps, events)))
            result = observe.inspect(root, run_id='latest')
            self.assertEqual(result['tools'], [{'name': 'bash', 'error': True}])
            self.assertNotIn('hidden', json.dumps(result))
            with patch.dict(os.environ, {'LLM_API_KEY': 'test-secret-value'}):
                self.assertNotIn('test-secret-value', observe.render({'text': 'test-secret-value'}))
            with self.assertRaises(ValueError):
                observe.inspect(root, run_id='../../config')


if __name__ == '__main__':
    unittest.main()
