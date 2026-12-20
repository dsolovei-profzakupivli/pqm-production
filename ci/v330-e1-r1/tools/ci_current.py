"""Current BRW1 evidence binding. Pure proof reads; no network, Docker or test execution."""
from pathlib import Path,PurePosixPath
import datetime,hashlib,importlib.util,json,os,re,sys,tarfile
from ci_integrity import check,digest

def load(path):
    path=Path(path);check(path.is_file()and not path.is_symlink(),'CURRENT_PROOF_MISSING_OR_ALIAS:'+path.name)
    return json.loads(path.read_bytes())
IDENTITY_FIELDS=('GITHUB_RUN_ID','GITHUB_RUN_ATTEMPT','EXPECTED_CI_SHA','EXPECTED_CI_TREE')
PREPARE_FIELDS=('GITHUB_EVENT_NAME','GITHUB_REPOSITORY','GITHUB_REF','GITHUB_EVENT_PATH','GITHUB_SHA','PRODUCT_SHA','PRODUCT_TREE','PACKAGE_MANIFEST_SHA256','OPERATION')
def require_environment(fields):
    out={}
    for key in fields:
        value=os.environ.get(key)
        check(isinstance(value,str)and bool(value.strip()),'CONTEXT_MISSING:'+key)
        out[key]=value
    return out
def run_identity():
    e=require_environment(IDENTITY_FIELDS)
    for key,pattern in [('GITHUB_RUN_ID','[0-9]+'),('GITHUB_RUN_ATTEMPT','1'),('EXPECTED_CI_SHA','[0-9a-f]{40}'),('EXPECTED_CI_TREE','[0-9a-f]{40}')]:
        check(re.fullmatch(pattern,e[key])is not None,'CONTEXT_INVALID:'+key)
    return {'runId':e['GITHUB_RUN_ID'],'attempt':e['GITHUB_RUN_ATTEMPT'],'ciSHA':e['EXPECTED_CI_SHA']}
def context(root,phase):
    run=run_identity();owner=load(root/'OWNER.json')
    check(str(owner.get('run'))==run['runId'],'CONTEXT_CONTRADICTION:GITHUB_RUN_ID')
    check(str(owner.get('attempt'))==run['attempt'],'CONTEXT_CONTRADICTION:GITHUB_RUN_ATTEMPT')
    path=root/'evidence/host/IDENTITY.json'
    if path.is_file():
        identity=load(path)
        check(identity.get('ciSHA')==run['ciSHA'],'CONTEXT_CONTRADICTION:EXPECTED_CI_SHA')
        check(identity.get('ciTree')==os.environ['EXPECTED_CI_TREE'],'CONTEXT_CONTRADICTION:EXPECTED_CI_TREE')
    else:check(phase in ('prepare','collect','export'),'CONTEXT_SERVICE_IDENTITY_REQUIRED')
    extra=PREPARE_FIELDS if phase=='prepare'else('GH_TOKEN',)if phase=='verify-reuse'else('UPLOAD_UID','UPLOAD_GID')if phase=='export'else('SEAL_OUTCOME','UPLOAD_OUTCOME','ARTIFACT_ID','ARTIFACT_DIGEST')if phase=='final'else()
    e=require_environment(extra)
    if phase=='export':
        for key in extra:check(re.fullmatch('[0-9]+',e[key])is not None,'CONTEXT_INVALID:'+key)
    if phase=='prepare':check(Path(e['GITHUB_EVENT_PATH']).is_file(),'CONTEXT_INVALID:GITHUB_EVENT_PATH')
    return {'run':run,'serviceTree':os.environ['EXPECTED_CI_TREE'],'phase':phase}


def image_bindings(root,layers):
    names=['primary-origin.zip','primary-artifact-GET.json','PRIMARY-ORIGIN.json','PRIMARY-BUILD-METADATA.json','B7-ACCEPTED-EVIDENCE.json','brw1-pull.json','brw1-image-inspect.json','IMAGE-brw1.json','BRW1-FILESYSTEM-DELTA.json','brw1-registry-index.json','brw1-registry-runtime.json','brw1-full-config.json','brw1-registry-attestation-0.json','brw1-statement-0.json','brw1-registry-provenance.json']
    check(layers in(1,2),'CURRENT_DERIVED_LAYER_COUNT')
    names+=['brw1-layer-'+str(i)+'.tar.gz'for i in range(layers)]
    return {n:{'bytes':(root/'evidence/host'/n).stat().st_size,'sha256':digest(root/'evidence/host'/n)}for n in names}


