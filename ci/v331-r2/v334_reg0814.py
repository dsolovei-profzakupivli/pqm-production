"""Bounded REG08 Linux dispatcher on R2 driver/owned fixture infrastructure."""
from pathlib import Path
from contextlib import contextmanager,closing
import argparse,json,os,queue,secrets,signal,sqlite3,subprocess,sys,threading,time,traceback,types,urllib.parse
import r2_runtime as R
from wheel_checkpoint import Checkpoints,original_run_values,causal_scope,CausalCheckpointComplete,causal_capture,run_values,verify_prefix
from v334_reg08_common import H,load,sha,module,kernel,verify_roles,verify_cases,channel
def private(base):
 base.mkdir(parents=True,exist_ok=False)
 for n in ('home','tmp','job'):(base/n).mkdir(mode=0o700)
 env=dict(os.environ);env.update(HOME=str(base/'home'),TMP=str(base/'tmp'),TEMP=str(base/'tmp'),TMPDIR=str(base/'tmp'),PQM_V330_JOB_HOME=str(base/'job'),PQM_V330_R2_OWNER_EVIDENCE=str(base/'job'),PYTHONUTF8='1',PYTHONDONTWRITEBYTECODE='1')
 return env
class Fixture:
 def __init__(self,mode,group,out):
  self.mode=mode;self.group=group;self.out=out;self.q=queue.Queue();self.env=private(out);self.nonce=secrets.token_hex(16);self.sequence=0;self.operation='ready';self.receipts=[];self.env['REG08_CHANNEL_NONCE']=self.nonce
  assert out.is_absolute() and out.resolve()==out and not out.is_symlink(),'REG08_OWN_OUTPUT_IDENTITY'
  self.env['ACCEPT_OUTPUT']=str(out)
  self.error=(out/'stderr.log').open('xb');self.log=(out/'stdout.log').open('w',encoding='utf8')
  self.p=subprocess.Popen([sys.executable,'-B','/execution/v334_reg08_fixture.py',mode,group],cwd=R.C,env=self.env,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=self.error,text=True,encoding='utf8')
  def consume():
   for line in self.p.stdout:
    self.log.write(line);self.log.flush()
    if line.startswith('REG08 '):self.q.put(json.loads(line[6:]))
   self.q.put({'EOF':True,'exit':self.p.poll()})
  self.reader=threading.Thread(target=consume,daemon=True);self.reader.start()
  self.ready=self.get(80);assert self.ready['ready']is True and self.ready['PID']==self.p.pid and self.ready['mode']==mode and self.ready['group']==group
  roles={'observer':kernel(os.getpid()),'fixture':kernel(self.p.pid)};verify_roles(roles['observer'],roles['fixture'],os.getpid());R.save(out/'ACTUAL-KERNEL-ROLES.json',roles)
  assert self.ready['kernel']==roles['fixture'] and self.ready['source']==R.source(),'REG08_ACTUAL_READY_BINDING'
 def get(self,timeout=180):
  d=self.q.get(timeout=timeout);assert not d.get('EOF'),('REG08_CHILD_EOF',d)
  channel(d,self.nonce,self.sequence,self.operation,self.p.pid,self.mode,self.group,R.CFG['frozenSource'],os.environ['R2_EXECUTION_SHA'])
  self.receipts.append({'channel':d['_channel'],'payloadSHA256':__import__('hashlib').sha256(json.dumps(d,ensure_ascii=False,sort_keys=True).encode()).hexdigest()});R.save(self.out/'CHANNEL-RECEIPTS.json',self.receipts);return d
 def rpc(self,op):
  self.sequence+=1;self.operation=op;self.p.stdin.write(json.dumps({'op':op,'nonce':self.nonce,'sequence':self.sequence})+'\n');self.p.stdin.flush();return self.get(30 if op=='close'else R.CFG['deadlines']['methodJob'])
 def proxy(self):
  raw=Path(self.ready['DB']);db=raw.resolve(strict=True)
  assert raw==db and not raw.is_symlink() and db.is_relative_to(self.out/'tmp'),'REG08_DB_READY_OWNED_ROOT'
  @contextmanager
  def factory():
   con=sqlite3.connect(db.as_uri()+'?mode=ro',uri=True);con.row_factory=sqlite3.Row
   try:yield con
   finally:con.close()
  # Store factory itself must return a connection (not the contextmanager).
  def connection():
   con=sqlite3.connect(db.as_uri()+'?mode=ro',uri=True);con.row_factory=sqlite3.Row;return con
  sys.path.insert(0,str(R.C));import declension,declension_store
  declension.configure_sqlite_store(declension_store.Store(connection,realm=self.ready['realm']))
  return types.SimpleNamespace(db=factory,declension=declension,decline_name=declension.decline_name)
 def close(self):
  primary=sys.exc_info()[1]
  try:
   if self.p.poll()is None:self.rpc('close')
   code=self.p.wait(timeout=30);self.reader.join(5);self.error.close();self.log.close()
   R.save(self.out/'PROCESS.json',{'argv':self.p.args,'pid':self.p.pid,'exitCode':code,'mode':self.mode,'group':self.group,'source':R.CFG['frozenSource']})
   assert code==0 and load(self.out/'CLEANUP.json')['status']=='PASS','REG08_CHILD_FAILURE'
  except BaseException:
   if self.p.poll()is None:self.p.kill();self.p.wait(timeout=10)
   if primary is None:raise
   R.save(self.out/'SECONDARY-CLEANUP-ERROR.json',{'traceback':traceback.format_exc()})
