"""Five owner-approved target cases, immutable reuse, primary evidence and final delivery."""
from pathlib import Path
import argparse,contextlib,datetime,hashlib,io,json,os,re,shutil,subprocess,sys,time,traceback
import resource50000_reuse as R
from ci_current import context,load,run_identity,sealed
from ci_integrity import check,digest
import ci_full as F
H=R.H;HERE=H.HERE;CFG=H.CONFIG['targetResources'];HOST='evidence/host'
PHASES=['prepare','verify-reuse','imports','resource-0','resource-1','resource-2','resource-3','browser','collect']
FILES=['target_resource_host.py','target_resource_transport.py','target_resource_home.py']
def save(p,d):H.save(p,d)
def hpath(root,n):return root/HOST/n
def identity():return {'run':run_identity(),'ciTree':os.environ['EXPECTED_CI_TREE'],'image':CFG['image']}
def alias():
    p=Path('/evidence');check(not os.path.lexists(p),'HOST_EVIDENCE_ALIAS_MUST_BE_ABSENT');return {'path':'/evidence','exists':False,'symlink':False,'observedAt':time.time()}
def imported(root):
    h=vars(R.isolated_view(root));F._verified_final_imports(root,h)
    return {'status':'PASS','run':run_identity(),'cwd':os.getcwd(),'argv':sys.argv,'python':sys.version,'uid':os.getuid()if hasattr(os,'getuid')else None,'sourceInitiallyOnPath':str(root/'source')in INITIAL_PATH,'modules':{n:{'file':m.__file__,'sha256':digest(m.__file__)}for n,m in sys.modules.items()if n in('validation.v330_ci_driver_v4','validation.v330_gate_artifacts_v3')}}
INITIAL_PATH=list(sys.path)
def require(root,names):
    for n in names:
        d=load(hpath(root,'PHASE-'+n+'.json'));check(d['phase']==n and d['status']=='PASS'and d['identity']==identity(),'CURRENT_TARGET_PHASE:'+n)
def scripts():return {n:digest(HERE/'tools'/n)for n in FILES}
def prepare(root):
    context(root,'prepare');check(os.environ['OPERATION']=='target-resource-1cpu2g','TARGET_OPERATION_ONLY')
    dest=hpath(root,'original-run-root');dest.mkdir();shutil.copyfile(root/'OWNER.json',dest/'OWNER.json')
    H.prepare(root);R.overlay(root)
    save(hpath(root,'TARGET-PLAN.json'),{'identity':identity(),'config':CFG,'scripts':scripts(),'counts':R.zero_counts(),'source':R.new_source(root),'aliasBefore':alias()})
def imports(root):
    require(root,['prepare','verify-reuse']);R.current_image(root);proof=imported(root)
    check(sys.platform.startswith('linux')and sys.version_info[:2]==(3,12),'ACTUAL_LINUX_PYTHON312')
    for cmd in ('docker','findmnt','nsenter','ss'):check(shutil.which(cmd)is not None,'TARGET_TOOL:'+cmd)
    check(Path('/sys/fs/cgroup/cgroup.controllers').is_file(),'ACTUAL_CGROUP2_REQUIRED')
    save(hpath(root,'IMPORT-CONTEXT.json'),proof)
def dc(folder,*args,timeout=60,allow=False):
    rows=load(folder/'host-commands.json')if(folder/'host-commands.json').exists()else[]
    start=time.time();p=subprocess.run(['docker',*map(str,args)],stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=timeout)
    d={'args':['docker',*map(str,args)],'exitCode':p.returncode,'stdout':p.stdout.decode(errors='replace'),'stderr':H.redacted(p.stderr.decode(errors='replace')),'startedAt':start,'finishedAt':time.time()};rows.append(d);save(folder/'host-commands.json',rows)
    if not allow:check(p.returncode==0,'DOCKER_COMMAND:'+str(args[:2]))
    return d
def inspect(folder,id,name):
    d=dc(folder,'inspect',id);rows=json.loads(d['stdout']);check(len(rows)==1 and rows[0]['Id']==id,'OWNED_SINGLE_CONTAINER');save(folder/name,rows);return rows[0]
