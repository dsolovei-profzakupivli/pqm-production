"""Only addressed POSIX/process and changed-resource scenarios; synthetic inputs."""
from pathlib import Path
from contextlib import closing
import hashlib,io,json,os,runpy,signal,sqlite3,subprocess,sys,tempfile,threading,time,traceback
import r2_runtime as R
import r2_job_context as J
C=R.C;H=R.HERE
def install(mode='sandbox'):
 f=R.fixture(mode);f.install_transport();S=f.server
 # Accepted constructor-only selection: no Handler/class-method or SQL changes.
 native=S.ThreadingHTTPServer;klass=S.ExclusiveThreadingHTTPServer
 assert klass.request_queue_size==128 and issubclass(klass,native)
 def factory(*a,**kw):
  owned=J.require_context()
  s=klass(*a,**kw);R.save(Path(os.environ['PQM_V330_JOB_HOME'])/'SERVER-PROFILE.json',{'class':type(s).__module__+'.'+type(s).__name__,'requestQueueSize':s.request_queue_size,'socket':list(s.server_address),'pid':os.getpid(),'uid':os.getuid(),'constructorOnly':True})
  if owned['role']=='preview-backend':R.save(Path(owned['base'])/'SERVER-READY.json',{'listenerBound':True,'socket':list(s.server_address),'pid':os.getpid(),'ownerContext':owned})
  return s
 S.ThreadingHTTPServer=factory
 return f
def helper(f):
 import test_v331r2_current as t
 cls=t.Integration;method=next(n for n in dir(cls)if n.startswith('test_'));h=cls(method);service,thread,url=f.http_service();h.url=url;h.cookie='';assert h.http('/api/login',{'username':'v330.admin','password':'LocalV330FixtureOnly!'})[0]==200
 return h,service,thread,t
def committed_business(con):
 tables=('supplier_edr_profiles','supplier_managers','operational_tasks','nazk_v33_facts','nazk_v33_proofs','submissions','qualifications','registry_contracts')
 return {n:[dict(r)for r in con.execute('SELECT * FROM '+n+' ORDER BY rowid')]for n in tables}
def interrupt_worker(out):
 ctx=R.load(out/'context.json');owned=J.bind(out,'worker')
 f=install(ctx['mode']);S=f.server;h,svc,thread,t=helper(f);h.seed(count=0)
 # Establish actual previous Reader/NAZK success through shipped operations.
 ready=h.preview('ЮО',f.cells(M='OWN previous success'));assert h.apply('ЮО',ready)['phase']=='completed'
 fetch=t.Current.refresh;job=t.Current(next(n for n in dir(t.Current)if n.startswith('test_')));job.url=h.url;job.cookie=h.cookie;assert job.refresh()['status']=='ok'
 with S.db()as con:t.v.mark_reader_manager_change(con,t.CODE)
 def snap():
  with S.db()as con:return {'reference':[dict(r)for r in con.execute('SELECT * FROM reference_sync_state ORDER BY source')],'notice':t.v.notice(con),'readerLast':[dict(r)for r in con.execute('SELECT * FROM google_reader_last ORDER BY sheet')],'noticeRows':[dict(r)for r in con.execute('SELECT * FROM nazk_refresh_required_v33 ORDER BY supplier_code')],'business':committed_business(con)}
 before=snap();R.save(out/'BEFORE.json',before)
 def blocked(*a,**kw):
  with S.db()as con:lease=[dict(r)for r in con.execute('SELECT * FROM scheduler_job_leases')]
  if ctx['kind']!='reader':assert lease,'ACTUAL_OWNED_JOB_LEASE_REQUIRED'
  R.save(out/'READY.json',{'database':str(S.DB_PATH),'mode':ctx['mode'],'kind':ctx['kind'],'pid':os.getpid(),'before':before,'leases':lease,'ownerContext':owned,'ownerBoundary':'upstream read / pre-reconcile / Reader fetch; no replacement success result'})
  while True:time.sleep(.05)
 if ctx['kind']=='reader':
  S._google_edr_sheet_values=blocked;assert h.http('/api/supplier-edr-sync/preview',{'sheet':'ЮО'})[0]==202
 else:
  if ctx['kind']=='refresh':
   if ctx['mode']=='sandbox':S.sandbox_runtime.fetch_nazk_bytes=blocked
   else:t.old_notice.refs._fetch=blocked
  else:
   upstream=lambda *args:job.registry_payload()
   if ctx['mode']=='sandbox':S.sandbox_runtime.fetch_nazk_bytes=upstream
   else:t.old_notice.refs._fetch=upstream
   S.rebuild_nazk_tasks=blocked
  assert S.start_nazk_registry_refresh(manual_authorized=True,actor='v330.admin')
 while True:time.sleep(.1)
