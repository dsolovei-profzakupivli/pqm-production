"""Full technical contour; source assertions and inventories remain frozen."""
from pathlib import Path,PurePosixPath
import datetime,hashlib,json,os,re,signal,subprocess,sys,time,uuid
from ci_integrity import check,digest
from ci_current import load,run_identity,context,image,sealed,window,ledger

def bind(root,h):
    globals().update({k:h[k]for k in ('HERE','CONFIG','save','call','current','container_contract','stop_owned','source_identity')})
    globals()['SOURCE']=root/'source'

def required_inventory(source=None):
    """Read frozen catalogs/AST only. No product test is loaded or executed here."""
    import ast
    source = Path(source or SOURCE)
    def load(name): return json.loads((source/'validation'/name).read_bytes())
    current_ids=load('v330_gate_current_ids_v3.json')
    history=load('v330_gate_history_ids.json')
    jobs=[{'name':n,'kind':'unittest','expected':s['ids']} for n,s in current_ids.items()]
    jobs += [{'name':'notice-process-restart','kind':'json','expected':None},
             {'name':'full-current-2565','kind':'regression','expected':None}]
    jobs += [{'name':n,'kind':'history','expected':s['ids']} for n,s in history.items()]
    jobs += [{'name':'document-history-ten','kind':'document','expected':None}]
    jobs += [{'name':'document-negative-'+n,'kind':'negative','expected':n} for n in ('empty','missing','not-executed')]
    jobs += [{'name':'browser-'+n,'kind':'json','expected':None} for n in ('reader','successor')]
    names=['one-'+str(n) for n in (100,500,1000,10000)]+['hundred-tasks']
    names += [str(n)+'-'+str(reg)+'-'+str(tasks) for n,reg in ((10000,31069),(10000,50000)) for tasks in (False,True)]
    jobs += [{'name':'resource-'+n,'kind':'resource','expected':None} for n in names]
    jobs += [{'name':'large-first-preview','kind':'preview','expected':None}]
    prior=load('v330_gate_prior_ids.json')['ids']
    platform_ids=[]
    for name in ('test_sandbox_execution_transport','test_google_writer_prewrite_stage_contract'):
        module=ast.parse((source/(name+'.py')).read_bytes())
        for cls in [x for x in module.body if isinstance(x,ast.ClassDef)]:
            for method in [x for x in cls.body if isinstance(x,ast.FunctionDef) and x.name.startswith('test_')]:
                if any(isinstance(x,ast.Attribute) and x.attr in ('skipUnless','skipTest') for x in ast.walk(method)):
                    platform_ids.append(name+'.'+cls.name+'.'+method.name)
    methods=next(ast.literal_eval(n.value) for n in ast.parse((source/'validation/v330_gate_document_history.py').read_bytes()).body
                 if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='METHODS' for t in n.targets))
    replace={'test_text_newlines_are_portable_and_binary_is_byte_exact','test_github_and_render_require_current_and_historical_checks'}
    docs=[('validation.v329_completed_test_document_release_integrity_v1' if n in replace else 'test_document_release_integrity_v1')+'.DocumentReleaseIntegrity.'+n for n in methods]
    result={'gateJobs':jobs,'current':current_ids,'regression':prior,'routedSlots':load('v330_gate_mapping_v3.json')['slots'],
            'history':history,'document':docs,'platform':platform_ids,
            'targeted':json.loads((HERE/'package/TARGETED-IDS.json').read_bytes()),
            'scope':'all','strictLinux':True,'targetResourceAcceptance':'NOT_RUN'}
    check(len(jobs)==57 and sum(len(s['ids']) for s in current_ids.values())==142, 'CURRENT_OR_GATE_CATALOG_COUNT')
    check(len(prior)==2565 and len(result['routedSlots'])==16 and len(history)==25 and sum(len(s['ids']) for s in history.values())==84, 'REGRESSION_HISTORY_COUNT')
    check(len(docs)==10 and len(platform_ids)==10 and set(platform_ids)<=set(prior) and len(result['targeted'])==18,'PLATFORM_DOCUMENT_TARGETED_COUNT')
    return result

