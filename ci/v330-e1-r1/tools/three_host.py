"""Read-only exact immutable reuse and three independent addressed scenarios.

Prepared locally. Execution requires a separately authorized manual CI operation.
The accepted base verifier is unchanged; a separate function namespace binds the
new source/image identities without changing base origin or in-image contracts.
"""
from pathlib import Path
import argparse,copy,hashlib,json,os,re,shutil,subprocess,sys,time,types
import ci_host as H
from ci_integrity import check,digest
from ci_current import load,run_identity,context,window,ledger,sealed
import three_contract as C

HERE=H.HERE;CONFIG=H.CONFIG;CFG=CONFIG['threeFixes'];SAVE=H.save
COMMON=('prepare','verify-reuse','layout','image-source','selfcheck','preflight','restart','r1')
SCENARIOS=('clarity','taxonomy','browser')
PHASES=COMMON+tuple(x for name in SCENARIOS for x in(name,'safety-'+name))+('postidentity','collect')
RUNTIME_PHASES=('layout','image-source','preflight','restart','r1','clarity','safety-clarity','taxonomy','safety-taxonomy','browser','safety-browser','postidentity')
CLARITY='test_sandbox_clarity_csv.ClarityHTTPTests.test_current_population_and_original_first_four_fields_match_baseline'
PARENT='test_supplier_manual_classification.ManualClassificationTests.test_all_subject_types_route_only_to_supported_internal_groups'
TARGET='test_v330_taxonomy.V330Taxonomy.test_all_subject_types_route_only_to_supported_internal_groups'

def contract():return C.contract(HERE,CONFIG)
def origin():return run_identity()




def isolated_view(root):
    # A separate globals mapping, never a monkeypatch of accepted H or shared modules.
    env=dict(vars(H));new=copy.deepcopy(CONFIG);s=CFG['source']
    new['composite'].update(manifest=CFG['manifest'],manifestSHA256=s['manifestSHA256'],validationTree=s['validationTree'],effectiveTree=s['effectiveTree'])
    receipt=root/'evidence/host/THREE-VERIFICATION-RECEIPT.json'
    # Inherited preflight HOME reader also binds the image. This view is used
    # for source materialization before build, but runtime requires the strict
    # current_image proof first; the old d87 image must never fill this binding.
    new['brw2Reuse']['image']=load(receipt)['image']if receipt.is_file()else'PENDING_VERIFIED_DERIVED_IMAGE'
    env['CONFIG']=new
    for name,fn in vars(H).items():
        if isinstance(fn,types.FunctionType)and fn.__module__==H.__name__:
            env[name]=types.FunctionType(fn.__code__,env,fn.__name__,fn.__defaults__,fn.__closure__)
            env[name].__kwdefaults__=fn.__kwdefaults__
    from three_addressed import addressed
    env['addressed']=types.FunctionType(addressed.__code__,env,'addressed',addressed.__defaults__)
    def manifest_data():
        old,r1=H.manifest_data();data=load(HERE/CFG['manifest'])
        check(data['product']==old['product'],'NEW_SOURCE_PRODUCT_EXACT_BASE')
        env['source_identity'](root/'source')
        return data,r1
    env.update(current_image=lambda r:current_image(r),manifest_data=manifest_data)
    env['LAYOUT_CODE']=H.LAYOUT_CODE.replace(CONFIG['composite']['validationTree'],s['validationTree']).replace(CONFIG['composite']['effectiveTree'],s['effectiveTree'])
    native_command=env['phase_command'];native_semantic=env['semantic_proof']
    env['phase_command']=lambda p:command(p,native_command)
    env['semantic_proof']=lambda f,p:semantics(root,f,p,native_semantic)
    return types.SimpleNamespace(**env)

