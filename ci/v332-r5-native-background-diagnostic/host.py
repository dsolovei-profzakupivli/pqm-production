"""One diagnostic container, source-only preparation and persistent collection.

Uses unchanged release source/exec/image bindings. No release Gate phases.
"""
from pathlib import Path
import argparse,base64,hashlib,json,os,re,shutil,subprocess,sys,time,traceback
HERE=Path(__file__).resolve().parent;CFG=json.loads((HERE/'contract.json').read_bytes());H=HERE.parent/'v331-r2'
sys.dont_write_bytecode=True;sys.path.insert(0,str(H));import r2_host as Stock
def load(p):return json.loads(Path(p).read_bytes())
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def save(p,d):Stock.save(p,d)
def owner():return Stock.current(None)
def inspect_evidence(info):
 return {**{k:info[k]for k in('Id','Name','Created','State')if k in info},'Config':{k:info.get('Config',{})[k]for k in('Image','User','WorkingDir','Entrypoint','Cmd')if k in info.get('Config',{})},'HostConfig':{k:info.get('HostConfig',{})[k]for k in('ReadonlyRootfs','NetworkMode','Memory','MemorySwap','NanoCpus','ShmSize','Tmpfs')if k in info.get('HostConfig',{})},'Mounts':[{k:m[k]for k in('Type','Source','Destination','RW')if k in m}for m in info.get('Mounts',[])],'environmentCollected':False}
def root_check(root):
 raw=Path(root);root=raw.resolve(strict=True);allowed=Path(os.environ['RUNNER_TEMP']).resolve(strict=True)
 assert sys.platform.startswith('linux')and os.geteuid()==0
 assert raw.is_absolute()and raw==root and root.parent==allowed and not root.is_symlink()
 assert root.name=='pqm-v332-r5-native-'+os.environ['GITHUB_RUN_ID']+'-'+os.environ['GITHUB_RUN_ATTEMPT']
 assert load(root/'OWNER.json')==owner(),'CURRENT_DIAGNOSTIC_OWNER'
 for p in root.rglob('*'):assert not p.is_symlink(),'DIAGNOSTIC_ALIAS'
 return root
def payload_check():
 m=load(HERE/'payload-manifest.json');assert sha(HERE/'payload-manifest.json')==os.environ['DIAGNOSTIC_MANIFEST_SHA']
 files={p.relative_to(HERE).as_posix():p for p in HERE.rglob('*')if p.is_file()and p!=HERE/'payload-manifest.json'};assert set(files)=={r['path']for r in m['files']}
 for r in m['files']:assert sha(files[r['path']])==r['sha256']and files[r['path']].stat().st_size==r['bytes']
 Stock.execution(CFG['executionManifestSHA256'])
def call(root,args,*,timeout=120,check=True):
 p=subprocess.run(args,capture_output=True,text=True,timeout=timeout)
 index=root/'evidence/host/commands.jsonl'
 output=json.dumps([inspect_evidence(i)for i in json.loads(p.stdout)])if args[:2]==['docker','inspect']and p.returncode==0 else p.stdout
 with index.open('a',encoding='utf8')as f:f.write(json.dumps({'argv':args,'exitCode':p.returncode,'stdout':output,'stderr':p.stderr})+'\n');f.flush();os.fsync(f.fileno())
 if check and p.returncode:raise RuntimeError('HOST_COMMAND_FAILED:'+args[0])
 return p
