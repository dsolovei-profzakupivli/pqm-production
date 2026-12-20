"""Positive continuation proof, separate from scenario acceptance outcomes."""
import json,os,time
from ci_integrity import check,digest
from ci_current import load,context,ledger,window

def permitted(common,previous):
    return all(x=='PASS'for x in common)and all(x is True for x in previous)

def ready(root,phase,s):
    common=[load(root/('evidence/host/PHASE-'+p+'.json'))['status']for p in s['COMMON']]
    previous=[]
    for name in s['SCENARIOS'][:s['SCENARIOS'].index(phase)]:
        r=load(root/('evidence/host/SCENARIO-SAFETY-'+name+'.json'))
        check(r['phase']==name and r['run']==s['origin']()and r['image']==s['CFG']['reuse']['image'],'CURRENT_CONTINUATION_BINDING');previous.append(r['safeToContinue'])
    check(permitted(common,previous),'SHARED_GUARD_OR_PREVIOUS_SAFETY_BLOCKS_SCENARIO')

def proof(root,phase,s):
    H=s['H'];V=s['isolated_view'](root);image=s['current_image'](root);folder=root/'evidence/addressed'/phase;host=root/'evidence/host'
    check(not(folder/'QUIESCE-FAIL.json').exists()and not(folder/'TIMEOUT.json').exists(),'UNSAFE_CLEANUP_OR_TIMEOUT')
    primary=load(folder/'EXTERNAL-ADDRESSED.json');check(primary['phase']==phase and primary['image']==image['image'],'CURRENT_SCENARIO_IMAGE')
    H.stop_owned(root,folder,image['image'])
    info=json.loads(H.call(['docker','inspect',primary['containerId']],root,'safety-'+phase+'-stopped-inspect',timeout=60))[0]
    check(info['Id']==primary['containerId']and info['Name'].lstrip('/')==primary['container']and info['Image']==image['configDigest'],'CURRENT_QUIESCENT_SCENARIO')
    check(info['State']['Running']is False and info['State'].get('Pid',0)==0 and info['State']['OOMKilled']is False,'NO_UNSAFE_RUNNING_PROCESSES_OR_OOM')
    for snap in('inspect-always.json','inspect-always-after-logs.json'):
        p=folder/snap
        if p.is_file():
            row=load(p)[0];check(row['Id']==info['Id']and row['Image']==info['Image'],'CURRENT_CAPTURED_RUNTIME');V.container_contract(row,folder,image['image'])
    V.container_contract(info,folder,image['image'])
    h=info['HostConfig'];check(h['Privileged']is False and not h.get('CapAdd')and h.get('PidMode','')not in('host',)and h.get('IpcMode','')not in('host',),'NO_PRIVILEGED_HOST_NAMESPACE')
    check(info['Config']['Entrypoint']==['python']and info['Config']['Cmd']==V.phase_command(phase),'UNCHANGED_SCENARIO_COMMAND')
    ledger(folder,info['Id'],image['image'],primary['container']);window(info,load(host/('PHASE-'+phase+'.json')))
    # No acceptance requirement is waived: these checks only decide whether a
    # subsequent isolated scenario is safe. Normal nonzero exit stays FAIL.
    if phase=='browser':
        from three_browser_home import roles
        d=load(folder/'HOME-RUNTIME.json')
        check(d['context']=={'run':s['origin'](),'ciTree':os.environ['EXPECTED_CI_TREE'],'phase':'browser','image':image['image'],'container':primary['container']},'HOME_SAFETY_CONTEXT')
        check(d['uid']==d['gid']==10001 and d['changedKeys']==['HOME']and d['cleanupErrors']==[]and d.get('defaultHomeModified')is False,'HOME_SAFETY_ENV_CLEANUP')
        for row in(d['root'],d['home']):check(row['uid']==row['gid']==10001 and row['mode']=='0o700'and row['directory']and not row['symlink']and not row['readonlyFilesystem'],'HOME_SAFETY_OWNED_TMPFS')
        check(d['scriptSHA256']==s['CFG']['browserHomeSHA256']and d['environment']['HOME']==d['home']['path'],'HOME_SAFETY_EXACT_LAUNCHER')
        observations=[json.loads(l)for l in(folder/'HOME-PROCESSES.jsonl').read_text().splitlines()]
        import datetime
        stamp=lambda v:datetime.datetime.fromisoformat(v.replace('Z','+00:00')).timestamp()
        check(all(stamp(info['State']['StartedAt'])<=v['observedAt']<=stamp(info['State']['FinishedAt'])for v in observations),'HOME_SAFETY_OBSERVATION_WINDOW')
        roles([r['process']for r in observations],d['home']['path'],wrapper_pid=d['wrapperPID'],environment=d['environment'])
    baseline=load(host/'SOURCE-THREE-BEFORE.json');check(s['new_source'](root)==baseline,'HOST_SOURCE_UNCHANGED_FOR_CONTINUATION')
    name='safety-'+phase;record={'phase':name,'status':'FAIL','startedAt':time.time()}
    try:
        V.addressed(root,name)
        runtime=load(root/('evidence/addressed/'+name+'/source-proof.json'))
        check(runtime['status']=='PASS'and runtime['sourceIdentity']==baseline,'FRESH_RUNTIME_SOURCE_FOR_CONTINUATION')
        record['status']='PASS'
    except BaseException as e:record['error']=H.redacted(type(e).__name__+': '+str(e));raise
    finally:record['finishedAt']=time.time();s['SAVE'](host/('PHASE-'+name+'.json'),record)
    return {'safeToContinue':True,'stoppedContainer':info['Id'],'scenarioActualExit':info['State']['ExitCode'],'sourceIdentity':baseline,'freshSourcePhase':name,'isolation':'exact UID10001/rootRO/sourceRO/networknone/mounts/cgroup','primaryAcceptanceUnchanged':True}

def run(root,phase,s):
    host=root/'evidence/host';record={'phase':phase,'status':'FAIL','startedAt':time.time()};primary=None;safety={'phase':phase,'run':s['origin'](),'image':s['CFG']['reuse']['image'],'safeToContinue':False}
    try:
        ready(root,phase,s);s['runtime'](root,phase);record['status']='PASS'
    except BaseException as e:primary=e;record['error']=s['H'].redacted(type(e).__name__+': '+str(e))
    finally:record['finishedAt']=time.time();s['SAVE'](host/('PHASE-'+phase+'.json'),record)
    try:safety.update(proof(root,phase,s))
    except BaseException as e:safety['error']=s['H'].redacted(type(e).__name__+': '+str(e))
    finally:
        safety.update(primaryStatus=record['status'],primaryError=record.get('error'),finishedAt=time.time());s['SAVE'](host/('SCENARIO-SAFETY-'+phase+'.json'),safety)
        with open(os.environ['GITHUB_OUTPUT'],'a',encoding='utf-8')as f:f.write('safe_to_continue='+('true'if safety['safeToContinue']is True else'false')+'\n')
    if primary is not None:raise primary
    check(safety['safeToContinue']is True,'UNSAFE_SCENARIO_BLOCKS_CONTINUATION')
