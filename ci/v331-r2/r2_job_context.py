"""Explicit, per-case owned contexts. No implicit/global writable fallback."""
from pathlib import Path
import hashlib,json,os,tempfile
EVIDENCE=Path('/evidence');WORK=Path('/work');SYSTEM_TMP=Path('/tmp')

def read(p):return json.loads(Path(p).read_bytes())
def save(p,d):
 p=Path(p);p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(d,sort_keys=True,indent=2)+'\n',encoding='utf8')
def root_owner():
 owner=read(WORK/'OWNER.json');context=read(EVIDENCE/'CONTEXT.json')
 assert owner==context['owner']and owner['source']==read(Path(__file__).parent/'contract.json')['frozenSource'],'CURRENT_OWNER_CONTEXT'
 return owner,context
def paths(base,role):
 raw=Path(base);assert raw.is_absolute()and not raw.is_symlink()and raw==raw.resolve(),'JOB_BASE_ALIAS'
 base=raw.resolve();allowed=(EVIDENCE/'gate').resolve()
 assert base==allowed or base.is_relative_to(allowed),'JOB_OUTSIDE_OWN_EVIDENCE'
 assert role in('worker','readback','resource-flow','resource-category','preview-backend','resource-browser')
 job=base/'job'/role;tmp=base/'tmp'/role
 for p in(base,base/'job',base/'tmp',job,tmp,job/'owner-evidence'):
  assert not p.is_symlink()and p.resolve().is_relative_to(allowed),'JOB_PATH_ALIAS'
  p.mkdir(parents=True,exist_ok=True)
 return base,job,tmp
def environment(base,role):
 owner,parent=root_owner();base,job,tmp=paths(base,role)
 case=read(base/'context.json');assert case['owner']==owner and Path(case['directory']).resolve()==base
 assert case['mode']in('production','sandbox')and case['kind']in('refresh','reconciliation','reader')
 assert base.name==case['mode']+'-'+case['kind'],'WRONG_CASE_DIRECTORY'
 assert parent['phase']=='interruption','WRONG_PARENT_PHASE'
 env=os.environ.copy();env.pop('PQM_V330_R2_UPGRADE_DATABASE',None)
 env.update(PQM_V330_JOB_HOME=str(job),PQM_V330_R2_OWNER_EVIDENCE=str(job/'owner-evidence'),TMP=str(tmp),TEMP=str(tmp),TMPDIR=str(tmp))
 return env

def transport_environment(base,phase,*,before=None):
 """Use the registered context/path builder for synchronous native test children."""
 owner,parent=root_owner()
 assert phase in('path-guards','startup','methods','akvatinta','v333-contracts','v333-background')and parent['phase']==phase,'TRANSPORT_PARENT_PHASE'
 assert parent['role']=='backend'and parent['case']['id']==phase,'TRANSPORT_PARENT_CASE'
 base,job,tmp=paths(base,'worker')
 home=job/'home';home.mkdir(mode=0o700,exist_ok=False);tmp.chmod(0o700)
 for p in(base,job,tmp,home):
  assert not p.is_symlink()and p.resolve()==p,'TRANSPORT_PATH_ALIAS'
  if os.name=='posix':assert p.stat().st_uid==p.stat().st_gid==10001,'TRANSPORT_PATH_OWNERSHIP'
 if os.name=='posix':assert home.stat().st_mode&0o777==tmp.stat().st_mode&0o777==0o700,'TRANSPORT_PRIVATE_MODE'
 env=dict(os.environ if before is None else before);env.pop('PQM_V330_R2_UPGRADE_DATABASE',None)
 env.update(HOME=str(home),PQM_V330_JOB_HOME=str(base),PQM_V330_R2_OWNER_EVIDENCE=str(job/'owner-evidence'),TMP=str(tmp),TEMP=str(tmp),TMPDIR=str(tmp),PYTHONDONTWRITEBYTECODE='1')
 save(base/'LAUNCH-CONTEXT.json',{'owner':owner,'phase':phase,'role':'transport','base':str(base),'jobHome':str(base),'home':str(home),'tmp':str(tmp),'ownerEvidence':str(job/'owner-evidence'),'controllerPID':os.getpid(),'syntheticOnly':True})
 return env

def transport_bindings():
 """Fail before tempfile fallback or test import when mandatory bindings are lost."""
 owner,parent=root_owner();keys=('HOME','PQM_V330_JOB_HOME','TMP','TEMP','TMPDIR')
 values={k:os.environ[k]for k in keys};resolved={k:Path(v).resolve(strict=True)for k,v in values.items()}
 allowed=[(EVIDENCE/'gate').resolve(),(WORK/'evidence').resolve(),SYSTEM_TMP.resolve()]
 for k,p in resolved.items():
  assert Path(values[k]).is_absolute()and not Path(values[k]).is_symlink()and Path(values[k])==p,'TRANSPORT_BINDING_ALIAS:'+k
  assert any(p==a or p.is_relative_to(a)for a in allowed),'TRANSPORT_BINDING_OUTSIDE_PRIVATE_ROOT:'+k
  if os.name=='posix':assert p.stat().st_uid==p.stat().st_gid==10001,'TRANSPORT_BINDING_OWNERSHIP:'+k
 assert resolved['TMP']==resolved['TEMP']==resolved['TMPDIR'],'TRANSPORT_TMP_BINDING_MISMATCH'
 save(resolved['PQM_V330_JOB_HOME']/'CHILD-ENTRY.json',{'owner':owner,'phase':parent['phase'],'pid':os.getpid(),'environment':values,'syntheticOnly':True})
 return values