def root_case(root,case,role):return root/'evidence/target'/case['id']/role
def owned(info,ctx):check(info['Id']==ctx['containerId']and info['Name'].lstrip('/')==ctx['containerName']and info['Config']['Image']==CFG['image'],'NO_FOREIGN_CONTAINER_OPERATION')
def create(root,case,role,network='none'):
    folder=root_case(root,case,role);folder.mkdir(parents=True);folder.chmod(0o750);os.chown(folder,10001,10001)
    token=hashlib.sha256(json.dumps([identity(),case['id'],role],sort_keys=True).encode()).hexdigest()[:16];name='pqm-v330-target-'+token
    ctx={**identity(),'case':case,'role':role,'containerName':name}
    for n in ('target_resource_transport.py','target_resource_home.py'):
        p=folder/n;shutil.copyfile(HERE/'tools'/n,p);p.chmod(0o444);os.chown(p,0,0)
    cpu,mem,shm=(1,2*1024**3,64*1024**2)if role=='backend'else(2,4*1024**3,1024**3)
    closure=HERE/'package/closure';args=['create','--name',name,'--read-only','--no-healthcheck','--network',network,'--user','10001:10001','--memory',str(mem),'--memory-swap',str(mem),'--cpus',str(cpu),'--shm-size',str(shm),'--mount','type=bind,source='+str(folder)+',target=/evidence','--mount','type=bind,source='+str(closure)+',target=/gate-inputs/closure,readonly']
    if role=='backend':
        tmp=root/'target-tmp'/token;tmp.mkdir(parents=True);tmp.chmod(0o700);os.chown(tmp,10001,10001);ctx['tmp']=str(tmp)
        fs=json.loads(subprocess.check_output(['findmnt','--json','--target',str(tmp)]));check(all(f['fstype']not in('tmpfs','ramfs')for f in fs['filesystems']),'DISK_BACKED_TMP_REQUIRED');save(folder/'TMP-FILESYSTEM.json',fs)
        args+=['--mount','type=bind,source='+str(tmp)+',target=/tmp']
    else:args+=['--tmpfs','/tmp:rw,nosuid,nodev,size=2g']
    cmd=['-B','/evidence/target_resource_transport.py','resource'if case['kind']=='resource'else'preview-backend']if role=='backend'else['-B','/evidence/target_resource_home.py']
    args+=['--entrypoint','python',CFG['image'],*cmd]
    made=dc(folder,*args);id=made['stdout'].strip();check(re.fullmatch('[0-9a-f]{64}',id)is not None,'CREATE_CONTAINER_ID');ctx['containerId']=id
    p=folder/'CONTEXT.json';save(p,ctx);p.chmod(0o444);os.chown(p,0,0)
    info=inspect(folder,id,'inspect-created.json');owned(info,ctx);dc(folder,'start',id);return folder,ctx
def kernel(folder,ctx,label,*,listener=False):
    info=inspect(folder,ctx['containerId'],'inspect-'+label+'.json');owned(info,ctx);check(info['State']['Running'],'LIVE_COUNTER_CAPTURE_REQUIRED');pid=info['State']['Pid'];proc=Path('/proc')/str(pid)
    membership=(proc/'cgroup').read_text();line=next(x for x in membership.splitlines()if x.startswith('0::'));cg=(Path('/sys/fs/cgroup')/line[3:].lstrip('/')).resolve();check(cg.is_relative_to('/sys/fs/cgroup'),'CGROUP_PATH')
    fields=['cpu.max','memory.max','memory.swap.max','memory.current','memory.peak','memory.swap.current','memory.events','cpu.stat','cgroup.procs'];raw={n:(cg/n).read_text().strip()for n in fields}
    pids=sorted(int(v)for v in raw['cgroup.procs'].split());stats={}
    for p in pids:
        s=(Path('/proc')/str(p)/'status').read_text();stats[str(p)]={k:v.strip()for k,v in(x.split(':',1)for x in s.splitlines()if ':'in x)}
    out={'observedAt':time.time(),'pid':pid,'membership':membership,'path':str(cg),'raw':raw,'processes':stats,'mountinfo':(proc/'mountinfo').read_text()}
    if listener:
        profile=load(folder/'SERVER-PROFILE.json');port=profile['socket'][1];p=subprocess.run(['nsenter','-t',str(pid),'-n','ss','-lnt'],capture_output=True,text=True,timeout=20);out['listen']={'argv':['nsenter','-t',str(pid),'-n','ss','-lnt'],'exitCode':p.returncode,'stdout':p.stdout,'stderr':p.stderr,'port':port};check(p.returncode==0,'KERNEL_LISTEN_CAPTURE')
    save(folder/('KERNEL-'+label+'.json'),out);return out
