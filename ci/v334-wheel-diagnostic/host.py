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
 from wheel_checkpoint import causal_scope
 assert causal_scope()and S.sha(H/'wheel-causal-scope.json')==SPEC['scopeSHA256']and os.environ['R2_EXECUTION_SHA']==SPEC['executionSHA256']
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
 assert set(mounts)=={'/candidate','/execution','/work','/evidence','/gate-inputs/closure'}
 assert all(not mounts[n]['RW']for n in('/candidate','/execution','/gate-inputs/closure'))
 proc=Path('/proc')/str(pid);line=next(l for l in(proc/'cgroup').read_text().splitlines()if l.startswith('0::'));cg=Path('/sys/fs/cgroup')/line[3:].lstrip('/')
 raw={n:(cg/n).read_text()for n in('cpu.max','memory.max','memory.swap.max','memory.swap.current','memory.events','memory.peak','cpu.stat','cgroup.procs')}
 assert raw['memory.max'].strip()==str(4*1024**3)and raw['memory.swap.max'].strip()=='0'and raw['memory.swap.current'].strip()=='0'
 assert all(int(l.split()[1])==0 for l in raw['memory.events'].splitlines()if l.split()[0]in('oom','oom_kill'))
 save(folder/'CGROUP.json',{'containerId':cid,'owner':S.current(ROOT),'raw':raw,'inspect':d,'mountinfo':(proc/'mountinfo').read_text()});return d