def history_path_binding(root,create=False):
    # Frozen history receipts store /evidence/gate/... and the external checker
    # resolves that absolute path. Map it to the very same owned host files.
    # No receipt bytes, accounting routines or Docker mounts are changed.
    alias=Path('/evidence');target=(root/'evidence/containers/full-gate').resolve()
    if create:
        check(not alias.exists() and not alias.is_symlink(),'HOST_EVIDENCE_PATH_ALREADY_OCCUPIED')
        alias.symlink_to(target,target_is_directory=True)
    check(alias.is_symlink() and alias.readlink()==target,'HOST_EVIDENCE_ALIAS_IDENTITY')
    check(alias.resolve()==target,'HOST_EVIDENCE_ALIAS_RESOLUTION')
    receipt=root/'evidence/host/HISTORY-PATH-BINDING.json'
    proof={'status':'PASS','alias':str(alias),'target':str(target),'receiptBytesChanged':False,'createdByCurrentRun':True,'root':str(root)}
    if not create:check(receipt.is_file() and json.loads(receipt.read_bytes())==proof,'HOST_EVIDENCE_ALIAS_OWNER_RECEIPT')
    save(receipt,proof)

def verify_full(root,required=None):
    sys.path[:0]=[str(root/'source'),str(root/'source/validation')]
    from validation.v330_gate_artifacts_v3 import verify
    required=required or required_inventory()
    folder=root/'evidence/containers/full-gate';output=folder/'gate'
    plan=json.loads((output/'PLAN.json').read_bytes())
    check(plan['scope']=='all' and plan['strictLinux'] is True,'FULL_SCOPE_STRICT_REQUIRED')
    actual=[{k:j.get(k) for k in ('name','kind','expected')} for j in plan['jobs']]
    check(actual==required['gateJobs'],'FULL_REQUIRED_PLAN_MISMATCH')
    history_path_binding(root)
    proof=verify(output)
    # The frozen accounting reads exact receipt_path(), not diagnostic sidecars.
    # Keep its 16-slot contract explicit on the host; sidecars remain evidence.
    from validation.v330_gate_accounting_v3 import receipt_path
    current=output/'full-current'
    expected={receipt_path(current,old).name for old in required['routedSlots']}
    observed={p.name for p in current.iterdir()if p.is_file()and (re.fullmatch(r'slot-[0-9a-f]{16}\.json',p.name)or p.name=='manual-priority-current-v2.json')}
    check(len(expected)==16 and observed==expected,'EXACT16_ACTUAL_ROUTED_RECEIPTS')
    prior=json.loads((output/'full-current/results.json').read_bytes())
    for id in required['platform']:
        rows=[r for r in prior['outcomes'] if r['id']==id]
        check(rows and all(r['status']=='PASS' for r in rows),'PLATFORM_MUST_EXECUTE:'+id)
    image=json.loads((root/'evidence/host/IMAGES.json').read_bytes())['gate']
    latest=folder/'container-inspect-always-after-logs.json'
    info=json.loads((latest if latest.is_file() else folder/'container-inspect-after-logs.json').read_bytes())[0]
    container_contract(info,folder,image)
    receipt={'status':'PASS','artifactProof':proof,'platformExecuted':10,'routedReceipts':16,'actualRoutedReceiptNames':sorted(expected),'targetResourceAcceptance':'NOT_RUN'}
    path=root/'evidence/host/FULL-GATE-ACCOUNTING.json'
    if path.is_file():check(load(path)==receipt,'FULL_ACCOUNTING_IMMUTABLE')
    else:save(path,receipt)
    return receipt