def await_file(folder,name,ctx,seconds,*,listen=False):
    end=time.monotonic()+seconds;listened=False
    while not(folder/name).is_file():
        if listen and not listened and(folder/'SERVER-PROFILE.json').is_file():kernel(folder,ctx,'listening',listener=True);listened=True
        check(time.monotonic()<end,'TARGET_CONTAINER_DEADLINE')
        info=json.loads(dc(folder,'inspect',ctx['containerId'])['stdout'])[0];owned(info,ctx)
        check(info['State']['Running'],'CONTAINER_EXIT_BEFORE_PRIMARY_RECEIPT');time.sleep(.5)
    if listen and not listened and(folder/'SERVER-PROFILE.json').is_file():kernel(folder,ctx,'listening',listener=True)
def finish(folder,ctx):
    id=ctx['containerId'];kernel(folder,ctx,'completion');save(folder/'HOST-CAPTURED.json',{'identity':identity(),'containerId':id,'observedAt':time.time()})
    waited=dc(folder,'wait',id,timeout=140);info=inspect(folder,id,'inspect-after.json');owned(info,ctx)
    logs=dc(folder,'logs','--timestamps',id);save(folder/'logs.json',logs)
    check(waited['stdout'].strip()=='0'and info['State']['ExitCode']==0 and info['State']['OOMKilled']is False and not info['State']['Running'],'ACTUAL_WAIT_EXIT_OOM')
    save(folder/'EXTERNAL-RUNTIME.json',{'status':'PASS','context':ctx,'waitExitCode':0,'logsSHA256':digest(folder/'logs.json'),'persistentAfterStop':True,'finishedAt':time.time()})
def resource(root,index):
    phase='resource-'+str(index);require(root,PHASES[:3+index]);R.current_image(root);case=CFG['cases'][index];folder,ctx=create(root,case,'backend');kernel(folder,ctx,'initial');await_file(folder,'TRANSPORT-RESULT.json',ctx,34*60,listen=True);finish(folder,ctx);case_proof(root,case)
def browser(root):
    require(root,PHASES[:7]);R.current_image(root);case=CFG['cases'][4];backend,bctx=create(root,case,'backend');kernel(backend,bctx,'initial');await_file(backend,'SERVER-PROFILE.json',bctx,90);kernel(backend,bctx,'listening',listener=True)
    # Native readiness is emitted only after the server thread and signal handlers exist.
    end=time.monotonic()+90
    while True:
        text=dc(backend,'logs',bctx['containerId'])['stdout']
        if any('"url": "http://127.0.0.1:8787"'in l for l in text.splitlines()):break
        check(time.monotonic()<end,'NATIVE_BACKEND_READINESS');time.sleep(.5)
    folder,ctx=create(root,case,'browser','container:'+bctx['containerId']);kernel(folder,ctx,'initial');await_file(folder,'TRANSPORT-RESULT.json',ctx,12*60);finish(folder,ctx)
    dc(backend,'kill','--signal','TERM',bctx['containerId']);await_file(backend,'TRANSPORT-RESULT.json',bctx,60);finish(backend,bctx);case_proof(root,case)
