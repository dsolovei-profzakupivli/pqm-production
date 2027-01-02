"""Addressed dispatcher using unchanged CI-E1-R1 driver4 primary/always assessment."""
from pathlib import Path
from collections import Counter
from contextlib import contextmanager
import r2_prior
import v332_union
import argparse,base64,hashlib,importlib,json,os,re,shutil,subprocess,sys,tarfile,threading,time,urllib.request,urllib.error,uuid
HERE=Path(__file__).resolve().parent;CFG=json.loads((HERE/'contract.json').read_bytes());sys.dont_write_bytecode=True
from r2_runtime import source,load,save,sha
NATIVE_RUN=subprocess.run;CREATE={};LOCK=threading.Lock();ROOT=None;D=None
def execution(expected):
 p=HERE/'execution-manifest.json';assert expected and sha(p)==expected,'EXECUTION_MANIFEST_PIN';m=load(p)
 found={x.relative_to(HERE).as_posix():x for x in HERE.rglob('*')if x.is_file()and x.relative_to(HERE).as_posix()!='execution-manifest.json'};assert set(found)=={x['path']for x in m['files']}
 for e in m['files']:assert not found[e['path']].is_symlink()and sha(found[e['path']])==e['sha256']and found[e['path']].stat().st_size==e['bytes']
 return m
def current(root):return {'run':os.environ['GITHUB_RUN_ID'],'attempt':os.environ['GITHUB_RUN_ATTEMPT'],'ciSHA':os.environ['GITHUB_SHA'],'ciTree':os.environ['EXPECTED_CI_TREE'],'image':CFG['image']['image'],'source':CFG['frozenSource']}
def owned(root):
 d=load(root/'OWNER.json');assert d==current(root),'RUN_OWNER_MISMATCH';assert root.is_relative_to(Path(os.environ['RUNNER_TEMP']).resolve())and root!=Path(os.environ['RUNNER_TEMP']).resolve()
 return d
def git(*args,cwd=None):
 p=NATIVE_RUN(['git','-c','safe.directory='+str(Path(os.environ['GITHUB_WORKSPACE']).resolve()),*args],cwd=cwd or os.environ['GITHUB_WORKSPACE'],env=git_environment(),capture_output=True);assert p.returncode==0,p.stderr.decode(errors='replace');return p.stdout
def git_environment():
 env=os.environ.copy();env.update(GIT_CONFIG_COUNT='1',GIT_CONFIG_KEY_0='safe.directory',GIT_CONFIG_VALUE_0=str(Path(os.environ['GITHUB_WORKSPACE']).resolve()))
 if os.environ.get('GH_TOKEN'):
  env.update(GIT_CONFIG_COUNT='2',GIT_CONFIG_KEY_1='http.https://github.com/.extraheader',GIT_CONFIG_VALUE_1='AUTHORIZATION: basic '+base64.b64encode(('x-access-token:'+os.environ['GH_TOKEN']).encode()).decode())
 return env

def prepare_event(root,stage,event,elapsed,exit_status=None,exit_kind='stage',error_type=None):
 record={'phase':'prepare','stage':stage,'event':event,'utc':time.strftime('%Y-%m-%dT%H:%M:%SZ',time.gmtime()),'elapsedSeconds':round(elapsed,6),'exitStatus':exit_status,'exitStatusKind':exit_kind,'errorType':error_type}
 print(json.dumps(record),flush=True)
 fd=os.open(root/'evidence/PREPARE-PROGRESS.jsonl',os.O_WRONLY|os.O_CREAT|os.O_APPEND,0o600)
 with os.fdopen(fd,'a',encoding='utf8')as f:f.write(json.dumps(record)+'\n');f.flush();os.fsync(f.fileno())

@contextmanager
def prepare_stage(root,stage):
 owned(root);started=time.monotonic();state={'exitStatus':0,'exitStatusKind':'stage'}
 prepare_event(root,stage,'START',0)
 try:yield state
 except BaseException as error:
  code=getattr(error,'returncode',None);kind='subprocess'
  if type(code)is not int:
   code=state['exitStatus'];kind=state['exitStatusKind']
   if type(code)is not int or code==0:code=1;kind='stage'
  try:prepare_event(root,stage,'END',time.monotonic()-started,code,kind,type(error).__name__)
  except Exception as diagnostic_error:
   print(json.dumps({'phase':'prepare','stage':stage,'event':'DIAGNOSTIC_WRITE_FAIL','primaryErrorType':type(error).__name__,'diagnosticErrorType':type(diagnostic_error).__name__}),flush=True)
  raise
 else:prepare_event(root,stage,'END',time.monotonic()-started,0,state['exitStatusKind'])

def preserve_prepare_failure(root,reason):
 owned(root);progress=root/'evidence/PREPARE-PROGRESS.jsonl';events=[];invalid=0
 if progress.is_file():
  for line in progress.read_text(encoding='utf8').splitlines():
   try:events.append(json.loads(line))
   except ValueError:invalid+=1
 record={'status':'FAIL','collectionStatus':'FAIL','owner':current(root),'reason':reason,'primaryPrepareFailurePreserved':True,'progressFile':'PREPARE-PROGRESS.jsonl'if progress.is_file()else None,'progressBytes':progress.stat().st_size if progress.is_file()else 0,'progressSHA256':sha(progress)if progress.is_file()else None,'lastPrepareEvent':events[-1]if events else None,'invalidOrTruncatedLines':invalid,'sourceIdentityStatus':'NOT_VERIFIED','workloadRuntimeCollection':'NOT_RUN','technicalPASS':False}
 save(root/'evidence/PREPARE-COLLECTION.json',record)
 save(root/'evidence/host/ALWAYS.json',record)
 save(root/'evidence/host/CLEANUP.json',{'status':'NOT_RUN','reason':reason,'sourceIdentityStatus':'NOT_VERIFIED','primaryStatusesUnchanged':True})
 return record