def prepare(root):
 root=root_check(root);payload_check();workspace=Path(os.environ['GITHUB_WORKSPACE']);git=Stock.git
 assert git('rev-parse','HEAD').decode().strip()==os.environ['GITHUB_SHA']==os.environ['EXPECTED_CI_SHA']
 assert git('rev-parse','HEAD^{tree}').decode().strip()==os.environ['EXPECTED_CI_TREE']
 assert git('show','-s','--format=%P','HEAD').decode().strip()==CFG['publishedCICommit']
 assert git('rev-parse',CFG['publishedCICommit']+'^{tree}').decode().strip()==CFG['publishedCITree']
 delta=git('diff','--name-status',CFG['publishedCICommit'],'HEAD').decode().splitlines();assert sorted(delta)==sorted('A\t'+n for n in CFG['publicationPaths'])
 assert not any(os.environ.get(k)for k in('DOCKER_HOST','DOCKER_CONTEXT','DOCKER_TLS_VERIFY')),'NO_REMOTE_DOCKER_OVERRIDES'
 assert call(root,['docker','context','show']).stdout.strip()=='default'
 endpoint=json.loads(call(root,['docker','context','inspect','default','--format','{{json .Endpoints.docker.Host}}']).stdout)
 assert endpoint=='unix:///var/run/docker.sock','LOCAL_RUNNER_DOCKER_ONLY'
 platform=json.loads(call(root,['docker','version','--format','{{json .Server}}']).stdout);assert platform['Os']=='linux'and platform['Arch']=='amd64'
 save(root/'evidence/host/PLATFORM.json',{'dockerEndpoint':endpoint,'dockerServer':platform,'probeContainers':0,'installedDependencies':0})
 with(root/'PREPARE-INTENT.json').open('x')as f:json.dump({'owner':owner(),'onePreparation':True},f)
 assert shutil.disk_usage(root).free>=30*1024**3,'EXISTING_HOST_RESERVE_30GIB'
 base=load(H/'source-delta.json');assert base['baseAS']==CFG['sourceBaseAS']
 fetched=subprocess.run(['git','fetch','--filter=blob:none','--no-tags','origin',base['baseAS']],cwd=workspace,env=Stock.git_environment(),capture_output=True)
 save(root/'evidence/host/FETCH.json',{'exitCode':fetched.returncode,'ref':base['baseAS']});assert fetched.returncode==0
 assert git('rev-parse',base['baseAS']+'^{tree}').decode().strip()==base['baseTree']
 rows=[]
 for raw in git('ls-tree','-r','-z',base['baseAS']).split(b'\0'):
  if raw:
   h,n=raw.split(b'\t');mode,kind,oid=h.decode().split();assert kind=='blob'and mode in('100644','100755');rows.append({'path':n.decode(),'mode':mode,'oid':oid})
 assert len(rows)==1452;src=root/'source';src.mkdir()
 raw=subprocess.run(['git','cat-file','--batch'],cwd=workspace,env=Stock.git_environment(),input=('\n'.join(r['oid']for r in rows)+'\n').encode(),capture_output=True,check=True).stdout;at=0
 for r in rows:
  end=raw.index(b'\n',at);oid,kind,size=raw[at:end].decode().split();size=int(size);b=raw[end+1:end+1+size];at=end+2+size
  assert kind=='blob'and oid==r['oid']and hashlib.sha1(b'blob '+str(size).encode()+b'\0'+b).hexdigest()==oid
  p=src/r['path'];assert not Path(r['path']).is_absolute()and '..'not in Path(r['path']).parts and p.resolve().is_relative_to(src)
  p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(b);p.chmod(0o755 if r['mode']=='100755'else 0o644)
 patch=base64.b64decode((H/'source.patch.b64').read_bytes().strip(),validate=True);assert hashlib.sha256(patch).hexdigest()==base['patchSHA256'];(root/'source.patch').write_bytes(patch)
 args=['-c','core.autocrlf=false','-c','core.eol=lf','-c','core.whitespace=blank-at-eol,blank-at-eof,space-before-tab,cr-at-eol','apply','--no-index','--whitespace=error-all']
 git(*args,'--check',str(root/'source.patch'),cwd=src);git(*args,str(root/'source.patch'),cwd=src)
 for p in [src,*src.rglob('*')]:
  assert not p.is_symlink();p.chmod((0o555 if p.stat().st_mode&0o111 else 0o444)if p.is_file()else 0o555);os.chown(p,0,0)
 save(root/'evidence/SOURCE-PRE.json',Stock.source(src,posix=False))
 work=root/'work';folder=root/'evidence/container';work.mkdir();folder.mkdir();os.chown(work,10001,10001);os.chown(folder,10001,10001);work.chmod(0o700)
 save(work/'OWNER.json',owner());os.chown(work/'OWNER.json',10001,10001)
 save(folder/'CONTEXT.json',{'owner':owner(),'phase':'native-background-diagnostic','role':'backend','case':{'id':'sandbox-background-current-only'}})
 for n in('home','job','tmp'):
  p=folder/'gate/diagnostic'/n;p.mkdir(parents=True);p.chmod(0o700)
 for p in(folder/'gate').rglob('*'):os.chown(p,10001,10001)
 os.chown(folder/'gate',10001,10001);os.chown(folder/'gate/diagnostic',10001,10001)
 # Keep all existing OCI/runtime/config checks, but persist only selected
 # inspect fields; neither container nor image environment is dumped.
 native_save=Stock.save
 def image_save(p,d):
  if Path(p)==root/'evidence/host/IMAGE.json':d={**d,'inspect':inspect_evidence(d['inspect']),'environmentCollected':False}
  return native_save(p,d)
 Stock.save=image_save
 try:Stock.image(root)
 finally:Stock.save=native_save
 save(root/'evidence/PREPARED.json',{'owner':owner(),'sourceCopies':1,'historicalClosures':0,'releasePhasesRun':0})
