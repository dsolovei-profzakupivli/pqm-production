import importlib.util,json,sys,unittest,traceback,atexit
from pathlib import Path
sys.dont_write_bytecode=True
from v333_current_fixture import boot
O=Path(__file__).resolve().parent;mode,label=sys.argv[1:3]
f,g,R=boot(mode,label)
import test_v331r2_current as current
T=current.Current(methodName='runTest');T.setUpClass();S=current.S;closed=False
def save(n,x):(R/n).write_text(json.dumps(x,ensure_ascii=False,indent=2,default=str),encoding='utf-8')
def close():
 global closed
 if not closed:
  T.tearDownClass();closed=True;save('FIXTURE-CLEANUP.json',{'HTTPClosed':not T.thread.is_alive(),'fixtureRemoved':not f.TEMP.exists()})
atexit.register(close)
spec=importlib.util.spec_from_file_location('test_reg12_reg10_v333',g['source_path']('validation/test_reg12_reg10_v333.py'));module=importlib.util.module_from_spec(spec);sys.modules[spec.name]=module;spec.loader.exec_module(module);module.configure(S,T,f)
tests=list(unittest.defaultTestLoader.loadTestsFromTestCase(module.HistoricalReview));expected=[x.id()for x in tests];assert len(expected)==10
trace=[];http=T.http
def call(path,payload=None,method=None):
 status,data=http(path,payload,method);trace.append({'path':path,'method':method or('POST'if payload is not None else'GET'),'payload':payload,'status':status,'response':data});save('HTTP-TRACE.json',trace);return status,data
T.http=call
outcomes=[];subtests=[]
class Result(unittest.TestResult):
 def addSuccess(self,test):super().addSuccess(test);outcomes.append({'id':test.id(),'outcome':'PASS'});save('OUTCOMES.json',outcomes);print(test.id(),'PASS',flush=True)
 def addError(self,test,error):super().addError(test,error);outcomes.append({'id':test.id(),'outcome':'ERROR','traceback':self._exc_info_to_string(error,test)});save('OUTCOMES.json',outcomes);print(outcomes[-1],flush=True)
 def addFailure(self,test,error):super().addFailure(test,error);outcomes.append({'id':test.id(),'outcome':'FAIL','traceback':self._exc_info_to_string(error,test)});save('OUTCOMES.json',outcomes);print(outcomes[-1],flush=True)
 def addSubTest(self,test,subtest,error):
  super().addSubTest(test,subtest,error);subtests.append({'id':test.id(),'subtest':str(subtest),'outcome':'FAIL'if error else'PASS','error':self._exc_info_to_string(error,test)if error else''});save('SUBTESTS.json',subtests)
result=Result()
try:unittest.TestSuite(tests).run(result)
finally:close()
for n in expected:
 if n not in{x['id']for x in outcomes}:outcomes.append({'id':n,'outcome':'FAIL','reason':'Failed subtest; raw subtest error retained'})
save('OUTCOMES.json',outcomes);ok=result.wasSuccessful()and len(outcomes)==len(expected)and {x['id']for x in outcomes}==set(expected)and all(x['outcome']=='PASS'for x in outcomes)
save('SUMMARY.json',{'mode':mode,'expected':expected,'actual':len(outcomes),'subtests':len(subtests),'passed':ok});raise SystemExit(0 if ok else 1)