def materialize(root):
    with prepare_stage(root, 'runner-identity-and-source-setup'):
        assert sys.platform.startswith('linux') and os.geteuid() == 0
        owned(root)
        workspace = Path(os.environ['GITHUB_WORKSPACE'])
        actual = git('rev-parse', 'HEAD').decode().strip()
        assert actual == os.environ['GITHUB_SHA'] == os.environ['EXPECTED_CI_SHA']
        assert git('rev-parse', 'HEAD^{tree}').decode().strip() == os.environ['EXPECTED_CI_TREE']
        assert git('show', '-s', '--format=%P', 'HEAD').decode().strip() == CFG['futureCIParent']
        assert shutil.disk_usage(root).free >= 30 * 1024 ** 3, 'HOST_DISK_RESERVE_30GIB'
        src = root / 'source'
        src.mkdir()
        base = load(HERE / 'source-delta.json')
        ident = load(HERE / 'source-identity.json')
        by = {e['path']: e for e in ident['productEntries']}
        token = os.environ['GH_TOKEN']
        header = 'AUTHORIZATION: basic ' + base64.b64encode(('x-access-token:' + token).encode()).decode()
        fetch_env = {**os.environ, 'GIT_CONFIG_COUNT': '2', 'GIT_CONFIG_KEY_0': 'safe.directory', 'GIT_CONFIG_VALUE_0': str(workspace), 'GIT_CONFIG_KEY_1': 'http.https://github.com/.extraheader', 'GIT_CONFIG_VALUE_1': header}
    with prepare_stage(root, 'pinned-source-and-historical-fetch') as timing:
        fetched = NATIVE_RUN(['git', 'fetch', '--filter=blob:none', '--no-tags', 'origin', '00e64194429629c9730b9fc48f3e0744a5555c1e', '2a81abdde120149860c1809b115428922a703fe9', base['baseAS']], cwd=workspace, env=fetch_env, capture_output=True)
        timing['exitStatus'] = fetched.returncode
        timing['exitStatusKind'] = 'subprocess'
        assert fetched.returncode == 0, 'EXACT_BASELINE_FETCH_FAILED'
    with prepare_stage(root, 'source-base-inventory'):
        entries = []
        for row in git('ls-tree', '-r', '-z', base['baseAS']).split(b'\x00'):
            if row:
                h, n = row.split(b'\t')
                mode, kind, oid = h.decode().split()
                entries.append({'path': n.decode(), 'mode': mode, 'oid': oid})
        assert len(entries) == 1454

    def hydrate(rows, dest):
        label = 'source-hydration' if dest == src else 'historical-closure-' + dest.name
        with prepare_stage(root, label + '-cat-file'):
            raw = NATIVE_RUN(['git', '-c', 'safe.directory=' + str(workspace), 'cat-file', '--batch'], cwd=workspace, env=git_environment(), input=('\n'.join((x['oid'] for x in rows)) + '\n').encode(), capture_output=True, check=True).stdout
            at = 0
        with prepare_stage(root, label + '-write'):
            for e in rows:
                end = raw.index(b'\n', at)
                oid, kind, size = raw[at:end].decode().split()
                size = int(size)
                b = raw[end + 1:end + 1 + size]
                at = end + 2 + size
                assert kind == 'blob' and oid == e['oid'] and (hashlib.sha1(b'blob ' + str(size).encode() + b'\x00' + b).hexdigest() == oid)
                p = (dest / e['path']).resolve()
                assert p.is_relative_to(dest.resolve())
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_bytes(b)
                p.chmod(493 if e['mode'] == '100755' else 420)
    hydrate(entries, src)
    with prepare_stage(root, 'source-patch-decode'):
        raw_patch = base64.b64decode((HERE / 'source.patch.b64').read_bytes().strip(), validate=True)
        assert hashlib.sha256(raw_patch).hexdigest() == base['patchSHA256']
        patch_path = root / 'source.patch'
        patch_path.write_bytes(raw_patch)
    args = ['-c', 'core.autocrlf=false', '-c', 'core.eol=lf', '-c', 'core.whitespace=blank-at-eol,blank-at-eof,space-before-tab,cr-at-eol', 'apply', '--no-index', '--whitespace=error-all']
    with prepare_stage(root, 'source-patch-check'):
        git(*args, '--check', str(patch_path), cwd=src)
    with prepare_stage(root, 'source-patch-apply'):
        git(*args, str(patch_path), cwd=src)
        extra=HERE/'officer-projection.patch'
        assert sha(extra)=='240fe7119abdd42c27da731fd4ee132344a1c19641dab3a8dae7c4cbcd69fa35','EXACT_APPROVED_OFFICER_PATCH'
        git(*args,'--check',str(extra),cwd=src)
        git(*args,str(extra),cwd=src)
    with prepare_stage(root, 'source-reg0814-third-stage'):
        stage=load(HERE/'v334-source-stages.json')['stages'][2]
        extra=HERE/'source-reg0814.patch'
        assert sha(extra)==stage['sha256'],'EXACT_APPROVED_REG0814_PATCH'
        git(*args,'--check',str(extra),cwd=src)
        git(*args,str(extra),cwd=src)
    with prepare_stage(root, 'source-empty-sqlite-fourth-stage'):
        stage=load(HERE/'v334-source-stages.json')['stages'][3]
        extra=HERE/'source-empty-sqlite.patch'
        assert sha(extra)==stage['sha256'],'EXACT_APPROVED_EMPTY_SQLITE_PATCH'
        git(*args,'--check',str(extra),cwd=src)
        git(*args,str(extra),cwd=src)
    with prepare_stage(root, 'source-alias-amcu-fifth-stage'):
        stage=load(HERE/'v334-source-stages.json')['stages'][4]
        extra=HERE/'source-alias-amcu.patch'
        assert sha(extra)==stage['sha256'],'EXACT_APPROVED_ALIAS_AMCU_PATCH'
        git(*args,'--check',str(extra),cwd=src)
        git(*args,str(extra),cwd=src)
    with prepare_stage(root, 'source-edr-performance-sixth-stage'):
        stage=load(HERE/'v334-source-stages.json')['stages'][5]
        extra=HERE/'source-edr-performance.patch'
        assert sha(extra)==stage['sha256'],'EXACT_APPROVED_EDR_PERFORMANCE_PATCH'
        git(*args,'--check',str(extra),cwd=src)
        git(*args,str(extra),cwd=src)
    with prepare_stage(root, 'source-readonly-permissions'):
        for p in src.rglob('*'):
            if p.is_file():
                p.chmod(365 if p.stat().st_mode & 73 else 292)
                os.chown(p, 0, 0)
            elif p.is_dir():
                p.chmod(365)
                os.chown(p, 0, 0)
        src.chmod(365)
        os.chown(src, 0, 0)
    with prepare_stage(root, 'source-identity-verification'):
        proof = source(src, posix=False)
        save(root / 'evidence/SOURCE-PRE.json', proof)
    closure = root / 'closure'
    closure.mkdir()
    for mode, d in load(HERE / 'closure.json').items():
        with prepare_stage(root, 'historical-closure-' + mode + '-identity'):
            assert git('rev-parse', d['ref'] + '^{tree}').decode().strip() == d['tree']
        hydrate(d['files'], closure / mode)
    with prepare_stage(root, 'historical-closure-readonly-permissions'):
        for p in closure.rglob('*'):
            if p.is_file():
                p.chmod(365 if p.stat().st_mode & 73 else 292)
            elif p.is_dir():
                p.chmod(365)
        closure.chmod(365)
    with prepare_stage(root, 'owned-runtime-setup-and-prepare-receipt'):
        work = root / 'work'
        work.mkdir()
        os.chown(work, 10001, 10001)
        work.chmod(448)
        save(work / 'OWNER.json', current(root))
        os.chown(work / 'OWNER.json', 10001, 10001)
        for n in ('containers', 'host'):
            (root / 'evidence' / n).mkdir()
            os.chown(root / 'evidence' / n, 10001, 10001)
        save(root / 'evidence/PHASE-prepare.json', {'status': 'PASS', 'owner': current(root), 'source': proof, 'closure': {k: {'ref': v['ref'], 'files': len(v['files'])} for k, v in load(HERE / 'closure.json').items()}, 'sourceCopies': 1, 'fullGitCopies': 0})

def image(root):
 owned(root);doc=load(HERE/'image-evidence.json');spec=CFG['image'];chosen=next(i for i in doc['images']if i['image']==spec['image']);repo=spec['image'].split('@')[0].removeprefix('ghcr.io/');token=None;gets=[]
 def get(path,blob=False):
  nonlocal token
  url='https://ghcr.io/v2/'+repo+('/blobs/'if blob else'/manifests/')+path
  headers={'Accept':'application/vnd.oci.image.index.v1+json, application/vnd.oci.image.manifest.v1+json, application/vnd.docker.distribution.manifest.v2+json'}
  if token:headers['Authorization']='Bearer '+token
  try:
   with urllib.request.urlopen(urllib.request.Request(url,headers=headers),timeout=60)as r:b=r.read()
  except urllib.error.HTTPError as e:
   if e.code!=401 or token is not None:raise
   credential=os.environ.get('GH_TOKEN');auth={}
   if credential:auth['Authorization']='Basic '+base64.b64encode((os.environ['GITHUB_ACTOR']+':'+credential).encode()).decode()
   with urllib.request.urlopen(urllib.request.Request('https://ghcr.io/token?service=ghcr.io&scope=repository:'+repo+':pull',headers=auth),timeout=60)as r:token=json.load(r)['token']
   return get(path,blob)
  assert 'sha256:'+hashlib.sha256(b).hexdigest()==path;gets.append({'digest':path,'blob':blob,'bytes':len(b)});return b
 indexdigest=spec['image'].split('@')[1];pins=[(indexdigest,False),(spec['runtimeManifestDigest'],False),(spec['configDigest'],True),(spec['attestationManifestDigest'],False)]+[(x,True)for x in chosen['provenanceDigests']]
 for digest,isblob in pins:assert get(digest,isblob)==base64.b64decode(doc['blobs'][digest]),'EXACT_OCI_PROVENANCE_DRIFT'
 p=NATIVE_RUN(['docker','pull',spec['image']],capture_output=True,text=True,timeout=600);save(root/'evidence/host/PULL.json',{'exitCode':p.returncode,'stdout':p.stdout,'stderr':p.stderr});assert p.returncode==0
 info=json.loads(NATIVE_RUN(['docker','image','inspect',spec['image']],capture_output=True,text=True,check=True).stdout)[0];assert info['Id']==spec['configDigest']and info['RootFS']['Layers']==chosen['diffIDList']and info['Architecture']=='amd64'and info['Os']=='linux'
 for k in ('User','Env','WorkingDir','Entrypoint','Cmd','Healthcheck','Labels'):assert info['Config'].get(k)==chosen['config']['config'].get(k),('PULLED_CONFIG',k)
 assert shutil.disk_usage(root).free>=30*1024**3
 save(root/'evidence/host/IMAGE.json',{'status':'PASS','owner':current(root),'immutableImage':spec['image'],'runtime':spec,'gets':gets,'inspect':info,'builds':0,'registryWrites':0,'historicalOriginPreserved':chosen['originalProof']})