@contextmanager
def browser_deadline():
 assert sys.platform.startswith('linux')and signal.getitimer(signal.ITIMER_REAL)==(0.0,0.0),'REG08_OWN_BROWSER_TIMER'
 prior=signal.getsignal(signal.SIGALRM)
 def expired(*args):raise TimeoutError('REG08_EXISTING_BROWSER_DEADLINE_'+str(R.CFG['deadlines']['browser']))
 signal.signal(signal.SIGALRM,expired);signal.setitimer(signal.ITIMER_REAL,R.CFG['deadlines']['browser'])
 try:yield
 finally:signal.setitimer(signal.ITIMER_REAL,0);signal.signal(signal.SIGALRM,prior)
def browser_group(fixture,group,out):
 from playwright.sync_api import sync_playwright
 errors=[];wheel_record=None
 with sync_playwright()as pw:
  browser=pw.chromium.launch(executable_path='/usr/bin/chromium',headless=True,args=['--no-proxy-server','--disable-background-networking'])
  try:
   ctx=browser.new_context(viewport={'width':1536,'height':790},locale='uk-UA')
   url=fixture.ready['url'];ctx.route('**/*',lambda r:r.continue_()if urllib.parse.urlsplit(r.request.url).hostname in ('127.0.0.1','localhost','::1')else r.abort())
   response=ctx.request.post(url+'/api/login',data={'username':'v330.admin','password':'LocalV330FixtureOnly!'});assert response.status==200
   # The actual Secure login receipt is explicitly attached only to loopback.
   cookie=response.headers['set-cookie'].split(';')[0];name,value=cookie.split('=',1);ctx.add_cookies([{'name':name,'value':value,'url':url}])
   if group=='browser59':ctx.add_init_script(path=str(H/'reg0814/wheel_observer.js'))
   page=ctx.new_page();page.set_default_timeout(15000);page.on('pageerror',lambda e:errors.append(str(e)))
   page.goto(url,wait_until='domcontentloaded');page.wait_for_function("document.documentElement.dataset.pqmBoot==='ready'",timeout=45000)
   route={'browser59':R.C/'validation/reg0814_browser.py','rule-ui11':H/'reg0814/browser_controls.py','REG14-12':H/'reg0814/reg14_controls.py','compatibility11':H/'reg0814/compatibility_controls.py'}
   control=module('reg08_browser_control',route[group])
   if group=='browser59':
    if causal_scope():return causal_browser(control,page,url,out,fixture,errors,browser)
    with Checkpoints(control,page)as wheel_record:cases=control.run(wheel_record.page,url,out)
   elif group=='compatibility11':
    class Switch(dict):
     def __setitem__(self,k,v):
      assert k=='active' and v is True;fixture.rpc('switch-compat');super().__setitem__(k,v)
    cases=control.run(page,url,out,fixture.proxy(),Switch(active=False))
   else:cases=control.run(page,url,out,fixture.proxy())
   assert not errors,errors
   if group=='browser59':
    observations=page.evaluate('window.__pqmWheelAddressedDiagnostic.finish()')
    R.save(out/'WHEEL-PASSIVE-OBSERVATIONS.json',{'scope':'PASSIVE_OBSERVATIONS_NOT_ADDITIONAL_TEST_OUTCOMES','owner':R.load('/work/OWNER.json'),'source':R.source(),'observerPID':os.getpid(),'fixturePID':fixture.p.pid,'mode':fixture.mode,'group':group,'observerScriptSHA256':sha(H/'reg0814/wheel_observer.js'),'observations':observations})
    R.save(out/'WHEEL-CHECKPOINTS.json',{'owner':R.load('/work/OWNER.json'),'source':R.source(),'mode':fixture.mode,'group':group,'observerPID':os.getpid(),'fixturePID':fixture.p.pid,'collectorSHA256':sha(H/'wheel_checkpoint.py'),'originalSHA256':'d53041b3a0f379f2e79e2d4a59fae6b05434f6e4121126dace1e5bfd525d1ecc','packet':wheel_record.packet(observations)})
   R.save(out/'BROWSER.json',{'version':browser.version,'pageErrors':errors,'observerPID':os.getpid(),'fixturePID':fixture.p.pid,'mode':fixture.mode,'group':group,'source':R.CFG['frozenSource']})
   return cases
  except BaseException:
   partial=[];tb=sys.exc_info()[2]
   while tb:
    if 'control'in locals()and tb.tb_frame.f_code.co_filename==str(control.__file__):
     values=tb.tb_frame.f_locals
     for name in ('outcomes','checks','cases'):
      if isinstance(values.get(name),list):partial=values[name]
    tb=tb.tb_next
   R.save(out/'BROWSER-PRIMARY-FAILURE.json',{'traceback':traceback.format_exc(),'actualPartialAssertions':partial,'pageErrors':errors,'observerPID':os.getpid(),'fixturePID':fixture.p.pid,'mode':fixture.mode,'group':group})
   if group=='browser59':
    values=original_run_values(sys.exc_info()[2],control.run)if 'control'in locals()else{}
    R.save(out/'WHEEL-ORIGINAL-FAILURE-OPERANDS.json',{'owner':R.load('/work/OWNER.json'),'source':R.source(),'originalFailureUnchanged':True,'values':values,'observerPID':os.getpid(),'fixturePID':fixture.p.pid})
    try:
     observations=page.evaluate('window.__pqmWheelAddressedDiagnostic.finish()')
     R.save(out/'WHEEL-PASSIVE-OBSERVATIONS.json',{'scope':'PASSIVE_OBSERVATIONS_NOT_ADDITIONAL_TEST_OUTCOMES','owner':R.load('/work/OWNER.json'),'source':R.source(),'observerPID':os.getpid(),'fixturePID':fixture.p.pid,'mode':fixture.mode,'group':group,'observerScriptSHA256':sha(H/'reg0814/wheel_observer.js'),'observations':observations})
     if wheel_record is not None:
      R.save(out/'WHEEL-CHECKPOINTS.json',{'owner':R.load('/work/OWNER.json'),'source':R.source(),'mode':fixture.mode,'group':group,'observerPID':os.getpid(),'fixturePID':fixture.p.pid,'collectorSHA256':sha(H/'wheel_checkpoint.py'),'originalSHA256':'d53041b3a0f379f2e79e2d4a59fae6b05434f6e4121126dace1e5bfd525d1ecc','packet':wheel_record.packet(observations)})
    except BaseException:R.save(out/'WHEEL-OBSERVATION-COLLECTION-ERROR.json',{'secondaryTraceback':traceback.format_exc(),'originalFailurePreserved':True})

   try:page.screenshot(path=str(out/'PRIMARY-FAILURE.png'))
   except BaseException:pass
   raise
  finally:browser.close()
