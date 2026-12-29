"""One registered current lane; preserve original child failure and cleanup."""
from pathlib import Path
import hashlib,os,runpy,sys,time,traceback
import r2_runtime as R
from r2_job_context import root_owner
def main():
 mode,group=sys.argv[1:3];spec=R.load(R.HERE/'v333-current.json');assert mode in('production','sandbox')and group in spec['groups']
 assert sys.platform.startswith('linux')and os.getuid()==os.getgid()==10001
 out=Path(os.environ['PQM_V330_JOB_HOME']);assert out==out.resolve(strict=True)and out.name==mode+'-'+group and out.parent==Path('/evidence/gate/changed')
 owner,context=root_owner();assert context['phase']=='v333-contracts'and context['role']=='backend'and owner['source']==R.CFG['frozenSource']
 nonce=os.environ['V333_CURRENT_NONCE'];assert len(nonce)==64 and bytes.fromhex(nonce)
 before=R.source();script=R.HERE/'adapters'/spec['groups'][group]['script'];assert script.is_file()and R.sha(script)==spec['groups'][group]['scriptSHA256']
 R.save(out/'CURRENT-ENTRY.json',{'owner':owner,'mode':mode,'group':group,'PID':os.getpid(),'UID':os.getuid(),'nonce':nonce,'source':before,'executionSHA256':R.sha(R.HERE/'execution-manifest.json'),'script':str(script),'scriptSHA256':R.sha(script),'startedMonotonic':time.monotonic(),'browserLifecycle':'PRESTART_BEFORE_CANDIDATE_IMPORTS'if group=='browser'else'NO_BROWSER'})
 code=1;failure=None;oldargv=sys.argv;sys.argv=[str(script),mode,out.name]
 try:
  if group=='browser':
   from adapters.v333_browser_home import private_browser_environment
   from playwright.sync_api import sync_playwright
   with private_browser_environment(out)as env,sync_playwright()as pw:
    browser=pw.chromium.launch(executable_path='/usr/bin/chromium',headless=True,env=env,args=['--no-sandbox','--no-proxy-server','--disable-background-networking'])
    assert 'server'not in sys.modules,'BROWSER_MUST_START_BEFORE_NATIVE_GUARD'
    R.save(out/'BROWSER-PRESTART.json',{'owner':owner,'PID':os.getpid(),'UID':os.getuid(),'nonce':nonce,'beforeCandidateServerImport':True,'browserStartedMonotonic':time.monotonic(),'environment':{k:env[k]for k in('HOME','TMP','TEMP','TMPDIR')}})
    native_failure=None
    try:runpy.run_path(str(script),run_name='__main__',init_globals={'pw':pw,'browser':browser})
    except BaseException as error:
     native_failure=error if not(isinstance(error,SystemExit)and(error.code is None or type(error.code)is int and error.code==0))else None
     raise
    finally:
     try:
      browser.close();cleanup=R.load(out/'FIXTURE-CLEANUP.json');cleanup['browserClosed']=True;R.save(out/'FIXTURE-CLEANUP.json',cleanup)
     except BaseException as cleanup_error:
      R.save(out/'BROWSER-CLEANUP-ERROR.json',{'traceback':traceback.format_exc(),'primaryPreserved':native_failure is not None})
      if native_failure is None:raise
      native_failure.add_note('Browser cleanup also failed: '+repr(cleanup_error))
  else:runpy.run_path(str(script),run_name='__main__')
  code=0
 except SystemExit as e:
  if e.code is None or type(e.code)is int and e.code==0:code=0
  else:code=e.code if type(e.code)is int else 1;failure=traceback.format_exc()
 except BaseException:failure=traceback.format_exc();traceback.print_exc()
 finally:
  sys.argv=oldargv
  try:after=R.source();assert after==before
  except BaseException:code=code or 1;failure=(failure or'')+traceback.format_exc();after=None
  try:
   identity=R.load(R.HERE/'source-identity.json');by={r['path']:r for r in identity['productEntries']+identity['validationEntries']};modules=[]
   for name,m in sorted(sys.modules.items()):
    raw=getattr(m,'__file__',None)
    if raw and Path(raw).is_relative_to(R.C):
     p=Path(raw);n=p.relative_to(R.C).as_posix();assert n in by and R.sha(p)==by[n]['sha256'],'CURRENT_IMPORTED_MODULE_PIN';modules.append({'module':name,'path':str(p),'sha256':R.sha(p)})
   R.save(out/'CURRENT-MODULE-ORIGINS.json',modules)
  except BaseException:code=code or 1;failure=(failure or'')+traceback.format_exc()
  R.save(out/'CURRENT-EXIT.json',{'owner':owner,'PID':os.getpid(),'mode':mode,'group':group,'nonce':nonce,'sourceBefore':before,'sourceAfter':after,'exitCode':code,'primaryFailure':failure,'stoppedMonotonic':time.monotonic()})
 return code
if __name__=='__main__':raise SystemExit(main())
