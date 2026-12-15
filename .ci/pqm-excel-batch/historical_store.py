"""Two exact required blobs, no repository/history copy or Git mutation.

prepare writes a disposable bare store in evidence/historical.git. The workflow
mounts that same compact store read-only at /historical.git and /app/.git. run audits the unchanged historical
resolver in that actual container before launching the unchanged native Gate.
"""
from pathlib import Path
import argparse,hashlib,json,os,subprocess,sys,zlib
import portable
OID='af9601ac5d46ae19712fa03e7af1943e310f3746'
SHA='1c16a419aace9a55eb520aa85b24bb263c4783588e9dd5168ccc07d89ccc14c5'
INPUTS=[{'path':'sandbox-previous-admission.py','oid':OID,'sha256':SHA},
        {'path':'historical-documents-ui.css.txt','oid':'3f7db13fe042cd46fcb27c7f90b7bcee495842c9','sha256':'6c3e6f9e4e66b2f83295d1740b3c325b892f026cb011f43e1182ddda5ee5730d'}]
def blob(raw):return hashlib.sha1(b'blob '+str(len(raw)).encode()+b'\0'+raw).hexdigest()
def clean_git_env(store):
    env={k:v for k,v in os.environ.items() if not k.startswith('GIT_')}
    env.update(GIT_DIR=str(store.resolve()),GIT_CONFIG_NOSYSTEM='1',GIT_CONFIG_GLOBAL=os.devnull,GIT_OPTIONAL_LOCKS='0')
    return env
def prepare(store):
    checked=[]
    for x in INPUTS:
        raw=(portable.HERE/'inputs'/x['path']).read_bytes()
        if blob(raw)!=x['oid'] or portable.sha(raw)!=x['sha256']:raise ValueError('Exact historical input changed: '+x['path'])
        checked.append((x,raw))
    store.mkdir(parents=True,exist_ok=False);(store/'objects').mkdir();(store/'refs/heads').mkdir(parents=True)
    (store/'HEAD').write_bytes(b'ref: refs/heads/unused\n');(store/'config').write_bytes(b'[core]\nrepositoryformatversion = 0\nbare = true\n')
    for x,raw in checked:
        oid=x['oid'];(store/'objects'/oid[:2]).mkdir(exist_ok=True);(store/'objects'/oid[:2]/oid[2:]).write_bytes(zlib.compress(b'blob '+str(len(raw)).encode()+b'\0'+raw))
        observed=subprocess.check_output(['git','cat-file','blob',oid],env=clean_git_env(store))
        if observed!=raw:raise ValueError('Temporary historical object round trip differs')
    return {'blob':OID,'sha256':SHA,'blobs':INPUTS,'objects':len(INPUTS),'alternates':False}
def audit(root,store):
    if (store/'objects/info/alternates').exists():raise ValueError('Historical store must have no alternates')
    if sorted(p.relative_to(store/'objects').as_posix() for p in (store/'objects').rglob('*') if p.is_file())!=sorted(x['oid'][:2]+'/'+x['oid'][2:]for x in INPUTS):raise ValueError('Unexpected historical objects')
    for x in INPUTS:
        raw=subprocess.check_output(['git','cat-file','blob',x['oid']],cwd=root,env=clean_git_env(store))
        if blob(raw)!=x['oid'] or portable.sha(raw)!=x['sha256']:raise ValueError('Mounted historical blob differs')
    sys.path.insert(0,str(root));sys.dont_write_bytecode=True
    from validation import v329_historical_closure_v1 as closure
    closure.install(root)
    from validation.v32_historical_blobs import HistoricalBlobs
    checker=HistoricalBlobs();rows=[]
    # No Git fallback to any host checkout, no change of historical pins.
    previous=dict(os.environ);isolated=clean_git_env(store)
    try:
        os.environ.clear();os.environ.update(isolated)
        for name,oid in sorted(checker.pinned):
            data=checker.read(root,name,oid)
            if blob(data)!=oid:raise ValueError('Historical resolver returned wrong bytes: '+name)
            rows.append({'path':name,'oid':oid,'sha256':portable.sha(data)})
        # The accepted-document baseline has its own override index; audit every
        # fallback lookup without hydrating a new full historical repository.
        import zipfile
        from validation import document_release_history_v2 as history
        with zipfile.ZipFile(root/history.ARCHIVE) as z:baseline=json.loads(z.read('INDEX.json'))
        overrides=set(baseline['overrides'])
        for name in [history.ADDITIVE_ARCHIVE,history.V31_ADDITIVE_ARCHIVE]:
            with zipfile.ZipFile(root/name) as z:overrides.update(json.loads(z.read('INDEX.json'))['overrides'])
        for name,entry in sorted(baseline['files'].items()):
            if name not in overrides:
                data=checker.read(root,name,entry['oid'])
                if blob(data)!=entry['oid']:raise ValueError('Accepted baseline fallback differs: '+name)
                rows.append({'path':name,'oid':entry['oid'],'sha256':portable.sha(data),'contract':'accepted document baseline'})
    finally:os.environ.clear();os.environ.update(previous)
    return {'status':'PASS','blob':OID,'sha256':SHA,'blobs':INPUTS,'objects':len(INPUTS),'alternates':False,'GitFallbackIsolated':True,'lookups':rows,'lookupsVerified':len(rows)}

