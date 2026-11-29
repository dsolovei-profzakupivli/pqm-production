"""Fail-closed V31/V31.1 test-only bridge. No runtime imports or Git dependency."""
import argparse
import base64
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import uuid
import zipfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import pins
from routing import (CONTRACT, ENTRYPOINTS, HISTORICAL_MESSAGES_MODULES, MODULES,
                     SUPERSEDED, V31_INFRASTRUCTURE_CONTRACT)

ROOT = HERE.parents[1]
ARCHIVE = 'validation/v31_1/baseline_v31.zip'
INVENTORY = 'validation/v31_1/bridge_manifest.json'
ADDENDUM_MANIFEST = 'validation/v31_1/addendum_manifest.json'
ADDENDUM_MANIFEST_SHA256 = '2024ab838a58fa87259f773b5acdb1cac14f96a3dacca0502af030105fb07e5c'
FOLLOWUP_MANIFEST = 'validation/v31_1/followup_manifest.json'
ACCEPTED_CANDIDATE = '9c71c52bb4e7698a80b85577dc4caad6d220e60e'
ACCEPTED_CANDIDATE_TREE = 'c0c6c866daa8eff5a6e1bbe2c50085011f8226d1'
FOLLOWUP_BASE = '36ea1776188740ded0d6bd37680386dca0ef580f'
FOLLOWUP_BASE_TREE = '25a1cc5f17c7b3b32ee1ee1d9d6cd48d153106ae'

def sha(raw):
    return hashlib.sha256(raw).hexdigest()

def relative(name):
    if not isinstance(name, str) or not name or '\\' in name or '\x00' in name:
        raise RuntimeError('Unsafe package path')
    p = PurePosixPath(name)
    if p.is_absolute() or any(x in ('', '.', '..') for x in name.split('/')) or ':' in name:
        raise RuntimeError('Unsafe package path: ' + name)
    return name

def validate_paths(source, target):
    source, target = Path(source).resolve(), Path(target).resolve()
    if source == target or source in target.parents or target in source.parents:
        raise ValueError('Source and temporary destination must be disjoint')
    return source, target

def safe_source(root, name):
    name = relative(name)
    p = Path(root)/name
    if Path(root).resolve() not in p.resolve().parents or p.is_symlink() or not p.is_file():
        raise RuntimeError('Missing or unsafe package dependency: ' + name)
    return p

def inventory(root):
    raw = safe_source(root, INVENTORY).read_bytes().replace(b'\r\n', b'\n')
    if sha(raw) != pins.INVENTORY_SHA256:
        raise RuntimeError('V31.1 inventory SHA mismatch')
    result = json.loads(raw)
    if result.get('contract') != CONTRACT:
        raise RuntimeError('Unknown package contract')
    for key in ('staging_files', 'bridge_files'):
        values = result[key]
        if not values or len(values) != len(set(values)):
            raise RuntimeError('Invalid package inventory')
        for name in values: relative(name)
    return result

def validate_current(root, contract=CONTRACT, *, required_paths=None,
                     allow_omitted_candidate_archives=False):
    if contract != CONTRACT:
        raise RuntimeError('Unknown current contract: ' + str(contract))
    raw = safe_source(root, 'validation/v31_1/contract.json').read_bytes().replace(b'\r\n', b'\n')
    if sha(raw) != pins.CONTRACT_SHA256:
        raise RuntimeError('V31.1 runtime contract SHA mismatch')
    result = json.loads(raw)
    if len(result['runtime_lf_sha256']) != 9:
        raise RuntimeError('Incomplete V31.1 runtime contract')
    for name, expected in result['runtime_lf_sha256'].items():
        if sha(safe_source(root, name).read_bytes().replace(b'\r\n', b'\n')) != expected:
            raise RuntimeError('Current V31.1 runtime SHA mismatch: ' + name)
    package = inventory(root)
    accepted=validate_addendum(
        root,allow_omitted_candidate_archives=allow_omitted_candidate_archives)
    followup=read_followup(root)
    for name, expected in package['test_lf_sha256'].items():
        expected=followup['current_lf_sha256'].get(name,expected)
        if sha(safe_source(root, name).read_bytes().replace(b'\r\n', b'\n')) != expected:
            raise RuntimeError('V31.1 test infrastructure SHA mismatch: ' + name)
    names=(package['staging_files'] + package['bridge_files'] + followup['staging_files']
           + followup['bridge_files']) if required_paths is None else required_paths
    for name in names:
        safe_source(root, name)
    return package

def validate_lf_file(root, name, expected):
    content=safe_source(root,name).read_bytes()
    if sha(content.replace(b'\r\n',b'\n'))!=expected:
        raise RuntimeError('V31.1 addendum file SHA mismatch: '+name)
    return content

