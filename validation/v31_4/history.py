"""Pinned historical sources; only the Linux unittest child drops privileges."""
import fnmatch,hashlib,json,os,shutil,subprocess,sys,tempfile,uuid,zipfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
BASE='d9ca23f494ad2d911ff0bba429f827a8998f77ff'
TREE='2b3e330de1ae6f2136111ad619a6101217fef889'
ARCHIVE_SHA='bc622324eddbf37903ebdaeadb472a9e4900b8d722dc22cf67e10fc151741b5b'
MANIFEST_SHA='43acdf5ab8a094b35a4dd54b0ac21640a0c360dad1f3f3ac12f4a66149222ec2'
EVIDENCE_VERSION='v314-history-user-v2'
SOURCE_NORMALIZATION='pinned-sha256-canonical-v1'
UID=GID=10001
REPLACED=('server.py','supplier_classification.py','edr_monitoring_projection.py')
TARGETS=(
 'validation.test_v3132_memory.StreamTests.test_business_sql_monitoring_and_storage_limits_unchanged',
 'validation.test_v313_exports.ExportHTTP.test_authenticated_read_can_invalidate_cache_without_business_change',
 'validation.test_v3132_blockers.WalRevision.test_changes_during_build_are_not_published_as_current')
MARKER='V314_HISTORY_RESULT '
CHILD_CODE=r'''
import ctypes,errno,json,os,sys,unittest
from pathlib import Path

def identity():
 if sys.platform=='win32':return {'mode':'windows-control','uid':None,'gid':None,'root_restore_denied':{},'no_new_privs':None}
 if not sys.platform.startswith('linux'):raise RuntimeError('Unsupported historical credential platform')
 if os.getresuid()!=(10001,10001,10001) or os.getresgid()!=(10001,10001,10001) or os.getgroups():raise RuntimeError('Historical child must be UID/GID 10001 without supplementary groups')
 libc=ctypes.CDLL(None,use_errno=True)
 if libc.prctl(38,1,0,0,0)!=0:raise OSError(ctypes.get_errno(),'PR_SET_NO_NEW_PRIVS')
 status=dict(line.split(':',1) for line in Path('/proc/self/status').read_text().splitlines() if ':' in line)
 if any(int(status[k].strip(),16) for k in ['CapEff','CapPrm','CapAmb']) or status['NoNewPrivs'].strip()!='1':raise RuntimeError('Historical child retains escalation privileges')
 denied={}
 for name,args in [('setuid',(0,)),('seteuid',(0,)),('setresuid',(0,0,0)),('setgid',(0,)),('setgroups',([0],))]:
  try:getattr(os,name)(*args)
  except OSError as e:
   if e.errno!=errno.EPERM:raise
   denied[name]=True
  else:raise RuntimeError('Historical child regained root: '+name)
 return {'mode':'linux-unprivileged','uid':os.getuid(),'gid':os.getgid(),'resuid':list(os.getresuid()),'resgid':list(os.getresgid()),'groups':os.getgroups(),'root_restore_denied':denied,'no_new_privs':1,'cap_effective':status['CapEff'].strip(),'cap_permitted':status['CapPrm'].strip(),'cap_ambient':status['CapAmb'].strip()}

before=identity()
loader=unittest.defaultTestLoader
suite=loader.loadTestsFromNames(sys.argv[1:])
def flatten(s):
 for item in s:
  if isinstance(item,unittest.TestSuite):yield from flatten(item)
  else:yield item.id()
actual=list(flatten(suite))
result=unittest.TextTestRunner(verbosity=2).run(suite)
after=identity()
if before!=after:raise RuntimeError('Historical child credentials changed')
record={'token':os.environ['PQM_V314_HISTORY_TOKEN'],'identity':after,'tests':actual,'testsRun':result.testsRun,'failures':len(result.failures),'errors':len(result.errors),'skipped':len(result.skipped)}
Path(os.environ['PQM_V314_HISTORY_RESULT']).write_text(json.dumps(record),encoding='utf8')
raise SystemExit(0 if result.wasSuccessful() else 1)
'''

def digest(path):return hashlib.sha256(path.read_bytes()).hexdigest()
def canonical(raw,kind):return raw.replace(b'\r\n',b'\n') if kind=='utf8-lf' else raw

def credentials():
 if sys.platform=='win32':return {}
 if not sys.platform.startswith('linux'):raise RuntimeError('Unsupported historical credential platform')
 if os.geteuid()==0:return {'user':UID,'group':GID,'extra_groups':[]}
 if os.getresuid()==(UID,UID,UID) and os.getresgid()==(GID,GID,GID) and not os.getgroups():return {}
 raise PermissionError('Historical child requires UID/GID 10001; no root fallback')

def strict_json(text):
 def pairs(items):
  result={}
  for key,value in items:
   if key in result:raise ValueError('Duplicate historical evidence/contract key: '+key)
   result[key]=value
  return result
 return json.loads(text,object_pairs_hook=pairs)

def valid_sha(value):
 return isinstance(value,str) and len(value)==64 and all(c in '0123456789abcdef' for c in value)

