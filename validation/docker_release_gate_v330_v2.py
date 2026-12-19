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
    contract=json.loads((ROOT/'validation/v330_gate_contract_v2.json').read_bytes())
    folder=Path(os.environ.get('PQM_V330_CLOSURE') or ROOT.parent/'closure').resolve()
    assert sha(folder/'INDEX.json')==contract['closureIndexSha256'],'Closure index changed'
    index=json.loads((folder/'INDEX.json').read_bytes())
    assert sha(folder/index['bundle'])==index['bundleSha256']
    assert sha(folder/index['historyBundle']['file'])==index['historyBundle']['sha256']
    assert sha(ROOT/'tools/prozorro_eds_adapter/pnpm-lock.yaml')==contract['pnpmLockSha256']
    from validation.v330_gate_routes_v2 import validate
    validate()
    pins=json.loads((ROOT/'validation/v330_gate_predecessor_pins_v2.json').read_bytes())
    assert pins['tree']==contract['predecessorTree']
    for name,entry in pins['files'].items():assert sha(ROOT/name)==entry['sha256'],('Accepted predecessor changed',name)
    return contract,folder

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--output',required=True);parser.add_argument('--scope',choices=['all','current','regression','history','document','browser','resources','integration'],default='all');parser.add_argument('--strict-linux',action='store_true');args=parser.parse_args()
    sys.path.insert(0,str(ROOT));sys.path.insert(0,str(ROOT/'validation'))
    output=Path(args.output).resolve();assert output!=ROOT and not output.is_relative_to(ROOT/'validation')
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
    if args.scope in ('all','current','integration'):
        modules=json.loads((ROOT/'validation/v330_gate_current_ids_v2.json').read_bytes())
        for name,spec in modules.items():
            if args.scope=='integration' and name not in ('test_v330_classification_integration_v2','v330_gate_classification_checks_v2'):continue
            target=output/(name+'.json');add(name,[py,'-B','validation/v330_gate_suite_v2.py',name,str(target)],target,expected=spec['ids'])
        if args.scope!='integration':add('notice-process-restart',[py,'-B','validation/v330_notice_restart.py',str(output/'restart.json')],output/'restart.json','json')
    if args.scope in ('all','regression'):
        target=output/'full-current';add('full-current-2565',[py,'-B','validation/run_local_release_v330_v2.py',str(target)],target/'results.json','regression')
    if args.scope in ('all','history'):
        catalog=json.loads((ROOT/'validation/v330_gate_history_ids.json').read_bytes())
        for name,spec in catalog.items():
            target=output/('history-'+Path(name).stem);add(name,[py,'-B','validation/v330_gate_history_runner.py',name,str(target)],target/'result.json','history',spec['ids'])
    if args.scope in ('all','document'):
        target=output/'document-history.json';add('document-history-ten',[py,'-B','validation/v330_gate_document_history.py',str(target)],target,'document')
        for fault in ('empty','missing','not-executed'):
            target=output/('document-negative-'+fault+'.json');add('document-negative-'+fault,[py,'-B','validation/v330_gate_document_history.py',str(target),'--fault',fault],target,'negative',fault)
    if args.scope in ('all','browser'):
        for name in ('reader','successor'):
            target=output/('browser-'+name);file=target/('browser.json' if name=='reader' else 'browser-successor.json')
            add('browser-'+name,[browser,'-B','validation/v330_gate_browser.py',name,str(target)],file,'json')
    if args.scope in ('all','resources'):
        scenarios=[('one-'+str(n),1,True,n,31069)for n in (100,500,1000,10000)]
        scenarios += [('hundred-tasks',100,True,100,31069)]
        scenarios += [(str(n)+'-'+str(reg)+'-'+str(tasks),n,tasks,n,reg)for n,reg in ((10000,31069),(10000,100000))for tasks in (False,True)]
        for name,n,tasks,pop,reg in scenarios:
            target=output/('resource-'+name+'.json');add('resource-'+name,[py,'-B','validation/v330_gate_resources.py',str(target),str(n),'--population',str(pop),'--registry',str(reg),*(['--tasks']if tasks else [])],target,'resource')
        target=output/'large-preview';add('large-first-preview',[browser,'-B','validation/v330_gate_large_preview.py',str(target)],target/'large-preview.json','preview')
    assert jobs,'ZERO_JOBS'
    source={p.relative_to(ROOT).as_posix():sha(p) for p in ROOT.rglob('*')if p.is_file() and 'node_modules' not in p.parts and not p.is_relative_to(output)}
    report={'status':'FAIL','scope':args.scope,'strictLinux':args.strict_linux,'sourceSha256':source,'jobs':[],'releaseDecision':'NO-GO; owner decision and independent target acceptance still required'}
    try:
        for job in jobs:
            begin=time.monotonic()
            result_path=Path(job['result']);result_path.unlink(missing_ok=True)
            with (output/(job['name']+'.log')).open('wb') as log:proc=subprocess.run(job['command'],cwd=ROOT,env=env,stdout=log,stderr=subprocess.STDOUT)
            path=Path(job['result']);data=json.loads(path.read_bytes())if path.is_file()else {};status='FAIL';detail=''
            if job['kind']=='negative':
                required={'empty':'ZERO_TESTS','missing':'CASE_INVENTORY_MISMATCH','not-executed':'EXECUTION_LOSS'}[job['expected']]
                status='PASS'if proc.returncode!=0 and data.get('status')=='FAIL'and data.get('fault')==job['expected']and required in data.get('guard','')else 'FAIL'
            elif proc.returncode==0 and data.get('status')=='PASS':
                status='PASS'
                if job['kind'] in ('unittest','history'):
                    actual=data.get('expectedIds')if job['kind']=='unittest'else data.get('ids')
                    if actual!=job['expected']or data.get('testsRun')!=len(job['expected']):status='FAIL';detail='Required test IDs/counts lost'
                    if job['kind']=='unittest':
                        from validation.v330_gate_routes_v2 import checked_result
                        try:checked_result(data,job['expected'],proc.returncode)
                        except AssertionError as error:status='FAIL';detail=str(error)
                if job['kind']=='document'and (data.get('testsRun')!=10 or not data.get('complete')):status='FAIL'
                if job['kind']=='regression':
                    if data.get('testsRun')!=2565 or not data.get('complete'):status='FAIL'
                    skips=[x for x in data.get('outcomes',[])if x['status']=='SKIP']
                    platform=[x for x in skips if 'RetiredConversion'not in x['id']]
                    if platform:status='BLOCKED';detail='Platform skips are not PASS'
                if job['kind']=='resource'and data.get('actualOfficerHTTPWrites',{}).get('status')!='PASS':status='FAIL'
                if job['kind']=='preview'and args.strict_linux and not data.get('memory',{}).get('browserAndDriverSummedRSS'):status='FAIL'
            report['jobs'].append({**job,'exitCode':proc.returncode,'status':status,'seconds':time.monotonic()-begin,'detail':detail});print(job['name'],status,flush=True)
        final={p.relative_to(ROOT).as_posix():sha(p) for p in ROOT.rglob('*')if p.is_file() and 'node_modules' not in p.parts and not p.is_relative_to(output)};assert source==final,'Source changed during gate'
        report.update(status='PASS'if all(x['status']=='PASS'for x in report['jobs'])else 'FAIL',sourceUnchanged=True)
    finally:(output/'GATE-RESULT.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    return 0 if report['status']=='PASS'else 1
if __name__=='__main__':raise SystemExit(main())
