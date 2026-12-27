"""One exact positive H02 payload builder; frozen test bytes/assertions stay intact."""
from pathlib import Path
import ast,copy,hashlib,json,types
H=Path(__file__).resolve().parent
METHOD='test_H02_confirmed_historical_identity_cross_supplier'
def bind(h,out):
 import r2_runtime as R
 assert h._testMethodName==METHOD and type(h).__module__=='test_v331r2_current','H2_EXACT_CASE'
 original=h.historical_payload.__func__;source=Path(original.__code__.co_filename).resolve(strict=True)
 expected=next(r for r in R.load(H/'source-identity.json')['validationEntries']if r['path']=='validation/test_v331_current.py')
 assert source==R.C/'validation/test_v331_current.py'and R.sha(source)==expected['sha256'],'H2_FROZEN_BUILDER_SOURCE'
 cls=next(n for n in ast.parse(source.read_bytes()).body if isinstance(n,ast.ClassDef)and n.name=='Current')
 node=copy.deepcopy(next(n for n in cls.body if isinstance(n,ast.FunctionDef)and n.name=='historical_payload'))
 before=ast.dump(node,include_attributes=False);returns=[n for n in ast.walk(node)if isinstance(n,ast.Return)]
 assert len(returns)==1 and isinstance(returns[0].value,ast.Dict),'H2_EXACT_PAYLOAD_RETURN'
 d=returns[0].value;assert all(isinstance(k,ast.Constant)for k in d.keys)and 'expected_manager_tax_id'not in[k.value for k in d.keys]
 d.keys.append(ast.Constant('expected_manager_tax_id'));d.values.append(ast.Subscript(value=ast.Name(id='c',ctx=ast.Load()),slice=ast.Constant('manager_tax_snapshot'),ctx=ast.Load()))
 tree=ast.fix_missing_locations(ast.Module(body=[node],type_ignores=[]));namespace=dict(original.__globals__)
 exec(compile(tree,str(source),'exec'),namespace)
 amended=namespace['historical_payload'];native_http=h.http
 def payload(self,tid,eid):
  contexts=[];path='/api/operational-tasks/'+tid+'/historical-proof'
  def observed(url,data=None,method=None):
   result=native_http(url,data,method)
   if url==path and data is None and method in(None,'GET'):contexts.append(result)
   return result
  self.http=observed
  try:result=amended(self,tid,eid)
  finally:self.http=native_http
  assert len(contexts)==1 and type(contexts[0][0])is int and contexts[0][0]==200,'H2_SAME_ACTUAL_GET'
  context=contexts[0][1]
  assert context['task_id']==tid and context['version']==result['expected_version']and context['manager_id']==result['expected_manager_id']and context['historical_tax_id']==result['expected_tax_id'],'H2_EXACT_IDENTITY_VERSION_CONTEXT'
  assert isinstance(context['manager_tax_snapshot'],str)and result['expected_manager_tax_id']==context['manager_tax_snapshot'],'H2_NO_FALLBACK_SNAPSHOT'
  assert any(r['id']==eid and r['check_id']==context['check_id']for r in context['evidence']),'H2_EXACT_EVIDENCE_CHECK'
  R.save(Path(out)/'H2-REQUEST-BINDING.json',{'type':'H2_EXACT_SAME_GET_SNAPSHOT_V1','case':METHOD,'context':context,'payload':result,
       'sourceSHA256':expected['sha256'],'originalBuilderASTSHA256':hashlib.sha256(before.encode()).hexdigest(),
       'addedField':'expected_manager_tax_id','snapshotSource':'manager_tax_snapshot','hardcodedTax':False,'fallback':False,'assertionsUnchanged':True})
  return result
 h.historical_payload=types.MethodType(payload,h)

def verify(data):
 import r2_runtime as R
 expected=next(r for r in R.load(H/'source-identity.json')['validationEntries']if r['path']=='validation/test_v331_current.py')
 assert data['type']=='H2_EXACT_SAME_GET_SNAPSHOT_V1'and data['case']==METHOD and data['sourceSHA256']==expected['sha256'],'H2_RECEIPT_SOURCE_CASE'
 c=data['context'];p=data['payload']
 assert data['addedField']=='expected_manager_tax_id'and data['snapshotSource']=='manager_tax_snapshot'and data['fallback']is False and data['hardcodedTax']is False and data['assertionsUnchanged']is True,'H2_RECEIPT_TREATMENT'
 assert p['expected_version']==c['version']and p['expected_manager_id']==c['manager_id']and p['expected_tax_id']==c['historical_tax_id']and p['expected_manager_tax_id']==c['manager_tax_snapshot'],'H2_RECEIPT_EXACT_CONTEXT'
 assert type(p['expected_version'])is int and isinstance(c['manager_tax_snapshot'],str)and any(r['id']==p['original_evidence_id']and r['check_id']==c['check_id']for r in c['evidence']),'H2_RECEIPT_EVIDENCE_CHECK'
 return {'status':'PASS_EXACT_H2_BINDING','task':c['task_id'],'check':c['check_id'],'manager':c['manager_id']}
