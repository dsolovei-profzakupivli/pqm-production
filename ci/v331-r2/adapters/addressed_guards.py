"""Exact unchanged guards + addressed stock schema smoke, on owned fixtures."""
from pathlib import Path
import json,os,sys,unittest
sys.dont_write_bytecode=True
H=Path('/execution');C=Path('/candidate');sys.path[:0]=[str(H/'adapters'),str(C),str(C/'validation')]
phase=sys.argv[1];out=Path(sys.argv[2]);assert sys.platform.startswith('linux')and os.getuid()==os.getgid()==10001 and not os.access(C,os.W_OK)
os.environ['PQM_R2_TEST_MODE']=sys.argv[3];assert sys.argv[3]in('sandbox','production')
from validation.v330_gate_core import run
spec=json.loads((H/'native-spec.json').read_bytes())[phase]
if phase=='path-guards':
 os.environ['PQM_V330_CLASSIFICATION_TRACE']=str(out/'classification.json')
 from validation.v330_lnx3_r1_checks import HistoricalDestinationR1
 from validation.v330_lnx_tests_v4 import Adapters
 from validation.v330_gate_oauth_v3 import OAuthReader
 from validation.v330_gate_routes_v3 import validate,OAUTH,TARGET
 mapping=validate();assert len(OAUTH)==2 and all(mapping['slots'][i]['target']==TARGET for i in OAUTH)
 HistoricalDestinationR1.__module__='validation.v330_lnx3_r1_checks'
 suite=unittest.defaultTestLoader.loadTestsFromNames(spec)
else:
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
result=run(suite,spec,out/'results.json')
if phase=='path-guards':
 from validation.v330_lnx3_r1_checks import PROBES
 (out/'destination-probes.json').write_text(json.dumps({'actualOS':sys.platform,'actualLinuxConfirmation':True,'probes':PROBES},indent=2),encoding='utf8')
 trace=json.loads((out/'classification.json').read_bytes());assert trace['status']=='PASS'and trace['completedModes']==['sandbox','production']and len(trace['cases'])==2
f=sys.modules.get('v331r2_fixture')
if f is not None and f.TEMP.exists():f.cleanup()
(out/'GUARDS.json').write_text(json.dumps({'actualLinux':True,'uid':os.getuid(),'sourceReadonly':not os.access(C,os.W_OK),'phase':phase}),encoding='utf8')
raise SystemExit(0 if result.wasSuccessful()and not result.skipped else 1)