def create_args(root):
 profile=CFG['profile'];folder=root/'evidence/container'
 args=['docker','create','--name','pqm-native-'+hashlib.sha256(json.dumps(owner(),sort_keys=True).encode()).hexdigest()[:16],'--network','none','--read-only','--user','10001:10001','--memory',profile['memory'],'--memory-swap',profile['swap'],'--cpus',profile['cpus'],'--shm-size',profile['shm'],'--tmpfs','/tmp:rw,nosuid,nodev,size='+profile['tmpfs'],'--no-healthcheck','--workdir','/candidate']
 for src,dest,ro in((root/'source','/candidate',True),(H,'/execution',True),(HERE,'/diagnostic',True),(root/'work','/work',False),(folder,'/evidence',False)):
  args+=['--mount','type=bind,src='+str(src)+',dst='+dest+(',readonly'if ro else'')]
 for k,v in{'PYTHONPATH':'/diagnostic:/execution:/execution/adapters:/candidate:/candidate/validation','PYTHONDONTWRITEBYTECODE':'1','PYTHONUTF8':'1','HOME':'/evidence/gate/diagnostic/home','PQM_V330_JOB_HOME':'/evidence/gate/diagnostic/job','TMP':'/evidence/gate/diagnostic/tmp','TEMP':'/evidence/gate/diagnostic/tmp','TMPDIR':'/evidence/gate/diagnostic/tmp'}.items():args+=['-e',k+'='+v]
 return args+['--entrypoint','python',CFG['image']['image'],'-B','/diagnostic/diagnostic.py']
def inspect_check(info,id,root):
 expected='pqm-native-'+hashlib.sha256(json.dumps(owner(),sort_keys=True).encode()).hexdigest()[:16]
 assert info['Id']==id and info['Name'].lstrip('/')==expected and info['Config']['Image']==CFG['image']['image']and info['Config']['User']=='10001:10001'
 assert info['Config']['WorkingDir']=='/candidate'and info['Config']['Entrypoint']==['python']and info['Config']['Cmd']==['-B','/diagnostic/diagnostic.py'],'EXACT_DIAGNOSTIC_ENTRYPOINT'
 host=info['HostConfig'];assert host['ReadonlyRootfs']is True and host['NetworkMode']=='none'and host['Memory']==4*1024**3 and host['MemorySwap']==4*1024**3 and host['NanoCpus']==2*10**9 and host['ShmSize']==1024**3
 want={'/candidate':(root/'source',False),'/execution':(H,False),'/diagnostic':(HERE,False),'/work':(root/'work',True),'/evidence':(root/'evidence/container',True)}
 got={r['Destination']:r for r in info['Mounts']if r['Type']=='bind'};assert set(got)==set(want)
 for n,(p,rw)in want.items():assert Path(got[n]['Source']).resolve()==p.resolve()and got[n]['RW']is rw