class RecordedRegistry:
    """Feeds the unchanged strict registry validator its recorded raw OCI bytes."""
    def __init__(self,root):
        self.root=root;self.mapping={}
        for name in ('index','runtime','attestation-0'):
            d=load(root/('evidence/host/brw1-registry-'+name+'.json'))
            check(d['exitCode']==0 and d['Method']=='GET','CURRENT_REGISTRY_RECEIPT')
            raw=d['stdout'].encode();check(len(raw)==d['bytes']and 'sha256:'+hashlib.sha256(raw).hexdigest()==d['digest'],'CURRENT_RAW_REGISTRY_DIGEST')
            self.mapping[d['digest']]=raw
        for name in ('brw1-full-config.json','brw1-statement-0.json'):
            raw=(root/'evidence/host'/name).read_bytes();self.mapping['sha256:'+hashlib.sha256(raw).hexdigest()]=raw
    def request(self,path,maximum,**kw):
        key=path.rsplit('/',1)[-1];check(key in self.mapping,'CURRENT_REGISTRY_RAW_OBJECT_REQUIRED');body=self.mapping[key];check(len(body)<=maximum,'CURRENT_RAW_SIZE');return body
    def blob(self,descriptor):
        body=self.request(descriptor['digest'],2*1024**2);check(len(body)==descriptor['size']and 'sha256:'+hashlib.sha256(body).hexdigest()==descriptor['digest'],'CURRENT_RAW_BLOB_IDENTITY');return body