def read_followup(root):
    raw=safe_source(root,FOLLOWUP_MANIFEST).read_bytes().replace(b'\r\n',b'\n')
    if sha(raw)!=pins.FOLLOWUP_MANIFEST_SHA256:
        raise RuntimeError('V31.1 follow-up contract SHA mismatch')
    try:manifest=json.loads(raw)
    except (UnicodeDecodeError,json.JSONDecodeError) as exc:raise RuntimeError('Invalid V31.1 follow-up contract') from exc
    required={'contract','base_commit','base_tree','allowed_paths','new_paths','base_lf_sha256','base_raw_sha256',
              'base_blob_lf_base64','current_lf_sha256',
              'staging_files','bridge_files'}
    if (set(manifest)!=required or manifest.get('contract')!='sandbox-v31.1-followup-test-only'
            or manifest.get('base_commit')!=FOLLOWUP_BASE or manifest.get('base_tree')!=FOLLOWUP_BASE_TREE):
        raise RuntimeError('V31.1 follow-up contract identity mismatch')
    allowed=manifest.get('allowed_paths')
    if not isinstance(allowed,list) or not allowed or allowed!=sorted(set(allowed)):
        raise RuntimeError('Invalid V31.1 follow-up path allowlist')
    for name in allowed:relative(name)
    new_paths=manifest.get('new_paths')
    if (not isinstance(new_paths,list) or new_paths!=sorted(set(new_paths))
            or not set(new_paths)<=set(allowed)):
        raise RuntimeError('Invalid V31.1 follow-up new-file allowlist')
    for name in new_paths:relative(name)
    manifest_path=FOLLOWUP_MANIFEST
    authenticated_by_inventory={'validation/v31_1/pins.py'}
    expected_current=set(allowed)-{manifest_path}-authenticated_by_inventory
    current=manifest.get('current_lf_sha256')
    base=manifest.get('base_lf_sha256')
    base_raw=manifest.get('base_raw_sha256')
    if not isinstance(current,dict) or set(current)!=expected_current:
        raise RuntimeError('V31.1 follow-up current-file inventory mismatch')
    if not isinstance(base,dict) or set(base)!=set(allowed)-{manifest_path}-authenticated_by_inventory-set(new_paths):
        raise RuntimeError('V31.1 follow-up base-file inventory mismatch')
    if (not isinstance(base_raw,dict) or not set(base_raw)<=set(base)
            or any(not re.fullmatch(r'[0-9a-f]{64}',value) for value in base_raw.values())):
        raise RuntimeError('V31.1 follow-up base raw-hash inventory mismatch')
    base_blobs=manifest.get('base_blob_lf_base64')
    if not isinstance(base_blobs,dict) or not set(base_blobs)<=set(base):
        raise RuntimeError('V31.1 follow-up base-blob inventory mismatch')
    for name,encoded in base_blobs.items():
        try:blob=base64.b64decode(encoded,validate=True)
        except (ValueError,TypeError) as exc:raise RuntimeError('Invalid V31.1 follow-up base blob: '+name) from exc
        if sha(blob.replace(b'\r\n',b'\n'))!=base[name]:
            raise RuntimeError('V31.1 follow-up base blob SHA mismatch: '+name)
    for key in ('staging_files','bridge_files'):
        paths=manifest.get(key)
        if not isinstance(paths,list) or paths!=sorted(set(paths)) or not set(paths)<=set(allowed):
            raise RuntimeError('Invalid V31.1 follow-up '+key+' inventory')
    for name,expected in current.items():validate_lf_file(root,name,expected)
    return manifest

def validate_followup(root, accepted):
    manifest=read_followup(root)
    base=manifest['base_lf_sha256']
    allowed=manifest['allowed_paths']
    new_paths=manifest['new_paths']
    for name,expected in base.items():
        if name in accepted.get('candidate_lf_sha256',{}) and expected!=accepted['candidate_lf_sha256'][name]:
            raise RuntimeError('V31.1 follow-up does not preserve accepted candidate pin: '+name)
    git_root=Path(root).resolve()
    if (git_root/'.git').is_dir() or (git_root/'.git').is_file():
        head=_git(git_root,'rev-parse','--verify','HEAD').strip()
        tree=_git(git_root,'rev-parse','--verify',FOLLOWUP_BASE+'^{tree}').strip()
        if tree!=FOLLOWUP_BASE_TREE:
            raise RuntimeError('V31.1 follow-up base tree is unavailable or mismatched')
        if subprocess.run(['git','-C',str(git_root),'merge-base','--is-ancestor',FOLLOWUP_BASE,head],
                          capture_output=True,check=False,env=_git_environment()).returncode:
            raise RuntimeError('V31.1 follow-up is not based on the accepted final candidate')
        for name,expected in base.items():
            result=subprocess.run(['git','-C',str(git_root),'show',FOLLOWUP_BASE+':'+name],
                capture_output=True,check=False,env=_git_environment())
            if result.returncode or sha(result.stdout.replace(b'\r\n',b'\n'))!=expected:
                raise RuntimeError('V31.1 follow-up base-file SHA mismatch: '+name)
        for name in new_paths:
            result=subprocess.run(['git','-C',str(git_root),'ls-tree','--name-only',FOLLOWUP_BASE,'--',name],
                capture_output=True,check=False,env=_git_environment())
            if result.returncode or result.stdout.strip():
                raise RuntimeError('V31.1 follow-up new path already existed at base: '+name)
    return manifest

