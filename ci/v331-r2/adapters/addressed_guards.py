"""Exact unchanged guards + addressed stock schema smoke, on owned fixtures."""
from pathlib import Path
import json,os,sys,unittest
sys.dont_write_bytecode=True
H=Path('/execution');C=Path('/candidate');sys.path[:0]=[str(H/'adapters'),str(C),str(C/'validation')]
phase=sys.argv[1];out=Path(sys.argv[2]);scope=sys.argv[4]if len(sys.argv)>4 else'startup';assert sys.platform.startswith('linux')and os.getuid()==os.getgid()==10001 and not os.access(C,os.W_OK)
os.environ['PQM_R2_TEST_MODE']=sys.argv[3];assert sys.argv[3]in('sandbox','production')
from validation.v330_gate_core import run
spec=json.loads((H/'native-spec.json').read_bytes())[phase]
before={p.relative_to(C).as_posix():__import__('hashlib').sha256(p.read_bytes()).hexdigest()for p in C.rglob('*')if p.is_file()}if phase=='path-guards'else None
if phase=='path-guards'and scope=='classification':
 assert sys.argv[3]=='production'
 from classification_controller import execute
 code=execute(out,logical_mode='production')
elif phase=='path-guards':
 assert scope=='guards'and sys.argv[3]=='sandbox';spec=spec[:-1]
 from validation.v330_lnx3_r1_checks import HistoricalDestinationR1
 from validation.v330_lnx_tests_v4 import Adapters
 from validation.v330_gate_oauth_v3 import OAuthReader
 from validation.v330_gate_routes_v3 import validate,OAUTH,TARGET
 mapping=validate();assert len(OAUTH)==2 and all(mapping['slots'][i]['target']==TARGET for i in OAUTH)
 HistoricalDestinationR1.__module__='validation.v330_lnx3_r1_checks'
 suite=unittest.defaultTestLoader.loadTestsFromNames(spec)
else:
 assert phase=='startup'and scope=='startup'
 class StockStartup(unittest.TestCase):
  def test_owned_stock_startup_schema_fk_idempotence(self):
   import v331r2_fixture as f
   S=f.server
   def scan():
    with S.db()as con:
     self.assertEqual(con.execute('PRAGMA integrity_check').fetchall()[0][0],'ok');self.assertEqual(con.execute('PRAGMA foreign_key_check').fetchall(),[])
     return [tuple(r)for r in con.execute("SELECT type,name,tbl_name,sql FROM sqlite_master WHERE sql IS NOT NULL ORDER BY type,name")]
   try:
    before=scan();self.assertTrue(len(before)>100);S.init_db();S.init_reference_tables(S.DB_PATH);self.assertEqual(scan(),before)
    (out/'schema.json').write_text(json.dumps({'actualSchema':before,'database':str(S.DB_PATH),'syntheticOnly':True,'stockInitRepeated':True}),encoding='utf8')
   finally:f.cleanup()
 StockStartup.__module__='__main__'
 suite=unittest.TestSuite([StockStartup('test_owned_stock_startup_schema_fk_idempotence')])
if scope!='classification':
 result=run(suite,spec,out/'results.json');code=0 if result.wasSuccessful()and not result.skipped else 1
if phase=='path-guards'and scope=='guards':
 from validation.v330_lnx3_r1_checks import PROBES
 (out/'destination-probes.json').write_text(json.dumps({'actualOS':sys.platform,'actualLinuxConfirmation':True,'probes':PROBES},indent=2),encoding='utf8')
f=sys.modules.get('v331r2_fixture')
if f is not None and f.TEMP.exists():f.cleanup()
(out/'GUARDS.json').write_text(json.dumps({'actualLinux':True,'uid':os.getuid(),'sourceReadonly':not os.access(C,os.W_OK),'phase':phase}),encoding='utf8')
if phase=='path-guards':
 after={p.relative_to(C).as_posix():__import__('hashlib').sha256(p.read_bytes()).hexdigest()for p in C.rglob('*')if p.is_file()}
 assert before==after,'GUARD_CHILD_SOURCE_CHANGED'
 (out/'process.json').write_text(json.dumps({'status':'PASS'if code==0 else'FAIL','exitCode':code,'scope':scope,'sourceBinding':before}),encoding='utf8')
raise SystemExit(code)