def image(root,h,*,full=False):
    cfg=h['CONFIG'];here=h['HERE'];run=context(root,'current')['run'];host=root/'evidence/host';s=cfg['brw2Reuse'];expected=s['image'];origin=s['primaryBuild']
    from brw2_host import IMAGE,SPEC,ORIGIN,ZIP_SHA,SEAL,origin_archive,primary_binding
    check(expected==IMAGE and origin==ORIGIN and s['primaryArchiveSHA256']==ZIP_SHA and s['primarySEAL']==SEAL,'CURRENT_ACCEPTED_REUSE_PINS')
    check(all(s[k]==SPEC[k]for k in('runtimeManifestDigest','configDigest','attestationManifestDigest')),'CURRENT_EXACT_REUSE_DIGESTS')
    check(run['runId']not in(origin['runId'],s['HOMEProof']['runId'])and run['ciSHA']not in(origin['ciSHA'],s['HOMEProof']['diagnosticCommit']),'CURRENT_NEW_VERIFICATION_RUN')
    ident=load(host/'IDENTITY.json');check(ident.get('productSHA')=='2a81abdde120149860c1809b115428922a703fe9'and ident.get('productTree')==cfg['productTree']and ident.get('baseCommit')==cfg['baseCommit'],'CURRENT_HOST_PRODUCT_IDENTITY')
    receipt=load(host/'BRW1-VERIFICATION-RECEIPT.json');images=load(host/'IMAGES.json');m=load(host/'PRIMARY-BUILD-METADATA.json')
    check(images=={'gate':expected}and receipt['image']==expected and m['containerimage.digest']==expected.split('@')[1],'CURRENT_IMAGE_METADATA_BINDING')
    check(receipt['status']=='PASS'and receipt['contract']=='BRW1-v1'and receipt['primaryBuild']==origin and receipt['verificationRun']==run and receipt['ciTree']==os.environ['EXPECTED_CI_TREE'],'CURRENT_REUSE_RECEIPT_RUN')
    check(not(host/'BRW1-BUILD-RECEIPT.json').exists()and not(host/'BRW1-BUILD-INTENT.json').exists(),'CURRENT_NO_NEW_BUILD_RECEIPT')
    check(receipt['recipeSHA256']==cfg['brw1']['recipeSHA256']and receipt['contractSHA256']==cfg['brw1']['contractSHA256'],'CURRENT_RECIPE_CONTRACT_PINS')
    counts={k:s[k]for k in('inputBuilds','compositeBuilds','dependencyBuilds','derivedBuilds','registryWrites','fallbackBuilds')}
    check(all(type(v)is int and v==0 for v in counts.values())and receipt['counts']==counts and all(type(v)is int and v==0 for v in receipt['counts'].values())and cfg['brw1']['maxDerivedBuilds']==0,'CURRENT_NO_BUILD_COUNTS')
    check(receipt['priorPreflight']=='FAIL'and receipt['priorBrowser']=='ERROR'and receipt['actualPull']=='PASS','CURRENT_PRIMARY_STATUS_PRESERVED')
    intent=load(host/'BRW1-VERIFICATION-INTENT.json');check(intent=={'verificationRun':run,'ciTree':os.environ['EXPECTED_CI_TREE'],'primaryBuild':origin,'image':expected,'counts':counts,'rebuildAllowed':False},'CURRENT_REUSE_INTENT')
    env=m['buildx.build.provenance']['invocation']['environment'];check(isinstance(env,dict)and all(env.get(k)==origin[v]for k,v in{'github_run_id':'runId','github_run_attempt':'attempt','github_workflow_sha':'ciSHA'}.items()),'CURRENT_HISTORICAL_METADATA_BUILD_ORIGIN')
    rt=json.loads(load(host/'brw1-registry-runtime.json')['stdout']);config=load(host/'brw1-full-config.json');proof=load(host/'IMAGE-brw1.json')
    check(receipt['evidenceBindings']==image_bindings(root,len(rt['layers'])-38),'CURRENT_VERIFICATION_BYTES_BINDING')
    check(proof==receipt['proof']and proof['image']==expected and proof['configDigest']==s['configDigest']and proof['platformManifestDigest']==s['runtimeManifestDigest']and proof['attestationDigests']==[s['attestationManifestDigest']]and proof['publishedSLSAVerified']is True,'CURRENT_STRICT_VERIFICATION_RECEIPT')
    check(proof['provenanceIdentity']['buildRun']==origin and proof['provenanceIdentity']['modeMaxBuildGraph']is True,'CURRENT_HISTORICAL_PROVENANCE_ORIGIN')
    fs=load(host/'BRW1-FILESYSTEM-DELTA.json');check(fs==receipt['filesystemDelta']and fs['status']=='PASS'and fs['contract']=='BRW1-v1','CURRENT_LAYER_VERIFICATION_RECEIPT')
    pull=load(host/'brw1-pull.json');check(pull['exitCode']==0 and pull['argv']==['docker','pull','--platform','linux/amd64',expected],'CURRENT_ACTUAL_PULL_COMMAND')
    inspected=load(host/'brw1-image-inspect.json');check(inspected['exitCode']==0 and inspected['argv']==['docker','image','inspect',expected],'CURRENT_ACTUAL_INSPECT_COMMAND')
    info=json.loads(inspected['stdout']);check(len(info)==1,'CURRENT_SINGLE_IMAGE_INSPECT');info=info[0]
    check(info['Id']==proof['configDigest']==rt['config']['digest']and expected in info['RepoDigests']and info['Os']=='linux'and info['Architecture']=='amd64','CURRENT_ACTUAL_PULL_IDENTITY')
    for k in('User','Env','Entrypoint','Cmd','WorkingDir','Labels','Healthcheck'):check(info['Config'].get(k)==config['config'].get(k),'CURRENT_PULL_CONFIG:'+k)
    check(info['RootFS']['Layers']==config['rootfs']['diff_ids'],'CURRENT_PULL_DIFFIDS')
    if full:
        raw=origin_archive(host/'primary-origin.zip');old=lambda n:json.loads(raw['host/'+n]);primary_binding(old('BRW1-BUILD-RECEIPT.json'),old('IDENTITY.json'))
        primary=load(host/'PRIMARY-ORIGIN.json');check(primary=={'primaryBuild':origin,'artifactId':s['primaryArtifactId'],'archiveSHA256':ZIP_SHA,'seal':SEAL,'members':277,'priorPreflight':'FAIL','priorBrowser':'ERROR','originalBuildReceipt':old('BRW1-BUILD-RECEIPT.json'),'identity':old('IDENTITY.json')},'FINAL_EXACT_PRIMARY_ORIGIN')
        check(m==old('build-brw1.json'),'FINAL_EXACT_PRIMARY_METADATA')
        verified,new_rt,new_config,slsa=h['registry_identity'](root,RecordedRegistry(root),'brw1',s,m,origin,record=False);check(verified==proof,'FINAL_STRICT_REGISTRY_REPLAY')
        from brw1_contract import filesystem,contract,sealed
        b7=sealed(here/cfg['brw1']['b7Evidence']['file'],cfg['brw1']['b7Evidence']);check(b7==load(host/'B7-ACCEPTED-EVIDENCE.json'),'FINAL_EXACT_B7_SOURCE_PROOF')
        layers=[(host/('brw1-layer-'+str(i)+'.tar.gz')).read_bytes()for i in range(len(rt['layers'])-38)]
        check(filesystem(b7['baseRuntime'],b7['baseConfig'],new_rt,new_config,layers,contract(here,cfg),slsa)==fs,'FINAL_STRICT_LAYER_REPLAY')
    return {'image':expected,'proof':proof,'receipt':receipt,'configDigest':proof['configDigest']}



