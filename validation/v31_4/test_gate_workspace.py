"""Addressed filesystem/lifecycle tests. Real child processes and real links."""
import errno,json,os,shutil,subprocess,sys,tempfile,unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch
from validation.v31_4 import gate_workspace as w,release_gate as gate

class WorkspaceTests(unittest.TestCase):
 def setUp(self):
  self.base=tempfile.TemporaryDirectory(prefix='v314-layout-',dir=os.environ.get('PQM_V311_TEMP',gate.ROOT));self.addCleanup(self.base.cleanup)
  self.root=Path(self.base.name)/'source';self.root.mkdir();(self.root/'source.txt').write_text('read-only source')
  other=Path('/dev/shm') if os.name!='nt' and Path('/dev/shm').is_dir() else None
  self.external=tempfile.TemporaryDirectory(prefix='v314-evidence-',dir=other);self.addCleanup(self.external.cleanup)
  self.proof={'status':'PASS','contract_sha256':'a'*64,'owned_files':0,'protected_baseline_files':0}
 def jobs(self,target,fail=None):
  result=[]
  for name in w.REQUIRED:
   machine=dict(zip(['id-impact','witness','dml'],w.MACHINE)).get(name)
   code="import os,json;from pathlib import Path;p=Path(os.environ['PQM_V314_OUTPUT']);print(os.environ['PQM_V311_TEMP']);print(p);"
   if machine:code+="(p/"+repr(machine)+").write_text('{}');"
   if name==fail:code+='raise SystemExit(23)'
   result.append((name,['-c',code]))
  return result
 def run_gate(self,name='proof',fail=None):
  out=Path(self.external.name)/name
  result=w.execute(self.root,out,self.root,self.proof,['source.txt'],lambda target:self.jobs(target,fail),lambda:self.proof,False)
  return out,result
 def test_old_output_temp_alias_reproduces_real_cross_volume_link_failure(self):
  if self.root.stat().st_dev==Path(self.external.name).stat().st_dev:self.skipTest('Two physical filesystems unavailable; not Linux acceptance')
  # Exactly the old rule: PQM_V311_TEMP := output. No mocked os.link.
  with self.assertRaises(OSError) as e:os.link(self.root/'source.txt',Path(self.external.name)/'old-link')
  self.assertTrue(e.exception.errno==errno.EXDEV or getattr(e.exception,'winerror',None)==17,str(e.exception))
 def test_separated_source_and_artifacts_actual_children_links_and_cleanup(self):
  with patch.dict(os.environ,{'PQM_V311_TEMP':self.external.name}):out,code=self.run_gate()
  self.assertEqual(code,0);w.validate_evidence(out,'a'*64)
  paths=json.loads((out/'gate-paths.json').read_text());report=json.loads((out/'gate-results.json').read_text())
  self.assertEqual([x['name'] for x in report['children']],list(w.REQUIRED));self.assertFalse(Path(paths['workspace']).exists())
  self.assertNotEqual(paths['child_temp'],str(out));self.assertNotEqual(paths['working_evidence'],str(out))
  for r in report['children']:
   self.assertIn(paths['child_temp'],(out/r['log']).read_text());self.assertEqual(r['temp'],paths['child_temp'])
  self.assertEqual((self.root/'source.txt').read_text(),'read-only source')
 def test_failed_child_exit_and_evidence_retained_without_false_pass(self):
  out,code=self.run_gate(fail='witness');self.assertEqual(code,23)
  report=json.loads((out/'gate-results.json').read_text());self.assertEqual(report['status'],'FAIL')
  self.assertEqual([r['name'] for r in report['children']],list(w.REQUIRED[:3]));self.assertTrue((out/'witness.log').is_file())
  self.assertTrue(json.loads((out/'gate-cleanup.json').read_text())['workspace_removed'])
  with self.assertRaisesRegex(ValueError,'complete successfully'):w.validate_evidence(out,'a'*64)
 def test_missing_evidence_rejected_even_if_resealed(self):
  out,code=self.run_gate();self.assertEqual(code,0);(out/'id-impact-results.json').unlink()
  with self.assertRaises(ValueError):w.validate_evidence(out,'a'*64)
  w.seal(out)
  with self.assertRaisesRegex(ValueError,'Incomplete mandatory'):w.validate_evidence(out,'a'*64)
 def test_tamper_and_extra_file_fail(self):
  out,_=self.run_gate();(out/'core.log').write_text('forged')
  with self.assertRaises(ValueError):w.validate_evidence(out,'a'*64)
  (out/'injected.log').write_text('extra')
  with self.assertRaises(ValueError):w.validate_evidence(out,'a'*64)
 def test_parallel_runs_unique_staging_and_duplicate_output_refused(self):
  with ThreadPoolExecutor(2) as pool:results=list(pool.map(lambda n:self.run_gate(n),['one','two']))
  paths=[json.loads((out/'gate-paths.json').read_text()) for out,code in results]
  self.assertNotEqual(paths[0]['workspace'],paths[1]['workspace']);self.assertNotEqual(paths[0]['run_id'],paths[1]['run_id'])
  for out,code in results:self.assertEqual(code,0);w.validate_evidence(out,'a'*64)
  with self.assertRaises(FileExistsError):self.run_gate('one')
  w.validate_evidence(results[0][0],'a'*64)
 def test_work_on_wrong_volume_refused_and_error_exported(self):
  if self.root.stat().st_dev==Path(self.external.name).stat().st_dev:self.skipTest('Two filesystems unavailable')
  out=Path(self.external.name)/'wrong'
  code=w.execute(self.root,out,Path(self.external.name),self.proof,['source.txt'],self.jobs,lambda:self.proof,False)
  self.assertEqual(code,1);self.assertTrue((out/'gate-error.log').is_file());self.assertFalse(json.loads((out/'gate-results.json').read_text())['children'])
 def test_export_failure_retains_only_owned_workspace(self):
  out=Path(self.external.name)/'failed-export'
  with patch.object(w,'export_proofs',side_effect=PermissionError('synthetic export denied')):
   with self.assertRaises(PermissionError):w.execute(self.root,out,self.root,self.proof,['source.txt'],self.jobs,lambda:self.proof,False)
  cleanup=json.loads((out/'gate-cleanup.json').read_text());self.assertFalse(cleanup['workspace_removed'])
  retained=Path(cleanup['retained_workspace']);self.assertEqual(retained.parent,self.root);self.assertTrue((retained/'proofs/core.log').is_file())
 def test_mandatory_native_plan_and_cli_paths(self):
  target=self.root/'proofs';jobs=gate.jobs(target,True)
  self.assertEqual([n for n,_ in jobs],[*w.REQUIRED,'browser'])
  self.assertEqual(dict(jobs)['dml'][-1],str(target));self.assertEqual(dict(jobs)['browser'][-1],str(target/'browser'))
  self.assertIn('validation.v31_4.test_gate',dict(jobs)['core'])
if __name__=='__main__':unittest.main()
