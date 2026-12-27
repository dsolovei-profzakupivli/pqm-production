"""Independent sealed completion archive readback. No extraction or live services."""
from pathlib import Path,PurePosixPath
from contextlib import contextmanager
import hashlib,json,tarfile,zipfile
import c1_prior as C
H=Path(__file__).resolve().parent
class Archive:
 def __init__(self,path,metadata,run):
  assert metadata['expired']is False and metadata['workflow_run']['id']==run['id']and metadata['workflow_run']['head_sha']==run['head_sha']and metadata['digest']=='sha256:'+C.sha(path),'REMOTE_CURRENT_PROVIDER_DIGEST'
  self.files={};self.raw={}
  with zipfile.ZipFile(path)as z:
   assert len(z.namelist())==3 and set(z.namelist())=={'evidence.tar.gz','evidence.tar.gz.sha256','export-receipt.json'},'REMOTE_EXACT_UPLOAD_ENVELOPE'
   self.receipt=json.loads(z.read('export-receipt.json'));digest=hashlib.sha256()
   with z.open('evidence.tar.gz')as f:
    for b in iter(lambda:f.read(1048576),b''):digest.update(b)
   assert digest.hexdigest()==self.receipt['archiveSHA256']and z.read('evidence.tar.gz.sha256').decode().split()==[digest.hexdigest(),'evidence.tar.gz'],'REMOTE_TAR_HASH'
   with z.open('evidence.tar.gz')as f,tarfile.open(fileobj=f,mode='r|gz')as t:
    for m in t:
     n=PurePosixPath(m.name);assert not n.is_absolute()and '..'not in n.parts and n.parts and n.parts[0]=='evidence'and not m.issym()and not m.islnk(),'REMOTE_ARCHIVE_BOUNDARY'
     if m.isdir():continue
     assert m.isfile()and m.name not in self.files,'REMOTE_ARCHIVE_ALIAS_OR_DUPLICATE'
     digest=hashlib.sha256();size=0;capture=m.name.endswith(('.json','.jsonl','.sha256'));parts=[]
     with t.extractfile(m)as stream:
      for b in iter(lambda:stream.read(1048576),b''):
       size+=len(b);digest.update(b)
       if capture:assert size<=128*1024**2,'REMOTE_RECEIPT_SIZE';parts.append(b)
     assert size==m.size;self.files[m.name]={'bytes':size,'sha256':digest.hexdigest()}
     if capture:self.raw[m.name]=b''.join(parts)
  manifest=self.j('MANIFEST.json');expected={'evidence/'+r['path']:r for r in manifest['files']};assert len(expected)==len(manifest['files'])==self.receipt['members'],'REMOTE_MANIFEST_COUNT'
  assert set(self.files)==set(expected)|{'evidence/MANIFEST.json','evidence/SEAL.sha256'}and self.files['evidence/MANIFEST.json']['sha256']==self.receipt['manifestSHA256']and self.raw['evidence/SEAL.sha256'].decode().split()==[self.receipt['manifestSHA256'],'MANIFEST.json'],'REMOTE_CLOSURE_SEAL'
  for n,r in expected.items():assert self.files[n]=={'bytes':r['bytes'],'sha256':r['sha256']},('REMOTE_MEMBER_BYTES',n)
 def j(self,n):return json.loads(self.raw['evidence/'+n])

@contextmanager
def view(e):
 import r2_runtime as R
 root=Path('/__pqm_c1_current_archive_view__').resolve();original=R.load
 def reader(path):
  p=Path(path).resolve()
  return e.j(p.relative_to(root).as_posix())if p.is_relative_to(root)else original(path)
 R.load=reader
 try:yield root,lambda p:e.raw['evidence/'+Path(p).resolve().relative_to(root).as_posix()].decode('utf8')
 finally:R.load=original

