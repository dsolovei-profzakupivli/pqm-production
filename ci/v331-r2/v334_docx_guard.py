"""Mandatory native controls of the owned synthetic DOCX initializer, not Product tests."""
from pathlib import Path,PurePosixPath
from types import SimpleNamespace
import hashlib,json,os,shutil,stat,sys,tempfile,traceback
import r2_runtime as R
from v334_reg08_common import H,load,sha
VERSION='V334_OWNED_DOCX_INITIALIZER_NATIVE_V1'
IDS=['normal-owned-regular','readonly-owned-scoped-write','foreign-root','foreign-target','foreign-owner','non-regular','hardlink','symlink','dangling-symlink']
ERRORS={k:('REG08_SYNTHETIC_TEMPLATE_ROOT'if k in ('foreign-root','foreign-target')else'REG08_SYNTHETIC_TEMPLATE_OWNER'if k=='foreign-owner'else'REG08_SYNTHETIC_TEMPLATE_FILE')for k in IDS[2:]}
def snapshot(root):
 root=Path(root);rows=[]
 for p in sorted(root.rglob('*')):
  s=p.lstat();r={'path':p.relative_to(root).as_posix(),'uid':s.st_uid,'gid':s.st_gid,'mode':s.st_mode&0o777,'nlink':s.st_nlink,'kind':'link'if stat.S_ISLNK(s.st_mode)else'file'if stat.S_ISREG(s.st_mode)else'directory'if stat.S_ISDIR(s.st_mode)else'other'}
  if r['kind']=='file':r['sha256']=sha(p);r['bytes']=s.st_size
  if r['kind']=='link':r['link']=os.readlink(p)
  rows.append(r)
 return rows
def binding(owner,execution,source):
 return {'owner':owner,'source':source,'executionSHA256':execution,'lane':'reg0814','platform':sys.platform,'uid':os.getuid(),'gid':os.getgid(),'PID':os.getpid(),'PPID':os.getppid(),'producerSHA256':sha(H/'v334_docx_guard.py'),'initializerSHA256':sha(H/'v334_documents.py'),'manifestSHA256':sha(H/'reg0814/documents/manifest.json')}
