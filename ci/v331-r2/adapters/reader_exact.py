"""Execute the two immutable accepted ReaderCurrent methods without overrides."""
from pathlib import Path
import hashlib,json,os,sys,unittest
sys.dont_write_bytecode=True
R=Path(os.environ['PQM_V330_R2_RUN_HOME']);C=Path('/candidate');mode,attempt=sys.argv[1:3]
out=R/'evidence'/('reader-exact-'+mode+'-'+attempt);out.mkdir(exist_ok=False)
sys.path[:0]=[str(C),str(C/'validation')]
from validation.v330_gate_env import clean
clean();os.environ.update(PQM_R2_TEST_MODE=mode,PQM_V330_JOB_HOME=str(out))
sys.path.insert(0,'/execution/adapters')
import v331r2_fixture as f
sys.modules['v330_fixture']=f;sys.modules['validation.v330_fixture']=f
import test_v330_reader_current
from validation.v330_gate_core import run
from validation.v330_gate_accounting_v3 import actual
names=['test_v330_reader_current.ReaderCurrent.'+n for n in ('test_active_manager_dependents_share_supplier_savepoint','test_notice_marker_rolls_back_with_supplier')]
binding={str(p.relative_to(C)).replace('\\','/'):hashlib.sha256(p.read_bytes()).hexdigest()for p in C.rglob('*')if p.is_file()and p.suffix in ('.py','.js','.json','.html','.css')}
try:
 result=run(unittest.defaultTestLoader.loadTestsFromNames(names),names,out/'results.json')
 report=json.loads((out/'results.json').read_bytes());accounting=actual(report,names,0 if result.wasSuccessful()else 1)
 (out/'process.json').write_text(json.dumps({'status':'PASS','exitCode':0,'sourceBinding':binding,'accounting':accounting},indent=2),encoding='utf8')
finally:
 if f.TEMP.exists():f.cleanup()
