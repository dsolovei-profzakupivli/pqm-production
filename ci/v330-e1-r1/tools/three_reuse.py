"""Fresh read-only ba92 reuse. Historical build origin is never relabelled."""
from pathlib import Path,PurePosixPath
import hashlib,io,json,subprocess,tarfile,zipfile
from ci_integrity import check,digest
from ci_current import load,context

def primary_archive(path,pins):
    check(digest(path)==pins['archiveSHA256'],'PRIMARY_DERIVED_ARCHIVE_SHA')
    with zipfile.ZipFile(path)as z:
        check(set(z.namelist())=={'evidence.tar.gz','evidence.tar.gz.sha256'}and len(z.namelist())==2,'PRIMARY_EXACT_ZIP')
        compressed=z.read('evidence.tar.gz');check(z.read('evidence.tar.gz.sha256').decode().split()==[hashlib.sha256(compressed).hexdigest(),'evidence.tar.gz'],'PRIMARY_TAR_SHA')
    files={};total=0
    with tarfile.open(fileobj=io.BytesIO(compressed),mode='r:gz')as t:
        for m in t:
            p=PurePosixPath(m.name);check(p.as_posix()==m.name and not p.is_absolute()and'..'not in p.parts and p.parts[0]=='evidence','PRIMARY_SAFE_PATH')
            if m.isdir():continue
            name=p.relative_to('evidence').as_posix();check(m.isfile()and name not in files,'PRIMARY_REGULAR_UNIQUE')
            total+=m.size;check(total<=64*1024**2,'PINNED_SMALL_PRIMARY_BUDGET');files[name]=t.extractfile(m).read()
    manifest=json.loads(files['MANIFEST.json']);seal=hashlib.sha256(files['MANIFEST.json']).hexdigest()
    check(seal==pins['seal']and files['SEAL.sha256'].decode().split()==[seal,'MANIFEST.json'],'PRIMARY_DERIVED_SEAL')
    check(str(manifest['runId'])==pins['primaryBuild']['runId']and str(manifest['attempt'])=='1','PRIMARY_RUN_ATTEMPT')
    listed={r['path']:r for r in manifest['members']};check(len(listed)==len(manifest['members'])==366 and set(files)==set(listed)|{'MANIFEST.json','SEAL.sha256'},'PRIMARY366_MEMBERS')
    for name,row in listed.items():check(len(files[name])==row['bytes']and hashlib.sha256(files[name]).hexdigest()==row['sha256'],'PRIMARY_MEMBER_HASH:'+name)
    return files

def binding(root,s):
    pins=s['CFG']['reuse'];proof=s['contract']();check(pins['image']=='ghcr.io/dsolovei-profzakupivli/pqm-v330-gate-ci@sha256:ba92e9309c480896add995d65a8fb1ab471b4b958ad6785a27be8dccce005274','EXACT_ACCEPTED_IMAGE')
    check(pins['primaryBuild']=={'runId':'50630408382','attempt':'1','ciSHA':'61e988e69062e8b526df51230237e07603a4ccb7'}and pins['primaryTree']=='69ab82fc20203c83be554465e4614f140cf517b4','EXACT_PRIMARY_BUILD')
    check(pins['artifactId']==17368340521 and pins['archiveSHA256']=='e172844e0fa068a7530b8572b0fc2b9297f2bcc36c71655ef3f983bb16799d39'and pins['seal']=='6874c11e7dbd2383d0f9eb795ce683b067186a68b7e8a72cc335c5a615eb330e','EXACT_PRIMARY_CANONICAL')
    check(s['origin']()!=pins['primaryBuild']and s['CFG']['maximumDerivedBuilds']==0,'NEW_VERIFICATION_NO_NEW_BUILD')
    return pins,proof

def primary_binding(files,pins,c):
    get=lambda n:json.loads(files['host/'+n]);old=get('THREE-BUILD-RECEIPT.json');ident=get('IDENTITY.json');m=get('build-three.json')
    check(ident['ciSHA']==pins['primaryBuild']['ciSHA']and ident['ciTree']==pins['primaryTree']and ident['productSHA']==c['source']['productAS'],'PRIMARY_CI_SOURCE')
    check(old['status']=='PASS'and old['buildRun']==pins['primaryBuild']and old['image']==pins['image']and old['source']==c['source']and old['baseImage']==c['base']['image']and old['basePrimaryBuild']==c['base']['primaryBuild'],'PRIMARY_BUILD_SOURCE_BASE')
    for k,v in {'derivedBuilds':1,'inputBuilds':0,'dependencyBuilds':0,'fallbackBuilds':0}.items():check(type(old[k])is int and old[k]==v,'PRIMARY_ACTUAL_BUILD_COUNTS')
    check(m['containerimage.digest']==pins['image'].split('@')[1]and m['image.name']==old['tag'],'PRIMARY_METADATA_TAG_DIGEST')
    origin=m['buildx.build.provenance']['invocation']['environment']
    for k,v in {'github_run_id':'runId','github_run_attempt':'attempt','github_workflow_sha':'ciSHA'}.items():check(origin.get(k)==pins['primaryBuild'][v],'PRIMARY_METADATA_BUILD_ORIGIN')
    check(get('PHASE-taxonomy.json')['status']=='FAIL','PRIMARY_FAIL_NOT_RECLASSIFIED')
    return old,m