def produce(out,owner,execution,source):
 from v334_documents import inputs
 assert sys.platform.startswith('linux')and os.getuid()==os.getgid()==10001,'DOCX_GUARD_NATIVE_LINUX_UNPRIVILEGED'
 assert owner['lane']=='reg0814'
 out=Path(out);out.mkdir(parents=True,exist_ok=True)
 manifest=load(H/'reg0814/documents/manifest.json');fixtures=manifest['fixtures'];originals={r['key']:H/'reg0814/documents'/(r['key']+'.docx')for r in fixtures}
 original_before={k:sha(p)for k,p in originals.items()};assert original_before=={r['key']:r['sha256']for r in fixtures}
 assert os.statvfs(H).f_flag&os.ST_RDONLY,'DOCX_GUARD_IMMUTABLE_EXECUTION_MOUNT'
 packet={'version':VERSION,'status':'STARTED','binding':binding(owner,execution,source),'cases':[],'actualNative':True,'modelNegatives':False,'executionMountReadOnly':True}
 R.save(out/'RESULT.json',packet)
 temporary=Path(tempfile.mkdtemp(prefix='v334-owned-docx-'));temporary.chmod(0o700);assert temporary.stat().st_uid==os.getuid()and temporary.stat().st_gid==os.getgid()
 packet['ownedRoot']=str(temporary);packet['ownedRootUID']=temporary.stat().st_uid;packet['ownedRootGID']=temporary.stat().st_gid
 oldenv=os.environ.get('PQM_APPLICATION_PROTOCOL_TEMPLATE')
 try:
  for id in IDS:
   case=temporary/id;case.mkdir(mode=0o700);targets={k:case/(k+'.docx')for k in originals};first=fixtures[0]['key'];target=targets[first]
   for k,p in targets.items():p.write_bytes(b'OWNED PRE-INIT '+k.encode());p.chmod(0o600)
   db=case/'owned.sqlite3'
   if id=='readonly-owned-scoped-write':
    for p in targets.values():p.chmod(0o444)
   elif id=='foreign-root':db=case/'different-root/owned.sqlite3'
   elif id=='foreign-target':
    foreign=temporary/('foreign-target-'+first+'.docx');foreign.write_bytes(b'UNTOUCHED FOREIGN TARGET');foreign.chmod(0o600);targets[first]=foreign
   elif id=='foreign-owner':
    targets[first]=originals[first];db=originals[first].parent/'never-created.sqlite3';assert originals[first].lstat().st_uid!=os.geteuid() and originals[first].lstat().st_nlink==1,'DOCX_GUARD_FOREIGN_OWNED_READONLY_PROBE_PREREQUISITE'
   elif id=='non-regular':target.unlink();target.mkdir(mode=0o700)
   elif id=='hardlink':os.link(target,case/'second-link.docx')
   elif id in ('symlink','dangling-symlink'):
    target.unlink();target.symlink_to(case/('not-present.docx'if id=='dangling-symlink'else fixtures[1]['key']+'.docx'))
   before=snapshot(temporary);ts=targets[first].lstat();observed={'path':str(targets[first]),'uid':ts.st_uid,'gid':ts.st_gid,'mode':ts.st_mode&0o777,'nlink':ts.st_nlink,'regular':stat.S_ISREG(ts.st_mode),'symlink':stat.S_ISLNK(ts.st_mode),'resolvedInDBRoot':targets[first].resolve().is_relative_to(db.parent.resolve())}
   value=None;error=None
   try:value=inputs(SimpleNamespace(DB_PATH=str(db),TEMPLATES={k:str(p)for k,p in targets.items()}))
   except AssertionError as e:error=str(e)
   finally:
    if oldenv is None:os.environ.pop('PQM_APPLICATION_PROTOCOL_TEMPLATE',None)
    else:os.environ['PQM_APPLICATION_PROTOCOL_TEMPLATE']=oldenv
   after=snapshot(temporary)
   result={'id':id,'status':'PASS','target':observed,'before':before,'after':after,'actualException':error,'installed':value,'accepted':error is None}
   if id in IDS[:2]:
    assert error is None and value==[{'key':r['key'],'sha256':r['sha256']}for r in fixtures]
    for p in targets.values():assert p.stat().st_uid==p.stat().st_gid==10001 and p.stat().st_mode&0o777==0o600
   else:assert error==ERRORS[id]and value is None and before==after,('DOCX_GUARD_REFUSAL',id,error)
   assert {k:sha(p)for k,p in originals.items()}==original_before,'DOCX_GUARD_IMMUTABLE_TEMPLATE_CHANGED'
   packet['cases'].append(result);R.save(out/'RESULT.json',packet)
  assert R.source()==source,'DOCX_GUARD_SOURCE_CHANGED'
  packet.update(status='PASS',immutableTemplatesBefore=original_before,immutableTemplatesAfter={k:sha(p)for k,p in originals.items()},sourceAfter=source,noWritesOutsideOwnedRoot=True)
 finally:
  # Only this producer's owned directory; no chown, root, global chmod or external cleanup.
  for p in temporary.rglob('*'):
   if not p.is_symlink()and p.is_file()and p.stat().st_uid==os.getuid():p.chmod(0o600)
  shutil.rmtree(temporary);packet['cleanup']={'ownedRootRemoved':not temporary.exists(),'PID':os.getpid()};R.save(out/'RESULT.json',packet)
 return packet
def _posix(value,absolute=False):
 assert type(value)is str and value and '\\'not in value,'DOCX_GUARD_POSIX_PATH'
 path=PurePosixPath(value)
 assert path.is_absolute()is absolute and str(path)==value and '..'not in path.parts,'DOCX_GUARD_POSIX_PATH'
 parts=path.parts[1:]if absolute else path.parts
 assert parts and all(part not in ('.','..')and all(c.isascii()and(c.isalnum()or c in '._-')for c in part)for part in parts),'DOCX_GUARD_POSIX_PATH'
 return path

