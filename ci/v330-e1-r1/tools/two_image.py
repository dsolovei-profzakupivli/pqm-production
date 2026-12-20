"""One source-only derived build, exact accepted ba92 base, original strict readers."""
from pathlib import Path
import copy,hashlib,json,os,re,shutil,subprocess,sys,time,types
import ci_host as H
import three_host as S
import two_contract as C
from ci_integrity import check,digest
from ci_current import load,run_identity,context
HERE=H.HERE;CONFIG=H.CONFIG;CFG=CONFIG['twoFixes'];SAVE=H.save
def contract():return C.contract(HERE,CONFIG)
def origin():return run_identity()

def tags():
    r=origin();return CONFIG['registry']['gate']+':two-fixes-v1-'+CFG['source']['manifestSHA256'][:12]+'-'+r['runId']+'-'+r['attempt']+'-'+r['ciSHA'][:12]

def builder():
    r=origin();return 'pqm-v330-two-'+r['runId']+'-'+r['attempt']

def build_argv(root):
    ctx=root/'two-build-context'
    return ['docker','buildx','build','--builder',builder(),'--platform','linux/amd64','--progress','plain','--provenance=mode=max','--push','--metadata-file',str(root/'evidence/host/build-two.json'),'-t',tags(),'-f',str(ctx/'Dockerfile'),str(ctx)]

class Recorded:
    def __init__(self,root,actual=None):self.path=root/'evidence/host/two-registry-raw';self.path.mkdir(exist_ok=True);self.actual=actual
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
    result,rt,cfg,slsa=fn(root,reader,'two',spec,metadata,origin(),record=record)
    blobs=[reader.blob(x)for x in rt['layers'][45:]]
    fs=C.filesystem(load(HERE/'two-fixes/base-runtime.json'),load(HERE/'two-fixes/base-config.json'),rt,cfg,blobs,c,slsa)
    return result,rt,cfg,fs

def validate_pull(root,proof,cfg):
    im=proof['image'];pull=load(root/'evidence/host/two-pull.json');ins=load(root/'evidence/host/two-image-inspect.json')
    check(pull['exitCode']==ins['exitCode']==0 and pull['argv']==['docker','pull','--platform','linux/amd64',im]and ins['argv']==['docker','image','inspect',im],'ACTUAL_PULL_INSPECT_COMMANDS')
    rows=json.loads(ins['stdout']);check(len(rows)==1,'ONE_INSPECTED_IMAGE');i=rows[0]
    check(i['Id']==proof['configDigest']and im in i['RepoDigests']and i['Os']=='linux'and i['Architecture']=='amd64','ACTUAL_PULL_IMMUTABLE_IDENTITY')
    for key in('User','Env','Entrypoint','Cmd','WorkingDir','Labels','Healthcheck'):check(i['Config'].get(key)==cfg['config'].get(key),'ACTUAL_PULL_CONFIG:'+key)
    check(i['RootFS']['Layers']==cfg['rootfs']['diff_ids'],'ACTUAL_PULL_DIFFIDS')
    return i

