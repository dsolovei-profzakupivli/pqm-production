from pathlib import Path
from datetime import datetime,timezone
from contextlib import closing
import concurrent.futures,hashlib,json,os,sqlite3,subprocess,sys,traceback
O=Path(__file__).resolve().parent;D=O;R=Path(os.environ['V333_ACTIVATION_OUTPUT']);assert R.is_dir()and R==R.resolve()and R.is_relative_to('/evidence/gate');assert sys.platform.startswith('linux')and os.getuid()==os.getgid()==10001
source=Path('/candidate');digest=hashlib.sha256((source/'admission_resolver.py').read_bytes()).hexdigest();out=[]
def save():(R/'RESULTS.json').write_text(json.dumps({'outcomes':out,'workingDBAccess':False,'clock':'actual subprocess bounded UTC','actualLinux':'ACTUAL_LINUX_UID10001'},ensure_ascii=False,indent=2)+'\n',encoding='utf8')
for mode in ['production','sandbox']:
 db=R/(mode+'.sqlite3')
 with closing(sqlite3.connect(db))as c:
  c.executescript("CREATE TABLE runtime_feature_settings(feature_key TEXT PRIMARY KEY,enabled INTEGER NOT NULL CHECK(enabled IN(0,1)),updated_at TEXT NOT NULL,updated_by TEXT NOT NULL);CREATE TABLE own_sentinel(id INTEGER PRIMARY KEY,value TEXT);INSERT INTO own_sentinel VALUES(1,'PRESERVE');");c.commit()
 def snapshot():
  with closing(sqlite3.connect(db))as c:return {'schema':list(c.execute('SELECT type,name,tbl_name,sql FROM sqlite_master ORDER BY type,name')),'business':list(c.execute('SELECT *FROM own_sentinel')),'marker':list(c.execute('SELECT *FROM runtime_feature_settings'))}
 baseline=snapshot()
 def run(name,expected,*,activate=False,confirm=True,requested=mode,runtime=mode,release='a'*40,actual_as='a'*40,h=digest,extra=(),database=None):
  receipt=R/(mode+'-'+name+'.json');env=dict(os.environ,PQM_SANDBOX='1'if runtime=='sandbox'else'0',RENDER_GIT_COMMIT=actual_as)
  argv=[sys.executable,'-X','utf8','-B',str(D/'activate_reg07.py'),'--activate'if activate else'--check','--source-root',str(source),'--db',str(database or db),'--environment',requested,'--release-as',release,'--actor','INDEPENDENT-OWNED-FIXTURE','--expected-module-sha256',h,'--receipt',str(receipt),*extra]
  if activate and confirm:argv.append('--confirm-actual-activation')
  before=snapshot();start=datetime.now(timezone.utc);p=subprocess.run(argv,env=env,capture_output=True,timeout=20);end=datetime.now(timezone.utc);after=snapshot();detail=json.loads(receipt.read_bytes())if receipt.exists()else None
  row={'id':mode+'.'+name,'outcome':'PASS','exit':p.returncode,'expectedExit':expected,'receipt':str(receipt),'receiptData':detail,'stdout':p.stdout.decode('utf8','replace'),'stderr':p.stderr.decode('utf8','replace'),'before':before,'after':after}
  try:
   assert p.returncode==expected,row
   assert before['schema']==after['schema']==baseline['schema']and after['business']==baseline['business']
   if expected:assert before==after
   if name=='first-actual':
    assert start<=datetime.fromisoformat(detail['marker']['T0'])<=end;assert detail['metadataRowChanges']==1;row['clockBounds']=[start.isoformat(),end.isoformat()]
  except Exception:row['outcome']='FAIL';row['error']=traceback.format_exc()
  out.append(row);save();return after,detail
 run('missing-check',1);run('explicit-confirmation-required',1,activate=True,confirm=False)
 first,proof=run('first-actual',0,activate=True);assert first['marker'][0][1]==0
 run('restart-read-only',0)
 after,later=run('later-release-no-reset',0,activate=True,release='b'*40,actual_as='b'*40);assert after==first and later['marker']==proof['marker']
 run('runtime-environment-mismatch',1,activate=True,runtime='sandbox'if mode=='production'else'production')
 run('foreign-marker',1,activate=True,requested='sandbox'if mode=='production'else'production',runtime='sandbox'if mode=='production'else'production')
 run('wrong-module-hash',1,activate=True,h='0'*64)
 run('runtime-AS-mismatch',1,activate=True,actual_as='c'*40)
 run('missing-runtime-AS',1,activate=True,actual_as='')
 run('no-arbitrary-T0',2,activate=True,extra=('--time','2026-01-01T00:00:00Z'))
 missing=R/(mode+'-missing.sqlite3');run('missing-DB-not-created',1,activate=True,database=missing);assert not missing.exists()
 for label,field,value in [('malformed','updated_by','{}'),('nonactive','updated_by',json.dumps({**json.loads(first['marker'][0][3]),'activation_state':'inactive'})),('enabled-integration','enabled',1),('invalid-T0','updated_at','broken')]:
  with closing(sqlite3.connect(db))as c:
   c.execute('DELETE FROM runtime_feature_settings');c.execute('INSERT INTO runtime_feature_settings VALUES(?,?,?,?)',first['marker'][0]);c.execute('UPDATE runtime_feature_settings SET '+field+'=?',(value,));c.commit()
  run(label+'-never-reset',1,activate=True)
 db.unlink()
save();assert all(e['outcome']=='PASS'for e in out)
print(json.dumps({'actual':len(out),'counts':{'PASS':len(out)},'ownedDBsRemoved':True}))