def counts():return {'derivedBuilds':0,'inputBuilds':0,'dependencyBuilds':0,'registryWrites':0,'fallbackBuilds':0}

def verify(root,s):
    H=s['H'];save=s['SAVE'];host=root/'evidence/host';pins,c=binding(root,s);H.require_phases(root,['prepare'])
    intent={'verificationRun':s['origin'](),'ciTree':s['os'].environ['EXPECTED_CI_TREE'],'primaryBuild':pins['primaryBuild'],'image':pins['image'],'counts':counts(),'rebuildAllowed':False}
    with(host/'THREE-VERIFICATION-INTENT.json').open('x')as f:json.dump(intent,f)
    archive=host/'primary-derived-origin.zip'
    with archive.open('xb')as f:p=subprocess.run(['gh','api','--method','GET','repos/'+s['CONFIG']['repository']+'/actions/artifacts/'+str(pins['artifactId'])+'/zip'],stdout=f,stderr=subprocess.PIPE,timeout=60)
    save(host/'PRIMARY-DERIVED-GET.json',{'Method':'GET','artifactId':pins['artifactId'],'exitCode':p.returncode,'stderr':H.redacted(p.stderr.decode(errors='replace'))});check(p.returncode==0,'PRIMARY_DERIVED_GET')
    files=primary_archive(archive,pins);old,m=primary_binding(files,pins,c)
    save(host/'PRIMARY-THREE-BUILD-RECEIPT.json',old);save(host/'PRIMARY-THREE-BUILD-METADATA.json',m)
    save(host/'PRIMARY-DERIVED-ORIGIN.json',{'artifactId':pins['artifactId'],'archiveSHA256':pins['archiveSHA256'],'seal':pins['seal'],'members':366,'primaryBuild':pins['primaryBuild'],'primaryCI':'FAIL','taxonomyHostAcceptance':'FAIL','currentVerificationRun':s['origin']()})
    reader=H.RegistryRead(root)
    try:proof,rt,config,fs=s['registry'](root,s['Recorded'](root,reader),m,True)
    finally:reader.token=None
    check(proof==old['proof']and fs==old['filesystemDelta'],'FRESH_EXACT_HISTORICAL_IMAGE_PROOFS')
    H.call(['docker','pull','--platform','linux/amd64',pins['image']],root,'three-pull',timeout=600)
    H.call(['docker','image','inspect',pins['image']],root,'three-image-inspect',timeout=60);s['validate_pull'](root,proof,config)
    check(s['shutil'].disk_usage(root).free>=30*1024**3,'POST_PULL_DISK_RESERVE')
    save(host/'SOURCE-THREE-AFTER-VERIFY.json',s['new_source'](root))
    save(host/'THREE-VERIFICATION-RECEIPT.json',{'status':'PASS','primaryBuild':pins['primaryBuild'],'verificationRun':s['origin'](),'ciTree':s['os'].environ['EXPECTED_CI_TREE'],'image':pins['image'],'source':c['source'],'counts':counts(),'proof':proof,'filesystemDelta':fs,'actualPull':'PASS','archiveSHA256':pins['archiveSHA256'],'seal':pins['seal'],'priorCI':'FAIL','priorTaxonomyHostAcceptance':'FAIL'})
    current(root,s)

def current(root,s):
    context(root,'current');pins,c=binding(root,s);host=root/'evidence/host';r=load(host/'THREE-VERIFICATION-RECEIPT.json')
    check(r['status']=='PASS'and r['primaryBuild']==pins['primaryBuild']and r['verificationRun']==s['origin']()and r['ciTree']==s['os'].environ['EXPECTED_CI_TREE'],'CURRENT_VERIFICATION_ORIGIN')
    check(r['image']==pins['image']and r['source']==c['source']and r['counts']==counts()and all(type(v)is int and v==0 for v in r['counts'].values()),'ZERO_BUILD_WRITE_FALLBACK_REUSE')
    expected={'verificationRun':s['origin'](),'ciTree':s['os'].environ['EXPECTED_CI_TREE'],'primaryBuild':pins['primaryBuild'],'image':pins['image'],'counts':counts(),'rebuildAllowed':False}
    check(load(host/'THREE-VERIFICATION-INTENT.json')==expected,'CURRENT_EXCLUSIVE_VERIFICATION_INTENT')
    check(r['archiveSHA256']==pins['archiveSHA256']and r['seal']==pins['seal']and digest(host/'primary-derived-origin.zip')==pins['archiveSHA256']and r['priorCI']==r['priorTaxonomyHostAcceptance']=='FAIL','PRIMARY_ARTIFACT_FAIL_PRESERVED')
    files=primary_archive(host/'primary-derived-origin.zip',pins);old,m=primary_binding(files,pins,c)
    check(load(host/'PRIMARY-THREE-BUILD-RECEIPT.json')==old and load(host/'PRIMARY-THREE-BUILD-METADATA.json')==m,'ORIGINAL_PRIMARY_RECEIPTS_UNCHANGED')
    proof,rt,cfg,fs=s['registry'](root,s['Recorded'](root),m,False)
    check(proof==r['proof']==old['proof']and fs==r['filesystemDelta']==old['filesystemDelta'],'CURRENT_STRICT_RAW_REPLAY')
    s['validate_pull'](root,proof,cfg)
    return proof
