"""Blocking addressed preflight, separate from the57 standard Gate jobs."""
from pathlib import Path
import argparse,hashlib,json,os,shutil,stat,subprocess,sys,tempfile,time
ROOT=Path(__file__).resolve().parents[1];sys.path[:0]=[str(ROOT),str(ROOT/'validation')]
from validation.v330_gate_artifacts_v3 import atomic_json

def copy_probe(output,linux):
    from validation.v330_private_staging_v4 import PrivateTree
    with tempfile.TemporaryDirectory(prefix='pqm-lnx-copy-probe-')as temp:
        base=Path(temp);root=Path(tempfile.mkdtemp(prefix='pqm-local-suite-',dir=base))
        if linux:
            source=ROOT/'validation/local_release_20260911/partial_apply_reconciliation_v2.json'
            assert stat.S_IMODE(source.stat().st_mode)==0o444,'PREFLIGHT_SOURCE_NOT_EXPECTED_0444'
        else:
            source=base/'source.json';source.write_text('{"owned":"model"}',encoding='utf-8');source.chmod(0o444)
        def snapshot(path):
            s=path.stat();return {'path':str(path),'mode':oct(stat.S_IMODE(s.st_mode)),'uid':s.st_uid,'gid':s.st_gid,'ino':s.st_ino,'dev':s.st_dev,'nlink':s.st_nlink,'sha256':hashlib.sha256(path.read_bytes()).hexdigest()}
        before=snapshot(source);private=PrivateTree(root,ROOT,('pqm-local-suite-',));dest=root/'copy.json'
        private.copy(source,dest);first=snapshot(dest);private.copy(source,dest);second=snapshot(dest)
        dest.write_bytes(b'permitted private overlay');after=snapshot(source);assert before==after
        negatives=[]
        for bad in (ROOT/'forbidden-write',base/'outside'):
            try:private.copy(source,bad)
            except AssertionError:negatives.append(str(bad))
            else:raise AssertionError('Private-copy path guard accepted foreign target')
        if linux:
            # Source /app and private tmpfs may be distinct filesystems. Build
            # the hostile shared inode wholly inside the owned private tree.
            linked=root/'linked';os.link(dest,linked)
            try:private.writable(linked)
            except AssertionError:negatives.append('actual hardlink rejected')
            else:raise AssertionError('Shared inode accepted')
            linked.unlink();link=root/'symlink';link.symlink_to(source)
            try:private.writable(link)
            except AssertionError:negatives.append('actual symlink rejected')
            else:raise AssertionError('Symlink accepted')
            link.unlink()
        report={'status':'PASS','actualLinux':linux,'sourceBefore':before,'sourceAfter':after,'destinationFirst':first,'destinationDuplicate':second,
          'sourceUntouched':True,'privateOverlay':'PASS','guardNegatives':negatives,'permissionsClass':'actual Linux UID10001 stat'if linux else 'Windows model only'}
        atomic_json(output/'copy-stat.json',report);return report

def browser_smoke(output):
    assert sys.platform.startswith('linux')and os.getuid()==10001,'ACTUAL_LINUX_UID10001_REQUIRED'
    import v330_fixture as f
    from playwright.sync_api import sync_playwright
    service=thread=None
    try:
        f.install_transport();service,thread,url=f.http_service()
        with sync_playwright()as p:
            browser=p.chromium.launch(executable_path=os.environ['PQM_V330_CHROMIUM'],headless=True)
            ctx=browser.new_context();ctx.route('**/*',lambda route:route.continue_()if route.request.url.startswith(url)else route.abort())
            response=ctx.request.post(url+'/api/login',data={'username':'v330.admin','password':'LocalV330FixtureOnly!'});assert response.status==200
            key,value=response.headers['set-cookie'].split(';')[0].split('=',1);ctx.add_cookies([{'name':key,'value':value,'url':url}])
            page=ctx.new_page();page.goto(url,wait_until='networkidle');page.wait_for_function("currentMe?.role==='admin'")
            page.screenshot(path=str(output/'startup.png'));ctx.close();browser.close()
        report={'status':'PASS','actualBrowserStartup':True,'actualLinux':True,'businessContour':'NOT_RUN; full inherited browser assertions run in standard Gate'}
        atomic_json(output/'browser-startup.json',report);return report
    finally:
        if service is not None:service.shutdown();service.server_close();thread.join(10)
        f.cleanup()

def cleanup_process_probes(output):
    from validation.v330_browser_evidence_v4 import Evidence
    rows=[]
    for name,code in [('normal',"import sys;sys.stdin.readline()"),('primary',"import sys;sys.stderr.write('controlled-primary-startup-error');sys.exit(17)"),
                      ('closed',"import sys;sys.stdin.readline()"),('timeout',"import time;time.sleep(30)")]:
        folder=output/name;folder.mkdir(parents=True)
        proc=subprocess.Popen([sys.executable,'-B','-c',code],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,encoding='utf-8')
        e=Evidence(folder,'reader');payload={'status':'PASS'}
        if name=='primary':
            proc.wait(timeout=10);message=e.capture_stderr(proc);payload={'status':'ERROR','traceback':'controlled primary: '+message}
        if name=='closed':proc.stdin.close();payload={'status':'ERROR','traceback':'controlled closed stdin primary'}
        if name=='timeout':
            native=proc.communicate
            # Only this owned synthetic probe gets a short controller deadline;
            # the inherited business/browser timeouts are untouched.
            proc.communicate=lambda *a,**kw:native(timeout=.1)
        data=e.finish({'process':proc,'results':payload})
        assert data['status']==('PASS'if name=='normal'else 'ERROR'),data
        rows.append({'probe':name,'result':data['status'],'exitCode':data['fixtureExit'],'primaryPreserved':data['primaryErrorPreserved'],'cleanupErrors':len(data['cleanupErrors'])})
    atomic_json(output/'process-probes.json',{'status':'PASS','realOwnedProcesses':True,'probes':rows});return rows

