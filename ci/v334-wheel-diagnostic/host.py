"""Bounded diagnostic orchestration using stock source/platform/image primitives."""
from pathlib import Path
import argparse,hashlib,json,os,subprocess,sys,tarfile,time,traceback,urllib.request,zipfile,io
HERE=Path(__file__).resolve().parent;H=HERE.parent/'v331-r2';SPEC=json.loads((HERE/'diagnostic.json').read_bytes())
sys.path.insert(0,str(H))
import r2_host as S
def load(p):return json.loads(Path(p).read_bytes())
def save(p,d):S.save(p,d)
def pin():
 manifest=load(HERE/'manifest.json');assert S.sha(HERE/'manifest.json')==os.environ['DIAGNOSTIC_SHA']
 for r in manifest['files']:
  p=HERE/r['path'];assert p.parent==HERE and not p.is_symlink()and S.sha(p)==r['sha256']and p.stat().st_size==r['bytes']
 S.execution(os.environ['R2_EXECUTION_SHA']);assert S.CFG['frozenSource']==SPEC['source']and S.CFG['futureCIParent']==SPEC['parent']
def command(args,**kw):
 p=subprocess.run(args,capture_output=True,**kw)
 if p.returncode:raise RuntimeError(str(args[:3])+': '+p.stderr.decode(errors='replace')[-4000:])
 return p.stdout
def inspect(cid):return json.loads(command(['docker','inspect',cid]))[0]
def cgroup(cid,folder):
 d=inspect(cid);pid=d['State']['Pid'];assert d['State']['Running']and pid>0
 assert d['Config']['User']=='10001:10001'and d['HostConfig']['ReadonlyRootfs']and d['HostConfig']['NetworkMode']=='none'
 assert d['HostConfig']['NanoCpus']==2000000000 and d['HostConfig']['Memory']==4*1024**3 and d['HostConfig']['MemorySwap']==4*1024**3
 assert d['HostConfig']['ShmSize']==1024**3
 mounts={m['Destination']:m for m in d['Mounts']if m['Type']=='bind'}
 assert set(mounts)=={'/candidate','/execution','/diagnostic','/work','/evidence','/gate-inputs/closure'}
 assert all(not mounts[n]['RW']for n in('/candidate','/execution','/diagnostic','/gate-inputs/closure'))
 proc=Path('/proc')/str(pid);line=next(l for l in(proc/'cgroup').read_text().splitlines()if l.startswith('0::'));cg=Path('/sys/fs/cgroup')/line[3:].lstrip('/')
 raw={n:(cg/n).read_text()for n in('cpu.max','memory.max','memory.swap.max','memory.swap.current','memory.events','memory.peak','cpu.stat','cgroup.procs')}
 assert raw['memory.max'].strip()==str(4*1024**3)and raw['memory.swap.max'].strip()=='0'and raw['memory.swap.current'].strip()=='0'
 assert all(int(l.split()[1])==0 for l in raw['memory.events'].splitlines()if l.split()[0]in('oom','oom_kill'))
 save(folder/'CGROUP.json',{'containerId':cid,'owner':S.current(ROOT),'raw':raw,'inspect':d,'mountinfo':(proc/'mountinfo').read_text()});return d
def run(root):
 folder=root/'evidence/diagnostic';folder.mkdir(mode=0o700);os.chown(folder,10001,10001)
 save(folder/'CONTEXT.json',{'owner':S.current(root),'phase':'reg0814','role':'backend','case':{'id':'reg0814'}})
 os.chown(folder/'CONTEXT.json',10001,10001);(folder/'CONTEXT.json').chmod(0o444)
 args=['docker','create','--name','pqm-wheel-'+os.environ['GITHUB_RUN_ID']+'-'+os.environ['GITHUB_RUN_ATTEMPT'],'--label','pqm.diagnostic.owner='+os.environ['GITHUB_RUN_ID'],'--read-only','--user','10001:10001','--network','none','--cap-drop','ALL','--security-opt','no-new-privileges','--memory','4g','--memory-swap','4g','--cpus','2','--shm-size','1g','--tmpfs','/tmp:rw,nosuid,nodev,size=2g','--workdir','/candidate','--no-healthcheck']
 for src,dest,ro in [(root/'source','/candidate',True),(H,'/execution',True),(HERE,'/diagnostic',True),(root/'work','/work',False),(folder,'/evidence',False),(root/'closure','/gate-inputs/closure',True)]:args+=['--mount','type=bind,src='+str(src)+',dst='+dest+(',readonly'if ro else'')]
 args+=['-e','PYTHONPATH=/execution:/execution/adapters:/candidate:/candidate/validation','-e','PYTHONDONTWRITEBYTECODE=1','-e','R2_EXECUTION_SHA='+os.environ['R2_EXECUTION_SHA'],'--entrypoint','/usr/local/bin/python3.12',SPEC['image']['image'],'-B','/diagnostic/run.py']
 cid=command(args).decode().strip();save(root/'evidence/host/CONTAINER.json',{'id':cid,'args':args,'owner':S.current(root)})
 code=1
 try:
  command(['docker','start',cid]);deadline=time.monotonic()+SPEC['browserDeadlineSeconds']+45
  while inspect(cid)['State']['Running']:
   if(folder/'DIAGNOSTIC-COMPLETE.json').is_file():
    cgroup(cid,folder);save(folder/'HOST-CAPTURED.json',{'owner':S.current(root),'containerId':cid});break
   assert time.monotonic()<deadline,'DIAGNOSTIC_LIFECYCLE_DEADLINE';time.sleep(.1)
  code=int(command(['docker','wait',cid],timeout=135).decode().strip())
 finally:
  state=inspect(cid);save(folder/'INSPECT-AFTER.json',state)
  p=subprocess.run(['docker','logs','--timestamps',cid],capture_output=True);(folder/'container.stdout.log').write_bytes(p.stdout);(folder/'container.stderr.log').write_bytes(p.stderr)
  save(folder/'EXIT.json',{'exitCode':code,'owner':S.current(root),'State':state['State']})
 return code