def current_image(root):
    context(root,'current');c=contract();host=root/'evidence/host';r=load(host/'TWO-BUILD-RECEIPT.json');m=load(host/'build-two.json')
    check(r['status']=='PASS'and r['buildRun']==origin()and r['tag']==tags()==m['image.name'],'CURRENT_BUILD_ORIGIN_TAG')
    for k,v in {'derivedBuilds':1,'registryWrites':1,'inputBuilds':0,'dependencyBuilds':0,'fallbackBuilds':0}.items():check(type(r[k])is int and r[k]==v,'EXACT_INTEGER_BUILD_COUNT')
    check(r['contractSHA256']==CFG['contractSHA256']and r['recipeSHA256']==CFG['recipeSHA256']and r['baseImage']==c['base']['image']and r['basePrimaryBuild']==c['base']['primaryBuild']and r['source']==c['source'],'CURRENT_BUILD_CONTRACT_SOURCE')
    check(load(host/'TWO-BUILD-INTENT.json')==intent(),'EXCLUSIVE_CURRENT_BUILD_INTENT')
    log=load(host/'build-two-logs.json');check(log['exitCode']==0 and log['argv']==build_argv(root),'EXACT_ONE_BUILD_COMMAND')
    env=m['buildx.build.provenance']['invocation']['environment']
    check(all(env.get(k)==origin()[v]for k,v in {'github_run_id':'runId','github_run_attempt':'attempt','github_workflow_sha':'ciSHA'}.items()),'BUILD_METADATA_ORIGIN')
    proof,rt,cfg,fs=registry(root,Recorded(root),m,False)
    check(proof==r['proof']and fs==r['filesystemDelta'],'REPLAY_STRICT_PROVENANCE_LAYERS');validate_pull(root,proof,cfg)
    # Base historical proof and current verification remain separate and unchanged.
    base=S.current_image(root);check(base['image']==c['base']['image'],'ACCEPTED_BASE_CURRENT_VERIFICATION')
    return proof

def intent():
    c=contract();return {'contract':'TWO-FIXES-v1','buildRun':origin(),'maximumBuilds':1,'fallback':False,'baseImage':c['base']['image'],'source':c['source'],'contractSHA256':CFG['contractSHA256'],'recipeSHA256':CFG['recipeSHA256'],'repository':CONFIG['registry']['gate']}

def build(root):
    H.require_phases(root,['prepare','verify-reuse']);c=contract();S.current_image(root)
    check(os.environ.get('GITHUB_ACTOR')and os.environ.get('GHCR_TOKEN'),'EPHEMERAL_CURRENT_TOKEN_REQUIRED')
    # Exclusive creation is before login/create/build; no retries or fallback.
    with(root/'evidence/host/TWO-BUILD-INTENT.json').open('x')as f:json.dump(intent(),f)
    overlay(root);ctx=root/'two-build-context';ctx.mkdir(mode=0o700)
    for name,pin in c['context'].items():
        raw=(HERE/'two-fixes'/name).read_bytes();check(hashlib.sha256(raw).hexdigest()==pin,'EXACT_CONTEXT_BYTES');(ctx/name).write_bytes(raw)
    auth=root/'two-docker-auth';auth.mkdir(mode=0o700);name=builder()
    env=dict(os.environ,DOCKER_CONFIG=str(auth),BUILDX_CONFIG=str(auth/'buildx'),BUILDX_BUILDER=name);env.pop('GHCR_TOKEN',None)
    made=False;reader=None
    try:
        names=H.call(['docker','buildx','ls','--format','{{.Name}}'],root,'two-builder-list',env=env,timeout=60)
        check(name not in[n.strip().rstrip('*')for n in names.splitlines()],'BUILDER_CONFLICT')
        H.call(['docker','buildx','create','--name',name,'--driver','docker-container'],root,'two-builder-create',env=env,timeout=60);made=True
        H.builder_ready(H.call(['docker','buildx','inspect',name,'--bootstrap','--timeout','120s'],root,'two-builder-bootstrap',env=env,timeout=150),name)
        H.call(['docker','login','ghcr.io','--username',os.environ['GITHUB_ACTOR'],'--password-stdin'],root,'two-login',env=env,stdin=os.environ['GHCR_TOKEN'],timeout=60)
        reader=H.RegistryRead(root)
        try:reader.request('v2/dsolovei-profzakupivli/pqm-v330-gate-ci/manifests/'+tags().split(':')[-1],2*1024**2)
        except RuntimeError as e:check(str(e)=='REGISTRY_GET_PROOF_DENIED:404','TAG_ABSENCE_NOT_PROVEN')
        else:raise ValueError('NO_REGISTRY_OVERWRITE')
        H.call(build_argv(root),root,'build-two-logs',env=env,timeout=900)
        m=load(root/'evidence/host/build-two.json');check(m['image.name']==tags(),'EXACT_BUILD_TAG')
        e=m['buildx.build.provenance']['invocation']['environment']
        check(all(e.get(k)==origin()[v]for k,v in {'github_run_id':'runId','github_run_attempt':'attempt','github_workflow_sha':'ciSHA'}.items()),'ACTUAL_METADATA_ORIGIN')
        proof,rt,cfg,fs=registry(root,Recorded(root,reader),m,True)
        H.call(['docker','pull','--platform','linux/amd64',proof['image']],root,'two-pull',env=env,timeout=600)
        H.call(['docker','image','inspect',proof['image']],root,'two-image-inspect',env=env,timeout=60);info=validate_pull(root,proof,cfg)
        check(shutil.disk_usage(root).free>=30*1024**3,'POST_BUILD_DISK_RESERVE')
        SAVE(root/'evidence/host/SOURCE-TWO-AFTER-VERIFY.json',new_source(root))
        SAVE(root/'evidence/host/TWO-BUILD-RECEIPT.json',{'status':'PASS','buildRun':origin(),'baseImage':c['base']['image'],'basePrimaryBuild':c['base']['primaryBuild'],'source':c['source'],'tag':tags(),'image':proof['image'],'proof':proof,'filesystemDelta':fs,'derivedBuilds':1,'registryWrites':1,'inputBuilds':0,'dependencyBuilds':0,'fallbackBuilds':0,'contractSHA256':CFG['contractSHA256'],'recipeSHA256':CFG['recipeSHA256'],'actualPull':'PASS','imageBytes':info.get('Size')})
        current_image(root)
    finally:
        primary=sys.exc_info()[1]
        if reader is not None:reader.token=None
        try:
            if made:
                try:H.call(['docker','buildx','rm',name],root,'two-builder-cleanup',env=env,timeout=60)
                except BaseException as e:
                    SAVE(root/'evidence/host/TWO-CLEANUP-FAIL.json',{'error':H.redacted(repr(e)),'primaryPreserved':primary is not None})
                    if primary is None:raise
        finally:
            check(auth.parent==root and auth.name=='two-docker-auth'and not auth.is_symlink(),'OWNED_AUTH_CLEANUP');shutil.rmtree(auth)