def _snapshots(rows,allowed):
 assert type(rows)is list and rows,'DOCX_GUARD_SNAPSHOT_SCHEMA'
 result={};base={'path','uid','gid','mode','nlink','kind'}
 for entry in rows:
  assert type(entry)is dict,'DOCX_GUARD_SNAPSHOT_SCHEMA'
  path=_posix(entry['path']);kind=entry['kind']
  assert str(path)in allowed and str(path)not in result,'DOCX_GUARD_SNAPSHOT_PATH_BINDING'
  assert kind in ('file','directory','link','other'),'DOCX_GUARD_SNAPSHOT_TYPE'
  assert set(entry)==base|({'sha256','bytes'}if kind=='file'else{'link'}if kind=='link'else set()),'DOCX_GUARD_SNAPSHOT_SCHEMA'
  assert all(type(entry[k])is int and entry[k]>=0 for k in ('uid','gid','mode','nlink')),'DOCX_GUARD_SNAPSHOT_TYPED_STAT'
  assert entry['uid']==entry['gid']==10001 and entry['mode']<=0o777 and entry['nlink']>=1,'DOCX_GUARD_OWNED_SNAPSHOT'
  if kind=='file':
   assert type(entry['bytes'])is int and entry['bytes']>=0 and type(entry['sha256'])is str and len(entry['sha256'])==64 and all(c in '0123456789abcdef'for c in entry['sha256']),'DOCX_GUARD_SNAPSHOT_FILE'
  if kind=='link':_posix(entry['link'],True)
  result[str(path)]=entry
 for name in result:
  parent=str(PurePosixPath(name).parent)
  if parent!='.':assert parent in result and result[parent]['kind']=='directory','DOCX_GUARD_SNAPSHOT_PARENT'
 return result

