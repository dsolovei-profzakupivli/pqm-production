"""Exact original V33.3 suites on the stock owned Linux fixture."""
from pathlib import Path
from collections import Counter
import hashlib,importlib.util,json,os,sys,unittest
import r2_runtime as R
mode,lane=sys.argv[1:3];out=Path(os.environ['PQM_V330_JOB_HOME'])
assert sys.platform.startswith('linux')and os.getuid()==os.getgid()==10001
f=R.fixture(mode);f.install_transport()
import test_v331r2_current as t
T=t.Current(methodName='runTest');T.setUpClass();S=t.S
mapping={r['path']:str(R.C/r['path'])for r in R.load(R.HERE/'source-identity.json')['productEntries']+R.load(R.HERE/'source-identity.json')['validationEntries']}
with S.db()as c:
 startup_t0=c.execute("SELECT COUNT(*)FROM runtime_feature_settings WHERE feature_key='edr_admission_time_v1'").fetchone()[0]
 assert startup_t0==0,'NO_AUTOMATIC_T0_ON_STARTUP'
 before=[tuple(r)for r in c.execute('SELECT type,name,tbl_name,sql FROM sqlite_master ORDER BY type,name')]
def module(name,path):
 spec=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(spec);sys.modules[name]=m;spec.loader.exec_module(m);return m
base=module('test_admission_time_v333_reg07',R.C/'validation/test_admission_time_v333_reg07.py');base.configure(S,T,f,out,mapping)
if lane=='reg07':
 tests=list(unittest.defaultTestLoader.loadTestsFromTestCase(base.AdmissionTime));want=R.load(R.C/'validation/v333_reg07_current_v1.json')['mandatoryNativePerMode']
elif lane=='read':
 m=module('test_reg07_t0_read_01_v333',R.C/'validation/test_reg07_t0_read_01_v333.py');m.configure(S,T,f,out,mapping,base)
 tests=list(unittest.defaultTestLoader.loadTestsFromTestCase(m.T0Read));want=R.load(R.C/'validation/v333_reg07_t0_read_01_current_v1.json')['mandatoryNativePerMode']
elif lane=='original6':
 m=module('own_controls',R.HERE/'adapters/v333_original_controls.py');tests=[x for x in m.make(base)if x._testMethodName=='test_U01_missing_or_bad_marker_keeps_exact_current_projection'];assert len(tests)==1;want=[tests[0].id()]
elif lane=='reg04to06':
 m=module('test_production_restoration_v333',R.C/'validation/test_production_restoration_v333.py');m.configure(S,out)
 tests=[x for cls in (m.CivilCode,m.Experience,m.Scenario)for x in unittest.defaultTestLoader.loadTestsFromTestCase(cls)];assert len(tests)==17;want=[x.id()for x in tests]
elif lane=='compatibility':
 m=module('test_admission_resolver',R.C/'test_admission_resolver.py');tests=list(unittest.defaultTestLoader.loadTestsFromTestCase(m.AdmissionResolverTests));assert len(tests)==6;want=[x.id()for x in tests]
else:raise AssertionError('EXACT_V333_LANE')
assert Counter(x.id()for x in tests)==Counter(want)and len(want)==len(set(want))
binding={'owner':R.load('/work/OWNER.json'),'source':R.source(),'mode':mode,'lane':lane,'PID':os.getpid(),'startupT0Rows':startup_t0,'database':str(S.DB_PATH),'fixture':str(f.TEMP),'executionSHA256':R.sha(R.HERE/'execution-manifest.json'),'argv':sys.argv,'UID':os.getuid()}
R.save(out/'NATIVE-BINDING.json',binding);rows=[];subs=[]
class Result(unittest.TestResult):
 def persist(self):R.save(out/'NATIVE-OUTCOMES.json',{'expected':want,'outcomes':rows,'subtests':subs,'testsRun':self.testsRun})
 def record(self,test,status,detail=''):
  rows.append({'id':test.id(),'outcome':status,'detail':detail});self.persist();print(test.id(),status,detail[-1500:],flush=True)
 def addSuccess(self,test):super().addSuccess(test);self.record(test,'PASS')
 def addFailure(self,test,error):super().addFailure(test,error);self.record(test,'FAIL',self._exc_info_to_string(error,test))
 def addError(self,test,error):super().addError(test,error);self.record(test,'ERROR',self._exc_info_to_string(error,test))
 def addSkip(self,test,reason):super().addSkip(test,reason);self.record(test,'SKIP',reason)
 def addSubTest(self,test,subtest,error):
  super().addSubTest(test,subtest,error);subs.append({'id':test.id(),'params':dict(subtest.params),'outcome':'FAIL'if error else'PASS','detail':self._exc_info_to_string(error,test)if error else''});self.persist()
result=Result()
try:
 for test in tests:
  if lane in('reg04to06','compatibility'):T.setUp()
  unittest.TestSuite([test]).run(result)
finally:
 with S.db()as c:after=[tuple(r)for r in c.execute('SELECT type,name,tbl_name,sql FROM sqlite_master ORDER BY type,name')]
 R.save(out/'SCHEMA-READBACK.json',{'before':before,'after':after,'delta0':before==after})
 modules=[];identity=R.load(R.HERE/'source-identity.json');source_entries={r['path']:r for r in identity['productEntries']+identity['validationEntries']}
 for name,m in sorted(sys.modules.items()):
  raw=getattr(m,'__file__',None)
  if raw and Path(raw).is_relative_to(R.C):
   p=Path(raw);n=p.relative_to(R.C).as_posix();assert n in mapping and R.sha(p)==source_entries[n]['sha256']
   modules.append({'module':name,'path':str(p),'sha256':R.sha(p)})
 R.save(out/'MODULE-ORIGINS.json',modules)
 T.tearDownClass();R.save(out/'NATIVE-CLEANUP.json',{'HTTPClosed':not T.thread.is_alive(),'fixtureRemoved':not f.TEMP.exists(),'PID':os.getpid(),'owner':binding['owner']})
for n in want:
 if n not in {r['id']for r in rows}:rows.append({'id':n,'outcome':'FAIL','detail':'Parent method failed through subtest; original detail retained'})
result.persist()
if lane=='original6':assert Counter(s['params'].get('variant')for s in subs)==Counter(['missing','malformed','foreign'])and all(s['outcome']=='PASS'for s in subs)
ok=result.wasSuccessful()and before==after and Counter(r['id']for r in rows)==Counter(want)and all(r['outcome']=='PASS'for r in rows)
R.save(out/'NATIVE-RESULT.json',{'status':'PASS'if ok else'FAIL','mode':mode,'lane':lane,'testsRun':result.testsRun,'expected':want,'actualLinux':True,'owner':binding['owner'],'source':binding['source']})
raise SystemExit(0 if ok else 1)
