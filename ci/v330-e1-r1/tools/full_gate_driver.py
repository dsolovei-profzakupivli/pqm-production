"""CI-E1-R1 only: current Docker state, run identity and mandatory host logs.

No Docker is executed by the local tests. Accepted v3 artifact verification,
selfcheck validation and CLI flow are retained unchanged below.
"""
from pathlib import Path
import argparse,hashlib,json,os,re,shutil,subprocess,sys,time,uuid
from validation.v330_gate_artifacts_v3 import atomic_json,verify

def expected(scenario):
    assert scenario in ('gate','success','fail','kill','oom'),'UNKNOWN_SCENARIO'
    return (0 if scenario in ('gate','success')else 7 if scenario=='fail'else 137),scenario=='oom'

def identity(info):
    value={'id':info['Id'],'name':info['Name'].lstrip('/'),'created':info['Created'],
           'startedAt':info['State']['StartedAt'],'finishedAt':info['State']['FinishedAt']}
    assert re.fullmatch(r'[0-9a-f]{64}',value['id']),'INVALID_CONTAINER_ID'
    assert all(isinstance(v,str)and v and not v.startswith('0001-')for v in value.values()),'INCOMPLETE_RUN_IDENTITY'
    return value

def inspect_current(call,folder,stem,target):
    diagnostic={'status':'FAIL','target':target}
    try:
        proc=call(['inspect',target],check=False)
        diagnostic.update(exitCode=proc.returncode,stdout=proc.stdout,stderr=proc.stderr)
        assert proc.returncode==0,'DOCKER_INSPECT_FAILED'
        parsed=json.loads(proc.stdout);assert isinstance(parsed,list)and len(parsed)==1,'INVALID_INSPECT_REPLY'
        atomic_json(folder/(stem+'.json'),parsed)
        diagnostic['status']='PASS';return parsed[0]
    except Exception as error:diagnostic['error']=repr(error);return None
    finally:atomic_json(folder/(stem+'-retrieval.json'),diagnostic)

def collect_logs(call,folder,stem,target):
    receipt={'status':'FAIL','target':target,'logFile':None}
    try:
        proc=call(['logs','--timestamps',target],check=False)
        receipt.update(exitCode=proc.returncode,stdout=proc.stdout,stderr=proc.stderr)
        assert proc.returncode==0,'DOCKER_LOGS_FAILED'
        # On success both CLI streams belong to the container. On error neither
        # is promoted to a successful log: diagnostics stay in the JSON receipt.
        path=folder/(stem+'.log')
        with path.open('w',encoding='utf-8')as handle:
            handle.write(proc.stdout+proc.stderr);handle.flush();os.fsync(handle.fileno())
        receipt.update(status='PASS',logFile=path.name,bytes=path.stat().st_size,
                       sha256=hashlib.sha256(path.read_bytes()).hexdigest())
    except Exception as error:receipt['error']=repr(error)
    atomic_json(folder/(stem+'-retrieval.json'),receipt)
    return receipt

def assess(folder,receipt,before,after,logs,*,prior):
    row={'status':'FAIL','executionStatus':'UNKNOWN','collectionStatus':'FAIL',
         'retentionStatus':'NOT_APPLICABLE'if receipt.get('scenario')=='gate'else 'FAIL',
         'logs':logs,'previousStatus':receipt.get('status')}
    latest=after if after is not None else before
    if latest is not None:
        state=latest.get('State',{})
        row.update(containerExitCode=state.get('ExitCode'),OOMKilled=state.get('OOMKilled'),running=state.get('Running'))
    try:
        assert after is not None,'CURRENT_INSPECT_MISSING'
        code,oom=expected(receipt['scenario']);state=after['State']
        assert state.get('Running')is False,'CONTAINER_STILL_RUNNING'
        assert type(state.get('ExitCode'))is int and state['ExitCode']==code,'EXIT_STATUS_MISMATCH'
        assert type(state.get('OOMKilled'))is bool and state['OOMKilled']is oom,'OOM_STATUS_MISMATCH'
        assert type(receipt.get('waitExitCode'))is int and receipt['waitExitCode']==code,'WAIT_RECEIPT_MISMATCH'
        if prior:
            assert receipt.get('containerExitCode')==code and receipt.get('OOMKilled')is oom,'PRIOR_EXECUTION_RECEIPT_MISMATCH'
        current=identity(after)
        assert current['name']==receipt['container'],'CONTAINER_NAME_MISMATCH'
        assert re.fullmatch(r'[0-9a-f]{64}',receipt.get('containerId',''))and current['id']==receipt['containerId'],'CONTAINER_ID_MISMATCH'
        assert after['Config']['Image']==receipt['image'],'CONTAINER_IMAGE_MISMATCH'
        if prior:assert current==receipt.get('containerIdentity'),'RUN_IDENTITY_CHANGED'
        assert before is not None and current==identity(before)and before['State']['ExitCode']==code and before['State']['OOMKilled']is oom,'INSPECT_CHANGED_DURING_COLLECTION'
        row.update(executionStatus='PASS',containerIdentity=current,
                   containerOutcome='success'if code==0 else 'expected-'+receipt['scenario'])
    except Exception as error:row.update(executionStatus='FAIL',executionError=repr(error))
    try:
        assert before is not None and after is not None,'REQUIRED_CURRENT_INSPECT_MISSING'
        assert logs.get('status')=='PASS'and logs.get('exitCode')==0,'MANDATORY_DOCKER_LOGS_UNAVAILABLE'
        assert row['executionStatus']=='PASS','CURRENT_EXECUTION_NOT_CONFIRMED'
        log=folder/logs['logFile'];assert log.is_file()and log.stat().st_size==logs['bytes']and hashlib.sha256(log.read_bytes()).hexdigest()==logs['sha256'],'CURRENT_LOG_EVIDENCE_MISSING'
        proof=verify(folder/'gate')if receipt['scenario']=='gate'else verify_probe(folder/'probe')
        row.update(collectionStatus='PASS',evidenceProof=proof,status='PASS')
        if receipt['scenario']!='gate':row['retentionStatus']='PASS'
    except Exception as error:row['evidenceError']=repr(error)
    return row