def restore_owned_snapshot(out,ready):
 context=J.require_context();assert context['role']=='readback'and context['owner']==ready['ownerContext']['owner']
 db=Path(ready['database']).resolve(strict=True);assert db.is_relative_to(out.resolve()/'tmp/worker')
 assert 'PQM_V330_R2_UPGRADE_DATABASE' not in os.environ,'NO_INHERITED_UPGRADE_DATABASE'
 f=install(ready['mode']);S=f.server;import nazk_v33 as v
 # Restore into the fresh owned fixture AFTER its one-time synthetic seeding.
 # Re-running the seeding after a snapshot backup would duplicate fixture rows.
 with closing(sqlite3.connect(db.as_uri()+'?mode=ro',uri=True))as original:
  with closing(sqlite3.connect(S.DB_PATH))as fresh:original.backup(fresh)
 S.init_db();S.init_reference_tables(S.DB_PATH) # stock current startup, never manual v33 DDL
 return f
def interrupt_readback(out):
 owned=J.readback(out)
 ready=R.load(out/'READY.json');db=Path(ready['database']);assert db.is_relative_to(out.resolve())and R.load(out/'KILLED.json')['exitCode']==-9
 f=restore_owned_snapshot(out,ready);S=f.server;import nazk_v33 as v
 before=ready['before']
 with S.db()as con:
  after={'reference':[dict(r)for r in con.execute('SELECT * FROM reference_sync_state ORDER BY source')],'notice':v.notice(con),'readerLast':[dict(r)for r in con.execute('SELECT * FROM google_reader_last ORDER BY sheet')],'noticeRows':[dict(r)for r in con.execute('SELECT * FROM nazk_refresh_required_v33 ORDER BY supplier_code')]}
  assert after['readerLast']==before['readerLast']and after['noticeRows']==before['noticeRows']and after['notice']==before['notice']
  assert committed_business(con)==before['business'],'INTERRUPTION_PARTIAL_BUSINESS_CHANGE'
  previous={r['source']:r['last_success_receipt_json']for r in before['reference']};assert all(r['last_success_receipt_json']==previous[r['source']]for r in after['reference'])
  integrity=list(con.execute('PRAGMA integrity_check'));assert [tuple(r)for r in integrity]==[('ok',)]and not list(con.execute('PRAGMA foreign_key_check'))
  if ready['kind']=='reader':assert f.reader.status(con,'ЮО')['phase']=='failed'
  import scheduler_runtime as sr
  for lease in ready['leases']:
   # A foreign token cannot renew/release/commit the previous owner's lease.
   try:sr.require_current_lease(con,lease['job_key'],'OWN-FOREIGN-TOKEN')
   except (ValueError,RuntimeError):pass
   else:raise AssertionError('FOREIGN_LEASE_ACCEPTED')
 assert not f.GOOGLE_CALLS,'UNEXPECTED_REPLAY_ON_READBACK'
 R.save(out/'READBACK.json',{'status':'PASS','freshPID':os.getpid(),'killedPID':ready['pid'],'ownerContext':owned,'previousLastSuccessPreserved':True,'noticeRevisionsPreserved':True,'readerNoReplay':True,'foreignOwnerRejected':True,'committedBusinessPreserved':True,'ownedReadbackDatabase':str(S.DB_PATH),'workerDatabase':str(db),'integrity':'ok','after':after})
 f.cleanup()
def resource_flow(out):
 J.bind(out,'resource-flow');f=install();sys.argv=[str(H/'adapters/resource_v4.py'),str(out/'native-resource.json'),'10000','--population','10000','--registry','50000','--tasks']
 code=0
 try:runpy.run_path(str(H/'adapters/resource_v4.py'),run_name='__main__')
 except SystemExit as e:code=0 if e.code is None else e.code
 assert type(code)is int and code==0;d=R.load(out/'native-resource.json');assert d['status']=='PASS'and d['rows']==10000 and d['registryRows']==50000 and d['dependentTasks']is True and d['actualOfficerHTTPWrites']['status']=='PASS'
 R.save(out/'scenario.json',{'status':'PASS','id':'resource-flow','native':d,'ledgerSHA256':R.sha((out/'native-resource.json').with_suffix('.writer.jsonl'))})