SUPPLEMENT_CODE = '''import contextlib,json,os,pathlib,sys,unittest
from validation.v330_gate_core import run
out=pathlib.Path('/evidence');required=json.loads(sys.argv[1]);assert len(required)==18
os.environ['PQM_CI_E1_R1_PROOFS']=str(out/'fixtures')
suite=unittest.defaultTestLoader.loadTestsFromName('validation.test_ci_e1_r1_v4')
with (out/'test.log').open('w',encoding='utf-8') as log,contextlib.redirect_stderr(log):
 result=run(suite,required,out/'results.json')
raise SystemExit(0 if result.wasSuccessful() and not result.skipped else 1)
'''

def supplement_collect(root,primary):
    sys.path[:0]=[str(root/'source'),str(root/'source/validation')]
    from validation.v330_ci_driver_v4 import identity,inspect_current,collect_logs
    from validation.v330_gate_accounting_v3 import actual
    folder=root/'evidence/addressed/targeted18';target=primary['containerId'];commands=[]
    def docker(args,check=True):
        p=subprocess.run(['docker',*args],capture_output=True,text=True,timeout=60)
        commands.append({'args':['docker',*args],'exitCode':p.returncode,'stdout':p.stdout,'stderr':p.stderr})
        save(folder/'host-commands-always.json',commands)
        if check and p.returncode:raise RuntimeError('SUPPLEMENT_DOCKER_FAILED')
        return p
    result={'status':'FAIL'}
    try:
        before=inspect_current(docker,folder,'inspect-always',target)
        logs=collect_logs(docker,folder,'container-always',target)
        after=inspect_current(docker,folder,'inspect-always-after-logs',target)
        check(before is not None and after is not None,'SUPPLEMENT_CURRENT_INSPECT')
        run=identity(after)
        check(run==identity(before) and run['id']==target and run['name']==primary['container'],'SUPPLEMENT_RUN_IDENTITY')
        if 'containerIdentity' in primary: check(run==primary['containerIdentity'],'SUPPLEMENT_PRIOR_RUN_IDENTITY')
        check(after['State']['Running'] is False and after['State']['ExitCode']==0 and after['State']['OOMKilled'] is False and primary['waitExitCode']==0,'SUPPLEMENT_ACTUAL_OUTCOME')
        container_contract(after,folder,primary['image'])
        check(after['Config']['Entrypoint']==['python'] and after['Config']['Cmd']==['-B','-c',SUPPLEMENT_CODE,json.dumps(required_inventory()['targeted'])],'SUPPLEMENT_COMMAND_IDENTITY')
        check(logs['status']=='PASS' and logs['exitCode']==0,'SUPPLEMENT_LOGS_REQUIRED')
        file=folder/logs['logFile'];check(file.stat().st_size==logs['bytes'] and digest(file)==logs['sha256'],'SUPPLEMENT_LOG_BYTES')
        proof=actual(json.loads((folder/'results.json').read_bytes()),required_inventory()['targeted'],0)
        check((folder/'test.log').is_file() and (folder/'fixtures').is_dir(),'SUPPLEMENT_CHILD_EVIDENCE')
        check(all(p.stat().st_uid==10001 for p in folder.rglob('*') if p.is_file() and p.name not in ('EXTERNAL-SUPPLEMENT.json','SUPPLEMENT-ALWAYS.json','host-commands.json','host-commands-always.json') and not p.name.startswith(('inspect-','container-always'))),'SUPPLEMENT_PERSISTED_UID')
        result.update(status='PASS',containerIdentity=run,accounting=proof,logs=logs)
    finally:save(folder/'SUPPLEMENT-ALWAYS.json',result)
    return result

