"""Probe-only host transport. One immutable pull/container; no build or acceptance routes."""
from pathlib import Path,PurePosixPath
import argparse,datetime,hashlib,json,os,platform,re,shutil,subprocess,sys,tarfile,time,zipfile
import ci_host as H
from ci_integrity import assemble,package,check,digest
from brw1_contract import contract,filesystem,sealed
HERE=Path(__file__).resolve().parents[1]
PARENT='31248b68e211b572b83180d4e815b124fb370fea';TREE='990bdf2e373918bc2eb25675cf6968777c187c50';AS='2a81abdde120149860c1809b115428922a703fe9'
IMAGE='ghcr.io/dsolovei-profzakupivli/pqm-v330-gate-ci@sha256:d87d916c5c4db21cf61177505601bb3692e0e7d9c8cd2d25bb82da6c6d13abe6'
SPEC={'image':IMAGE,'runtimeManifestDigest':'sha256:08d75f8fce225836719f027a1609a39330f94aa36f8b9c58838447006cf43959','configDigest':'sha256:75781262b6c4fc89eb2a86ec09f7458f21551b01426a71dba2d0a7711c59d6e8','attestationManifestDigest':'sha256:e4485372fcecb321729db3bc5411cf6bb6cc77f393f20c41069cacf2dded1911'}
ORIGIN={'runId':'50599528985','attempt':'1','ciSHA':PARENT};ZIP_SHA='809539b61a8f2bf9f44a0da08166142720cfb9dd4d997639b0dbea2ed7e488e8';SEAL='ee30effab3831e8f5a4f51e3a3989304f160fb0cfb11e319912fdb521f7540f8'
PATHS={'.github/workflows/release-checks.yml','ci/v330-e1-r1/tools/brw2_probe.py','ci/v330-e1-r1/tools/brw2_host.py'}
FIELDS=('GITHUB_RUN_ID','GITHUB_RUN_ATTEMPT','EXPECTED_DIAG_SHA','EXPECTED_DIAG_TREE')
def save(path,data):path=Path(path);path.parent.mkdir(parents=True,exist_ok=True);path.write_text(json.dumps(data,indent=2)+'\n')
def load(path):return json.loads(Path(path).read_bytes())
def context(root):
    e={k:os.environ.get(k)for k in FIELDS}
    for k,v in e.items():check(isinstance(v,str)and v,'CONTEXT_MISSING:'+k)
    for k,p in [(FIELDS[0],'[0-9]+'),(FIELDS[1],'1'),(FIELDS[2],'[0-9a-f]{40}'),(FIELDS[3],'[0-9a-f]{40}')]:check(re.fullmatch(p,e[k])is not None,'CONTEXT_INVALID:'+k)
    owner=load(root/'OWNER.json');check(str(owner['run'])==e[FIELDS[0]]and str(owner['attempt'])==e[FIELDS[1]],'CURRENT_OWNER_IDENTITY')
    return {'runId':e[FIELDS[0]],'attempt':e[FIELDS[1]],'ciSHA':e[FIELDS[2]],'ciTree':e[FIELDS[3]]}
def command(root,stem,args,timeout=120):
    p=subprocess.run(args,capture_output=True,text=True,timeout=timeout);save(root/'evidence/host'/(stem+'.json'),{'argv':args,'exitCode':p.returncode,'stdout':p.stdout,'stderr':p.stderr});check(p.returncode==0,'COMMAND_FAILED:'+stem);return p.stdout.strip()