def docker_optional(name):
 # Exact exclusion classes accepted by release_gate.verify, never evidence input.
 return any(name.startswith(p) for p in ('backups/','output/','data/','generated_protocols/')) or any(fnmatch.fnmatch(Path(name).name,p) for p in ('*.sqlite3','*.sqlite3-*','*.db','*.db-*','*.log','*.tmp','*credentials*.json','*client_secret*.json','google_oauth_client.json','google_oauth_token.json'))

def source_contract(root=ROOT):
 """Trusted pinned set, independent of claimed evidence fields and of .git."""
 root=Path(root);path=root/'validation/v31_4/baseline-files.json'
 raw_manifest=path.read_bytes()
 if hashlib.sha256(raw_manifest.replace(b'\r\n',b'\n')).hexdigest()!=MANIFEST_SHA:raise ValueError('Historical manifest identity mismatch')
 manifest=strict_json(raw_manifest.decode('utf8'))
 if (manifest['commit'],manifest['tree'])!=(BASE,TREE):raise ValueError('Wrong historical baseline')
 archive=root/'validation/v31_4/baseline.zip'
 if digest(archive)!=ARCHIVE_SHA:raise ValueError('Historical archive identity mismatch')
 expected={};raw_hashes={};excluded=[]
 with zipfile.ZipFile(archive) as z:
  for name,record in manifest['files'].items():
   src=root/name
   if src.is_symlink():raise ValueError('Historical source symlink: '+name)
   if not src.is_file():
    if not src.exists() and docker_optional(name):excluded.append(name);continue
    raise ValueError('Missing mandatory historical source: '+name)
   raw=z.read(name) if name in REPLACED else src.read_bytes()
   value=hashlib.sha256(canonical(raw,record['normalization'])).hexdigest()
   if value!=record['sha256']:raise ValueError('Historical source changed '+name)
   expected[name]=value;raw_hashes[name]=hashlib.sha256(raw).hexdigest()
 if not set(REPLACED)<=set(expected):raise ValueError('Historical materialized source missing')
 return {'source_files':expected,'raw_hashes':raw_hashes,'source_sha256':hashlib.sha256(json.dumps(expected,sort_keys=True).encode()).hexdigest(),'files':len(expected),'hardlinks':len(expected)-len(REPLACED),'docker_excluded':sorted(excluded),'source_normalization':SOURCE_NORMALIZATION}

def prepare(root,stage):
 root=Path(root);stage=Path(stage);trusted=source_contract(root);expected={};links=0
 with zipfile.ZipFile(root/'validation/v31_4/baseline.zip') as z:
  for name in trusted['source_files']:
   src=root/name;dst=stage/name;dst.parent.mkdir(parents=True,exist_ok=True)
   if name in REPLACED:dst.write_bytes(z.read(name))
   else:
    os.link(src,dst)
    if not os.path.samefile(src,dst):raise ValueError('Historical hard link mismatch '+name)
    links+=1
   expected[name]=digest(dst)
 if expected!=trusted['raw_hashes'] or links!=trusted['hardlinks']:raise ValueError('Historical staging differs from pinned set')
 if root.stat().st_dev!=stage.stat().st_dev:raise ValueError('Historical staging filesystem mismatch')
 return expected,links

def prepare_permissions(stage):
 # Only newly created directories; never chown shared hard-linked source files.
 stage=Path(stage);data=stage/'.child-data';logs=stage/'logs'
 data.mkdir(mode=0o700);logs.mkdir(mode=0o700)
 if sys.platform.startswith('linux'):
  if os.geteuid()==0:
   os.chown(data,UID,GID);os.chown(logs,UID,GID)
  elif os.geteuid()!=UID or os.getegid()!=GID:raise PermissionError('Wrong historical preparer UID')
  # mkdtemp is 0700; this dedicated, unique root-owned source stage must be readable
  # by its child. Other Gate workspaces/ancestors are not chmod/chown'ed.
  stage.chmod(0o755)
  if stage.stat().st_mode & 0o777 != 0o755:raise PermissionError('Historical stage access mismatch')
 return data

def launch(stage,env,log,command=None):
 # Credentials are applied by subprocess before exec, not by a threaded preexec_fn.
 with Path(log).open('wb') as stream:
  child=subprocess.run(command or [sys.executable,'-B','-c',CHILD_CODE,*TARGETS],cwd=stage,env=env,stdout=stream,stderr=subprocess.STDOUT,**credentials())
 return child.returncode

