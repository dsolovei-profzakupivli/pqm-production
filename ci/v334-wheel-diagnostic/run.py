"""One original Linux light wheel trajectory; passive diagnostic observations only."""
from pathlib import Path
import ast,copy,hashlib,json,os,shutil,signal,sys,tempfile,threading,time,traceback,urllib.parse
sys.path[:0]=['/execution','/execution/adapters','/candidate','/candidate/validation']
import r2_runtime as R
import v334_reg0814 as M
from v334_reg08_common import kernel
from adapters import v334_home as HOME
OUT=Path('/evidence/gate');OUT.mkdir(mode=0o700)
assert sys.platform.startswith('linux')and os.getuid()==os.getgid()==10001
SPEC=json.loads(Path('/diagnostic/diagnostic.json').read_bytes());SOURCE=R.source();OWNER=R.load('/work/OWNER.json')
assert SOURCE['productTree']==SPEC['source']['productTree'] and OWNER['source']==SPEC['source']
class ScopedStop(Exception):pass
result={'scope':'LINUX_ADDRESSED_DIAGNOSTIC_NOT_RELEASE_GATE','owner':OWNER,'source':SOURCE,'originalAssertion':'NOT_RUN','originalCause':'UNKNOWN'}
errors=[];network=[];timing=[];fixture=browser=pw=ctx=page=None;temp_root=None;stop=threading.Event();samples=[];sampling_errors=[]
def save(n,d):R.save(OUT/n,d)
def roles(observer,fixture,parent):
 for row in(observer,fixture):
  assert type(row['pid'])is int and row['pid']>0 and row['uid']==row['gid']==['10001']*4 and row['exe']=='/usr/local/bin/python3.12','DIAG_KERNEL_ROLE'
 assert fixture['ppid']==observer['pid']==parent and observer['pid']!=fixture['pid'],'DIAG_KERNEL_PARENT_CHILD'
 assert '/execution/v334_reg08_fixture.py'in fixture['cmdline']and'/diagnostic/run.py'in observer['cmdline'],'DIAG_EXACT_ROLE_COMMAND'
 assert observer['source']==fixture['source']==SPEC['source'],'DIAG_ROLE_SOURCE'
 return True
M.verify_roles=roles # Exact diagnostic caller role, never impersonate stock controller.
def sample():
 try:
  with(OUT/'KERNEL-PROCESSES.jsonl').open('x')as f:
   while not stop.wait(.02):
    rows=[kernel(os.getpid())]+HOME.descendants()
    f.write(json.dumps({'time':time.time(),'processes':rows})+'\n');f.flush();samples.extend(rows)
 except BaseException as e:sampling_errors.append(repr(e))
class Mouse:
 def __init__(self,real):self.real=real
 def __getattr__(self,n):return getattr(self.real,n)
 def move(self,x,y,**kw):timing.append({'kind':'move','x':x,'y':y,'host':time.monotonic()});return self.real.move(x,y,**kw)
 def wheel(self,x,y):
  result['wheelHostStart']=time.monotonic();timing.append({'kind':'wheel-start','host':result['wheelHostStart']})
  v=self.real.wheel(x,y);timing.append({'kind':'wheel-return','host':time.monotonic()});return v
class Page:
 def __init__(self,p):self.p=p;self.mouse=Mouse(p.mouse)
 def __getattr__(self,n):return getattr(self.p,n)
 def wait_for_function(self,expression,*a,**kw):
  exact="document.querySelector('dialog.reg08-dialog .reg08-scroll').scrollTop>0"
  if expression==exact:
   expression="()=>{const value=("+exact+");window.__pqmWheelAddressedDiagnostic.waitSamples.push({time:performance.now(),value,body:document.querySelector('dialog.reg08-dialog .reg08-scroll').scrollTop});return value;}"
  value=self.p.wait_for_function(expression,*a,**kw)
  if 'waitSamples.push'in expression:timing.append({'kind':'original-wheel-wait-return','host':time.monotonic()})
  return value