def new_source(root):return isolated_view(root).source_identity(root/'source')
def overlay(root):
    c=contract();base=H.source_identity(root/'source');SAVE(root/'evidence/host/SOURCE-ACCEPTED-BASE.json',base)
    stage=root/'source'
    for row in c['filesystem']['regularChanges'][:4]:
        name=row['path'].removeprefix('app/');dest=stage/name
        check(dest.is_file()and not dest.is_symlink()and dest.resolve().is_relative_to(stage.resolve())and dest.stat().st_nlink==1 and digest(dest)==row['oldSHA256'],'HOST_OWNED_EXACT_FOUR_OVERLAY')
        dest.chmod(dest.stat().st_mode|0o200);dest.write_bytes((HERE/'three-fixes'/Path(name).name).read_bytes());dest.chmod(0o444)
        check(digest(dest)==row['newSHA256'],'EXACT_NEW_HOST_ADAPTER')
    SAVE(root/'evidence/host/SOURCE-THREE-BEFORE.json',new_source(root))

class Recorded:
    def __init__(self,root,actual=None):self.path=root/'evidence/host/three-registry-raw';self.path.mkdir(exist_ok=True);self.actual=actual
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
    fn=types.FunctionType(H.registry_identity.__code__,e,'strict_three_registry',H.registry_identity.__defaults__)
    pins=CFG['reuse'];check(spec=={k:pins[k]for k in('image','runtimeManifestDigest','configDigest','attestationManifestDigest')},'EXACT_ACCEPTED_REUSE_DIGESTS')
    result,rt,cfg,slsa=fn(root,reader,'three',spec,metadata,pins['primaryBuild'],record=record)
    blobs=[reader.blob(x)for x in rt['layers'][40:]]
    fs=C.filesystem(load(HERE/'three-fixes/base-runtime.json'),load(HERE/'three-fixes/base-config.json'),rt,cfg,blobs,c,slsa)
    return result,rt,cfg,fs

def validate_pull(root,proof,cfg):
    im=proof['image'];pull=load(root/'evidence/host/three-pull.json');ins=load(root/'evidence/host/three-image-inspect.json')
    check(pull['exitCode']==ins['exitCode']==0 and pull['argv']==['docker','pull','--platform','linux/amd64',im]and ins['argv']==['docker','image','inspect',im],'ACTUAL_PULL_INSPECT_COMMANDS')
    rows=json.loads(ins['stdout']);check(len(rows)==1,'ONE_INSPECTED_IMAGE');i=rows[0]
    check(i['Id']==proof['configDigest']and im in i['RepoDigests']and i['Os']=='linux'and i['Architecture']=='amd64','ACTUAL_PULL_IMMUTABLE_IDENTITY')
    for key in('User','Env','Entrypoint','Cmd','WorkingDir','Labels','Healthcheck'):check(i['Config'].get(key)==cfg['config'].get(key),'ACTUAL_PULL_CONFIG:'+key)
    check(i['RootFS']['Layers']==cfg['rootfs']['diff_ids'],'ACTUAL_PULL_DIFFIDS')
    return i

def current_image(root):
    from three_reuse import current
    return current(root,globals())

def verify_reuse(root):
    from three_reuse import verify
    return verify(root,globals())





def command(phase,native):
    if phase.startswith('safety-'):return native('image-source')
    if phase in('clarity','taxonomy'):
        return ['-B','validation/v330_gate_child_v4.py','validation/run_local_release_v330_v4.py','/evidence/focus','--focus',CLARITY if phase=='clarity'else PARENT]
    if phase=='browser':return ['-B','/evidence/three_browser_home.py','/evidence/browser_entry.py']
    return native(phase)

