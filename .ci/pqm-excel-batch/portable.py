"""Pinned external controls on an exact checkout; standard unittest, no assertion edits."""
from pathlib import Path
import argparse,ast,contextlib,hashlib,importlib,json,os,runpy,shutil,sqlite3,sys,tempfile,traceback,unittest
import evidence
HERE=Path(__file__).resolve().parent
def sha(raw):return hashlib.sha256(raw).hexdigest()
def dump(path,value):path.parent.mkdir(parents=True,exist_ok=True);path.write_text(json.dumps(value,indent=2)+'\n',encoding='utf-8')
def verify_inputs():
 pins=json.loads((HERE/'pins.json').read_bytes())
 for name,x in pins['inputs'].items():
  raw=(HERE/'inputs'/name).read_bytes()
  if sha(raw)!=x['sha256']or len(raw)!=x['bytes']:raise RuntimeError('Pinned input mismatch: '+name)
 return pins
def verify_product(root,environment):
 pins=verify_inputs();raw=(HERE/'manifests'/f'{environment}.json').read_bytes();expected=pins['environments'][environment]
 if sha(raw)!=expected['manifestSHA256']:raise RuntimeError('Manifest identity mismatch')
 m=json.loads(raw)
 if m['tree']!=expected['tree']or len(m['files'])!=expected['files']:raise RuntimeError('Unexpected product contract')
 for name,x in m['files'].items():
  data=(root/name).read_bytes();oid=hashlib.sha1(b'blob '+str(len(data)).encode()+b'\0'+data).hexdigest()
  if sha(data)!=x['sha256']or oid!=x['gitBlob']or len(data)!=x['bytes']:raise RuntimeError('Product bytes mismatch: '+name)
 return expected
def adapt_paths(raw,destination):
 tree=ast.parse(raw);count=0;before=[ast.dump(n,include_attributes=False)for n in ast.walk(tree)if isinstance(n,ast.Assert)]
 class Adapt(ast.NodeTransformer):
  def visit_Constant(self,node):
   nonlocal count
   if node.value=='C:/Users/User/Documents/Codex/pqm-v329-excel-batch-fix-20261214':count+=1;return ast.copy_location(ast.Constant(str(destination)),node)
   return node
 tree=Adapt().visit(tree);ast.fix_missing_locations(tree)
 if count!=1:raise RuntimeError('Unexpected portable path contract')
 after=[ast.dump(n,include_attributes=False)for n in ast.walk(tree)if isinstance(n,ast.Assert)]
 if before!=after:raise RuntimeError('Assertions changed')
 return tree
def scaffold(root,environment,work):
 scripts=work/'scripts';scripts.mkdir();oracle=work/'oracle';oracle.mkdir()
 (oracle/'admission_resolver.py').write_bytes((HERE/'inputs'/f'{environment}-previous-admission.py').read_bytes())
 (oracle/'supplier_country_catalog.json').write_bytes((root/'supplier_country_catalog.json').read_bytes())
 (scripts/'checks.py').write_bytes((HERE/'inputs/checks.py').read_bytes())
 dump(scripts/'sources.json',{environment:{'baseIdentity':{'baseCandidate':str(oracle),'overlay':str(root)},'payload':str(root)}})
 (scripts/environment).mkdir();(scripts/environment/'files').symlink_to(root,target_is_directory=True)
 return scripts
