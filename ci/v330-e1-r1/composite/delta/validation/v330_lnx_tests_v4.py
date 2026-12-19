"""Addressed adapters only; Windows models never count as Linux permission PASS."""
from pathlib import Path
from unittest.mock import patch
import ast,copy,hashlib,io,json,os,shutil,stat,subprocess,sys,tempfile,unittest
from validation.v330_private_staging_v4 import PrivateTree,historical_copies,install_current
from validation.v330_browser_evidence_v4 import Evidence,transformed
ROOT=Path(__file__).resolve().parents[1]

class Pipe(io.StringIO):
    def __init__(self,error=False):super().__init__();self.error=error
    def write(self,value):
        if self.error:raise BrokenPipeError('controlled broken stdin')
        return super().write(value)
class Process:
    def __init__(self,*,code=None,broken=False,closed=False,timeout=False):
        self.returncode=code;self.stdin=Pipe(broken);self.stdout=io.StringIO('');self.stderr=io.StringIO('controlled primary stderr')
        if closed:self.stdin.close()
        self.timeout=timeout
    def poll(self):return self.returncode
    def communicate(self,timeout=None):
        if self.timeout:self.timeout=False;raise subprocess.TimeoutExpired('fixture',timeout)
        if self.returncode is None:self.returncode=0
        return 'fixture tail',self.stderr.read()
    def terminate(self):self.returncode=-15
    def kill(self):self.returncode=-9

