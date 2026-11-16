import importlib.util
import io
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

spec=importlib.util.spec_from_file_location('interrogation',Path(__file__).resolve().parents[1]/'scripts/interrogation.py')
cli=importlib.util.module_from_spec(spec)
spec.loader.exec_module(cli)


class InterrogationTests(unittest.TestCase):
    def test_discovery_filters_running_agent_services_and_reports_compatibility(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)/"Agent's checkout"
            (root/'scripts').mkdir(parents=True)
            for name in ('agent','.env','compose.yaml'):(root/name).touch()
            (root/'scripts/workbench.py').write_text('--attach-only')
            records=[{'project':'zeta','directory':'/missing','files':'/missing/compose.yaml','health':'healthy'},
                     {'project':'alpha','directory':str(root),'files':str(root/'compose.yaml'),'health':'healthy'}]
            def run(args,**kwargs):
                value='abc\ndef\n' if args[1]=='ps' else '\n'.join(json.dumps(r) for r in records)
                return subprocess.CompletedProcess(args,0,value,'')
            with patch.object(cli.subprocess,'run',side_effect=run) as run:
                found=cli.discover()
            self.assertEqual([i['project'] for i in found],['alpha','zeta'])
            self.assertTrue(found[0]['compatible']);self.assertFalse(found[1]['compatible'])
            self.assertIn('label=com.docker.compose.service=agent',run.call_args_list[0].args[0])
            self.assertNotIn('.Config.Env',run.call_args_list[1].args[0][3])

    def test_selection_is_exact_and_cancellation_does_not_attach(self):
        items=[{'project':'lab','directory':'/lab','health':'healthy','compatible':True}]
        self.assertEqual(cli.choose(items,'lab'),items[0])
        for name in ('la','absent'):
            with self.assertRaises(SystemExit):cli.choose(items,name)
        with patch.object(cli.sys.stdin,'isatty',return_value=True), patch('builtins.input',return_value=''), patch('builtins.print'):
            with self.assertRaises(SystemExit) as stop:cli.choose(items)
            self.assertEqual(stop.exception.code,0)
        with self.assertRaises(SystemExit):cli.choose([dict(items[0],compatible=False)],'lab')

    def test_attach_targets_selected_checkout_and_original_compose_files(self):
        item={'project':'target-lab','directory':"/srv/Agent's lab",'files':"/srv/Agent's lab/compose.yaml,/srv/Agent's lab/private/override.yaml"}
        with patch.object(cli.subprocess,'run') as run,patch('builtins.print'):
            cli.attach(item,prepare=True)
        args=run.call_args.args[0]
        self.assertEqual(args,["/srv/Agent's lab/agent",'desk','--attach-only','--prepare'])
        self.assertEqual(run.call_args.kwargs['cwd'],Path(item['directory']))
        self.assertEqual(run.call_args.kwargs['env']['COMPOSE_PROJECT_NAME'],'target-lab')
        self.assertEqual(run.call_args.kwargs['env']['COMPOSE_FILE'],item['files'].replace(',',':'))

    def test_completion_lists_only_compatible_names_and_does_not_attach(self):
        with patch.object(cli,'discover',return_value=[{'project':'lab','compatible':True},{'project':'old','compatible':False}]), \
             patch.object(cli,'attach') as attach, patch.object(cli.sys,'argv',['interrogation','--names']), \
             patch.object(cli.sys,'stdout',new_callable=io.StringIO) as output:
            cli.main()
            self.assertEqual(output.getvalue(),'lab\n');attach.assert_not_called()