def main():
 p=argparse.ArgumentParser();p.add_argument('--root',type=Path,required=True);p.add_argument('--environment',choices=['sandbox','production'],required=True);p.add_argument('--out',type=Path,required=True);p.add_argument('--group',choices=['accessor49','excel57','independent7','parallel2','verify'],required=True);a=p.parse_args();root=a.root.resolve(strict=True);out=a.out.resolve();out.mkdir(parents=True,exist_ok=False)
 rows=[];status='FAIL';error=None;code=1;expected={'accessor49':49,'excel57':57,'independent7':7,'parallel2':2,'verify':0}[a.group]
 try:
  product=verify_product(root,a.environment)
  if a.group=='verify':status='PASS';code=0;return code
  sys.dont_write_bytecode=True;sys.path.insert(0,str(root));os.environ['PQM_CLASSIFICATION_TEST_ENVIRONMENT']=a.environment;os.environ['PQM_TEST_SERVER_PYTHON']=sys.executable
  original_runner=unittest.TextTestRunner
  class Result(unittest.TextTestResult):
   def row(self,test):
    found=next((r for r in rows if r['id']==test.id()),None)
    if found is None:
     found={'id':test.id(),'canonicalID':test.__class__.__name__+'.'+getattr(test,'_testMethodName',test.id()),'status':'STARTED'};rows.append(found)
    return found
   def startTest(self,test):
    super().startTest(test);self.row(test)
   def addSuccess(self,test):super().addSuccess(test);self.row(test)['status']='PASS'
   def addFailure(self,test,err):super().addFailure(test,err);self.row(test)['status']='FAIL'
   def addError(self,test,err):super().addError(test,err);self.row(test)['status']='ERROR'
   def addSkip(self,test,reason):super().addSkip(test,reason);self.row(test).update(status='SKIP',reason=reason)
   def addSubTest(self,test,subtest,err):
    super().addSubTest(test,subtest,err)
    if err:self.row(test)['status']='FAIL'
  class Runner(original_runner):
   def __init__(self,*args,**kwargs):kwargs['resultclass']=Result;super().__init__(*args,**kwargs)
  with tempfile.TemporaryDirectory(prefix='pqm-ci-portable-')as temp:
   work=Path(temp);scripts=scaffold(root,a.environment,work)
   unittest.TextTestRunner=Runner
   try:
    if a.group=='accessor49':
     suite=unittest.TestSuite(unittest.defaultTestLoader.loadTestsFromName(n)for n in ['test_supplier_classification_access','test_supplier_classification_http']);result=Runner(verbosity=2).run(suite);code=0 if result.wasSuccessful()else 1
    else:
     name={'excel57':'checks.py','independent7':'independent_controls.py','parallel2':'parallel_exports.py'}[a.group];raw=(HERE/'inputs'/name).read_bytes();sys.argv=[str(scripts/name),a.environment]
     source=compile(raw,str(scripts/name),'exec')if a.group=='excel57'else compile(adapt_paths(raw,scripts),str(scripts/name),'exec')
     ns={'__name__':'__main__','__file__':str(scripts/name)}
     try:exec(source,ns);code=0
     except SystemExit as exc:code=int(exc.code or 0)if isinstance(exc.code,(int,type(None)))else 1
     if a.group=='parallel2'and code==0:
      result=json.loads((scripts/(a.environment+'-parallel-exports.json')).read_bytes())
      if len(result)!=2 or not all(v['PASS']and v['simultaneousExportOwners']==2 for v in result):raise RuntimeError('Concurrent controls incomplete')
      rows.extend({'id':'independent.parallel.'+('external'if v['externalBEGIN']else'owned'),'canonicalID':'parallel.external'if v['externalBEGIN']else'parallel.owned','status':'PASS'}for v in result)
     for artifact in [a.environment+'-raw-event-order.json',a.environment+'-parallel-exports.json']:
      if(scripts/artifact).is_file():shutil.copyfile(scripts/artifact,out/artifact)
   finally:unittest.TextTestRunner=original_runner
  if code or len(rows)!=expected or any(r['status']!='PASS'for r in rows):raise RuntimeError(f'Incomplete/failed {a.group}: expected {expected}, got {len(rows)}')
  expected_ids=evidence.policies(a.environment)[1]['groups'][a.group];evidence.exact_records(rows,[r['canonicalID']for r in expected_ids],'canonicalID','status')
  if {(r['id'],r['canonicalID'])for r in rows}!={(r['id'],r['canonicalID'])for r in expected_ids}:raise RuntimeError('Non-canonical actual test IDs')
  status='PASS';code=0
 except BaseException as exc:error=repr(exc);traceback.print_exc();code=1
 finally:
  dump(out/'results.json',{'provenance':evidence.provenance(a.environment,product,'container',root,command=a.group)if 'product'in locals()else None,'environment':a.environment,'group':a.group,'status':status,'exitCode':code,'expectedExecutions':expected,'tests':rows,'error':error,'python':sys.version,'sqlite':sqlite3.sqlite_version,'platform':sys.platform,'productTree':locals().get('product',{}).get('tree'),'assertionsEdited':False,'onlySyntheticData':True})
 return code
if __name__=='__main__':raise SystemExit(main())
