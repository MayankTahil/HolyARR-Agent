import json
import tempfile
import threading
import time
import unittest
from datetime import datetime
from pathlib import Path
from urllib.error import HTTPError, URLError
from zoneinfo import ZoneInfo

from agent_runtime.dreaming import conversation_sources, proposals
from agent_runtime.tasks import TaskScheduler


class TaskTests(unittest.TestCase):
    def setUp(self):
        self.directory=tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root=Path(self.directory.name)
        self.calls=[]
        def invoke(run):
            self.calls.append(dict(run))
            return {'answer':'Done','run_id':'turn-test','session_id':'scheduled-'+run['id'][4:]}
        self.engine=TaskScheduler(self.root,invoke)

    def create(self, **changes):
        return self.engine.control({'action':'create','task':{
            'name':'Review','prompt':'Review local files.','schedule':'0 9 * * 1-5',
            'timezone':'America/Los_Angeles','enabled':False,**changes}})['task']

    def wait(self):
        deadline=time.monotonic()+3
        while time.monotonic()<deadline:
            with self.engine.mutex:
                if self.engine.active is None: return
            time.sleep(.005)
        self.fail('Task did not finish')

    def result(self, receipt):
        return self.engine.control({'action':'result','run_id':receipt['run_id']})

    def test_lifecycle_validation_and_restart(self):
        task=self.create()
        updated=self.engine.control({'action':'update','id':task['id'],'task':{'schedule':'30 7 * * *'}})['task']
        self.assertEqual(updated['schedule'],'30 7 * * *')
        for bad in ({'schedule':'99 * * * *'},{'timezone':'No/SuchPlace'}, {'prompt':' '}, {'enabled':1},{'extra':True}):
            with self.assertRaises((ValueError,KeyError)):
                self.engine.control({'action':'update','id':task['id'],'task':bad})
        self.engine.control({'action':'resume','id':task['id']})
        restored=TaskScheduler(self.root)
        self.assertTrue(restored.control({})['jobs'][0]['enabled'])
        self.engine.control({'action':'pause','id':task['id']})
        self.assertFalse(self.engine.control({})['jobs'][0]['enabled'])
        self.engine.control({'action':'delete','id':task['id']})
        self.assertEqual(self.engine.control({})['jobs'],[])
        self.assertEqual((self.root/'tasks.json').stat().st_mode & 0o777,0o600)

    def test_cron_timezone_deduplication_survives_restart(self):
        self.create(enabled=True)
        timestamp=datetime(2026,10,16,9,0,tzinfo=ZoneInfo('America/Los_Angeles')).timestamp()
        self.engine.tick(timestamp-60)
        self.assertEqual(self.calls,[])
        self.engine.tick(timestamp)
        self.wait()
        self.engine.tick(timestamp+10)
        self.engine=TaskScheduler(self.root,self.engine.invoke)
        self.engine.tick(timestamp+20)
        self.wait()
        self.assertEqual(len(self.calls),1)
        self.assertEqual(self.calls[0]['trigger'],'scheduled')
        # No catch-up run for the next weekday's missed 09:00 slot.
        self.engine.tick(timestamp+3*86400+60)
        self.assertEqual(len(self.calls),1)

    def test_queue_serializes_and_saves_distinct_sessions(self):
        task=self.create()
        entered,release=threading.Event(),threading.Event()
        original=self.engine.invoke
        def slow(run):
            entered.set()
            release.wait(2)
            return original(run)
        self.engine.invoke=slow
        first=self.engine.control({'action':'run','id':task['id']})
        second=self.engine.control({'action':'run','id':task['id']})
        self.engine.tick()
        try:
            self.assertTrue(entered.wait(1))
            self.engine.tick()
            self.assertEqual(self.result(first)['status'],'running')
            self.assertEqual(self.result(second)['status'],'queued')
        finally: release.set()
        self.wait()
        self.engine.tick()
        self.wait()
        self.assertEqual(len(self.calls),2)
        self.assertNotEqual(self.result(first)['session_id'],self.result(second)['session_id'])
        self.assertEqual(self.result(first)['answer'],'Done')
        self.assertNotIn('prompt',self.result(first))
        self.assertNotIn('answer',self.engine.control({'action':'history'})['runs'][0])

    def test_only_proven_busy_requests_retry(self):
        task=self.create()
        original=self.engine.invoke
        attempts=[]
        def busy_once(run):
            attempts.append(run['id'])
            if len(attempts)==1: raise HTTPError('http://agent',409,'Busy',{},None)
            return original(run)
        self.engine.invoke=busy_once
        receipt=self.engine.control({'action':'run','id':task['id']})
        self.engine.tick()
        self.wait()
        result=self.result(receipt)
        self.assertEqual(result['status'],'queued')
        self.engine.tick(result['next_attempt']-1)
        self.assertEqual(len(attempts),1)
        self.engine.tick(result['next_attempt'])
        self.wait()
        self.assertEqual(self.result(receipt)['status'],'completed')
        self.assertEqual(self.result(receipt)['attempts'],2)

    def test_uncertain_failures_and_busy_expiry_are_not_replayed(self):
        task=self.create()
        for error,status in [(URLError('connection lost'),'failed_unknown'),
                             (HTTPError('http://agent',502,'Failed',{},None),'failed'),
                             (HTTPError('http://agent',409,'Busy',{},None),'skipped_busy')]:
            with self.subTest(status=status):
                def fail(run): raise error
                self.engine.invoke=fail
                receipt=self.engine.control({'action':'run','id':task['id']})
                self.engine.state['runs'][-1]['created']-=601
                self.engine.tick()
                self.wait()
                self.assertEqual(self.result(receipt)['status'],status)
                self.engine.tick(time.time()+3600)
                self.assertEqual(self.result(receipt)['attempts'],1)

    def test_restart_does_not_replay_an_accepted_turn(self):
        task=self.create()
        uncertain=self.engine.control({'action':'run','id':task['id']})
        queued=self.engine.control({'action':'run','id':task['id']})
        self.engine.state['runs'][0]['status']='running'
        self.engine.save()  # Simulate process death after the running marker was saved.
        self.engine=TaskScheduler(self.root,self.engine.invoke)
        self.engine.tick()
        self.wait()
        self.assertEqual(self.result(uncertain)['status'],'interrupted_unknown')
        self.assertEqual(self.result(queued)['status'],'completed')
        self.assertEqual(len(self.calls),1)

    def test_edit_pause_delete_do_not_resurrect_busy_scheduled_runs(self):
        for action in ('update','pause','delete'):
            with self.subTest(action=action):
                task=self.create(enabled=True,schedule='* * * * *')
                entered,release=threading.Event(),threading.Event()
                def busy(run):
                    entered.set()
                    release.wait(2)
                    raise HTTPError('http://agent',409,'Busy',{},None)
                self.engine.invoke=busy
                self.engine.tick()
                try:
                    self.assertTrue(entered.wait(1))
                    run_id=self.engine.active
                    self.engine.control({'action':action,'id':task['id'],'task':{'prompt':'Changed brief'}})
                finally: release.set()
                self.wait()
                self.assertEqual(self.result({'run_id':run_id})['status'],'cancelled')
                if action!='delete': self.engine.control({'action':'delete','id':task['id']})

    def test_limits_and_cancelling_pending_runs(self):
        task=self.create()
        for _ in range(32): self.engine.control({'action':'run','id':task['id']})
        with self.assertRaises(ValueError): self.engine.control({'action':'run','id':task['id']})
        self.engine.control({'action':'delete','id':task['id']})
        self.engine.tick()
        self.assertEqual(self.calls,[])
        self.assertTrue(all(run['status']=='cancelled' for run in self.engine.state['runs']))
        for _ in range(50): self.create()
        with self.assertRaises(ValueError): self.create()

    def test_automated_briefs_cannot_become_human_preferences(self):
        sessions=self.root/'sessions';sessions.mkdir()
        for identity in ('scheduled-test','default'):
            records=[{'type':'session','id':identity}, {'type':'message','id':'m1',
                'message':{'role':'user','content':'I prefer concise answers.'}}]
            (sessions/(identity+'.jsonl')).write_text('\n'.join(json.dumps(r) for r in records))
        sources=conversation_sources(self.root,10)
        self.assertEqual({s['actor'] for s in sources},{'user','scheduled_task'})
        items=[{'kind':'preference','text':'Concise','evidence':[{'source_id':s['id'],'quote':s['text']}]} for s in sources]
        valid,rejected=proposals(json.dumps({'proposals':items}),sources,10)
        self.assertEqual(len(valid),1)
        self.assertEqual(len(rejected),1)


if __name__=='__main__': unittest.main()