def required(phase):
 if phase=='methods':return [('r2-'+mode+'-'+g,ids) for mode in ('production','sandbox') for g,ids in CFG['methodIDs'].items()]
 return [('r2-'+phase,load(HERE/'phase-ids.json')[phase])]

def semantic(folder,phase=None):
 try:
  folder=Path(folder);phase=phase or load(folder/'PLAN.json')['phase']
  if folder.name=='gate' and folder.parent.name in ('methods','akvatinta','interruption'):
   from final_preconditions import verify
   return verify(folder,sys.modules[__name__])
  assert phase in CFG['mandatoryPhases']+['resource-preview-backend']
  plan=load(folder/'PLAN.json');assert plan['phase']==phase
  want=required(phase);assert [(j['name'],j['expected'])for j in plan['jobs']]==want,'EXACT_MANDATORY_JOB_PLAN'
  proof=D_ORIGINAL_VERIFY(folder);binding=load(folder/'BINDING.json');assert binding['phase']==phase and binding['source']==CFG['frozenSource']|{'files':1519,'identitySHA256':CFG['sourceIdentitySHA256']}
  assert binding['owner']==current(ROOT)and binding['executionSHA256']==os.environ['R2_EXECUTION_SHA'],'CURRENT_PHASE_OWNER_EXECUTION'
  assert load(folder/'SOURCE-PRE.json')==load(folder/'SOURCE-POST.json')==binding['source']
  if phase in ('methods','browser','browser-extra','browser-parent','akvatinta','path-guards','startup'):
   from v332_execution import verify_native
   verify_native(folder,phase,ROOT/'source')
  if phase in ('v333-background','v333-contracts'):
   from v333_verify import verify_background,verify_contracts
   (verify_background if phase=='v333-background'else verify_contracts)(folder,current(ROOT))
  if phase=='browser':
   from v333_t1 import verify as verify_t1
   ident=load(HERE/'source-identity.json');hashes={r['path']:r['sha256']for r in ident['productEntries']+ident['validationEntries']}
   verify_t1(folder,current(ROOT),hashes,binding['source'])
  if phase=='current-oauth':
   from rc1_oauth import verify as verify_oauth
   verify_oauth(folder)
  if phase=='interruption':
   for mode in ('production','sandbox'):
    for kind in ('refresh','reconciliation','reader'):
     p=folder/(mode+'-'+kind);assert load(p/'KILLED.json')['exitCode']==-9;ready=load(p/'READY.json');assert load(p/'KILLED.json')['readySHA256']==sha(p/'READY.json');assert ready['ownerContext']['owner']==current(ROOT)and ready['ownerContext']['role']=='worker';d=load(p/'READBACK.json');assert d['ownerContext']['owner']==current(ROOT)and d['ownerContext']['role']=='readback'and d['freshPID']!=ready['pid']and d['killedPID']==ready['pid']and d['committedBusinessPreserved']is True;assert d['status']=='PASS'and all(d[n]is True for n in ('previousLastSuccessPreserved','noticeRevisionsPreserved','readerNoReplay','foreignOwnerRejected'))
  if phase=='resource-browser':assert load(ROOT/'evidence/host/PREVIEW-BACKEND.json')['owner']==current(ROOT)
  if phase=='resource-browser':
   from rc1_gate import verify_ui
   verify_ui(folder,current(ROOT))
  if phase in ('resource-flow','resource-category','resource-browser'):
   scenario=load(folder/'scenario.json');assert scenario['status']=='PASS'and scenario['id']==phase
   if phase=='resource-flow':
    from rc1_gate import verify_resource
    proof_current=verify_resource(folder,current(ROOT));assert scenario['currentRC1']==proof_current,'CURRENT_RESOURCE_RECEIPT_CHANGED'
   elif phase=='resource-category':assert scenario['rows']==10000 and scenario['nonexistent']==1000 and scenario['registry']==50000 and scenario['xlsxRows']==10000 and scenario['primaryRowsPreserved']is True and all(m['sqlStatements']>0 and m['seconds']>=0 for m in scenario['measurements'].values())
   else:
    native=scenario['native'];assert native['status']=='PASS'and native['rows']==10000 and native['targetCgroupVerified']is True and native['separateBackendCgroup']is True and not native['pageErrors']and not native['metricErrors']and(folder/'first-preview/first-preview.png').stat().st_size>0
  return proof
 except FileNotFoundError as error:
  import traceback
  try:
   diagnostic_path=Path(folder).parent/'COLLECTION-FILE-NOT-FOUND.json'
   if diagnostic_path.exists():error.add_note('First collection FileNotFound diagnostic retained: '+str(diagnostic_path))
   else:save(diagnostic_path,{'status':'FAIL','phase':phase,'owner':current(ROOT),'gateRoot':str(folder),'errno':error.errno,'filename':error.filename,'filename2':error.filename2,'failingOperations':[{'file':f.filename,'line':f.lineno,'function':f.name,'operation':f.line}for f in traceback.extract_tb(error.__traceback__)],'traceback':traceback.format_exc(),'primaryFailurePreserved':True})
  except Exception as diagnostic_error:error.add_note('Collection diagnostic persistence failed: '+repr(diagnostic_error))
  raise

def kernel(container,folder):
 p=NATIVE_RUN(['docker','inspect',container],capture_output=True,text=True,check=True);info=json.loads(p.stdout)[0];pid=info['State']['Pid'];assert info['State']['Running']and pid>0
 proc=Path('/proc')/str(pid);line=next(s for s in(proc/'cgroup').read_text().splitlines()if s.startswith('0::'));cg=(Path('/sys/fs/cgroup')/line[3:].lstrip('/')).resolve();assert cg.is_relative_to('/sys/fs/cgroup');raw={n:(cg/n).read_text()for n in ['cpu.max','memory.max','memory.swap.max','memory.current','memory.peak','memory.swap.current','memory.events','cpu.stat','cgroup.procs']}
 assert info['Config']['User']=='10001:10001'and info['HostConfig']['ReadonlyRootfs']is True
 phase=folder.name;expected={'/evidence','/gate-inputs/closure','/candidate','/execution','/work'}|({'/tmp'}if profile(phase).get('tmp')=='disk-bind'else set());mounts=[m for m in info['Mounts']if m['Type']=='bind'];assert {m['Destination']for m in mounts}==expected
 for m in mounts:
  if m['Destination']in ('/candidate','/execution','/gate-inputs/closure'):assert m['RW']is False
  else:assert m['RW']is True
 network=info['HostConfig']['NetworkMode'];assert network=='none'if phase!='resource-browser'else network=='container:'+load(ROOT/'evidence/host/PREVIEW-BACKEND.json')['containerId']
 if phase in ('resource-flow','resource-category','resource-preview-backend'):assert len(raw['cgroup.procs'].split())==1,'TARGET_ONE_BACKEND_PROCESS'
 save(folder/'CGROUP-COMPLETION.json',{'containerId':container,'observedAt':time.time(),'path':str(cg),'raw':raw,'mountinfo':(proc/'mountinfo').read_text()});assert all(int(line.split()[1])==0 for line in raw['memory.events'].splitlines()if line.split()[0]in ('oom','oom_kill'));assert raw['memory.swap.current'].strip()=='0'
 return info,raw