def home_proof(folder,h):
    from brw2_home_runtime import roles,EXPECTED
    root=folder.parents[2];cfg=h['CONFIG'];run=context(root,'current')['run'];s=cfg['brw2Reuse'];d=load(folder/'HOME-RUNTIME.json');primary=load(folder/'EXTERNAL-ADDRESSED.json')
    expected={'run':run,'ciTree':os.environ['EXPECTED_CI_TREE'],'phase':'preflight','image':s['image'],'container':primary['container']}
    check(d['context']==load(folder/'HOME-CONTEXT.json')==expected,'HOME_CURRENT_RUN_PHASE_CONTAINER_BINDING')
    check(d['status']=='PASS'and type(d['childExitCode'])is int and d['childExitCode']==0 and d['cleanupErrors']==[]and d['runtimeRemoved']is True,'HOME_CURRENT_RUNTIME_CLEANUP')
    check(d['uid']==d['gid']==10001 and d['cwd']=='/app'and d['command']==EXPECTED and d['changedKeys']==['HOME'],'HOME_ONLY_RUNTIME_CONTRACT')
    check(d['scriptSHA256']==s['runtimeLauncherSHA256']==digest(h['HERE']/s['runtimeLauncher'])==digest(folder/'brw2_home_runtime.py'),'HOME_EXACT_DELIVERED_LAUNCHER')
    st=d['scriptStat'];check(st['uid']==st['gid']==0 and st['mode']=='0o444'and st['writable']is False and not st['symlink'],'HOME_LAUNCHER_READONLY_OWNER')
    r=d['root'];home=d['home'];p=PurePosixPath(r['path']);check(p.parent==PurePosixPath('/tmp')and p.name.startswith('pqm-v330-home-')and home['path']==str(p/'home'),'HOME_FRESH_TMPFS_PATH')
    for v in(r,home):check(v['uid']==v['gid']==10001 and v['mode']=='0o700'and v['directory']and not v['symlink']and v['writable']and not v['readonlyFilesystem'],'HOME_OWNED0700')
    mount=d['tmpMount'];check(mount[4]=='/tmp'and mount[mount.index('-')+1]=='tmpfs'and {'rw','nosuid','nodev'}<=set(mount[5].split(','))and str(home['device'])==str(r['device']),'HOME_EXISTING_TMPFS_MOUNT')
    check(d['environment']['HOME']==d['expanduser']==home['path']and d['defaultHomeBefore']['path']=='/home/pqm-gate'and d['defaultHomeBefore']['readonlyFilesystem']and d['defaultHomeModified']is False,'HOME_EFFECTIVE_AND_DEFAULT_UNCHANGED')
    paths=[str(p),str(p/'home'),str(p/'home/.config'),str(p/'home/.cache'),str(p/'home/.local/share')]
    writes=d['writeProofs']+[d['crashpadWrite']];check([x['before']['path']for x in writes]==paths+[str(p/'home/.config/chromium/Crash Reports')],'HOME_EXACT_WRITE_PATHS')
    for w in writes:
        check(w['status']=='PASS'and w['operations']==['exclusive-create','write','fsync','rename','unlink']and w['before']==w['after'],'HOME_ACTUAL_WRITE_PROOF')
        st=w['before'];check(st['uid']==st['gid']==10001 and st['mode']=='0o700'and st['device']==home['device']and not st['readonlyFilesystem']and not st['symlink'],'HOME_WRITE_UID_MODE_MOUNT')
    info=load(folder/'inspect-always-after-logs.json')[0]
    stamp=lambda v:datetime.datetime.fromisoformat(v.replace('Z','+00:00')).timestamp()
    start,end=stamp(info['State']['StartedAt']),stamp(info['State']['FinishedAt'])
    check(start<=d['startedAt']<=d['finishedAt']<=end,'HOME_CURRENT_CONTAINER_TIME_BINDING')
    observations=[json.loads(l)for l in(folder/'HOME-PROCESSES.jsonl').read_text().splitlines()]
    check(all(type(r.get('observedAt'))in(int,float)and start<=r['observedAt']<=end for r in observations),'HOME_CURRENT_CONTAINER_TIME_BINDING')
    observed=roles([r['process']for r in observations],home['path'],wrapper_pid=d['wrapperPID'],environment=d['environment'])
    check(observed==d['effectiveInheritance']and all(observed.values()),'HOME_ACTUAL_CONTROLLER_DRIVER_CHROMIUM')
    return {'status':'PASS','home':home['path'],'effectiveInheritance':observed,'currentRun':run}