def stamp(s):return datetime.datetime.fromisoformat(s.replace('Z','+00:00')).timestamp()
def profile(root,case,role,seen):
    folder=root_case(root,case,role);ctx=load(folder/'CONTEXT.json');check(all(ctx[k]==v for k,v in identity().items())and ctx['case']==case and ctx['role']==role,'CURRENT_CONTAINER_BINDING')
    info=load(folder/'inspect-after.json')[0];owned(info,ctx);check(info['Id']not in seen,'UNIQUE_TARGET_CONTAINER');seen.add(info['Id']);start,end=stamp(info['State']['StartedAt']),stamp(info['State']['FinishedAt'])
    expected_cmd=['-B','/evidence/target_resource_transport.py','resource'if case['kind']=='resource'else'preview-backend']if role=='backend'else['-B','/evidence/target_resource_home.py']
    check(info['Image']==R.PINS['configDigest']and info['Config']['User']=='10001:10001'and info['Config']['WorkingDir']=='/app'and info['Config']['Entrypoint']==['python']and info['Config']['Cmd']==expected_cmd and info['Config']['Healthcheck']['Test']==['NONE']and info['HostConfig']['ReadonlyRootfs']and info['State']['ExitCode']==0 and info['State']['OOMKilled']is False and not info['State']['Running'],'TARGET_RUNTIME_IDENTITY_EXIT')
    c=CFG[role];hc=info['HostConfig'];check(hc['Memory']==hc['MemorySwap']==c['memory']and hc['NanoCpus']==c['cpus']*10**9 and hc['ShmSize']==c['shm'],'TARGET_DOCKER_CAPS');check(not hc.get('Privileged')and not hc.get('CapAdd')and not hc.get('PortBindings')and not hc.get('Devices'),'TARGET_NO_PRIVILEGE_PORTS_DEVICES')
    binds={x['Destination']:x for x in info['Mounts']if x['Type']=='bind'};check(set(binds)==set(c['binds']),'TARGET_EXACT_BINDS');check(binds['/evidence']['Source']==str(folder)and binds['/evidence']['RW']and binds['/gate-inputs/closure']['Source']==str(HERE/'package/closure')and not binds['/gate-inputs/closure']['RW'],'TARGET_PERSISTENT_EVIDENCE_READONLY_CLOSURE')
    if role=='backend':
        check(hc['NetworkMode']=='none'and not hc.get('Tmpfs')and binds['/tmp']['Source']==ctx['tmp']and binds['/tmp']['RW'],'BACKEND_DISK_NETWORK_PROFILE');check(all(x['fstype']not in('tmpfs','ramfs')for x in load(folder/'TMP-FILESYSTEM.json')['filesystems']),'BACKEND_TMP_DISK')
        s=load(folder/'SERVER-PROFILE.json');check(s['context']==ctx and s['uid']==s['gid']==10001 and s['pid']==1 and s['class']=='server.ExclusiveThreadingHTTPServer'and s['requestQueueSize']==128 and s['accepting']==1 and s['constructorOnlyBinding']and not s['methodsChanged'],'SHIPPED_HTTP_MODEL_BACKLOG')
        check(s['serverSourceSHA256']==digest(root/'source/server.py'),'SHIPPED_SERVER_BYTES')
        k=load(folder/'KERNEL-listening.json');line=[x.split()for x in k['listen']['stdout'].splitlines()if x.split()and x.split()[0]=='LISTEN'and x.split()[3].endswith(':'+str(s['socket'][1]))];check(len(line)==1 and int(line[0][2])==128,'ACTUAL_KERNEL_BACKLOG128')
    else:
        backend=load(root_case(root,case,'backend')/'CONTEXT.json');check(hc['NetworkMode']=='container:'+backend['containerId']and hc['Tmpfs']==c['tmpfs'],'BROWSER_EXACT_OWNED_NETWORK_TMPFS')
    metrics=[]
    for label in ('initial','completion'):
        k=load(folder/('KERNEL-'+label+'.json'));check(start<=k['observedAt']<=end,'CURRENT_KERNEL_TIME');r=k['raw'];quota,period=r['cpu.max'].split();check(quota!='max'and int(quota)==c['cpus']*int(period)and int(r['memory.max'])==c['memory']and int(r['memory.swap.max'])==int(r['memory.swap.current'])==0,'ACTUAL_TARGET_CGROUP_CAPS_SWAP0')
        events=dict(x.split()for x in r['memory.events'].splitlines());check(int(events['oom'])==int(events['oom_kill'])==0,'ACTUAL_OOM0');check(int(r['memory.current'])>0 and int(r['memory.peak'])>0 and r['cpu.stat'],'ACTUAL_MEMORY_CPU_METRICS')
        if role=='backend':check(list(k['processes'])==[str(k['pid'])],'ONE_BACKEND_PROCESS')
        check(any(int(s.get('VmRSS','0 kB').split()[0])>0 and int(s.get('VmHWM','0 kB').split()[0])>0 for s in k['processes'].values()),'ACTUAL_RSS_HWM');metrics.append(k)
    primary=load(folder/'TRANSPORT-RESULT.json');check(primary['status']=='PASS'and primary['nativeExitCode']==0 and type(primary['nativeExitCode'])is int and primary['context']==ctx and primary['holdOutsideMeasuredWorkload']is True,'ACTUAL_NATIVE_OUTCOME')
    ext=load(folder/'EXTERNAL-RUNTIME.json');check(ext['status']=='PASS'and ext['context']==ctx and ext['waitExitCode']==0 and type(ext['waitExitCode'])is int and ext['persistentAfterStop']and ext['logsSHA256']==digest(folder/'logs.json'),'ACTUAL_PERSISTENT_EXTERNAL_PROOF')
    commands=load(folder/'host-commands.json');made=[r for r in commands if r['args'][:2]==['docker','create']];check(len(made)==1 and made[0]['exitCode']==0 and made[0]['stdout'].strip()==ctx['containerId'],'ACTUAL_CREATE_LEDGER');check(any(r['args']==['docker','wait',ctx['containerId']]and r['exitCode']==0 and r['stdout'].strip()=='0'for r in commands),'ACTUAL_WAIT_LEDGER')
    source=load(hpath(root,'SOURCE-TWO-BEFORE.json'));check(load(folder/'SOURCE-BEFORE.json')==load(folder/'SOURCE-AFTER.json')==source,'EXACT_RUNTIME_SOURCE_POSTIDENTITY')
    manifest=load(HERE/R.CFG['manifest']);rows={r['path']:r for r in manifest['product']['files']+manifest['validation']['files']};actual=load(folder/'SOURCE-INVENTORY-AFTER.json');check(len(actual)==len(rows)==1472 and len({r['path']for r in actual})==1472,'FULL1472_INVENTORY')
    for r in actual:check(r['sha256']==rows[r['path']]['sha256']and not r['symlink']and r['uid']==r['gid']==0 and not(int(r['mode'],8)&0o222),'READONLY_SOURCE_FILE_IDENTITY')
    for n in ('target_resource_transport.py','target_resource_home.py'):check(digest(folder/n)==digest(HERE/'tools'/n),'EXACT_DELIVERED_TRANSPORT')
    return {'containerId':ctx['containerId'],'metrics':metrics,'status':'PASS'}
