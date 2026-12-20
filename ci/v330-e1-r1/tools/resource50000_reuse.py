"""Fresh exact5e983a20 reuse; original missing build receipt is never invented."""
from pathlib import Path,PurePosixPath
import copy,hashlib,io,json,os,shutil,subprocess,tarfile,types,zipfile
import resource50000_image as B
from ci_integrity import check,digest
from ci_current import load,context,run_identity
H=B.H;HERE=B.HERE;CONFIG=B.CONFIG;CFG=B.CFG;PINS=CONFIG['resource50000Reuse'];SAVE=H.save

def origin():return run_identity()

def zero_counts():return {'derivedBuilds':0,'registryWrites':0,'inputBuilds':0,'dependencyBuilds':0,'fallbackBuilds':0}

def contract():
    c=B.contract()
    expected={'image':'ghcr.io/dsolovei-profzakupivli/pqm-v330-gate-ci@sha256:5e983a20b21252ea7a5154df60b919ed27698923ab846661db2d7ea2acf279ba','runtimeManifestDigest':'sha256:092a4487211701bbf441618de6a4ae3513532379e0924b1ef13989370c7712c7','configDigest':'sha256:3cbc38cd15cb1b534482dfee49e3467b0fcde52991b6512ca2143c1da88f6174','attestationManifestDigest':'sha256:52513713932885ecd5f597e061155d094759d64aae4fd6a7737cd120fc071542','primaryBuild':{'runId':'50666102654','attempt':'1','ciSHA':'040346e1a202af15932fe8540405e98692e647b8'},'primaryTree':'720b421ec4d8b3658a540fbd7e8457459d33a091','artifactId':17382536008,'members':113,'archiveSHA256':'ee03b2f4450eb90e758ff05aabb31dd4c5acbaf0b9ef11704d82904784cb720c','seal':'c00b6eb21cbdb881bbac9d02c857e389a16b504e861926772bfe10a6f43170a2'}
    for k,v in expected.items():check(PINS[k]==v,'EXACT_RESOURCE50000_REUSE_PIN:'+k)
    check(PINS['historicalBuildPhase']=='FAIL'and PINS['historicalBuildReceipt']=='MISSING','PRIMARY_FAILURE_NOT_RECLASSIFIED')
    check(all(type(PINS[k])is int and PINS[k]==v for k,v in zero_counts().items()),'REUSE_COUNTS_EXACT_INTEGER0')
    return c

def primary_archive(path):
    contract();check(digest(path)==PINS['archiveSHA256'],'PRIMARY_ARCHIVE_SHA256')
    with zipfile.ZipFile(path)as z:
        check(len(z.namelist())==2 and set(z.namelist())=={'evidence.tar.gz','evidence.tar.gz.sha256'},'PRIMARY_EXACT_ZIP_MEMBERS')
        compressed=z.read('evidence.tar.gz');check(z.read('evidence.tar.gz.sha256').decode().split()==[hashlib.sha256(compressed).hexdigest(),'evidence.tar.gz'],'PRIMARY_TAR_SHA256')
    files={};total=0
    with tarfile.open(fileobj=io.BytesIO(compressed),mode='r:gz')as t:
        for m in t:
            p=PurePosixPath(m.name);check(p.as_posix()==m.name and not p.is_absolute()and'..'not in p.parts and p.parts[0]=='evidence','PRIMARY_SAFE_PATH')
            if m.isdir():continue
            n=p.relative_to('evidence').as_posix();check(m.isfile()and n not in files,'PRIMARY_UNIQUE_REGULAR_MEMBER');total+=m.size;check(total<=64*1024**2,'PINNED_SMALL_PRIMARY_BUDGET');files[n]=t.extractfile(m).read()
    manifest=json.loads(files['MANIFEST.json']);seal=hashlib.sha256(files['MANIFEST.json']).hexdigest();check(seal==PINS['seal']and files['SEAL.sha256'].decode().split()==[seal,'MANIFEST.json'],'PRIMARY_MANIFEST_SEAL')
    check(str(manifest['runId'])==PINS['primaryBuild']['runId']and str(manifest['attempt'])=='1','PRIMARY_RUN_ATTEMPT')
    rows={r['path']:r for r in manifest['members']};check(len(rows)==len(manifest['members'])==113 and set(files)==set(rows)|{'MANIFEST.json','SEAL.sha256'},'PRIMARY113_EXACT_MEMBERS')
    for n,r in rows.items():check(len(files[n])==r['bytes']and hashlib.sha256(files[n]).hexdigest()==r['sha256'],'PRIMARY_MEMBER_BYTES_SHA256:'+n)
    return files