def supplement(root):
    current(root);verify_full(root)
    image=json.loads((root/'evidence/host/IMAGES.json').read_bytes())['gate']
    folder=root/'evidence/addressed/targeted18';folder.mkdir();os.chown(folder,10001,10001)
    name='pqm-v330-addressed-'+uuid.uuid4().hex[:16];state={'status':'FAIL','image':image,'container':name}
    commands=[]
    def docker(args,timeout=60):
        try:
            p=subprocess.run(['docker',*args],capture_output=True,text=True,timeout=timeout)
            commands.append({'args':['docker',*args],'exitCode':p.returncode,'stdout':p.stdout,'stderr':p.stderr})
            check(p.returncode==0,'SUPPLEMENT_DOCKER_COMMAND');return p.stdout.strip()
        finally:save(folder/'host-commands.json',commands)
    try:
        args=['create','--name',name,'--network','none','--read-only','--user','10001:10001',
              '--memory','12g','--cpus','3','--shm-size','1g','--tmpfs','/tmp:rw,nosuid,nodev,size=8g',
              '--mount','type=bind,src='+str(folder)+',dst=/evidence',
              '--mount','type=bind,src='+str((HERE/'package/closure').resolve())+',dst=/gate-inputs/closure,readonly',
              '--entrypoint','python',image,'-B','-c',SUPPLEMENT_CODE,json.dumps(required_inventory()['targeted'])]
        state['containerId']=docker(args);save(folder/'EXTERNAL-SUPPLEMENT.json',state)
        docker(['start',state['containerId']]);state['waitExitCode']=int(docker(['wait',state['containerId']],240))
        state.update(supplement_collect(root,state))
    finally:
        # Failed waits must not leave an owned writer racing export.
        try:stop_owned(root,folder,image)
        finally:save(folder/'EXTERNAL-SUPPLEMENT.json',state)
    check(state['status']=='PASS','SUPPLEMENT_NOT_PASS')


def home_proof(folder,h):
    from full_gate_home import roles,EXPECTED
    root=folder.parents[2];cfg=h['CONFIG'];run=context(root,'current')['run'];s=cfg['brw2Reuse'];d=load(folder/'HOME-RUNTIME.json');primary=load(folder/'EXTERNAL-RESULT.json')
    expected={'run':run,'ciTree':os.environ['EXPECTED_CI_TREE'],'phase':'gate','image':s['image'],'container':primary['container']}
    check(d['context']==load(folder/'HOME-CONTEXT.json')==expected,'HOME_CURRENT_RUN_PHASE_CONTAINER_BINDING')
    check(d['status']=='PASS'and type(d['childExitCode'])is int and d['childExitCode']==0 and d['cleanupErrors']==[]and d['runtimeRemoved']is True,'HOME_CURRENT_RUNTIME_CLEANUP')
    check(d['uid']==d['gid']==10001 and d['cwd']=='/app'and d['command']==EXPECTED and d['changedKeys']==['HOME'],'HOME_ONLY_RUNTIME_CONTRACT')
    check(d['scriptSHA256']==digest(h['HERE']/'tools/full_gate_home.py')==digest(folder/'full_gate_home.py'),'HOME_EXACT_DELIVERED_LAUNCHER')
    st=d['scriptStat'];check(st['uid']==st['gid']==0 and st['mode']=='0o444'and st['writable']is False and not st['symlink'],'HOME_LAUNCHER_READONLY_OWNER')
    r=d['root'];home=d['home'];p=PurePosixPath(r['path']);check(p.parent==PurePosixPath('/tmp')and p.name.startswith('pqm-v330-home-')and home['path']==str(p/'home'),'HOME_FRESH_TMPFS_PATH')
    for v in(r,home):check(v['uid']==v['gid']==10001 and v['mode']=='0o700'and v['directory']and not v['symlink']and v['writable']and not v['readonlyFilesystem'],'HOME_OWNED0700')
    mount=d['tmpMount'];check(mount[4]=='/tmp'and mount[mount.index('-')+1]=='tmpfs'and {'rw','nosuid','nodev'}<=set(mount[5].split(','))and str(home['device'])==str(r['device']),'HOME_EXISTING_TMPFS_MOUNT')
    check(d['environment']['HOME']==d['expanduser']==home['path']and d['defaultHomeBefore']['path']=='/home/pqm-gate'and d['defaultHomeBefore']['readonlyFilesystem']and d['defaultHomeModified']is False,'HOME_EFFECTIVE_AND_DEFAULT_UNCHANGED')
    paths=[str(p),str(p/'home'),str(p/'home/.config'),str(p/'home/.cache'),str(p/'home/.local/share')]
    writes=d['writeProofs']+[d['crashpadWrite']];check([x['before']['path']for x in writes]==paths+[str(p/'home/.config/chromium/Crash Reports')],'HOME_EXACT_WRITE_PATHS')
    for w in writes:
        check(w['status']=='PASS'and w['operations']==['exclusive-create','write','fsync','rename','unlink']and w['before']==w['after'],'HOME_ACTUAL_WRITE_PROOF')
        st=w['before'];check(st['uid']==st['gid']==10001 and st['mode']=='0o700'and st['device']==home['device']and not st['readonlyFilesystem']and not st['symlink'],'HOME_WRITE_UID_MODE_MOUNT')
    info=load(folder/'container-inspect-after-logs.json')[0]
    stamp=lambda v:datetime.datetime.fromisoformat(v.replace('Z','+00:00')).timestamp()
    start,end=stamp(info['State']['StartedAt']),stamp(info['State']['FinishedAt'])
    check(start<=d['startedAt']<=d['finishedAt']<=end,'HOME_CURRENT_CONTAINER_TIME_BINDING')
    observations=[json.loads(l)for l in(folder/'HOME-PROCESSES.jsonl').read_text().splitlines()]
    check(all(type(r.get('observedAt'))in(int,float)and start<=r['observedAt']<=end for r in observations),'HOME_CURRENT_CONTAINER_TIME_BINDING')
    observed=roles([r['process']for r in observations],home['path'],wrapper_pid=d['wrapperPID'],environment=d['environment'])
    check(observed==d['effectiveInheritance']and all(observed.values()),'HOME_ACTUAL_CONTROLLER_DRIVER_CHROMIUM')
    return {'status':'PASS','home':home['path'],'effectiveInheritance':observed,'currentRun':run}


