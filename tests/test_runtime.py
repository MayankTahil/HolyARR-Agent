import importlib.util
import json
import os
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch
from zoneinfo import ZoneInfo
from agent_runtime.configure import initialize, url
from agent_runtime.dreaming import Dreamer, defaults, validate, cron_matches, proposals
from agent_runtime.turns import run_turn, final_answer, lock, BusyError
from pi_os_admin.config import defaults as memory_defaults
from pi_os_admin.memory import dispatch
from pi_os_admin.store import Store
from pi_os_admin.delegates import cli_command, research_result


class RuntimeTests(unittest.TestCase):
    def test_identity_is_seeded_once_and_survives_runtime_initialization(self):
        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, {
            'PI_OS_ADMIN_HOME':directory, 'AGENT_REPOSITORY':str(Path(__file__).resolve().parents[1]),
            'LLM_BASE_URL':'https://example.invalid/v1', 'LLM_MODEL':'test',
            'MEMORY_TOKEN':'x'*32, 'NEO4J_PASSWORD':'y'*32}):
            root,_=initialize()
            identity=root/'identity.md'
            self.assertIn('I am Bilbo, a general-purpose personal agent for one human.', identity.read_text())
            self.assertEqual(identity.stat().st_mode & 0o777,0o600)
            identity.write_text('I am the owner-customized agent.\n')
            initialize()
            self.assertEqual(identity.read_text(),'I am the owner-customized agent.\n')
            rendered=(root/'pi/SYSTEM.md').read_text()
            self.assertTrue(rendered.startswith(identity.read_text()))
            self.assertIn('# My operating environment',rendered)
            self.assertIn('I use memory_recall',rendered)
            self.assertEqual((root/'pi/APPEND_SYSTEM.md').read_text(),'')
            from agent_runtime.turns import pi_command
            self.assertEqual(pi_command()[-2:],['--system-prompt',str(root/'pi/SYSTEM.md')])
            exposure=json.loads((root/'pi/mcp.json').read_text())['mcpServers']['knowledge']['toolExposure']
            self.assertEqual(exposure['search'],'direct')
            self.assertEqual(exposure['write'],'deferred')

    def test_reflection_does_not_inherit_the_owner_identity(self):
        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, {
            'PI_OS_ADMIN_HOME':directory, 'AGENT_REPOSITORY':str(Path(__file__).resolve().parents[1]),
            'LLM_BASE_URL':'https://example.invalid/v1', 'LLM_MODEL':'test',
            'MEMORY_TOKEN':'x'*32, 'NEO4J_PASSWORD':'y'*32}):
            root,_=initialize('dreamer')
            self.assertFalse((root/'identity.md').exists())
            self.assertNotIn('personal agent',(root/'pi/SYSTEM.md').read_text())
            self.assertIn('only the requested JSON',(root/'pi/SYSTEM.md').read_text())

    def test_graph_model_override_preserves_synthesis_and_chat_model(self):
        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, {
            'PI_OS_ADMIN_HOME':directory, 'AGENT_REPOSITORY':str(Path(__file__).resolve().parents[1]),
            'LLM_BASE_URL':'https://example.invalid/v1', 'LLM_MODEL':'synthesis',
            'GRAPH_LLM_MODEL':'extraction', 'MEMORY_TOKEN':'x'*32, 'NEO4J_PASSWORD':'y'*32}):
            _,config=initialize('memory')
            self.assertEqual(config['graph']['llm_model'],'extraction')
            self.assertEqual(config['model']['id'],'synthesis')

    def test_ask_accepts_session_option_before_message(self):
        from agent_runtime.main import main
        with patch('sys.argv', ['agent-runtime', 'ask', '--session-id', 'sandbox', 'Inspect this file']), \
             patch('agent_runtime.main.initialize', return_value=(Path('/test-state'), {})), \
             patch('agent_runtime.main.run_turn', return_value={'answer': 'done'}) as run, \
             patch('builtins.print'):
            main()
        run.assert_called_once_with(Path('/test-state'), 'Inspect this file', 'sandbox')

    def test_config_no_embedded_keys_and_exact_endpoint(self):
        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, {
            'PI_OS_ADMIN_HOME':directory, 'AGENT_REPOSITORY':str(Path(__file__).resolve().parents[1]),
            'LLM_BASE_URL':'https://example.invalid/v1/', 'LLM_MODEL':'test', 'LLM_API_KEY':'fake-secret',
            'MEMORY_TOKEN':'x'*32,'NEO4J_PASSWORD':'y'*32}):
            root,cfg=initialize()
            models=(root/'pi/models.json').read_text()
            self.assertNotIn('fake-secret',models)
            self.assertEqual(cfg['model']['base_url'],'https://example.invalid/v1')
            self.assertEqual((root/'config.json').stat().st_mode & 0o777,0o600)
        for value in ['https://user:key@host','file:///tmp/key','https://host/?key=secret']:
            with self.assertRaises(ValueError): url(value)

    def test_turn_failure_is_not_a_successful_answer(self):
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/'events'
            path.write_text(json.dumps({'type':'message_end','message':{'role':'assistant','stopReason':'error','content':[{'type':'text','text':'partial'}]}}))
            with self.assertRaises(RuntimeError): final_answer(path)
            with lock(Path(directory)/'lock'):
                with self.assertRaises(BusyError):
                    with lock(Path(directory)/'lock'): pass

    def test_source_evidence_and_personalization(self):
        source=[{'id':'human','actor':'user','text':'I prefer concise answers.'},
                {'id':'agent','actor':'assistant','text':'I prefer detailed answers.'}]
        good={'kind':'preference','text':'Concise','evidence':[{'source_id':'human','quote':'I prefer concise answers.'}]}
        bad={**good,'evidence':[{'source_id':'agent','quote':'I prefer detailed answers.'}]}
        fabricated={**good,'evidence':[{'source_id':'human','quote':'I prefer long essays.'}]}
        valid,rejected=proposals(json.dumps({'proposals':[good,bad,fabricated]}),source,3)
        self.assertEqual(valid,[good]); self.assertEqual(len(rejected),2)

    def test_cron_timezone_and_bad_config(self):
        now=datetime(2026,10,16,3,30,tzinfo=ZoneInfo('America/Los_Angeles'))
        self.assertTrue(cron_matches('*/15 3 * * 1-5',now))
        self.assertFalse(cron_matches('0 3 * * *',now))
        with self.assertRaises(ValueError): validate({**defaults(),'schedule':'* * *'})
        with self.assertRaises(ValueError): validate({**defaults(),'max_sources':99999})

    def test_archive_undo_and_pinning(self):
        with tempfile.TemporaryDirectory() as directory:
            store=Store(Path(directory)/'memory.sqlite3');cfg=memory_defaults()
            recorded=dispatch(cfg,store,'record',{'project':'default','goal':'Test','result':'Observed','status':'observed'})
            item=store.get(recorded['id'])
            result=dispatch(cfg,store,'maintain',{'id':item['id'],'action':'archive','request_id':'archive-test',
                'generation':item['generation']})
            self.assertEqual(dispatch(cfg,store,'recall',{'query':''})['journal'],[])
            self.assertEqual(len(dispatch(cfg,store,'catalog',{'archived':True})['items']),1)
            dispatch(cfg,store,'undo',{'operation_id':result['id']})
            self.assertTrue(store.get(item['id'])['pinned'])

    def test_dreaming_dry_run_keeps_memory_and_profile_unchanged(self):
        with tempfile.TemporaryDirectory() as directory:
            engine=Dreamer(directory)
            config={**engine.config,'dry_run':True,'prune_enabled':False}
            engine.write('run-test',{'id':'run-test','config':config,'status':'running'})
            with patch('agent_runtime.dreaming.rpc',return_value={'items':[]}) as rpc, patch('agent_runtime.dreaming.conversation_sources',return_value=[]):
                engine.run('run-test',config)
                self.assertEqual(rpc.call_count,1)
            self.assertEqual(engine.read('run-test',{})['status'],'completed')
            self.assertFalse((Path(directory)/'dreaming/profile.json').exists())

    def test_delegate_urls_permissions_and_citations(self):
        cfg={'router_url':'https://gateway.invalid/v1','codex':{'model':'test'},'claude':{'model':'test'},'claude_max_turns':12}
        command=cli_command('codex',Path('/data'),cfg,Path('/workspace'),Path('/run'),False)
        self.assertIn('read-only',command)
        self.assertIn('model_providers.pi_router.base_url="https://gateway.invalid/v1"',command)
        self.assertNotIn('--dangerously-bypass-approvals-and-sandbox',command)
        result=research_result({'choices':[{'message':{'content':'Answer'},'finish_reason':'stop'}], 'citations':['https://example.com']})
        self.assertTrue(result['complete']); self.assertEqual(result['sources'],[{'url':'https://example.com'}])

    def test_specialist_status_has_configuration_metadata_without_secrets(self):
        from pi_os_admin.delegates import specialist_status
        with patch.dict(os.environ,{'CODEX_API_KEY':'test-secret-key','CODEX_MODEL':'test-model',
                                    'CODEX_BASE_URL':'https://gateway.invalid/v1'}):
            result=specialist_status()
        self.assertTrue(result['specialists']['codex']['configured'])
        self.assertEqual(result['specialists']['codex']['endpoint_host'],'gateway.invalid')
        self.assertFalse(result['specialists']['codex']['native_continuation'])
        self.assertNotIn('test-secret-key',json.dumps(result))

    def test_codex_sandbox_failure_prevents_model_launch(self):
        import subprocess
        from pi_os_admin.delegates import run_cli
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)
            with patch('pi_os_admin.delegates.subprocess.run',return_value=subprocess.CompletedProcess([],1,'','namespace denied')), \
                 patch('pi_os_admin.delegates.subprocess.Popen') as launch:
                with self.assertRaisesRegex(RuntimeError,'before a model request'):
                    run_cli('codex',root,{},'synthetic-key',root,root,'test',False)
                launch.assert_not_called()
            self.assertEqual((root/'sandbox-check.log').read_text(),'namespace denied')

    def test_failed_specialist_retains_a_scrubbed_receipt(self):
        from pi_os_admin import delegates
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);workspace=root/'work';workspace.mkdir()
            brief=workspace/'brief.txt';brief.write_text('Review a synthetic fixture.')
            with patch.dict(os.environ,{'PI_OS_ADMIN_HOME':str(root/'data'),'AGENT_WORKSPACE':str(workspace),
                                        'CLAUDE_API_KEY':'test-secret','CLAUDE_MODEL':'test',
                                        'CLAUDE_BASE_URL':'https://gateway.invalid'}), \
                 patch('sys.argv',['pi-delegate','claude','--workspace',str(workspace),'--prompt-file',str(brief)]), \
                 patch.object(delegates,'run_cli',side_effect=RuntimeError('test-secret failed')),patch('builtins.print'):
                self.assertEqual(delegates.main(),1)
            receipts=list((root/'data/delegation-runs').glob('*/result.json'))
            self.assertEqual(len(receipts),1)
            result=json.loads(receipts[0].read_text())
            self.assertFalse(result['complete']);self.assertTrue(result['run_id'])
            self.assertNotIn('test-secret',receipts[0].read_text())

    def test_malformed_reflection_retries_once_without_applying_unvalidated_output(self):
        source=[{'id':'human','actor':'user','text':'The test file was checked.'}]
        for answers, expected in [(['not JSON', '{"proposals":[]}'], 'completed'),
                                  (['not JSON', 'still not JSON'], 'failed')]:
            with self.subTest(expected=expected), tempfile.TemporaryDirectory() as directory:
                engine=Dreamer(directory)
                config={**engine.config,'dry_run':False,'prune_enabled':False}
                engine.write('run-test',{'id':'run-test','config':config,'status':'running'})
                with patch('agent_runtime.dreaming.rpc',return_value={'items':[]}) as rpc, \
                     patch('agent_runtime.dreaming.conversation_sources',return_value=source), \
                     patch('agent_runtime.dreaming.run_turn',side_effect=[{'answer':a,'run_id':'child-'+str(i)} for i,a in enumerate(answers)]) as child:
                    engine.run('run-test',config)
                receipt=engine.read('run-test',{})
                self.assertEqual(receipt['status'],expected)
                self.assertEqual(child.call_count,2)
                self.assertTrue(all(c.kwargs['dream'] for c in child.call_args_list))
                self.assertTrue(all(0 < c.kwargs['timeout'] <= config['timeout_seconds'] for c in child.call_args_list))
                self.assertEqual(rpc.call_count,1)  # Catalog only; no record or pruning writes.
                self.assertEqual(len(receipt['proposal_attempts']),2)
                self.assertEqual(receipt['proposal_attempts'][0]['validation_error'],'JSONDecodeError')
                self.assertFalse((Path(directory)/'dreaming/profile.json').exists())

    def test_retention_floor_is_checked_at_commit(self):
        with tempfile.TemporaryDirectory() as directory:
            store=Store(Path(directory)/'memory.sqlite3');cfg=memory_defaults()
            records=[store.record({'goal':'Old record','result':str(i)}) for i in range(3)]
            with store.connect() as db: db.execute('UPDATE experiences SET created=0')
            candidates=dispatch(cfg,store,'prune_candidates',{'retain_minimum':2,'archive_after_days':1,'limit':8})
            self.assertEqual(len(candidates['items']),1)
            item=candidates['items'][0]
            dispatch(cfg,store,'maintain',{**item,'action':'archive','request_id':'prune-one',
                                           'minimum_active':2})
            other=next(store.get(r['id']) for r in records if r['id']!=item['id'])
            with self.assertRaises(ValueError):
                dispatch(cfg,store,'maintain',{'id':other['id'],'generation':other['generation'],
                    'action':'archive','request_id':'prune-two','minimum_active':2})

    def test_scheduler_configuration_survives_restart(self):
        with tempfile.TemporaryDirectory() as directory:
            engine=Dreamer(directory)
            engine.control({'action':'configure','settings':{'enabled':False,'schedule':'30 2 * * *','retain_minimum':200}})
            restored=Dreamer(directory)
            self.assertFalse(restored.config['enabled'])
            self.assertEqual(restored.config['retain_minimum'],200)
            self.assertEqual(restored.config['schedule'],'30 2 * * *')

    def test_bootstrap_preserves_credentials(self):
        spec=importlib.util.spec_from_file_location('bootstrap',Path(__file__).resolve().parents[1]/'scripts/bootstrap.py')
        module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)
            (root/'.env.example').write_text('LLM_API_KEY=owner-value\nAGENT_API_TOKEN=\nMEMORY_TOKEN=\nNEO4J_PASSWORD=\n')
            module.initialize(root)
            first=(root/'.env').read_text()
            module.initialize(root)
            self.assertEqual(first,(root/'.env').read_text())
            self.assertIn('LLM_API_KEY=owner-value',first)
            self.assertEqual((root/'.env').stat().st_mode & 0o777,0o600)


    def test_response_preferences_are_private_and_do_not_replace_the_user_message(self):
        from types import SimpleNamespace
        with tempfile.TemporaryDirectory() as directory:
            for preference in ('Keep it casual.\nUse contractions.', ''):
                calls = []
                def process(args, **kwargs):
                    calls.append(args)
                    if preference:
                        instructions = Path(kwargs['env']['AGENT_RESPONSE_INSTRUCTIONS_FILE'])
                        self.assertEqual(instructions.stat().st_mode & 0o777, 0o600)
                        self.assertTrue(instructions.read_text().endswith(preference))
                        self.assertNotIn(preference, args)
                    else:
                        self.assertNotIn('AGENT_RESPONSE_INSTRUCTIONS_FILE', kwargs['env'])
                    self.assertNotIn('--append-system-prompt', args, 'Pi must still discover its normal prompt files')
                    def communicate(message, timeout):
                        self.assertEqual(message, 'The actual user message.')
                        kwargs['stdout'].write(json.dumps({'type':'message_end','message':{
                            'role':'assistant','stopReason':'stop','content':[{'type':'text','text':'Done.'}]}})+'\n')
                    return SimpleNamespace(communicate=communicate, returncode=0)
                with patch('agent_runtime.turns.subprocess.Popen', side_effect=process), patch.dict(os.environ, {'AGENT_RESPONSE_INSTRUCTIONS_FILE':'stale-value'}):
                    result = run_turn(directory, 'The actual user message.', response_instructions=preference)
                self.assertEqual(result['answer'], 'Done.')
                self.assertEqual(len(calls), 1)
            for preference in (None, [], 'x' * 4001):
                with self.assertRaises(ValueError):
                    run_turn(directory, 'Message', response_instructions=preference)

if __name__=='__main__': unittest.main()