def capture(v,error):
 b,a=v['before'],v['after'];result['originalAssertion']='FAIL'if error else'PASS'
 result['checkpoint']={'before':b,'after':a,'center':v['center'],'theme':v['theme'],'prefix':v['outcomes'],
  'conjuncts':{'bodyIncreased':a['body']>b['body'],'outerZero':a['outer']==0,'backgroundUnchanged':a['background']==b['background']},
  'originalException':str(error)if error else None,'originalTraceback':traceback.format_exc()if error else None,'host':time.monotonic()}
 save('CHECKPOINT.json',result['checkpoint'])
def transformed(path):
 raw=path.read_bytes();assert hashlib.sha256(raw).hexdigest()==SPEC['originalTestSHA256'];tree=ast.parse(raw);before=copy.deepcopy(tree)
 def checks(t):return sorted(ast.dump(n,include_attributes=False)for n in ast.walk(t)if isinstance(n,ast.Call)and isinstance(n.func,ast.Name)and n.func.id=='check')
 class Observe(ast.NodeTransformer):
  def visit_Assign(self,n):
   n=self.generic_visit(n)
   if len(n.targets)==1 and isinstance(n.targets[0],ast.Name)and n.targets[0].id in('before','after'):
    label=n.targets[0].id;expr=n.value.args[0];assert isinstance(expr,ast.Constant)
    expr.value="n=>{const original=("+expr.value+")(n);window.__pqmWheelAddressedDiagnostic.snapshot('original-"+label+"',original);return original;}"
   return n
  def visit_Expr(self,n):
   if isinstance(n.value,ast.Call)and isinstance(n.value.func,ast.Name)and n.value.func.id=='check'and isinstance(n.value.args[0],ast.BinOp)and isinstance(n.value.args[0].left,ast.Constant)and n.value.args[0].left.value=='actual wheel central-only ':
    x=ast.parse("try:\n pass\nexcept BaseException as e:\n capture(locals(),e)\n raise\nelse:\n capture(locals(),None)\n raise ScopedStop()").body[0];x.body=[n];return ast.copy_location(x,n)
   return self.generic_visit(n)
 tree=Observe().visit(tree);ast.fix_missing_locations(tree);assert checks(tree)==checks(before),'ORIGINAL_ASSERTIONS_CHANGED'
 ns={'__name__':'original_addressed_wheel','__file__':str(path),'capture':capture,'ScopedStop':ScopedStop};exec(compile(tree,str(path),'exec'),ns)
 save('TRAJECTORY.json',{'originalSHA256':hashlib.sha256(raw).hexdigest(),'allCheckCallsUnchanged':True,'stop':'after original light wheel assertion','readOnlyObservationMayAffectScheduling':True})
 return ns['run']