def child_boundary(root):
    """Use the real Gate sanitizer and reader in a separate child, not wrapper env."""
    import importlib.util
    spec=importlib.util.spec_from_file_location('unchanged_native_gate',root/'validation/docker_release_gate_v329.py')
    gate=importlib.util.module_from_spec(spec);spec.loader.exec_module(gate)
    env=gate.isolated_test_environment()
    if 'GIT_DIR'in env:raise ValueError('Probe must exercise discovery without GIT_DIR')
    code=r"""
import hashlib,json,os,subprocess,sys
from pathlib import Path
root=Path.cwd().resolve();sys.path.insert(0,str(root));sys.dont_write_bytecode=True
if 'GIT_DIR'in os.environ:raise ValueError('GIT_DIR survived sanitizer')
store=root/'.git'
if sys.platform!='linux':raise ValueError('Native mount proof requires Linux')
if not(os.statvfs(store).f_flag & os.ST_RDONLY):raise ValueError('Store is not mounted read-only')
if store.stat().st_uid!=os.geteuid():raise ValueError('Store owner differs from native reader UID')
gitdir=subprocess.check_output(['git','rev-parse','--absolute-git-dir'],cwd=root,text=True).strip()
if Path(gitdir).resolve()!=store.resolve():raise ValueError('Git discovery escaped mounted store')
from validation import v329_historical_closure_v1 as closure
closure.install(root)
from validation.v32_historical_blobs import HistoricalBlobs
checker=HistoricalBlobs();calls=[];original=subprocess.run
def observed(*args,**kwargs):
    result=original(*args,**kwargs)
    if args and args[0][:3]==['git','cat-file','blob']:
        calls.append({'argv':args[0],'cwd':str(kwargs.get('cwd')),'exitCode':result.returncode,
                      'sha256':hashlib.sha256(result.stdout).hexdigest()})
    return result
subprocess.run=observed
oid='af9601ac5d46ae19712fa03e7af1943e310f3746'
raw=checker.read(root,'admission_resolver.py',oid)
if hashlib.sha1(b'blob '+str(len(raw)).encode()+b'\0'+raw).hexdigest()!=oid:raise ValueError('Wrong reader bytes')
if not any(c['argv']==['git','cat-file','blob',oid]and c['exitCode']==0 and Path(c['cwd']).resolve()==root for c in calls):raise ValueError('Actual reader Git fallback not observed')
print(json.dumps({'status':'PASS','GIT_DIRPresent':False,'gitDirectory':gitdir,'readOnlyMount':True,
                  'actualReaderFallback':calls,'blob':oid,'sha256':hashlib.sha256(raw).hexdigest()}),flush=True)
"""
    child=subprocess.run([sys.executable,'-B','-c',code],cwd=root,env=env,capture_output=True,text=True)
    result={'exitCode':child.returncode,'stdout':child.stdout,'stderr':child.stderr,
            'sanitizerSHA256':portable.sha((root/'validation/docker_release_gate_v329.py').read_bytes()),
            'environmentKeys':sorted(env)}
    if child.returncode:raise RuntimeError('Historical child boundary failed: '+json.dumps(result))
    result['proof']=json.loads(child.stdout);return result

def mounted_inputs(root,store):
    if (store/'objects/info/alternates').exists():raise ValueError('Historical store must have no alternates')
    if sorted(p.relative_to(store/'objects').as_posix() for p in (store/'objects').rglob('*') if p.is_file())!=sorted(x['oid'][:2]+'/'+x['oid'][2:]for x in INPUTS):raise ValueError('Unexpected historical objects')
    for x in INPUTS:
        raw=subprocess.check_output(['git','cat-file','blob',x['oid']],cwd=root,env=clean_git_env(store))
        if blob(raw)!=x['oid'] or portable.sha(raw)!=x['sha256']:raise ValueError('Mounted historical blob differs')
    return {'status':'PASS','blobs':INPUTS,'objects':len(INPUTS),'alternates':False,
        'currentRunLookupMatrixExecuted':False,'inheritedLookupAudit':{'runID':49625513943,
        'artifactManifestSHA256':'ed5458f66d5b0b028713834e930b5af93345e6082a5c5862488c9dc321f871c9','uniquePathBlobPairs':1222}}

def main():
    p=argparse.ArgumentParser();p.add_argument('mode',choices=['prepare','run']);p.add_argument('--out',type=Path,required=True);p.add_argument('--root',type=Path);a=p.parse_args()
    if a.mode=='prepare':print(json.dumps(prepare(a.out/'historical.git'),sort_keys=True),flush=True);return 0
    root=a.root.resolve();store=Path(os.environ['GIT_DIR']).resolve();result={'status':'FAIL'}
    try:
        result=mounted_inputs(root,store)
        result['childBoundary']=child_boundary(root)
        import evidence
        result['provenance']=evidence.provenance('sandbox',portable.verify_product(root,'sandbox'),'container',root,command='native')
    except BaseException as exc:
        result.update(status='FAIL',error=repr(exc));raise
    finally:portable.dump(a.out/'historical-delivery.json',result)
    print('HISTORICAL_DELIVERY='+json.dumps(result,sort_keys=True),flush=True)
    return subprocess.run([sys.executable,'-B','validation/docker_release_gate_v329.py'],cwd=root).returncode
if __name__=='__main__':raise SystemExit(main())
