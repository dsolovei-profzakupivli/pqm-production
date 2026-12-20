"""One source-only derived build, exact accepted ba92 base, original strict readers."""
from pathlib import Path
import copy,hashlib,json,os,re,shutil,subprocess,sys,time,types
import ci_host as H
import two_image as B0
import resource50000_contract as C
from ci_integrity import check,digest
from ci_current import load,run_identity,context
HERE=H.HERE;CONFIG=H.CONFIG;CFG=CONFIG['resource50000'];SAVE=H.save
def contract():return C.contract(HERE,CONFIG)
def origin():return run_identity()

def tags():
    r=origin();return CONFIG['registry']['gate']+':resource50000-v1-'+CFG['source']['manifestSHA256'][:12]+'-'+r['runId']+'-'+r['attempt']+'-'+r['ciSHA'][:12]

def builder():
    r=origin();return 'pqm-v330-resource50000-'+r['runId']+'-'+r['attempt']

def build_argv(root):
    ctx=root/'resource50000-build-context'
    return ['docker','buildx','build','--builder',builder(),'--platform','linux/amd64','--progress','plain','--provenance=mode=max','--push','--metadata-file',str(root/'evidence/host/build-resource50000.json'),'-t',tags(),'-f',str(ctx/'Dockerfile'),str(ctx)]

class Recorded:
    def __init__(self,root,actual=None):self.path=root/'evidence/host/resource50000-registry-raw';self.path.mkdir(exist_ok=True);self.actual=actual
    def keep(self,key,raw):
        check(re.fullmatch('sha256:[0-9a-f]{64}',key)and C.sh(raw)==key,'RECORDED_RAW_REGISTRY_DIGEST')
        p=self.path/key[7:]
        if self.actual:
            if p.exists():check(p.read_bytes()==raw,'REGISTRY_SAME_DIGEST_BYTES')
            else:p.write_bytes(raw)
        return raw
    def request(self,path,maximum,**kw):
        key=path.rsplit('/',1)[-1]
        raw=self.actual.request(path,maximum,**kw)if self.actual else(self.path/key[7:]).read_bytes()
        check(len(raw)<=maximum,'REGISTRY_MAXIMUM');return self.keep(key,raw)
    def blob(self,desc):
        raw=self.actual.blob(desc)if self.actual else(self.path/desc['digest'][7:]).read_bytes()
        check(len(raw)==desc['size'],'REGISTRY_BLOB_SIZE');return self.keep(desc['digest'],raw)

def registry(root,reader,metadata,record):
    c=contract();d=metadata['containerimage.digest'];check(re.fullmatch('sha256:[0-9a-f]{64}',d),'NEW_IMMUTABLE_INDEX')
    raw=reader.request('v2/dsolovei-profzakupivli/pqm-v330-gate-ci/manifests/'+d,2*1024**2);check(C.sh(raw)==d,'INDEX_DISCOVERY_HASH')
    idx=json.loads(raw);runtime=[x for x in idx['manifests']if x.get('platform')=={'architecture':'amd64','os':'linux'}];att=[x for x in idx['manifests']if x.get('annotations',{}).get('vnd.docker.reference.type')=='attestation-manifest']
    check(len(runtime)==len(att)==1 and len(idx['manifests'])==2,'EXACT_RUNTIME_ATTESTATION_INDEX')
    raw=reader.request('v2/dsolovei-profzakupivli/pqm-v330-gate-ci/manifests/'+runtime[0]['digest'],2*1024**2)
    check(C.sh(raw)==runtime[0]['digest']and len(raw)==runtime[0]['size'],'RUNTIME_DISCOVERY_HASH_SIZE')
    spec={'image':CONFIG['registry']['gate']+'@'+d,'runtimeManifestDigest':runtime[0]['digest'],'configDigest':json.loads(raw)['config']['digest'],'attestationManifestDigest':att[0]['digest']}
    check(spec['image']!=c['base']['image'],'NEW_DIGEST_MUST_DIFFER_FROM_BASE')
    e=dict(vars(H));e['image_labels']=lambda kind:{k:v for k,v in c['runtimeConfig']['expectedConfig']['Labels'].items()}
    e['provenance_identity']=lambda slsa,kind,build,input_image=None:C.provenance(slsa,HERE,CONFIG,build)
    fn=types.FunctionType(H.registry_identity.__code__,e,'strict_two_registry',H.registry_identity.__defaults__)
    result,rt,cfg,slsa=fn(root,reader,'resource50000',spec,metadata,origin(),record=record)
    blobs=[reader.blob(x)for x in rt['layers'][49:]]
    fs=C.filesystem(load(HERE/'resource50000/base-runtime.json'),load(HERE/'resource50000/base-config.json'),rt,cfg,blobs,c,slsa)
    return result,rt,cfg,fs