def prepare(root):
    current=context(root);check(os.environ.get('GITHUB_EVENT_NAME')=='workflow_dispatch'and os.environ.get('GITHUB_REPOSITORY')=='dsolovei-profzakupivli/pqm-production'and os.environ.get('GITHUB_REF')=='refs/heads/codex/v330-ci-e1-r1-smoke-20261219','MANUAL_REPO_BRANCH_ONLY');check(os.environ.get('OPERATION')=='brw2-home-ab-diagnostic','DIAGNOSTIC_ONLY')
    check(os.environ.get('GITHUB_SHA')==current['ciSHA'],'EXACT_DISPATCH_SHA')
    ci=command(root,'checkout-head',['git','rev-parse','HEAD']);check(ci==current['ciSHA'],'CHECKOUT_HEAD')
    check(command(root,'checkout-tree',['git','rev-parse','HEAD^{tree}'])==current['ciTree'],'CHECKOUT_TREE')
    check(command(root,'checkout-parent',['git','rev-list','--parents','-n','1','HEAD']).split()==[ci,PARENT],'ONE_EXACT_B8_R2_PARENT')
    check(command(root,'parent-tree',['git','rev-parse',PARENT+'^{tree}'])==TREE,'PARENT_TREE')
    changed=command(root,'three-path-delta',['git','diff-tree','--no-commit-id','--name-only','-r',PARENT,ci]).splitlines();check(len(changed)==3 and set(changed)==PATHS,'EXACT_THREE_SERVICE_PATHS')
    refs=command(root,'remote-refs',['git','ls-remote','https://github.com/dsolovei-profzakupivli/pqm-production.git','refs/heads/main','refs/heads/codex/sandbox-bootstrap-20260916','refs/heads/codex/v330-ci-e1-r1-product-20261219','refs/heads/codex/v330-ci-e1-r1-smoke-20261219']);actual={r.split()[1]:r.split()[0]for r in refs.splitlines()};check(actual=={'refs/heads/main':'c42ef8c60c9b774b641a58074e4e30e3029f3466','refs/heads/codex/sandbox-bootstrap-20260916':'d457786dcd913e07f2624c06bd2f5e121771a0d8','refs/heads/codex/v330-ci-e1-r1-product-20261219':AS,'refs/heads/codex/v330-ci-e1-r1-smoke-20261219':ci},'REMOTE_REF_DRIFT')
    facts={'architecture':platform.machine(),'cpu':os.cpu_count(),'memoryBytes':int(next(l.split()[1]for l in Path('/proc/meminfo').read_text().splitlines()if l.startswith('MemTotal:')))*1024,'freeBytes':min(shutil.disk_usage(root).free,shutil.disk_usage(HERE).free),'cgroup':{n:(Path('/sys/fs/cgroup')/n).read_text().strip()if(Path('/sys/fs/cgroup')/n).exists()else'NOT_AVAILABLE'for n in('cpu.max','memory.max','memory.swap.max')}}
    cpu=float(facts['cpu']);memory=facts['memoryBytes']
    if facts['cgroup']['cpu.max']!='NOT_AVAILABLE':
        q,period=facts['cgroup']['cpu.max'].split()
        if q!='max':cpu=min(cpu,int(q)/int(period))
    if facts['cgroup']['memory.max']not in('NOT_AVAILABLE','max'):memory=min(memory,int(facts['cgroup']['memory.max']))
    facts.update(cpuEffective=cpu,memoryEffective=memory);H.resource_limits(cpu,memory,facts['freeBytes']);check(facts['architecture']in('x86_64','amd64'),'RUNNER_AMD64');save(root/'evidence/host/RUNNER.json',facts)
    transport=load(HERE/'transport-manifest.json');assemble(HERE/'transport',transport,HERE/'package/closure/v330-complete.zip');proof=package(HERE/'package',H.CONFIG['packageManifestSHA256'],H.CONFIG['productTree']);save(root/'evidence/host/SEALED-INPUTS.json',proof);save(root/'evidence/host/IDENTITY.json',{'diagnosticRun':current,'primaryBuild':ORIGIN,'image':IMAGE,'acceptance':'NOT_RUN'})
def origin_archive(path):
    check(digest(path)==ZIP_SHA,'PRIMARY_ZIP_SHA');raws={};members={}
    with zipfile.ZipFile(path)as z:
        check(set(z.namelist())=={'evidence.tar.gz','evidence.tar.gz.sha256'}and len(z.namelist())==2,'PRIMARY_ZIP_SET')
        with z.open('evidence.tar.gz')as f:check(z.read('evidence.tar.gz.sha256').decode().split()==[hashlib.file_digest(f,'sha256').hexdigest(),'evidence.tar.gz'],'PRIMARY_TAR_SHA')
        with z.open('evidence.tar.gz')as f,tarfile.open(fileobj=f,mode='r|gz')as t:
            for m in t:
                p=PurePosixPath(m.name);check(not p.is_absolute()and'..'not in p.parts and p.parts[0]=='evidence'and p.as_posix()==m.name,'PRIMARY_SAFE_PATH')
                if m.isdir():continue
                check(m.isfile()and m.name not in members,'PRIMARY_REGULAR_UNIQUE');b=t.extractfile(m).read();members[m.name]={'bytes':len(b),'sha256':hashlib.sha256(b).hexdigest()};raws[m.name.removeprefix('evidence/')]=b
    m=json.loads(raws['MANIFEST.json']);check(raws['SEAL.sha256'].decode().split()==[SEAL,'MANIFEST.json']and hashlib.sha256(raws['MANIFEST.json']).hexdigest()==SEAL,'PRIMARY_SEAL')
    check(str(m['runId'])==ORIGIN['runId']and str(m['attempt'])=='1','PRIMARY_RUN')
    check(len(m['members'])==277 and {r['path']:{'bytes':r['bytes'],'sha256':r['sha256']}for r in m['members']}=={n.removeprefix('evidence/'):d for n,d in members.items()if n not in ('evidence/MANIFEST.json','evidence/SEAL.sha256')},'PRIMARY_277_MEMBERS');return raws