def _case_snapshots(row,root,fixtures,allowed):
 id=row['id'];target=row['target'];first=fixtures[0]['key'];name=id+'/'+first+'.docx'
 assert set(target)=={'path','uid','gid','mode','nlink','regular','symlink','resolvedInDBRoot'},'DOCX_GUARD_TARGET_SCHEMA'
 assert all(type(target[k])is int and target[k]>=0 for k in ('uid','gid','mode','nlink'))and target['mode']<=0o777 and target['nlink']>=1,'DOCX_GUARD_TARGET_TYPED_STAT'
 assert all(type(target[k])is bool for k in ('regular','symlink','resolvedInDBRoot'))and not(target['regular']and target['symlink']),'DOCX_GUARD_TARGET_TYPE'
 expected=(PurePosixPath('/execution/reg0814/documents')/(first+'.docx')if id=='foreign-owner'else root/('foreign-target-'+first+'.docx')if id=='foreign-target'else root/name)
 assert _posix(target['path'],True)==expected,'DOCX_GUARD_EXACT_TARGET_BINDING'
 before=_snapshots(row['before'],allowed);after=_snapshots(row['after'],allowed)
 assert id in before and id in after,'DOCX_GUARD_CASE_DIRECTORY'
 for snapshot in (before,after):
  assert snapshot[id]['kind']=='directory'and snapshot[id]['mode']==0o700,'DOCX_GUARD_CASE_DIRECTORY'
  for fixture in fixtures:assert id+'/'+fixture['key']+'.docx'in snapshot,'DOCX_GUARD_CASE_TARGET_PRESENCE'
 if id!='foreign-owner':
  relative=str(expected.relative_to(root));assert relative in before and relative in after,'DOCX_GUARD_TARGET_PRESENCE'
  entry=before[relative]
  assert all(target[k]==entry[k]for k in ('uid','gid','mode','nlink'))and target['regular']is(entry['kind']=='file')and target['symlink']is(entry['kind']=='link'),'DOCX_GUARD_TARGET_SNAPSHOT_CORRELATION'
 if id in IDS[:2]:
  assert row['accepted']is True and row['actualException']is None and row['installed']==[{'key':x['key'],'sha256':x['sha256']}for x in fixtures]
  assert target['regular']is True and target['symlink']is False and target['nlink']==1 and target['resolvedInDBRoot']is True
 else:
  assert row['accepted']is False and row['actualException']==ERRORS[id]and row['installed']is None and row['before']==row['after'],'DOCX_GUARD_REFUSAL_EVIDENCE'
  assert target['resolvedInDBRoot']is(id not in ('foreign-root','foreign-target'))
 if id=='foreign-owner':
  # This exact immutable target is outside ownedRoot; it must NOT be invented
  # as an owned snapshot entry. Module/manifest hashes and RO mount are pinned.
  assert target['uid']!=10001 and target['regular']is True and target['symlink']is False and target['nlink']==1,'DOCX_GUARD_FOREIGN_OWNER_PROBE'
 else:assert target['uid']==target['gid']==10001
 for fixture in fixtures:
  path=id+'/'+fixture['key']+'.docx';entry=before[path];seed=b'OWNED PRE-INIT '+fixture['key'].encode()
  if path==name and id=='non-regular':
   assert entry['kind']=='directory'and entry['mode']==0o700,'DOCX_GUARD_NONREGULAR_WITNESS'
   continue
  if path==name and id in ('symlink','dangling-symlink'):
   witness=id+'/not-present.docx'if id=='dangling-symlink'else id+'/'+fixtures[1]['key']+'.docx'
   assert entry['kind']=='link'and entry['mode']==0o777 and entry['nlink']==1 and _posix(entry['link'],True)==root/witness,'DOCX_GUARD_LINK_WITNESS'
   assert (witness not in before and witness not in after)if id=='dangling-symlink'else(witness in before and before[witness]['kind']=='file'and witness in after),'DOCX_GUARD_LINK_EXISTENCE'
   continue
  assert entry['kind']=='file'and entry['mode']==(0o444 if id==IDS[1]else 0o600)and entry['nlink']==(2 if id=='hardlink'and path==name else 1),'DOCX_GUARD_BEFORE_TRANSITION'
  assert entry['sha256']==hashlib.sha256(seed).hexdigest()and entry['bytes']==len(seed),'DOCX_GUARD_BEFORE_BYTES'
  if id in IDS[:2]:
   final=after[path];assert final['kind']=='file'and final['nlink']==1 and final['mode']==0o600 and final['sha256']==fixture['sha256']and final['bytes']==fixture['bytes'],'DOCX_GUARD_AFTER_TRANSITION'
 if id=='foreign-target':
  entry=before['foreign-target-'+first+'.docx'];seed=b'UNTOUCHED FOREIGN TARGET'
  assert entry['kind']=='file'and entry['nlink']==1 and entry['mode']==0o600 and entry['bytes']==len(seed)and entry['sha256']==hashlib.sha256(seed).hexdigest(),'DOCX_GUARD_FOREIGN_TARGET_WITNESS'
 if id=='hardlink':
  witness=id+'/second-link.docx';assert witness in before and witness in after,'DOCX_GUARD_HARDLINK_WITNESS'
  for snapshot in (before,after):assert {k:v for k,v in snapshot[name].items()if k!='path'}=={k:v for k,v in snapshot[witness].items()if k!='path'},'DOCX_GUARD_HARDLINK_CORRELATION'
 if id in IDS[:2]:
  writable={id+'/'+x['key']+'.docx'for x in fixtures}
  assert [x for x in row['before']if x['path']not in writable]==[x for x in row['after']if x['path']not in writable],'DOCX_GUARD_WRITE_CONFINEMENT'
 return before,after