def validate_pull(root,proof,cfg):
    im=proof['image'];pull=load(root/'evidence/host/resource50000-pull.json');ins=load(root/'evidence/host/resource50000-image-inspect.json')
    check(pull['exitCode']==ins['exitCode']==0 and pull['argv']==['docker','pull','--platform','linux/amd64',im]and ins['argv']==['docker','image','inspect',im],'ACTUAL_PULL_INSPECT_COMMANDS')
    rows=json.loads(ins['stdout']);check(len(rows)==1,'ONE_INSPECTED_IMAGE');i=rows[0]
    check(i['Id']==proof['configDigest']and im in i['RepoDigests']and i['Os']=='linux'and i['Architecture']=='amd64','ACTUAL_PULL_IMMUTABLE_IDENTITY')
    for key in('User','Env','Entrypoint','Cmd','WorkingDir','Labels','Healthcheck'):check(i['Config'].get(key)==cfg['config'].get(key),'ACTUAL_PULL_CONFIG:'+key)
    check(i['RootFS']['Layers']==cfg['rootfs']['diff_ids'],'ACTUAL_PULL_DIFFIDS')
    return i

def current_image(root):
    context(root,'current');c=contract();host=root/'evidence/host';r=load(host/'R50000-BUILD-RECEIPT.json');m=load(host/'build-resource50000.json')
    check(r['status']=='PASS'and r['buildRun']==origin()and r['tag']==tags()==m['image.name'],'CURRENT_BUILD_ORIGIN_TAG')
    for k,v in {'derivedBuilds':1,'registryWrites':1,'inputBuilds':0,'dependencyBuilds':0,'fallbackBuilds':0}.items():check(type(r[k])is int and r[k]==v,'EXACT_INTEGER_BUILD_COUNT')
    check(r['contractSHA256']==CFG['contractSHA256']and r['recipeSHA256']==CFG['recipeSHA256']and r['baseImage']==c['base']['image']and r['basePrimaryBuild']==c['base']['primaryBuild']and r['source']==c['source'],'CURRENT_BUILD_CONTRACT_SOURCE')
    check(load(host/'R50000-BUILD-INTENT.json')==intent(),'EXCLUSIVE_CURRENT_BUILD_INTENT')
    log=load(host/'build-resource50000-logs.json');check(log['exitCode']==0 and log['argv']==build_argv(root),'EXACT_ONE_BUILD_COMMAND')
    env=m['buildx.build.provenance']['invocation']['environment']
    check(all(env.get(k)==origin()[v]for k,v in {'github_run_id':'runId','github_run_attempt':'attempt','github_workflow_sha':'ciSHA'}.items()),'BUILD_METADATA_ORIGIN')
    proof,rt,cfg,fs=registry(root,Recorded(root),m,False)
    check(proof==r['proof']and fs==r['filesystemDelta'],'REPLAY_STRICT_PROVENANCE_LAYERS');validate_pull(root,proof,cfg)
    # Base historical proof and current verification remain separate and unchanged.
    base=base_current(root);check(base['image']==c['base']['image'],'ACCEPTED_BASE_CURRENT_VERIFICATION')
    return proof

def intent():
    c=contract();return {'contract':'RESOURCE50000-v1','buildRun':origin(),'maximumBuilds':1,'fallback':False,'baseImage':c['base']['image'],'source':c['source'],'contractSHA256':CFG['contractSHA256'],'recipeSHA256':CFG['recipeSHA256'],'repository':CONFIG['registry']['gate']}