def browser_proof(folder):
    b=folder/'preflight/browser-startup';d=load(b/'browser-startup.json')
    check(d.get('status')=='PASS'and d.get('actualLinux')is True and d.get('actualBrowserStartup')is True,'BROWSER_ACTUAL_STARTUP_REQUIRED')
    check(type(d.get('fixtureExit'))is int and d['fixtureExit']==0 and d.get('cleanupPending')is False and d.get('cleanupErrors')==[]and not d.get('readinessCleanupErrors')and not d.get('traceback'),'BROWSER_CLEAN_LIFECYCLE_REQUIRED')
    screenshot=b/'startup.png';check(screenshot.is_file()and not screenshot.is_symlink()and screenshot.stat().st_size>0,'BROWSER_SCREENSHOT_REQUIRED')
    cleanup=load(b/'cleanup-diagnostics.json');check(cleanup['status']=='PASS'and cleanup['errors']==[]and cleanup['exitCode']==0,'BROWSER_CLEANUP_RECEIPT')
    check(d['fixtureStderrFile']=='browser-fixture.stderr.txt'and(b/d['fixtureStderrFile']).is_file(),'BROWSER_STDERR_REQUIRED')
    lines=(b/'fixture.stdout.log').read_text(encoding='utf-8').splitlines();check(bool(lines),'BROWSER_READY_LOG_REQUIRED');ready=json.loads(lines[0])
    check(re.fullmatch(r'http://127\.0\.0\.1:[0-9]+',ready['url'])and ready['temp']==d['temp']and PurePosixPath(ready['temp']).name.startswith('pqm-v330-tests-'),'BROWSER_OWNED_BACKEND_READY')
    childlog=(folder/'preflight/browser-startup.log').read_text(encoding='utf-8',errors='replace')
    check('Traceback (most recent call last)'not in childlog and 'Future exception was never retrieved'not in childlog and not(folder/'preflight/browser-startup-state/diagnostic-runtime').exists(),'BROWSER_STARTUP_CHILD_LOG_ERROR')
    return {'status':'PASS','screenshotSHA256':digest(screenshot),'fixtureExit':0,'guardedBackend':'exact source1471 fixture identity; accepted adapter sets startup only after login/page/screenshot'}

def driver(h):
    p=h['HERE']/'package/candidate/validation/v330_ci_driver_v4.py';sys.path.insert(0,str(h['HERE']/'package/candidate'))
    spec=importlib.util.spec_from_file_location('current_frozen_driver_reader',p);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m
def window(info,phase):
    def stamp(v):return datetime.datetime.fromisoformat(v.replace('Z','+00:00')).timestamp()
    check(isinstance(phase.get('startedAt'),(int,float))and isinstance(phase.get('finishedAt'),(int,float)),'CURRENT_PHASE_TIME_REQUIRED')
    check(phase['startedAt']-.001<=stamp(info['Created'])<=stamp(info['State']['StartedAt'])<=stamp(info['State']['FinishedAt'])<=phase['finishedAt']+.001,'CURRENT_CONTAINER_PHASE_WINDOW')
