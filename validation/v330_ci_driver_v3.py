"""Host Linux Docker collector. NOT invoked locally; no Docker installation."""
from pathlib import Path
import argparse,hashlib,json,os,subprocess,sys,time,uuid
from validation.v330_gate_artifacts_v3 import atomic_json,verify

def verify_probe(folder):
    folder=Path(folder);data=json.loads((folder/'PROBE-MANIFEST.json').read_bytes())
    assert data['uid']==10001 and data['fixtureOnly']is True
    assert {x['path']for x in data['files']}=={'outcomes.json','resources.json','probe.log','screenshot.png'},'PROBE_ARTIFACTS_MISSING'
    assert json.loads((folder/'READY.json').read_bytes())['ready']is True
    for row in data['files']:
        path=folder/row['path'];assert path.is_file()and path.stat().st_size==row['bytes']and hashlib.sha256(path.read_bytes()).hexdigest()==row['sha256'],'PROBE_ARTIFACT_BYTES_MISMATCH'
    return {'retainedFiles':len(data['files']),'uid':10001}

def run_container(image,evidence,closure,memory,cpus,scenario=None):
    evidence=Path(evidence).resolve();evidence.mkdir(parents=True,exist_ok=False)
    if os.getuid()==0:os.chown(evidence,10001,10001)
    # CI prepares UID10001 writable mount roots; do not chmod world-writable.
    assert evidence.stat().st_uid==10001,'PREPARE_EVIDENCE_DIRECTORY_FOR_UID10001'
    name='pqm-v330-v3-'+uuid.uuid4().hex[:16];commands=[];state={'status':'FAIL','container':name,'scenario':scenario or 'gate'}
    def call(args,check=True):
        proc=subprocess.run(['docker',*args],capture_output=True,text=True)
        commands.append({'args':['docker',*args],'exitCode':proc.returncode,'stdout':proc.stdout,'stderr':proc.stderr})
        atomic_json(evidence/'host-commands.json',commands)
        if check and proc.returncode:raise RuntimeError('Docker host command failed: '+str(args))
        return proc
    command=['create','--name',name,'--network','none','--read-only','--user','10001:10001',
      '--memory',memory,'--cpus',cpus,'--shm-size','1g','--tmpfs','/tmp:rw,nosuid,nodev,size=8g',
      '--mount','type=bind,src='+str(evidence)+',dst=/evidence',
      '--mount','type=bind,src='+str(Path(closure).resolve())+',dst=/gate-inputs/closure,readonly',
      '-e','PQM_V330_CLOSURE=/gate-inputs/closure']
    if scenario:command+=['--entrypoint','python']
    command+=[image]
    if scenario:command+=['-B','-m','validation.v330_ci_artifact_probe_v3','--output','/evidence/probe','--scenario',scenario]
    else:command+=['--strict-linux','--scope','all','--output','/evidence/gate']
    atomic_json(evidence/'EXTERNAL-RESULT.json',state)
    created=False
    try:
        call(command);created=True;call(['start',name])
        if scenario=='kill':
            end=time.monotonic()+60
            while not (evidence/'probe/READY.json').is_file():
                if time.monotonic()>end:raise TimeoutError('Probe did not persist readiness')
                time.sleep(.1)
            verify_probe(evidence/'probe');call(['kill','--signal','KILL',name])
        waited=call(['wait',name]);state['waitExitCode']=int(waited.stdout.strip())
    except BaseException as error:state['hostError']=repr(error)
    finally:
        if created:
            inspected=call(['inspect',name],check=False)
            if inspected.returncode==0:
                parsed=json.loads(inspected.stdout);atomic_json(evidence/'container-inspect.json',parsed)
                info=parsed[0]['State'];state.update(containerExitCode=info['ExitCode'],OOMKilled=info['OOMKilled'],running=info['Running'])
            logs=call(['logs','--timestamps',name],check=False)
            with (evidence/'container.log').open('w',encoding='utf-8')as handle:handle.write(logs.stdout+logs.stderr);handle.flush();os.fsync(handle.fileno())
        try:
            assert 'hostError'not in state and state.get('running')is False,'HOST_OR_CONTAINER_FAILURE'
            expected=0 if not scenario or scenario=='success'else 7 if scenario=='fail'else 137
            assert state.get('waitExitCode')==state.get('containerExitCode')==expected,'EXIT_STATUS_MISMATCH'
            assert state.get('OOMKilled')is (scenario=='oom'),'OOM_STATUS_MISMATCH'
            proof=verify_probe(evidence/'probe')if scenario else verify(evidence/'gate')
            state.update(status='PASS',evidenceProof=proof)
        except Exception as error:state['evidenceError']=repr(error)
        atomic_json(evidence/'EXTERNAL-RESULT.json',state)
    # Never auto-remove: inspect/exit/OOM and artifact verification precede any
    # separately controlled cleanup. Container identity is persisted above.
    return state