def build(root):
    H.require_phases(root,['prepare','verify-reuse']);c=contract();base_current(root)
    check(os.environ.get('GITHUB_ACTOR')and os.environ.get('GHCR_TOKEN'),'EPHEMERAL_CURRENT_TOKEN_REQUIRED')
    # Exclusive creation is before login/create/build; no retries or fallback.
    with(root/'evidence/host/R50000-BUILD-INTENT.json').open('x')as f:json.dump(intent(),f)
    overlay(root);ctx=root/'resource50000-build-context';ctx.mkdir(mode=0o700)
    for name,pin in c['context'].items():
        raw=(HERE/'resource50000'/name).read_bytes();check(hashlib.sha256(raw).hexdigest()==pin,'EXACT_CONTEXT_BYTES');(ctx/name).write_bytes(raw)
    auth=root/'resource50000-docker-auth';auth.mkdir(mode=0o700);name=builder()
    env=dict(os.environ,DOCKER_CONFIG=str(auth),BUILDX_CONFIG=str(auth/'buildx'),BUILDX_BUILDER=name);env.pop('GHCR_TOKEN',None)
    made=False;reader=None
    try:
        names=H.call(['docker','buildx','ls','--format','{{.Name}}'],root,'resource50000-builder-list',env=env,timeout=60)
        check(name not in[n.strip().rstrip('*')for n in names.splitlines()],'BUILDER_CONFLICT')
        H.call(['docker','buildx','create','--name',name,'--driver','docker-container'],root,'resource50000-builder-create',env=env,timeout=60);made=True
        H.builder_ready(H.call(['docker','buildx','inspect',name,'--bootstrap','--timeout','120s'],root,'resource50000-builder-bootstrap',env=env,timeout=150),name)
        H.call(['docker','login','ghcr.io','--username',os.environ['GITHUB_ACTOR'],'--password-stdin'],root,'resource50000-login',env=env,stdin=os.environ['GHCR_TOKEN'],timeout=60)
        reader=H.RegistryRead(root)
        try:reader.request('v2/dsolovei-profzakupivli/pqm-v330-gate-ci/manifests/'+tags().split(':')[-1],2*1024**2)
        except RuntimeError as e:check(str(e)=='REGISTRY_GET_PROOF_DENIED:404','TAG_ABSENCE_NOT_PROVEN')
        else:raise ValueError('NO_REGISTRY_OVERWRITE')
        H.call(build_argv(root),root,'build-resource50000-logs',env=env,timeout=900)
        m=load(root/'evidence/host/build-resource50000.json');check(m['image.name']==tags(),'EXACT_BUILD_TAG')
        e=m['buildx.build.provenance']['invocation']['environment']
        check(all(e.get(k)==origin()[v]for k,v in {'github_run_id':'runId','github_run_attempt':'attempt','github_workflow_sha':'ciSHA'}.items()),'ACTUAL_METADATA_ORIGIN')
        proof,rt,cfg,fs=registry(root,Recorded(root,reader),m,True)
        H.call(['docker','pull','--platform','linux/amd64',proof['image']],root,'resource50000-pull',env=env,timeout=600)
        H.call(['docker','image','inspect',proof['image']],root,'resource50000-image-inspect',env=env,timeout=60);info=validate_pull(root,proof,cfg)
        check(shutil.disk_usage(root).free>=30*1024**3,'POST_BUILD_DISK_RESERVE')
        SAVE(root/'evidence/host/SOURCE-TWO-AFTER-VERIFY.json',new_source(root))
        SAVE(root/'evidence/host/R50000-BUILD-RECEIPT.json',{'status':'PASS','buildRun':origin(),'baseImage':c['base']['image'],'basePrimaryBuild':c['base']['primaryBuild'],'source':c['source'],'tag':tags(),'image':proof['image'],'proof':proof,'filesystemDelta':fs,'derivedBuilds':1,'registryWrites':1,'inputBuilds':0,'dependencyBuilds':0,'fallbackBuilds':0,'contractSHA256':CFG['contractSHA256'],'recipeSHA256':CFG['recipeSHA256'],'actualPull':'PASS','imageBytes':info.get('Size')})
        current_image(root)
    finally:
        primary=sys.exc_info()[1]
        if reader is not None:reader.token=None
        try:
            if made:
                try:H.call(['docker','buildx','rm',name],root,'resource50000-builder-cleanup',env=env,timeout=60)
                except BaseException as e:
                    SAVE(root/'evidence/host/R50000-CLEANUP-FAIL.json',{'error':H.redacted(repr(e)),'primaryPreserved':primary is not None})
                    if primary is None:raise
        finally:
            check(auth.parent==root and auth.name=='resource50000-docker-auth'and not auth.is_symlink(),'OWNED_AUTH_CLEANUP');shutil.rmtree(auth)