def native_resource(folder,case):
    p=folder/(case['id']+'.json');r=load(p);check(r['status']=='PASS'and r['rows']==10000 and r['population']==10000 and r['registryRows']==case['registry']and r['dependentTasks']==case['tasks'],'NATIVE_EXACT_TARGET_RESOURCE')
    for phase in ('apply','nazk'):
        x=r['phases'][phase];check(x['independentWrites']['count']>0 and x['independentWriteErrors']==[],'REAL_INDEPENDENT_SQL:'+phase)
    w=r['phaseWriter'];check(w['status']=='PASS'and w['readiness']and w['applySamples']>0 and w['workerError']is None and w['windowIncludesCollectorWait']is False,'PHASE_WRITER_REAL_APPLY')
    ledger=folder/w['ledger'];check(digest(ledger)==w['ledgerSHA256']and ledger.stat().st_size>0,'DURABLE_REAL_WRITER_LEDGER')
    events=[json.loads(l)for l in ledger.read_text().splitlines()];check([x['seq']for x in events]==list(range(1,len(events)+1)),'ACTUAL_LEDGER_SEQUENCE')
    by={x['seq']:x for x in events};window=w['applyWindow'];lo,hi=window['start_ns'],window['end_ns'];start,end=window['startSeq'],window['endSeq'];check(all(type(v)is int for v in(lo,hi,start,end))and lo<=hi and start<end,'EXACT_APPLY_WINDOW')
    check(by[start]['event']=='dispatch'and by[end]['event']=='window-end'and by[start]['monotonic_ns']==lo and by[end]['monotonic_ns']==hi,'ACTUAL_HTTP_WINDOW_EVENTS')
    ready=[e for e in events if e['event']=='READY'];check(len(ready)==1 and ready[0]['seq']<start and ready[0]['monotonic_ns']<=lo,'PRECONNECTED_READY_BEFORE_APPLY');samples=[]
    for a in w['attempts']:
        if a['phase']!='apply'or a['status']!='COMMIT':continue
        valid=lo<=a['start_ns']<=a['execute_ns']<=a['end_ns']<=hi and start<a['startSeq']<a['endSeq']<end;check((a['attribution']=='inside')is valid,'EXACT_REAL_COMMIT_ATTRIBUTION')
        if valid:
            x,y=by[a['startSeq']],by[a['endSeq']];check(x['event']=='attempt-start'and y['event']=='commit'and x['attempt']==y['attempt']==a['attempt']and x['token']==y['token']==window['token'],'ACTUAL_SQL_COMMIT_EVENTS');check(any(e['event']=='execute'and e['attempt']==a['attempt']and x['seq']<e['seq']<y['seq']for e in events),'ACTUAL_SQL_EXECUTE');samples.append(a['attempt'])
    count=r['phases']['apply']['independentWrites']['count'];check(type(count)is int and count==w['applySamples']==len(samples)and count>0,'EXACT_REAL_APPLY_SAMPLE_COUNT')
    http=r['actualOfficerHTTPWrites'];check(http['status']=='PASS'and type(http['actualWrites'])is int and http['actualWrites']>0 and http['errors']==[]and http['storedValuesCheckedAfterEvery200']and not http['mutationReplay']and len(http['samples'])==http['actualWrites']and all(x['status']==200 and x['request']==x['stored']for x in http['samples']),'AUTHORIZED_HTTP_STORED_READBACK')
    check(r['result']['successful']==r['result']['manager_updates']==10000 and r['result']['errors']==0 and r['phases']['apply']['taskWrites']==0 and r['cancelledOldTasks']==(10000 if case['tasks']else 0)and r['unfinishedTasks']==(10000 if case['tasks']else 0),'NATIVE_APPLY_NAZK_STORED_OUTCOMES')
    return r