def ledger(folder,target,image,name):
    rows=load(folder/'host-commands.json');made=[x for x in rows if x.get('args',[])[:2]==['docker','create']and x.get('exitCode')==0]
    check(len(made)==1 and made[0]['stdout'].strip()==target,'CURRENT_CREATE_LEDGER')
    args=made[0]['args'];values={};i=2
    valued={'--name','--network','--user','--memory','--memory-swap','--cpus','--shm-size','--tmpfs','--mount','-e','--entrypoint'}
    while i<len(args)and args[i].startswith('-'):
        flag=args[i]
        if flag=='--read-only':i+=1;continue
        check(flag in valued and i+1<len(args),'CURRENT_CREATE_LEDGER_OPTIONS')
        values.setdefault(flag,[]).append(args[i+1]);i+=2
    prefix='pqm-v330-addressed-'if folder.parent.name=='addressed'else'pqm-v330-v3-'
    check(values.get('--name')==[name]and bool(re.fullmatch(re.escape(prefix)+'[0-9a-f]{16}',name)),'CURRENT_CREATE_LEDGER_NAME')
    check(i<len(args)and args[i]==image,'CURRENT_CREATE_LEDGER_IMAGE_POSITION')


def runtime(root,h,im):
    cfg=h['CONFIG'];host=root/'evidence/host';image_ref=im['image'];dr=driver(h);phases={n:load(host/('PHASE-'+n+'.json'))for n in ('prepare','verify-reuse','layout','image-source','selfcheck','preflight','restart','r1','collect')}
    check(all(x.get('phase')==n for n,x in phases.items()),'FINAL_PHASE_SUMMARY_BINDING')
    check(all(x['status']=='PASS'for x in phases.values()),'FINAL_REQUIRED_PHASE_PASS')
    ordered=list(phases.values())
    check(all(type(x.get(k))in(int,float) for x in ordered for k in ('startedAt','finishedAt'))and all(x['startedAt']<=x['finishedAt']for x in ordered)and all(a['finishedAt']<=b['startedAt']for a,b in zip(ordered,ordered[1:])),'FINAL_PHASE_EXECUTION_ORDER')
    expected_source=load(host/'SOURCE-BEFORE.json')
    check(expected_source['productAS']=='2a81abdde120149860c1809b115428922a703fe9'and expected_source['productTree']==cfg['productTree']and expected_source['productFiles']==1452 and expected_source['validationTree']==cfg['composite']['validationTree']and expected_source['validationFiles']==19 and expected_source['effectiveTree']==cfg['composite']['effectiveTree']and expected_source['effectiveFiles']==1471 and expected_source['manifestSha256']==cfg['composite']['manifestSHA256']and expected_source['sourceInventoryComplete']is True,'FINAL_EXACT_SOURCE_IDENTITY')
    for n in ('SOURCE-AFTER-REUSE-VERIFY.json','SOURCE-POSTIDENTITY.json'):check(load(host/n)==expected_source,'FINAL_HOST_SOURCE_POSTIDENTITY')
    seen={};runtime_rows={}
    # Read stored reports with the same primary validators. No Docker or test invocation.
    for phase in ('layout','image-source','preflight','restart','r1','postidentity'):
        folder=root/'evidence/addressed'/phase;primary=load(folder/'EXTERNAL-ADDRESSED.json');always=load(folder/'ALWAYS-ADDRESSED.json')
        check(primary.get('phase')==phase,'FINAL_PRIMARY_PHASE_BINDING:'+phase)
        check(always.get('phase')==phase,'FINAL_ALWAYS_PHASE_BINDING:'+phase)
        check(primary['status']==always['status']=='PASS'and primary['image']==image_ref,'FINAL_RUNTIME_RECEIPT_STATUS_IMAGE:'+phase)
        before=load(folder/'inspect-always.json');after=load(folder/'inspect-always-after-logs.json');check(len(before)==len(after)==1,'FINAL_SINGLE_RUNTIME_INSPECT');before,after=before[0],after[0]
        identity=dr.identity(after);check(identity==dr.identity(before)==primary['containerIdentity']==always['containerIdentity']and identity['id']==primary['containerId']and identity['name']==primary['container'],'FINAL_RUNTIME_IDENTITY:'+phase)
        check(identity['id']not in seen and after['Image']==im['configDigest'],'FINAL_NEW_RUNTIME_CONFIG:'+phase);seen[identity['id']]=phase
        check(type(primary.get('waitExitCode'))is int and type(after['State']['ExitCode'])is int and after['State']['Running']is False and after['State']['ExitCode']==primary['waitExitCode']==0 and after['State']['OOMKilled']is False,'FINAL_RUNTIME_EXIT:'+phase)
        h['container_contract'](after,folder,image_ref);check(after['Config']['Entrypoint']==['python']and after['Config']['Cmd']==h['phase_command'](phase),'FINAL_RUNTIME_COMMAND:'+phase)
        window(after,phases['r1'if phase=='postidentity'else phase]);ledger(folder,identity['id'],image_ref,identity['name'])
        logs=load(folder/'container-always-retrieval.json');check(logs==always['logs']==primary['logs']and logs['status']=='PASS'and logs['exitCode']==0 and logs['target']==identity['id'],'FINAL_RUNTIME_LOG_RECEIPT')
        log=folder/logs['logFile'];check(log.parent==folder and log.stat().st_size==logs['bytes']and digest(log)==logs['sha256'],'FINAL_RUNTIME_LOG_BYTES')
        proof=h['semantic_proof'](folder,phase);check(proof==always['proof']==primary['proof'],'FINAL_SHARED_RUNTIME_SEMANTICS:'+phase)
        if phase in ('image-source','postidentity'):check(proof['sourceIdentity']==expected_source,'FINAL_RUNTIME_SOURCE_POSTIDENTITY')
        runtime_rows[('addressed',phase)]=identity['id']
    retained=dr.validate_selfcheck(root/'evidence/containers',image_ref)
    for row in retained['results']:
        folder=root/'evidence/containers'/('selfcheck-'+row['scenario']);receipt=load(folder/'EXTERNAL-RESULT.json');before=load(folder/'container-inspect.json')[0];after=load(folder/'container-inspect-after-logs.json')[0];logs=load(folder/'container-retrieval.json')
        check(receipt.get('status')=='PASS'and receipt.get('scenario')==row['scenario']and receipt.get('image')==after['Config']['Image']==image_ref,'FINAL_RETENTION_RECEIPT_BINDING')
        check(all(receipt.get(k)=='PASS'for k in ('executionStatus','collectionStatus','retentionStatus'))and receipt.get('running')is False and receipt.get('logs')==logs,'FINAL_RETENTION_PRIMARY_STATUS_LOGS')
        proof=dr.assess(folder,receipt,before,after,logs,prior=True)
        check(proof['status']=='PASS'and proof['executionStatus']==proof['collectionStatus']==proof['retentionStatus']=='PASS','FINAL_RETENTION_CURRENT_RECEIPTS')
        ident=dr.identity(after);check(ident['id']not in seen and after['Image']==im['configDigest'],'FINAL_RETENTION_NEW_CONFIG_ID');seen[ident['id']]=row['scenario'];ledger(folder,ident['id'],image_ref,ident['name']);window(after,phases['selfcheck'])
        hc=after['HostConfig'];check(hc['Memory']==64*1024**2 and hc['NanoCpus']==10**9 and hc['ShmSize']==1024**3 and hc['Tmpfs']=={'/tmp':'rw,nosuid,nodev,size=8g'},'FINAL_RETENTION_BUDGET')
        runtime_rows[('containers',folder.name)]=ident['id']
    collection=load(host/'EXTERNAL-COLLECTION.json')
    check(collection['status']=='PASS'and collection['errors']==[]and collection['imageReady']is True and collection['assertionsExecuted']==0 and collection['primaryStatusesNeverRewritten']is True,'FINAL_COLLECTION_COMPLETE')
    check(collection['primaryPhases']=={k:v for k,v in phases.items()if k!='collect'},'FINAL_COLLECTION_PRIMARY_BINDING')
    rows=collection['availableRuntime'];check(len(rows)==len(runtime_rows)and{(r['area'],r['folder']):r['containerId']for r in rows}==runtime_rows,'FINAL_COLLECTION_ALL_CURRENT_CONTAINERS')
    for r in rows:
        folder=root/'evidence'/r['area']/r['folder'];check(load(folder/'COLLECTION-ONLY.json')==r,'FINAL_COLLECTION_ROW_BINDING')
        before=load(host/('collect-'+r['area']+'-'+r['folder']+'-before.json'));after=load(host/('collect-'+r['area']+'-'+r['folder']+'-after.json'))
        check(before['exitCode']==after['exitCode']==0 and before['argv']==after['argv']==['docker','inspect',r['containerId']],'FINAL_COLLECTION_INSPECT_COMMAND')
        bi=json.loads(before['stdout']);ai=json.loads(after['stdout']);check(len(bi)==len(ai)==1,'FINAL_COLLECTION_INSPECT_SINGLE')
        bi,ai=bi[0],ai[0];check(dr.identity(bi)==dr.identity(ai)and ai['Id']==r['containerId']and ai['Config']['Image']==image_ref and ai['Image']==im['configDigest']and bi['State']==ai['State']and ai['State']['Running']is False,'FINAL_COLLECTION_INSPECT_BINDING')
        check(r['status']=='PASS'and r['image']==image_ref and r['assertionsExecuted']==0,'FINAL_COLLECTION_RUNTIME_IMAGE')
        check(r['log']=='collection-only.log'and(folder/r['log']).stat().st_size==r['bytes']and digest(folder/r['log'])==r['sha256'],'FINAL_COLLECTION_LOG_BYTES')
    return {'status':'PASS','containers':len(runtime_rows),'preflightCases':7,'retention':4,'R1':'exact10PASS/SKIP0','postidentity':'host/runtime exact'}