def profile(phase):return CFG['profiles']['target'if phase in ('resource-flow','resource-category','resource-preview-backend')else'browser'if phase=='resource-browser'else'technical']
def create_adapter(args,phase,folder):
 # Only create bindings change. Primary/always inspect/log/exit assessment remains driver4.
 p=profile(phase);image=CFG['image']['image'];at=args.index(image);base=args[:at];assert base[0]=='docker'and base[1]=='create'
 for flag,value in [('--memory',p['memory']),('--cpus',p['cpus']),('--shm-size',p['shm'])]:base[base.index(flag)+1]=value
 if '--tmpfs'in base:
  n=base.index('--tmpfs');del base[n:n+2]
 base+=['--memory-swap',p['swap'],'--no-healthcheck','--workdir','/candidate','--mount','type=bind,src='+str(ROOT/'source')+',dst=/candidate,readonly','--mount','type=bind,src='+str(HERE)+',dst=/execution,readonly','--mount','type=bind,src='+str(ROOT/'work')+',dst=/work','-e','PYTHONPATH=/execution:/execution/adapters:/candidate:/candidate/validation','--entrypoint','python']
 if p.get('tmp')=='disk-bind':
  tmp=ROOT/'disk-tmp'/phase;tmp.mkdir(parents=True);os.chown(tmp,10001,10001);tmp.chmod(0o700);fs=json.loads(NATIVE_RUN(['findmnt','--json','--target',str(tmp)],capture_output=True,text=True,check=True).stdout);assert all(f['fstype']not in ('tmpfs','ramfs')for f in fs['filesystems']);save(folder/'TMP-FS.json',fs);base+=['--mount','type=bind,src='+str(tmp)+',dst=/tmp']
 else:base+=['--tmpfs','/tmp:rw,nosuid,nodev,size='+p['tmpfs']]
 role='browser'if phase in ('browser','browser-extra','browser-parent','resource-browser')else'backend';case='r2-browser'if phase in ('browser','browser-extra','browser-parent')else'r2-first-preview-10000-reg50000'if phase=='resource-browser'else phase
 if phase=='resource-browser':
  backend=load(ROOT/'evidence/host/PREVIEW-BACKEND.json');base[base.index('--network')+1]='container:'+backend['containerId']
 save(folder/'CONTEXT.json',{'owner':current(ROOT),'role':role,'case':{'id':case},'phase':phase})
 os.chown(folder/'CONTEXT.json',10001,10001);(folder/'CONTEXT.json').chmod(0o444)
 command=['-B','/execution/r2_runtime.py','--phase',phase,'--output','/evidence/gate']
 if phase in('v333-background','v333-contracts'):command=['-B','/execution/v333_runtime.py','--phase',phase,'--output','/evidence/gate']
 if phase in ('methods','akvatinta','interruption'):command=['-B','/execution/final_precondition_runtime.py','--phase',phase,'--output','/evidence/gate']
 if phase=='reg0814':command=['-B','/execution/adapters/v334_home.py']
 if role=='browser':command=['-B','/execution/adapters/'+('browser_home.py'if phase in ('browser','browser-extra','browser-parent')else'resource_browser_home.py')]
 if phase=='resource-preview-backend':command=['-B','/execution/r2_scenarios.py','preview-backend','/evidence/gate']
 if phase in ('resource-flow','resource-category'):command=['-B','/execution/r2_scenarios.py',phase,'/evidence/gate']
 base+=['-e','R2_EXECUTION_SHA='+os.environ['R2_EXECUTION_SHA']]
 return base+[image]+command
def docker_bound(args,*a,**kw):
 if args and args[0]=='docker'and len(args)>1:
  if args[1]=='create':
   mount=next(x for x in args if isinstance(x,str)and x.startswith('type=bind,src=')and x.endswith(',dst=/evidence'));folder=Path(mount.split('src=',1)[1].rsplit(',dst=',1)[0]);phase=folder.name
   if not phase.startswith('selfcheck-'):args=create_adapter(list(args),phase,folder)
   p=NATIVE_RUN(args,*a,**kw)
   if p.returncode==0:
    with LOCK:CREATE[p.stdout.strip()]={'folder':str(folder),'phase':phase}
   return p
  if args[1]=='wait':
   id=args[2];ctx=CREATE.get(id)
   if ctx and not ctx['phase'].startswith('selfcheck-'):
    folder=Path(ctx['folder']);phase=ctx['phase'];end=time.monotonic()+CFG['phaseDeadlines'].get(phase,900);listen_captured=False
    while True:
     raw=NATIVE_RUN(['docker','inspect',id],capture_output=True,text=True,check=True);info=json.loads(raw.stdout)[0]
     if not info['State']['Running']:break
     if phase=='v333-background'and(folder/'gate/diagnostic/READY-TO-OBSERVE.json').is_file()and not(folder/'HOST-VERIFIED.json').exists():
      ready=load(folder/'gate/diagnostic/READY-TO-OBSERVE.json');assert ready['owner']==current(ROOT)and ready['beforeFixtureAndJob']is True
      kernel(id,folder);save(folder/'HOST-VERIFIED.json',{'owner':current(ROOT),'containerID':id})
     server=folder/'gate/job'/('resource-flow'if phase=='resource-flow'else'preview-backend')/'SERVER-PROFILE.json'
     if phase in ('resource-flow','resource-preview-backend')and not listen_captured and server.is_file():
      s=load(server);pid=info['State']['Pid'];p=NATIVE_RUN(['nsenter','-t',str(pid),'-n','ss','-lnt'],capture_output=True,text=True,timeout=20);save(folder/'LISTEN.json',{'exitCode':p.returncode,'stdout':p.stdout,'stderr':p.stderr,'profile':s,'containerId':id});assert p.returncode==0 and s['requestQueueSize']==128 and any(':'+str(s['socket'][1])in row and row.split()[2]=='128'for row in p.stdout.splitlines()[1:]),'ACTUAL_KERNEL_BACKLOG128';listen_captured=True
     done=(folder/'TRANSPORT-RESULT.json').is_file()if phase in ('browser','browser-extra','browser-parent','resource-browser','reg0814')else(folder/'gate/ARTIFACTS.json').is_file()
     if done:
      _,metrics=kernel(id,folder);p=profile(phase);assert metrics['memory.max'].strip()==str(2*1024**3 if p['memory']=='2g'else 4*1024**3 if p['memory']=='4g'else 12*1024**3);quota,period=metrics['cpu.max'].split();assert int(quota)/int(period)==float(p['cpus']);assert metrics['memory.swap.max'].strip()=='0';save(folder/'HOST-CAPTURED.json',{'owner':current(ROOT),'containerId':id,'observedAt':time.time()});break
     assert time.monotonic()<end,'PHASE_DEADLINE';time.sleep(.1)
    kw['timeout']=140
 return NATIVE_RUN(args,*a,**kw)
VALIDATION_IMPORT_CONTEXT=None
def initialize_validation(root):
 """Only the exact owned frozen source may supply host validation modules."""
 import atexit,importlib.machinery
 from v332_union import source_imports,module_origin
 global VALIDATION_IMPORT_CONTEXT
 root=Path(root);owned(root)
 assert root.is_absolute()and '..'not in root.parts and root==root.resolve(strict=True)and not root.is_symlink()and not getattr(root,'is_junction',lambda:False)(),'VALIDATION_OWNED_ROOT'
 assert not os.environ.get('PYTHONPATH')and not os.environ.get('PYTHONHOME'),'UNTRUSTED_VALIDATION_IMPORT_ENV'
 src=root/'source';directory=src/'validation'
 assert src==src.resolve(strict=True)and not src.is_symlink()and not getattr(src,'is_junction',lambda:False)(),'VALIDATION_SOURCE_ROOT'
 proof=source(src,posix=False);ident=load(HERE/'source-identity.json')
 assert proof==CFG['frozenSource']|{'files':1519,'identitySHA256':CFG['sourceIdentitySHA256']}and len(ident['productEntries'])==1477 and len(ident['validationEntries'])==42,'VALIDATION_EXACT_SOURCE1519'
 entries={r['path']:r for r in ident['productEntries']+ident['validationEntries']}
 assert directory==directory.resolve(strict=True)and not directory.is_symlink()and not getattr(directory,'is_junction',lambda:False)(),'VALIDATION_PACKAGE_PATH'
 assert sha(directory/'v330_ci_driver_v4.py')==CFG['driverSHA256'],'VALIDATION_DRIVER_PIN'
 spec=importlib.machinery.PathFinder.find_spec('validation',sys.path)
 if spec is not None:
  assert spec.origin is None and list(spec.submodule_search_locations or[])and all(Path(p)==directory for p in spec.submodule_search_locations),'SHADOW_VALIDATION_IMPORT_PATH'
 for name,module in list(sys.modules.items()):
  if name=='validation'or name.startswith('validation.'):module_origin(name,module,src,entries)
 if VALIDATION_IMPORT_CONTEXT is None:
  context=source_imports(src,entries);context.__enter__();VALIDATION_IMPORT_CONTEXT=(root,current(root),context)
  atexit.register(context.__exit__,None,None,None)
 else:assert VALIDATION_IMPORT_CONTEXT[0]==root and VALIDATION_IMPORT_CONTEXT[1]==current(root),'FOREIGN_VALIDATION_CONTEXT_REUSE'
 modules=[module_origin(n,m,src,entries)for n,m in sorted(sys.modules.items())if n=='validation'or n.startswith('validation.')]
 assert all('validation.'+n in sys.modules for n in('v330_gate_accounting_v3','v330_gate_artifacts_v3','v330_ci_driver_v4')),'MANDATORY_VALIDATION_IMPORTS'
 return {'source':proof,'packagePath':str(directory),'modules':[m for m in modules if m is not None]}