def run_container(image,evidence,closure,memory,cpus,scenario=None,home_launcher=None):
    evidence=Path(evidence).resolve();evidence.mkdir(parents=True,exist_ok=False)
    if os.getuid()==0:os.chown(evidence,10001,10001)
    assert evidence.stat().st_uid==10001,'PREPARE_EVIDENCE_DIRECTORY_FOR_UID10001'
    name='pqm-v330-v3-'+uuid.uuid4().hex[:16];commands=[]
    state={'status':'FAIL','container':name,'scenario':scenario or 'gate','image':image}
    def call(args,check=True):
        command=['docker',*args]
        try:
            proc=subprocess.run(command,capture_output=True,text=True)
            commands.append({'args':command,'exitCode':proc.returncode,'stdout':proc.stdout,'stderr':proc.stderr})
        except Exception as error:
            commands.append({'args':command,'error':repr(error)});atomic_json(evidence/'host-commands.json',commands);raise
        atomic_json(evidence/'host-commands.json',commands)
        if check and proc.returncode:raise RuntimeError('Docker host command failed: '+str(args))
        return proc
    command=['create','--name',name,'--network','none','--read-only','--user','10001:10001',
      '--memory',memory,'--cpus',cpus,'--shm-size','1g','--tmpfs','/tmp:rw,nosuid,nodev,size=8g',
      '--mount','type=bind,src='+str(evidence)+',dst=/evidence',
      '--mount','type=bind,src='+str(Path(closure).resolve())+',dst=/gate-inputs/closure,readonly',
      '-e','PQM_V330_CLOSURE=/gate-inputs/closure']
    if home_launcher:
        assert scenario is None,'HOME_GATE_ONLY'
        launcher=Path(home_launcher).resolve();target=evidence/'full_gate_home.py'
        shutil.copyfile(launcher,target);os.chown(target,0,0);target.chmod(0o444)
        context=json.loads((evidence.parents[1]/'host/FULL-HOME-CONTEXT.json').read_bytes())
        context['container']=name;atomic_json(evidence/'HOME-CONTEXT.json',context)
        command+=['--entrypoint','python']
    if scenario:command+=['--entrypoint','python']
    command+=[image]
    if scenario:command+=['-B','-m','validation.v330_ci_artifact_probe_v3','--output','/evidence/probe','--scenario',scenario]
    elif home_launcher:command+=['-B','/evidence/full_gate_home.py','validation/docker_release_gate_v330_v4.py','--strict-linux','--scope','all','--output','/evidence/gate']
    else:command+=['--strict-linux','--scope','all','--output','/evidence/gate']
    atomic_json(evidence/'EXTERNAL-RESULT.json',state);created=False
    before=after=None;logs={'status':'FAIL','logFile':None,'error':'Container not created'}
    try:
        made=call(command);created=True;state['containerId']=made.stdout.strip()
        # Immutable ID is the target after create; the name is retained as an
        # independent ownership check in inspect.
        target=state['containerId'];call(['start',target])
        if scenario=='kill':
            end=time.monotonic()+60
            while not (evidence/'probe/READY.json').is_file():
                if time.monotonic()>end:raise TimeoutError('Probe did not persist readiness')
                time.sleep(.1)
            verify_probe(evidence/'probe');call(['kill','--signal','KILL',target])
        waited=call(['wait',target]);state['waitExitCode']=int(waited.stdout.strip())
    except BaseException as error:state['hostError']=repr(error)
    finally:
        if created:
            target=state['containerId']
            before=inspect_current(call,evidence,'container-inspect',target)
            logs=collect_logs(call,evidence,'container',target)
            after=inspect_current(call,evidence,'container-inspect-after-logs',target)
        evaluated=assess(evidence,state,before,after,logs,prior=False)
        state.update(evaluated)
        if 'hostError'in state:state.update(status='FAIL',collectionStatus='FAIL',retentionStatus='NOT_APPLICABLE'if scenario is None else 'FAIL')
        atomic_json(evidence/'EXTERNAL-RESULT.json',state)
    return state