PHASES=('prepare','verify-reuse','layout','image-source','selfcheck','gate','supplement','postidentity','collect')
def execute(root,phase,h):
    bind(root,h)
    if phase=='postidentity':
        h['require_phases'](root,['gate','supplement'])
        save(root/'evidence/host/SOURCE-TWO-POSTIDENTITY.json',source_identity(root/'source'))
        h['addressed'](root,'postidentity');return
    if phase=='supplement':
        h['require_phases'](root,['gate']);supplement(root);return
    check(phase=='gate'and os.getuid()==0,'HOST_FULL_CONTROLLER')
    h['require_phases'](root,['layout','image-source','selfcheck']);current(root)
    image_ref=h['current_image'](root)['image']
    required=required_inventory(root/'source');save(root/'evidence/host/REQUIRED-INVENTORIES.json',required)
    history_path_binding(root,create=True)
    save(root/'evidence/host/FULL-HOME-CONTEXT.json',{'run':run_identity(),'ciTree':os.environ['EXPECTED_CI_TREE'],'phase':'gate','image':image_ref})
    # Guard the published source driver; only the explicit service derivative is used for Gate.
    source_driver=root/'source/validation/v330_ci_driver_v4.py'
    check(digest(source_driver)==CONFIG['frozenFiles']['validation/v330_ci_driver_v4.py'],'FULL_ORIGINAL_DRIVER_FROZEN')
    args=['/usr/bin/python3.12','-B',str(HERE/'tools/full_gate_driver.py'),'--mode','gate','--image',image_ref,
          '--evidence',str(root/'evidence/containers'),'--closure',str(HERE/'package/closure'),
          '--memory','12g','--cpus','3','--home-launcher',str(HERE/'tools/full_gate_home.py')]
    timed_out=False
    with(root/'evidence/host/full-gate.stdout.log').open('w')as out,(root/'evidence/host/full-gate.stderr.log').open('w')as err:
        env={**os.environ,'PYTHONPATH':str(root/'source')}
        p=subprocess.Popen(args,cwd=root/'source',stdout=out,stderr=err,start_new_session=True,env=env)
        try:code=p.wait(timeout=240*60)
        except subprocess.TimeoutExpired:
            timed_out=True;os.killpg(p.pid,signal.SIGTERM)
            try:p.wait(timeout=10)
            except subprocess.TimeoutExpired:os.killpg(p.pid,signal.SIGKILL);p.wait(timeout=10)
            code=p.returncode
        finally:
            save(root/'evidence/host/driver-gate.json',{'argv':args,'exitCode':p.returncode,'timeout':timed_out,'deadlineSeconds':240*60})
            if timed_out:stop_owned(root,root/'evidence/containers/full-gate',image_ref)
    check(not timed_out and code==0,'FULL_GATE_FAIL_OR_TIMEOUT')
    verify_full(root,required);home_proof(root/'evidence/containers/full-gate',h)