def isolated_view(root):
    env=dict(vars(H));cfg=copy.deepcopy(CONFIG);ids=CFG['source']
    cfg['composite'].update(manifest=CFG['manifest'],manifestSHA256=ids['manifestSHA256'],validationTree=ids['validationTree'],effectiveTree=ids['effectiveTree'],validationFiles=20,effectiveFiles=1472)
    receipt=root/'evidence/host/TWO-BUILD-RECEIPT.json';cfg['brw2Reuse']['image']=load(receipt)['image']if receipt.is_file()else'PENDING_VERIFIED_DERIVED_IMAGE'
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
    before=S.new_source(root);c=contract();SAVE(root/'evidence/host/SOURCE-BASE-BA92.json',before)
    stage=root/'source'
    for row in c['filesystem']['regularChanges'][:-1]:
        name=row['path'].removeprefix('app/');dest=stage/name
        check(dest.parent.is_dir()and not dest.parent.is_symlink()and dest.parent.resolve().is_relative_to(stage.resolve()),'OWNED_OVERLAY_PARENT')
        if row['mustBeAbsent']:check(not dest.exists()and not dest.is_symlink(),'NEW_ADAPTER_MUST_BE_ABSENT')
        else:
            check(dest.is_file()and not dest.is_symlink()and dest.stat().st_nlink==1 and digest(dest)==row['oldSHA256'],'EXACT_BASE_VALIDATION_BYTES')
            dest.chmod(dest.stat().st_mode|0o200)
        dest.write_bytes((HERE/'two-fixes'/Path(name).name).read_bytes());dest.chmod(0o444)
        check(digest(dest)==row['newSHA256'],'EXACT_NEW_VALIDATION_BYTES')
    SAVE(root/'evidence/host/SOURCE-TWO-BEFORE.json',new_source(root))
