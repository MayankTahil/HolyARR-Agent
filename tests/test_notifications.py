import concurrent.futures
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
from agent_runtime.notifications import control


class MailboxTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
    def tearDown(self): self.temp.cleanup()
    def publish(self, ident='one', **extra):
        return control(self.root, {'action':'publish', 'id':ident, 'text':'**Synthetic** message', **extra})
    def test_receive_is_not_read_and_speech_is_claimed_once(self):
        self.publish(delivery='speak')
        first = control(self.root, {'action':'receive'})['items'][0]
        self.assertTrue(first['fresh']); self.assertFalse(first['read'])
        again = control(self.root, {'action':'receive'})['items'][0]
        self.assertFalse(again['fresh']); self.assertFalse(again['read'])
        control(self.root, {'action':'read', 'id':'one'})
        self.assertTrue(control(self.root, {'action':'list'})['items'][0]['read'])
    def test_idempotence_and_session_isolation(self):
        self.publish()
        self.assertTrue(self.publish()['duplicate'])
        self.assertEqual(control(self.root, {'action':'list', 'session_id':'other'})['items'], [])
        with self.assertRaises(ValueError): self.publish(text='different')
        with self.assertRaises(ValueError): control(self.root, {'action':'read','id':'one','session_id':'other'})
        self.assertEqual(len(control(self.root, {'action':'list'})['items']),1)
    def test_concurrent_receivers_claim_only_once(self):
        self.publish()
        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
            values = list(pool.map(lambda _: control(self.root, {'action':'receive'})['items'][0]['fresh'], range(4)))
        self.assertEqual(sum(values),1)
    def test_reject_bad_payloads(self):
        for extra in ({'delivery':'execute'}, {'text':' '}, {'text':'a'*16001}, {'session_id':'../escape'}, {'id':'../escape'}):
            with self.assertRaises(ValueError): self.publish(**extra)
    def test_read_retention_does_not_drop_unread(self):
        self.publish('unread')
        for n in range(105):
            self.publish(str(n)); control(self.root, {'action':'read','id':str(n)})
        items=control(self.root, {'action':'receive'})['items']
        self.assertEqual(len(items),101)
        self.assertIn('unread',[x['id'] for x in items])

if __name__ == '__main__': unittest.main()