def native(out):
 from v334_reg08_native import run
 return run(out)
def causal_browser(control,page,url,out,fixture,errors,browser):
 """Unchanged frozen run; scope stop only after its first original wheel check."""
 record=Checkpoints(control,page)
 def stop(r):
  assert r['checkpoint']=='actual wheel central-only light'
  raise CausalCheckpointComplete('ORIGINAL_LIGHT_CHECKPOINT_COMPLETED')
 record.after_checkpoint=stop
 try:
  with record:control.run(record.page,url,out)
 except BaseException as original:
  if not isinstance(original,CausalCheckpointComplete)and not(isinstance(original,AssertionError)and str(original)=='actual wheel central-only light'):raise
  cases=run_values(sys.exc_info()[2],control.run)
  if isinstance(original,AssertionError):
   R.save(out/'BROWSER-PRIMARY-FAILURE.json',{'traceback':traceback.format_exc(),'actualPartialAssertions':cases,'pageErrors':errors,'observerPID':os.getpid(),'fixturePID':fixture.p.pid,'mode':fixture.mode,'group':'browser59'})
   R.save(out/'WHEEL-ORIGINAL-FAILURE-OPERANDS.json',{'owner':R.load('/work/OWNER.json'),'source':R.source(),'originalFailureUnchanged':True,'values':original_run_values(sys.exc_info()[2],control.run),'observerPID':os.getpid(),'fixturePID':fixture.p.pid})
  R.save(out/'BROWSER.json',{'version':browser.version,'pageErrors':errors,'observerPID':os.getpid(),'fixturePID':fixture.p.pid,'mode':fixture.mode,'group':'browser59','source':R.CFG['frozenSource']})
  try:
   capture=causal_capture(record,page,cases,original)
   R.save(out/'CAUSAL-CAPTURE.json',{'owner':R.load('/work/OWNER.json'),'source':R.source(),'observerPID':os.getpid(),'fixturePID':fixture.p.pid,'collectorSHA256':sha(H/'wheel_checkpoint.py'),'capture':capture})
   page.screenshot(path=str(out/'AFTER-ORIGINAL-CHECKPOINT.png'))
  except BaseException:
   R.save(out/'CAUSAL-COLLECTION-ERROR.json',{'traceback':traceback.format_exc(),'originalOutcome':record.records[0]['originalOutcome']if record.records else'NOT_REACHED','originalFailurePreserved':True})
   if isinstance(original,AssertionError):raise original
   raise
  if isinstance(original,AssertionError):raise
  assert not errors,errors
  return cases
 raise AssertionError('CAUSAL_SCOPED_STOP_NOT_REACHED')

