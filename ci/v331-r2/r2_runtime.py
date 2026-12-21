"""Versioned execution bindings for the approved R2 corpus; frozen tests stay intact."""
from pathlib import Path
from collections import Counter
from contextlib import closing
import argparse,hashlib,importlib,json,os,runpy,shutil,sqlite3,subprocess,sys,tempfile,time,traceback
HERE=Path(__file__).resolve().parent;C=Path('/candidate');CFG=json.loads((HERE/'contract.json').read_bytes())
sys.dont_write_bytecode=True
def load(p):return json.loads(Path(p).read_bytes())
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def save(p,d):
 p=Path(p);p.parent.mkdir(parents=True,exist_ok=True);q=p.with_name(p.name+'.writing')
 with q.open('w',encoding='utf8')as h:json.dump(d,h,ensure_ascii=False,indent=2);h.flush();os.fsync(h.fileno())
 os.replace(q,p)
def source(root=C,*,posix=True):
 root=Path(root).resolve();raw=(HERE/'source-identity.json').read_bytes();assert hashlib.sha256(raw).hexdigest()==CFG['sourceIdentitySHA256']
 d=json.loads(raw);rows=d['productEntries']+d['validationEntries'];expected={e['path']:e for e in rows}
 assert len(rows)==1485 and len(expected)==1485 and all(d[k]==v for k,v in CFG['frozenSource'].items())
 assert {p.relative_to(root).as_posix()for p in root.rglob('*')if p.is_file()}==set(expected),'R2_SOURCE_INVENTORY'
 for n,e in expected.items():
  p=root/n;assert not p.is_symlink()and p.resolve().is_relative_to(root),'R2_SOURCE_ALIAS';b=p.read_bytes()
  assert len(b)==e['bytes']and hashlib.sha256(b).hexdigest()==e['sha256'],'R2_SOURCE_BYTES:'+n
  assert hashlib.sha1(b'blob '+str(len(b)).encode()+b'\0'+b).hexdigest()==e['oid'],'R2_SOURCE_OID:'+n
  if posix:assert p.stat().st_uid==0 and p.stat().st_gid==0 and p.stat().st_mode&0o777==(0o555 if e['mode']=='100755'else 0o444),'R2_SOURCE_POSIX:'+n
 if posix:
  assert os.getuid()==os.getgid()==10001 and os.statvfs(root).f_flag&os.ST_RDONLY and os.statvfs('/').f_flag&os.ST_RDONLY,'R2_READONLY_UID'
 return {**CFG['frozenSource'],'files':1485,'identitySHA256':CFG['sourceIdentitySHA256']}
def snapshot_source():return [{'path':e['path'],'sha256':sha(C/e['path']),'uid':(C/e['path']).stat().st_uid,'mode':oct((C/e['path']).stat().st_mode&0o777)}for e in load(HERE/'source-identity.json')['productEntries']+load(HERE/'source-identity.json')['validationEntries']]
def hold(code):
 end=time.monotonic()+120
 while not Path('/evidence/HOST-CAPTURED.json').is_file():
  if time.monotonic()>end:return code or 1
  time.sleep(.05)
 return code
def report(ids):return {'status':'PASS','testsRun':len(ids),'expectedCount':len(ids),'expectedIds':ids,'collectedIds':ids,'complete':True,'outcomes':[{'id':i,'status':'PASS'}for i in ids]}
def prepare_home():
 home=Path('/work');(home/'evidence').mkdir(parents=True,exist_ok=True)
 os.environ.update(PQM_V330_R2_RUN_HOME=str(home),PQM_V330_R2_OWNER_EVIDENCE=str(home/'evidence'),PQM_V330_CHROMIUM='/usr/bin/chromium',PYTHONDONTWRITEBYTECODE='1')
 return home
def command(args,folder,timeout,*,cwd=None,env=None):
 folder=Path(folder);folder.mkdir(parents=True,exist_ok=False)
 with(folder/'stdout.log').open('xb')as stdout,(folder/'stderr.log').open('xb')as stderr:
  p=subprocess.run([sys.executable,'-B',*map(str,args)],cwd=cwd or C,stdout=stdout,stderr=stderr,env=os.environ.copy()if env is None else env,timeout=timeout)
 save(folder/'PROCESS.json',{'argv':list(map(str,args)),'exitCode':p.returncode,'source':CFG['frozenSource']});assert p.returncode==0,('CHILD_EXIT',args,p.returncode)
 return p.returncode