def isolated_view(root):
    env=dict(vars(H));cfg=copy.deepcopy(CONFIG);ids=CFG['source']
    cfg['composite'].update(manifest=CFG['manifest'],manifestSHA256=ids['manifestSHA256'],validationTree=ids['validationTree'],effectiveTree=ids['effectiveTree'],validationFiles=20,effectiveFiles=1472)
    receipt=root/'evidence/host/R50000-BUILD-RECEIPT.json';cfg['brw2Reuse']['image']=load(receipt)['image']if receipt.is_file()else'PENDING_VERIFIED_DERIVED_IMAGE'
    env['CONFIG']=cfg
    for name,fn in vars(H).items():
        if isinstance(fn,types.FunctionType)and fn.__module__==H.__name__:
            env[name]=types.FunctionType(fn.__code__,env,fn.__name__,fn.__defaults__,fn.__closure__);env[name].__kwdefaults__=fn.__kwdefaults__
    def manifest_data():
        original,r1=H.manifest_data();file=HERE/CFG['manifest'];data=load(file)
        check(digest(file)==ids['manifestSHA256']and data['product']==original['product'],'PRODUCT1452_EXACT_BASE')
        from ci_integrity import tree
        check(len(data['validation']['files'])==20 and tree(data['validation']['files'])==ids['validationTree'],'VALIDATION20_EXACT_TREE')
        rows=data['product']['files']+data['validation']['files']
        check(len({r['path']for r in rows})==1472 and tree(rows)==ids['effectiveTree'],'EFFECTIVE1472_EXACT_TREE')
        return data,r1
    env.update(current_image=lambda r:current_image(r),manifest_data=manifest_data)
    layout=H.LAYOUT_CODE.replace(CONFIG['composite']['validationTree'],ids['validationTree']).replace(CONFIG['composite']['effectiveTree'],ids['effectiveTree'])
    layout=layout.replace('len(rows)==19','len(rows)==20').replace("rows})==19","rows})==20").replace('validationFilesRead=19','validationFilesRead=20')
    env['LAYOUT_CODE']=layout
    import two_source_bindings as B
    for name in('layout_semantic','semantic_proof'):
        fn=getattr(B,name);env[name]=types.FunctionType(fn.__code__,env,name,fn.__defaults__)
    return types.SimpleNamespace(**env)


def new_source(root):return isolated_view(root).source_identity(root/'source')


def overlay(root):
    before=B0.new_source(root);c=contract();SAVE(root/'evidence/host/SOURCE-BASE-B111.json',before)
    stage=root/'source'
    for row in c['filesystem']['regularChanges'][:-1]:
        name=row['path'].removeprefix('app/');dest=stage/name
        check(dest.parent.is_dir()and not dest.parent.is_symlink()and dest.parent.resolve().is_relative_to(stage.resolve()),'OWNED_OVERLAY_PARENT')
        if row['mustBeAbsent']:check(not dest.exists()and not dest.is_symlink(),'NEW_ADAPTER_MUST_BE_ABSENT')
        else:
            check(dest.is_file()and not dest.is_symlink()and dest.stat().st_nlink==1 and digest(dest)==row['oldSHA256'],'EXACT_BASE_VALIDATION_BYTES')
            dest.chmod(dest.stat().st_mode|0o200)
        dest.write_bytes((HERE/'resource50000'/Path(name).name).read_bytes());dest.chmod(0o444)
        check(digest(dest)==row['newSHA256'],'EXACT_NEW_VALIDATION_BYTES')
    SAVE(root/'evidence/host/SOURCE-TWO-BEFORE.json',new_source(root))


