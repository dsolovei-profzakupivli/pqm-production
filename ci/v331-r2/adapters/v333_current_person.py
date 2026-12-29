import ast,importlib.util,json,sys,unittest
from pathlib import Path
sys.dont_write_bytecode=True
src=Path(__file__).with_name('v333_current_native.py');tree=ast.parse(src.read_bytes());cut=next(i for i,n in enumerate(tree.body)if isinstance(n,ast.Assign)and any(isinstance(t,ast.Name)and t.id=='spec'for t in n.targets));exec(compile(ast.Module(body=tree.body[:cut],type_ignores=[]),str(src),'exec'),globals())
spec=importlib.util.spec_from_file_location('test_reg12_person_v333',g['source_path']('validation/test_reg12_person_v333.py'));module=importlib.util.module_from_spec(spec);sys.modules[spec.name]=module;spec.loader.exec_module(module);module.configure(S,T,f,current.base)
tests=list(unittest.defaultTestLoader.loadTestsFromTestCase(module.PersonWide));expected=[x.id()for x in tests];assert len(expected)==10
outcomes=[];subtests=[];trace=[];raw=T.http
def call(path,payload=None,method=None):
 try:status,data=raw(path,payload,method)
 except Exception as error:
  trace.append({'path':path,'method':method or('POST'if payload is not None else'GET'),'payload':payload,'transportError':repr(error)});save('HTTP-TRACE.json',trace);raise
 trace.append({'path':path,'method':method or('POST'if payload is not None else'GET'),'payload':payload,'status':status,'response':data});save('HTTP-TRACE.json',trace);return status,data
T.http=call
exec(compile(ast.Module(body=[n for n in tree.body if isinstance(n,ast.ClassDef)and n.name=='Result'],type_ignores=[]),str(src),'exec'),globals())
result=Result()
try:unittest.TestSuite(tests).run(result)
finally:close()
for n in expected:
 if n not in{x['id']for x in outcomes}:outcomes.append({'id':n,'outcome':'FAIL','reason':'Failed subtest; raw detail retained'})
save('OUTCOMES.json',outcomes);ok=result.wasSuccessful()and len(outcomes)==10 and all(x['outcome']=='PASS'for x in outcomes)
save('SUMMARY.json',{'mode':mode,'expected':expected,'actual':len(outcomes),'subtests':len(subtests),'passed':ok});raise SystemExit(0 if ok else 1)