def _verified_final_imports(root,h):
    """Use the exact manifest-verified source in this fresh final interpreter."""
    import importlib
    source=(root/'source').resolve();manifest=h['HERE']/h['CONFIG']['composite']['manifest']
    check(digest(manifest)==h['CONFIG']['composite']['manifestSHA256'],'FINAL_IMPORT_MANIFEST_SHA')
    data=load(manifest);rows={r['path']:r for r in data['product']['files']+data['validation']['files']}
    guard=source/'validation/v330_gate_source_v4.py'
    check(not guard.is_symlink()and guard.resolve().is_relative_to(source)and digest(guard)==rows['validation/v330_gate_source_v4.py']['sha256'],'FINAL_IMPORT_VERIFIER_EXACT')
    check(h['source_identity'](source)==load(root/'evidence/host/SOURCE-TWO-BEFORE.json'),'FINAL_IMPORT_SOURCE_IDENTITY')
    sys.path.insert(0,str(source));importlib.invalidate_caches()
    imported=importlib.import_module('validation.v330_ci_driver_v4')
    namespace=sys.modules['validation']
    check(list(namespace.__path__)==[str(source/'validation')],'FINAL_IMPORT_NAMESPACE_ORIGIN')
    for name in('validation.v330_ci_driver_v4','validation.v330_gate_artifacts_v3'):
        module=sys.modules[name];relative=name.replace('.','/')+'.py';path=Path(module.__file__).resolve()
        check(path==(source/relative).resolve()and not(source/relative).is_symlink()and digest(path)==rows[relative]['sha256'],'FINAL_IMPORT_MODULE_EXACT:'+name)
    check(digest(Path(imported.__file__))==h['CONFIG']['frozenFiles']['validation/v330_ci_driver_v4.py'],'FINAL_IMPORT_FROZEN_DRIVER')