def fixture(mode='sandbox'):
 sys.path[:0]=[str(HERE/'adapters'),str(C),str(C/'validation')]
 from validation.v330_gate_env import clean
 clean();os.environ.update(PQM_R2_TEST_MODE=mode,PQM_TCP_BACKLOG='128',PQM_ENABLE_SCHEDULER='0',PQM_ENABLE_PROZORRO_SCHEDULER='0',PQM_ENABLE_VIOLATION_SCHEDULER='0',PQM_ENABLE_NAZK_SCHEDULER='0',PQM_ENABLE_BROWSER='0',PQM_ENABLE_BIDS_UPDATE='0',PQM_BIDS_MODE='disabled')
 import v331r2_fixture as f
 sys.modules['v330_fixture']=f;sys.modules['validation.v330_fixture']=f
 return f
def compatibility(out):
 import importlib.metadata,platform
 for n in ('docx','openpyxl','playwright.sync_api'):importlib.import_module(n)
 assert sys.version_info[:2]==(3,12)and Path('/usr/bin/chromium').is_file()
 expected_playwright=(C/'validation/v330-gate-requirements.txt').read_text().split('playwright==',1)[1].splitlines()[0].strip();assert importlib.metadata.version('playwright')==expected_playwright,'PINNED_PLAYWRIGHT_VERSION'
 assert '.'.join(map(str,sys.version_info[:3]))==os.environ['PYTHON_VERSION'],'PINNED_IMAGE_PYTHON_VERSION'
 node=Path(importlib.import_module('playwright').__file__).parent/'driver/node';assert node.is_file()
 with closing(sqlite3.connect(':memory:'))as con:
  con.create_function('R2_UDF',1,str,deterministic=True);con.execute('CREATE TABLE t(v)');con.execute('CREATE INDEX ix ON t(R2_UDF(v))');assert con.execute("SELECT json_extract('{\"a\":1}','$.a'),ROW_NUMBER()OVER()").fetchone()==(1,1)
 # The old image source is verified as its own accepted identity, never as R2.
 import importlib.util
 spec=importlib.util.spec_from_file_location('accepted_image_source_guard','/app/validation/v330_gate_source_v4.py');module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
 image_proof=module.verify('/app','/gate-provenance/VALIDATION-MANIFEST.json','d040a17024c804d0b6ec3d5e2e2ab6b8b31ded947fa053133b0f33af44ce355c');assert image_proof['effectiveFiles']==1472
 save(out/'OLD-IMAGE-SOURCE.json',image_proof)
 save(out/'runtime.json',{'python':sys.version,'sqlite':sqlite3.sqlite_version,'platform':platform.platform(),'chromium':subprocess.check_output(['/usr/bin/chromium','--version'],text=True),'node':subprocess.check_output([str(node),'--version'],text=True),'playwright':importlib.metadata.version('playwright'),'uid':os.getuid(),'gid':os.getgid(),'mountinfo':Path('/proc/self/mountinfo').read_text()})
 return ['r2-runtime-compatibility']
def upgrade(out):
 home=prepare_home();ids=[];closure=load(HERE/'closure.json')
 for mode in ('production','sandbox'):
  root=Path(tempfile.mkdtemp(prefix='r2-upgrade-'))if mode=='sandbox'else home/'owned-upgrade/production-linux';root.mkdir(parents=True,exist_ok=mode=='sandbox');db=root/('pqm_sandbox.sqlite3'if mode=='sandbox'else'pqm.sqlite3')
  owner=home/'evidence'/('upgrade-owner-'+mode+'-linux.json');save(owner,{'database':str(db),'runtime':str(root),'syntheticOnly':True,'removed':False})
  for phase,src in [('historical',Path('/gate-inputs/closure')/mode),('upgrade',C),('idempotence',C)]:
   folder=home/'evidence'/('upgrade-'+mode+'-'+phase+'-linux');command([HERE/'adapters/upgrade_phase.py',src,db,mode,folder/'results.json',phase],folder,120,cwd=src);d=load(folder/'results.json');assert d['status']=='PASS'and not d['manualV33SchemaCalls']and d['after']['integrity']==[['ok']]and not d['after']['foreignKeys']
   if d['before']:
    for t,rows in d['before']['rows'].items():
     assert len(rows)==len(d['after']['rows'][t])
     for a,b in zip(rows,d['after']['rows'][t]):assert all(b[k]==v for k,v in a.items())
   if phase=='idempotence':assert d['before']==d['after']
   ids.append(mode+'-'+phase)
  if mode=='sandbox':
   retained=home/'owned-upgrade/sandbox-linux/pqm_sandbox.sqlite3';retained.parent.mkdir(parents=True)
   with closing(sqlite3.connect(db))as src:
    with closing(sqlite3.connect(retained))as dst:src.backup(dst)
   assert root.parent==Path(tempfile.gettempdir())and root.name.startswith('r2-upgrade-');shutil.rmtree(root);save(owner,{'database':str(retained),'runtime':str(retained.parent),'syntheticOnly':True,'removed':False})
  save(out/(mode+'-baseline.json'),closure[mode])
 shutil.copytree(home/'evidence',out/'native',dirs_exist_ok=False)
 return ids
