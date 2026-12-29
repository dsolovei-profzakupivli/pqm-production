"""Additional mandatory V33.3 lanes on the existing driver and private transport."""
from pathlib import Path
import argparse,json,os,re,secrets,subprocess,sys,time,traceback,urllib.request
import r2_runtime as R
from r2_job_context import transport_environment
def native(out,mode,lane):
 target=out/'native'/(mode+'-'+lane);target.mkdir(parents=True)
 env=transport_environment(target,'v333-contracts');env['PQM_R2_TEST_MODE']=mode
 nonce=secrets.token_hex(32);env['REG07_EXTERNAL_BROWSER_NONCE']=nonce
 command=[sys.executable,'-B',str(R.HERE/'adapters/transport_child.py'),str(R.HERE/'adapters/v333_native.py'),mode,lane]
 serviced=False;started=time.monotonic();deadline=started+(600 if lane=='reg07'else 300)
 with(target/'stdout.log').open('xb')as stdout,(target/'stderr.log').open('xb')as stderr:
  child=subprocess.Popen(command,cwd=R.C,env=env,stdout=stdout,stderr=stderr)
  try:
   while child.poll()is None:
    request_file=target/'BROWSER-REQUEST.json'
    if request_file.is_file()and not serviced:
     try:request=R.load(request_file)
     except json.JSONDecodeError:time.sleep(.05);continue
     serviced=True;receipt={'nonce':nonce,'status':'FAIL','observerPID':os.getpid(),'nativePID':child.pid,'owner':R.load('/work/OWNER.json'),'source':R.CFG['frozenSource']}
     try:
      assert request['nonce']==nonce and request['pid']==child.pid and re.fullmatch(r'http://127\.0\.0\.1:[0-9]+',request['url']),'OWN_NATIVE_BROWSER_REQUEST'
      assert request['appSHA256']==R.sha(R.C/'app.js'),'BROWSER_SOURCE_PIN'
      auth=urllib.request.Request(request['url']+'/api/login',data=json.dumps({'username':'v330.admin','password':'LocalV330FixtureOnly!'}).encode(),headers={'Content-Type':'application/json'},method='POST')
      with urllib.request.urlopen(auth,timeout=20)as response:assert response.status==200;cookie=response.headers['Set-Cookie'].split(';')[0]
      if lane=='reg07':from adapters.v333_observer import observe
      else:
       assert lane=='read';from adapters.v333_read_observer import observe
      identity=R.load(R.HERE/'source-identity.json');mapping={r['path']:str(R.C/r['path'])for r in identity['productEntries']+identity['validationEntries']}
      observe(request,mapping,target,cookie);receipt.update(status='PASS',sourceTrees=R.CFG['frozenSource'],appSHA256=request['appSHA256'],credentialsPersisted=False)
     except BaseException:receipt['error']=traceback.format_exc()
     R.save(target/'BROWSER-EXTERNAL-RECEIPT.json',receipt)
    assert time.monotonic()<deadline,'EXISTING_NATIVE_LANE_DEADLINE'
    time.sleep(.05)
  except BaseException:
   if child.poll()is None:child.kill()
   child.wait(timeout=20);raise
  finally:R.save(target/'PROCESS.json',{'argv':command,'pid':child.pid,'exitCode':child.poll(),'startedMonotonic':started,'owner':R.load('/work/OWNER.json'),'source':R.CFG['frozenSource'],'nonceSHA256':__import__('hashlib').sha256(nonce.encode()).hexdigest()})
 assert child.returncode==0,'V333_NATIVE_CHILD_FAILURE'
 assert serviced is(lane in('reg07','read')),'MANDATORY_BROWSER_CHILD_NOT_EXECUTED'
def contracts(out):
 for mode in('production','sandbox'):
  for lane in('reg04to06','reg07','read','original6','compatibility'):native(out,mode,lane)
 folder=out/'t0-cli';folder.mkdir()
 env=os.environ.copy();env['V333_ACTIVATION_OUTPUT']=str(folder)
 R.command([R.HERE/'adapters/v333_activation.py'],out/'launch-t0-cli',120,env=env)
 from v333_current import run as run_current
 run_current(out)
 from v333_verify import verify_contracts
 verify_contracts(out,R.load('/work/OWNER.json'))
 return R.load(R.HERE/'v333-lanes.json')['phaseIDs']
def background(out):
 target=out/'diagnostic';target.mkdir()
 env=transport_environment(target,'v333-background')
 R.command([R.HERE/'adapters/v333_background_child.py'],out/'launch-background',720,env=env)
 from v333_verify import verify_background
 verify_background(out,R.load('/work/OWNER.json'))
 return ['V333.background.actual-current']
def main():
 p=argparse.ArgumentParser();p.add_argument('--phase',choices=['v333-background','v333-contracts'],required=True);p.add_argument('--output',required=True);args=p.parse_args()
 assert sys.platform.startswith('linux')and os.getuid()==os.getgid()==10001
 out=Path(args.output);out.mkdir(parents=True,exist_ok=False);R.prepare_home();before=R.source();R.save(out/'SOURCE-PRE.json',before);jobs=[];code=1
 sys.path[:0]=[str(R.C),str(R.C/'validation')]
 from validation.v330_gate_artifacts_v3 import persist
 try:
  ids=background(out)if args.phase=='v333-background'else contracts(out)
  R.save(out/'phase-outcomes.json',R.report(ids));job={'name':'r2-'+args.phase,'kind':'unittest','expected':ids,'relativeResult':'phase-outcomes.json','status':'PASS','exitCode':0};jobs=[job]
  (out/(job['name']+'.log')).write_text('Actual native/launch/observation/browser receipts retained.\n')
  R.save(out/'PLAN.json',{'strictLinux':True,'phase':args.phase,'jobs':[{k:v for k,v in job.items()if k not in('status','exitCode')}]})
  after=R.source();assert after==before;R.save(out/'SOURCE-POST.json',after);R.save(out/'BINDING.json',{'phase':args.phase,'owner':R.load('/work/OWNER.json'),'source':before,'executionSHA256':R.sha(R.HERE/'execution-manifest.json')})
  persist(out,{'status':'PASS','sourceUnchanged':True,'jobs':jobs});code=0
 except BaseException:
  R.save(out/'FAILURE.json',{'status':'FAIL','traceback':traceback.format_exc()});persist(out,{'status':'FAIL','sourceUnchanged':False,'jobs':jobs});traceback.print_exc()
 return R.hold(code)if os.getpid()==1 else code
if __name__=='__main__':raise SystemExit(main())