def semantics(root,folder,phase,native):
    if phase.startswith('safety-'):return native(folder,'image-source')
    if phase not in('clarity','taxonomy','browser'):return native(folder,phase)
    if phase in('clarity','taxonomy'):
        sys.path[:0]=[str(root/'source'),str(root/'source/validation')]
        from validation.v330_gate_accounting_v3 import actual
        name=CLARITY if phase=='clarity'else PARENT;data=load(folder/'focus/results.json');proof=actual(data,[name],0)
        check(data['status']=='PASS'and data['testsRun']==1 and [r['status']for r in data['outcomes']]==['PASS'],'ONE_ACTUAL_FOCUSED_PARENT_PASS')
        receipts=list((folder/'focus').glob('slot-*.json'))
        if phase=='taxonomy':
            from taxonomy_receipts import routed_receipt
            child=routed_receipt(folder/'focus',PARENT,TARGET,actual,0)
            return {'status':'PASS','parent':proof,**child,'parentId':PARENT,'targetId':TARGET,'timeoutSeconds':240}
        check(receipts==[],'CLARITY_HAS_NO_ROUTED_CHILD');return {'status':'PASS','parent':proof,'testId':CLARITY,'pinnedHistoricalOverlay':'executed by unchanged exact Clarity test'}
    data=load(folder/'browser/browser-successor.json')
    # JSON PASS is necessary, never sufficient: outer exit/wait/HOME/cleanup proofs below.
    check(data['status']=='PASS'and len(data['matrix'])==4 and data['pageErrors']==[]and type(data['fixtureExit'])is int and data['fixtureExit']==0 and data['cleanupPending']is False and data['cleanupErrors']==[]and not data.get('traceback'),'FULL_BROWSER_SUCCESSOR_JSON')
    cleanup=load(folder/'browser/cleanup-diagnostics.json');check(cleanup['status']=='PASS'and cleanup['errors']==[]and cleanup['exitCode']==0,'BROWSER_ACTUAL_FINALIZATION')
    from three_home_proof import home_proof
    cfg=copy.deepcopy(CONFIG);cfg['brw2Reuse'].update(image=load(folder/'EXTERNAL-ADDRESSED.json')['image'],runtimeLauncher='tools/three_browser_home.py',runtimeLauncherSHA256=digest(HERE/'tools/three_browser_home.py'))
    home=home_proof(folder,{'CONFIG':cfg,'HERE':HERE})
    return {'status':'PASS','matrix':4,'fixtureExit':0,'cleanup':'PASS','HOME':home,'STATUS_EXIT_CONTRADICTION':'retained; outer wait and actual inspect must both be0'}

def runtime(root,phase):
    V=isolated_view(root)
    if phase in SCENARIOS:
        from three_safety import ready
        ready(root,phase,globals())
    if phase=='layout':H.require_phases(root,['verify-reuse'])
    if phase=='postidentity':
        H.require_phases(root,COMMON)
        for name in SCENARIOS:
            receipt=load(root/('evidence/host/SCENARIO-SAFETY-'+name+'.json'))
            check(receipt['safeToContinue']is True and receipt['run']==origin()and receipt['image']==CFG['reuse']['image'],'UNSAFE_SCENARIO_BLOCKS_POSTIDENTITY')
        SAVE(root/'evidence/host/SOURCE-THREE-POSTIDENTITY.json',new_source(root))
    V.addressed(root,phase)

