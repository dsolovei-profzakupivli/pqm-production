"""Exact f0cd900 inputs for prior contracts; current experience acceptance is separate."""
import hashlib
from io import BytesIO
import json
import os
from pathlib import Path
import subprocess
import tarfile
import tempfile
import zipfile
from validation.sandbox_integrity_routes import digest
ARCHIVE='validation/fixtures/sandbox_experience_f0cd900_v1.zip'
ARCHIVE_SHA256='f7390bef730d22ebfb3960c4403906b152fd87c68e71d4d0f6c8b19caf1a6190'
INDEX_SHA256='e706a7bfde1acb40ca6bf168945cc714362562511cce5f6ec05979e291139636'
_CACHE={}
_TEMPS=[]
POLICY_COMMIT='a32289955643c4060588659e82ca5946945483d4'
_POLICY_CACHE={}

def _git_files(source, commit, names):
    source=Path(source).resolve()
    if not ((source/'.git').is_dir() or (source/'.git').is_file()):return {}
    env={k:v for k,v in os.environ.items() if not k.startswith('GIT_')}
    result=subprocess.Popen(['git','-C',str(source),'archive','--format=tar',commit],
        stdout=subprocess.PIPE,stderr=subprocess.PIPE,env=env)
    wanted=set(names);found={}
    try:
        with tarfile.open(fileobj=result.stdout,mode='r|') as bundle:
            for member in bundle:
                name=member.name.replace('\\','/')
                if name in wanted and member.isfile():
                    stream=bundle.extractfile(member)
                    if stream is not None:found[name]=stream.read()
        error=result.stderr.read();code=result.wait()
    finally:
        result.stdout.close();result.stderr.close()
    if code:raise RuntimeError('Unable to read pinned experience Git snapshot: '+error.decode('utf-8','replace'))
    return found

def _policy_files(source):
    source=Path(source).resolve()
    if source not in _POLICY_CACHE:
        manifest=json.loads((source/'validation/sandbox_experience_policy_v1.json').read_text(encoding='utf-8'))
        names=set(manifest['current_files'])|set(manifest['unchanged_files'])
        _POLICY_CACHE[source]=_git_files(source,POLICY_COMMIT,names)
    return _POLICY_CACHE[source]

def policy_file(source,name,expected):
    blobs=_policy_files(source)
    raw=blobs[name] if name in blobs else (Path(source)/name).read_bytes()
    if digest(raw,name)!=expected:raise AssertionError('Pinned experience policy input changed: '+name)
    return raw

def previous_root(source):
    source=Path(source).resolve()
    if source in _CACHE:
        root,index=_CACHE[source]
        for name,expected in index['files'].items():
            if digest((root/name).read_bytes(),name)!=expected:raise AssertionError('Previous candidate view changed: '+name)
        return root,index
    raw=(source/ARCHIVE).read_bytes()
    if hashlib.sha256(raw).hexdigest()!=ARCHIVE_SHA256:raise AssertionError('Previous candidate archive changed')
    with zipfile.ZipFile(BytesIO(raw)) as bundle:
        encoded=bundle.read('INDEX.json')
        if hashlib.sha256(encoded).hexdigest()!=INDEX_SHA256:raise AssertionError('Previous candidate index changed')
        index=json.loads(encoded)
        if set(bundle.namelist())!={'INDEX.json',*('files/'+n for n in index['overrides'])}:raise AssertionError('Unexpected previous candidate member')
        temp=tempfile.TemporaryDirectory(prefix='pqm-experience-f0cd900-');_TEMPS.append(temp);root=Path(temp.name)
        mismatches={name for name,expected in index['files'].items()
                    if name not in index['overrides']
                    and digest((source/name).read_bytes(),name)!=expected}
        historical=_git_files(source,index['parent'],mismatches)
        for name,expected in index['files'].items():
            target=root/name;target.resolve().relative_to(root.resolve());target.parent.mkdir(parents=True,exist_ok=True)
            raw=bundle.read('files/'+name) if name in index['overrides'] else (source/name).read_bytes()
            if name in historical:raw=historical[name]
            if digest(raw,name)!=expected:raise AssertionError('Previous candidate input drifted: '+name)
            target.write_bytes(raw)
    _CACHE[source]=(root,index);return root,index