def driver(root):
 global ROOT,D,D_ORIGINAL_VERIFY
 ROOT=root;initialize_validation(root);import validation.v330_ci_driver_v4 as d
 assert sha(Path(d.__file__))==CFG['driverSHA256'];D=d;D_ORIGINAL_VERIFY=d.verify;d.verify=semantic;d.subprocess.run=docker_bound;return d
def selfcheck(root):
 d=driver(root);base=root/'evidence/containers';rows=[d.run_container(CFG['image']['image'],base/('selfcheck-'+s),root/'closure','64m','1',s)for s in ('success','fail','kill','oom')];proof={'status':'PASS'if all(x['status']=='PASS'for x in rows)else'FAIL','image':CFG['image']['image'],'results':rows};save(base/'RETENTION-SELF-CHECK.json',proof);d.validate_selfcheck(base,CFG['image']['image']);assert proof['status']=='PASS';save(root/'evidence/PHASE-retention.json',{'status':'PASS','owner':current(root)})
def phase(root,name):
 owned(root);assert load(root/'evidence/PHASE-retention.json')['status']=='PASS';earlier=CFG['mandatoryPhases'][:CFG['mandatoryPhases'].index(name)]
 for p in earlier:assert load(root/'evidence'/('PHASE-'+p+'.json'))['status']=='PASS'
 d=driver(root);p=profile(name)
 if name=='resource-browser':
  errors=[]
  def backend():
   try:
    result=d.run_container(CFG['image']['image'],root/'evidence/containers/resource-preview-backend',root/'closure','2g','1');assert result['status']=='PASS';save(root/'evidence/PHASE-resource-preview-backend.json',{'status':'PASS','owner':current(root),'external':result})
   except BaseException as e:errors.append(repr(e))
  t=threading.Thread(target=backend);t.start();end=time.monotonic()+120
  while True:
   entries=[(k,v)for k,v in CREATE.items()if v['phase']=='resource-preview-backend']
   if entries and(root/'evidence/containers/resource-preview-backend/gate/SERVER-READY.json').is_file():break
   assert not errors and time.monotonic()<end,'PREVIEW_BACKEND_READY';time.sleep(.1)
  id=entries[0][0];save(root/'evidence/host/PREVIEW-BACKEND.json',{'containerId':id,'owner':current(root)})
  primary=None;stop_error=None
  try:result=d.run_container(CFG['image']['image'],root/'evidence/containers'/name,root/'closure',p['memory'],p['cpus'])
  except BaseException as error:primary=error
  finally:
   try:NATIVE_RUN(['docker','kill','--signal','TERM',id],capture_output=True,check=True)
   except BaseException as error:stop_error=repr(error)
   t.join(140)
   save(root/'evidence/host/BROWSER-LIFECYCLE.json',{'owner':current(root),'primaryError':repr(primary)if primary else None,'stopError':stop_error,'backendErrors':errors,'backendThreadStopped':not t.is_alive(),'primaryStatusesUnchanged':True})
  if primary is not None:raise primary
  assert not t.is_alive()and not errors and stop_error is None,'PREVIEW_BACKEND_SHUTDOWN'
 else:result=d.run_container(CFG['image']['image'],root/'evidence/containers'/name,root/'closure',p['memory'],p['cpus'])
 assert result['status']=='PASS';save(root/'evidence'/('PHASE-'+name+'.json'),{'status':'PASS','owner':current(root),'external':result})
def collect(root):
 owned(root)
 try:prepared=load(root/'evidence/PHASE-prepare.json')
 except (OSError,ValueError):prepared=None
 expected_source=CFG['frozenSource']|{'files':1519,'identitySHA256':CFG['sourceIdentitySHA256']}
 if not isinstance(prepared,dict)or prepared.get('status')!='PASS'or prepared.get('owner')!=current(root)or prepared.get('source')!=expected_source:
  preserve_prepare_failure(root,'PREPARE_NOT_COMPLETE');raise RuntimeError('PREPARE_NOT_COMPLETE_DIAGNOSTICS_PRESERVED')
 if not(root/'source/validation/v330_ci_driver_v4.py').is_file():
  preserve_prepare_failure(root,'VALIDATION_DRIVER_UNAVAILABLE');raise RuntimeError('PREPARE_DIAGNOSTICS_PRESERVED_DRIVER_UNAVAILABLE')
 d=driver(root);report=d.collect_existing(root/'evidence/containers');save(root/'evidence/host/ALWAYS.json',report)
 errors=[]
 for receipt in(root/'evidence/containers').rglob('EXTERNAL-RESULT.json'):
  state=load(receipt);id=state.get('containerId');name=state.get('container');assert re.fullmatch(r'pqm-v330-v3-[0-9a-f]{16}',name or'')and re.fullmatch('[0-9a-f]{64}',id or'')
  info=json.loads(NATIVE_RUN(['docker','inspect',id],capture_output=True,text=True,check=True).stdout)[0];assert info['Name'].lstrip('/')==name and info['Config']['Image']==CFG['image']['image']
  if info['State']['Running']:errors.append({'container':id,'error':'Still running after primary failure; diagnostic preserved before stopping'});NATIVE_RUN(['docker','kill',id],capture_output=True,check=True);NATIVE_RUN(['docker','wait',id],capture_output=True,timeout=30)
  NATIVE_RUN(['docker','rm',id],capture_output=True,check=True)
 # Retain original failed native jobs/owned DBs that aborted before the normal
 # phase copy. Byte-identical evidence is linked by path, not copied again.
 if any(not(root/'evidence'/('PHASE-'+p+'.json')).is_file()for p in CFG['mandatoryPhases']):
  index={sha(p):p.relative_to(root/'evidence').as_posix()for p in(root/'evidence').rglob('*')if p.is_file()};links=[]
  for p in(root/'work').rglob('*'):
   if not p.is_file():continue
   assert not p.is_symlink()and p.resolve().is_relative_to((root/'work').resolve());digest=sha(p)
   if digest not in index:
    dest=root/'evidence/host/FAILED-OWN-WORK'/p.relative_to(root/'work');dest.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(p,dest);index[digest]=dest.relative_to(root/'evidence').as_posix()
   links.append({'original':p.relative_to(root/'work').as_posix(),'bytes':p.stat().st_size,'sha256':digest,'artifactPath':index[digest]})
  save(root/'evidence/host/FAILED-WORK-INDEX.json',{'syntheticOwnedOnly':True,'files':links,'primaryStatusesUnchanged':True})
 save(root/'evidence/host/CLEANUP.json',{'status':'FAIL'if errors else'PASS','errors':errors,'primaryStatusesUnchanged':True,'source':source(root/'source',posix=False)})
 assert report['status']=='PASS'and not errors