def category(out):
 J.bind(out,'resource-category');f=install();S=f.server;import supplier_manual_classification as m,nazk_v33 as v
 from openpyxl import load_workbook
 count=0;phase='setup';measure={};native_connect=sqlite3.connect
 def traced(*a,**kw):
  con=native_connect(*a,**kw)
  def trace(sql):
   nonlocal count;count+=1
  con.set_trace_callback(trace);return con
 with S.db()as con:
  for i in range(10000):
   code=str(71000000+i);f.seed(con,code,commit=False);sid='v330-'+code;qid='q-'+code;con.execute('UPDATE submissions SET qualification_id=? WHERE id=?',(qid,sid));con.execute("INSERT INTO qualifications(id,framework_id,submission_id,status,raw_json,synced_at)VALUES(?,'v330',?,'active',?,'2026-12-17')",(qid,sid,json.dumps({'id':qid,'submissionID':sid,'status':'active','date':'2026-12-15T12:00:00+02:00'})));con.execute("INSERT INTO registry_contracts(id,framework_id,qualification_id,supplier_code,status,raw_json,synced_at)VALUES(?,'v330',?,?,'active','{}','2026-12-17')",('rc-'+code,qid,code))
  for i in range(50000):con.execute("INSERT INTO nazk_registry(source_id,full_name,sentence_date,raw_json)VALUES(?,?,'2025-01-01','{}')",('resource-'+str(i),'Стороння Особа '+str(i)))
  before={n:[tuple(r)for r in con.execute('SELECT * FROM '+n+' ORDER BY rowid')]for n in ('submissions','qualifications','registry_contracts','operational_tasks')}
  result=m.save_many(con,[{'supplier_code':str(71000000+i),'subject_type':'nonexistent','expected_revision':0}for i in range(1000)],actor='v330.admin',officer_id=33000,officer_name='ТЕСТОВА УО');assert len(result)==1000
 S.refresh_supplier_registry_summary();sqlite3.connect=traced
 def measured(name,fn):
  nonlocal phase;phase=name;initial=count;start=time.monotonic();value=fn();measure[name]={'seconds':time.monotonic()-start,'sqlStatements':count-initial};assert measure[name]['sqlStatements']>0;return value
 listing=measured('category-filter',lambda:S.list_qualified_suppliers({'entity_type':['nonexistent'],'size':['100']}));assert listing['total']==1000 and listing['nonexistent_total']==1000 and listing['real_total']==0
 stats=measured('statistics',lambda:S.application_stats({}));assert stats['suppliers_nonexistent']==1000
 blob=measured('xlsx',lambda:S.supplier_registry_excel({}));book=load_workbook(io.BytesIO(blob),read_only=True);rows=list(book.active.values);assert len(rows)==10001 and rows[0][-1]=='Тип постачальника';assert sum('Неіснуючі / тестові'in str(row[-1])for row in rows[1:])==1000;book.close()
 with S.db()as con:
  after={n:[tuple(r)for r in con.execute('SELECT * FROM '+n+' ORDER BY rowid')]for n in before};assert before==after
  assert len(m.excluded_codes(con))==1000
 # Run the existing exact proof/coverage assertions once at the accepted REG size.
 import test_v331r2_current as t
 with S.db()as con:con.execute("DELETE FROM nazk_registry WHERE source_id='resource-49999'")
 h=t.Current('test_H02_confirmed_historical_identity_cross_supplier')
 h.base=f.memory();h.service,h.thread,h.url=f.http_service()
 try:h.setUp();getattr(h,h._testMethodName)()
 finally:h.service.shutdown();h.service.server_close();h.thread.join(10);h.base.close()
 sqlite3.connect=native_connect;R.save(out/'scenario.json',{'status':'PASS','id':'resource-category','rows':10000,'nonexistent':1000,'registry':50000,'measurements':measure,'xlsxBytes':len(blob),'xlsxRows':len(rows)-1,'historicalCoverageOriginalMethod':h._testMethodName,'primaryRowsPreserved':True});f.cleanup()