def validate_history_snapshot(manifest):
    snapshot=manifest.get('history_snapshot')
    required={'format','commit','tree','file_count','delta_count','files','delta_zip_sha256','delta_zip_base64'}
    if not isinstance(snapshot,dict) or set(snapshot)!=required:
        raise RuntimeError('Invalid pinned Messages/NAZK snapshot schema')
    if (snapshot.get('format')!='git-blob-delta-v1'
            or snapshot.get('commit')!='86ea864399869e77a4b1f841098e01e04c5a5e74'
            or snapshot.get('tree')!='fe9e2000919923a6442f75da422a5217a17325c8'
            or snapshot.get('file_count')!=721):
        raise RuntimeError('Pinned Messages/NAZK snapshot identity mismatch')
    files=snapshot.get('files')
    if not isinstance(files,dict) or len(files)!=snapshot['file_count']:
        raise RuntimeError('Incomplete pinned Messages/NAZK snapshot index')
    deltas=[]
    for name,record in files.items():
        relative(name)
        if (not isinstance(record,dict) or set(record)!={'mode','git_blob','blob_sha256','sha256','archive_eol','delivery'}
                or record['mode'] not in {'100644','100755'}
                or not re.fullmatch(r'[0-9a-f]{40}',record['git_blob'])
                or not re.fullmatch(r'[0-9a-f]{64}',record['blob_sha256'])
                or not re.fullmatch(r'[0-9a-f]{64}',record['sha256'])
                or record['archive_eol'] not in {'blob','crlf'}
                or record['delivery'] not in {'candidate','delta'}):
            raise RuntimeError('Invalid pinned Messages/NAZK snapshot entry: '+name)
        if record['delivery']=='delta':deltas.append(name)
    if len(deltas)!=snapshot.get('delta_count'):
        raise RuntimeError('Pinned Messages/NAZK delta count mismatch')
    try:archive=base64.b64decode(snapshot['delta_zip_base64'],validate=True)
    except (ValueError,TypeError) as exc:raise RuntimeError('Invalid pinned Messages/NAZK delta encoding') from exc
    if sha(archive)!=snapshot.get('delta_zip_sha256'):
        raise RuntimeError('Pinned Messages/NAZK delta SHA mismatch')
    try:
        with zipfile.ZipFile(__import__('io').BytesIO(archive)) as z:
            infos=z.infolist();names=[item.filename for item in infos]
            if (len(names)!=len(set(names)) or set(names)!=set(deltas)
                    or sum(item.file_size for item in infos)>16*1024*1024):
                raise RuntimeError('Pinned Messages/NAZK delta membership mismatch')
            for item in infos:
                relative(item.filename)
                if (item.is_dir() or item.flag_bits&1
                        or stat.S_IFMT(item.external_attr>>16) not in (0,stat.S_IFREG)):
                    raise RuntimeError('Unsafe pinned Messages/NAZK delta member')
                raw=z.read(item)
                record=files[item.filename]
                blob=raw.replace(b'\r\n',b'\n') if record['archive_eol']=='crlf' else raw
                if (sha(raw)!=record['sha256'] or sha(blob)!=record['blob_sha256']
                        or hashlib.sha1(b'blob '+str(len(blob)).encode('ascii')+b'\0'+blob).hexdigest()!=record['git_blob']):
                    raise RuntimeError('Pinned Messages/NAZK delta blob mismatch: '+item.filename)
    except (OSError,zipfile.BadZipFile,KeyError) as exc:
        raise RuntimeError('Invalid pinned Messages/NAZK delta archive') from exc
    return snapshot

def _git_environment():
    environment=os.environ.copy()
    for key in tuple(environment):
        if key.startswith('GIT_'):
            environment.pop(key,None)
    return environment

def _git(root,*args):
    environment=_git_environment()
    result=subprocess.run(['git','-C',str(Path(root).resolve()),*args],capture_output=True,
        text=True,encoding='utf-8',errors='replace',check=False,env=environment)
    if result.returncode:
        raise RuntimeError('Required V31.1 addendum Git check failed: '+result.stderr.strip())
    return result.stdout