def run(output,*,linux):
    output=Path(output).resolve();output.mkdir(parents=True,exist_ok=False)
    assert not output.is_relative_to(ROOT),'PREFLIGHT_OUTPUT_IN_SOURCE'
    if linux:
        assert sys.platform.startswith('linux')and os.getuid()==10001,'ACTUAL_LINUX_UID10001_REQUIRED'
        assert not os.access(ROOT,os.W_OK),'SOURCE_MUST_BE_READONLY'
    report={'status':'FAIL','mode':'actual-linux'if linux else 'local-model','actualLinux':linux,'cases':[],'standardGateJobsExecuted':0}
    if linux:
        from validation.v330_gate_source_v4 import verify
        report['sourceIdentity']=verify(ROOT,os.environ['PQM_V330_VALIDATION_MANIFEST'],os.environ['PQM_V330_VALIDATION_MANIFEST_SHA256'])
    def job(name,script,args,result,expected):
        home=output/(name+'-state');env={**os.environ,'PQM_V330_JOB_HOME':str(home)}
        command=[sys.executable,'-B',str(ROOT/'validation/v330_gate_child_v4.py'),script,*args]
        with (output/(name+'.log')).open('wb')as log:proc=subprocess.run(command,cwd=ROOT,env=env,stdout=log,stderr=subprocess.STDOUT)
        data=json.loads(Path(result).read_bytes());assert proc.returncode==0 and data['status']=='PASS',(name,proc.returncode,data)
        if expected is not None:
            from validation.v330_gate_accounting_v3 import actual
            actual(data,expected,proc.returncode)
        report['cases'].append({'name':name,'status':'PASS','result':str(result),'actualMethods':len(expected)if expected is not None else None})
        atomic_json(output/'PREFLIGHT.json',report)
    try:
        copy_probe(output,linux);report['cases'].append({'name':'private-copy-stat','status':'PASS'})
        runtime=output/'runtime';job('runtime','validation/v330_lnx_runtime_probe_v4.py',[str(runtime)],runtime/'runtime.json',None)
        history=output/'messages';job('messages','validation/v330_gate_history_runner_v4.py',['run_v329_messages_history_v2.py',str(history)],history/'result.json',None)
        catalog=json.loads((ROOT/'validation/v330_gate_history_ids.json').read_bytes())['run_v329_messages_history_v2.py']
        from validation.v330_gate_accounting_v3 import actual
        actual(json.loads((history/'child-results.json').read_bytes()),catalog['ids'])
        assert json.loads((history/'hydrate-113.json').read_bytes())['sourceCount']==113
        ids=json.loads((ROOT/'validation/v330_gate_current_ids_v3.json').read_bytes())['test_v330_taxonomy']['ids']
        job('taxonomy','validation/v330_gate_suite_v4.py',['test_v330_taxonomy',str(output/'taxonomy.json')],output/'taxonomy.json',ids)
        http=['test_supplier_manual_classification.ManualClassificationHttpTests.test_admin_post_saves_manual_classification_through_real_http_route']
        job('taxonomy-http','validation/v330_gate_suite_v4.py',['test_v330_taxonomy',str(output/'taxonomy-http.json'),'--taxonomy-http-probe'],output/'taxonomy-http.json',http)
        sites=json.loads((output/'taxonomy.json.temp-sites.json').read_bytes())+json.loads((output/'taxonomy-http.json.temp-sites.json').read_bytes());assert len({x['line']for x in sites})==2
        cleanup_process_probes(output/'cleanup');report['cases'].append({'name':'primary-error-and-cleanup','status':'PASS'})
        if linux:
            # Separate actual browser startup; full business flow remains in57jobs.
            job('browser-startup','validation/v330_lnx_preflight_v4.py',['--browser-smoke',str(output/'browser-startup')],output/'browser-startup/browser-startup.json',None)
        else:report['linuxBrowserStartup']='NOT_RUN; local model is not Linux PASS'
        report.update(status='PASS',historicalActualMethods=21,hydratedSources=113,taxonomyActualMethods=12,extraHttpProbe=1,
                      linuxConfirmation='PASS'if linux else 'NOT_RUN')
    finally:atomic_json(output/'PREFLIGHT.json',report)
    return report

def main():
    if sys.argv[1:2]==['--browser-smoke']:
        out=Path(sys.argv[2]);out.mkdir(parents=True,exist_ok=True);browser_smoke(out);return 0
    p=argparse.ArgumentParser();p.add_argument('--mode',choices=['local','linux'],required=True);p.add_argument('--output',required=True);a=p.parse_args()
    result=run(a.output,linux=a.mode=='linux');print(json.dumps(result));return 0 if result['status']=='PASS'else 1
if __name__=='__main__':raise SystemExit(main())