def historical_environment():
    e=dict(vars(B),origin=lambda:PINS['primaryBuild'])
    for name in('tags','builder','build_argv','intent'):e[name]=types.FunctionType(getattr(B,name).__code__,e,name)
    return e

def primary_binding(files):
    get=lambda n:json.loads(files['host/'+n]);c=contract();ident=get('IDENTITY.json');m=get('build-resource50000.json');intent=get('R50000-BUILD-INTENT.json');build=get('build-resource50000-logs.json');env=historical_environment()
    check('host/R50000-BUILD-RECEIPT.json'not in files,'MISSING_HISTORICAL_RECEIPT_MUST_STAY_MISSING')
    check(ident['ciSHA']==PINS['primaryBuild']['ciSHA']and ident['ciTree']==PINS['primaryTree']and ident['productSHA']==c['source']['productAS']and ident['productTree']==c['source']['productTree'],'PRIMARY_EXACT_SOURCE_ORIGIN')
    phase=get('PHASE-build-derived.json');check(phase['status']=='FAIL'and phase['error']=='ValueError: CURRENT_PROOF_MISSING_OR_ALIAS:two-pull.json','PRIMARY_BUILD_PHASE_FAIL_PRESERVED')
    args=build['argv'];root=PurePosixPath(args[args.index('--metadata-file')+1]).parents[2]
    check(intent==env['intent']()and build['exitCode']==0 and args==env['build_argv'](root)and m['image.name']==env['tags']()and m['containerimage.digest']==PINS['image'].split('@')[1],'PRIMARY_ACTUAL_BUILD_INTENT_COMMAND_TAG_DIGEST')
    metadata=m['buildx.build.provenance']['invocation']['environment']
    for k,v in {'github_run_id':'runId','github_run_attempt':'attempt','github_workflow_sha':'ciSHA'}.items():check(metadata.get(k)==PINS['primaryBuild'][v],'PRIMARY_METADATA_ORIGIN')
    summary={'primaryBuild':PINS['primaryBuild'],'artifactId':PINS['artifactId'],'archiveSHA256':PINS['archiveSHA256'],'seal':PINS['seal'],'members':113,'historicalBuildPhase':'FAIL','historicalBuildReceipt':'MISSING','actualBuildCommandExit':0,'originalBuildIntent':intent,'source':c['source']}
    return summary,m

def registry(root,reader,metadata,record):
    env=historical_environment();fn=types.FunctionType(B.registry.__code__,env,'strict_original_resource50000_registry',B.registry.__defaults__)
    proof,rt,cfg,fs=fn(root,reader,metadata,record)
    check(proof['image']==PINS['image']and proof['platformManifestDigest']==PINS['runtimeManifestDigest']and proof['configDigest']==PINS['configDigest']and proof['attestationDigests']==[PINS['attestationManifestDigest']],'EXACT_IMMUTABLE_REUSE_IDENTITY')
    check(fs['inheritedLayers']==49 and fs['newLayers']==2 and len(rt['layers'])==len(cfg['rootfs']['diff_ids'])==51,'EXACT49_PLUS2_LAYERS_DIFFIDS')
    return proof,rt,cfg,fs

def primary_pull_binding(files,proof,cfg):
    def read(path):
        p=PurePosixPath(str(path).replace('\\','/'));name=p.name;check(name in('resource50000-pull.json','resource50000-image-inspect.json'),'PRIMARY_PULL_RECORD_NAME');return json.loads(files['host/'+name])
    e=dict(vars(B),load=read);return types.FunctionType(B.validate_pull.__code__,e,'historical_actual_pull',B.validate_pull.__defaults__)(Path('/primary'),proof,cfg)

def intent():return {'contract':'RESOURCE50000-REUSE-v1','verificationRun':origin(),'ciTree':os.environ['EXPECTED_CI_TREE'],'primaryBuild':PINS['primaryBuild'],'image':PINS['image'],'source':CFG['source'],'counts':zero_counts(),'rebuildAllowed':False,'historicalBuildPhase':'FAIL','historicalBuildReceipt':'MISSING'}

def overlay(root):
    B.base_overlay(root);B.overlay(root)