def preview_backend(out,*,rows=10000,registry_rows=50000,port=8787,stdin_stop=False):
 before=R.source();R.save(out/'SOURCE-PRE.json',before)
 J.bind(out,'preview-backend');f=install()
 with f.server.db()as con:
  for i in range(registry_rows):con.execute("INSERT INTO nazk_registry(source_id,full_name,sentence_date,raw_json)VALUES(?,?,'2025-01-01','{}')",('r-'+str(i),'Стороння особа '+str(i)))
 sys.argv=[str(H/'adapters/preview_backend.py'),'--rows',str(rows),'--port',str(port)]+(['--stdin-stop']if stdin_stop else[])
 runpy.run_path(str(H/'adapters/preview_backend.py'),run_name='__main__')
 # preview_backend.py owns startup, TERM/stdin shutdown and fixture cleanup.
 from validation.v330_gate_artifacts_v3 import persist
 after=R.source();assert before==after;R.save(out/'SOURCE-POST.json',after);R.save(out/'BINDING.json',{'phase':'resource-preview-backend','source':before,'owner':R.load('/work/OWNER.json'),'executionSHA256':R.sha(H/'execution-manifest.json')});R.save(out/'phase-outcomes.json',R.report(['resource-preview-backend']));j={'name':'r2-resource-preview-backend','kind':'unittest','expected':['resource-preview-backend'],'relativeResult':'phase-outcomes.json','status':'PASS','exitCode':0};R.save(out/'PLAN.json',{'phase':'resource-preview-backend','strictLinux':True,'jobs':[{k:v for k,v in j.items()if k not in ('status','exitCode')}]});(out/'r2-resource-preview-backend.log').write_text('Native preview backend stopped via TERM; stdout/actual kernel profile retained.\n');persist(out,{'status':'PASS','sourceUnchanged':True,'jobs':[j]});raise SystemExit(R.hold(0))
def resource_browser(out,*,rows=10000,port=8787):
 J.bind(out,'resource-browser')
 sys.argv=[str(H/'adapters/preview_client.py'),'--url','http://127.0.0.1:'+str(port),'--rows',str(rows),'--backend-limit-bytes','2147483648','--backend-cpus','1','--output',str(out/'first-preview')]
 try:runpy.run_path(str(H/'adapters/preview_client.py'),run_name='__main__')
 except SystemExit as e:assert e.code in(0,None)
 d=R.load(out/'first-preview/result.json');assert d['status']=='PASS'and d['rows']==10000 and not d['pageErrors']and not d['metricErrors'];R.save(out/'scenario.json',{'status':'PASS','id':'resource-browser','native':d})
def main():
 mode=sys.argv[1];out=Path(sys.argv[2]).resolve();assert out.is_relative_to('/evidence/gate');out.mkdir(parents=True,exist_ok=True)
 if mode not in ('interrupt-worker','interrupt-readback'):R.prepare_home()
 if mode=='interrupt-worker':interrupt_worker(out)
 elif mode=='interrupt-readback':interrupt_readback(out)
 elif mode in ('resource-flow','resource-category'):
  from validation.v330_gate_artifacts_v3 import persist
  before=R.source();R.save(out/'SOURCE-PRE.json',before);code=1
  try:
   from adapters.resource_diagnostic import main as diagnostic_flow
   (diagnostic_flow if mode=='resource-flow'else category)(out);after=R.source();assert before==after;R.save(out/'SOURCE-POST.json',after);R.save(out/'BINDING.json',{'phase':mode,'source':before,'owner':R.load('/work/OWNER.json'),'executionSHA256':R.sha(H/'execution-manifest.json')});R.save(out/'phase-outcomes.json',R.report([mode]));j={'name':'r2-'+mode,'kind':'unittest','expected':[mode],'relativeResult':'phase-outcomes.json','status':'PASS','exitCode':0};R.save(out/'PLAN.json',{'phase':mode,'strictLinux':True,'jobs':[{k:v for k,v in j.items()if k not in ('status','exitCode')}]});(out/(j['name']+'.log')).write_text('Native actual result, durable ledger, HTTP readback and metrics retained.\n');persist(out,{'status':'PASS','sourceUnchanged':True,'jobs':[j]});code=0
  except BaseException:R.save(out/'FAILURE.json',{'status':'FAIL','traceback':traceback.format_exc()});persist(out,{'status':'FAIL','sourceUnchanged':False,'jobs':[]});traceback.print_exc()
  raise SystemExit(R.hold(code))
 elif mode=='resource-browser':resource_browser(out)
 elif mode=='preview-backend':preview_backend(out)
 else:raise ValueError('Unapproved scenario')
if __name__=='__main__':main()