def external(e,phase,owner,execution):
 prefix='containers/'+phase+'/';b=e.j(prefix+'container-inspect-always.json')[0];a=e.j(prefix+'container-inspect-always-after-logs.json')[0];state=e.j(prefix+'EXTERNAL-RESULT.json');logs=e.j(prefix+'container-always-retrieval.json')
 from validation.v330_ci_driver_v4 import identity
 assert identity(b)==identity(a)==state['containerIdentity']and state['containerId']==a['Id']and a['Name'].lstrip('/')==state['container'],'REMOTE_FRESH_CONTAINER_ID'
 assert state['status']==state['executionStatus']==state['collectionStatus']=='PASS'and state['OOMKilled']is False,'REMOTE_FRESH_EXTERNAL'
 for n in('waitExitCode','containerExitCode'):C.integer0(state[n])
 for info in(b,a):
  C.integer0(info['State']['ExitCode']);assert info['State']['OOMKilled']is False and info['State']['Running']is False and info['Config']['User']=='10001:10001'and info['Config']['Image']==owner['image']and info['HostConfig']['ReadonlyRootfs']is True,'REMOTE_FRESH_BOUNDARY'
 C.integer0(logs['exitCode']);assert logs['status']=='PASS'and e.files['evidence/'+prefix+logs['logFile']]['sha256']==logs['sha256'],'REMOTE_FRESH_LOGS'
 assert e.j('PHASE-'+phase+'.json')=={'status':'PASS','owner':owner,'external':state},'REMOTE_FRESH_PARENT_BINDING'
 assert e.j(prefix+'CONTEXT.json')['owner']==owner and e.j(prefix+'CONTEXT.json')['phase']==phase,'REMOTE_FRESH_CONTEXT'
 if phase!='resource-preview-backend':
  source=C.policy()['source']|{'files':1496,'identitySHA256':C.policy()['sourceIdentitySHA256']};binding=e.j(prefix+'gate/BINDING.json');assert binding=={'phase':phase,'source':source,'executionSHA256':execution,'owner':owner},'REMOTE_FRESH_EXECUTION_SOURCE'
  assert e.j(prefix+'gate/SOURCE-PRE.json')==e.j(prefix+'gate/SOURCE-POST.json')==source,'REMOTE_FRESH_SOURCE_PRE_POST'
 group=e.j(prefix+'CGROUP-COMPLETION.json');assert group['containerId']==state['containerId']and group['raw']['memory.peak'].strip().isdigit(),'REMOTE_FRESH_CGROUP'
 cfg=C.load(H/'contract.json');profile=cfg['profiles']['target'if phase in('resource-flow','resource-category','resource-preview-backend')else'browser'if phase=='resource-browser'else'technical'];memory=int(profile['memory'][:-1])*1024**3;assert group['raw']['memory.max'].strip()==str(memory)and group['raw']['memory.swap.max'].strip()=='0','REMOTE_RESOURCE_MEMORY_SWAP'
 quota,period=group['raw']['cpu.max'].split();assert int(quota)/int(period)==float(profile['cpus']),'REMOTE_RESOURCE_CPU'
 mounts={m['Destination']:m for m in a['Mounts']};wanted={'/candidate','/execution','/work','/evidence','/gate-inputs/closure'}|({'/tmp'}if profile.get('tmp')=='disk-bind'else set());assert len(mounts)==len(a['Mounts'])and set(mounts)==wanted and all(m['Type']=='bind'and m['RW']is(dest in('/work','/evidence','/tmp'))for dest,m in mounts.items()),'REMOTE_EXACT_CURRENT_MOUNTS'
 root=PurePosixPath(mounts['/candidate']['Source']).parent;assert root.name=='pqm-v332-r1-'+owner['run']+'-'+owner['attempt'],'REMOTE_OWNED_CURRENT_ROOT'
 for dest,relative in[('/candidate','source'),('/work','work'),('/evidence','evidence/containers/'+phase),('/gate-inputs/closure','closure')]:assert PurePosixPath(mounts[dest]['Source'])==root/relative,'REMOTE_CURRENT_MOUNT_SOURCE'
 if '/tmp'in mounts:assert PurePosixPath(mounts['/tmp']['Source'])==root/'disk-tmp'/phase,'REMOTE_APPROVED_DISK_TMP'