def execute(root):
 root=root_check(root);payload_check();assert load(root/'evidence/PREPARED.json')['owner']==owner();intent=root/'CONTAINER.json'
 assert not intent.exists(),'NO_SECOND_CONTAINER'
 made=call(root,create_args(root));id=made.stdout.strip();assert re.fullmatch('[a-f0-9]{64}',id);save(intent,{'owner':owner(),'id':id})
 initial=json.loads(call(root,['docker','inspect',id]).stdout)[0];inspect_check(initial,id,root);save(root/'evidence/host/INSPECT-CREATED.json',inspect_evidence(initial))
 call(root,['docker','start',id]);end=time.monotonic()+120;ready=root/'evidence/container/gate/diagnostic/READY-TO-OBSERVE.json'
 while not ready.is_file():
  info=json.loads(call(root,['docker','inspect',id]).stdout)[0];assert info['State']['Running']and time.monotonic()<end,'NATIVE_STARTUP_HANDSHAKE';time.sleep(.1)
 info=json.loads(call(root,['docker','inspect',id]).stdout)[0];inspect_check(info,id,root);assert load(ready)['owner']==owner()
 proc=Path('/proc')/str(info['State']['Pid']);cg=next(line.split(':',2)[2]for line in(proc/'cgroup').read_text().splitlines()if line.startswith('0::'));cg=(Path('/sys/fs/cgroup')/cg.lstrip('/')).resolve();assert cg.is_relative_to('/sys/fs/cgroup')
 metrics={n:(cg/n).read_text()for n in('cpu.max','memory.max','memory.swap.max','memory.events')};quota,period=metrics['cpu.max'].split();assert int(quota)/int(period)==2 and int(metrics['memory.max'])==4*1024**3 and metrics['memory.swap.max'].strip()=='0'
 save(root/'evidence/host/CGROUP.json',{'containerID':id,'raw':metrics,'beforeDiagnosticJob':True});save(root/'evidence/container/HOST-VERIFIED.json',{'owner':owner(),'containerID':id})
 waited=call(root,['docker','wait',id],timeout=CFG['deadlineSeconds']);exitcode=int(waited.stdout.strip());save(root/'evidence/host/WAIT.json',{'containerID':id,'exitCode':exitcode});return exitcode
