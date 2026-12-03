import copy,json,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from validation.v31_4.fixtures import reset,contract
from validation.v31_4.resource_server import install_fixture
from validation.v31_4.resource_verdict import verify_setup
from validation.v31_4.ci_identity import validate,BRANCH
from validation import v3132_evidence as evidence

class ResourceAdapter(unittest.TestCase):
 def test_native_install_four_domains_and_fail_closed_proof(self):
  context={'id':'test-context','scenario':'B','namespace_pid':__import__('os').getpid()}
  with tempfile.TemporaryDirectory() as d:
   folder=Path(d);c=reset()
   try:
    contract.MIGRATION.uninstall(c)
    with patch.object(evidence,'CONTEXT',context):install_fixture(c,folder)
    p=json.loads((folder/'v314-setup.json').read_text());self.assertEqual(contract.MIGRATION.check(c)[2],p['epoch'])
    (folder/'scenarios.json').write_text(json.dumps([{'started_ns':p['end_ns']+1}]))
    verify_setup(folder,context)
    for key,value in [('identity_id','other'),('scenario','A'),('pid',0),('trigger_count',45),('table_count',2),('object_count',46),('epoch',''),('domains',{}),('guarded_install',False),('native_check',False),('object_manifest',{}),('begin_ns',p['end_ns']+5)]:
     bad={**p,key:value};(folder/'v314-setup.json').write_text(json.dumps(bad))
     with self.assertRaises(ValueError,msg=key):verify_setup(folder,context)
    (folder/'v314-setup.json').unlink()
    with self.assertRaises(FileNotFoundError):verify_setup(folder,context)
   finally:c.close()
 def test_external_identity_never_defaults_to_head(self):
  validate('a'*40,'b'*40,'a'*40,'b'*40,BRANCH)
  for args in [('', '', 'a'*40,'b'*40,BRANCH),('a'*40,'c'*40,'a'*40,'b'*40,BRANCH),('a'*40,'b'*40,'a'*40,'b'*40,'refs/heads/main')]:
   with self.assertRaises(ValueError):validate(*args)
 def test_direct_ci_entrypoint_bootstraps_package_in_isolated_python(self):
  import subprocess,sys
  entry=Path(__file__).with_name('ci_identity.py')
  code="import runpy,sys;from pathlib import Path;d=runpy.run_path(sys.argv[1]);assert sys.path[0]==str(Path(sys.argv[1]).resolve().parents[2]);import validation.v31_4.release_gate"
  with tempfile.TemporaryDirectory() as d:
   p=subprocess.run([sys.executable,'-I','-B','-c',code,str(entry)],cwd=d,capture_output=True,text=True)
   self.assertEqual(p.returncode,0,p.stderr)
 def test_old_resources_and_criteria_are_reused_without_copy(self):
  from validation.v3132_resource_verdict import evaluate,LIMIT,RESERVE,GROWTH
  from validation.v31_4 import resource_verdict
  self.assertIs(resource_verdict.evaluate,evaluate);self.assertEqual((LIMIT,RESERVE,GROWTH),(2000000000,400000000,64*1024*1024))
if __name__=='__main__':unittest.main()
