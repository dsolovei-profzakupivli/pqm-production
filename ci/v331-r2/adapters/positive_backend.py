from pathlib import Path
import json,os,sys
O=Path('/execution/adapters');C=Path('/candidate')
sys.dont_write_bytecode=True;sys.path[:0]=[str(O),str(C),str(C/'validation')]
from validation.v330_gate_env import clean
clean();mode=sys.argv[1];os.environ.update(PQM_R2_TEST_MODE=mode,PQM_ENABLE_SCHEDULER='0',PQM_ENABLE_PROZORRO_SCHEDULER='0',PQM_ENABLE_VIOLATION_SCHEDULER='0',PQM_ENABLE_NAZK_SCHEDULER='0',PQM_ENABLE_BROWSER='0',PQM_ENABLE_BIDS_UPDATE='0',PQM_BIDS_MODE='disabled')
import v331r2_fixture as f
sys.modules['v330_fixture']=f;sys.modules['validation.v330_fixture']=f
import test_v331r2_current as t
S=f.server;service,thread,url=f.http_service();method=json.loads((C/'validation/v331r2_ids.json').read_bytes())['current'][0].split('.')[-1];helper=t.Current(method);helper.url=url;helper.cookie=''
try:
 assert helper.http('/api/login',{'username':'v330.admin','password':'LocalV330FixtureOnly!'})[0]==200
 helper.seed(count=2);task=helper.tasks()[0]
 print(json.dumps({'url':url,'task':task['id'],'mode':f.MODE,'upgradedFrom':f.UPGRADE_SOURCE,'temp':str(f.TEMP)}),flush=True);input()
finally:
 service.shutdown();service.server_close();thread.join(10)
 with S.db()as con:
  result={n:[dict(r)for r in con.execute('SELECT * FROM '+n+' ORDER BY rowid')]for n in ('nazk_v33_proofs','supplier_nazk_check_evidence','supplier_nazk_check_events')}
 (Path(os.environ['PQM_V330_JOB_HOME'])/'business-rows.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf8')
 if f.TEMP.exists():f.cleanup()