def home_proof(root,case):
    from target_resource_home import roles,EXPECTED
    folder=root_case(root,case,'browser');d=load(folder/'HOME-RUNTIME.json');info=load(folder/'inspect-after.json')[0];ctx=load(folder/'CONTEXT.json');start,end=stamp(info['State']['StartedAt']),stamp(info['State']['FinishedAt'])
    check(d['status']=='PASS'and d['context']==ctx and d['uid']==d['gid']==10001 and d['cwd']=='/app'and d['command']==EXPECTED and d['changedKeys']==['HOME']and d['childExitCode']==0 and type(d['childExitCode'])is int and d['cleanupErrors']==[]and d['runtimeRemoved']is True,'CURRENT_HOME_LIFECYCLE')
    check(start<=d['startedAt']<=d['finishedAt']<=end and d['scriptSHA256']==digest(HERE/'tools/target_resource_home.py'),'HOME_EXECUTION_SOURCE_TIME')
    st=d['scriptStat'];check(st['mode']=='0o444'and st['uid']==st['gid']==0 and not st['writable']and not st['symlink'],'HOME_TRANSPORT_MODE')
    check(d['home']['mode']=='0o700'and d['home']['uid']==d['home']['gid']==10001 and d['defaultHomeModified']is False and d['environment']['HOME']==d['expanduser']==d['home']['path'],'HOME_OWNED_CONTEXT')
    check(d['defaultHomeBefore']['readonlyFilesystem']and not d['defaultHomeBefore']['writable']and d['root']['mode']=='0o700'and d['root']['uid']==d['root']['gid']==10001 and Path(d['home']['path']).parent==Path(d['root']['path']),'HOME_ROOT_DEFAULT_PROTECTION')
    for w in d['writeProofs']+[d['crashpadWrite']]:
        check(w['status']=='PASS'and w['operations']==['exclusive-create','write','fsync','rename','unlink']and w['before']==w['after'],'HOME_ACTUAL_WRITE_PROOF');s=w['before'];check(s['uid']==s['gid']==10001 and s['mode']=='0o700'and not s['symlink']and not s['readonlyFilesystem'],'HOME_WRITE_OWNERSHIP_MODE')
    observations=[json.loads(l)for l in(folder/'HOME-PROCESSES.jsonl').read_text().splitlines()];check(observations and all(type(r['observedAt'])in(int,float)and start<=r['observedAt']<=end for r in observations),'HOME_CURRENT_OBSERVATION_WINDOW')
    observed=roles([r['process']for r in observations],d['home']['path'],wrapper_pid=d['wrapperPID'],environment=d['environment']);check(observed==d['effectiveInheritance']and all(observed.values()),'HOME_ACTUAL_PROCESS_ANCESTRY')
    return d