def validate_addendum(root, *, allow_omitted_candidate_archives=False):
    root=Path(root).resolve()
    raw=safe_source(root,ADDENDUM_MANIFEST).read_bytes().replace(b'\r\n',b'\n')
    if sha(raw)!=ADDENDUM_MANIFEST_SHA256:
        raise RuntimeError('V31.1 additive test contract SHA mismatch')
    try:manifest=json.loads(raw)
    except (UnicodeDecodeError,json.JSONDecodeError) as exc:raise RuntimeError('Invalid V31.1 additive contract') from exc
    required={'contract','base_commit','base_tree','history_commit','history_tree','history_test_count',
        'history_modules','candidate_test','allowed_paths','candidate_lf_sha256','protected_lf_sha256',
        'protected_raw_sha256','frozen_base_lf_sha256','prior_contract','protected_windows_raw_sha256',
        'history_snapshot'}
    if set(manifest)!=required or manifest.get('contract')!='sandbox-v31.1-additive-test-only':
        raise RuntimeError('Unexpected V31.1 additive contract schema')
    if (manifest.get('base_commit')!=ACCEPTED_CANDIDATE or manifest.get('base_tree')!=ACCEPTED_CANDIDATE_TREE
            or manifest.get('history_commit')!='86ea864399869e77a4b1f841098e01e04c5a5e74'
            or manifest.get('history_tree')!='fe9e2000919923a6442f75da422a5217a17325c8'):
        raise RuntimeError('V31.1 additive contract identity mismatch')
    if (manifest.get('history_test_count')!=21 or tuple(manifest.get('history_modules',()))!=HISTORICAL_MESSAGES_MODULES
            or manifest.get('candidate_test')!='validation.local_release_20260911.test_nazk_authority_request_integrity.NazkAuthorityRequestIntegrityTests.test_generation_route_uses_tasks_manage_and_direction_is_separate'):
        raise RuntimeError('V31.1 additive test routing contract mismatch')
    if manifest.get('prior_contract')!={
        'contract_sha256':'58e730cb4dbf1ef8bb0caa77f244d691b7345986817333fa1b76be722db21a16',
        'bridge_inventory_sha256':'2875a4040d23eefd62cb7fb7e58b94d271952bfcc0fab1789a11237c0e722e29',
        'snapshot_archive_sha256':'a8dd8b1f90606d53001992c10970dd4e08a701362317346505cfa9bd7b1343cb',
        'v31_edr_test_pin':'d1f00506169fc135e8ff1b4c42bfa04b64c6ed52ce8a008df35eea930c6cd03c'}:
        raise RuntimeError('Frozen V31.1 historical pins changed')
    allowed=manifest.get('allowed_paths')
    if not isinstance(allowed,list) or not allowed or allowed!=sorted(set(allowed)):
        raise RuntimeError('Invalid V31.1 additive path allowlist')
    for name in allowed:relative(name)
    followup=validate_followup(root,manifest)
    followup_paths=set(followup['allowed_paths'])
    for name,expected in manifest.get('candidate_lf_sha256',{}).items():
        if (allow_omitted_candidate_archives and name.lower().endswith('.zip')
                and not (root/name).is_file()):
            continue
        if name in followup_paths:
            if followup['base_lf_sha256'].get(name)!=expected:
                raise RuntimeError('V31.1 accepted candidate hash is not preserved by follow-up: '+name)
        else:
            validate_lf_file(root,name,expected)
    candidate_test='validation/local_release_20260911/test_nazk_authority_request_integrity.py'
    if candidate_test not in manifest.get('candidate_lf_sha256',{}):
        raise RuntimeError('Required current NAZK route test is not integrity-pinned')
    validate_history_snapshot(manifest)
    for name,record in manifest['history_snapshot']['files'].items():
        if record['delivery']=='candidate':
            if (allow_omitted_candidate_archives and name.lower().endswith('.zip')
                    and not (root/name).is_file()):
                continue
            safe_source(root,name)
    for name,expected in manifest.get('protected_lf_sha256',{}).items():
        if name in followup_paths:
            if followup['base_lf_sha256'].get(name)!=expected:
                raise RuntimeError('Follow-up does not preserve protected V31.1 file: '+name)
        else:
            validate_lf_file(root,name,expected)
    for name,expected in manifest.get('protected_raw_sha256',{}).items():
        if (allow_omitted_candidate_archives and name.lower().endswith('.zip')
                and not (root/name).is_file()):
            continue
        if name in followup_paths:
            if followup['base_raw_sha256'].get(name)!=expected:
                raise RuntimeError('Follow-up does not preserve protected raw file: '+name)
        elif sha(safe_source(root,name).read_bytes())!=expected:
            raise RuntimeError('V31.1 protected binary SHA mismatch: '+name)
    if os.name=='nt':
        for name,expected in manifest.get('protected_windows_raw_sha256',{}).items():
            if name in followup_paths:
                if followup['base_raw_sha256'].get(name)!=expected:
                    raise RuntimeError('Follow-up does not preserve protected Windows raw file: '+name)
            elif sha(safe_source(root,name).read_bytes())!=expected:
                raise RuntimeError('V31.1 protected Windows file SHA mismatch: '+name)
    git_root=Path(root).resolve()
    git_marker=git_root/'.git'
    if git_marker.is_dir() or git_marker.is_file():
        # Git ancestry and frozen base blobs belong to the authoritative source
        # checkout, not a reduced release staging tree that may resolve a
        # different enclosing repository.
        for name,expected in manifest.get('frozen_base_lf_sha256',{}).items():
            raw_blob=subprocess.run(['git','-C',str(git_root),'show',ACCEPTED_CANDIDATE+':'+name],
                capture_output=True,check=False,env=_git_environment())
            if raw_blob.returncode or sha(raw_blob.stdout.replace(b'\r\n',b'\n'))!=expected:
                raise RuntimeError('Frozen V31.1 accepted contract changed: '+name)
        head=_git(git_root,'rev-parse','--verify','HEAD').strip()
        head_tree=_git(git_root,'rev-parse','--verify',head+'^{tree}').strip()
        if head==ACCEPTED_CANDIDATE and head_tree!=ACCEPTED_CANDIDATE_TREE:
            raise RuntimeError('Accepted V31.1 base tree mismatch')
        if subprocess.run(['git','-C',str(git_root),'merge-base','--is-ancestor',ACCEPTED_CANDIDATE,head],
                          capture_output=True,check=False,env=_git_environment()).returncode:
            raise RuntimeError('V31.1 additive candidate is not based on the accepted commit')
        changed={x for x in _git(git_root,'diff','--name-only','-z',ACCEPTED_CANDIDATE,'--').split('\x00') if x}
        untracked={x for x in _git(git_root,'ls-files','--others','--exclude-standard','-z').split('\x00') if x}
        untracked={x for x in untracked if not x.startswith('evidence/')}
        actual=changed|untracked
        expected=set(allowed)|followup_paths
        if actual!=expected:
            raise RuntimeError('V31.1 additive changed-file scope mismatch: '+repr(sorted(actual^expected)))
    return manifest