def causal_main(out,before):
 scope=causal_scope();owner=R.load('/work/OWNER.json');groups=[];code=1;primary=None
 try:
  groups.extend(native(out))
  for group in ('http485','http-negative18'):
   folder=out/('production-'+group);f=Fixture('production',group,folder)
   try:
    d=f.rpc('http');cases=d['cases'];events=d['events'];receipt=verify_cases(group,'production',cases,events)
    R.save(folder/'RESULT.json',{'status':'PASS','cases':cases,'receipt':receipt,'source':before,'owner':owner,'executionSHA256':sha(H/'execution-manifest.json'),'eventsSHA256':__import__('hashlib').sha256(json.dumps(events,ensure_ascii=False).encode()).hexdigest()})
    groups.append({'group':group,'mode':'production','path':folder.relative_to(out).as_posix()+'/RESULT.json','sha256':sha(folder/'RESULT.json'),'actualCount':len(cases)})
   finally:f.close()
  verify_prefix(out,groups,owner,before,sha(H/'execution-manifest.json'),os.getpid())
  folder=out/'production-browser59';f=Fixture('production','browser59',folder)
  try:
   try:
    with browser_deadline():browser_group(f,'browser59',folder)
   finally:
    # Always collect the original fixture transcript after the checkpoint, also
    # when original check() raised. This cannot alter its earlier raw operands.
    f.rpc('events')
  finally:f.close()
  code=0
 except BaseException:
  primary=traceback.format_exc();R.save(out/'FAILURE.json',{'status':'FAIL','traceback':primary,'completedGroups':groups});traceback.print_exc()
 finally:
  R.save(out/'SOURCE-POST.json',R.source())
  capturePath=out/'production-browser59/CAUSAL-CAPTURE.json'
  outcome=load(capturePath)['capture']['packet']['checkpoints'][0]['originalOutcome']if capturePath.is_file()else'NOT_REACHED'
  expected=0 if outcome=='PASS'else 1
  harnessError=outcome not in('PASS','FAIL')or code!=expected or len(groups)!=5
  if outcome=='FAIL'and primary is None:harnessError=True
  R.save(out/'CAUSAL-RESULT.json',{'version':scope['version'],'diagnosticOnly':True,'fullGatePASS':False,'owner':owner,'source':before,'executionSHA256':sha(H/'execution-manifest.json'),'scopeSHA256':sha(H/'wheel-causal-scope.json'),'controllerPID':os.getpid(),'prefixGroups':groups,'originalOutcome':outcome,'originalLeafAttempts':575 if outcome in('PASS','FAIL')else None,'harnessError':harnessError})
  R.save(out/'EXIT.json',{'exitCode':code,'completedGroups':len(groups),'expectedGroups':5,'diagnosticOnly':True})
 return code

