"""One unchanged resource-flow with bounded execution-only observation installed first."""
from pathlib import Path
import functools,json,os,runpy,sys,traceback
import r2_runtime as R
import resource_v4
from sqlite_observer import Observer,verify

def run(out,callback):
 out=Path(out);assert out.is_absolute()and out==out.resolve()and not out.is_symlink()
 observer=Observer(out/'sqlite-diagnostic');observer.install();primary=None;primary_error=None;primary_tb=None;code=0;result=None
 original=resource_v4.PhaseWriter.phase_changed
 @functools.wraps(original)
 def phase(self,name):
  observer.phase=name;observer.emit('workload_phase',name=name);return original(self,name)
 resource_v4.PhaseWriter.phase_changed=phase
 try:
  result=callback(observer)
 except BaseException as error:
  primary={'type':type(error).__name__,'traceback':traceback.format_exc()}
  primary_error=error;primary_tb=error.__traceback__
  code=error.code if isinstance(error,SystemExit)and type(error.code)is int else 1
  if code==0:primary=None
 finally:
  resource_v4.PhaseWriter.phase_changed=original
  try:summary=observer.close()
  except BaseException as error:summary={'status':'INCOMPLETE','cleanupErrorType':type(error).__name__}
  report={'primaryNativeExit':code,'primaryFailure':primary,'observerStatus':summary.get('status'),'diagnosticOnly':True,'releaseGO':False}
  try:report['eventValidation']=verify(out/'sqlite-diagnostic')
  except BaseException as error:report['eventValidation']={'status':'FAIL','errorType':type(error).__name__,'message':str(error)[:500]}
  if code==0 and(report['observerStatus']!='PASS'or report['eventValidation'].get('status')!='PASS'):code=1
  report['outerExit']=code
  try:R.save(out/'DIAGNOSTIC-RESULT.json',report)
  except BaseException as error:
   if primary is None:raise
   print(json.dumps({'diagnosticResultWriteError':type(error).__name__,'primaryFailurePreserved':True}),file=sys.stderr,flush=True)
 if primary is not None:
  # Propagate the original exception while preserving independent observer status.
  raise primary_error.with_traceback(primary_tb)
 if code:raise SystemExit(code)
 return result

def main(out):
 def workload(observer):
  import r2_scenarios as scenarios
  # The only insertion before the accepted function: observe connections before
  # install() imports its stock fixture; attach passive operation tags afterward.
  original=scenarios.install
  original_path=runpy.run_path
  def install(*args,**kwargs):
   f=original(*args,**kwargs);observer.attach_product(f.server);return f
  scenarios.install=install
  def selected_path(path,*args,**kwargs):
   if Path(path).resolve()==Path(resource_v4.__file__).resolve()and kwargs.get('run_name')=='__main__':return resource_v4.main()
   return original_path(path,*args,**kwargs)
  runpy.run_path=selected_path
  try:return scenarios.resource_flow(out)
  finally:scenarios.install=original;runpy.run_path=original_path
 return run(out,workload)

if __name__=='__main__':main(Path(sys.argv[1]))
