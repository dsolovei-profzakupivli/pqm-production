"""Fresh addressed child; canonical source, exact mode, owned output, no egress."""
from pathlib import Path
import os,runpy,sys
import r2_runtime as R
from r2_job_context import transport_bindings
transport_bindings();R.source();kind=sys.argv[1];assert kind in('matrix.py','download_checks.py','generation_guards.py','filesystem_checks.py','fencing','repeats')
try:
 if kind in('fencing','repeats'):
  import importlib
  importlib.import_module('rc1_'+kind).run(Path(os.environ['ACCEPT_OUTPUT']))
 else:
  sys.path.insert(0,str(R.HERE/'rc1_n09'));runpy.run_path(str(R.HERE/'rc1_n09'/kind),run_name='__main__')
finally:
 if kind in('fencing','repeats'):
  f=sys.modules.get('v331r2_fixture');assert f is not None,'CONTROL_FIXTURE_NOT_ESTABLISHED'
  if f.TEMP.exists():f.cleanup()
  R.save(Path(os.environ['ACCEPT_OUTPUT'])/'CONTROL-CLEANUP.json',{'fixtureRemoved':not f.TEMP.exists(),'kind':kind,'onlyOwnSyntheticFixture':True})