def primary_binding(receipt,identity):
    check(receipt['status']=='PASS'and receipt['buildRun']==ORIGIN and receipt['image']==IMAGE,'PRIMARY_IMAGE_BUILD_BINDING');check(identity['ciSHA']==PARENT and identity['ciTree']==TREE and identity['productSHA']==AS,'PRIMARY_SERVICE_SOURCE_IDENTITY')
def verify(root):
    current=context(root);check(load(root/'evidence/host/PHASE-prepare.json')['status']=='PASS','PREPARE_REQUIRED')
    metadata=load(root/'evidence/host/IDENTITY.json');check(metadata['diagnosticRun']==current,'CURRENT_DIAGNOSTIC_BINDING')
    primary=root/'primary-origin.zip'
    with primary.open('xb')as f:
        p=subprocess.run(['gh','api','--method','GET','repos/dsolovei-profzakupivli/pqm-production/actions/artifacts/17355326100/zip'],stdout=f,stderr=subprocess.PIPE,timeout=60)
    check(p.returncode==0,'PRIMARY_ARTIFACT_GET_FAILED');raws=origin_archive(primary)
    get=lambda n:json.loads(raws['host/'+n]);old=get('BRW1-BUILD-RECEIPT.json');primary_binding(old,get('IDENTITY.json'))
    save(root/'evidence/host/PRIMARY-ORIGIN.json',{'primaryBuild':ORIGIN,'artifactId':17355326100,'ZIP_SHA256':ZIP_SHA,'seal':SEAL,'members':277,'priorPreflight':'FAIL','priorBrowser':'ERROR','originalBuildReceipt':old})
    build_metadata=get('build-brw1.json');save(root/'evidence/host/PRIMARY-BUILD-METADATA.json',build_metadata)
    reader=H.RegistryRead(root)
    try:
        proof,rt,cfg,slsa=H.registry_identity(root,reader,'brw1',SPEC,build_metadata,ORIGIN,record=True)
        c=contract(HERE,H.CONFIG);b7=sealed(HERE/H.CONFIG['brw1']['b7Evidence']['file'],H.CONFIG['brw1']['b7Evidence']);blobs=[]
        for i,desc in enumerate(rt['layers'][38:]):b=reader.blob(desc);blobs.append(b);(root/('evidence/host/reuse-layer-'+str(i)+'.tar.gz')).write_bytes(b)
        fs=filesystem(b7['baseRuntime'],b7['baseConfig'],rt,cfg,blobs,c,slsa);save(root/'evidence/host/FILESYSTEM.json',fs)
    finally:reader.token=None
    with(root/'evidence/host/PULL-INTENT.json').open('x')as f:json.dump({'maximumPulls':1,'image':IMAGE,'retry':False},f)
    command(root,'immutable-pull',['docker','pull','--platform','linux/amd64',IMAGE],timeout=180)
    info=json.loads(command(root,'image-inspect',['docker','image','inspect',IMAGE]))[0];check(info['Id']==SPEC['configDigest']and IMAGE in info['RepoDigests']and info['Os']=='linux'and info['Architecture']=='amd64','EXACT_PULL_IDENTITY')
    for k in ('User','Env','Entrypoint','Cmd','WorkingDir','Labels','Healthcheck'):check(info['Config'].get(k)==cfg['config'].get(k),'PULL_RAW_CONFIG:'+k)
    check(info['RootFS']['Layers']==cfg['rootfs']['diff_ids'],'PULL_DIFFIDS');save(root/'evidence/host/VERIFIED-IMAGE.json',{'status':'PASS','diagnosticVerificationRun':current,'primaryBuild':ORIGIN,'image':IMAGE,'proof':proof,'filesystem':fs,'actualPull':'PASS','builds':0,'registryWrites':0})