def run(root):
 folder=root/'evidence/diagnostic';folder.mkdir(mode=0o700);os.chown(folder,10001,10001)
 save(folder/'CONTEXT.json',{'owner':S.current(root),'phase':'reg0814','role':'backend','case':{'id':'reg0814'}})
 os.chown(folder/'CONTEXT.json',10001,10001);(folder/'CONTEXT.json').chmod(0o444)
 args=['docker','create','--name','pqm-wheel-causal-'+os.environ['GITHUB_RUN_ID']+'-'+os.environ['GITHUB_RUN_ATTEMPT'],'--label','pqm.diagnostic.owner='+os.environ['GITHUB_RUN_ID'],'--read-only','--user','10001:10001','--network','none','--cap-drop','ALL','--security-opt','no-new-privileges','--memory','4g','--memory-swap','4g','--cpus','2','--shm-size','1g','--tmpfs','/tmp:rw,nosuid,nodev,size=2g','--workdir','/candidate','--no-healthcheck']
 for src,dest,ro in [(root/'source','/candidate',True),(H,'/execution',True),(root/'work','/work',False),(folder,'/evidence',False),(root/'closure','/gate-inputs/closure',True)]:args+=['--mount','type=bind,src='+str(src)+',dst='+dest+(',readonly'if ro else'')]
 args+=['-e','PYTHONPATH=/execution:/execution/adapters:/candidate:/candidate/validation','-e','PYTHONDONTWRITEBYTECODE=1','-e','R2_EXECUTION_SHA='+os.environ['R2_EXECUTION_SHA'],'--entrypoint','/usr/local/bin/python3.12',SPEC['image']['image'],'-B','/execution/adapters/v334_home.py']
 cid=command(args).decode().strip();save(root/'evidence/host/CONTAINER.json',{'id':cid,'args':args,'owner':S.current(root)})
 code=1
 try:
  command(['docker','start',cid]);deadline=time.monotonic()+SPEC['phaseDeadlineSeconds']
  while inspect(cid)['State']['Running']:
   if(folder/'TRANSPORT-RESULT.json').is_file():
    cgroup(cid,folder);save(folder/'HOST-CAPTURED.json',{'owner':S.current(root),'containerId':cid});break
   assert time.monotonic()<deadline,'DIAGNOSTIC_EXISTING_REG0814_PHASE_DEADLINE';time.sleep(.1)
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
 from wheel_checkpoint import causal_scope,verify_causal_gate
 from adapters.v334_home import roles
 e=Path(e);scope=causal_scope();owner=load(e/'original-run-root/OWNER.json');source=load(e/'SOURCE-PRE.json')
 assert owner['source']==SPEC['source']==scope['source']and source['files']==1517 and all(source[k]==v for k,v in owner['source'].items())
 for n in SPEC['requiredEvidence']:assert(e/'diagnostic'/n).is_file(),'MISSING_CAUSAL_EVIDENCE:'+n
 folder=e/'diagnostic';gate=folder/'gate';result=verify_causal_gate(gate,owner,source,os.environ['R2_EXECUTION_SHA'])
 h=load(folder/'HOME-RUNTIME.json');t=load(folder/'TRANSPORT-RESULT.json');expected=0 if result['originalAssertion']=='PASS'else 1
 assert h['diagnosticValidation']=='PASS_EXACT_CAUSAL_SCOPE'and h['diagnosticScopeSHA256']==S.sha(H/'wheel-causal-scope.json')
 assert h['childExitCode']==t['nativeExitCode']==expected and h['status']==t['status']==('PASS'if expected==0 else'FAIL')
 assert h['context']==t['context']==load(folder/'CONTEXT.json')and h['context']=={'owner':owner,'phase':'reg0814','role':'backend','case':{'id':'reg0814'}}
 assert h['uid']==h['gid']==10001 and h['wrapperPID']==1 and h['cwd']=='/candidate'and h['command']==['/execution/v334_reg0814.py','--output','/evidence/gate']
 assert h['changedKeys']==['HOME','TEMP','TMP','TMPDIR']and h['defaultHomeModified']is False and h['cleanupErrors']==[]and h['runtimeRemoved']
 assert h['home']['uid']==h['home']['gid']==10001 and h['home']['mode']=='0o700'and all(w['status']=='PASS'for w in h['writeProofs'])and h['crashpadWrite']['status']=='PASS'
 assert h['scriptSHA256']==S.sha(H/'adapters/v334_home.py')and load(folder/'SOURCE-BEFORE.json')==load(folder/'SOURCE-AFTER.json')==source
 rows=[json.loads(line)['process']for line in(folder/'HOME-PROCESSES.jsonl').read_text().splitlines()]
 actual=roles(rows,h['home']['path'],wrapper_pid=h['wrapperPID'],environment=h['environment'])
 assert actual==h['effectiveInheritance']and all(actual.values())and actual['controller']==[h['controllerPID']]
 assert h['controllerPID']==load(gate/'CAUSAL-RESULT.json')['controllerPID']
 clean=load(e/'CLEANUP.json');assert clean['owner']==owner and clean['errors']==[]and clean['containerRemoved']and clean['sourcePost']==source
 exit=load(folder/'EXIT.json');after=load(folder/'INSPECT-AFTER.json');cg=load(folder/'CGROUP.json')
 assert exit['owner']==owner and exit['exitCode']==expected and exit['State']==after['State']and not after['State']['OOMKilled']
 raw=cg['raw'];assert cg['owner']==owner and cg['inspect']['Config']['User']=='10001:10001'and cg['inspect']['HostConfig']['ReadonlyRootfs']and cg['inspect']['HostConfig']['NetworkMode']=='none'
 assert cg['inspect']['HostConfig']['NanoCpus']==2000000000 and cg['inspect']['HostConfig']['Memory']==cg['inspect']['HostConfig']['MemorySwap']==4*1024**3 and cg['inspect']['HostConfig']['ShmSize']==1024**3
 assert raw['memory.max'].strip()==str(4*1024**3)and raw['memory.swap.max'].strip()==raw['memory.swap.current'].strip()=='0'
 assert all(int(l.split()[1])==0 for l in raw['memory.events'].splitlines()if l.split()[0]in('oom','oom_kill'))
 quota,period=raw['cpu.max'].split();assert int(quota)/int(period)==2
 mounts={m['Destination']:m for m in cg['inspect']['Mounts']if m['Type']=='bind'}
 assert set(mounts)=={'/candidate','/execution','/work','/evidence','/gate-inputs/closure'}and all(not mounts[x]['RW']for x in('/candidate','/execution','/gate-inputs/closure'))
 assert load(e/'SOURCE-PRE.json')==clean['sourcePost']
 return result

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
 import re,tempfile,shutil
 aid=os.environ['ARTIFACT_ID'];expected=os.environ['ARTIFACT_DIGEST'];repo=os.environ['GITHUB_REPOSITORY']
 assert re.fullmatch('[0-9]+',aid)and re.fullmatch('[0-9a-f]{64}',expected)
 def get(path):
  assert re.fullmatch(r'/actions/artifacts/[0-9]+(?:/zip)?',path),'CLOSED_ARTIFACT_GET_ROUTE'
  return subprocess.run(['gh','api','--method','GET','repos/'+repo+path],capture_output=True,check=True,timeout=120).stdout
 meta=json.loads(get('/actions/artifacts/'+aid));assert meta['workflow_run']['id']==int(os.environ['GITHUB_RUN_ID'])and not meta['expired']and meta['name']=='pqm-v334-wheel-causal-'+os.environ['GITHUB_RUN_ID']+'-1'
 raw=get('/actions/artifacts/'+aid+'/zip');assert hashlib.sha256(raw).hexdigest()==expected and meta['digest']=='sha256:'+expected
 temp=Path(tempfile.mkdtemp(prefix='causal-final-',dir=root))
 try:
  with zipfile.ZipFile(io.BytesIO(raw))as z:
   assert set(z.namelist())=={'EXPORT-RECEIPT.json','evidence.tar.gz'}
   receipt=json.loads(z.read('EXPORT-RECEIPT.json'));b=z.read('evidence.tar.gz');assert hashlib.sha256(b).hexdigest()==receipt['archiveSHA256']
   with tarfile.open(fileobj=io.BytesIO(b),mode='r:gz')as t:
    files={}
    for m in t:
     if m.isdir():continue
     path=Path(m.name);assert m.isfile()and not path.is_absolute()and '..'not in path.parts and path.parts[0]=='evidence'and m.name not in files and m.size<128*1024**2
     files[m.name]=t.extractfile(m).read()
   manifest=json.loads(files['evidence/MANIFEST.json']);seal=json.loads(files['evidence/SEAL.json'])
   assert hashlib.sha256(files['evidence/MANIFEST.json']).hexdigest()==receipt['manifestSHA256']==seal['manifestSHA256']
   assert set(files)=={'evidence/'+r['path']for r in manifest['files']}|{'evidence/MANIFEST.json','evidence/SEAL.json'}
   for r in manifest['files']:assert len(files['evidence/'+r['path']])==r['bytes']and hashlib.sha256(files['evidence/'+r['path']]).hexdigest()==r['sha256']
   for name,data in files.items():
    p=temp/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(data)
  actual=semantic(temp/'evidence')
  assert receipt['owner']==S.current(root)==manifest['owner']==seal['owner']and receipt['semantic']==actual and actual['evidenceCompleteness']=='PASS_DIAGNOSTIC_ONLY'
  print(json.dumps({'status':'PASS_ORIGINAL_POSTUPLOAD_CAUSAL_DIAGNOSTIC_FINAL','artifactId':aid,'artifactDigest':expected,'archiveSHA256':receipt['archiveSHA256'],'semantic':actual,'ReleaseGate':'NO_GO_UNCHANGED'}),flush=True)
 finally:
  assert temp.parent==root and temp.name.startswith('causal-final-');shutil.rmtree(temp)