def cleanup(root):
 p=root/'evidence/host/CONTAINER.json';errors=[]
 if p.exists():
  cid=load(p)['id']
  try:
   info=inspect(cid);assert info['Config']['Labels']['pqm.diagnostic.owner']==os.environ['GITHUB_RUN_ID']
   if info['State']['Running']:command(['docker','kill',cid])
   command(['docker','rm',cid]);removed=subprocess.run(['docker','inspect',cid],capture_output=True).returncode!=0;assert removed
  except BaseException:errors.append(traceback.format_exc())
 source_status='NOT_AVAILABLE'
 if(root/'source').is_dir():source_status=S.source(root/'source',posix=False);assert source_status==load(root/'evidence/SOURCE-PRE.json')
 save(root/'evidence/CLEANUP.json',{'owner':S.current(root),'errors':errors,'containerRemoved':not errors,'sourcePost':source_status})
 assert not errors
def semantic(e):
 for n in SPEC['requiredEvidence']:assert(e/'diagnostic'/n).is_file(),'MISSING_DIAGNOSTIC_EVIDENCE:'+n
 r=load(e/'diagnostic/gate/RESULT.json');c=load(e/'diagnostic/gate/CLEANUP.json');g=load(e/'diagnostic/CGROUP.json');exit=load(e/'diagnostic/EXIT.json')
 assert r['owner']==load(e/'original-run-root/OWNER.json')and r['source']['files']==1517
 assert r['originalAssertion']in('PASS','FAIL')and not r.get('harnessError')and not r['pageErrors']and not c['errors']
 assert load(e/'CLEANUP.json')['errors']==[] and load(e/'CLEANUP.json')['sourcePost']==r['source']
 assert exit['exitCode']==(0 if r['originalAssertion']=='PASS'else 1) and not exit['State']['OOMKilled']
 prefix=r['checkpoint']['prefix'];want=SPEC['prefixExpectedIDs']if r['originalAssertion']=='PASS'else SPEC['prefixExpectedIDs'][:-1]
 assert [x['id']for x in prefix]==want and all(x['status']=='PASS'for x in prefix)and r['checkpoint']['theme']=='light','EXACT_DIAGNOSTIC_PREFIX'
 roles=load(e/'diagnostic/gate/production-browser59/ACTUAL-KERNEL-ROLES.json');observer,fixture=roles['observer'],roles['fixture']
 for row in(observer,fixture):assert row['uid']==row['gid']==['10001']*4 and row['exe']=='/usr/local/bin/python3.12'and row['source']==SPEC['source']
 assert observer['pid']==fixture['ppid']and observer['pid']!=fixture['pid']and '/diagnostic/run.py'in observer['cmdline']and '/execution/v334_reg08_fixture.py'in fixture['cmdline']
 from v334_reg08_common import transcript
 transcript(e/'diagnostic/gate/production-browser59','production','browser59',fixture['pid'],SPEC['source'],os.environ['R2_EXECUTION_SHA'])
 d=load(e/'diagnostic/gate/DOM-OBSERVATIONS.json');b=r['checkpoint']['before'];a=r['checkpoint']['after'];actual={'bodyIncreased':a['body']>b['body'],'outerZero':a['outer']==0,'backgroundUnchanged':a['background']==b['background']}
 assert actual==r['checkpoint']['conjuncts']and (all(actual.values()))==(r['originalAssertion']=='PASS')
 assert d['operation']['wheel']['isTrusted']and d['operation']['wheel']['deltaY']==650 and len([x for x in d['events']if x['kind']=='wheel'])==1
 assert d['preDispatchHits']and d['waitSamples']and d['snapshots']
 return {'evidenceCompleteness':'PASS_DIAGNOSTIC_ONLY','originalAssertion':r['originalAssertion'],'conjuncts':actual,'causality':r.get('causality'),'originalCICause':'UNKNOWN_UNLESS_CAUSALLY_DEMONSTRATED','ReleaseGate':'NO_GO_UNCHANGED','owner':r['owner']}