old_env=dict(os.environ);sample_thread=None
try:
 assert Path('/evidence/CONTEXT.json').is_file()and R.load('/evidence/CONTEXT.json')=={'owner':OWNER,'phase':'reg0814','role':'backend','case':{'id':'reg0814'}}
 temp_root=Path(tempfile.mkdtemp(prefix='pqm-v330-home-',dir='/tmp'));home=temp_root/'home';home.mkdir(mode=0o700)
 for p in(home/'.config',home/'.cache',home/'.local',home/'.local/share'):p.mkdir(mode=0o700)
 private=HOME.browser_environment(old_env,home);os.environ.clear();os.environ.update(private)
 assert sorted(k for k in set(old_env)|set(private)if old_env.get(k)!=private.get(k))==['HOME','TEMP','TMP','TMPDIR']
 save('HOME.json',{'owner':OWNER,'home':HOME.state(home),'tmp':HOME.state(home/'tmp'),'writeProofs':[HOME.write_probe(p,temp_root)for p in(temp_root,home,home/'.config',home/'.cache',home/'.local/share',home/'tmp')],'defaultHomeUnchanged':True,'environment':{k:os.environ.get(k)for k in HOME.KEYS}})
 sample_thread=threading.Thread(target=sample,daemon=True);sample_thread.start()
 fixture=M.Fixture('production','browser59',OUT/'production-browser59')
 from playwright.sync_api import sync_playwright
 with M.browser_deadline():
  pw=sync_playwright().start();browser=pw.chromium.launch(executable_path='/usr/bin/chromium',headless=True,args=SPEC['chromiumArguments'])
  ctx=browser.new_context(viewport=SPEC['viewport'],locale='uk-UA');ctx.route('**/*',lambda r:r.continue_()if urllib.parse.urlsplit(r.request.url).hostname in('127.0.0.1','localhost','::1')else r.abort())
  ctx.add_init_script(path='/diagnostic/observer.js');ctx.tracing.start(screenshots=True,snapshots=True,sources=True)
  response=ctx.request.post(fixture.ready['url']+'/api/login',data={'username':'v330.admin','password':'LocalV330FixtureOnly!'});assert response.status==200
  cookie=response.headers['set-cookie'].split(';')[0];name,value=cookie.split('=',1);ctx.add_cookies([{'name':name,'value':value,'url':fixture.ready['url']}])
  page=ctx.new_page();page.set_default_timeout(15000);page.on('pageerror',lambda e:errors.append(str(e)))
  page.on('request',lambda r:network.append({'kind':'request','url':r.url,'method':r.method,'time':time.monotonic()}))
  page.on('requestfinished',lambda r:network.append({'kind':'finished','url':r.url,'time':time.monotonic()}))
  page.goto(fixture.ready['url'],wait_until='domcontentloaded');page.wait_for_function("document.documentElement.dataset.pqmBoot==='ready'",timeout=45000)
  cdp=browser.new_browser_cdp_session();save('BROWSER-IDENTITY.json',{'owner':OWNER,'version':cdp.send('Browser.getVersion'),'processes':cdp.send('SystemInfo.getProcessInfo'),'kernelObserver':kernel(os.getpid()),'UID':os.getuid(),'profile':SPEC['browserProfile'],'viewport':SPEC['viewport'],'locale':'uk-UA','mountinfo':Path('/proc/self/mountinfo').read_text(),'source':SOURCE})
  try:transformed(R.C/'validation/reg0814_browser.py')(Page(page),fixture.ready['url'],OUT)
  except ScopedStop:result['trajectoryExit']='SCOPED_STOP_AFTER_ORIGINAL_PASS'
  except AssertionError as e:result['trajectoryExit']='ORIGINAL_ASSERTION_FAIL';result['originalFailure']=traceback.format_exc()
  if 'checkpoint'in result:
   remaining=max(0,result['wheelHostStart']+15-time.monotonic())
   try:
    if remaining>0:page.wait_for_function("window.__pqmWheelAddressedDiagnostic.operation?.scrollEnds.some(x=>x.isTrusted && (x.target.classes||'').split(' ').includes('reg08-scroll'))",timeout=remaining*1000)
    completed=page.evaluate("window.__pqmWheelAddressedDiagnostic.operation?.scrollEnds.some(x=>x.isTrusted && (x.target.classes||'').split(' ').includes('reg08-scroll'))")
    result['completionSignal']='NATIVE_SCROLLEND_AFTER_CURRENT_WHEEL'if completed else'NO_CONFIRMED_COMPLETION_SIGNAL'
   except BaseException as e:result['completionSignal']='NO_CONFIRMED_COMPLETION_SIGNAL';result['completionError']=str(e)
   page.evaluate('()=>new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)))')
   observations=page.evaluate('window.__pqmWheelAddressedDiagnostic.finish()');save('DOM-OBSERVATIONS.json',observations)
   page.screenshot(path=str(OUT/'AFTER-OPERATION.png'))
   if observations['operation']['scrollEnds']:
    end=observations['operation']['scrollEnds'][-1]['performanceMS'];after=next(x for x in observations['snapshots']if x['label']=='original-after');final=observations['snapshots'][-1]
    b=result['checkpoint']['before'];late=final['state'];latepass=late['body']['scrollTop']>b['body']and late['outer']['scrollTop']==0 and late['window']['scrollY']==b['background']
    result['causality']={'waitAlreadyTrueBeforeWheel':b['body']>0,'originalAfterBeforeScrollend':after['performanceMS']<end,'settledConjuncts':{'bodyIncreased':late['body']['scrollTop']>b['body'],'outerZero':late['outer']['scrollTop']==0,'backgroundUnchanged':late['window']['scrollY']==b['background']},'prematureCheckpointDemonstratedInThisRun':result['originalAssertion']=='FAIL'and b['body']>0 and after['performanceMS']<end and latepass}