parser=argparse.ArgumentParser();parser.add_argument('phase');parser.add_argument('--root',required=True);a=parser.parse_args();ROOT=Path(a.root)
assert sys.platform.startswith('linux')and os.geteuid()==0;pin();S.ROOT=ROOT;S.owned(ROOT)
try:
 if a.phase=='platform':S.platform_preflight(ROOT)
 elif a.phase=='prepare':S.early_evidence(ROOT,'prepare');S.materialize(ROOT);S.complete_preflight_boundary(ROOT)
 elif a.phase=='image':S.image(ROOT)
 elif a.phase=='run':raise SystemExit(run(ROOT))
 elif a.phase=='cleanup':cleanup(ROOT)
 elif a.phase=='export':
  result=export(ROOT);assert result['evidenceCompleteness']=='PASS_DIAGNOSTIC_ONLY','CAUSAL_EXPORT_SEMANTIC_FAILURE'
 elif a.phase=='final':final(ROOT)
 else:raise AssertionError('DIAGNOSTIC_PHASE')
except BaseException as e:
 if not isinstance(e,SystemExit):
  folder=ROOT/'evidence';save(folder/('DIAGNOSTIC-'+a.phase+'-ERROR.json'),{'error':traceback.format_exc(),'owner':S.current(ROOT)})
 raise