def export(root):
 e=root/'evidence';ok=None
 try:ok=semantic(e)
 except BaseException:ok={'evidenceCompleteness':'FAIL','error':traceback.format_exc(),'ReleaseGate':'NO_GO'}
 save(e/'DIAGNOSTIC-SEMANTIC.json',ok)
 rows=[{'path':p.relative_to(e).as_posix(),'bytes':p.stat().st_size,'sha256':S.sha(p)}for p in sorted(e.rglob('*'))if p.is_file()and p.name not in('MANIFEST.json','SEAL.json')]
 save(e/'MANIFEST.json',{'owner':S.current(root),'files':rows});save(e/'SEAL.json',{'owner':S.current(root),'members':len(rows),'manifestSHA256':S.sha(e/'MANIFEST.json')})
 delivery=root/'delivery';delivery.mkdir();archive=delivery/'evidence.tar.gz'
 with tarfile.open(archive,'w:gz')as t:t.add(e,arcname='evidence')
 save(delivery/'EXPORT-RECEIPT.json',{'owner':S.current(root),'archiveSHA256':S.sha(archive),'archiveBytes':archive.stat().st_size,'manifestSHA256':S.sha(e/'MANIFEST.json'),'semantic':ok})
 return ok
def final(root):
 aid=os.environ['ARTIFACT_ID'];expected=os.environ['ARTIFACT_DIGEST'];repo=os.environ['GITHUB_REPOSITORY']
 def get(path):
  import re
  assert re.fullmatch(r'/actions/artifacts/[0-9]+(?:/zip)?',path),'CLOSED_ARTIFACT_GET_ROUTE'
  # Reuse the accepted gh api transport from v334_remote.py/provider readback.
  return subprocess.run(['gh','api','--method','GET','repos/'+repo+path],capture_output=True,check=True,timeout=120).stdout
 meta=json.loads(get('/actions/artifacts/'+aid));assert meta['workflow_run']['id']==int(os.environ['GITHUB_RUN_ID'])and not meta['expired']and meta['name']=='pqm-v334-wheel-diagnostic-'+os.environ['GITHUB_RUN_ID']+'-1'
 raw=get('/actions/artifacts/'+aid+'/zip');assert hashlib.sha256(raw).hexdigest()==expected and meta['digest']=='sha256:'+expected
 with zipfile.ZipFile(io.BytesIO(raw))as z:
  receipt=json.loads(z.read('EXPORT-RECEIPT.json'));b=z.read('evidence.tar.gz');assert hashlib.sha256(b).hexdigest()==receipt['archiveSHA256']
  with tarfile.open(fileobj=io.BytesIO(b),mode='r:gz')as t:
   files={m.name:t.extractfile(m).read()for m in t.getmembers()if m.isfile()};manifest=json.loads(files['evidence/MANIFEST.json'])
   assert hashlib.sha256(files['evidence/MANIFEST.json']).hexdigest()==receipt['manifestSHA256']
   for r in manifest['files']:assert len(files['evidence/'+r['path']])==r['bytes']and hashlib.sha256(files['evidence/'+r['path']]).hexdigest()==r['sha256']
 assert receipt['owner']==S.current(root)and receipt['semantic']['evidenceCompleteness']=='PASS_DIAGNOSTIC_ONLY'
 print(json.dumps({'status':'PASS_ORIGINAL_POSTUPLOAD_DIAGNOSTIC_FINAL','artifactId':aid,'artifactDigest':expected,'archiveSHA256':receipt['archiveSHA256'],'semantic':receipt['semantic'],'ReleaseGate':'NO_GO_UNCHANGED'}),flush=True)
parser=argparse.ArgumentParser();parser.add_argument('phase');parser.add_argument('--root',required=True);a=parser.parse_args();ROOT=Path(a.root)
assert sys.platform.startswith('linux')and os.geteuid()==0;pin();S.ROOT=ROOT;S.owned(ROOT)
try:
 if a.phase=='platform':S.platform_preflight(ROOT)
 elif a.phase=='prepare':S.early_evidence(ROOT,'prepare');S.materialize(ROOT);S.complete_preflight_boundary(ROOT)
 elif a.phase=='image':S.image(ROOT)
 elif a.phase=='run':raise SystemExit(run(ROOT))
 elif a.phase=='cleanup':cleanup(ROOT)
 elif a.phase=='export':export(ROOT)
 elif a.phase=='final':final(ROOT)
 else:raise AssertionError('DIAGNOSTIC_PHASE')
except BaseException as e:
 if not isinstance(e,SystemExit):
  folder=ROOT/'evidence';save(folder/('DIAGNOSTIC-'+a.phase+'-ERROR.json'),{'error':traceback.format_exc(),'owner':S.current(ROOT)})
 raise