def owned(root,id):
    d=json.loads(command(root,'owned-inspect',['docker','inspect',id]))[0];check(d['Id']==id and d['Name']=='/pqm-brw2-'+context(root)['runId']+'-1'and d['Config']['Image']==IMAGE,'ONLY_OWNED_CURRENT_CONTAINER');return d
def run(root):
    current=context(root);v=load(root/'evidence/host/VERIFIED-IMAGE.json');check(v['status']=='PASS'and v['diagnosticVerificationRun']==current,'VERIFICATION_REQUIRED')
    folder=root/'evidence/probe';folder.mkdir();os.chown(folder,10001,10001);folder.chmod(0o750);shutil.copyfile(HERE/'tools/brw2_probe.py',folder/'brw2_probe.py');(folder/'brw2_probe.py').chmod(0o444);save(folder/'PROBE-CONTEXT.json',{'diagnosticRun':current,'primaryBuild':ORIGIN,'image':IMAGE})
    name='pqm-brw2-'+current['runId']+'-1';args=['docker','create','--name',name,'--network','none','--read-only','--user','10001:10001','--memory','12g','--cpus','3','--shm-size','1g','--tmpfs','/tmp:rw,nosuid,nodev,size=8g','--mount','type=bind,src='+str(folder)+',dst=/evidence','--mount','type=bind,src='+str((HERE/'package/closure').resolve())+',dst=/gate-inputs/closure,readonly','--entrypoint','python',IMAGE,'-B','/evidence/brw2_probe.py','pair']
    with(root/'evidence/host/CREATE-INTENT.json').open('x')as f:json.dump({'maximumContainers':1,'argv':args,'retry':False},f)
    id=command(root,'create',args);check(re.fullmatch('[0-9a-f]{64}',id)is not None,'CONTAINER_ID');save(root/'evidence/host/CONTAINER.json',{'id':id,'name':name,'image':IMAGE});command(root,'start',['docker','start',id]);code=int(command(root,'wait',['docker','wait',id],timeout=330));save(root/'evidence/host/WAIT.json',{'id':id,'waitExitCode':code});check(code==0,'DIAGNOSTIC_NONZERO_EXIT:'+str(code))
def collect(root):
    current=context(root);record={'status':'FAIL','diagnosticRun':current,'assertionsExecuted':0,'acceptanceNotReclassified':True}
    try:
        p=root/'evidence/host/CONTAINER.json'
        if not p.exists():record.update(status='PASS_DIAGNOSTIC_EARLY_STAGE',container='NOT_CREATED');return
        id=load(p)['id'];d=owned(root,id)
        if d['State']['Running']:
            command(root,'stop-owned',['docker','stop','--time','10',id]);command(root,'wait-stopped',['docker','wait',id]);d=owned(root,id)
        logs=command(root,'logs',['docker','logs','--timestamps',id]);(root/'evidence/host/container.log').write_text(logs);after=owned(root,id);check(d['State']==after['State']and after['State']['Running']is False,'STOPPED_CURRENT_STATE');save(root/'evidence/host/FINAL-INSPECT.json',after)
        h=after['HostConfig'];check(after['Config']['User']=='10001:10001'and after['Image']==SPEC['configDigest']and h['ReadonlyRootfs']is True and h['NetworkMode']=='none'and not h['Privileged']and not h.get('CapAdd')and h['Memory']==12*1024**3 and h['NanoCpus']==3*10**9 and h['ShmSize']==1024**3 and h['Tmpfs']=={'/tmp':'rw,nosuid,nodev,size=8g'},'ACTUAL_CONTAINER_CONTRACT')
        mounts={m['Destination']:m for m in after['Mounts']if m['Type']=='bind'};check(set(mounts)=={'/evidence','/gate-inputs/closure'}and mounts['/evidence']['RW']and not mounts['/gate-inputs/closure']['RW']and mounts['/evidence']['Source']==str(root/'evidence/probe')and mounts['/gate-inputs/closure']['Source']==str((HERE/'package/closure').resolve()),'EXACT_EXISTING_MOUNTS')
        check(not after['State']['OOMKilled'],'CONTAINER_OOM');record.update(status='PASS',id=id,exitCode=after['State']['ExitCode'],OOMKilled=False)
        cleanup=root/'evidence/probe/CLEANUP.json'
        if cleanup.is_file()and load(cleanup)['status']=='PASS'and load(cleanup)['runtimeRemoved']is True:
            command(root,'remove-owned-stopped',['docker','rm',id]);record['containerRemovedAfterProofs']=True
        else:record['containerRemovedAfterProofs']=False;record['retentionReason']='incomplete cleanup proof; no destructive cleanup of unfinished diagnostic'
    finally:save(root/'evidence/host/COLLECTION.json',record)