def browser_private_paths(home,*,create=False):
 raw=Path(home);home=raw.resolve(strict=True);system=SYSTEM_TMP.resolve(strict=True)
 assert raw.is_absolute()and raw==home and not raw.is_symlink(),'BROWSER_HOME_ALIAS'
 root=home.parent
 assert home.name=='home'and root.parent==system and root.name.startswith('pqm-v330-home-')and not root.is_symlink(),'BROWSER_OWN_PRIVATE_HOME'
 tmp=home/'tmp'
 for p in(root,home):
  assert p.is_dir()and not p.is_symlink()and p.resolve()==p,'BROWSER_PRIVATE_DIRECTORY'
  if os.name=='posix':assert p.stat().st_uid==p.stat().st_gid==10001 and p.stat().st_mode&0o777==0o700,'BROWSER_PRIVATE_OWNERSHIP'
 assert not tmp.is_symlink(),'BROWSER_PRIVATE_TMP_ALIAS'
 if create:tmp.mkdir(mode=0o700,exist_ok=True)
 assert tmp.is_dir()and tmp.resolve()==tmp,'BROWSER_PRIVATE_TMP'
 if os.name=='posix':assert tmp.stat().st_uid==tmp.stat().st_gid==10001 and tmp.stat().st_mode&0o777==0o700,'BROWSER_PRIVATE_TMP_OWNERSHIP'
 return home,tmp

def browser_environment(before,home):
 owner,parent=root_owner();assert parent['phase']=='resource-browser'and parent['role']=='browser'and parent['case']['id']=='r2-first-preview-10000-reg50000','BROWSER_PARENT_CONTEXT'
 home,tmp=browser_private_paths(home,create=True)
 env=dict(before);env.update(HOME=str(home),TMPDIR=str(tmp),TMP=str(tmp),TEMP=str(tmp))
 assert {k:v for k,v in env.items()if k not in('HOME','TMPDIR','TMP','TEMP')}=={k:v for k,v in before.items()if k not in('HOME','TMPDIR','TMP','TEMP')},'BROWSER_UNRELATED_ENVIRONMENT'
 return env
def bind(base,role):
 owner,parent=root_owner();base,job,tmp=paths(base,role)
 if role in('worker','readback'):
  expected=environment(base,role)
  for key in('PQM_V330_JOB_HOME','PQM_V330_R2_OWNER_EVIDENCE','TMP','TEMP','TMPDIR'):
   assert os.environ.get(key)==expected[key],('MISSING_OR_FOREIGN_JOB_BINDING',role,key)
 else:
  expected_phase='resource-preview-backend'if role=='preview-backend'else role
  assert parent['phase']==expected_phase,'WRONG_RESOURCE_PARENT_PHASE'
  os.environ.update(PQM_V330_JOB_HOME=str(job),PQM_V330_R2_OWNER_EVIDENCE=str(job/'owner-evidence'))
  if role=='resource-browser':
   home,tmp=browser_private_paths(os.environ['HOME'])
   assert all(os.environ.get(k)==str(tmp)for k in('TMPDIR','TMP','TEMP')),'BROWSER_TMP_ENVIRONMENT'
  else:os.environ.update(TMP=str(tmp),TEMP=str(tmp),TMPDIR=str(tmp))
 tempfile.tempdir=None
 proof={'owner':owner,'phase':parent['phase'],'role':role,'base':str(base),'jobHome':str(job),'tmp':str(tmp),'ownerEvidence':str(job/'owner-evidence'),'pid':os.getpid(),'syntheticOnly':True}
 receipt=job/'CONTEXT.json'
 if receipt.exists():assert read(receipt)==proof,'JOB_CONTEXT_REUSE'
 else:save(receipt,proof)
 return proof
def readback(base):
 proof=bind(base,'readback');base=Path(base).resolve();ready=read(base/'READY.json');killed=read(base/'KILLED.json')
 assert ready['ownerContext']['owner']==proof['owner']and ready['ownerContext']['role']=='worker'
 assert ready['ownerContext']['jobHome']==str(base/'job/worker')
 case=read(base/'context.json');assert (ready['mode'],ready['kind'])==(case['mode'],case['kind'])and ready['pid']==ready['ownerContext']['pid'],'WRONG_READY_CASE_OR_PID'
 assert killed['pid']==ready['pid']and type(killed['exitCode'])is int and killed['exitCode']==-9
 assert killed['readySHA256']==hashlib.sha256((base/'READY.json').read_bytes()).hexdigest()
 assert proof['pid']!=ready['pid'],'READBACK_MUST_BE_FRESH_PROCESS'
 database=Path(ready['database']).resolve(strict=True)
 assert not Path(ready['database']).is_symlink()and database.is_relative_to(base/'tmp/worker'),'FOREIGN_WORKER_DATABASE'
 return proof
def require_context():
 home=Path(os.environ['PQM_V330_JOB_HOME']).resolve(strict=True);proof=read(home/'CONTEXT.json');owner,parent=root_owner()
 assert proof['owner']==owner and proof['phase']==parent['phase']and proof['jobHome']==str(home)and proof['pid']==os.getpid()
 assert home.is_relative_to((EVIDENCE/'gate').resolve())and not home.is_symlink()
 return proof