def methods(out):
 home=prepare_home();sys.path.insert(0,str(C));from validation.v330_gate_accounting_v3 import actual
 jobs=[]
 for mode in ('production','sandbox'):
  for group,required in CFG['methodIDs'].items():
   if mode=='sandbox'and group=='classification':continue
   folder=out/'launch'/(mode+'-'+group);command([HERE/'adapters/run_checks.py',mode,group,'linux'],folder,180)
   native=home/'evidence'/(mode+'-'+group+'-linux');d=load(native/'results.json');p=load(native/'process.json');actual(d,required,p['exitCode']);assert p['status']=='PASS'
   for n,h in p['sourceBinding'].items():assert sha(C/n)==h
   jobs.append((mode+'-'+group,required,d,p['exitCode'],native))
  required=['test_v330_reader_current.ReaderCurrent.'+n for n in ('test_active_manager_dependents_share_supplier_savepoint','test_notice_marker_rolls_back_with_supplier')]
  command([HERE/'adapters/reader_exact.py',mode,'linux'],out/'launch'/('reader-exact-'+mode),180);native=home/'evidence'/('reader-exact-'+mode+'-linux');d=load(native/'results.json');actual(d,required,0);jobs.append(('reader-exact-'+mode,required,d,0,native))
 command([HERE/'adapters/validate_contracts.py'],out/'launch/negative-controls',180);control=load(home/'evidence/CONTRACT-ACCOUNTING.json');assert len(control['actualResultControls'])==10 and all(x['rejected']for x in control['actualResultControls']);save(out/'negative-controls.json',control)
 assert sum(len(x[1])for x in jobs)==301 and len({i for x in jobs for i in x[1]})==151
 for name,required,d,code,native in jobs:
  shutil.copytree(native,out/'native'/name);save(out/(name+'.json'),d)
 return jobs
def browser(out):
 home=prepare_home();ids=[]
 for mode in ('production','sandbox'):
  src=load(Path('/evidence/CONTEXT.json'));assert src['role']=='browser'
  command([HERE/'adapters/browser_check.py',mode,'linux'],out/'launch'/mode,360);folder=home/'evidence'/('browser-'+mode+'-linux');d=load(folder/'results.json');required=CFG['browserIDs'][mode]
  assert d['status']=='PASS'and d['backendExit']==0 and not d['scriptErrors']and Counter(x['id']for x in d['checks'])==Counter(required)and all(x['status']=='PASS'for x in d['checks'])
  for n,h in d['sourceBinding'].items():assert sha(C/n)==h
  shutil.copytree(folder,out/'native'/mode);ids.extend(mode+':'+i for i in required)
  command([HERE/'adapters/positive_browser.py',mode],out/'launch'/('positive-'+mode),180);folder=home/'evidence'/('positive-browser-'+mode);d=load(folder/'results.json');required=CFG['positiveBrowserIDs'];assert d['status']=='PASS'and d['backendExit']==0 and not d['scriptErrors']and Counter(x['id']for x in d['checks'])==Counter(required)and all(x['status']=='PASS'for x in d['checks'])
  own=[x for x in load(folder/'business-rows.json')['nazk_v33_proofs']if x['document_url']=='https://example.invalid/OWN-R2-POSITIVE'];assert own and all(x['actor']=='v330.admin'for x in own)
  shutil.copytree(folder,out/'native'/('positive-'+mode));ids.extend('positive-'+mode+':'+i for i in required)
 assert len(ids)==106
 return ids