def export(root):
    current=context(root);e=root/'evidence';rows=[]
    for p in sorted(e.rglob('*')):
        if p.is_file()and p.name not in ('MANIFEST.json','SEAL.sha256'):check(not p.is_symlink(),'NO_EVIDENCE_ALIAS');rows.append({'path':p.relative_to(e).as_posix(),'bytes':p.stat().st_size,'sha256':digest(p)})
    save(e/'MANIFEST.json',{'schema':'pqm-brw2-diagnostic-v1','diagnosticRun':current,'primaryBuild':ORIGIN,'image':IMAGE,'members':rows});(e/'SEAL.sha256').write_text(digest(e/'MANIFEST.json')+'  MANIFEST.json\n');out=root/'upload';out.mkdir(mode=0o700)
    archive=out/'evidence.tar.gz'
    with tarfile.open(archive,'w:gz')as t:t.add(e,arcname='evidence')
    (out/'evidence.tar.gz.sha256').write_text(digest(archive)+'  evidence.tar.gz\n');uid=int(os.environ['UPLOAD_UID']);gid=int(os.environ['UPLOAD_GID'])
    for p in [out,*out.iterdir()]:os.chown(p,uid,gid);p.chmod(0o700 if p.is_dir()else 0o600)
def final(root):
    current=context(root);check(os.environ.get('SEAL_OUTCOME')==os.environ.get('UPLOAD_OUTCOME')=='success','DIAGNOSTIC_EVIDENCE_UPLOAD_REQUIRED');check(re.fullmatch('[0-9]+',os.environ.get('ARTIFACT_ID',''))and re.fullmatch('[0-9a-f]{64}',os.environ.get('ARTIFACT_DIGEST','')),'ARTIFACT_OUTPUTS')
    for phase in ('prepare','verify','run','collect'):check(load(root/('evidence/host/PHASE-'+phase+'.json'))['status']=='PASS','REQUIRED_DIAGNOSTIC_PHASE:'+phase)
    r=load(root/'evidence/probe/RESULT.json');check(r['context']['diagnosticRun']==current and r['context']['primaryBuild']==ORIGIN and r['context']['image']==IMAGE,'RESULT_IDENTITY')
    check(r['status']=='PASS'and r['diagnosticOutcome']=='HOME_RELOCATION_SUFFICIENT_DIAGNOSTIC_ONLY','DIAGNOSTIC_NOT_POSITIVE');check(load(root/'evidence/probe/CLEANUP.json')['status']=='PASS','CLEANUP_REQUIRED')
    print(json.dumps({'diagnosticOutcome':r['diagnosticOutcome'],'run':current,'primaryBuild':ORIGIN,'image':IMAGE,'artifactId':os.environ['ARTIFACT_ID'],'artifactDigest':os.environ['ARTIFACT_DIGEST'],'Release':'NO-GO; STOP; acceptance NOT_RUN'}))
def main():
    p=argparse.ArgumentParser();p.add_argument('phase',choices=['prepare','verify','run','collect','export','final']);p.add_argument('--root',required=True);a=p.parse_args();root=Path(a.root).resolve();context(root)
    if a.phase=='export':export(root);return
    if a.phase=='final':final(root);return
    r={'phase':a.phase,'status':'FAIL','startedAt':time.time()}
    try:{'prepare':prepare,'verify':verify,'run':run,'collect':collect}[a.phase](root);r['status']='PASS'
    except BaseException as e:r['error']=type(e).__name__+': '+str(e);raise
    finally:r['finishedAt']=time.time();save(root/('evidence/host/PHASE-'+a.phase+'.json'),r)
if __name__=='__main__':main()