def validate_job(gate):
 result=load(gate/'DIAGNOSTIC-RESULT.json');health=load(gate/'OBSERVATION-HEALTH.json')
 assert result['evidenceOutcome']=='COMPLETE'and health['status']=='PASS'and not health['errors']
 for n in CFG['requiredEvidence']:assert(gate/n).is_file(),'MISSING:'+n
 start=load(gate/'START.json');terminal=load(gate/'TERMINAL.json');binding=load(gate/'BINDING.json');runtime=load(gate/'RUNTIME.json')
 assert runtime['SANDBOX_MODE']is True and runtime['SAFE_MODE']is True
 assert start['status']==202 and start['selection']=={'0':['mvs']}and terminal['jobID']==binding['requestedJobID']==start['body']['job_id']
 assert terminal['status']==result['backgroundOutcome']==binding['terminalStatus']and terminal['status']in('error','complete')
 events=[json.loads(n)for n in(gate/'observation.jsonl').read_text().splitlines()]
 assert [e['seq']for e in events]==list(range(1,len(events)+1))
 starts=[e for e in events if e['kind']=='worker-start'];assert len(starts)==1 and starts[0]['jobID']==terminal['jobID']
 assert load(gate/'ANALYSIS-RETURNED.json')==load(gate/'ANALYSIS-BEFORE-GUARD.json')
 analysis=load(gate/'ANALYSIS-BEFORE-GUARD.json');assert analysis['selected_categories']==['mvs']
 for item in analysis['files']:
  assert item['index']==0 and item['url']=='https://example.invalid/rc1/document'
  if item.get('downloaded'):
   pdf=load(gate/'PDF-BYTES.json');b=base64.b64decode(pdf['base64'],validate=True)
   assert len(b)==pdf['bytes']==431 and hashlib.sha256(b).hexdigest()==pdf['sha256']==CFG['pdfSHA256']==item['content_sha256']
 before=load(gate/'STORED-BEFORE.json');after=load(gate/'STORED-AFTER.json');stored=json.loads(after['document_check_result_json'])
 confirmed=terminal['status']=='complete'and stored.get('document_check_job_id')==terminal['jobID']and after['updated_by']=='PQM manual document check'
 assert binding['newCompletedResult']is confirmed
 cleanup=load(gate/'CLEANUP.json');assert cleanup['ownedFixtureRemoved']and cleanup['serverStopped']and not cleanup['errors']
 return result
def collect(root):
 root=root_check(root);intent=root/'CONTAINER.json';errors=[];status='INCOMPLETE';id=None;owned=False
 try:
  if not intent.is_file():raise RuntimeError('CONTAINER_NOT_CREATED')
  state=load(intent);assert state['owner']==owner();id=state['id'];assert re.fullmatch('[a-f0-9]{64}',id)
  info=json.loads(call(root,['docker','inspect',id]).stdout)[0];inspect_check(info,id,root);owned=True;save(root/'evidence/host/INSPECT-CURRENT.json',inspect_evidence(info))
  if info['State']['Running']:
   errors.append('CONTAINER_STILL_RUNNING_AT_COLLECTION');call(root,['docker','kill',id]);call(root,['docker','wait',id]);info=json.loads(call(root,['docker','inspect',id]).stdout)[0];save(root/'evidence/host/INSPECT-AFTER-STOP.json',inspect_evidence(info))
  logs=call(root,['docker','logs',id],check=False);save(root/'evidence/host/LOG-RETRIEVAL.json',{'exitCode':logs.returncode,'stderr':logs.stderr})
  if logs.returncode==0:(root/'evidence/host/container.log').write_text(logs.stdout+logs.stderr,encoding='utf8')
  else:errors.append('DOCKER_LOGS_FAILED');save(root/'evidence/host/LOG-ERROR.json',{'stdout':logs.stdout,'stderr':logs.stderr})
  gate=root/'evidence/container/gate/diagnostic';result=validate_job(gate);wait=load(root/'evidence/host/WAIT.json')
  binding=load(gate/'BINDING.json');expected=1 if result['backgroundOutcome']=='error'else 0 if binding['newCompletedResult']else 2
  assert wait['containerID']==id and wait['exitCode']==info['State']['ExitCode']==expected and info['State']['OOMKilled']is False
  assert not errors;status='COMPLETE'
 except BaseException:errors.append(traceback.format_exc())
 finally:
  if id and owned:
   removed=call(root,['docker','rm',id],check=False)
   if removed.returncode:errors.append('OWN_CONTAINER_REMOVE_FAILED');status='INCOMPLETE'
  save(root/'evidence/COLLECTION.json',{'evidenceOutcome':status,'errors':errors,'owner':owner(),'release':'NO_GO','rootCause':'UNKNOWN_UNTIL_HUMAN_READBACK','nativeBackgroundStatusNotConvertedToPASS':True})
 return 0 if status=='COMPLETE'else 2
