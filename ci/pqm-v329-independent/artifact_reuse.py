"""Reuse the accepted Docker-save bundle, without rebuilding either runtime."""
import argparse
from datetime import datetime, timezone
import gzip
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import tarfile
import urllib.request
import urllib.error
import zipfile

REPO = 'dsolovei-profzakupivli/pqm-production'
RUN = 49101113155
ARTIFACT = 16671428573
COMMIT = '7651d57afa1f998fd5efe2f1c5f419544c807593'
TREE = 'bc6df7d0ec8fb316f2391a0118adee95c6fad5d2'
BASELINE = '7770d11b8168eea7d92a3a592cc80bff3ac50db7'
ZIP_SHA = '3ec06669947f37ab9dc67dbeea5ef30609d245e8d2a5be6760bbddceee67907b'
TAR_SHA = 'ba5926deaeb996835932a7f2245529b35b384e5120911afed449174bda37cc37'
IMAGES = {'pqm-ci:tested':'sha256:53fe94d024ec55e226cadfafe0831c1c102a967804851b6801b4f7e620561393',
          'pqm-ci:baseline':'sha256:885403512fdea6ad05cd1d3c068730d6cf8d505a3d24956b9b09d326006d3907'}
CRITERIA = 'dd1cb31ed41221893737d939d7618f453bb965a20e94299342ad6628a7781a0e'

def require(value, message):
    if not value:
        raise RuntimeError(message)

def api(path):
    return json.loads(subprocess.check_output(['gh','api','repos/'+REPO+'/'+path]))

def sha_stream(stream):
    h=hashlib.sha256()
    for block in iter(lambda:stream.read(1024*1024), b''):
        h.update(block)
    return h.hexdigest()

def metadata():
    artifact=api('actions/artifacts/'+str(ARTIFACT))
    run=api('actions/runs/'+str(RUN))
    commit=api('git/commits/'+COMMIT)
    require(artifact['id']==ARTIFACT and artifact['name']=='pqm-v329-images', 'Artifact identity changed')
    require(not artifact['expired'] and datetime.fromisoformat(artifact['expires_at'].replace('Z','+00:00'))>datetime.now(timezone.utc), 'Canonical artifact expired: STOP; no automatic rebuild or fallback')
    require(artifact['digest']=='sha256:'+ZIP_SHA, 'API artifact digest mismatch')
    require(artifact['workflow_run']['id']==RUN and artifact['workflow_run']['head_sha']==COMMIT, 'Artifact provenance mismatch')
    require(run['head_sha']==COMMIT and run['repository']['full_name']==REPO and run['status']=='completed', 'Source run mismatch')
    require(commit['tree']['sha']==TREE, 'Accepted tree mismatch')
    jobs=api('actions/runs/'+str(RUN)+'/jobs?per_page=100')
    require(any(j['name']=='Full Gate / delivery / regression' and j['conclusion']=='success' for j in jobs['jobs']), 'Accepted source Gate job not successful')
    return dict(checkedUTC=datetime.now(timezone.utc).isoformat(),artifact=artifact,sourceRun=run,sourceCommit=commit,sourceJobs=jobs,baseline=BASELINE)

def check_overlay(root):
    allowed={'ci/pqm-v329-independent/resource_driver.py','ci/pqm-v329-independent/driver_support.py',
             'ci/pqm-v329-independent/artifact_reuse.py','.github/workflows/release-checks.yml'}
    changed=subprocess.check_output(['git','diff','--no-renames','--name-only',COMMIT,'HEAD'],cwd=root,text=True).splitlines()
    dirty=subprocess.check_output(['git','status','--porcelain','--untracked-files=all'],cwd=root,text=True)
    require(not dirty.strip(), 'Resource checkout must be clean before evidence creation')
    require(set(changed)<=allowed, 'Changes outside CI-only overlay: '+repr(sorted(set(changed)-allowed)))
    actual=hashlib.sha256((root/'ci/pqm-v329-independent/criteria-proposal.json').read_bytes()).hexdigest()
    require(actual==CRITERIA, 'Approved resource criteria changed')
    return dict(acceptedCommit=COMMIT,acceptedTree=TREE,driverCommit=subprocess.check_output(['git','rev-parse','HEAD'],cwd=root,text=True).strip(),changed=changed,criteriaSHA256=actual)