def validate_snapshot(root):
    archive = safe_source(root, ARCHIVE)
    if sha(archive.read_bytes()) != pins.ARCHIVE_SHA256:
        raise RuntimeError('V31 snapshot archive SHA mismatch')
    with zipfile.ZipFile(archive) as z:
        infos = z.infolist()
        names = [i.filename for i in infos]
        if len(names) != len(set(names)) or len(names) > 5000:
            raise RuntimeError('Duplicate or excessive snapshot members')
        if sum(i.file_size for i in infos) > 512*1024*1024:
            raise RuntimeError('Excessive snapshot expansion')
        for i in infos:
            relative(i.filename)
            if i.is_dir() or i.flag_bits & 1 or stat.S_IFMT(i.external_attr >> 16) not in (0, stat.S_IFREG):
                raise RuntimeError('Unsafe snapshot member')
        index = json.loads(z.read('V31_SNAPSHOT_INDEX.json'))
        if (index.get('commit') != pins.BASELINE or index.get('tree') != pins.BASELINE_TREE
                or z.comment.decode() != pins.BASELINE):
            raise RuntimeError('Wrong V31 snapshot identity')
        external=set(index.get('external',[]))
        if not external.issubset(index['files']):raise RuntimeError('Unknown external snapshot member')
        if set(names) != {'V31_SNAPSHOT_INDEX.json', *(set(index['files'])-external)}:
            raise RuntimeError('Wrong V31 snapshot membership')
        for name, expected in index['files'].items():
            relative(name)
            content=safe_source(root,name).read_bytes() if name in external else z.read(name)
            if sha(content) != expected:
                raise RuntimeError('V31 snapshot member SHA mismatch: ' + name)
    return index

def temporary_base(root):
    """Use an explicitly supplied isolated local temp root when configured."""
    configured=os.environ.get('PQM_V311_TEMP_ROOT')
    base=Path(configured).expanduser().resolve() if configured else Path(tempfile.gettempdir()).resolve()
    root=Path(root).resolve()
    if not base.is_dir():raise RuntimeError('V31.1 temporary root must already exist')
    if base==root or root in base.parents or base in root.parents:
        raise RuntimeError('V31.1 temporary root must be outside and disjoint from the source tree')
    return base

@contextmanager
def isolated_temporary(root, prefix='pqm-v311-test-'):
    """Create a unique temp child, then validate the realized path before use.

    The temp base may be an ancestor of a staged source tree (for example,
    /tmp while the checkout is under /tmp/runner/runtime). The created child
    must still be disjoint; a base inside the source tree is rejected before
    any directory is created.
    """
    root=Path(root).resolve()
    configured=os.environ.get('PQM_V311_TEMP_ROOT')
    base=Path(configured).expanduser().resolve() if configured else Path(tempfile.gettempdir()).resolve()
    if not base.is_dir():raise RuntimeError('V31.1 temporary root must already exist')
    if base==root or root in base.parents:
        raise RuntimeError('V31.1 temporary root must not be inside the source tree')
    with tempfile.TemporaryDirectory(prefix=prefix,dir=base) as folder:
        validate_paths(root,folder)
        yield Path(folder)

def preflight(root, entrypoint='local', contract=CONTRACT):
    root = Path(root).resolve()
    if entrypoint not in ENTRYPOINTS:
        raise RuntimeError('Unknown Gate entrypoint')
    validate_snapshot(root)
    package = validate_current(root, contract)
    temp = temporary_base(root)
    if shutil.disk_usage(temp).free < 1024**3:
        raise RuntimeError('Insufficient temporary disk space (minimum 1 GiB)')
    return package

@contextmanager
def temporary(root, prefix='pqm-v311-bridge-'):
    base = temporary_base(root)
    with tempfile.TemporaryDirectory(prefix=prefix, dir=base) as folder:
        validate_paths(root, folder)
        yield Path(folder)

def copy_files(root, target, names):
    root, target = validate_paths(root, target)
    for name in sorted(set(names)):
        source = safe_source(root, name)
        dest = target/relative(name)
        if target not in dest.resolve().parents:
            raise RuntimeError('Unsafe staging destination')
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, dest)

