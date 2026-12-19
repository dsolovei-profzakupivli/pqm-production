"""Durable, incremental evidence and fail-closed artifact completeness."""
from pathlib import Path
import hashlib,json,os
def atomic_json(path,data):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True);temp=path.with_name(path.name+'.writing')
    with temp.open('w',encoding='utf-8',newline='\n')as handle:
        json.dump(data,handle,ensure_ascii=False,indent=2);handle.flush();os.fsync(handle.fileno())
    os.replace(temp,path)
    if os.name!='nt':
        fd=os.open(path.parent,os.O_RDONLY)
        try:os.fsync(fd)
        finally:os.close(fd)
def inventory(folder):
    folder=Path(folder);rows=[]
    for path in sorted(folder.rglob('*')):
        if not path.is_file()or path.name in ('ARTIFACTS.json',)or path.name.endswith('.writing'):continue
        assert not path.is_symlink(),'SYMLINK_EVIDENCE'
        rows.append({'path':path.relative_to(folder).as_posix(),'bytes':path.stat().st_size,'sha256':hashlib.sha256(path.read_bytes()).hexdigest()})
    return rows
def persist(folder,report):
    atomic_json(Path(folder)/'GATE-RESULT.json',report)
    atomic_json(Path(folder)/'ARTIFACTS.json',{'schema':3,'complete':report.get('status')=='PASS','files':inventory(folder)})
def verify(folder):
    from validation.v330_gate_accounting_v3 import load,check
    folder=Path(folder).resolve();plan=load(folder/'PLAN.json');report=load(folder/'GATE-RESULT.json')
    assert report.get('status')=='PASS'and report.get('sourceUnchanged')is True,'GATE_NOT_COMPLETE_PASS'
    required=plan.get('jobs',[]);actual=report.get('jobs',[])
    assert required and len(actual)==len(required),'MISSING_REQUIRED_JOBS'
    assert [x['name']for x in actual]==[x['name']for x in required],'JOB_INVENTORY_MISMATCH'
    for expected,row in zip(required,actual):
        assert row['status']=='PASS'and row['kind']==expected['kind']and row.get('expected')==expected.get('expected'),'JOB_RECEIPT_MISMATCH'
        relative=expected['relativeResult'];path=(folder/relative).resolve();assert path.is_relative_to(folder)and path.is_file(),'MISSING_REQUIRED_RESULT'
        assert (folder/(row['name']+'.log')).is_file(),'MISSING_REQUIRED_LOG'
        job={**expected,'result':str(path)}
        check(job,load(path),row['exitCode'],plan.get('strictLinux',False))
    manifest=load(folder/'ARTIFACTS.json');assert manifest.get('complete')is True,'ARTIFACT_MANIFEST_INCOMPLETE'
    rows=manifest['files'];assert rows and {x['path']for x in rows}=={x['path']for x in inventory(folder)},'ARTIFACT_INVENTORY_MISMATCH'
    for row in rows:
        path=(folder/row['path']).resolve();assert path.is_relative_to(folder)and path.is_file(),'UNSAFE_ARTIFACT_PATH'
        assert path.stat().st_size==row['bytes']and hashlib.sha256(path.read_bytes()).hexdigest()==row['sha256'],'ARTIFACT_BYTES_MISMATCH'
    return {'status':'PASS','jobs':len(required),'files':len(rows)}