def validate_inspect(rows):
    require(len(rows)==2, 'Expected exactly two accepted images')
    require({t:r['Id'] for r in rows for t in r.get('RepoTags',[])}==IMAGES, 'Image IDs/tags mismatch')
    require(all(r['Os']=='linux' and r['Architecture']=='amd64' for r in rows), 'Image platform changed')

def verify_archive(archive, check_tar_configs=True):
    with archive.open('rb') as f:
        require(sha_stream(f)==ZIP_SHA, 'Canonical ZIP digest mismatch')
    with zipfile.ZipFile(archive) as z:
        require(set(z.namelist())=={'images.tar.gz','inspect.json','SHA256SUMS'}, 'Unexpected canonical bundle members')
        require(z.read('SHA256SUMS').decode().strip()==TAR_SHA+'  images.tar.gz', 'Canonical inner checksum changed')
        rows=json.loads(z.read('inspect.json'));validate_inspect(rows)
        with z.open('images.tar.gz') as f:
            require(sha_stream(f)==TAR_SHA, 'Canonical Docker-save checksum mismatch')
        configs={};manifest=None
        if check_tar_configs:
            # Stream the existing archive; never duplicate/extract image layers.
            with z.open('images.tar.gz') as f, tarfile.open(fileobj=f,mode='r|gz') as tar:
                for member in tar:
                    if member.name=='manifest.json' or (member.isfile() and member.size<1024*1024 and (member.name.endswith('.json') or member.name.rsplit('/',1)[-1] in {x.split(':')[1] for x in IMAGES.values()})):
                        raw=tar.extractfile(member).read()
                        if member.name=='manifest.json':manifest=json.loads(raw)
                        else:configs[member.name]=hashlib.sha256(raw).hexdigest()
            require(manifest is not None and len(manifest)==2, 'Docker-save manifest missing')
            got={tag:'sha256:'+configs[r['Config']] for r in manifest for tag in r['RepoTags']}
            require(got==IMAGES, 'Docker-save config hashes differ from accepted IDs')
    return dict(status='PASS',zipSHA256=ZIP_SHA,imageArchiveSHA256=TAR_SHA,images=IMAGES,configHashesChecked=check_tar_configs)

def probe_download():
    """API GET must redirect to a readable archive. Do not log signed URLs/tokens."""
    import os
    token=os.environ.get('GH_TOKEN') or os.environ.get('GITHUB_TOKEN')
    if not token:
        # Let gh use its configured credential provider; do not extract credentials.
        proc=subprocess.Popen(['gh','api','-H','Range: bytes=0-3','repos/'+REPO+'/actions/artifacts/'+str(ARTIFACT)+'/zip'],stdout=subprocess.PIPE,stderr=subprocess.PIPE)
        import threading
        timer=threading.Timer(30,proc.kill);timer.start()
        try:
            magic=proc.stdout.read(4)
            if magic!=b'PK\x03\x04':
                _,error=proc.communicate(timeout=10)
                raise RuntimeError('Authenticated artifact byte probe failed: '+error.decode(errors='replace')[-1000:])
            return dict(checkedUTC=datetime.now(timezone.utc).isoformat(),transport='gh credential provider; ranged GET; stop after 4 bytes',zipMagic=magic.hex(),signedURLStored=False)
        finally:
            timer.cancel()
            if proc.poll() is None:proc.terminate()
            proc.communicate(timeout=10)
    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self,*args,**kwargs):return None
    opener=urllib.request.build_opener(NoRedirect)
    req=urllib.request.Request('https://api.github.com/repos/'+REPO+'/actions/artifacts/'+str(ARTIFACT)+'/zip',headers={'Authorization':'Bearer '+token,'Accept':'application/vnd.github+json'})
    try:
        opener.open(req,timeout=30)
        raise RuntimeError('Expected signed archive redirect')
    except urllib.error.HTTPError as ex:
        require(ex.code==302,'Artifact GET did not authorize a redirect: '+str(ex.code))
        location=ex.headers['Location']
    # A ranged GET proves current byte access without another 1.3 GB download.
    with urllib.request.urlopen(urllib.request.Request(location,headers={'Range':'bytes=0-3'}),timeout=30) as response:
        magic=response.read(4)
        require(response.status in (200,206) and magic==b'PK\x03\x04', 'Archive bytes unavailable')
        return dict(checkedUTC=datetime.now(timezone.utc).isoformat(),apiGET=302,downloadStatus=response.status,zipMagic=magic.hex(),signedURLStored=False)

