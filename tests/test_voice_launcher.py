import importlib.util
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

ENTRY=Path(__file__).resolve().parents[1]/'scripts/voice.py'
spec=importlib.util.spec_from_file_location('voice_launcher',ENTRY)
launcher=importlib.util.module_from_spec(spec);spec.loader.exec_module(launcher)

class VoiceLauncherTests(unittest.TestCase):
    def test_explicit_client_uses_its_connector_and_passes_only_backend_location(self):
        with tempfile.TemporaryDirectory() as temp:
            client=Path(temp);(client/'scripts').mkdir();(client/'scripts/connect.py').touch()
            with patch('sys.argv',['voice','--client-repo',str(client),'--session','fixture']),patch.object(launcher.subprocess,'run') as child:
                launcher.main()
            args=child.call_args.args[0]
            self.assertEqual(args[1],str(client.resolve()/'scripts/connect.py'))
            self.assertEqual(args[2:4],['--repo',str(ENTRY.parents[1])])
            self.assertEqual(args[4:],['--session','fixture'])
    def test_missing_client_has_actionable_error_without_downloading(self):
        with tempfile.TemporaryDirectory() as temp,patch('sys.argv',['voice','--client-repo',temp]),patch.object(launcher.subprocess,'run') as child:
            with self.assertRaises(SystemExit) as error:launcher.main()
            self.assertEqual(error.exception.code,2);child.assert_not_called()