# Exact accepted b111 provenance is checked with the unchanged TWO contract.
def base_contract():
    pins=CFG['reuse'];c=B0.contract()
    check(pins['image']=='ghcr.io/dsolovei-profzakupivli/pqm-v330-gate-ci@sha256:b1111838b04da7c3c09172575492c99b2b75f3b19f516d59e2e4b6bb8f0b6a9b','EXACT_B111_BASE')
    check(pins['primaryBuild']=={'runId':'50660021477','attempt':'1','ciSHA':'46affb832df6a1dca4d83f191b52a2a0d5ec4e56'}and pins['primaryTree']=='55f70b3e7cee5d6879c4362255fd6370fec7b806','EXACT_B111_PRIMARY_ORIGIN')
    check(pins['artifactId']==17380536113 and pins['members']==604 and pins['archiveSHA256']=='11f4a2d1e1bd48604907764989253f2af92455ed6b4dadf4ed5da5231149779d'and pins['seal']=='6002867c58fd4f07786c4a519b80cde335d85dbacd49d46dec72132ad6e0235d','EXACT_B111_CANONICAL')
    return c

def base_archive(path):
    from pathlib import PurePosixPath
    import io,tarfile,zipfile
    pins=CFG['reuse'];check(digest(path)==pins['archiveSHA256'],'B111_PRIMARY_ARCHIVE_SHA')
    with zipfile.ZipFile(path)as z:
        check(set(z.namelist())=={'evidence.tar.gz','evidence.tar.gz.sha256'}and len(z.namelist())==2,'B111_EXACT_PRIMARY_ZIP')
        compressed=z.read('evidence.tar.gz');check(z.read('evidence.tar.gz.sha256').decode().split()==[hashlib.sha256(compressed).hexdigest(),'evidence.tar.gz'],'B111_PRIMARY_TAR_SHA')
    files={};total=0
    with tarfile.open(fileobj=io.BytesIO(compressed),mode='r:gz')as t:
        for m in t:
            p=PurePosixPath(m.name);check(p.as_posix()==m.name and not p.is_absolute()and'..'not in p.parts and p.parts[0]=='evidence','B111_PRIMARY_SAFE_PATH')
            if m.isdir():continue
            name=p.relative_to('evidence').as_posix();check(m.isfile()and name not in files,'B111_PRIMARY_REGULAR_UNIQUE')
            total+=m.size;check(total<=64*1024**2,'B111_PINNED_SMALL_PRIMARY_BUDGET');files[name]=t.extractfile(m).read()
    manifest=json.loads(files['MANIFEST.json']);seal=hashlib.sha256(files['MANIFEST.json']).hexdigest()
    check(seal==pins['seal']and files['SEAL.sha256'].decode().split()==[seal,'MANIFEST.json'],'B111_PRIMARY_SEAL')
    check(str(manifest['runId'])==pins['primaryBuild']['runId']and str(manifest['attempt'])=='1','B111_PRIMARY_RUN_ATTEMPT')
    listed={r['path']:r for r in manifest['members']};check(len(listed)==len(manifest['members'])==604 and set(files)==set(listed)|{'MANIFEST.json','SEAL.sha256'},'B111_PRIMARY604_MEMBERS')
    for name,row in listed.items():check(len(files[name])==row['bytes']and hashlib.sha256(files[name]).hexdigest()==row['sha256'],'B111_PRIMARY_MEMBER_HASH:'+name)
    return files