def final(root):
    context(root,'final');im=current_image(root);V=isolated_view(root);host=root/'evidence/host'
    phases={n:load(host/('PHASE-'+n+'.json'))for n in PHASES}
    check(all(x.get('status')=='PASS'and x.get('phase')==n for n,x in phases.items()),'ALL_MANDATORY_PHASES_PASS')
    for name in SCENARIOS:
        safety=load(host/('SCENARIO-SAFETY-'+name+'.json'));check(safety['safeToContinue']is True and safety['primaryStatus']=='PASS'and safety['run']==origin()and safety['image']==im['image'],'FINAL_SCENARIO_SAFETY_AND_PRIMARY_PASS')
    ordered=list(phases.values());check(all(type(x[k])in(int,float)and x['startedAt']<=x['finishedAt']for x in ordered for k in('startedAt','finishedAt'))and all(a['finishedAt']<=b['startedAt']for a,b in zip(ordered,ordered[1:])),'ACTUAL_PHASE_ORDER')
    source=load(host/'SOURCE-THREE-BEFORE.json');check(source==new_source(root)==load(host/'SOURCE-THREE-AFTER-VERIFY.json')==load(host/'SOURCE-THREE-POSTIDENTITY.json'),'SOURCE_POSTIDENTITY')
    sys.path[:0]=[str(root/'source'),str(root/'source/validation')]
    from validation.v330_ci_driver_v4 import validate_selfcheck,identity,assess
    retained=validate_selfcheck(root/'evidence/containers',im['image']);seen={};required={}
    for row in retained['results']:
        f=root/'evidence/containers'/('selfcheck-'+row['scenario']);d=load(f/'EXTERNAL-RESULT.json');a=load(f/'container-inspect.json')[0];b=load(f/'container-inspect-after-logs.json')[0];logs=load(f/'container-retrieval.json')
        proof=assess(f,d,a,b,logs,prior=True);check(proof['status']=='PASS'and b['Image']==im['configDigest'],'ACTUAL_RETENTION_IDENTITY')
        ident=identity(b);check(ident['id']not in seen,'DISTINCT_CURRENT_CONTAINER');seen[ident['id']]=row['scenario'];window(b,phases['selfcheck']);ledger(f,ident['id'],im['image'],ident['name']);required[('containers',f.name)]=ident['id']
    for phase in RUNTIME_PHASES:
        f=root/'evidence/addressed'/phase;d=load(f/'EXTERNAL-ADDRESSED.json');always=load(f/'ALWAYS-ADDRESSED.json');a=load(f/'inspect-always.json')[0];b=load(f/'inspect-always-after-logs.json')[0];i=identity(b)
        check(d['status']==always['status']=='PASS'and d['phase']==always['phase']==phase and d['image']==im['image']and d['containerIdentity']==always['containerIdentity']==i==identity(a),'ACTUAL_ADDRESSED_RECEIPTS_IDENTITY')
        check(i['id']not in seen and i['id']==d['containerId']and i['name']==d['container']and b['Image']==im['configDigest'],'DISTINCT_CURRENT_RUNTIME');seen[i['id']]=phase
        check(type(d['waitExitCode'])is int and type(b['State']['ExitCode'])is int and d['waitExitCode']==b['State']['ExitCode']==0 and b['State']['OOMKilled']is False and b['State']['Running']is False,'STATUS_EXIT_CONTRADICTION')
        V.container_contract(b,f,im['image']);check(b['Config']['Entrypoint']==['python']and b['Config']['Cmd']==V.phase_command(phase),'EXACT_RUNTIME_COMMAND')
        window(b,phases[phase]);ledger(f,i['id'],im['image'],i['name'])
        logs=load(f/'container-always-retrieval.json');check(logs==d['logs']==always['logs']and logs['status']=='PASS'and logs['exitCode']==0 and logs['target']==i['id'],'ACTUAL_LOG_RECEIPT')
        p=f/logs['logFile'];check(p.parent==f and p.stat().st_size==logs['bytes']and digest(p)==logs['sha256'],'ACTUAL_LOG_BYTES')
        check(V.semantic_proof(f,phase)==d['proof']==always['proof'],'ACTUAL_PRIMARY_SEMANTIC_PROOF')
        if phase in('image-source','postidentity')or phase.startswith('safety-'):check(d['proof']['sourceIdentity']==source,'ACTUAL_RUNTIME_SOURCE')
        if phase=='preflight':
            from ci_current import home_proof,browser_proof
            cc=copy.deepcopy(CONFIG);cc['brw2Reuse']['image']=im['image'];home_proof(f,{'CONFIG':cc,'HERE':HERE});browser_proof(f)
        required[('addressed',phase)]=i['id']
    collection=load(host/'EXTERNAL-COLLECTION.json')
    check(collection['status']=='PASS'and collection['errors']==[]and collection['assertionsExecuted']==0 and collection['primaryStatusesNeverRewritten']is True and collection['primaryPhases']=={n:x for n,x in phases.items()if n!='collect'},'EXTERNAL_COLLECTION_PRIMARY_BINDING')
    rows=collection['availableRuntime'];check(len(rows)==len(required)and{(r['area'],r['folder']):r['containerId']for r in rows}==required,'ALL_CURRENT_CONTAINERS_COLLECTED')
    for r in rows:
        f=root/'evidence'/r['area']/r['folder'];check(load(f/'COLLECTION-ONLY.json')==r and r['status']=='PASS'and r['image']==im['image']and r['assertionsExecuted']==0 and r['log']=='collection-only.log'and(f/r['log']).stat().st_size==r['bytes']and digest(f/r['log'])==r['sha256'],'COLLECTED_RAW_LOG_BINDING')
        before=load(host/('collect-'+r['area']+'-'+r['folder']+'-before.json'));after=load(host/('collect-'+r['area']+'-'+r['folder']+'-after.json'))
        check(before['exitCode']==after['exitCode']==0 and before['argv']==after['argv']==['docker','inspect',r['containerId']],'COLLECTION_INSPECT_COMMAND')
        bi=json.loads(before['stdout'])[0];ai=json.loads(after['stdout'])[0];check(identity(bi)==identity(ai)and ai['Id']==r['containerId']and ai['Config']['Image']==im['image']and ai['Image']==im['configDigest']and bi['State']==ai['State']and ai['State']['Running']is False,'COLLECTION_INSPECT_CURRENT_IDENTITY')
    check(os.environ['SEAL_OUTCOME']==os.environ['UPLOAD_OUTCOME']=='success'and re.fullmatch('[0-9]+',os.environ['ARTIFACT_ID'])and re.fullmatch('(?:sha256:)?[0-9a-f]{64}',os.environ['ARTIFACT_DIGEST']),'UPLOADED_ARTIFACT_REQUIRED')
    seal=sealed(root)
    return {'status':'PASS','scope':'three-scenario addressed acceptance only','image':im['image'],'source':source,'retention':4,'containers':len(required),'artifactId':os.environ['ARTIFACT_ID'],'seal':seal,'fullGate57':'NOT_RUN','resourceAcceptance':'NOT_RUN','release':'NO-GO; STOP for owner decision'}

