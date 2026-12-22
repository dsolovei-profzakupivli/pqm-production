"""Fresh integration orchestration; guarded Sandbox fixtures stay in their own processes."""
from pathlib import Path
from contextlib import ExitStack
from unittest.mock import patch
import importlib,json,os,subprocess,sys,traceback,unittest
import r2_runtime as R
C=Path('/candidate');H=Path(__file__).resolve().parents[1]
METHOD='test_manual_priority_full_registry_csv_google_and_audit_both_modes'
GUARD_ID='test_v331r2_current.Classification.'+METHOD

def classification_report(path):
 d=R.load(path)
 assert d['status']=='PASS'and d['completedModes']==['sandbox','production']and len(d['cases'])==2,'CLASSIFICATION_MODES_NOT_COMPLETED'
 assert [x['mode']for x in d['cases']]==d['completedModes'],'CLASSIFICATION_CASE_MODES'
 assert all(x['csvWidths']==[8,10]and x['csvAllBytesUnchanged']is True and x['filteredMembershipChanged']is True and x['googleBoundaryCalls']==[]for x in d['cases']),'CLASSIFICATION_ASSERTION_EVIDENCE'
 return d

def execute(out,*,logical_mode='production'):
 out=Path(out)
 assert out.is_absolute()and not out.is_symlink()and out==out.resolve(strict=True)==Path(os.environ['PQM_V330_JOB_HOME']).resolve(strict=True),'CLASSIFICATION_OWN_JOB_OUTPUT'
 assert logical_mode=='production'
 assert 'server'not in sys.modules and 'v331r2_fixture'not in sys.modules,'INTEGRATION_REQUIRES_FRESH_CONTROLLER'
 expected=[GUARD_ID]
 before={p.relative_to(C).as_posix():R.sha(p)for p in C.rglob('*')if p.is_file()}
 # This is the accepted production-policy orchestration process, not a Sandbox
 # workload with a hook removed. The unchanged method starts both policy fixtures.
 os.environ.update(PQM_R2_TEST_MODE='production',PQM_V330_CLASSIFICATION_TRACE=str(out/'classification.json'))
 sys.path[:0]=[str(H/'adapters'),str(C),str(C/'validation')]
 from validation import v330_gate_core as core
 from validation.v330_gate_accounting_v3 import actual
 import test_supplier_classification_http as historical
 harness=historical.SupplierClassificationHttpTests
 native_run,native_popen=subprocess.run,subprocess.Popen
 native_teardown=harness.tearDownClass.__func__
 processes=[];launches=[];errors=[];cleanup_errors=[];result_object=None;primary_exception=None;native_code=1
 def environment(env):
  assert isinstance(env,dict),'CLASSIFICATION_CHILD_ENV_REQUIRED'
  value=dict(env)
  for k in('HOME','PQM_V330_JOB_HOME','PQM_V330_R2_OWNER_EVIDENCE','PQM_V330_R2_RUN_HOME'):
   required=os.environ[k]
   assert k not in value or value[k]==required,'CLASSIFICATION_FOREIGN_CONTEXT:'+k
   value[k]=required
  assert value['TMP']==value['TEMP']and Path(value['TMP']).resolve().is_relative_to(Path(os.environ['TMP']).resolve()),'CLASSIFICATION_PRIVATE_TMP'
  value['TMPDIR']=value['TMP'];return value
 def allowed(args,kw):
  assert isinstance(args,(list,tuple))and len(args)>=9 and Path(args[0]).resolve()==Path(sys.executable).resolve(),'CLASSIFICATION_CHILD_PYTHON'
  assert list(args[1:4])==['-X','utf8','-B']and Path(args[4]).resolve()==C/'validation/v331r2_classification_fixture.py','CLASSIFICATION_CHILD_PROGRAM'
  assert args[5]=='--root'and Path(args[6]).resolve()==C and args[7]=='--data','CLASSIFICATION_CHILD_SOURCE'
  data=Path(args[8]);tmp=Path(os.environ['TMP']).resolve()
  assert data.resolve().is_relative_to(tmp)and data.name.startswith('pqm-supplier-card-')and not data.is_symlink(),'CLASSIFICATION_CHILD_DATA'
  assert list(args[9:])in([],['--bootstrap'])and Path(kw['cwd']).resolve()==C,'CLASSIFICATION_CHILD_ARGUMENTS'
  return data
 def popen(args,*a,**kw):
  data=allowed(args,kw);kw['env']=environment(kw['env']);p=native_popen(args,*a,**kw);processes.append(p)
  launches.append({'pid':p.pid,'controllerPID':os.getpid(),'bootstrap':'--bootstrap'in args,'data':str(data),'source':str(C),'controllerPolicy':'production','fixturePolicy':kw['env'].get('PQM_SANDBOX','0'),'privateEnvironment':{k:kw['env'][k]for k in('HOME','PQM_V330_JOB_HOME','TMP','TEMP','TMPDIR','PQM_V330_R2_OWNER_EVIDENCE')}})
  return p
 def run(args,*a,**kw):
  allowed(args,kw);kw['env']=environment(kw['env']);p=native_run(args,*a,**kw)
  n=len(list(out.glob('bootstrap-*.stdout.log')))
  (out/('bootstrap-'+str(n)+'.stdout.log')).write_bytes(p.stdout or b'');(out/('bootstrap-'+str(n)+'.stderr.log')).write_bytes(p.stderr or b'')
  return p
 def teardown(cls):
  try:
   if getattr(cls,'log',None):cls.log.flush()
   log=cls.data/'server.log'
   if log.is_file():(out/(cls.target+'.server.log')).write_bytes(log.read_bytes())
  except BaseException:cleanup_errors.append({'stage':'preserve-fixture-log','traceback':traceback.format_exc()})
  try:return native_teardown(cls)
  except BaseException:
   cleanup_errors.append({'stage':'native-fixture-teardown','traceback':traceback.format_exc()});raise
 try:
  with ExitStack()as stack:
   stack.enter_context(patch.object(subprocess,'run',run));stack.enter_context(patch.object(subprocess,'Popen',popen))
   stack.enter_context(patch.object(harness,'tearDownClass',classmethod(teardown)))
   module=importlib.import_module('test_v331r2_current')
   result_object=core.run(unittest.defaultTestLoader.loadTestsFromNames(expected),expected,out/'results.json')
   native_code=0 if result_object.wasSuccessful()and not result_object.skipped else 1
 except BaseException:
  primary_exception=traceback.format_exc();native_code=1;traceback.print_exc()
 # Preserve the unittest's original errors before considering its missing report.
 if result_object is not None:
  errors=[{'id':case.id(),'traceback':detail}for case,detail in result_object.errors]
  failures=[{'id':case.id(),'traceback':detail}for case,detail in result_object.failures]
 else:failures=[]
 missing=[];report_error=None
 if not(out/'results.json').is_file():missing.append('results.json')
 if not(out/'classification.json').is_file():missing.append('classification.json')
 elif native_code==0:
  try:classification_report(out/'classification.json')
  except BaseException:report_error=traceback.format_exc();native_code=1
 if missing:native_code=1
 try:
  module=sys.modules.get('v331r2_fixture')
  if module is not None and module.TEMP.exists():module.cleanup()
 except BaseException:cleanup_errors.append({'stage':'native-controller-fixture-cleanup','traceback':traceback.format_exc()})
 # These native Popen objects are the actual fixture children, never mock results.
 for p in processes:
  if p.poll()is None:
   cleanup_errors.append({'stage':'native-fixture-still-running','pid':p.pid})
   try:p.terminate();p.wait(timeout=10)
   except BaseException:cleanup_errors.append({'stage':'emergency-join','pid':p.pid,'traceback':traceback.format_exc()})
 if any(p.poll()!=0 for p in processes):native_code=1
 if cleanup_errors:native_code=1
 for row,p in zip(launches,processes):row['exitCode']=p.poll()
 source_after={p.relative_to(C).as_posix():R.sha(p)for p in C.rglob('*')if p.is_file()}
 if source_after!=before:native_code=1;report_error=(report_error or'')+'SOURCE_CHANGED'
 if native_code==0:
  try:actual(R.load(out/'results.json'),expected,0)
  except BaseException:report_error=traceback.format_exc();native_code=1
 R.save(out/'ISOLATION.json',{'status':'PASS'if native_code==0 else'FAIL','expectedIDs':expected,'controllerPID':os.getpid(),'controllerPolicy':'production','logicalMode':logical_mode,'sourceBinding':before,'sourceUnchanged':before==source_after,'launches':launches,'unittestErrors':errors,'unittestFailures':failures,'primaryException':primary_exception,'missingMandatoryReports':missing,'reportValidationError':report_error,'cleanup':{'status':'FAIL'if cleanup_errors else'PASS','errors':cleanup_errors},'nativeExit':native_code,'actualPlatform':sys.platform})
 return native_code

if __name__=='__main__':
 scope,mode,out=sys.argv[1:4];assert scope=='guard'
 raise SystemExit(execute(out,logical_mode=mode))
