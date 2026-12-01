"""Attested previous Production tree for unchanged contracts; no Git/DB access."""
import hashlib,json,tempfile,zipfile,os,sys,subprocess,unittest
from pathlib import Path
BASE='da5cb5c0ac65bbb1959f373981bcb074e0a78832'
ARCHIVE='validation/fixtures/production_warning_parent_da5cb5c.zip'
PIN='7cf622b47c509a44cb7b37939c4bbc2abfea866b54f767999d902b1c5e06d70d'
_TEMPS=[]
_CACHE={}
def blob(raw):return hashlib.sha1(b'blob '+str(len(raw)).encode()+b'\0'+raw).hexdigest()
def baseline_root(source):
 source=Path(source).resolve();raw=(source/ARCHIVE).read_bytes()
 if hashlib.sha256(raw).hexdigest()!=PIN:raise AssertionError('Production baseline archive changed')
 if source not in _CACHE:
  with zipfile.ZipFile(source/ARCHIVE) as z:
   index=json.loads(z.read('INDEX.json'))
   if z.comment.decode()!=BASE or index['sha']!=BASE:raise AssertionError('Wrong Production baseline SHA')
   if len(z.namelist()) != len(index['overrides']) + 1 or set(z.namelist())!={'INDEX.json',*('files/'+n for n in index['overrides'])}:raise AssertionError('Unexpected baseline members')
   tmp=tempfile.TemporaryDirectory(prefix='pqm-production-documents-parent-');_TEMPS.append(tmp);root=Path(tmp.name)
   for name,metadata in index['files'].items():
    target=root/name;target.resolve().relative_to(root.resolve())
    content=z.read('files/'+name) if name in index['overrides'] else (source/name).read_bytes()
    if blob(content)!=metadata['oid']:content=content.replace(b'\r\n',b'\n')
    if blob(content)!=metadata['oid']:raise AssertionError('Baseline Git blob changed: '+name)
    target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(content)
  _CACHE[source]=root
 return _CACHE[source]

LEGACY = 'test_production_documents_integrity'

def run_historical(source, name):
 root=baseline_root(source)
 with tempfile.TemporaryDirectory(prefix='pqm-warning-history-data-') as folder:
  env=os.environ.copy()
  env.update(PQM_PRODUCTION_DOCUMENTS_SOURCE_ROOT=str(root),PQM_DATA_DIR=folder,PQM_DB_PATH=folder+'/synthetic.sqlite3',PQM_ENV='local',PQM_SANDBOX='0',PQM_ENABLE_GOOGLE='0',PQM_ENABLE_SCHEDULER='0',PQM_DISABLE_BACKGROUND_JOBS='1',PQM_TEST_NETWORK_ISOLATION='1',PYTHONPATH=str(root/'validation/test_runtime'))
  subprocess.run([sys.executable,'-B','-m','unittest',name,'-v'],cwd=root,env=env,check=True,timeout=120)

def route_suite(suite, source):
 for node in suite:
  if isinstance(node,unittest.TestSuite):route_suite(node,source)
  elif node.__class__.__module__.rsplit('.',1)[-1]==LEGACY:
   def run(result=None,node=node):
    result=result or unittest.TestResult();result.startTest(node)
    try:
     name='validation.local_release_20260911.'+LEGACY+'.'+node.__class__.__name__+'.'+node._testMethodName
     run_historical(source,name);result.addSuccess(node)
    except Exception:result.addFailure(node,sys.exc_info())
    finally:result.stopTest(node)
    return result
   node.run=run