except BaseException:result['harnessError']=traceback.format_exc()
finally:
 cleanup={'errors':[]}
 for label,fn in [('trace',lambda:ctx.tracing.stop(path=str(OUT/'trace.zip'))if ctx else None),('context',lambda:ctx.close()if ctx else None),('browser',lambda:browser.close()if browser else None),('playwright',lambda:pw.stop()if pw else None)]:
  try:fn()
  except BaseException as e:cleanup['errors'].append(label+':'+repr(e))
 if fixture:
  try:fixture.rpc('events');fixture.close();cleanup['fixtureClosed']=True
  except BaseException as e:cleanup['errors'].append('fixture:'+repr(e))
 stop.set()
 if sample_thread:sample_thread.join(5)
 try:
  assert not sampling_errors and sample_thread is not None and not sample_thread.is_alive(),'PROCESS_OBSERVER_ERROR'
  own=[r for r in samples if '/diagnostic/run.py'in r.get('cmdline',[])];drivers=[r for r in samples if r.get('exe','').endswith('/playwright/driver/node')];chromium=[r for r in samples if r.get('exe')=='/usr/lib/chromium/chromium'and not any('--type='in a for a in r.get('cmdline',[]))]
  assert own and drivers and chromium,'MISSING_ACTUAL_BROWSER_PROCESS_ROLES'
  assert all(r['uid']==r['gid']==['10001']*4 for r in own+drivers+chromium),'ROLE_UID'
  save('PROCESS-ROLE-SUMMARY.json',{'observer':[r['pid']for r in own],'driver':sorted({r['pid']for r in drivers}),'chromium':sorted({r['pid']for r in chromium}),'samplingErrors':sampling_errors,'raw':'KERNEL-PROCESSES.jsonl'})
  if temp_root:assert temp_root.parent==Path('/tmp')and temp_root.name.startswith('pqm-v330-home-');shutil.rmtree(temp_root)
  cleanup['privateHomeRemoved']=temp_root is not None and not temp_root.exists();os.environ.clear();os.environ.update(old_env)
  cleanup['sourceUnchanged']=R.source()==SOURCE;assert cleanup['sourceUnchanged']
 except BaseException as e:cleanup['errors'].append('roles/home/source:'+repr(e))
 save('NETWORK.json',network);save('PAGE-ERRORS.json',errors);save('HOST-TIMELINE.json',timing);save('CLEANUP.json',cleanup)
 result['pageErrors']=errors;result['cleanup']=cleanup;save('RESULT.json',result)
 code=0 if result['originalAssertion']=='PASS'and not result.get('harnessError')and not errors and not cleanup['errors']else 1
 R.save('/evidence/DIAGNOSTIC-COMPLETE.json',{'owner':OWNER,'source':SOURCE,'exitCode':code,'originalAssertion':result['originalAssertion'],'holdOutsideMeasuredWorkload':True})
raise SystemExit(R.hold(code))