def references(root, target):
    with zipfile.ZipFile(safe_source(root, ARCHIVE)) as z:
        for name in ('server.py', 'edr_sync_v2.py', 'operational_tasks.py', 'sandbox_edr_review.py', 'nazk_workflow.py'):
            file = Path(target)/'validation/v31_1'/('reference_server.txt' if name=='server.py' else 'reference_'+name+'.txt')
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_bytes(z.read(name))

def extract_snapshot(root,target):
    validate_paths(root,target)
    index=validate_snapshot(root)
    with zipfile.ZipFile(safe_source(root,ARCHIVE)) as z:
        for name in index['files']:
            dest=Path(target)/relative(name)
            if Path(target).resolve() not in dest.resolve().parents:raise RuntimeError('Unsafe snapshot destination')
            dest.parent.mkdir(parents=True,exist_ok=True)
            dest.write_bytes(safe_source(root,name).read_bytes() if name in index.get('external',[]) else z.read(name))

@contextmanager
def historical_source(root):
    """Pinned data for old source contracts; loaded functional modules stay current."""
    requested=Path(root).resolve()
    # run_local_release executes delivered tests from a deliberately reduced
    # staging tree. That tree may carry this bridge but omit additive trust
    # anchors; use the already-preflighted checkout only for the immutable
    # historical source material, never as a replacement for candidate tests.
    if (not (requested/ADDENDUM_MANIFEST).is_file()
            or not (requested/ARCHIVE).is_file()):
        trusted=Path(os.environ.get('PQM_RELEASE_SOURCE_ROOT') or ROOT).resolve()
        if (requested!=trusted and (requested/'validation/v31_1/bridge.py').is_file()
                and (trusted/ADDENDUM_MANIFEST).is_file() and (trusted/ARCHIVE).is_file()):
            root=trusted
    preflight(root)
    with temporary(root) as folder:
        target=folder/'v31';target.mkdir();extract_snapshot(root,target)
        yield target

def stage(root, target, *, baseline=False, mandatory=False):
    root, target = validate_paths(root, target)
    package = preflight(root)
    followup=read_followup(root)
    if baseline:
        extract_snapshot(root,target)
        # New test harness only; no historical file or assertion is overwritten.
        copy_files(root, target, package['bridge_files'])
        copy_files(root,target,followup['bridge_files'])
        copy_files(root, target, ('edr_monitoring_projection.py','edr_sync_comparison.py','edr_sync_identity.py'))
    else:
        names=(package['staging_files'] + package['bridge_files']
               + followup['staging_files'] + followup['bridge_files'] + followup['new_paths'])
        if mandatory:
            # Keep the exact authenticated V31.1 file inventory available to
            # its current-candidate checks. Historical archive payloads are
            # validated in the source preflight and are not copied into the
            # Mandatory run's disposable tree.
            names=[name for name in names if not name.lower().endswith('.zip')]
        copy_files(root, target, names)
    references(root, target)
    if not baseline:
        # Verify the actual delivered tree after copying, not only its source.
        validate_current(target,required_paths=names if mandatory else None,
            allow_omitted_candidate_archives=mandatory)
    return len(package['staging_files'] + package['bridge_files'])

def child_environment(root, folder, evidence, baseline=False):
    allowed = ('PATH','SystemRoot','WINDIR','COMSPEC','TEMP','TMP','TMPDIR','LOCALAPPDATA','HOME',
               'NODE_PATH','PQM_NODE','PQM_CHROMIUM','PQM_CHROMIUM_EXECUTABLE','PLAYWRIGHT_BROWSERS_PATH',
               'PQM_V311_TRUSTED_SOURCE_ROOT')
    env = {k:os.environ[k] for k in allowed if k in os.environ}
    # Historical fixtures and manifests are UTF-8 on every platform. Keep
    # delegated Python interpreters deterministic on Windows locales such as
    # cp1251, matching the UTF-8 behavior of Linux CI.
    env['PYTHONUTF8']='1'
    env['PQM_RELEASE_SOURCE_ROOT']=str(Path(root).resolve())
    trusted_source=os.environ.get('PQM_V311_TRUSTED_SOURCE_ROOT') or str(Path(root).resolve())
    env['PQM_V311_TRUSTED_SOURCE_ROOT']=str(Path(trusted_source).resolve())
    for key,value in os.environ.items():
        if (key.startswith('PQM_INTEGRATED_V') and key.endswith(('_SNAPSHOT_ARCHIVE','_SNAPSHOT_ARCHIVE_SHA256'))
                or key in {'PQM_UPDATE_APPEND_V2_V26_FULL_ARCHIVE','PQM_UPDATE_APPEND_V2_V26_FULL_ARCHIVE_SHA256'}
                or key.startswith('PQM_') and key.endswith('_EVIDENCE')):
            env[key]=value
    env.update(PYTHONDONTWRITEBYTECODE='1',PYTHONUNBUFFERED='1',
        PQM_V311_SOURCE_ROOT=str(root),PQM_V311_TEMP=str(folder),
        PQM_V311_EVIDENCE=str(evidence),PQM_V311_BASELINE='1' if baseline else '0')
    if os.environ.get('PQM_V311_TEMP_ROOT'):
        env['PQM_V311_TEMP_ROOT']=str(Path(os.environ['PQM_V311_TEMP_ROOT']).resolve())
    return env