def boundary_path(root,name,*,exists=True):
 root=Path(root);assert root.is_absolute()and '..'not in root.parts and root==root.resolve(strict=True),'BOUNDARY_ROOT_IDENTITY'
 owned(root);evidence=root/'evidence';assert evidence.is_dir()and evidence==evidence.resolve(strict=True)and not evidence.is_symlink()and not getattr(evidence,'is_junction',lambda:False)(),'BOUNDARY_EVIDENCE_PATH'
 path=evidence/name;assert path.parent==evidence and name in('PLATFORM-PREFLIGHT.json','PREFLIGHT-BEFORE-PREPARE.json','PREFLIGHT-AFTER-PREPARE.json','PREFLIGHT-PREPARE-PROOF.json'),'BOUNDARY_REGISTERED_FILE'
 if exists:assert path.is_file()and path==path.resolve(strict=True)and not path.is_symlink()and path.stat().st_nlink==1,'BOUNDARY_FILE_IDENTITY'
 else:assert not path.exists()and not path.is_symlink(),'BOUNDARY_FILE_ALREADY_EXISTS'
 return path

def exclusive_boundary_json(root,name,data):
 path=boundary_path(root,name,exists=False);flags=os.O_WRONLY|os.O_CREAT|os.O_EXCL|getattr(os,'O_NOFOLLOW',0)
 fd=os.open(path,flags,0o600)
 with os.fdopen(fd,'w',encoding='utf8')as stream:json.dump(data,stream,ensure_ascii=False,indent=2);stream.flush();os.fsync(stream.fileno())
 if os.name=='posix':
  fd=os.open(path.parent,os.O_RDONLY)
  try:os.fsync(fd)
  finally:os.close(fd)

def measure_preflight(root,stage):
 assert stage in('before_prepare','after_prepare');path=boundary_path(root,'PLATFORM-PREFLIGHT.json')
 record={'stage':stage,'owner':current(root),'canonicalReceiptPath':str(path),'bytes':path.stat().st_size,'sha256':sha(path),'monotonic_ns':time.monotonic_ns(),'utc_ns':time.time_ns()}
 exclusive_boundary_json(root,'PREFLIGHT-'+('BEFORE'if stage=='before_prepare'else'AFTER')+'-PREPARE.json',record)
 return record

def check_before_preflight(root):
 before=load(boundary_path(root,'PREFLIGHT-BEFORE-PREPARE.json'));path=boundary_path(root,'PLATFORM-PREFLIGHT.json')
 assert before['stage']=='before_prepare'and before['owner']==current(root)and before['canonicalReceiptPath']==str(path),'BOUNDARY_BEFORE_BINDING'
 assert re.fullmatch('[0-9a-f]{64}',before['sha256'])and before['sha256']==sha(path)and before['bytes']==path.stat().st_size,'BOUNDARY_BEFORE_DIGEST'
 assert type(before['bytes'])is int and before['bytes']>0 and type(before['utc_ns'])is int and before['utc_ns']>0,'BOUNDARY_BEFORE_MEASUREMENT'
 return before

def verify_preflight_boundary(root,*,write=False):
 before=check_before_preflight(root);after=load(boundary_path(root,'PREFLIGHT-AFTER-PREPARE.json'));path=boundary_path(root,'PLATFORM-PREFLIGHT.json')
 assert after['stage']=='after_prepare'and after['owner']==current(root)and after['canonicalReceiptPath']==str(path),'BOUNDARY_AFTER_BINDING'
 assert before['sha256']==after['sha256']==sha(path)and before['bytes']==after['bytes']==path.stat().st_size,'BOUNDARY_DIGEST_MISMATCH'
 assert type(after['bytes'])is int and after['bytes']>0 and type(after['utc_ns'])is int and after['utc_ns']>0,'BOUNDARY_AFTER_MEASUREMENT'
 assert type(before['monotonic_ns'])is int and type(after['monotonic_ns'])is int and 0<before['monotonic_ns']<=after['monotonic_ns'],'BOUNDARY_MEASUREMENT_ORDER'
 proof={'status':'PASS','owner':current(root),'canonicalReceiptPath':str(path),'beforeSHA256':before['sha256'],'afterSHA256':after['sha256'],'beforeMeasurementSHA256':sha(boundary_path(root,'PREFLIGHT-BEFORE-PREPARE.json')),'afterMeasurementSHA256':sha(boundary_path(root,'PREFLIGHT-AFTER-PREPARE.json'))}
 if write:exclusive_boundary_json(root,'PREFLIGHT-PREPARE-PROOF.json',proof)
 else:assert load(boundary_path(root,'PREFLIGHT-PREPARE-PROOF.json'))==proof,'BOUNDARY_REQUIRED_PROOF'
 return proof

def complete_preflight_boundary(root):
 receipt=load(Path(root)/'evidence/PHASE-prepare.json');assert receipt['status']=='PASS'and receipt['owner']==current(root),'BOUNDARY_PREPARE_NOT_COMPLETE'
 measure_preflight(root,'after_prepare');return verify_preflight_boundary(root,write=True)

def early_evidence(root,stage):
 assert stage in('preflight','prepare'),'EARLY_EVIDENCE_STAGE'
 root=Path(root);runner=Path(os.environ['RUNNER_TEMP'])
 def plain(path,directory):
  assert path.is_absolute()and '..'not in path.parts and path==path.resolve(strict=True),'EARLY_PATH_IDENTITY'
  assert not path.is_symlink()and not getattr(path,'is_junction',lambda:False)(),'EARLY_PATH_ALIAS'
  assert path.is_dir()if directory else path.is_file(),'EARLY_PATH_TYPE'
  if not directory:assert path.stat().st_nlink==1,'EARLY_HARDLINK_FILE'
 plain(runner,True);assert root!=runner and root.is_relative_to(runner),'EARLY_ROOT_OUTSIDE_RUNNER'
 for parent in reversed(root.parents):
  if parent.is_relative_to(runner):plain(parent,True)
 plain(root,True)
 assert {p.name for p in root.iterdir()}=={'OWNER.json','evidence'},'EARLY_STALE_OR_FOREIGN_ROOT'
 evidence=root/'evidence';plain(evidence,True);plain(root/'OWNER.json',False)
 expected={'BOOTSTRAP.json','original-run-root'}|({'PLATFORM-PREFLIGHT.json','PREFLIGHT-BEFORE-PREPARE.json'}if stage=='prepare'else set())
 assert {p.name for p in evidence.iterdir()}==expected,'EARLY_STALE_OR_FOREIGN_EVIDENCE'
 original=evidence/'original-run-root';plain(original,True)
 assert {p.name for p in original.iterdir()}=={'OWNER.json'},'EARLY_ORIGINAL_OWNER_INVENTORY'
 files=[root/'OWNER.json',original/'OWNER.json',evidence/'BOOTSTRAP.json']
 if stage=='prepare':files.extend([evidence/'PLATFORM-PREFLIGHT.json',evidence/'PREFLIGHT-BEFORE-PREPARE.json'])
 for path in files:plain(path,False)
 owned(root);owner=current(root)
 assert(root/'OWNER.json').read_bytes()==(original/'OWNER.json').read_bytes(),'EARLY_ORIGINAL_OWNER_BYTES'
 bootstrap=load(evidence/'BOOTSTRAP.json');assert bootstrap['status']=='STARTED'and bootstrap['owner']==owner,'EARLY_BOOTSTRAP_OWNER'
 if os.name=='posix':
  uid=root.stat().st_uid;gid=root.stat().st_gid
  for path in[root,evidence,original,*files]:
   s=path.stat();assert s.st_uid in(uid,os.geteuid())and s.st_gid in(gid,os.getegid())and s.st_mode&0o022==0,'EARLY_OS_OWNERSHIP_MODE'
 if stage=='prepare':
  receipt=load(evidence/'PLATFORM-PREFLIGHT.json')
  assert receipt['status']=='PASS'and receipt['owner']==owner,'EARLY_PREFLIGHT_OWNER_STATUS'
  check_before_preflight(root)
 return evidence

def persist_preflight(root,record):
 evidence=early_evidence(root,'preflight')
 assert record['status']=='PASS'and record['owner']==current(root),'PREFLIGHT_RECORD_OWNER'
 flags=os.O_WRONLY|os.O_CREAT|os.O_EXCL|getattr(os,'O_NOFOLLOW',0)
 fd=os.open(evidence/'PLATFORM-PREFLIGHT.json',flags,0o600)
 with os.fdopen(fd,'w',encoding='utf8')as stream:json.dump(record,stream,ensure_ascii=False,indent=2);stream.flush();os.fsync(stream.fileno())
 if os.name=='posix':
  fd=os.open(evidence,os.O_RDONLY)
  try:os.fsync(fd)
  finally:os.close(fd)
 measure_preflight(root,'before_prepare')