def sealed(root):
    run=run_identity();e=root/'evidence';m=load(e/'MANIFEST.json');s=(e/'SEAL.sha256').read_text().split()
    check(s==[digest(e/'MANIFEST.json'),'MANIFEST.json']and str(m['runId'])==run['runId']and str(m['attempt'])==run['attempt'],'FINAL_CURRENT_SEAL_RUN')
    rows=m['members'];expected={r['path']:(r['bytes'],r['sha256'])for r in rows};check(len(expected)==len(rows),'FINAL_SEAL_UNIQUE')
    actual={p.relative_to(e).as_posix():p for p in e.rglob('*')if p.is_file()or p.is_symlink()};check(set(actual)==set(expected)|{'MANIFEST.json','SEAL.sha256'},'FINAL_SEAL_MEMBER_SET')
    for n,(size,sha)in expected.items():check(not actual[n].is_symlink()and actual[n].stat().st_size==size and digest(actual[n])==sha,'FINAL_SEAL_MEMBER_BYTES:'+n)
    archive=root/'upload/evidence.tar.gz';check((root/'upload/evidence.tar.gz.sha256').read_text().split()==[digest(archive),'evidence.tar.gz'],'FINAL_UPLOAD_TAR_SHA')
    export=load(root/'export-receipt.json');check(export['archiveSHA256']==digest(archive)and export['manifestSHA256']==s[0]and export['members']==len(rows),'FINAL_EXPORT_CURRENT_MANIFEST')
    found={}
    with tarfile.open(archive,mode='r:gz')as t:
        for member in t:
            p=PurePosixPath(member.name);check(p.as_posix()==member.name and not p.is_absolute()and '..'not in p.parts and p.parts[0]=='evidence','FINAL_ARCHIVE_PATH')
            if member.isdir():continue
            name=p.relative_to('evidence').as_posix();check(member.isfile()and name not in found,'FINAL_ARCHIVE_REGULAR_UNIQUE');raw=t.extractfile(member).read();found[name]=(len(raw),hashlib.sha256(raw).hexdigest())
    target={**expected,**{n:(actual[n].stat().st_size,digest(actual[n]))for n in ('MANIFEST.json','SEAL.sha256')}};check(found==target,'FINAL_UPLOADED_ARCHIVE_BINDING')
    return {'members':len(rows),'manifestSHA256':s[0],'archiveSHA256':digest(archive)}

def final(root,h):
    context(root,'final')
    check(os.environ['SEAL_OUTCOME']==os.environ['UPLOAD_OUTCOME']=='success','FINAL_SEAL_UPLOAD_OUTCOME')
    check(re.fullmatch('[0-9]+',os.environ['ARTIFACT_ID'])and re.fullmatch('[0-9a-f]{64}',os.environ['ARTIFACT_DIGEST']),'FINAL_ARTIFACT_IDENTITY')
    run=run_identity();owner=load(root/'OWNER.json');ident=load(root/'evidence/host/IDENTITY.json')
    check(str(owner['run'])==run['runId']and str(owner['attempt'])==run['attempt']and ident['ciSHA']==run['ciSHA']and ident['ciTree']==os.environ['EXPECTED_CI_TREE'],'FINAL_OWNED_RUN_SERVICE_TREE')
    im=image(root,h,full=True);rt=runtime(root,h,im);seal=sealed(root)
    return {'status':'PASS','scope':'BRW2 reuse addressed current evidence only; full Gate57/target resources NOT_RUN','run':run,'image':im['image'],'runtime':rt,'seal':seal,'artifactId':os.environ['ARTIFACT_ID'],'artifactDigest':os.environ['ARTIFACT_DIGEST']}