def base_primary(files):
    from collections import Counter
    pins=CFG['reuse'];c=base_contract();get=lambda n:json.loads(files['host/'+n]);old=get('TWO-BUILD-RECEIPT.json');ident=get('IDENTITY.json');m=get('build-two.json')
    check(ident['ciSHA']==pins['primaryBuild']['ciSHA']and ident['ciTree']==pins['primaryTree']and ident['productSHA']==c['source']['productAS'],'B111_PRIMARY_SOURCE')
    check(old['status']=='PASS'and old['buildRun']==pins['primaryBuild']and old['image']==pins['image']and old['source']==c['source']and old['baseImage']==c['base']['image']and old['basePrimaryBuild']==c['base']['primaryBuild'],'B111_PRIMARY_BUILD_BINDING')
    for k,v in {'derivedBuilds':1,'registryWrites':1,'inputBuilds':0,'dependencyBuilds':0,'fallbackBuilds':0}.items():check(type(old[k])is int and old[k]==v,'B111_PRIMARY_BUILD_COUNTS')
    check(m['containerimage.digest']==pins['image'].split('@')[1]and m['image.name']==old['tag'],'B111_PRIMARY_TAG_DIGEST')
    metadata=m['buildx.build.provenance']['invocation']['environment']
    for k,v in {'github_run_id':'runId','github_run_attempt':'attempt','github_workflow_sha':'ciSHA'}.items():check(metadata.get(k)==pins['primaryBuild'][v],'B111_PRIMARY_METADATA_ORIGIN')
    gate=json.loads(files['containers/full-gate/gate/GATE-RESULT.json'])
    check(get('PHASE-gate.json')['status']=='FAIL'and gate['status']=='FAIL'and Counter(j['status']for j in gate['jobs'])=={'PASS':55,'FAIL':2},'B111_PRIMARY55PASS2FAIL_PRESERVED')
    return old,m

class BaseRecorded(B0.Recorded):
    def __init__(self,root,actual=None):
        self.path=root/'evidence/host/b111-registry-raw';self.path.mkdir(exist_ok=True);self.actual=actual

def base_registry(root,reader,metadata,record):
    env=dict(vars(B0),origin=lambda:CFG['reuse']['primaryBuild'])
    fn=types.FunctionType(B0.registry.__code__,env,'strict_historical_b111_registry',B0.registry.__defaults__)
    return fn(root,reader,metadata,record)

def base_pull(root,proof,config):
    pull=load(root/'evidence/host/b111-pull.json');ins=load(root/'evidence/host/b111-image-inspect.json');image=proof['image']
    check(pull['exitCode']==ins['exitCode']==0 and pull['argv']==['docker','pull','--platform','linux/amd64',image]and ins['argv']==['docker','image','inspect',image],'B111_ACTUAL_PULL_INSPECT_COMMANDS')
    rows=json.loads(ins['stdout']);check(len(rows)==1,'B111_ONE_INSPECTED_IMAGE');i=rows[0]
    check(i['Id']==proof['configDigest']and image in i['RepoDigests']and i['Os']=='linux'and i['Architecture']=='amd64'and i['RootFS']['Layers']==config['rootfs']['diff_ids'],'B111_ACTUAL_PULL_IDENTITY')
    for k in('User','Env','Entrypoint','Cmd','WorkingDir','Labels','Healthcheck'):check(i['Config'].get(k)==config['config'].get(k),'B111_ACTUAL_PULL_CONFIG:'+k)
    return i

def base_counts():return {'derivedBuilds':0,'registryWrites':0,'inputBuilds':0,'dependencyBuilds':0,'fallbackBuilds':0}