def retention(e,owner):
 proof=e.j('containers/RETENTION-SELF-CHECK.json');assert proof['status']=='PASS'and proof['image']==owner['image']and len(proof['results'])==4 and {r['scenario']for r in proof['results']}=={'success','fail','kill','oom'},'REMOTE_RETENTION4_INVENTORY'
 for row in proof['results']:
  scenario=row['scenario'];prefix='containers/selfcheck-'+scenario+'/';expected=0 if scenario=='success'else 7 if scenario=='fail'else 137
  assert row['status']=='PASS','REMOTE_RETENTION_STATUS';inspect=e.j(prefix+'container-inspect-always-after-logs.json')[0];state=inspect['State'];assert type(state['ExitCode'])is int and state['ExitCode']==expected and state['OOMKilled']is(scenario=='oom')and state['Running']is False and inspect['Config']['User']=='10001:10001'and inspect['Config']['Image']==owner['image'],'REMOTE_RETENTION_EXIT_UID_IMAGE'
  assert inspect['HostConfig']['ReadonlyRootfs']is True and inspect['HostConfig']['NetworkMode']=='none','REMOTE_RETENTION_ISOLATION'
  mounts={m['Destination']:m for m in inspect['Mounts']};assert set(mounts)=={'/evidence','/gate-inputs/closure'}and mounts['/evidence']['RW']is True and mounts['/gate-inputs/closure']['RW']is False,'REMOTE_RETENTION_PERSISTENT_EVIDENCE'
  root=PurePosixPath(mounts['/evidence']['Source']);assert root.name=='selfcheck-'+scenario and root.parent.parent.parent.name=='pqm-v332-r1-'+owner['run']+'-'+owner['attempt'],'REMOTE_RETENTION_OWNED_ROOT'
  probe=e.j(prefix+'probe/PROBE-MANIFEST.json');assert probe['uid']==10001 and probe['fixtureOnly']is True and {r['path']for r in probe['files']}=={'outcomes.json','resources.json','probe.log','screenshot.png'}and e.j(prefix+'probe/READY.json')['ready']is True,'REMOTE_RETENTION_PROBE'
  for r in probe['files']:assert e.files['evidence/'+prefix+'probe/'+r['path']]=={'bytes':r['bytes'],'sha256':r['sha256']},'REMOTE_RETENTION_PROBE_BYTES'
 return {'status':'PASS_ACTUAL_RETENTION4_RECEIPTS','scenarios':4}

