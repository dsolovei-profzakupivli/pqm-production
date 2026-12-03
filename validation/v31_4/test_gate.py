import json,os,subprocess,sys,tempfile,unittest
from pathlib import Path
from validation.v31_4 import release_gate as gate
ROOT=Path(__file__).resolve().parents[2]

class GateTests(unittest.TestCase):
 @classmethod
 def setUpClass(cls):
  cls.temp=tempfile.TemporaryDirectory(prefix='v314-negative-',dir=os.environ['PQM_V311_TEMP']);cls.root=Path(cls.temp.name)
  baseline=json.loads((ROOT/'validation/v31_4/baseline-files.json').read_text(encoding='utf8'))
  contract=json.loads((ROOT/'validation/v31_4/contract.json').read_text(encoding='utf8'))
  for name in set(baseline['files'])|set(contract['owned_files'])|{'validation/v31_4/contract.json'}:
   src=ROOT/name
   if not src.is_file():continue
   dst=cls.root/name;dst.parent.mkdir(parents=True,exist_ok=True);os.link(src,dst)
 @classmethod
 def tearDownClass(cls):cls.temp.cleanup()
 def cli(self):return subprocess.run([sys.executable,'-B',str(self.root/'validation/v31_4/release_gate.py'),'--phase','integrity'],cwd=self.root,capture_output=True,text=True)
 def mutation(self,name,replacement=None):
  p=self.root/name;raw=p.read_bytes();p.unlink()
  try:
   if replacement is not None:p.write_bytes(replacement)
   result=self.cli();self.assertNotEqual(result.returncode,0,result.stdout)
  finally:
   if p.exists():p.unlink()
   p.write_bytes(raw)
 def test_valid_exact_candidate_cli(self):
  result=self.cli();self.assertEqual(result.returncode,0,result.stderr);self.assertEqual(json.loads(result.stdout)['status'],'PASS')
 def test_missing_contract_fails(self):self.mutation('validation/v31_4/contract.json')
 def test_missing_runtime_fails(self):self.mutation('edr_registry_cache.py')
 def test_runtime_mutation_fails(self):self.mutation('edr_registry_cache.py',b'CACHE=None\n')
 def test_historical_assertion_mutation_fails(self):self.mutation('validation/test_v3132_memory.py',b'pass\n')
 def test_schema_contract_mutation_fails(self):self.mutation('edr_cache_v314.json',b'{}\n')
 def test_fake_success_receipt_cannot_replace_runtime(self):
  (self.root/'gate-results.json').write_text(json.dumps({'status':'PASS','sha':'f'*40}),encoding='utf8')
  self.mutation('edr_registry_cache.py')
 def test_unknown_phase_fails(self):
  result=subprocess.run([sys.executable,'-B',str(self.root/'validation/v31_4/release_gate.py'),'--phase','unknown'],cwd=self.root,capture_output=True)
  self.assertNotEqual(result.returncode,0)
if __name__=='__main__':unittest.main()