def runtime_proofs(root,h,im):
    host=root/'evidence/host';phases={n:load(host/('PHASE-'+n+'.json'))for n in PHASES}
    check(all(r['phase']==n and r['status']=='PASS'for n,r in phases.items()),'FULL_REQUIRED_CURRENT_PHASES')
    check(all(a['finishedAt']<=b['startedAt']for a,b in zip(list(phases.values()),list(phases.values())[1:])),'FULL_PHASE_EXECUTION_ORDER')
    _verified_final_imports(root,h)
    from validation.v330_ci_driver_v4 import identity,assess,validate_selfcheck
    config=im['configDigest'];image_ref=im['image'];seen=set()
    # Same-run four actual proofs use the original frozen driver.
    h['current'](root);retention=validate_selfcheck(root/'evidence/containers',image_ref)
    for row in retention['results']:
        folder=root/'evidence/containers'/('selfcheck-'+row['scenario']);receipt=load(folder/'EXTERNAL-RESULT.json')
        before=load(folder/'container-inspect.json')[0];after=load(folder/'container-inspect-after-logs.json')[0]
        check(after['Image']==config and after['Id']not in seen,'RETENTION_EXACT_NEW_CONFIG');seen.add(after['Id'])
        check(assess(folder,receipt,before,after,load(folder/'container-retrieval.json'),prior=True)['status']=='PASS','RETENTION_RECEIPTS')
        window(after,phases['selfcheck']);ledger(folder,after['Id'],image_ref,receipt['container'])
    # Runtime layout, source before/after: current container/command/exit/log/semantic proofs.
    expected=load(host/'SOURCE-TWO-BEFORE.json')
    for phase in('layout','image-source','postidentity'):
        folder=root/'evidence/addressed'/phase;receipt=load(folder/'EXTERNAL-ADDRESSED.json');always=load(folder/'ALWAYS-ADDRESSED.json')
        before=load(folder/'inspect-always.json')[0];after=load(folder/'inspect-always-after-logs.json')[0]
        ident=identity(after)
        check(ident==identity(before)==receipt['containerIdentity']==always['containerIdentity']and ident['id']==receipt['containerId']and ident['name']==receipt['container'],'FULL_RUNTIME_IDENTITY')
        check(after['Image']==config and ident['id']not in seen,'FULL_RUNTIME_NEW_EXACT_CONFIG');seen.add(ident['id'])
        check(receipt['status']==always['status']=='PASS'and type(receipt['waitExitCode'])is int and receipt['waitExitCode']==after['State']['ExitCode']==0 and after['State']['OOMKilled']is False and after['State']['Running']is False,'FULL_RUNTIME_EXIT')
        container_contract(after,folder,image_ref);window(after,phases[phase]);ledger(folder,ident['id'],image_ref,ident['name'])
        check(after['Config']['Entrypoint']==['python']and after['Config']['Cmd']==h['phase_command'](phase),'FULL_RUNTIME_COMMAND')
        logs=load(folder/'container-always-retrieval.json');check(logs==receipt['logs']==always['logs']and logs['status']=='PASS'and logs['exitCode']==0 and digest(folder/logs['logFile'])==logs['sha256']and(folder/logs['logFile']).stat().st_size==logs['bytes'],'FULL_RUNTIME_LOG_BYTES')
        proof=h['semantic_proof'](folder,phase);check(proof==receipt['proof']==always['proof'],'FULL_RUNTIME_PRIMARY_PROOF')
        if phase!='layout':check(proof['sourceIdentity']==expected,'FULL_RUNTIME_SOURCE_EXACT')
    folder=root/'evidence/containers/full-gate';receipt=load(folder/'EXTERNAL-RESULT.json');before=load(folder/'container-inspect.json')[0];after=load(folder/'container-inspect-after-logs.json')[0]
    check(receipt['status']=='PASS'and after['Image']==config and after['Id']not in seen,'FULL_GATE_EXECUTED_EXACT_CONFIG');seen.add(after['Id'])
    check(assess(folder,receipt,before,after,load(folder/'container-retrieval.json'),prior=True)['status']=='PASS','FULL_DRIVER_CURRENT_ASSESSMENT')
    container_contract(after,folder,image_ref);window(after,phases['gate']);ledger(folder,after['Id'],image_ref,receipt['container'])
    from full_gate_home import EXPECTED
    check(after['Config']['Entrypoint']==['python']and after['Config']['Cmd']==['-B','/evidence/full_gate_home.py',*EXPECTED],'EXPLICIT_ORIGINAL_GATE_COMMAND')
    home=home_proof(folder,h);accounting=verify_full(root)
    target=root/'evidence/addressed/targeted18';primary=load(target/'EXTERNAL-SUPPLEMENT.json');proof=load(target/'SUPPLEMENT-ALWAYS.json')
    from validation.v330_gate_accounting_v3 import actual
    check(primary['status']==proof['status']=='PASS'and proof['accounting']==actual(load(target/'results.json'),required_inventory()['targeted'],0),'SEPARATE_18_PRIMARY_PASS')
    extra=load(target/'inspect-always-after-logs.json')[0];extra_before=load(target/'inspect-always.json')[0]
    check(identity(extra)==identity(extra_before)==primary['containerIdentity']==proof['containerIdentity']and extra['Id']==primary['containerId']and extra['Name'].lstrip('/')==primary['container'],'TARGETED_PRIMARY_IDENTITY')
    check(extra['Image']==config and extra['Id']not in seen,'TARGETED_EXACT_NEW_CONFIG');seen.add(extra['Id'])
    check(type(primary['waitExitCode'])is int and primary['waitExitCode']==extra['State']['ExitCode']==0 and extra['State']['Running']is False and extra['State']['OOMKilled']is False,'TARGETED_ACTUAL_EXIT')
    container_contract(extra,target,image_ref)
    check(extra['Config']['Entrypoint']==['python']and extra['Config']['Cmd']==['-B','-c',SUPPLEMENT_CODE,json.dumps(required_inventory()['targeted'])],'TARGETED_EXACT_COMMAND')
    logs=load(target/'container-always-retrieval.json');check(logs==proof['logs']==primary['logs']and logs['status']=='PASS'and logs['exitCode']==0 and digest(target/logs['logFile'])==logs['sha256']and(target/logs['logFile']).stat().st_size==logs['bytes'],'TARGETED_LOG_BYTES')
    window(extra,phases['supplement']);ledger(target,extra['Id'],image_ref,primary['container'])
    check(load(host/'SOURCE-TWO-AFTER-VERIFY.json')==load(host/'SOURCE-TWO-POSTIDENTITY.json')==expected==source_identity(root/'source'),'FULL_HOST_SOURCE_POSTIDENTITY')
    collection=load(host/'EXTERNAL-COLLECTION.json');check(collection['status']=='PASS'and collection['errors']==[]and collection['assertionsExecuted']==0 and collection['primaryStatusesNeverRewritten']is True,'FULL_STAGE_AWARE_COLLECTION')
    check(collection['primaryPhases']=={k:v for k,v in phases.items()if k!='collect'},'COLLECT_PRIMARY_STATUSES_UNCHANGED')
    check({r['containerId']for r in collection['availableRuntime']}==seen,'COLLECT_ALL_CURRENT_RUNTIME')
    for row in collection['availableRuntime']:
        f=root/'evidence'/row['area']/row['folder'];check(row==load(f/'COLLECTION-ONLY.json')and row['status']=='PASS'and row['assertionsExecuted']==0 and digest(f/row['log'])==row['sha256']and(f/row['log']).stat().st_size==row['bytes'],'COLLECT_CURRENT_LOGS')
    return {'status':'PASS','containers':len(seen),'gate':accounting,'HOME':home,'targeted':proof['accounting'],'targetResources':'NOT_RUN'}