def collect_existing(base):
    results=[]
    for receipt in Path(base).rglob('EXTERNAL-RESULT.json'):
        folder=receipt.parent;commands=[];row={'status':'FAIL','receipt':str(receipt)}
        def call(args,check=True):
            command=['docker',*args]
            try:
                proc=subprocess.run(command,capture_output=True,text=True)
                commands.append({'args':command,'exitCode':proc.returncode,'stdout':proc.stdout,'stderr':proc.stderr})
            except Exception as error:
                commands.append({'args':command,'error':repr(error)});atomic_json(folder/'host-commands-always.json',commands);raise
            atomic_json(folder/'host-commands-always.json',commands)
            if check and proc.returncode:raise RuntimeError('Docker host command failed')
            return proc
        try:
            state=json.loads(receipt.read_bytes());name=state['container'];row['container']=name
            assert re.fullmatch(r'pqm-v330-v3-[0-9a-f]{16}',name),'UNOWNED_CONTAINER_NAME'
            # Legacy/incomplete receipts can be inspected for diagnostics, but
            # cannot pass without the immutable identity of this concrete run.
            target=state.get('containerId')or name
            before=inspect_current(call,folder,'container-inspect-always',target)
            logs=collect_logs(call,folder,'container-always',target)
            after=inspect_current(call,folder,'container-inspect-always-after-logs',target)
            row.update(assess(folder,state,before,after,logs,prior=True))
        except Exception as error:row.update(status='FAIL',error=repr(error))
        results.append(row)
    report={'status':'PASS'if results and all(x['status']=='PASS'for x in results)else 'FAIL','results':results}
    atomic_json(Path(base)/'ALWAYS-COLLECTION.json',report)
    return report

# Unchanged accepted v3 routines.
def verify_probe(folder):
    folder=Path(folder);data=json.loads((folder/'PROBE-MANIFEST.json').read_bytes())
    assert data['uid']==10001 and data['fixtureOnly']is True
    assert {x['path']for x in data['files']}=={'outcomes.json','resources.json','probe.log','screenshot.png'},'PROBE_ARTIFACTS_MISSING'
    assert json.loads((folder/'READY.json').read_bytes())['ready']is True
    for row in data['files']:
        path=folder/row['path'];assert path.is_file()and path.stat().st_size==row['bytes']and hashlib.sha256(path.read_bytes()).hexdigest()==row['sha256'],'PROBE_ARTIFACT_BYTES_MISMATCH'
    return {'retainedFiles':len(data['files']),'uid':10001}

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
    p.add_argument('--evidence',required=True);p.add_argument('--closure',required=True);p.add_argument('--memory',required=True);p.add_argument('--cpus',required=True);p.add_argument('--home-launcher',required=True);a=p.parse_args()
    assert sys.platform.startswith('linux')and '@sha256:'in a.image,'LINUX_IMMUTABLE_IMAGE_REQUIRED'
    base=Path(a.evidence).resolve();assert base.is_dir()and base.stat().st_uid==10001,'OWNED_UID10001_EVIDENCE_ROOT_REQUIRED'
    if a.mode=='collect':report=collect_existing(base)
    elif a.mode=='selfcheck':
        results=[run_container(a.image,base/('selfcheck-'+s),a.closure,'64m','1',s)for s in ('success','fail','kill','oom')]
        report={'status':'PASS'if all(x['status']=='PASS'for x in results)else 'FAIL','kind':'Docker evidence-retention selfcheck, not product resource test','image':a.image,'results':results}
        atomic_json(base/'RETENTION-SELF-CHECK.json',report)
    else:
        validate_selfcheck(base,a.image)
        report=run_container(a.image,base/'full-gate',a.closure,a.memory,a.cpus,home_launcher=a.home_launcher)
    print(json.dumps(report));return 0 if report['status']=='PASS'else 1

if __name__=='__main__':raise SystemExit(main())
