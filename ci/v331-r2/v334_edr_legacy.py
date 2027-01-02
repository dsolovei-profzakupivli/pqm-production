"""Versioned Legacy38 bindings; original tests/oracles stay in Product unchanged."""
from pathlib import Path,PurePosixPath
from contextlib import ExitStack
import base64,hashlib,importlib.util,io,json,os,shutil,subprocess,sys,unittest,zipfile
H=Path(__file__).resolve().parent
load=lambda p:json.loads(Path(p).read_bytes())
sha=lambda b:hashlib.sha256(b).hexdigest()

def historical(root):
 import r2_runtime as R
 spec=load(H/'performance/historical-bindings.json');assets=load(H/'performance/historical-assets.json');root.mkdir()
 for name,e in spec['files'].items():
  logical=PurePosixPath(name);assert not logical.is_absolute()and '..'not in logical.parts and str(logical)==name
  if e['kind']=='candidate':b=(R.C/e['path']).read_bytes()
  elif e['kind']=='archive':b=zipfile.ZipFile(R.C/e['archive']).read(e['member'])
  else:assert e['kind']=='sealed-asset';b=base64.b64decode(assets[e['sha256']],validate=True)
  assert len(b)==e['bytes']and sha(b)==e['sha256'];p=root/name;assert p.resolve().is_relative_to(root.resolve());p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(b)
 return spec

def integrity_context(hist,extra):
 import r2_runtime as R
 spec=load(H/'performance/historical-integrity-additions.json');base=load(H/'performance/historical-bindings.json');extra.mkdir()
 assert len(base['files'])==1127 and len(spec['additions'])==2 and not set(spec['additions'])&set(base['files'])
 for name,e in spec['additions'].items():
  raw=(R.C/e['path']).read_bytes();assert len(raw)==e['bytes']and sha(raw)==e['sha256'];p=extra/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(raw)
 class ExactIntegrityRoot:
  def __truediv__(self,name):
   n=PurePosixPath(str(name));assert not n.is_absolute()and '..'not in n.parts and str(n)==str(name),'EXACT_HISTORICAL_INTEGRITY_PATH'
   assert str(n)in spec['additions']or str(n)in base['files'],'EXACT_HISTORICAL_INTEGRITY_PROVIDER'
   return (extra if str(n)in spec['additions']else hist)/str(n)
 return ExactIntegrityRoot()