class Adapters(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(prefix='pqm-lnx-model-');self.addCleanup(self.temp.cleanup);self.base=Path(self.temp.name)
        self.src=self.base/'source';self.src.mkdir();self.stage=Path(tempfile.mkdtemp(prefix='pqm-local-suite-',dir=self.base))
    def file(self,name='input',raw=b'original bytes'):
        path=self.src/name;path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(raw);path.chmod(0o444);return path
    def test_duplicate_readonly_copy_and_overlay_preserve_source(self):
        source=self.file();before=(source.read_bytes(),source.stat().st_mode);private=PrivateTree(self.stage,self.src,('pqm-local-suite-',))
        for _ in range(2):private.copy(source,self.stage/'copy')
        (self.stage/'copy').write_bytes(b'overlay');self.assertEqual((source.read_bytes(),source.stat().st_mode),before)
        self.assertTrue((self.stage/'copy').stat().st_mode&stat.S_IWUSR)
    def test_source_and_outside_roots_rejected(self):
        for root in (self.src,self.base/'foreign'):
            root.mkdir(exist_ok=True)
            with self.assertRaises(AssertionError):PrivateTree(root,self.src,('pqm-local-suite-',))
        private=PrivateTree(self.stage,self.src,('pqm-local-suite-',))
        with self.assertRaisesRegex(AssertionError,'OUTSIDE_PRIVATE'):private.copy(self.file(),self.base/'outside')
        with self.assertRaisesRegex(AssertionError,'TRAVERSAL'):private.guard(self.stage/'..'/'outside')
    def test_foreign_owner_guard_model_rejected(self):
        private=PrivateTree(self.stage,self.src,('pqm-local-suite-',));actual=self.stage.stat().st_uid
        with patch.object(os,'getuid',return_value=actual+1,create=True):
            with self.assertRaisesRegex(AssertionError,'FOREIGN_PRIVATE_OWNER'):private.guard(self.stage,directory=True)
    def test_hardlink_and_symlink_models_rejected(self):
        source=self.file();dest=self.stage/'dest';dest.write_bytes(b'existing');private=PrivateTree(self.stage,self.src,('pqm-local-suite-',))
        native=Path.stat;spelling=str(dest)
        def linked(path,*a,**kw):
            value=native(path,*a,**kw)
            if str(path)==spelling:
                values=list(value);values[3]=2;return os.stat_result(values)
            return value
        with patch.object(Path,'stat',linked):
            with self.assertRaisesRegex(AssertionError,'SHARED_PRIVATE_FILE'):private.writable(dest)
        native_link=Path.is_symlink
        with patch.object(Path,'is_symlink',lambda p:True if str(p)==spelling else native_link(p)):
            with self.assertRaisesRegex(AssertionError,'PRIVATE_SYMLINK'):private.copy(source,dest)
    def test_current_dynamic_adapter_uses_all_duplicate_pairs(self):
        from validation import release_test_package as package
        native=package.stage_dynamic_package_files;source=self.file();before=source.read_bytes()
        try:
            install_current(self.src)
            legacy=ROOT/'validation/run_local_release.py'
            scope={'__name__':'v329_current_release','__file__':str(legacy)}
            exec(compile(legacy.read_bytes(),str(legacy),'exec'),scope)
            self.assertIs(scope['stage_dynamic_package_files'],package.stage_dynamic_package_files)
            with patch.object(package,'_dynamic_copy_pairs',return_value=[(source,Path('same'))]*2):
                scope['stage_dynamic_package_files'](self.src,self.stage,self.src,{'fixture':True})
            self.assertEqual((self.stage/'same').read_bytes(),before)
            (self.stage/'same').write_bytes(b'later mutation');self.assertEqual(source.read_bytes(),before)
        finally:package.stage_dynamic_package_files=native
    def test_historical_all_overlay_and_hydrate_sites_stay_writable(self):
        names=['.github/workflows/release-checks.yml','sandbox_runtime.py','app.js','server.py','chat_ui.js','navigation.js','validation/local_release_20260911/test_case.py']
        for name in names:self.file(name)
        target=Path(tempfile.mkdtemp(prefix='pqm-messages-v1-history-',dir=self.base))
        with historical_copies(self.src,{'protocol_pdf.py':{},'validation/nested/new.py':{}}):
            shutil.copytree(self.src,target,dirs_exist_ok=True)
            for name in names:(target/name).write_bytes(b'pinned overlay')
            (target/'protocol_pdf.py').write_bytes(b'hydrate')
            (target/'validation/nested/new.py').write_bytes(b'hydrate')
            shutil.copy2(self.src/'app.js',target/'app.js');(target/'app.js').write_bytes(b'next overlay')
        self.assertTrue(all((self.src/name).read_bytes()==b'original bytes'for name in names))
    def test_browser_assertions_ast_unchanged_all_three_scripts(self):
        for kind,name in [('reader','v330_browser.py'),('successor','v330_successor_browser.py'),('preview','v330_gate_large_preview.py')]:
            tree,proof=transformed((ROOT/'validation'/name).read_bytes(),kind)
            self.assertTrue(proof['unchanged']);self.assertGreater(proof['assertionCount'],0);compile(tree,name,'exec')
    def finish(self,kind,proc,result):
        out=self.base/kind;e=Evidence(out,kind);namespace={'results'if kind=='reader'else 'result':result,'proc'if kind=='preview'else 'process':proc}
        return e,e.finish(namespace)
    def test_primary_error_and_stderr_survive_dead_fixture(self):
        for kind in ('reader','successor','preview'):
            proc=Process(code=17);e=Evidence(self.base/kind,kind);raw=e.capture_stderr(proc)
            payload={'status':'ERROR','traceback':'primary traceback: '+raw}
            key='results'if kind=='reader'else 'result';pkey='proc'if kind=='preview'else 'process'
            out=e.finish({key:payload,pkey:proc})
            self.assertEqual(out['status'],'ERROR');self.assertIn('primary traceback',out['traceback'])
            self.assertIn('controlled primary stderr',(e.output/e.errfile).read_text())
    def test_broken_and_closed_stdin_keep_primary_not_pass(self):
        for label,params in [('broken',{'broken':True}),('closed',{'closed':True})]:
            e=Evidence(self.base/label,'reader');out=e.finish({'process':Process(**params),'results':{'status':'ERROR','traceback':'primary reason'}})
            self.assertEqual(out['status'],'ERROR');self.assertEqual(out['traceback'],'primary reason');self.assertTrue(out['cleanupErrors'])
    def test_cleanup_timeout_is_separate_and_not_pass(self):
        e,out=self.finish('reader',Process(timeout=True),{'status':'PASS'})
        self.assertEqual(out['status'],'ERROR');self.assertTrue(any(x['type']=='TimeoutExpired'for x in out['cleanupErrors']))
    def test_complete_flow_and_normal_stop_can_pass(self):
        for kind in ('reader','successor','preview'):
            e,out=self.finish(kind,Process(),{'status':'PASS'})
            self.assertEqual(out['status'],'PASS');self.assertEqual(out['cleanupErrors'],[])
    def test_missing_or_partial_result_is_never_pass(self):
        e=Evidence(self.base/'missing','reader');out=e.finish({'process':Process(code=0)})
        self.assertEqual(out['status'],'ERROR')
        e=Evidence(self.base/'partial','reader');out=e.finish({'process':Process(code=0),'results':{'themes':{}}})
        self.assertEqual(out['status'],'ERROR')
    def test_taxonomy_module_origin_and_global_tempfile_stay_exact(self):
        import test_supplier_manual_classification as module
        from validation.v330_taxonomy_fixture_v4 import fixture_scope
        native=tempfile.TemporaryDirectory;origin=module.__file__;scratch=Path(tempfile.mkdtemp(prefix='pqm-v330-taxonomy-',dir=self.base))
        with fixture_scope(module,scratch):
            self.assertIs(tempfile.TemporaryDirectory,native);self.assertEqual(module.__file__,origin)
            with self.assertRaisesRegex(AssertionError,'UNAPPROVED_TAXONOMY'):module.tempfile.TemporaryDirectory(dir=ROOT)
        self.assertIs(module.tempfile,tempfile)