def main():
    p=argparse.ArgumentParser();p.add_argument('--out',type=Path,required=True);p.add_argument('--verify-local',type=Path);p.add_argument('--load',action='store_true');p.add_argument('--guard-checkout',action='store_true');a=p.parse_args()
    # Check before creating untracked output; source/runtime stay immutable.
    overlay=check_overlay(Path.cwd()) if a.guard_checkout else None
    a.out=a.out.resolve();a.out.mkdir(parents=True,exist_ok=True)
    meta=metadata();(a.out/'artifact-provenance.json').write_text(json.dumps(dict(metadata=meta,overlay=overlay),indent=2)+'\n')
    try:
        access=probe_download()
    except Exception as ex:
        access=dict(status='BLOCKED_AUTH_OR_ACCESS',error=str(ex),checkedUTC=datetime.now(timezone.utc).isoformat())
        (a.out/'artifact-byte-access.json').write_text(json.dumps(access,indent=2)+'\n')
        if a.verify_local is None or a.load:raise
    else:
        (a.out/'artifact-byte-access.json').write_text(json.dumps(access,indent=2)+'\n')
    archive=a.verify_local
    downloaded=archive is None
    if downloaded:
        require(shutil.disk_usage(a.out).free>8*1024**3, 'At least 8 GiB free required before loading canonical images')
        archive=a.out/'canonical-images.zip'
        require(not archive.exists(), 'Do not overwrite prior download')
        with archive.open('xb') as target:
            q=subprocess.run(['gh','api','repos/'+REPO+'/actions/artifacts/'+str(ARTIFACT)+'/zip'],stdout=target,stderr=subprocess.PIPE)
        require(q.returncode==0,'Canonical artifact download failed: '+q.stderr.decode(errors='replace'))
    verified=verify_archive(archive,check_tar_configs=not a.load)
    (a.out/'bundle-verification.json').write_text(json.dumps(verified,indent=2)+'\n')
    if a.load:
        with zipfile.ZipFile(archive) as z:
            for name in ['inspect.json','SHA256SUMS']:(a.out/name).write_bytes(z.read(name))
            # Load the exact compressed Docker-save stream without layer extraction.
            with z.open('images.tar.gz') as f, gzip.GzipFile(fileobj=f) as stream:
                proc=subprocess.Popen(['docker','load'],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
                try:
                    shutil.copyfileobj(stream,proc.stdin,1024*1024)
                    proc.stdin.close();proc.stdin=None
                    stdout,stderr=proc.communicate(timeout=180)
                    require(proc.returncode==0,'docker load failed: '+stderr.decode(errors='replace'))
                finally:
                    if proc.poll() is None:proc.kill();proc.wait(timeout=20)
        loaded=json.loads(subprocess.check_output(['docker','image','inspect',*IMAGES.values()]))
        validate_inspect(loaded);(a.out/'loaded-inspect.json').write_text(json.dumps(loaded,indent=2)+'\n')
        freezes=[]
        for tag,image in IMAGES.items():
            raw=subprocess.check_output(['docker','run','--rm','--network','none','--entrypoint','python',image,'-m','pip','freeze'],timeout=60)
            lines=sorted(raw.decode().splitlines());freezes.append(lines);(a.out/('pip-'+tag.split(':')[1]+'.txt')).write_text('\n'.join(lines)+'\n')
        require(freezes[0]==freezes[1],'Accepted image dependency parity changed')
        if downloaded:archive.unlink() # Only the new downloaded transport copy, after verified load.
    print(json.dumps(verified))

if __name__=='__main__':main()