def export(root):
 root=root_check(root);e=root/'evidence'
 collection=load(e/'COLLECTION.json')if(e/'COLLECTION.json').is_file()else{'evidenceOutcome':'INCOMPLETE','reason':'NO_COLLECTION_RECEIPT'}
 save(e/'EXPORT-STATUS.json',{'scope':'DIAGNOSTIC_EVIDENCE_ONLY','collection':collection['evidenceOutcome'],'release':'NO_GO','sourceUnchanged':'VERIFIED_PREPARE_AND_CHILD_PRE_POST'if(e/'container/gate/diagnostic/SOURCE-POST.json').is_file()else'NOT_VERIFIED'})
 rows=[{'path':p.relative_to(e).as_posix(),'bytes':p.stat().st_size,'sha256':sha(p)}for p in sorted(e.rglob('*'))if p.is_file()and p.relative_to(e).as_posix()not in('MANIFEST.json','SEAL.json','SEAL.sha256')]
 save(e/'MANIFEST.json',{'scope':'ONE_NATIVE_DIAGNOSTIC_NOT_RELEASE_ACCEPTANCE','owner':owner(),'files':rows})
 save(e/'SEAL.json',{'owner':owner(),'manifestSHA256':sha(e/'MANIFEST.json'),'files':len(rows),'collection':collection['evidenceOutcome'],'release':'NO_GO'})
 (e/'SEAL.sha256').write_text(sha(e/'SEAL.json')+'  SEAL.json\n')
 return 0 if collection['evidenceOutcome']=='COMPLETE'else 2
def final(root):
 root=root_check(root);e=root/'evidence';m=load(e/'MANIFEST.json');seal=load(e/'SEAL.json')
 assert sha(e/'MANIFEST.json')==seal['manifestSHA256']and(e/'SEAL.sha256').read_text().split()==[sha(e/'SEAL.json'),'SEAL.json']
 found={p.relative_to(e).as_posix():p for p in e.rglob('*')if p.is_file()};assert set(found)=={r['path']for r in m['files']}|{'MANIFEST.json','SEAL.json','SEAL.sha256'}
 for r in m['files']:assert sha(found[r['path']])==r['sha256']and found[r['path']].stat().st_size==r['bytes']
 assert load(e/'COLLECTION.json')['evidenceOutcome']=='COMPLETE'
 assert os.environ['UPLOAD_OUTCOME']=='success'and re.fullmatch('[1-9][0-9]*',os.environ['ARTIFACT_ID'])and re.fullmatch('[a-f0-9]{64}',os.environ['ARTIFACT_DIGEST'])
 outcome=load(e/'container/gate/diagnostic/DIAGNOSTIC-RESULT.json')['backgroundOutcome'];confirmed=load(e/'container/gate/diagnostic/BINDING.json')['newCompletedResult']
 save(root/'POSTUPLOAD.json',{'owner':owner(),'artifactID':os.environ['ARTIFACT_ID'],'artifactDigest':os.environ['ARTIFACT_DIGEST'],'evidence':'COMPLETE','backgroundOutcome':outcome,'release':'NO_GO','rootCause':'NOT_CLASSIFIED_AUTOMATICALLY','scope':'diagnostic upload receipt; remote download readback NOT_RUN'})
 print(json.dumps(load(root/'POSTUPLOAD.json')))
 return 1 if outcome=='error'else 0 if confirmed else 2
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('operation',choices=['prepare','run','collect','export','final']);p.add_argument('--root',type=Path,required=True);a=p.parse_args()
 try:code={'prepare':prepare,'run':execute,'collect':collect,'export':export,'final':final}[a.operation](a.root)
 except BaseException:
  error=traceback.format_exc()
  try:
   valid=root_check(a.root);target=valid/(a.operation+'-ERROR.json')if a.operation=='final'else valid/'evidence/host'/(a.operation+'-ERROR.json');save(target,{'traceback':error,'release':'NO_GO'})
  except BaseException:pass
  raise
 raise SystemExit(code or 0)