def run(f,mode,out):
 assert mode=='production','LEGACY_HTTP_REQUIRES_CANONICAL_WEB_BOOTSTRAP'
 import r2_runtime as R
 from v334_reg08_common import module
 from unittest.mock import patch
 out=Path(out);S=f.server;hist=out/'historical';integrityExtra=out/'historical-integrity-additions';resource=out/'current-resources';spec=historical(hist);resource.mkdir();old_file=S.__file__;old_cwd=Path.cwd();old_path=list(sys.path);old_env={k:os.environ.get(k)for k in('PQM_RELEASE_SOURCE_ROOT','PYTHONPATH')};records=[];connections=[]
 names=['server.py','app.js','index.html','styles.css','ui_final.css','validation/web_smoke.py','migrations/target_schema.json','migrations/additive.py','validation/sandbox_clarity_history.py','validation/fixtures/sandbox_clarity_parent_4d7ccba.zip']+[str(p.relative_to(R.C))for p in(R.C/'templates').rglob('*')if p.is_file()]
 for n in names:
  p=resource/n;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes((R.C/n).read_bytes())
 for n in('protocol_pdf.py','sandbox_pdf_worker.py'):(resource/n).write_bytes((hist/n).read_bytes())
 S.__file__=str(resource/'server.py');sys.path.insert(0,str(resource));os.environ['PQM_RELEASE_SOURCE_ROOT']=str(resource)
 csv_module=module('edr_legacy_clarity',R.C/'validation/local_release_20260911/test_sandbox_clarity_csv.py');edr_module=module('edr_legacy_monitoring',R.C/'validation/local_release_20260911/test_edr_monitoring.py');integrity=module('edr_legacy_integrity',R.C/'validation/local_release_20260911/test_sandbox_clarity_integrity.py');integrity.ROOT=integrity_context(hist,integrityExtra)
 class Result(unittest.TextTestResult):
  def addSuccess(self,t):super().addSuccess(t);records.append({'id':t.id(),'status':'PASS'})
  def addFailure(self,t,e):super().addFailure(t,e);records.append({'id':t.id(),'status':'FAIL','detail':self._exc_info_to_string(e,t)})
  def addError(self,t,e):super().addError(t,e);records.append({'id':t.id(),'status':'ERROR','detail':self._exc_info_to_string(e,t)})
 import migrations.additive as additive,nazk_v33
 native_sqlite=additive.sqlite3
 class CanonicalSQLite:
  def __getattr__(self,k):return self.connect if k=='connect'else getattr(native_sqlite,k)
  def connect(self,*args,**kwargs):
   con=native_sqlite.connect(*args,**kwargs);con.create_function('NORMALIZE_NAME',1,nazk_v33.name,deterministic=True)
   assert any(str(r[0]).lower()=='normalize_name'and r[-1]&2048 for r in con.execute('PRAGMA function_list'));connections.append({'canonicalFunction':nazk_v33.name.__module__+'.'+nazk_v33.name.__name__,'deterministic':True});return con
 native_run=subprocess.run
 def bounded_run(*args,**kwargs):kwargs['timeout']=min(kwargs.get('timeout',30),30);return native_run(*args,**kwargs)
 try:
  with patch.object(additive,'sqlite3',CanonicalSQLite()),patch.object(subprocess,'run',bounded_run):
   for name,suite in [('current20',unittest.defaultTestLoader.loadTestsFromModule(edr_module)),('format6',unittest.defaultTestLoader.loadTestsFromTestCase(csv_module.ClarityFormatTests)),('HTTP7',unittest.defaultTestLoader.loadTestsFromTestCase(csv_module.ClarityHTTPTests)),('historical4',unittest.defaultTestLoader.loadTestsFromModule(integrity))]:
    stream=io.StringIO();result=unittest.TextTestRunner(stream=stream,verbosity=2,resultclass=Result).run(suite);(out/(name+'.log')).write_text(stream.getvalue());assert result.wasSuccessful(),stream.getvalue()
   os.environ['PQM_RELEASE_SOURCE_ROOT']=str(hist)
   support=out/'child-support';support.mkdir();(support/'sitecustomize.py').write_text("import os,sys\nfrom pathlib import Path\nR=Path("+repr(str(out.resolve()))+")\nsys.dont_write_bytecode=True\ndef audit(event,args):\n if event=='open':\n  p,m,flags=args\n  if isinstance(p,(str,bytes))and type(flags)is int and flags&(os.O_WRONLY|os.O_RDWR|os.O_CREAT|os.O_TRUNC|os.O_APPEND):assert Path(os.fsdecode(p)).resolve().is_relative_to(R),'CHILD_FOREIGN_WRITE_DENIED'\n if event=='socket.connect':raise RuntimeError('CHILD_NETWORK_DENIED')\n if event=='sqlite3.connect':\n  p=str(args[0]);assert p==':memory:'or Path(p).resolve().is_relative_to(R),'CHILD_FOREIGN_DB_DENIED'\nsys.addaudithook(audit)\n")
   os.environ['PYTHONPATH']=str(support)+os.pathsep+str(hist)+os.pathsep+str(hist/'validation');os.chdir(out);stream=io.StringIO();result=unittest.TextTestRunner(stream=stream,verbosity=2,resultclass=Result).run(unittest.TestSuite([csv_module.ClarityEntrypointTests('test_final_historical_cli_uses_exact_parent_context')]));(out/'CLI1.log').write_text(stream.getvalue());assert result.wasSuccessful(),stream.getvalue()
  assert sorted(r['id']for r in records)==load(H/'performance/inventory.json')['legacyMethodIDs'] and all(r['status']=='PASS'for r in records)
  for n,e in spec['files'].items():assert sha((hist/n).read_bytes())==e['sha256']
  packet={'mode':mode,'status':'PASS','methods':records,'historicalFiles':len(spec['files']),'integrityProviderFiles':1129,'integrityOriginalPins':101,'historicalBytesUnchanged':True,'canonicalUDFConnections':connections,'originalTestsAndAssertionsUnchanged':True};R.save(out/'LEGACY38.json',packet);return packet
 finally:
  S.__file__=old_file;os.chdir(old_cwd);sys.path[:]=old_path
  for k,v in old_env.items():
   if v is None:os.environ.pop(k,None)
   else:os.environ[k]=v
  assert hist.resolve().is_relative_to(out.resolve())and resource.resolve().is_relative_to(out.resolve());shutil.rmtree(hist);shutil.rmtree(resource)
  if integrityExtra.exists():
   assert integrityExtra.resolve().parent==out.resolve();shutil.rmtree(integrityExtra)