def case_proof(root,case,seen=None):
    seen=set()if seen is None else seen;out={'id':case['id'],'status':'PASS','backend':profile(root,case,'backend',seen)}
    if case['kind']=='resource':out['primary']=native_resource(root_case(root,case,'backend'),case)
    else:
        out['browser']=profile(root,case,'browser',seen);out['home']=home_proof(root,case);folder=root_case(root,case,'browser');r=load(folder/'first-preview/result.json');check(r['status']=='PASS'and r['rows']==10000 and r['targetCgroupVerified']and r['backendTargetMemoryBytes']==2147483648 and r['backendTargetCPUs']==1 and r['separateBackendCgroup']and r['pageErrors']==r['metricErrors']==[]and r['firstStatusBytes']>0 and r['backendPeakRSS']>0 and r['browserSummedRSS']>0,'NATIVE_FIRST_PREVIEW_TARGET_PASS');check((folder/'first-preview/first-preview.png').stat().st_size>0,'FIRST_PREVIEW_SCREENSHOT');out['primary']=r
        b=load(root_case(root,case,'backend')/'BROWSER-REGISTRY-SETUP.json');check(b['status']=='PASS'and b['registryRows']==50000 and b['rows']==10000 and b['tasks']is False and b['measurementStarted']is False,'EXACT_PREVIEW_REG50000_FIXTURE')
    return out
def collect(root):
    context(root,'collect');errors=[];removed=[]
    for folder in sorted((root/'evidence/target').glob('*/*'))if(root/'evidence/target').exists()else[]:
        if not(folder/'CONTEXT.json').is_file():continue
        try:
            ctx=load(folder/'CONTEXT.json');info=inspect(folder,ctx['containerId'],'inspect-always.json');owned(info,ctx)
            if info['State']['Running']:
                if(folder/'TRANSPORT-RESULT.json').is_file():save(folder/'HOST-CAPTURED.json',{'identity':identity(),'containerId':ctx['containerId'],'failureCollection':True})
                dc(folder,'stop','--time','10',ctx['containerId'],timeout=30)
            info=inspect(folder,ctx['containerId'],'inspect-always-after.json');check(not info['State']['Running'],'QUIESCENT_TARGET_CONTAINER');save(folder/'logs-always.json',dc(folder,'logs','--timestamps',ctx['containerId']));dc(folder,'rm',ctx['containerId']);removed.append(ctx['containerId'])
            if 'tmp'in ctx:
                p=Path(ctx['tmp']);base=(root/'target-tmp').resolve();check(p.resolve().parent==base and not p.is_symlink()and re.fullmatch('[0-9a-f]{16}',p.name),'OWNED_TMP_CLEANUP')
                phase='browser'if ctx['case']['kind']=='browser'else'resource-'+str(CFG['ids'].index(ctx['case']['id']));phasefile=hpath(root,'PHASE-'+phase+'.json')
                if phasefile.is_file()and load(phasefile)['status']=='PASS':shutil.rmtree(p)
                else:
                    dest=folder/'diagnostic-disk-tmp';check(not dest.exists()and p.stat().st_dev==folder.stat().st_dev,'FAIL_DIAGNOSTIC_ATOMIC_RETAIN');p.rename(dest)
        except BaseException as e:errors.append(repr(e))
    try:save(hpath(root,'SOURCE-TARGET-POSTIDENTITY.json'),R.new_source(root));a=alias()
    except BaseException as e:errors.append(repr(e));a={'status':'FAIL'}
    save(hpath(root,'TARGET-CLEANUP.json'),{'status':'FAIL'if errors else'PASS','identity':identity(),'removedContainerIds':removed,'errors':errors,'aliasAfter':a,'retainedInputs':{n:(root/n).is_dir()if n in('source','evidence')else(root/n).is_file()for n in('source','evidence','OWNER.json')},'finishedAt':time.time()});check(not errors,'TARGET_COLLECTION_CLEANUP')
def evidence_validation(root):
    context(root,'current');require(root,PHASES);imports=imported(root);R.current_image(root);plan=load(hpath(root,'TARGET-PLAN.json'));check(plan['identity']==identity()and plan['config']==CFG and plan['scripts']==scripts()and plan['counts']==R.zero_counts(),'EXACT_TARGET_PLAN_BINDING')
    check((root/'OWNER.json').read_bytes()==hpath(root,'original-run-root/OWNER.json').read_bytes(),'ORIGINAL_OWNER_BYTE_EXACT')
    source=R.new_source(root);check(source==plan['source']==load(hpath(root,'SOURCE-TARGET-POSTIDENTITY.json')),'RETAINED_SOURCE_POSTIDENTITY');alias();cleanup=load(hpath(root,'TARGET-CLEANUP.json'));check(cleanup['status']=='PASS'and cleanup['identity']==identity()and cleanup['errors']==[]and all(cleanup['retainedInputs'].values())and cleanup['aliasAfter']['exists']is False,'ACTUAL_FINAL_CLEANUP_ALIAS')
    seen=set();proofs=[case_proof(root,c,seen)for c in CFG['cases']];check(len(proofs)==5 and len(seen)==6 and sorted(seen)==sorted(cleanup['removedContainerIds']),'EXACT5_CASES6_CONTAINERS_CLEANUP')
    return {'status':'PASS','identity':identity(),'cases':proofs,'imports':imports,'counts':R.zero_counts(),'originalOwnerSHA256':digest(root/'OWNER.json'),'source':source,'alias':alias(),'finishedAt':time.time()}