def platform_preflight(root):
 early_evidence(root,'preflight');assert sys.platform.startswith('linux')and os.geteuid()==0,'FRESH_LINUX_ROOT_HOST'
 server=json.loads(NATIVE_RUN(['docker','version','--format','{{json .Server}}'],capture_output=True,text=True,check=True,timeout=30).stdout)
 assert server['Os']=='linux'and server['Arch']=='amd64'and server['Version'],'FRESH_DOCKER_PLATFORM'
 free=shutil.disk_usage(root).free;assert free>=30*1024**3,'HOST_DISK_RESERVE_30GIB'
 persist_preflight(root,{'status':'PASS','owner':current(root),'observedAt':time.time(),'platform':sys.platform,'uid':os.geteuid(),'dockerServer':server,'freeBytes':free,'hostCpuCount':os.cpu_count(),'meminfo':Path('/proc/meminfo').read_text(),'cgroup':Path('/proc/self/cgroup').read_text(),'builds':0,'settingsChanges':0})

def completion_lifecycle(root):
 owner=current(root);proof=CFG['frozenSource']|{'files':1519,'identitySHA256':CFG['sourceIdentitySHA256']}
 base=root/'evidence/containers';browser=base/'resource-browser';backend=base/'resource-preview-backend'
 for folder,role in((backend,'preview-backend'),):
  listen=load(folder/'LISTEN.json');server=load(folder/'gate/job'/role/'SERVER-PROFILE.json');external=load(folder/'EXTERNAL-RESULT.json')
  assert type(listen['exitCode'])is int and listen['exitCode']==0 and listen['profile']==server and listen['containerId']==external['containerId'],'E01_KERNEL_LISTENER_PROOF'
  assert server['requestQueueSize']==128 and server['uid']==10001 and server['constructorOnly']is True and server['class'].endswith('.ExclusiveThreadingHTTPServer'),'E01_SERVER_PROFILE'
  assert any(':'+str(server['socket'][1])in row and row.split()[2]=='128'for row in listen['stdout'].splitlines()[1:]),'E01_ACTUAL_BACKLOG128'
 home=load(browser/'HOME-RUNTIME.json');transport=load(browser/'TRANSPORT-RESULT.json')
 assert home['status']==transport['status']=='PASS'and type(home['childExitCode'])is int and home['childExitCode']==0 and type(transport['nativeExitCode'])is int and transport['nativeExitCode']==0,'E02_NATIVE_EXIT'
 assert home['context']['owner']==transport['context']['owner']==owner and home['runtimeRemoved']is True and not home['cleanupErrors']and home['defaultHomeModified']is False,'E02_OWNER_CLEANUP'
 assert home['uid']==home['gid']==10001 and home['changedKeys']==['HOME','TEMP','TMP','TMPDIR']and home['home']['uid']==home['home']['gid']==10001 and home['home']['mode']=='0o700','E02_PRIVATE_HOME'
 assert home['writeProofs']and all(p['status']=='PASS'for p in home['writeProofs'])and home['crashpadWrite']['status']=='PASS','E02_WRITE_PROOFS'
 assert load(browser/'SOURCE-BEFORE.json')==load(browser/'SOURCE-AFTER.json')==proof,'E02_SOURCE_IDENTITY'
 from adapters.resource_browser_home import roles
 rows=[json.loads(line)['process']for line in(browser/'HOME-PROCESSES.jsonl').read_text().splitlines()]
 actual=roles(rows,home['home']['path'],wrapper_pid=home['wrapperPID'],environment=home['environment'])
 assert all(actual.values())and actual==home['effectiveInheritance'],'E02_ACTUAL_PROCESS_INHERITANCE'
 lifecycle=load(root/'evidence/host/BROWSER-LIFECYCLE.json');assert lifecycle['owner']==owner and lifecycle['primaryError']is None and lifecycle['stopError']is None and not lifecycle['backendErrors']and lifecycle['backendThreadStopped']is True,'CURRENT_BACKEND_LIFECYCLE'
 ready=load(backend/'gate/SERVER-READY.json');assert ready['listenerBound']is True and ready['ownerContext']['owner']==owner and ready['ownerContext']['role']=='preview-backend','CURRENT_BACKEND_READY'
 assert load(root/'evidence/host/PREVIEW-BACKEND.json')['containerId']==load(backend/'EXTERNAL-RESULT.json')['containerId'],'CURRENT_BACKEND_CONTAINER_BINDING'
 return {'status':'PASS','owner':owner,'E01':'PRIOR_ACTUAL_RESOURCE_FLOW_PLUS_FRESH_BACKEND','E02':'ACTUAL_STORED_PRIVATE_HOME_PROCESS_PROOFS','backendLifecycle':'PASS'}

def prior_metadata(root,label='primary'):
 assert label=='primary'
 pin=CFG['priorEvidence']
 def get(route):
  p=NATIVE_RUN(['gh','api','--method','GET','repos/'+CFG['repository']+route],capture_output=True,text=True,check=True);return json.loads(p.stdout)
 return get('/actions/artifacts/'+str(pin['artifact'])),get('/actions/runs/'+str(pin['run']))

def verify_priors(root,*,fresh=False,observations=None):
 folder=root/'prior/primary'
 if fresh:metadata,run=prior_metadata(root)
 else:metadata,run=load(folder/'metadata.json'),load(folder/'run.json')
 if observations is not None:observations['primary']={'artifactMetadata':metadata,'runMetadata':run,'freshGET':fresh,'observedAt':time.time()}
 path=folder/'original.zip';assert not path.is_symlink()and path.stat().st_mode&0o222==0,'ORIGINAL_PRIOR_ZIP_MUST_REMAIN_READONLY'
 from rc1_historical import verify_archive
 return {'primary':verify_archive(path,root/'source',metadata,run)}

def import_prior(root):
 verify_preflight_boundary(root)
 owned(root);folder=root/'prior/primary';folder.mkdir(parents=True,mode=0o700)
 metadata,run=prior_metadata(root);pin=CFG['priorEvidence']
 with(folder/'original.zip').open('xb')as output:
  NATIVE_RUN(['gh','api','--method','GET','repos/'+CFG['repository']+'/actions/artifacts/'+str(pin['artifact'])+'/zip'],stdout=output,stderr=subprocess.PIPE,check=True)
 (folder/'original.zip').chmod(0o444);save(folder/'metadata.json',metadata);save(folder/'run.json',run)
 observations={};proofs=verify_priors(root,observations=observations)
 save(root/'evidence/PRIOR-EVIDENCE.json',{'status':'PASS','currentOwner':current(root),'historicalComponentsOnly':True,'priors':proofs,'originalMetadata':observations,'priorZIPRetainedOutsideExportUntilFinal':True})