def final(root,h):
    bind(root,h);context(root,'final')
    try:
        check(os.environ['SEAL_OUTCOME']==os.environ['UPLOAD_OUTCOME']=='success','FULL_SEAL_UPLOAD')
        check(re.fullmatch('[0-9]+',os.environ['ARTIFACT_ID'])and re.fullmatch('[0-9a-f]{64}',os.environ['ARTIFACT_DIGEST']),'FULL_ARTIFACT_ID')
        check(all(load(root/('evidence/host/PHASE-'+n+'.json'))['status']=='PASS'for n in PHASES),'FULL_REQUIRED_PHASE_PASS')
        im=h['current_image'](root);rt=runtime_proofs(root,h,im);seal=sealed(root)
        return {'status':'PASS','scope':'Full technical Linux Gate57; target resources/deployment NOT_RUN','run':run_identity(),'ciTree':os.environ['EXPECTED_CI_TREE'],'image':im['image'],'runtime':rt,'seal':seal,'artifactId':os.environ['ARTIFACT_ID'],'artifactDigest':os.environ['ARTIFACT_DIGEST']}
    finally:
        alias=Path('/evidence');owner=root/'evidence/host/HISTORY-PATH-BINDING.json'
        if owner.is_file():
            d=load(owner)
            if d.get('createdByCurrentRun')is True and d.get('root')==str(root)and alias.is_symlink()and alias.readlink()==(root/'evidence/containers/full-gate').resolve():alias.unlink()