def export(root):
    context(root,'export');error=None
    try:verdict=evidence_validation(root)
    except BaseException as e:error=e;verdict={'status':'FAIL','identity':identity(),'error':repr(e),'traceback':traceback.format_exc(),'finishedAt':time.time()}
    save(hpath(root,'FINAL-EVIDENCE-VALIDATION.json'),verdict)
    stream=io.StringIO()
    with contextlib.redirect_stdout(stream):H.export(root)
    original=stream.getvalue().encode();(root/'export-receipt.json').write_bytes(original);p=root/'upload/export-receipt.json';p.write_bytes(original);os.chown(p,int(os.environ['UPLOAD_UID']),int(os.environ['UPLOAD_GID']));p.chmod(0o600);print(original.decode(),end='')
    if error:raise error
def final(root):
    context(root,'final');check(os.environ['SEAL_OUTCOME']==os.environ['UPLOAD_OUTCOME']=='success','ACTUAL_SEAL_UPLOAD_PASS');check(load(hpath(root,'FINAL-EVIDENCE-VALIDATION.json'))['status']=='PASS','PREUPLOAD_ACTUAL_EVIDENCE_PASS');proof=evidence_validation(root)
    checked=sealed(root);check((root/'export-receipt.json').read_bytes()==(root/'upload/export-receipt.json').read_bytes(),'ORIGINAL_EXPORT_THIRD_MEMBER_BYTES');check(set(p.name for p in(root/'upload').iterdir())==set(CFG['artifactMembers']),'EXACT3_ARTIFACT_MEMBERS')
    id=os.environ['ARTIFACT_ID'];sha=os.environ['ARTIFACT_DIGEST'];check(re.fullmatch('[0-9]+',id)and re.fullmatch('[0-9a-f]{64}',sha),'UPLOAD_ACTION_ID_DIGEST');p=subprocess.run(['gh','api','--method','GET','repos/'+H.CONFIG['repository']+'/actions/artifacts/'+id],capture_output=True,text=True,timeout=30);check(p.returncode==0,'UPLOAD_ARTIFACT_METADATA_GET');a=json.loads(p.stdout);check(str(a['id'])==id and str(a['workflow_run']['id'])==run_identity()['runId']and a['workflow_run']['head_sha']==run_identity()['ciSHA']and a['digest']=='sha256:'+sha and not a['expired'],'ACTUAL_UPLOAD_SAME_RUN_COMMIT_DIGEST')
    print(json.dumps({'status':'PASS','scope':'TARGET_RESOURCE_ACCEPTANCE_ONLY','identity':identity(),'cases':[c['id']for c in proof['cases']],'sealed':checked,'originalExportSHA256':digest(root/'export-receipt.json'),'artifactId':id,'artifactDigest':sha,'counts':R.zero_counts(),'execution':proof['imports'],'finishedAt':time.time()}))
def main():
    p=argparse.ArgumentParser();p.add_argument('phase',choices=PHASES+['export','final']);p.add_argument('--root',type=Path,required=True);a=p.parse_args();root=a.root.resolve();start=time.time();phase=a.phase
    try:
        if phase.startswith('resource-'):resource(root,int(phase[-1]))
        else:globals()[phase.replace('verify-reuse','verify_reuse')](root)
    except BaseException as e:
        if phase not in('export','final'):save(hpath(root,'PHASE-'+phase+'.json'),{'phase':phase,'status':'FAIL','identity':identity(),'error':repr(e),'traceback':traceback.format_exc(),'startedAt':start,'finishedAt':time.time()})
        raise
    if phase not in('export','final'):save(hpath(root,'PHASE-'+phase+'.json'),{'phase':phase,'status':'PASS','identity':identity(),'startedAt':start,'finishedAt':time.time()})
def verify_reuse(root):R.verify(root)
if __name__=='__main__':main()