def base_verify(root):
    base_contract();H.require_phases(root,['prepare']);host=root/'evidence/host';pins=CFG['reuse']
    intent={'verificationRun':origin(),'ciTree':os.environ['EXPECTED_CI_TREE'],'primaryBuild':pins['primaryBuild'],'image':pins['image'],'counts':base_counts(),'rebuildAllowed':False}
    with(host/'B111-VERIFICATION-INTENT.json').open('x')as f:json.dump(intent,f)
    archive=host/'primary-b111-origin.zip'
    with archive.open('xb')as f:p=subprocess.run(['gh','api','--method','GET','repos/'+CONFIG['repository']+'/actions/artifacts/'+str(pins['artifactId'])+'/zip'],stdout=f,stderr=subprocess.PIPE,timeout=60)
    SAVE(host/'PRIMARY-B111-GET.json',{'Method':'GET','artifactId':pins['artifactId'],'exitCode':p.returncode,'stderr':H.redacted(p.stderr.decode(errors='replace'))});check(p.returncode==0,'B111_PRIMARY_GET')
    files=base_archive(archive);old,m=base_primary(files)
    SAVE(host/'PRIMARY-B111-BUILD-RECEIPT.json',old);SAVE(host/'PRIMARY-B111-BUILD-METADATA.json',m)
    reader=H.RegistryRead(root)
    try:proof,rt,cfg,fs=base_registry(root,BaseRecorded(root,reader),m,True)
    finally:reader.token=None
    check(proof==old['proof']and fs==old['filesystemDelta'],'B111_FRESH_STRICT_HISTORICAL_PROOFS')
    H.call(['docker','pull','--platform','linux/amd64',pins['image']],root,'b111-pull',timeout=600)
    H.call(['docker','image','inspect',pins['image']],root,'b111-image-inspect',timeout=60);base_pull(root,proof,cfg)
    check(shutil.disk_usage(root).free>=30*1024**3,'B111_POST_PULL_DISK_RESERVE')
    SAVE(host/'SOURCE-B111-AFTER-VERIFY.json',B0.new_source(root))
    SAVE(host/'B111-VERIFICATION-RECEIPT.json',{'status':'PASS','primaryBuild':pins['primaryBuild'],'verificationRun':origin(),'ciTree':os.environ['EXPECTED_CI_TREE'],'image':pins['image'],'source':B0.CFG['source'],'counts':base_counts(),'proof':proof,'filesystemDelta':fs,'actualPull':'PASS','archiveSHA256':pins['archiveSHA256'],'seal':pins['seal'],'priorCI':'FAIL','priorGate':{'PASS':55,'FAIL':2}})
    base_current(root)

def base_current(root):
    context(root,'current');base_contract();pins=CFG['reuse'];host=root/'evidence/host';r=load(host/'B111-VERIFICATION-RECEIPT.json')
    check(r['status']=='PASS'and r['verificationRun']==origin()and r['ciTree']==os.environ['EXPECTED_CI_TREE']and r['primaryBuild']==pins['primaryBuild'],'B111_CURRENT_VERIFICATION_ORIGIN')
    check(r['image']==pins['image']and r['source']==B0.CFG['source']and r['counts']==base_counts()and all(type(v)is int and v==0 for v in r['counts'].values()),'B111_ZERO_BUILD_WRITE_REUSE')
    expected={'verificationRun':origin(),'ciTree':os.environ['EXPECTED_CI_TREE'],'primaryBuild':pins['primaryBuild'],'image':pins['image'],'counts':base_counts(),'rebuildAllowed':False}
    check(load(host/'B111-VERIFICATION-INTENT.json')==expected,'B111_CURRENT_EXCLUSIVE_INTENT')
    check(r['archiveSHA256']==pins['archiveSHA256']and r['seal']==pins['seal']and r['priorCI']=='FAIL'and r['priorGate']=={'PASS':55,'FAIL':2},'B111_HISTORICAL_FAIL_PRESERVED')
    files=base_archive(host/'primary-b111-origin.zip');old,m=base_primary(files)
    check(load(host/'PRIMARY-B111-BUILD-RECEIPT.json')==old and load(host/'PRIMARY-B111-BUILD-METADATA.json')==m,'B111_PRIMARY_RECEIPTS_UNCHANGED')
    proof,rt,cfg,fs=base_registry(root,BaseRecorded(root),m,False)
    check(proof==old['proof']==r['proof']and fs==old['filesystemDelta']==r['filesystemDelta'],'B111_RECORDED_STRICT_REPLAY');base_pull(root,proof,cfg)
    return proof

def base_overlay(root):
    B0.S.overlay(root);B0.overlay(root)

S=types.SimpleNamespace(contract=base_contract,overlay=base_overlay,verify_reuse=base_verify,current_image=base_current,new_source=B0.new_source)