def monitored_command(script):
    # Preserve the existing Release runner's thread-error contract in children.
    bootstrap = """import sys,runpy
from pathlib import Path
from validation.run_local_release import UnhandledThreadExceptionMonitor
monitor=UnhandledThreadExceptionMonitor();monitor.install();code=0
sys.argv=sys.argv[1:];sys.path.insert(0,str(Path(sys.argv[0]).resolve().parent))
try:
    try:runpy.run_path(sys.argv[0],run_name='__main__')
    except SystemExit as exc:
        code=exc.code if isinstance(exc.code,int) else 0 if exc.code is None else 1
finally:
    if not monitor.report():code=1
    monitor.restore()
raise SystemExit(code)
"""
    return [sys.executable,'-B','-X','utf8','-c',bootstrap,str(script)]

def run_script(root, script, *, baseline=False, evidence=None, extra=None, arguments=(), mandatory=False):
    evidence = Path(evidence or Path(root)/'evidence').resolve();evidence.mkdir(parents=True,exist_ok=True)
    with temporary(root) as folder:
        target = folder/'runtime';target.mkdir();stage(root,target,baseline=baseline,mandatory=mandatory)
        env = child_environment(root,folder,evidence,baseline)
        if extra:env.update(extra)
        command=monitored_command(script)+list(arguments)
        result=subprocess.run(command,cwd=target,env=env,check=False)
        if result.returncode:raise RuntimeError('V31.1 test phase failed: '+script)

def historical(root, evidence=None):
    validate_snapshot(root)
    with temporary(root) as folder:
        target=folder/'baseline';target.mkdir();stage(root,target,baseline=True)
        result=subprocess.run([sys.executable,'-B','-m','unittest','-v',
            'test_google_writer_integrated_candidate_integrity_v31',V31_INFRASTRUCTURE_CONTRACT],cwd=target,
            env=child_environment(root,folder,evidence or folder),check=False)
        if result.returncode:raise RuntimeError('Pinned V31 integrity failed')

def phase(root, name, entrypoint='local', evidence=None):
    preflight(root,entrypoint)
    if evidence is None:
        evidence=Path(root)/'evidence'/('V31_1_'+name+'_'+uuid.uuid4().hex)
    if name=='check':return
    if name=='pin':return historical(root,evidence)
    if name=='python':
        for part in ('pin','superseded','unit','history','routing'):phase(root,part,entrypoint,evidence)
        return
    if name=='mandatory':
        # Current-candidate coverage only. Historical baselines and delegated
        # release-history runners are kept in the separate Historical Audit.
        run_script(root,'validation/v31_1/test_current.py',evidence=evidence,mandatory=True)
        run_script(root,'validation/v31_1/history_run.py',evidence=evidence,mandatory=True)
        run_script(root,'validation/v31_1/test_addendum.py',evidence=evidence,mandatory=True,
            extra={'PQM_V311_TEST_SCOPE':'mandatory'})
        return run_script(root,'validation/v31_1/test_bridge.py',evidence=evidence,
            extra={'PQM_V311_TEST_SCOPE':'mandatory'})
    if name=='superseded':
        return run_script(root,'validation/v31_1/history_run.py',baseline=True,evidence=evidence,
            extra={'PQM_V311_SUPERSEDED_ONLY':'1'})
    scripts={'unit':'test_current.py','history':'history_run.py','candidate':'history_run.py','browser':'browser.py',
             'routing':'test_bridge.py','profile':'profile_run.py','measure':'measure.py'}
    if name not in scripts:raise RuntimeError('Unknown V31.1 phase: '+str(name))
    if name=='history':
        run_script(root,'validation/v31_1/'+scripts[name],evidence=evidence)
        run_script(root,'validation/run_messages_integrated_v1_history_addendum.py',
            evidence=evidence,arguments=('--history-only',))
        run_script(root,'validation/v31_1/test_addendum.py',evidence=evidence)
        return
    if name=='candidate':
        run_script(root,'validation/v31_1/'+scripts[name],evidence=evidence)
        run_script(root,'validation/v31_1/test_addendum.py',evidence=evidence)
        return
    return run_script(root,'validation/v31_1/'+scripts[name],evidence=evidence)

