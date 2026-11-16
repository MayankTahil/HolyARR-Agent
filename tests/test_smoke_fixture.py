"""Regression for the compact JSON receipt that caused repeated smoke writes."""
import json
import unittest
from mock_llm import has_durable_write


class SmokeFixtureTests(unittest.TestCase):
    def test_durable_receipts_stop_writes_with_both_json_serializers(self):
        for separators in (None, (',', ':')):
            content = json.dumps({'id': 'fixture', 'durable': True}, separators=separators)
            for value in (content, [{'type': 'text', 'text': content}]):
                self.assertTrue(has_durable_write([{'role': 'tool', 'content': value}]))
        for role, content in [('assistant', '{"durable":true}'), ('tool', 'Recall first'),
                              ('tool', '{"durable":false}'), ('tool', '{"durable":"true"}')]:
            self.assertFalse(has_durable_write([{'role': role, 'content': content}]))