def check_child(record,token,linux):
 if not isinstance(token,str) or len(token)!=32 or any(c not in '0123456789abcdef' for c in token):raise ValueError('Historical token invalid')
 if record.get('token')!=token or record.get('tests')!=list(TARGETS):raise ValueError('Historical child provenance/test discovery mismatch')
 if record.get('testsRun')!=3 or any(type(record.get(k)) is not int or record[k]!=0 for k in ('failures','errors','skipped')):raise ValueError('Historical tests incomplete or failed')
 identity=record.get('identity',{})
 if linux:
  if identity.get('mode')!='linux-unprivileged' or identity.get('uid')!=UID or identity.get('gid')!=GID or identity.get('resuid')!=[UID]*3 or identity.get('resgid')!=[GID]*3 or identity.get('groups')!=[] or identity.get('no_new_privs')!=1:raise ValueError('Historical child credential proof invalid')
  if identity.get('root_restore_denied')!={k:True for k in ('setuid','seteuid','setresuid','setgid','setgroups')}:raise ValueError('Root restoration prevention missing')
  if any(identity.get(k)!='0000000000000000' for k in ('cap_effective','cap_permitted','cap_ambient')):raise ValueError('Historical capability proof invalid')
 elif identity!={'mode':'windows-control','uid':None,'gid':None,'root_restore_denied':{},'no_new_privs':None}:raise ValueError('Wrong native control identity')
 return identity

def validate_log(text,linux=None,root=ROOT):
 if linux is None:linux=sys.platform.startswith('linux')
 records=[strict_json(s[len(MARKER):]) for s in text.splitlines() if s.startswith(MARKER)]
 if len(records)!=1:raise ValueError('Missing/duplicate historical evidence')
 r=records[0]
 if r.get('version')!=EVIDENCE_VERSION or r.get('baseline')!=BASE or r.get('baseline_tree')!=TREE or r.get('archive_sha256')!=ARCHIVE_SHA or r.get('exit')!=0 or r.get('status')!='PASS' or r.get('stage_removed') is not True or r.get('source_unchanged') is not True:raise ValueError('Historical evidence incomplete/failed')
 if not valid_sha(r.get('source_sha256')):raise ValueError('Historical source digest format invalid')
 trusted=source_contract(root)
 if r.get('source_normalization')!=SOURCE_NORMALIZATION or r.get('source_sha256')!=trusted['source_sha256']:raise ValueError('Historical source digest differs from pinned set')
 if type(r.get('files')) is not int or type(r.get('hardlinks')) is not int or r['files']!=trusted['files'] or r['hardlinks']!=trusted['hardlinks'] or r.get('same_device') is not True:raise ValueError('Historical source/link proof differs from pinned set')
 if not isinstance(r.get('source_files'),dict) or any(not valid_sha(v) for v in r['source_files'].values()) or r['source_files']!=trusted['source_files']:raise ValueError('Historical source membership/hash proof differs from pinned set')
 if r.get('docker_excluded')!=trusted['docker_excluded']:raise ValueError('Historical Docker exclusion proof differs from trusted environment')
 check_child(r.get('child',{}),r.get('token'),linux)
 return r

def main():
 # ROOT is the same filesystem as source, and is traversable in the native Docker
 # image. A separate source-stage avoids changing private Gate ancestor metadata.
 report={'version':EVIDENCE_VERSION,'token':uuid.uuid4().hex,'baseline':BASE,'baseline_tree':TREE,'archive_sha256':ARCHIVE_SHA,'status':'ERROR','stage_removed':False,'source_unchanged':False}
 code=1;stage=None
 try:
  with tempfile.TemporaryDirectory(prefix='.v314-history-',dir=ROOT) as tmp:
   stage=Path(tmp);expected,links=prepare(ROOT,stage);data=prepare_permissions(stage)
   trusted=source_contract(ROOT)
   report.update(files=trusted['files'],hardlinks=trusted['hardlinks'],same_device=ROOT.stat().st_dev==stage.stat().st_dev,source_sha256=trusted['source_sha256'],source_files=trusted['source_files'],source_normalization=SOURCE_NORMALIZATION,docker_excluded=trusted['docker_excluded'],stage=str(stage),data=str(data))
   result=data/'child-result.json';log=stage/'child.log'
   env={**os.environ,'PYTHONPATH':str(stage),'PQM_V311_TEMP':str(data),'PQM_V314_HISTORY_RESULT':str(result),'PQM_V314_HISTORY_TOKEN':report['token'],'PYTHONDONTWRITEBYTECODE':'1'}
   try:
    code=launch(stage,env,log)
   finally:
    if log.exists():print(log.read_text(encoding='utf8',errors='replace'),end='',flush=True)
    report['source_unchanged']=all(digest(stage/n)==h for n,h in expected.items())
   report['exit']=code
   if result.is_file():report['child']=strict_json(result.read_text(encoding='utf8'))
   if not report['source_unchanged']:raise ValueError('Historical sources changed during tests')
   if code==0:
    check_child(report.get('child',{}),report['token'],sys.platform.startswith('linux'));report['status']='PASS'
   else:report['status']='FAIL'
 except Exception as exc:
  report.update(error_type=type(exc).__name__,error=str(exc))
  if code==0:code=1
 finally:
  report['stage_removed']=stage is not None and not stage.exists();report['exit']=code
  if not report['stage_removed'] and code==0:code=1;report.update(exit=code,status='ERROR')
  print(MARKER+json.dumps(report,ensure_ascii=False),flush=True)
 if code==0:validate_log(MARKER+json.dumps(report))
 return code
if __name__=='__main__':raise SystemExit(main())