def legacy_entry(root, script, arguments):
    """Stage direct historical entrypoints before their unchanged copy helpers run."""
    root=Path(root).resolve();preflight(root)
    if script not in {'validation/document_release_history_v2.py','validation/csv_ui_gate_history.py'}:
        raise RuntimeError('Unknown legacy delegate')
    if not arguments:raise RuntimeError('No legacy test selection')
    token=os.environ.get('PQM_V311_INNER_LEGACY')
    if token is not None:
        expected=str(root)+'|'+script+'|'+pins.INVENTORY_SHA256
        if token!=expected or root.name!='runtime' or not root.parent.name.startswith('pqm-v311-bridge-'):
            raise RuntimeError('Invalid legacy staging ownership')
        staging_parent=Path(os.environ.get('PQM_V311_TEMP') or '').resolve()
        if not staging_parent.is_dir() or staging_parent not in root.parents:
            raise RuntimeError('Legacy delegate is outside owned temporary root')
        os.environ.pop('PQM_V311_INNER_LEGACY')
        return None
    with temporary(root) as folder:
        target=folder/'runtime';target.mkdir();stage(root,target)
        evidence=Path(os.environ.get('PQM_V311_EVIDENCE') or root/'evidence').resolve()
        env=child_environment(target,folder,evidence)
        # The child source tree is folder/runtime. Keep its bridge temp root in
        # a unique, owned subdirectory beside that tree. Deriving it from
        # folder.parent.parent can turn system temp (/tmp) into /tmp-delegate-temp.
        with tempfile.TemporaryDirectory(prefix='pqm-v311-delegate-',dir=folder) as delegate_temp:
            env['PQM_V311_TEMP_ROOT']=str(Path(delegate_temp).resolve())
            env.update(PQM_ENV='test_web',PQM_SANDBOX='0',PQM_AUTH_ENABLED='0',PQM_USERS_JSON='',
                PQM_DATA_DIR=str(folder/'data'),PQM_DB_PATH=str(folder/'data/pqm_sandbox.sqlite3'),
                PQM_TEST_NETWORK_ISOLATION='1',PQM_RELEASE_SCHEMA_ONLY='1',
                PQM_DISABLE_BACKGROUND_JOBS='1',PQM_ENABLE_GOOGLE='0',PQM_ENABLE_SCHEDULER='0',
                PQM_ENABLE_NAZK_SCHEDULER='0',PQM_ENABLE_PROZORRO_SCHEDULER='0',PQM_ENABLE_VIOLATION_SCHEDULER='0')
            env['PYTHONPATH']=str(target/'validation/test_runtime')
            env['PQM_V311_INNER_LEGACY']=str(target)+'|'+script+'|'+pins.INVENTORY_SHA256
            result=subprocess.run([sys.executable,'-B',str(target/script),*arguments],cwd=target,env=env,check=False)
            if result.returncode:raise RuntimeError('Historical delegate test failed: '+script)
        return 0

def route_suite(suite, source, entrypoint='local', *, required=False, phase_name='python'):
    import unittest
    leaves=[]
    def visit(group):
        for item in group:
            if isinstance(item,unittest.TestSuite):visit(item)
            else:leaves.append(item)
    visit(suite)
    source=Path(source).resolve()
    manifest=validate_addendum(source)
    target_id=manifest['candidate_test']
    target_module=target_id.rsplit('.',2)[0]
    matching=[test for test in leaves if test.id()==target_id]
    routed_modules={*MODULES,*HISTORICAL_MESSAGES_MODULES,'test_google_writer_integrated_candidate_integrity_v31'}
    version_routed=any(
        test.__class__.__module__.rsplit('.',1)[-1] in routed_modules
        or test.id().endswith(V31_INFRASTRUCTURE_CONTRACT)
        for test in leaves
    )
    if required and not version_routed:
        raise RuntimeError('Missing version-routed tests in full Release suite')
    if len(matching)>1:
        raise RuntimeError('Duplicated current NAZK route test')
    if matching:
        module=sys.modules.get(target_module)
        module_file=getattr(module,'__file__',None) if module else None
        if not module_file:
            raise RuntimeError('Mandatory current NAZK route test module is not loaded')
        actual=Path(module_file).resolve()
        if source not in actual.parents:
            raise RuntimeError('Mandatory current NAZK route test was loaded outside delivered staging')
        relative_name=actual.relative_to(source).as_posix()
        expected=manifest['candidate_lf_sha256'].get(relative_name)
        if not expected:
            raise RuntimeError('Mandatory current NAZK route test lacks a staged content pin')
        validate_lf_file(source,relative_name,expected)
    result=[];replaced=False
    for test in leaves:
        module=test.__class__.__module__.rsplit('.',1)[-1]
        if module in routed_modules or test.id().endswith(V31_INFRASTRUCTURE_CONTRACT):
            if not replaced:
                result.append(unittest.FunctionTestCase(lambda:phase(source,phase_name,entrypoint),
                    description='V31.1 current candidate and exact version routing'))
                replaced=True
        else:result.append(test)
    if required and not replaced:raise RuntimeError('Missing version-routed tests in full Release suite')
    return unittest.TestSuite(result)

def main(argv=None):
    parser=argparse.ArgumentParser()
    parser.add_argument('--entrypoint',choices=ENTRYPOINTS,required=True)
    parser.add_argument('--phase',choices=('check','pin','superseded','unit','candidate','history','browser','routing','mandatory','python'),required=True)
    parser.add_argument('--root',type=Path,default=ROOT)
    parser.add_argument('--contract',default=CONTRACT)
    parser.add_argument('--evidence',type=Path)
    args=parser.parse_args(argv)
    preflight(args.root,args.entrypoint,args.contract)
    phase(args.root,args.phase,args.entrypoint,args.evidence)
    print('V31.1 BRIDGE PASS:',args.entrypoint,args.phase,flush=True)
    return 0

if __name__=='__main__':raise SystemExit(main())