def verify_packet(packet,owner,execution,source):
 assert packet['version']==VERSION and packet['status']=='PASS'and packet['actualNative']is True and packet['modelNegatives']is False,'DOCX_GUARD_ACTUAL_NATIVE_PACKET'
 assert packet['executionMountReadOnly']is True,'DOCX_GUARD_IMMUTABLE_EXECUTION_MOUNT'
 b=packet['binding'];assert b['owner']==owner and owner['lane']=='reg0814'and b['source']==source and b['executionSHA256']==execution and b['lane']=='reg0814','DOCX_GUARD_BINDING'
 assert b['platform'].startswith('linux')and type(b['uid'])is int and b['uid']==b['gid']==10001 and type(b['PID'])is int and b['PID']>1 and type(b['PPID'])is int and b['PPID']>0,'DOCX_GUARD_NATIVE_IDENTITY'
 assert b['producerSHA256']==sha(H/'v334_docx_guard.py')and b['initializerSHA256']==sha(H/'v334_documents.py')and b['manifestSHA256']==sha(H/'reg0814/documents/manifest.json'),'DOCX_GUARD_MODULE_PIN'
 root=_posix(packet['ownedRoot'],True);assert packet['ownedRootUID']==packet['ownedRootGID']==10001 and root.parent==PurePosixPath('/evidence/gate/owned-docx-guard/tmp')and root.name.startswith('v334-owned-docx-'),'DOCX_GUARD_OWNED_ROOT'
 assert packet['sourceAfter']==source and packet['noWritesOutsideOwnedRoot']is True and packet['cleanup']=={'ownedRootRemoved':True,'PID':b['PID']},'DOCX_GUARD_POSTIDENTITY_CLEANUP'
 fixtures=load(H/'reg0814/documents/manifest.json')['fixtures'];expected={r['key']:r['sha256']for r in fixtures}
 assert packet['immutableTemplatesBefore']==packet['immutableTemplatesAfter']==expected,'DOCX_GUARD_IMMUTABLE_INPUTS'
 rows=packet['cases'];assert [r['id']for r in rows]==IDS,'DOCX_GUARD_EXACT_MANDATORY_INVENTORY'
 allowed={id for id in IDS}|{id+'/'+x['key']+'.docx'for id in IDS for x in fixtures}|{'hardlink/second-link.docx','foreign-target-'+fixtures[0]['key']+'.docx'}
 previous={}
 for r in rows:
  assert r['status']=='PASS'and type(r['accepted'])is bool
  before,after=_case_snapshots(r,root,fixtures,allowed)
  assert all(before.get(name)==entry for name,entry in previous.items()),'DOCX_GUARD_SNAPSHOT_CONTINUITY'
  added={r['id']}|{r['id']+'/'+x['key']+'.docx'for x in fixtures}
  if r['id']=='hardlink':added.add('hardlink/second-link.docx')
  if r['id']=='foreign-target':added.add('foreign-target-'+fixtures[0]['key']+'.docx')
  assert set(before)==set(previous)|added and set(after)==set(before),'DOCX_GUARD_CASE_INVENTORY'
  previous=after
 return True
def verify_linux_receipt(folder,owner,execution,source):
 folder=Path(folder)/'owned-docx-guard';p=folder/'RESULT.json';packet=load(p);verify_packet(packet,owner,execution,source)
 return verify_receipt(packet,load(folder/'launch/PROCESS.json'),sha(p),owner,execution,source)
def verify_receipt(packet,process,digest,owner,execution,source):
 verify_packet(packet,owner,execution,source)
 assert type(process['exitCode'])is int and process['exitCode']==0 and process['source']==owner['source']and process['argv']==['/execution/v334_docx_guard.py','/evidence/gate/owned-docx-guard'],'DOCX_GUARD_ACTUAL_CHILD'
 return {'path':'owned-docx-guard/RESULT.json','sha256':digest,'version':VERSION,'nativeControls':len(IDS),'IDs':IDS,'source':source,'owner':owner,'executionSHA256':execution}
def run_linux(folder):
 from v334_reg0814 import private
 out=Path(folder)/'owned-docx-guard';env=private(out)
 R.command([R.HERE/'v334_docx_guard.py',out],out/'launch',R.CFG['deadlines']['methodJob'],env=env)
 return verify_linux_receipt(folder,R.load('/work/OWNER.json'),R.sha(R.HERE/'execution-manifest.json'),R.source())
if __name__=='__main__':
 assert sys.platform.startswith('linux')and os.getuid()==os.getgid()==10001
 sys.path[:0]=[str(R.C)];out=Path(sys.argv[1]);assert out==Path('/evidence/gate/owned-docx-guard')
 src=R.source();owner=R.load('/work/OWNER.json');execution=R.sha(R.HERE/'execution-manifest.json')
 try:verify_packet(produce(out,owner,execution,src),owner,execution,src)
 except BaseException:R.save(out/'FAILURE.json',{'status':'FAIL','traceback':traceback.format_exc()});raise