def rollback(out):
 from contextlib import contextmanager
 import ast
 home=prepare_home();ids=[]
 for mode in ('production','sandbox'):
  old=Path('/gate-inputs/closure')/mode;raw=(old/'reference_directories.py').read_bytes();node=next(x for x in ast.parse(raw).body if isinstance(x,ast.FunctionDef)and x.name=='_database_connection')
  os.environ['PQM_SANDBOX']='1'if mode=='sandbox'else'0'
  if mode=='sandbox':
   import types,re
   ns={'os':os,'re':re};nodes=[x for x in ast.parse((old/'nazk_v33.py').read_bytes()).body if isinstance(x,ast.FunctionDef)and x.name in ('enabled','name')];exec(compile(ast.Module(body=nodes,type_ignores=[]),'exact-old-helpers','exec'),ns);m=types.ModuleType('nazk_v33');m.enabled=ns['enabled'];m.name=ns['name'];sys.modules['nazk_v33']=m
  ns={'sqlite3':sqlite3,'contextmanager':contextmanager};exec(compile(ast.Module(body=[node],type_ignores=[]),'exact-old-factory','exec'),ns)
  source_db=Path(load(home/'evidence'/('upgrade-owner-'+mode+'-linux.json'))['database']);root=Path(tempfile.mkdtemp(prefix='r2-compat-'));db=root/('pqm_sandbox.sqlite3'if mode=='sandbox'else'pqm.sqlite3')
  with closing(sqlite3.connect(source_db.as_uri()+'?mode=ro',uri=True))as a:
   with closing(sqlite3.connect(db))as b:a.backup(b)
  def snapshot(con):return {'schema':list(con.execute('SELECT type,name,tbl_name,sql FROM sqlite_master WHERE sql IS NOT NULL ORDER BY type,name')),'rows':{r[0]:list(con.execute('SELECT * FROM "'+r[0]+'" ORDER BY rowid'))for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'AND name NOT LIKE 'sqlite_%'")}}
  with ns['_database_connection'](db)as con:
   before=snapshot(con);objects=[r for r in before['schema']if r[3]and 'NORMALIZE_NAME'in r[3].upper()];assert len(objects)==1 and objects[0][1]=='ix_nazk_v33_normalized';error=None
   try:con.execute("INSERT INTO nazk_registry(source_id,full_name,raw_json)VALUES('__r2_compat__','Власна особа','{}')")
   except sqlite3.OperationalError as e:error=str(e)
   finally:con.rollback()
   assert (error is not None)==(mode=='production')and(mode!='production'or'NORMALIZE_NAME'in error);assert snapshot(con)==before
   con.execute('DROP INDEX ix_nazk_v33_normalized');con.commit();dropped=snapshot(con);assert dropped['rows']==before['rows']
   con.execute("INSERT INTO nazk_registry(source_id,full_name,raw_json)VALUES('__r2_compat__','Власна особа','{}')");con.execute("UPDATE nazk_registry SET full_name='Інша власна особа'WHERE source_id='__r2_compat__'");con.execute("DELETE FROM nazk_registry WHERE source_id='__r2_compat__'");con.rollback();assert snapshot(con)==dropped
   assert list(con.execute('PRAGMA integrity_check'))==[('ok',)]and not list(con.execute('PRAGMA foreign_key_check'))
  owner=home/'evidence'/('upgrade-owner-compat-'+mode+'.json');save(owner,{'database':str(db),'syntheticOnly':True});folder=home/'evidence'/('compat-return-'+mode);command([HERE/'adapters/upgrade_phase.py',C,db,mode,folder/'results.json','upgrade'],folder,120)
  with closing(sqlite3.connect(db))as con:
   after=snapshot(con);assert before==after
  save(out/(mode+'.json'),{'status':'PASS','oldSourceSHA256':hashlib.sha256(raw).hexdigest(),'beforeError':error,'incompatibleObjects':objects if error else [],'onlyDerivedIndexRemoved':True,'rowsPreserved':True,'stockR2RecreatedExactSchema':True,'phaseResult':load(folder/'results.json')});shutil.rmtree(root);ids.append(mode+'-derived-index-compatibility')
 return ids
def interruption(out):
 # Existing business operations execute in an owned child; parent kills the actual
 # process at a deterministic boundary, then a fresh process reads persisted state.
 from r2_job_context import environment
 home=prepare_home();ids=[]
 for mode in ('production','sandbox'):
  for kind in ('refresh','reconciliation','reader'):
   d=out/(mode+'-'+kind);d.mkdir();context={'mode':mode,'kind':kind,'directory':str(d),'owner':load('/work/OWNER.json')};save(d/'context.json',context)
   p=subprocess.Popen([sys.executable,'-B',str(HERE/'r2_scenarios.py'),'interrupt-worker',str(d)],cwd=C,env=environment(d,'worker'),stdout=(d/'stdout.log').open('wb'),stderr=(d/'stderr.log').open('wb'))
   end=time.monotonic()+120
   while not(d/'READY.json').exists():
    assert p.poll()is None,'INTERRUPTION_CHILD_EXITED';assert time.monotonic()<end,'INTERRUPTION_READY_TIMEOUT';time.sleep(.02)
   before=load(d/'READY.json');p.kill();code=p.wait(timeout=10);assert code==-9;save(d/'KILLED.json',{'pid':p.pid,'exitCode':code,'ready':before,'readySHA256':sha(d/'READY.json')})
   command([HERE/'r2_scenarios.py','interrupt-readback',d],d/'readback',120,env=environment(d,'readback'));assert load(d/'READBACK.json')['status']=='PASS';ids.append(mode+'-'+kind+'-SIGKILL-recovery')
 return ids
def main():
 p=argparse.ArgumentParser();p.add_argument('--phase',choices=CFG['mandatoryPhases']+['resource-preview-backend'],required=True);p.add_argument('--output',required=True);a=p.parse_args();out=Path(a.output);out.mkdir(parents=True,exist_ok=False);sys.path[:0]=[str(C),str(C/'validation'),str(HERE),str(HERE/'adapters')]
 from validation.v330_gate_artifacts_v3 import persist
 before=source();prepare_home();save(out/'SOURCE-PRE.json',before);jobs=[];code=1
 try:
  if a.phase=='methods':
   native=methods(out);jobs=[{'name':'r2-'+n,'kind':'unittest','expected':ids,'relativeResult':n+'.json','status':'PASS','exitCode':c}for n,ids,d,c,path in native]
  else:
   if a.phase in ('compatibility','upgrade','browser','rollback','interruption'):ids=globals()[a.phase](out)
   elif a.phase=='postidentity':ids=['r2-source-postidentity'];save(out/'SOURCE-INVENTORY.json',snapshot_source())
   else:
    command([HERE/'r2_scenarios.py',a.phase,out],out/'launch',CFG['resources'][0 if a.phase=='resource-flow'else 1 if a.phase=='resource-category'else 2]['deadlineSeconds']);d=load(out/'scenario.json');assert d['status']=='PASS';ids=[a.phase]
   save(out/'phase-outcomes.json',report(ids));jobs=[{'name':'r2-'+a.phase,'kind':'unittest','expected':ids,'relativeResult':'phase-outcomes.json','status':'PASS','exitCode':0}]
  after=source();assert after==before
  for j in jobs:(out/(j['name']+'.log')).write_text('Actual native logs retained in native/ or launch/; no synthesized execution.\n')
  save(out/'PLAN.json',{'strictLinux':True,'phase':a.phase,'jobs':[{k:v for k,v in j.items()if k not in ('status','exitCode')}for j in jobs]})
  save(out/'SOURCE-POST.json',after);save(out/'BINDING.json',{'phase':a.phase,'source':before,'executionSHA256':sha(HERE/'execution-manifest.json'),'owner':load('/work/OWNER.json')})
  persist(out,{'status':'PASS','sourceUnchanged':True,'jobs':jobs});code=0
 except BaseException:
  save(out/'FAILURE.json',{'status':'FAIL','traceback':traceback.format_exc()});persist(out,{'status':'FAIL','sourceUnchanged':False,'jobs':jobs});traceback.print_exc()
 return hold(code)if os.getpid()==1 else code
if __name__=='__main__':raise SystemExit(main())