def verify(root):
    context(root,'verify-reuse');contract();H.require_phases(root,['prepare']);host=root/'evidence/host'
    with(host/'R50000-REUSE-INTENT.json').open('x')as f:json.dump(intent(),f)
    archive=host/'primary-resource50000-origin.zip'
    with archive.open('xb')as f:p=subprocess.run(['gh','api','--method','GET','repos/'+CONFIG['repository']+'/actions/artifacts/'+str(PINS['artifactId'])+'/zip'],stdout=f,stderr=subprocess.PIPE,timeout=60)
    SAVE(host/'PRIMARY-R50000-GET.json',{'Method':'GET','artifactId':PINS['artifactId'],'exitCode':p.returncode,'stderr':H.redacted(p.stderr.decode(errors='replace'))});check(p.returncode==0,'PRIMARY_RESOURCE50000_GET')
    files=primary_archive(archive);summary,m=primary_binding(files);SAVE(host/'PRIMARY-R50000-ORIGIN.json',summary);SAVE(host/'PRIMARY-R50000-BUILD-METADATA.json',m)
    reader=H.RegistryRead(root)
    try:proof,rt,cfg,fs=registry(root,B.Recorded(root,reader),m,True)
    finally:reader.token=None
    primary_pull_binding(files,proof,cfg)
    H.call(['docker','pull','--platform','linux/amd64',PINS['image']],root,'resource50000-pull',timeout=600)
    H.call(['docker','image','inspect',PINS['image']],root,'resource50000-image-inspect',timeout=60);B.validate_pull(root,proof,cfg)
    check(shutil.disk_usage(root).free>=30*1024**3,'POST_PULL_DISK_RESERVE')
    SAVE(host/'SOURCE-TWO-AFTER-VERIFY.json',new_source(root));SAVE(host/'IMAGES.json',{'gate':PINS['image']})
    SAVE(host/'R50000-REUSE-VERIFICATION.json',{'status':'PASS','contract':'RESOURCE50000-REUSE-v1','primaryBuild':PINS['primaryBuild'],'verificationRun':origin(),'ciTree':os.environ['EXPECTED_CI_TREE'],'image':PINS['image'],'source':CFG['source'],'counts':zero_counts(),'proof':proof,'filesystemDelta':fs,'actualPull':'PASS','archiveSHA256':PINS['archiveSHA256'],'seal':PINS['seal'],'historicalBuildPhase':'FAIL','historicalBuildReceipt':'MISSING'})
    current_image(root)

def current_image(root):
    context(root,'current');contract();host=root/'evidence/host';r=load(host/'R50000-REUSE-VERIFICATION.json');check(r['status']=='PASS'and r['contract']=='RESOURCE50000-REUSE-v1'and r['primaryBuild']==PINS['primaryBuild']and r['verificationRun']==origin()and r['ciTree']==os.environ['EXPECTED_CI_TREE'],'CURRENT_REUSE_ORIGIN')
    check(r['image']==PINS['image']and r['source']==CFG['source']and r['counts']==zero_counts()and all(type(v)is int and v==0 for v in r['counts'].values()),'CURRENT_COUNTS_EXACT_INTEGER0')
    check(r['historicalBuildPhase']=='FAIL'and r['historicalBuildReceipt']=='MISSING'and r['archiveSHA256']==PINS['archiveSHA256']and r['seal']==PINS['seal'],'PRIMARY_FAILURE_AND_SEAL_PRESERVED')
    check(not(host/'R50000-BUILD-INTENT.json').exists()and not(host/'R50000-BUILD-RECEIPT.json').exists(),'CURRENT_NO_BUILD_OR_RECONSTRUCTED_RECEIPT')
    check(load(host/'R50000-REUSE-INTENT.json')==intent()and load(host/'IMAGES.json')=={'gate':PINS['image']},'CURRENT_EXCLUSIVE_REUSE_INTENT_IMAGE')
    files=primary_archive(host/'primary-resource50000-origin.zip');summary,m=primary_binding(files)
    check(load(host/'PRIMARY-R50000-ORIGIN.json')==summary and load(host/'PRIMARY-R50000-BUILD-METADATA.json')==m,'HISTORICAL_RECORDS_UNCHANGED')
    proof,rt,cfg,fs=registry(root,B.Recorded(root),m,False);check(proof==r['proof']and fs==r['filesystemDelta'],'CURRENT_STRICT_RECORDED_REGISTRY_REPLAY')
    primary_pull_binding(files,proof,cfg);B.validate_pull(root,proof,cfg);return proof


def isolated_view(root):
    env=dict(vars(H));cfg=copy.deepcopy(CONFIG);ids=CFG['source']
    cfg['composite'].update(manifest=CFG['manifest'],manifestSHA256=ids['manifestSHA256'],validationTree=ids['validationTree'],effectiveTree=ids['effectiveTree'],validationFiles=20,effectiveFiles=1472)
    cfg['brw2Reuse']['image']=PINS['image']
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

S=types.SimpleNamespace(contract=contract,overlay=overlay,verify_reuse=verify,current_image=current_image,new_source=new_source)
