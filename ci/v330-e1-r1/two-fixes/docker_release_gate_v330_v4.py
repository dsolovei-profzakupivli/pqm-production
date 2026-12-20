"""V33 current/historical Release Gate. Local only; no deployment/CI operations."""
from pathlib import Path
import argparse,hashlib,json,os,subprocess,sys,time
ROOT=Path(__file__).resolve().parents[1]

def sha(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()

def environment():
    allowed={'PATH','SystemRoot','SYSTEMROOT','WINDIR','COMSPEC','PATHEXT','TEMP','TMP','HOME','USERPROFILE','LOCALAPPDATA','APPDATA'}
    env={key:value for key,value in os.environ.items() if key in allowed or key.startswith('PYTHON') or key.startswith('PQM_V330_')}
    env.update(PYTHONUTF8='1',PYTHONIOENCODING='utf-8',PYTHONDONTWRITEBYTECODE='1',PQM_TEST_NETWORK_ISOLATION='1')
    return env

def validate_inputs():
    spec=json.loads((ROOT/'validation/v330_gate_input_pins.json').read_bytes())
    for name,entry in spec['files'].items():assert sha(ROOT/name)==entry['sha256'],('Input modified',name)
    assert len(spec['files'])==1379
    contract=json.loads((ROOT/'validation/v330_gate_contract_v4.json').read_bytes())
    folder=Path(os.environ.get('PQM_V330_CLOSURE') or ROOT.parent/'closure').resolve()
    assert sha(folder/'INDEX.json')==contract['closureIndexSha256'],'Closure index changed'
    index=json.loads((folder/'INDEX.json').read_bytes())
    assert sha(folder/index['bundle'])==index['bundleSha256']
    assert sha(folder/index['historyBundle']['file'])==index['historyBundle']['sha256']
    assert sha(ROOT/'tools/prozorro_eds_adapter/pnpm-lock.yaml')==contract['pnpmLockSha256']
    from validation.v330_gate_routes_v3 import validate
    validate()
    pins=json.loads((ROOT/'validation/v330_gate_predecessor_pins_v3.json').read_bytes())
    assert pins['tree']==contract['predecessorTree']
    for name,entry in pins['files'].items():assert sha(ROOT/name)==entry['sha256'],('Accepted predecessor changed',name)
    from validation.v330_gate_source_v4 import verify
    contract['verifiedCompositeSource']=verify(ROOT,os.environ['PQM_V330_VALIDATION_MANIFEST'],os.environ['PQM_V330_VALIDATION_MANIFEST_SHA256'])
    return contract,folder

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--output',required=True);parser.add_argument('--scope',choices=['all','current','regression','history','document','browser','resources','integration','acceptance'],default='all');parser.add_argument('--strict-linux',action='store_true');args=parser.parse_args()
    sys.path.insert(0,str(ROOT));sys.path.insert(0,str(ROOT/'validation'))
    output=Path(args.output).resolve();assert not output.is_relative_to(ROOT),'OUTPUT_INSIDE_SOURCE';assert not output.exists()or not any(output.iterdir()),'FRESH_OUTPUT_REQUIRED'
    output.mkdir(parents=True,exist_ok=True);contract,folder=validate_inputs();env=environment();env['PQM_V330_CLOSURE']=str(folder);env['PQM_V330_CLOSURE_INDEX_SHA256']=contract['closureIndexSha256']
    py=os.environ.get('PQM_V330_TEST_PYTHON',sys.executable);browser=os.environ.get('PQM_V330_BROWSER_PYTHON',sys.executable)
    if args.strict_linux:
        assert sys.platform.startswith('linux'),'Linux strict gate cannot pass on another OS'
        assert sys.version_info[:2]==(3,12),'Approved Python3.12 required'
        assert Path(env.get('PQM_V330_CHROMIUM','')).is_file(),'Installed explicit Chromium required'
        sys.path.insert(0,str(ROOT));from validation.v330_gate_memory import process_memory
        assert process_memory()['rss']>0
    jobs=[]
    def add(name,command,result,kind='unittest',expected=None):jobs.append(dict(name=name,command=command,result=str(result),kind=kind,expected=expected))
    if args.scope in ('all','current','integration','acceptance'):
        modules=json.loads((ROOT/'validation/v330_gate_current_ids_v3.json').read_bytes())
        for name,spec in modules.items():
            if args.scope=='acceptance'and name not in ('v330_gate_oauth_v3','v330_gate_outer_checks_v3','v330_gate_artifact_checks_v3'):continue
            if args.scope=='integration' and name not in ('test_v330_classification_integration_v2','v330_gate_classification_checks_v2'):continue
            target=output/(name+'.json');add(name,[py,'-B','validation/v330_gate_suite_v4.py',name,str(target)],target,expected=spec['ids'])
        if args.scope not in ('integration','acceptance'):add('notice-process-restart',[py,'-B','validation/v330_notice_restart.py',str(output/'restart.json')],output/'restart.json','json')
    if args.scope in ('all','regression'):
        target=output/'full-current';add('full-current-2565',[py,'-B','validation/run_local_release_v330_v4.py',str(target)],target/'results.json','regression')
    if args.scope in ('all','history'):
        catalog=json.loads((ROOT/'validation/v330_gate_history_ids.json').read_bytes())
        for name,spec in catalog.items():
            target=output/('history-'+Path(name).stem);add(name,[py,'-B','validation/v330_gate_history_runner_v4.py',name,str(target)],target/'result.json','history',spec['ids'])
    if args.scope in ('all','document'):
        target=output/'document-history.json';add('document-history-ten',[py,'-B','validation/v330_gate_document_history.py',str(target)],target,'document')
        for fault in ('empty','missing','not-executed'):
            target=output/('document-negative-'+fault+'.json');add('document-negative-'+fault,[py,'-B','validation/v330_gate_document_history.py',str(target),'--fault',fault],target,'negative',fault)
    if args.scope in ('all','browser'):
        for name in ('reader','successor'):
            target=output/('browser-'+name);file=target/('browser.json' if name=='reader' else 'browser-successor.json')
            add('browser-'+name,[browser,'-B','validation/v330_gate_browser_v4.py',name,str(target)],file,'json')
    if args.scope in ('all','resources'):
        scenarios=[('one-'+str(n),1,True,n,31069)for n in (100,500,1000,10000)]
        scenarios += [('hundred-tasks',100,True,100,31069)]
        scenarios += [(str(n)+'-'+str(reg)+'-'+str(tasks),n,tasks,n,reg)for n,reg in ((10000,31069),(10000,100000))for tasks in (False,True)]
        for name,n,tasks,pop,reg in scenarios:
            target=output/('resource-'+name+'.json');add('resource-'+name,[py,'-B','validation/v330_gate_resources_v4.py',str(target),str(n),'--population',str(pop),'--registry',str(reg),*(['--tasks']if tasks else [])],target,'resource')
        target=output/'large-preview';add('large-first-preview',[browser,'-B','validation/v330_gate_large_preview_v4.py',str(target)],target/'large-preview.json','preview')
    assert jobs,'ZERO_JOBS'
    if args.scope=='all':assert len(jobs)==57,'STANDARD_JOB_INVENTORY_CHANGED'
    source={p.relative_to(ROOT).as_posix():sha(p) for p in ROOT.rglob('*')if p.is_file() and 'node_modules' not in p.parts and not p.is_relative_to(output)}
    from validation.v330_gate_artifacts_v3 import atomic_json,persist
    planned=[{**job,'relativeResult':str(Path(job['result']).relative_to(output))}for job in jobs]
    atomic_json(output/'PLAN.json',{'schema':3,'scope':args.scope,'strictLinux':args.strict_linux,'jobs':planned,'sourceIdentity':contract['verifiedCompositeSource']})
    report={'status':'FAIL','scope':args.scope,'strictLinux':args.strict_linux,'sourceSha256':source,'sourceIdentity':contract['verifiedCompositeSource'],'jobs':[],'releaseDecision':'NO-GO; owner decision and independent target acceptance still required'}
    persist(output,report)
    try:
        if args.strict_linux and args.scope=='all':
            preflight=output/'linux-preflight'
            pre_env={**env,'PQM_V330_JOB_HOME':str(output/'preflight-state')}
            command=[py,'-B','validation/v330_gate_child_v4.py','validation/v330_lnx_preflight_v4.py','--mode','linux','--output',str(preflight)]
            with (output/'linux-preflight.log').open('wb')as log:pre=subprocess.run(command,cwd=ROOT,env=pre_env,stdout=log,stderr=subprocess.STDOUT)
            proof=json.loads((preflight/'PREFLIGHT.json').read_bytes())if (preflight/'PREFLIGHT.json').is_file()else {}
            report['linuxPreflight']=proof;persist(output,report)
            assert pre.returncode==0 and proof.get('status')=='PASS'and proof.get('actualLinux')is True,'BLOCKING_LINUX_PREFLIGHT_FAILED'
            assert proof.get('sourceIdentity')==contract['verifiedCompositeSource'],'PREFLIGHT_SOURCE_IDENTITY_MISMATCH'
        for job in jobs:
            begin=time.monotonic()
            result_path=Path(job['result']);result_path.unlink(missing_ok=True)
            job_env={**env,'PQM_V330_JOB_HOME':str(output/'job-state'/job['name'])}
            command=[job['command'][0],'-B','validation/v330_gate_child_v4.py',*job['command'][2:]]
            with (output/(job['name']+'.log')).open('wb')as log:proc=subprocess.run(command,cwd=ROOT,env=job_env,stdout=log,stderr=subprocess.STDOUT)
            path=Path(job['result']);data=json.loads(path.read_bytes())if path.is_file()else {};status='FAIL';detail=''
            from validation.v330_gate_accounting_v3 import check
            try:detail=check(job,data,proc.returncode,args.strict_linux);status='PASS'
            except Exception as error:detail=type(error).__name__+': '+str(error);status='FAIL'
            report['jobs'].append({**job,'exitCode':proc.returncode,'status':status,'seconds':time.monotonic()-begin,'detail':detail});persist(output,report);print(job['name'],status,flush=True)
        final={p.relative_to(ROOT).as_posix():sha(p) for p in ROOT.rglob('*')if p.is_file() and 'node_modules' not in p.parts and not p.is_relative_to(output)};assert source==final,'Source changed during gate'
        report.update(status='PASS'if all(x['status']=='PASS'for x in report['jobs'])else 'FAIL',sourceUnchanged=True)
    finally:
        try:
            from validation.v330_gate_source_v4 import verify
            final_identity=verify(ROOT,os.environ['PQM_V330_VALIDATION_MANIFEST'],os.environ['PQM_V330_VALIDATION_MANIFEST_SHA256'])
            assert final_identity==contract['verifiedCompositeSource'],'COMPOSITE_SOURCE_CHANGED'
            final_inventory={p.relative_to(ROOT).as_posix():sha(p)for p in ROOT.rglob('*')if p.is_file()and 'node_modules'not in p.parts and not p.is_relative_to(output)}
            assert final_inventory==source,'Source changed during gate'
            report['sourceUnchanged']=True
        except Exception as error:report.update(status='FAIL',sourceUnchanged=False,sourceGuardError=repr(error))
        persist(output,report)
    return 0 if report['status']=='PASS'else 1
if __name__=='__main__':raise SystemExit(main())