def main():
    p=argparse.ArgumentParser();p.add_argument('phase',choices=[*COMMON,*SCENARIOS,'postidentity','collect','export','final']);p.add_argument('--root',required=True);a=p.parse_args();root=Path(a.root).resolve();context(root,a.phase)
    if a.phase=='export':H.export(root);return
    if a.phase=='final':print(json.dumps(final(root)));return
    if a.phase in SCENARIOS:
        from three_safety import run
        return run(root,a.phase,globals())
    record={'phase':a.phase,'status':'FAIL','startedAt':time.time()}
    try:
        if a.phase=='prepare':contract();H.prepare(root);overlay(root)
        elif a.phase=='verify-reuse':verify_reuse(root)
        elif a.phase=='selfcheck':isolated_view(root).probe(root,'selfcheck')
        elif a.phase=='collect':collect(root)
        else:runtime(root,a.phase)
        record['status']='PASS'
    except BaseException as e:record['error']=H.redacted(type(e).__name__+': '+str(e));raise
    finally:record['finishedAt']=time.time();SAVE(root/('evidence/host/PHASE-'+a.phase+'.json'),record)

# The collector is the accepted raw-only collector with the explicit current
# phase inventory and derived-image readiness binding. No assertions rerun.
def collect(root):
    import inspect
    src=inspect.getsource(H.collect)
    src=src.replace("('prepare','verify-reuse','layout','image-source','selfcheck','gate','supplement','postidentity')",repr(PHASES[:-1]))
    env=dict(vars(H),current_image=current_image);exec(compile(src,'accepted_raw_collector_with_phase_bindings','exec'),env);env['collect'](root)

if __name__=='__main__':main()