def main():
 a=argparse.ArgumentParser();a.add_argument('--output',required=True);args=a.parse_args();out=Path(args.output)
 assert sys.platform.startswith('linux') and os.getuid()==os.getgid()==10001,'REG08_ACTUAL_LINUX_UID'
 out.mkdir(parents=True,exist_ok=False);R.prepare_home();before=R.source();R.save(out/'SOURCE-PRE.json',before);code=1;groups=[]
 if causal_scope():return causal_main(out,before)
 try:
  groups.extend(native(out))
  for mode in ('production','sandbox'):
   for group in ('http485','http-negative18','browser59','rule-ui11','REG14-12','compatibility11','document-consumer-synthetic'):
    folder=out/(mode+'-'+group);f=Fixture(mode,group,folder)
    try:
     if group.startswith('http'):d=f.rpc('http');cases=d['cases'];events=d['events']
     elif group=='document-consumer-synthetic':d=f.rpc('documents');R.save(folder/'RAW-DOCUMENT-RESULT.json',d);cases=d['cases'];events=f.rpc('events')['events']
     else:
      with browser_deadline():cases=browser_group(f,group,folder)
      events=f.rpc('events')['events']
     if group=='document-consumer-synthetic':
      from v334_documents import verify
      receipt=verify(folder,d,events,mode)
     else:receipt=verify_cases(group,mode,cases,events)
     R.save(folder/'RESULT.json',{'status':'PASS','cases':cases,'receipt':receipt,'source':before,'owner':R.load('/work/OWNER.json'),'executionSHA256':sha(H/'execution-manifest.json'),'eventsSHA256':__import__('hashlib').sha256(json.dumps(events,ensure_ascii=False).encode()).hexdigest()})
     groups.append({'group':group,'mode':mode,'path':folder.relative_to(out).as_posix()+'/RESULT.json','sha256':sha(folder/'RESULT.json'),'actualCount':len(cases)})
    finally:f.close()
  assert R.source()==before
  R.save(out/'REG08-INDEX.json',{'status':'PASS','groups':groups,'source':before,'owner':R.load('/work/OWNER.json'),'executionSHA256':sha(H/'execution-manifest.json'),'priorLocalPASSImported':False})
  R.save(out/'SOURCE-POST.json',R.source());R.save(out/'BINDING.json',{'phase':'reg0814','source':before,'executionSHA256':sha(H/'execution-manifest.json'),'owner':R.load('/work/OWNER.json')});code=0
  ids=[r['mode']+'.'+r['group']for r in groups]
  R.save(out/'phase-outcomes.json',R.report(ids));job={'name':'r2-reg0814','kind':'unittest','expected':ids,'relativeResult':'phase-outcomes.json','status':'PASS','exitCode':0}
  R.save(out/'PLAN.json',{'strictLinux':True,'phase':'reg0814','jobs':[{k:v for k,v in job.items()if k not in('status','exitCode')}]})
  (out/'r2-reg0814.log').write_text('Actual native and HTTP/browser child logs are retained per exact group.\n')
  from validation.v330_gate_artifacts_v3 import persist
  persist(out,{'status':'PASS','sourceUnchanged':True,'jobs':[job]})
 except BaseException:code=1;R.save(out/'FAILURE.json',{'status':'FAIL','traceback':traceback.format_exc(),'completedGroups':groups});traceback.print_exc()
 finally:R.save(out/'EXIT.json',{'exitCode':code,'completedGroups':len(groups),'expectedGroups':17})
 return R.hold(code)if os.getpid()==1 else code
if __name__=='__main__':raise SystemExit(main())
