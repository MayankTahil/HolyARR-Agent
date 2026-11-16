import importlib.util
from pathlib import Path
import tempfile
import unittest
from agent_runtime.skills import Skills,bundle,describe

ROOT=Path(__file__).resolve().parents[1]


class SkillTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup);self.root=Path(tmp.name)
        self.engine=Skills(self.root)
        self.files={'SKILL.md':'---\nname: fixture\ndescription: A synthetic test skill.\n---\nUse the helper.\n',
                    'scripts/helper.py':'print("version one")\n'}

    def test_exact_review_atomic_activation_persistence_and_rollback(self):
        first=describe(self.files);self.engine.install(self.files,first['digest'])
        self.assertEqual((self.root/'pi/skills/fixture/scripts/helper.py').read_text(),self.files['scripts/helper.py'])
        changed={**self.files,'scripts/helper.py':'print("version two")\n'};second=describe(changed)
        receipt=self.engine.install(changed,second['digest']);self.assertEqual(receipt['previous'],first['digest'])
        engine=Skills(self.root);self.assertEqual(engine.catalog()['skills'][0]['digest'],second['digest'])
        engine.activate('fixture',first['digest']);self.assertEqual(engine.current('fixture')['digest'],first['digest'])
        engine.disable('fixture',first['digest']);self.assertEqual(engine.catalog()['skills'],[])
        engine.activate('fixture',first['digest']);self.assertEqual(engine.current('fixture')['digest'],first['digest'])

    def test_changed_bundle_and_modified_installed_bytes_are_rejected(self):
        reviewed=describe(self.files)
        with self.assertRaises(ValueError):self.engine.install({**self.files,'new.py':'print(1)'},reviewed['digest'])
        self.engine.install(self.files,reviewed['digest'])
        (self.root/'pi/skills/fixture/scripts/helper.py').write_text('tampered')
        self.assertEqual(self.engine.catalog()['skills'][0]['state'],'unmanaged_or_changed')
        with self.assertRaises(ValueError):self.engine.activate('fixture',reviewed['digest'])

    def test_no_path_traversal_symlinks_or_unmanaged_overwrite(self):
        for path in ('../bad','/absolute','nested/../../bad','a//b'):
            with self.assertRaises(ValueError):describe({**self.files,path:'bad'})
        source=self.root/'source';source.mkdir();(source/'SKILL.md').write_text(self.files['SKILL.md'])
        (source/'linked').symlink_to(source/'SKILL.md')
        with self.assertRaises(ValueError):bundle(source)
        (self.root/'pi/skills/fixture').mkdir()
        with self.assertRaises(ValueError):self.engine.install(self.files,describe(self.files)['digest'])

    def test_real_example_handles_unicode_quotes_zero_and_decimal_totals(self):
        spec=importlib.util.spec_from_file_location('worklog',ROOT/'examples/skills/worklog-summary/scripts/summarize.py')
        module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
        data='owner,seconds,detail\n"Lee, A",0.1,first\nZoë,2.50,second\n"Lee, A",0.2,third\nZoë,0,zero\n'.encode()
        result=module.summarize(data)
        self.assertEqual(result['rows'],4);self.assertEqual(result['seconds_by_owner'],{'Lee, A':'0.3','Zoë':'2.50'})
        self.assertEqual(result['total_seconds'],'2.80')
        for value in ('NaN','Infinity','-1','missing','1e99999999'):
            with self.assertRaises(ValueError):module.summarize(('owner,seconds\nA,'+value+'\n').encode())
