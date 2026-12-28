"""One Sandbox background job; exact predecessor and own fixture, no UI suite."""
from pathlib import Path
import hashlib,http.client,importlib.metadata,json,os,sys,time,traceback,urllib.request,urllib.error,urllib.parse
from v333_observe import Observation
HERE=Path(__file__).resolve().parent;E=Path('/execution');CFG=json.loads((E/'v333-background.json').read_bytes());OUT=Path('/evidence/gate/diagnostic')
sys.path[:0]=[str(E),str(E/'adapters'),'/candidate','/candidate/validation'];sys.dont_write_bytecode=True
import r2_runtime as R,r2_job_context as J
def save(n,d):R.save(OUT/n,d)
def row(S):
 with S.db()as con:return dict(con.execute('SELECT * FROM application_fields WHERE submission_id=?',(CFG['submissionID'],)).fetchone())
def main():
 assert os.name=='posix'and os.getuid()==os.getgid()==10001
 assert OUT==OUT.resolve(strict=True)and not OUT.is_symlink()and OUT.stat().st_uid==10001
 assert not any(k in os.environ for k in('GH_TOKEN','GITHUB_TOKEN','AWS_ACCESS_KEY_ID','GOOGLE_APPLICATION_CREDENTIALS'))
 source=R.source();J.transport_bindings();owner,_=J.root_owner()
 assert owner['source']==CFG['frozenSource']and R.sha(E/'execution-manifest.json')==os.environ['R2_EXECUTION_SHA']
 f=None;S=None;writers=None;service=None;thread=None;obs=None;primary=None;cleanup=[];terminal=None
 save('ENTRY.json',{'scope':'NATIVE_DIAGNOSTIC_ONLY','owner':owner,'source':source,'mode':'sandbox','UID':os.getuid(),'pid':os.getpid(),'profile':CFG['profile'],'noReleaseAcceptance':True})
 save('READY-TO-OBSERVE.json',{'owner':owner,'pid':os.getpid(),'beforeFixtureAndJob':True})
 end=time.monotonic()+120
 while not Path('/evidence/HOST-VERIFIED.json').is_file():
  assert time.monotonic()<end,'EXISTING_NATIVE_PREFLIGHT_DEADLINE120';time.sleep(.05)
 assert R.load('/evidence/HOST-VERIFIED.json')['owner']==owner
 try:
  f=R.fixture('sandbox');S=f.server;f.install_transport();assert S.SANDBOX_MODE and S.SAFE_MODE
  scenario=R.load(E/'v333-background-scenario.json');assert scenario['submissionID']==CFG['submissionID']and scenario['pdfSHA256']==CFG['pdfSHA256']
  with S.db()as con:
   f.seed(con,scenario['supplierCode'],commit=False,full_name=scenario['supplierName'])
   fields=scenario['applicationFields'];assert fields['submission_id']==CFG['submissionID']
   allowed={r[1]for r in con.execute('PRAGMA table_info(application_fields)')};assert set(fields)<=allowed
   con.execute('INSERT INTO application_fields('+','.join(fields)+') VALUES('+','.join('?'for _ in fields)+')',list(fields.values()))
  from rc1_writers import Writers
  writers=Writers(f,OUT);writers.pending_ids={'background':CFG['submissionID']};writers.document_transport(pdf=True)
  paths={n:getattr(S,n)for n in('TESSERACT_EXE','PDFTOPPM_EXE','TESSDATA_DIR')}
  modules={n:{'file':str(sys.modules[n].__file__),'sha256':R.sha(sys.modules[n].__file__)}for n in('server','sandbox_runtime','pdf_document_form')}
  assert modules['server']['sha256']==CFG['serverSHA256']
  save('RUNTIME.json',{'SANDBOX_MODE':S.SANDBOX_MODE,'SAFE_MODE':S.SAFE_MODE,'modules':modules,'OCRPaths':{n:str(p.resolve())for n,p in paths.items()},'prerequisites':{'tesseract':paths['TESSERACT_EXE'].is_file(),'pdftoppm':paths['PDFTOPPM_EXE'].is_file(),'ukr':(paths['TESSDATA_DIR']/'ukr.traineddata').is_file()},'pypdfVersion':importlib.metadata.version('pypdf'),'probeSubprocesses':0,'environmentDump':False})
  save('STORED-BEFORE.json',row(S));obs=Observation(OUT);obs.install(S);service,thread,url=f.http_service()
  def http(path,body=None,cookie=''):
   req=urllib.request.Request(url+path,data=json.dumps(body).encode()if body is not None else None,headers={'Cookie':cookie,'Content-Type':'application/json','Origin':url,'Referer':url+'/'})
   start=time.monotonic_ns()
   try:h=urllib.request.urlopen(req,timeout=60)
   except urllib.error.HTTPError as e:h=e
   with h:
    d=json.loads(h.read());headers=dict(h.headers);obs.event('http',method=req.get_method(),path=path,status=h.status,body=d,dispatch_ns=start,response_ns=time.monotonic_ns())
    return h.status,d,headers
  status,_,headers=http('/api/login',{'username':'v330.officer','password':'LocalV330FixtureOnly!'});assert status==200;cookie=headers['Set-Cookie'].split(';')[0]
  selection=json.dumps({'0':['mvs']},separators=(',',':'));startpath='/api/applications/'+CFG['submissionID']+'/verify-documents/start?t='+str(int(time.time()*1000))+'&selection='+urllib.parse.quote(selection)
  status,job,_=http(startpath,cookie=cookie);save('START.json',{'status':status,'body':job,'selection':{'0':['mvs']}});assert status==202 and job['job_id']and job['status']=='running'
  jobid=job['job_id'];deadline=time.monotonic()+600
  while job['status']=='running':
   assert time.monotonic()<deadline,'EXISTING_UI_BACKGROUND_DEADLINE600'
   time.sleep(.75);_,job,_=http('/api/document-check-jobs/'+jobid+'?t='+str(int(time.time()*1000)),cookie=cookie)
  terminal={'jobID':jobid,'body':job,'status':job['status']};save('TERMINAL.json',terminal)
  assert job['status']in('complete','error')and obs.done.wait(10),'WORKER_RETURN_REQUIRED'
  after=row(S);save('STORED-AFTER.json',after)
  stored=json.loads(after['document_check_result_json']);save('BINDING.json',{'requestedJobID':jobid,'terminalStatus':job['status'],'storedJobID':stored.get('document_check_job_id'),'actor':after['updated_by'],'newCompletedResult':job['status']=='complete'and stored.get('document_check_job_id')==jobid and after['updated_by']=='PQM manual document check','HTTP202CountedAsSuccess':False,'priorResultCountedAsSuccess':False})
 except BaseException:
  primary=traceback.format_exc();save('PRIMARY-EXCEPTION.json',{'traceback':primary})
 finally:
  def close(name,fn):
   try:fn()
   except BaseException:cleanup.append({'step':name,'traceback':traceback.format_exc()})
  if service:close('HTTP-shutdown',service.shutdown);close('HTTP-close',service.server_close)
  if thread:close('HTTP-join',lambda:thread.join(10))
  if obs:
   if obs.worker is not None:cleanup.append({'step':'worker','error':'worker still active; evidence retained, never treated as success'})
   else:close('observation-close',obs.close)
  if writers and(not obs or obs.worker is None):close('transport-restore',writers.restore_document_transport);close('writer-close',writers.close)
  if f and(not obs or obs.worker is None):close('fixture-cleanup',f.cleanup)
  removed=f is None or not f.TEMP.exists();stopped=thread is None or not thread.is_alive()
  save('CLEANUP.json',{'ownedFixtureRemoved':removed,'serverStopped':stopped,'errors':cleanup,'primaryPreserved':primary,'scope':'only own fixture'})
  try:post=R.source();save('SOURCE-POST.json',post)
  except BaseException:cleanup.append({'step':'post-source','traceback':traceback.format_exc()})
  files=['RUNTIME.json','ANALYSIS-BEFORE-GUARD.json','FILES-BEFORE-GUARD.json','START.json','TERMINAL.json','STORED-BEFORE.json','STORED-AFTER.json','BINDING.json','OBSERVATION-HEALTH.json','CLEANUP.json','SOURCE-POST.json','observation.jsonl']
  missing=[n for n in files if not(OUT/n).is_file()];healthy=not missing and not primary and not cleanup and removed and stopped and not(obs and obs.errors)
  save('DIAGNOSTIC-RESULT.json',{'evidenceOutcome':'COMPLETE'if healthy else'INCOMPLETE','backgroundOutcome':terminal['status']if terminal else'NOT_COMPLETED','missing':missing,'primaryException':primary,'cleanupErrors':cleanup,'rootCause':'NOT_CLASSIFIED_AUTOMATICALLY','release':'NO_GO','scope':'one Sandbox diagnostic, not RC1/retention/UI56'})
  if not healthy:return 2
  if terminal['status']=='error':return 1
  return 0 if R.load(OUT/'BINDING.json')['newCompletedResult']is True else 2
if __name__=='__main__':raise SystemExit(main())
