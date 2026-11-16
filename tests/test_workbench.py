import curses
import importlib.util
import io
import json
import os
import shlex
import shutil
import subprocess
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from agent_workbench.server import make_server
from agent_workbench.snapshot import Reader, identifier, jsonl
from pi_os_admin.store import Store

spec = importlib.util.spec_from_file_location('workbench', Path(__file__).resolve().parents[1]/'scripts/workbench.py')
desk = importlib.util.module_from_spec(spec)
spec.loader.exec_module(desk)


class WorkbenchTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        for name in ('agent','memory','dream','work'):
            (self.root/name).mkdir()
        (self.root/'agent/config.json').write_text(json.dumps({'model':{'id':'test','api_key':'secret-model-key'},'memory':{'token':'secret-memory-token'}}))
        self.reader = Reader(*(self.root/name for name in ('agent','memory','dream','work')))

    def events(self, name, events, session=False):
        path = self.root/'agent'/('sessions' if session else 'runs')/name
        if session:path = path.with_suffix('.jsonl')
        else:path = path/'events.jsonl'
        path.parent.mkdir(parents=True,exist_ok=True)
        path.write_text('\n'.join(map(json.dumps,events))+'\n{"partial":')
        return path

    def test_trace_redacts_credentials_and_ignores_thinking(self):
        path = self.events('turn-test',[
            {'type':'session','id':'owner'},
            {'type':'tool_execution_start','toolCallId':'one','toolName':'bash','args':{'command':'secret-model-key','token':'another-key'}},
            {'type':'tool_execution_update','toolCallId':'one','partialResult':{'text':'partial'}},
            {'type':'tool_execution_end','toolCallId':'one','isError':True,'result':{'text':'\x1b[31mfailed\x1b[0m secret-memory-token'}},
            {'type':'message_end','message':{'role':'assistant','stopReason':'stop','usage':{'input':12,'output':4},
             'content':[{'type':'thinking','thinking':'PRIVATE THOUGHTS'},{'type':'text','text':'I could not complete the task.'}]}},
            {'type':'agent_settled','aborted':False}])
        path.with_name('stderr.log').write_text('error secret-model-key')
        value = self.reader.run(path)
        self.assertEqual((value['tools'],value['tool_errors'],value['state']),(1,1,'settled'))
        self.assertEqual(value['usage']['input'],12)
        self.assertEqual(value['timeline'][0]['state'],'error')
        serialized = json.dumps(value)
        for excluded in ('secret-model-key','secret-memory-token','another-key','PRIVATE THOUGHTS','\\u001b'):
            self.assertNotIn(excluded,serialized)
        self.assertIn('I could not complete',serialized)
        self.assertIsNone(value['cost'])

    def test_sessions_and_latest_run_follow_selected_conversation(self):
        for name in ('owner','other'):
            events = [{'type':'session','id':name},{'type':'message','message':{'role':'user','content':'hello '+name}},
                      {'type':'message','message':{'role':'toolResult','content':'not conversation text'}}]
            self.events(name,events,True)
            self.events('turn-'+name,[{'type':'session','id':name}])
        with patch.object(self.reader,'health',return_value=[]):
            value = self.reader.snapshot('owner')
        self.assertEqual(value['messages'][0]['text'],'hello owner')
        self.assertEqual(len(value['messages']),1)
        self.assertEqual(value['trace']['session_id'],'owner')
        self.assertIsNone(self.reader.runs('absent','latest')[1])
        self.assertEqual(self.reader.runs('owner','turn-other')[1]['session_id'],'other')

    def test_bounded_tail_tolerates_partial_lines_and_rejects_symlink(self):
        path = self.events('turn-big',[{'type':'session','id':'owner'}, {'padding':'x'*3000},{'type':'agent_settled'}])
        header,events,truncated = jsonl(path,budget=512)
        self.assertEqual(header['id'],'owner')
        self.assertTrue(truncated)
        self.assertEqual(events,[{'type':'agent_settled'}])
        alias = path.with_name('alias.jsonl');alias.symlink_to(path)
        self.assertEqual(jsonl(alias),({},[],True))
        for value in ('../secret','/config','a/b','','a'*65,None):
            with self.assertRaises(ValueError):identifier(value)

    def test_memory_is_read_only_and_project_scoped_including_corrections(self):
        path = self.root/'memory/memory.sqlite3'
        store = Store(path)
        original = store.record({'project':'owner','goal':'Original','result':'old'})
        store.record({'project':'owner','goal':'Correction','result':'new','supersedes':original['id']})
        store.record({'project':'other','goal':'Private other project','result':'other'})
        before = path.read_bytes()
        value = self.reader.memories('owner')
        self.assertEqual(len(value['items']),2)
        self.assertEqual({x['lifecycle'] for x in value['items']},{'active','superseded'})
        self.assertNotIn('Private other project',json.dumps(value['items']))
        self.assertEqual(path.read_bytes(),before)

    def test_readonly_wal_failure_uses_existing_non_model_catalog(self):
        (self.root/'memory/memory.sqlite3').touch()
        answers = [{'items':[{'created':2,'id':'new'}]},{'items':[{'created':1,'id':'old'}]}, {'projections':[]}]
        def fake(req,**_):return io.BytesIO(json.dumps(answers.pop(0)).encode())
        with patch('agent_workbench.snapshot.sqlite3.connect',side_effect=__import__('sqlite3').OperationalError), \
             patch('agent_workbench.snapshot.urlopen',side_effect=fake) as http:
            value = self.reader.memories('owner')
        self.assertEqual([i['id'] for i in value['items']],['new','old'])
        self.assertEqual([c.args[0].full_url for c in http.call_args_list],
                         ['http://memory:7431/v1/catalog']*2+['http://memory:7431/healthz'])
        self.assertIn('Superseded entries',value['note'])

    def test_http_auth_selection_validation_relay_once_and_uncertain_failures(self):
        upstream = Mock(return_value={'answer':'safe secret-model-key','run_id':'turn-one'})
        with patch.object(self.reader,'snapshot',return_value={'selection':{'session':'owner'}}) as snapshot:
            server = make_server('127.0.0.1',0,self.reader,'test-workbench-token-32-characters',upstream)
            thread = threading.Thread(target=server.serve_forever,daemon=True);thread.start()
            self.addCleanup(server.server_close);self.addCleanup(server.shutdown)
            base = 'http://127.0.0.1:'+str(server.server_port)
            def call(route,body=None,auth=True):
                req = Request(base+route,data=json.dumps(body).encode() if body is not None else None,
                              headers={'Authorization':'Bearer test-workbench-token-32-characters'} if auth else {})
                try:
                    with urlopen(req) as result:return result.status,json.load(result)
                except HTTPError as result:
                    with result:return result.code,json.load(result)
            self.assertEqual(call('/healthz',auth=False)[0],200)
            self.assertEqual(call('/v1/snapshot',auth=False)[0],401)
            for route in ('/v1/snapshot?session=../config','/v1/snapshot?session=a&session=b','/v1/snapshot?url=http://other'):
                self.assertEqual(call(route)[0],400)
            self.assertEqual(call('/v1/snapshot?session=owner')[0],200)
            self.assertEqual(call('/v1/snapshot?session=owner')[0],200)
            snapshot.assert_called_once_with('owner','default','latest')
            upstream.assert_not_called()
            self.assertEqual(call('/v1/chat',{'message':'hello','url':'http://other'})[0],400)
            self.assertEqual(call('/v1/record',{'goal':'not allowed'})[0],404)
            status,value = call('/v1/chat',{'message':'hello','session_id':'owner'})
            self.assertEqual(status,200);self.assertEqual(value['answer'],'safe [REDACTED]')
            upstream.assert_called_once_with({'message':'hello','session_id':'owner'})
            for error,expected in [(HTTPError(base,409,'busy',{},None),409),(TimeoutError(),502)]:
                upstream.reset_mock();upstream.side_effect=error
                self.assertEqual(call('/v1/chat',{'message':'hello'})[0],expected)
                self.assertEqual(upstream.call_count,1)

    def test_pasted_newlines_do_not_dispatch_and_busy_draft_is_preserved(self):
        pane = desk.Pane('chat')
        with patch.object(pane,'submit') as submit:
            for key in '\x1b[200~first\nsecond\x1b[201~':pane.key(key)
            submit.assert_not_called()
            self.assertEqual(pane.input,'first\nsecond')
            pane.key('\n');submit.assert_called_once()
        pane.busy=True
        with patch('threading.Thread') as spawn:
            pane.submit();spawn.assert_not_called()
        self.assertEqual(pane.input,'first\nsecond')

    def test_ui_handles_empty_views_scrolls_and_shares_private_selection(self):
        for view in desk.TITLES:self.assertTrue(desk.rows(view,{}))
        with patch.object(desk,'PRIVATE',self.root/'ui'):
            desk.state({'session':'owner','run':'turn-test'})
            self.assertEqual(desk.state()['session'],'owner')
            self.assertEqual((self.root/'ui/selection.json').stat().st_mode & 0o777,0o600)
            with self.assertRaises(ValueError):desk.state({'session':'../../no'})
        pane = desk.Pane('health');pane.key(curses.KEY_NPAGE)
        self.assertEqual(pane.offset,10)
        pane.key('g');self.assertEqual(pane.offset,0)
        pane = desk.Pane('trace');pane.key(curses.KEY_PPAGE)
        self.assertEqual(pane.offset,10)
        pane.key('G');self.assertEqual(pane.offset,0)

    def test_terminal_profile_launches_its_checkout_with_quoted_paths(self):
        # Exercise the actual shell launcher from an unrelated working directory.
        root=self.root/"Developer's workspace $(touch SHOULD_NOT_EXIST)"
        (root/'terminal').mkdir(parents=True)
        shutil.copy(desk.ROOT/'terminal/Agent Workspace.command',root/'terminal/Agent Workspace.command')
        stub=root/'agent'
        stub.write_text('#!/bin/sh\nprintf "%s\\n" "$PWD" "$@"\n')
        stub.chmod(0o700)
        with patch.object(desk,'ROOT',root), patch.object(desk,'PRIVATE',root/'private/workbench'), \
             patch('builtins.print'):
            target=desk.terminal_profile('Research Agent')
            first=json.loads(target.read_text())['Profiles'][0]
            desk.terminal_profile('Renamed Profile')
            second=json.loads(target.read_text())['Profiles'][0]
            self.assertEqual(first['Guid'],second['Guid'])
            self.assertEqual(target.stat().st_mode & 0o777,0o600)
            command=shlex.split(second['Command'])+['--no-start']
            result=subprocess.run(command,cwd=self.root,text=True,capture_output=True,check=True)
            self.assertEqual(result.stdout.splitlines(),[str(root),'desk','--no-start'])
            self.assertFalse((self.root/'SHOULD_NOT_EXIST').exists())
            target.write_text('{"Profiles":[{"Guid":"somebody-else"}]}')
            with self.assertRaises(SystemExit):desk.terminal_profile()

    def test_iterm_install_is_scoped_to_one_profile_per_checkout(self):
        home=self.root/'home'
        profiles=home/'Library/Application Support/iTerm2/DynamicProfiles'
        profiles.mkdir(parents=True)
        unrelated=profiles/'other.json'
        unrelated.write_text('{"Profiles":[]}')
        with patch.object(Path,'home',return_value=home), patch.object(desk.sys,'platform','darwin'), \
             patch('builtins.print'):
            with patch.object(desk,'ROOT',self.root/'first'):
                first=desk.terminal_profile('First',install=True)
                desk.terminal_profile('First updated',install=True)
            with patch.object(desk,'ROOT',self.root/'second'):
                second=desk.terminal_profile('Second',install=True)
        self.assertNotEqual(first,second)
        self.assertNotEqual(json.loads(first.read_text())['Profiles'][0]['Guid'],
                            json.loads(second.read_text())['Profiles'][0]['Guid'])
        self.assertEqual(unrelated.read_text(),'{"Profiles":[]}')
        self.assertEqual(len(list(profiles.iterdir())),3)

    def startup_run(self, records, engine_ok=True):
        def run(args,**kwargs):
            if args[:2]==['docker','info']:
                return subprocess.CompletedProcess(args,0 if engine_ok else 1,'version','')
            output=json.dumps(records) if 'ps' in args else ''
            return subprocess.CompletedProcess(args,0,output,'')
        return run

    def test_ready_workspace_does_not_rebuild_or_recreate_containers(self):
        records=[{'Service':s,'State':'running','Health':'healthy'} for s in desk.SERVICES]
        with patch.object(desk,'PRIVATE',self.root/'ui'), patch.object(desk.shutil,'which',return_value='/bin/docker'), \
             patch.object(desk.subprocess,'run',side_effect=self.startup_run(records)) as run, patch('builtins.print'):
            desk.ensure_services()
        self.assertFalse(any('up' in call.args[0] or 'build' in call.args[0] for call in run.call_args_list))

    def test_stopped_core_starts_with_sidecar_without_replacing_existing_containers(self):
        for records in ([],[{'Service':'agent','State':'exited','Health':''},
                            {'Service':'workbench','State':'running','Health':'healthy'}]):
            with self.subTest(records=records), patch.object(desk,'PRIVATE',self.root/'ui'), \
                 patch.object(desk.shutil,'which',return_value='/bin/docker'), \
                 patch.object(desk.subprocess,'run',side_effect=self.startup_run(records)) as run, patch('builtins.print'):
                desk.ensure_services()
                starts=[call.args[0] for call in run.call_args_list if 'up' in call.args[0]]
                self.assertEqual(len(starts),1)
                self.assertIn('--no-recreate',starts[0]);self.assertIn('--wait',starts[0])
                self.assertNotIn('--no-deps',starts[0]);self.assertNotIn('--build',starts[0])
                self.assertNotIn('workbench',starts[0][starts[0].index('up')+1:])

    def test_unavailable_engine_and_bad_configuration_do_not_start_services(self):
        with patch.object(desk,'PRIVATE',self.root/'ui'), patch.object(desk.shutil,'which',return_value='/bin/docker'), \
             patch.object(desk.subprocess,'run',side_effect=self.startup_run([],False)) as run:
            with self.assertRaisesRegex(SystemExit,'Docker is unavailable'):desk.ensure_services()
            self.assertEqual(run.call_count,1)
        def invalid(args,**kwargs):
            return subprocess.CompletedProcess(args,1 if 'config' in args else 0,'','')
        with patch.object(desk,'PRIVATE',self.root/'ui'), patch.object(desk.shutil,'which',return_value='/bin/docker'), \
             patch.object(desk.subprocess,'run',side_effect=invalid) as run:
            with self.assertRaisesRegex(SystemExit,'Compose configuration is invalid'):desk.ensure_services()
            self.assertFalse(any('up' in call.args[0] for call in run.call_args_list))

    def test_attach_starts_only_sidecar_and_does_not_initialize_credentials(self):
        records=[{'Service':s,'State':'running','Health':'healthy'} for s in desk.SERVICES-{'workbench'}]
        with patch.object(desk,'PRIVATE',self.root/'ui'), patch.object(desk,'config'), \
             patch.object(desk.shutil,'which',return_value='/bin/docker'), \
             patch.object(desk.subprocess,'run',side_effect=self.startup_run(records)) as run, patch('builtins.print'):
            desk.ensure_services(attach_only=True)
        starts=[c.args[0] for c in run.call_args_list if 'up' in c.args[0]]
        self.assertEqual(len(starts),1)
        self.assertEqual(starts[0][-2:],['--no-deps','workbench'])
        self.assertIn('--no-recreate',starts[0])
        self.assertFalse(any(any('bootstrap.py' in part for part in c.args[0]) for c in run.call_args_list))

    def test_attach_does_not_recover_missing_stopped_or_unhealthy_core(self):
        for state,health in [('missing',''),('exited',''),('running','unhealthy')]:
            records=[{'Service':s,'State':'running','Health':'healthy'} for s in desk.SERVICES-{'agent'}]
            if state!='missing':records.append({'Service':'agent','State':state,'Health':health})
            with self.subTest(state=state), patch.object(desk,'PRIVATE',self.root/'ui'), patch.object(desk,'config'), \
                 patch.object(desk.shutil,'which',return_value='/bin/docker'), \
                 patch.object(desk.subprocess,'run',side_effect=self.startup_run(records)) as run:
                with self.assertRaisesRegex(SystemExit,'No services were started'):
                    desk.ensure_services(attach_only=True)
                self.assertFalse(any('up' in c.args[0] or 'stop' in c.args[0] for c in run.call_args_list))

    def test_attach_ready_is_noop_and_missing_config_cannot_bootstrap(self):
        records=[{'Service':s,'State':'running','Health':'healthy'} for s in desk.SERVICES]
        with patch.object(desk,'PRIVATE',self.root/'ui'), patch.object(desk.shutil,'which',return_value='/bin/docker'), \
             patch.object(desk.subprocess,'run',side_effect=self.startup_run(records)) as run, patch('builtins.print'):
            with patch.object(desk,'config'):
                desk.ensure_services(attach_only=True)
                self.assertFalse(any('up' in c.args[0] for c in run.call_args_list))
            run.reset_mock()
            with patch.object(desk,'config',side_effect=FileNotFoundError):
                with self.assertRaisesRegex(SystemExit,'existing installation'):
                    desk.ensure_services(attach_only=True)
                self.assertEqual(run.call_count,1)

    def test_prepare_needs_no_terminal_and_does_not_touch_panes_or_selection(self):
        with patch.object(desk,'ensure_services') as ensure, patch.object(desk,'repair_workspace') as repair, \
             patch.object(desk,'state') as state, patch.object(desk.os,'execvp') as execute, \
             patch.object(desk.shutil,'which',return_value=None), \
             patch.object(desk.sys,'argv',['workbench.py','--attach-only','--prepare']):
            desk.main()
            ensure.assert_called_once_with(attach_only=True)
            repair.assert_not_called();state.assert_not_called();execute.assert_not_called()

    def test_repair_preserves_live_panes_and_restarts_only_owned_exited_panes(self):
        tabs=[{'name':name,'tab_id':i,'position':i} for i,name in enumerate(desk.WORKSPACE_TABS)]
        panes=[]
        for tab in tabs:
            for view,label in desk.WORKSPACE_TABS[tab['name']]:
                command=f'{desk.ROOT}/agent shell' if view=='shell' else f'python3 {desk.ROOT}/scripts/workbench.py pane {view}'
                panes.append({'id':len(panes),'is_plugin':False,'tab_id':tab['tab_id'],
                              'title':label,'exited':False,'terminal_command':command})
        trace=next(p for p in panes if p['title']=='Tool arguments & results');trace['exited']=True
        shell=next(p for p in panes if p['title']=='Agent shell · /workspace')
        shell['exited']=True;shell['terminal_command']='some-user-command'
        panes=[p for p in panes if p['title']!='Journal & evidence']
        def run(args,**kwargs):
            output=json.dumps(tabs if 'list-tabs' in args else panes) if 'list-tabs' in args or 'list-panes' in args else ''
            return subprocess.CompletedProcess(args,0,output,'')
        with patch.object(desk.subprocess,'run',side_effect=run) as run,patch('builtins.print'):
            desk.repair_workspace('test')
        mutations=[c.args[0] for c in run.call_args_list if 'send-keys' in c.args[0] or 'new-pane' in c.args[0]]
        self.assertEqual(len(mutations),2)
        self.assertEqual(next(c for c in mutations if 'send-keys' in c)[-3:],['--pane-id','terminal_'+str(trace['id']),'Enter'])
        self.assertIn('Journal & evidence',next(c for c in mutations if 'new-pane' in c))
        self.assertFalse(any('close-pane' in c.args[0] or 'kill-session' in c.args[0] for c in run.call_args_list))

    def test_missing_cockpit_is_restored_in_front_of_existing_tabs(self):
        tabs=[{'name':name,'tab_id':i+1,'position':i} for i,name in enumerate(list(desk.WORKSPACE_TABS)[1:])]
        # Other tab contents are arbitrary live user processes, which must survive.
        panes=[{'id':i,'is_plugin':False,'tab_id':tab['tab_id'],'title':label,'exited':False}
               for i,tab in enumerate(tabs) for _,label in desk.WORKSPACE_TABS[tab['name']]]
        created=False
        def run(args,**kwargs):
            nonlocal created
            if 'new-tab' in args:created=True;output='9\n'
            elif 'list-tabs' in args:output=json.dumps(tabs+([{'name':'01 Cockpit','tab_id':9,'position':4}] if created else []))
            elif 'list-panes' in args:output=json.dumps(panes)
            else:output=''
            return subprocess.CompletedProcess(args,0,output,'')
        with patch.object(desk,'PRIVATE',self.root), patch.object(desk.subprocess,'run',side_effect=run) as run, patch('builtins.print'):
            desk.repair_workspace('test')
        self.assertEqual(sum('new-tab' in c.args[0] for c in run.call_args_list),1)
        self.assertEqual(sum('move-tab' in c.args[0] for c in run.call_args_list),4)
        self.assertFalse(any('send-keys' in c.args[0] or 'new-pane' in c.args[0] for c in run.call_args_list))

    def test_explicit_target_selection_does_not_touch_default_checkout(self):
        with patch.object(desk,'PRIVATE',self.root/'default-ui'):
            desk.state({'session':'selected'},root=self.root/'target')
            self.assertFalse((self.root/'default-ui').exists())
            self.assertEqual(desk.state(root=self.root/'target')['session'],'selected')


if __name__ == '__main__':
    unittest.main()