def validate(root):
 verify_preflight_boundary(root)
 owned(root);priors=verify_priors(root);record=load(root/'evidence/PRIOR-EVIDENCE.json');assert record['status']=='PASS'and record['currentOwner']==current(root)and record['priors']==priors and record['historicalComponentsOnly']is True,'PRIOR_APPLICABILITY_REQUIRED';assert(root/'OWNER.json').read_bytes()==(root/'evidence/original-run-root/OWNER.json').read_bytes(),'ORIGINAL_ROOT_OWNER_BYTES';d=driver(root)
 platform=load(root/'evidence/PLATFORM-PREFLIGHT.json');assert platform['status']=='PASS'and platform['owner']==current(root),'CURRENT_PLATFORM_PREFLIGHT_REQUIRED'
 for p in ['prepare','retention']+CFG['mandatoryPhases']:
  row=load(root/'evidence'/('PHASE-'+p+'.json'));assert row['status']=='PASS'and row['owner']==current(root),p
 assert load(root/'evidence/host/IMAGE.json')['status']=='PASS'and load(root/'evidence/host/ALWAYS.json')['status']=='PASS'and load(root/'evidence/host/CLEANUP.json')['status']=='PASS'
 assert load(root/'evidence/PHASE-resource-preview-backend.json')['status']=='PASS'
 d.validate_selfcheck(root/'evidence/containers',CFG['image']['image'])
 for name in ['selfcheck-'+s for s in ('success','fail','kill','oom')]+CFG['mandatoryPhases']+['resource-preview-backend']:
  folder=root/'evidence/containers'/name;state=load(folder/'EXTERNAL-RESULT.json');before=load(folder/'container-inspect-always.json')[0];after=load(folder/'container-inspect-always-after-logs.json')[0];logs=load(folder/'container-always-retrieval.json');assessment=d.assess(folder,state,before,after,logs,prior=True);assert assessment['status']=='PASS',('FINAL_CURRENT_RUNTIME',name,assessment)
  if not name.startswith('selfcheck-'):
   assert load(root/'evidence'/('PHASE-'+name+'.json'))['external']==state
   cgroup=load(folder/'CGROUP-COMPLETION.json');assert cgroup['containerId']==state['containerId']and cgroup['raw']['memory.peak'].strip().isdigit()
 completion_lifecycle(root)
 assert source(root/'source',posix=False)==load(root/'evidence/SOURCE-PRE.json')
 from rc1_gate import final as current_rc1_final
 rc1=current_rc1_final(root/'evidence',current(root),os.environ['R2_EXECUTION_SHA'])
 return {'status':'PASS','owner':current(root),'currentPhases':CFG['mandatoryPhases'],'coverage':'EXACT_HISTORICAL253_PLUS_CURRENT495_AND_RC1_35_2','RC1':rc1,'historicalComponentEvidence':priors,'historicalRelabeledAsCurrent':False,'releaseGO':False,'externalCurrentCISuccessArtifactIntegrityOperationalControls':'STILL_REQUIRED','Linux':'ACTUAL_ONLY_IF_THIS_VALIDATOR_COMPLETES_AFTER_ALL_CURRENT_PHASES'}
def export(root):
 owned(root);error=None
 try:verdict=validate(root)
 except BaseException as e:error=repr(e);verdict={'status':'FAIL','owner':current(root),'error':error};verdict['prepareDiagnostics']='PREPARE-COLLECTION.json'if(root/'evidence/PREPARE-COLLECTION.json').is_file()else None
 save(root/'evidence/PREUPLOAD-VERDICT.json',verdict);rows=[{'path':p.relative_to(root/'evidence').as_posix(),'bytes':p.stat().st_size,'sha256':sha(p)}for p in sorted((root/'evidence').rglob('*'))if p.is_file()and p.relative_to(root/'evidence').as_posix()not in ('MANIFEST.json','SEAL.sha256')];save(root/'evidence/MANIFEST.json',{'owner':current(root),'files':rows});seal=sha(root/'evidence/MANIFEST.json');(root/'evidence/SEAL.sha256').write_text(seal+'  MANIFEST.json\n');upload=root/'upload';upload.mkdir()
 with tarfile.open(upload/'evidence.tar.gz','w:gz')as t:t.add(root/'evidence',arcname='evidence')
 digest=sha(upload/'evidence.tar.gz');(upload/'evidence.tar.gz.sha256').write_text(digest+'  evidence.tar.gz\n');receipt={'owner':current(root),'archiveSHA256':digest,'manifestSHA256':seal,'members':len(rows),'status':verdict['status']};save(root/'export-receipt.json',receipt);shutil.copyfile(root/'export-receipt.json',upload/'export-receipt.json')
 for p in [upload,*upload.iterdir()]:os.chown(p,int(os.environ['UPLOAD_UID']),int(os.environ['UPLOAD_GID']))
 assert error is None,error
def final(root):
 assert all(os.environ.get(k)=='success'for k in ('COLLECT_OUTCOME','SEAL_OUTCOME','UPLOAD_OUTCOME')),'CURRENT_COLLECTION_EXPORT_UPLOAD_OUTCOMES'
 observations={};fresh_priors=verify_priors(root,fresh=True,observations=observations);assert fresh_priors==load(root/'evidence/PRIOR-EVIDENCE.json')['priors'],'FRESH_PRIOR_PROOF_UNAVAILABLE_OR_CHANGED'
 verdict=validate(root);receipt=load(root/'export-receipt.json');assert receipt['owner']==current(root)and receipt['status']=='PASS'and receipt['archiveSHA256']==sha(root/'upload/evidence.tar.gz')and receipt['manifestSHA256']==sha(root/'evidence/MANIFEST.json')
 assert(root/'export-receipt.json').read_bytes()==(root/'upload/export-receipt.json').read_bytes()and{p.name for p in(root/'upload').iterdir()}=={'evidence.tar.gz','evidence.tar.gz.sha256','export-receipt.json'},'ORIGINAL_EXPORT_RECEIPT_OR_UPLOAD_INVENTORY'
 assert os.environ.get('ARTIFACT_ID','').isdigit(),'CURRENT_UPLOAD_PROOF';digest=os.environ.get('ARTIFACT_DIGEST','');digest=digest if digest.startswith('sha256:')else'sha256:'+digest;assert re.fullmatch('sha256:[0-9a-f]{64}',digest)
 metadata=json.loads(NATIVE_RUN(['gh','api','--method','GET','repos/'+CFG['repository']+'/actions/artifacts/'+os.environ['ARTIFACT_ID']],capture_output=True,text=True,check=True).stdout);assert str(metadata['workflow_run']['id'])==os.environ['GITHUB_RUN_ID']and metadata['workflow_run']['head_sha']==os.environ['GITHUB_SHA']and metadata.get('digest')==digest and metadata['expired']is False,'ACTUAL_ARTIFACT_RUN_DIGEST_BINDING'
 with tarfile.open(root/'upload/evidence.tar.gz','r:gz')as t:
  manifest=load(root/'evidence/MANIFEST.json');names={m.name:m for m in t if m.isfile()};assert set(names)=={'evidence/'+e['path']for e in manifest['files']}|{'evidence/MANIFEST.json','evidence/SEAL.sha256'}
  assert t.extractfile(names['evidence/MANIFEST.json']).read()==(root/'evidence/MANIFEST.json').read_bytes()and t.extractfile(names['evidence/SEAL.sha256']).read().decode().split()==[receipt['manifestSHA256'],'MANIFEST.json']
  assert len({e['path']for e in manifest['files']})==receipt['members']==len(manifest['files'])
  for e in manifest['files']:
   raw=t.extractfile(names['evidence/'+e['path']]).read();assert len(raw)==e['bytes']and hashlib.sha256(raw).hexdigest()==e['sha256']
 assert(root/'upload/evidence.tar.gz.sha256').read_text().split()==[receipt['archiveSHA256'],'evidence.tar.gz']
 print(json.dumps({'status':'PASS_ACTUAL_POSTUPLOAD_FINAL','verdict':verdict,'freshPriorMetadata':observations,'artifactId':os.environ['ARTIFACT_ID'],'artifactDigest':digest,'artifactMetadata':metadata,'receipt':receipt,'moduleFile':__file__,'moduleSHA256':sha(Path(__file__)),'cwd':os.getcwd(),'uid':os.getuid()}))
def main():
 p=argparse.ArgumentParser();p.add_argument('phase',choices=['prepare','verify-image','retention','collect','export','final','import-prior','platform-preflight']+CFG['mandatoryPhases']);p.add_argument('--root',required=True);a=p.parse_args();assert sys.platform.startswith('linux')and os.geteuid()==0,'ACTUAL_LINUX_ROOT_HOST_REQUIRED';execution(os.environ['R2_EXECUTION_SHA']);root=Path(a.root).resolve()
 if a.phase in('prepare','platform-preflight'):assert Path(a.root).is_absolute()and Path(a.root)==root and '..'not in Path(a.root).parts,'EARLY_CLI_ROOT_IDENTITY'
 if a.phase=='prepare':
  early_evidence(root,'prepare')
  with prepare_stage(root,'materialization'):materialize(root)
  complete_preflight_boundary(root)
 elif a.phase=='platform-preflight':platform_preflight(root)
 elif a.phase=='import-prior':import_prior(root)
 elif a.phase=='verify-image':image(root)
 elif a.phase=='retention':selfcheck(root)
 elif a.phase=='collect':collect(root)
 elif a.phase=='export':export(root)
 elif a.phase=='final':final(root)
 else:phase(root,a.phase)
if __name__=='__main__':main()