def check(e,prior,owner,execution):
 from c1_completion import aggregate,key_rows,T1_ID
 assert e.receipt['status']=='PASS'and e.receipt['owner']==e.j('MANIFEST.json')['owner']==e.j('original-run-root/OWNER.json')==owner,'REMOTE_CURRENT_EXPORT_OWNER_PASS'
 verdict=e.j('PREUPLOAD-VERDICT.json');assert verdict['status']=='PASS'and verdict['type']=='C1_COMPLETION_PREUPLOAD_V1'and verdict['owner']==owner,'REMOTE_TYPED_COMPLETION'
 admission=e.j('C1-PRIOR.json');assert admission['proof']==prior and admission['currentOwner']==owner and admission['executionSHA256']==execution and admission['policySHA256']==C.sha(H/'c1-policy.json')and admission['freshFullProviderReadback']['performed']is True and admission['freshFullProviderReadback']['downloadedFullArchive']is True,'REMOTE_C1_ORIGIN_BRIDGE'
 p=C.policy();source=p['source']|{'files':1496,'identitySHA256':p['sourceIdentitySHA256']};assert owner['source']==p['source']and owner['image']==p['image']['image']and e.j('SOURCE-PRE.json')==source,'REMOTE_FROZEN_SOURCE'
 assert e.j('PLATFORM-PREFLIGHT.json')['status']=='PASS'and e.j('PLATFORM-PREFLIGHT.json')['owner']==owner and e.j('PHASE-prepare.json')['owner']==owner and e.j('PHASE-retention.json')=={'status':'PASS','owner':owner},'REMOTE_FRESH_PLATFORM_PREPARE_RETENTION'
 cleanup=e.j('host/CLEANUP.json');assert cleanup=={'status':'PASS','errors':[],'primaryStatusesUnchanged':True,'source':source}and e.j('host/ALWAYS.json')['status']=='PASS','REMOTE_FRESH_CLEANUP_COLLECTION'
 image=e.j('host/IMAGE.json');assert image['status']=='PASS'and image['owner']==owner and image['runtime']==p['image']and image['inspect']['Id']==p['image']['configDigest'],'REMOTE_FRESH_IMAGE'
 retention(e,owner)
 phases=C.load(H/'phase-ids.json');fresh=[]
 from validation.v330_gate_accounting_v3 import actual
 import v332_execution as V
 from c1_runtime import verify as t1_verify,verify_home
 with view(e)as(root,read_text):
  for phase in p['freshPhases']+['resource-preview-backend']:
   external(e,phase,owner,execution)
   if phase in('browser','browser-extra','browser-parent'):
    folder=root/'containers'/phase;verify_home(folder,owner,read_text=read_text)
    ids=[T1_ID]if phase=='browser'else phases[phase];gate='containers/'+phase+'/gate/';plan=e.j(gate+'PLAN.json');parent=e.j(gate+'GATE-RESULT.json');assert plan['strictLinux']is True and plan['phase']==phase and [(r['name'],r['expected'],r['relativeResult'])for r in plan['jobs']]==[('r2-'+phase,ids,'phase-outcomes.json')],'REMOTE_FRESH_EXACT_PLAN'
    actual(e.j(gate+'phase-outcomes.json'),ids,0);assert parent['status']=='PASS'and parent['sourceUnchanged']is True and len(parent['jobs'])==1,'REMOTE_FRESH_GATE_PARENT';job=parent['jobs'][0];C.integer0(job['exitCode']);assert job['status']=='PASS'and all(job[k]==plan['jobs'][0][k]for k in('name','kind','expected','relativeResult')),'REMOTE_FRESH_CHILD'
    if phase=='browser':t1_verify(folder/'gate',owner)
    else:
     rows=e.j(gate+'NATIVE-INDEX.json');assert [r['name']for r in rows]==V.spec()['nativeNames'][phase],'REMOTE_FRESH_NATIVE_INVENTORY'
     for row in rows:
      relative=PurePosixPath(row['path']);assert not relative.is_absolute()and '..'not in relative.parts and relative==PurePosixPath('native')/row['name'],'REMOTE_FRESH_NATIVE_PATH'
      report=e.j(gate+str(relative)+'/results.json');assert report['sourceBinding']=={r['path']:r['sha256']for r in C.load(H/'source-identity.json')['productEntries']+C.load(H/'source-identity.json')['validationEntries']},'REMOTE_NATIVE_SOURCE_BINDING'
      V.checks(report,V.spec()[row['kind']][row['mode']])
     if phase=='browser-parent':
      ui=e.j(gate+'phase-outcomes.json')['currentUIApplicability'];assert ui['type']=='V332_EXACT_CURRENT_UI_REQUIREMENTS_V2'and ui['source']==owner['source']and ui['unchangedOriginalPASS']==86 and ui['currentRequirementPASS']==14 and ui['normativeParentSlots']==100 and ui['retiredOriginalPASS']is False,'REMOTE_UI14_ACCOUNTING'
    fresh.extend(dict(r,status='PASS',origin='FRESH_ACTUAL_PASS',owner=owner,receipt=gate+'phase-outcomes.json',receiptSHA256=e.files['evidence/'+gate+'phase-outcomes.json']['sha256'])for r in key_rows(ids))
  union=aggregate(prior,fresh,current_owner=owner);assert verdict['current495']==union and verdict['RC1']['historical495']==union,'REMOTE_EXACT495_ORIGIN_LEDGER'
  from rc1_gate import accounting
  rc1=verdict['RC1'];counts=accounting(rc1['outcomes'],rc1['informational']);assert counts['testsRun']==35 and counts['informationalCount']==2 and rc1['evidenceOutcome']==rc1['executionOutcome']==rc1['collectionOutcome']==rc1['retentionOutcome']=='PASS','REMOTE_RC1_UNCHANGED_ACCOUNTING'
  for name in('resource-flow','resource-category','resource-browser'):
   scenario=e.j('containers/'+name+'/gate/scenario.json');assert scenario['status']=='PASS'and scenario['id']==name,'REMOTE_RESOURCE_SCENARIOS'
  assert e.j('host/BROWSER-LIFECYCLE.json')['backendThreadStopped']is True,'REMOTE_RESOURCE_LIFECYCLE'
 # All bytes are independently hashed above. Original current post-upload final
 # and provider SUCCESS are checked separately by the external operational reader.
 return {'status':'PASS_C1_SEALED_COMPLETION_READBACK','current495':union,'members':e.receipt['members'],'originalPriorCI':'FAILURE_PRESERVED','all495Fresh':False,'newLinuxVerdictRequiresOriginalCurrentFinalAndProviderSuccess':True}