def collect_existing(base):
    import re
    results=[]
    for receipt in Path(base).rglob('EXTERNAL-RESULT.json'):
        folder=receipt.parent;state=json.loads(receipt.read_bytes());name=state['container']
        assert re.fullmatch(r'pqm-v330-v3-[0-9a-f]{16}',name),'UNOWNED_CONTAINER_NAME'
        inspected=subprocess.run(['docker','inspect',name],capture_output=True,text=True)
        row={'container':name,'status':'FAIL','inspectExit':inspected.returncode}
        if inspected.returncode==0:
            value=json.loads(inspected.stdout);atomic_json(folder/'container-inspect-always.json',value)
            row.update(containerExitCode=value[0]['State']['ExitCode'],OOMKilled=value[0]['State']['OOMKilled'],running=value[0]['State']['Running'])
            logs=subprocess.run(['docker','logs','--timestamps',name],capture_output=True,text=True)
            (folder/'container-always.log').write_text(logs.stdout+logs.stderr,encoding='utf-8')
            try:
                assert row['running']is False and state.get('status')=='PASS','INCOMPLETE_EXTERNAL_EXECUTION'
                verify_probe(folder/'probe')if state['scenario']!='gate'else verify(folder/'gate')
                row['status']='PASS'
            except Exception as error:row['error']=repr(error)
        results.append(row)
    report={'status':'PASS'if results and all(x['status']=='PASS'for x in results)else 'FAIL','results':results}
    atomic_json(Path(base)/'ALWAYS-COLLECTION.json',report);return report

def validate_selfcheck(base,image):
    base=Path(base);proof=json.loads((base/'RETENTION-SELF-CHECK.json').read_bytes())
    assert proof['status']=='PASS'and proof['image']==image,'RETENTION_IMAGE_OR_STATUS_MISMATCH'
    assert len(proof['results'])==4 and {row['scenario']for row in proof['results']}=={'success','fail','kill','oom'},'RETENTION_SCENARIOS_MISSING'
    for row in proof['results']:
        scenario=row['scenario'];folder=base/('selfcheck-'+scenario)
        assert row['status']=='PASS','RETENTION_SCENARIO_NOT_PASS'
        verify_probe(folder/'probe')
        inspected=json.loads((folder/'container-inspect.json').read_bytes())[0]
        state=inspected['State'];expected=0 if scenario=='success'else 7 if scenario=='fail'else 137
        assert state['Running']is False and state['ExitCode']==expected and state['OOMKilled']is (scenario=='oom'),'RETENTION_ACTUAL_CONTAINER_STATE_MISMATCH'
        assert inspected['Config']['User']=='10001:10001'and inspected['Config']['Image']==image,'RETENTION_UID_OR_IMAGE_MISMATCH'
        mounts=[m for m in inspected['Mounts']if m['Type']=='bind']
        assert {m['Destination']for m in mounts}=={'/evidence','/gate-inputs/closure'},'UNAPPROVED_CONTAINER_MOUNT'
        evidence=next(m for m in mounts if m['Destination']=='/evidence')
        assert evidence['RW']is True and Path(evidence['Source']).resolve()==folder.resolve(),'PERSISTENT_EVIDENCE_MOUNT_MISMATCH'
        assert next(m for m in mounts if m['Destination']=='/gate-inputs/closure')['RW']is False,'CLOSURE_NOT_READONLY'
        assert inspected['HostConfig']['ReadonlyRootfs']is True and inspected['HostConfig']['NetworkMode']=='none','CONTAINER_ISOLATION_MISMATCH'
    return proof

def main():
    p=argparse.ArgumentParser();p.add_argument('--mode',choices=['selfcheck','gate','collect'],required=True);p.add_argument('--image',required=True)
    p.add_argument('--evidence',required=True);p.add_argument('--closure',required=True);p.add_argument('--memory',required=True);p.add_argument('--cpus',required=True);a=p.parse_args()
    assert sys.platform.startswith('linux')and '@sha256:'in a.image,'LINUX_IMMUTABLE_IMAGE_REQUIRED'
    base=Path(a.evidence).resolve();assert base.is_dir()and base.stat().st_uid==10001,'OWNED_UID10001_EVIDENCE_ROOT_REQUIRED'
    if a.mode=='collect':report=collect_existing(base)
    elif a.mode=='selfcheck':
        results=[run_container(a.image,base/('selfcheck-'+s),a.closure,'64m','1',s)for s in ('success','fail','kill','oom')]
        report={'status':'PASS'if all(x['status']=='PASS'for x in results)else 'FAIL','kind':'Docker evidence-retention selfcheck, not product resource test','image':a.image,'results':results}
        atomic_json(base/'RETENTION-SELF-CHECK.json',report)
    else:
        validate_selfcheck(base,a.image)
        report=run_container(a.image,base/'full-gate',a.closure,a.memory,a.cpus)
    print(json.dumps(report));return 0 if report['status']=='PASS'else 1
if __name__=='__main__':raise SystemExit(main())
