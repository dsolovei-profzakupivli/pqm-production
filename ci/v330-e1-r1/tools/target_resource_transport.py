"""CI-only constructor/profile transport; frozen child/resource/backend scripts run intact."""
from pathlib import Path
import argparse,builtins,hashlib,json,os,runpy,sys,time,traceback
OUT=Path('/evidence');APP=Path('/app');SHA='d040a17024c804d0b6ec3d5e2e2ab6b8b31ded947fa053133b0f33af44ce355c'
def check(ok,why):
    if not ok:raise ValueError(why)
def save(name,data):
    p=OUT/name;q=p.with_name(p.name+'.writing');q.write_text(json.dumps(data,indent=2)+'\n',encoding='utf-8');os.replace(q,p)
def source():
    manifest=Path('/gate-provenance/VALIDATION-MANIFEST.json');raw=manifest.read_bytes();check(hashlib.sha256(raw).hexdigest()==SHA,'TARGET_MANIFEST_PIN')
    data=json.loads(raw);row=next(r for r in data['validation']['files']if r['path']=='validation/v330_gate_source_v4.py');check(hashlib.sha256((APP/row['path']).read_bytes()).hexdigest()==row['sha256'],'TARGET_VERIFIER_PIN')
    sys.path[:0]=[str(APP),str(APP/'validation')]
    from validation.v330_gate_source_v4 import verify
    return verify(APP,manifest,SHA)
def snapshot_source():
    data=json.loads(Path('/gate-provenance/VALIDATION-MANIFEST.json').read_bytes());rows=[]
    for r in data['product']['files']+data['validation']['files']:
        p=APP/r['path'];st=p.lstat();rows.append({'path':r['path'],'sha256':hashlib.sha256(p.read_bytes()).hexdigest(),'bytes':st.st_size,'uid':st.st_uid,'gid':st.st_gid,'mode':oct(st.st_mode&0o777),'symlink':p.is_symlink()})
    return rows
def hold(code):
    end=time.monotonic()+120
    while not(OUT/'HOST-CAPTURED.json').is_file():
        if time.monotonic()>end:save('HOST-CAPTURE-TIMEOUT.json',{'status':'FAIL','primaryExitCode':code});return code or 1
        time.sleep(.05)
    return code
def install_fixture_binding(mode,context):
    native=builtins.__import__;wired=[]
    def imported(name,globals=None,locals=None,fromlist=(),level=0):
        if name=='v330_fixture'and name not in sys.modules:os.environ['PQM_TCP_BACKLOG']='128'
        module=native(name,globals,locals,fromlist,level)
        if name=='v330_fixture'and not wired:
            f=sys.modules['v330_fixture'];S=f.server;klass=S.ExclusiveThreadingHTTPServer;original=S.ThreadingHTTPServer
            check(klass.request_queue_size==128 and issubclass(klass,original),'SHIPPED_SERVER_BACKLOG128')
            def factory(*args,**kwargs):
                service=klass(*args,**kwargs)
                save('SERVER-PROFILE.json',{'status':'PASS','pid':os.getpid(),'uid':os.getuid(),'gid':os.getgid(),'class':type(service).__module__+'.'+type(service).__name__,'mro':[c.__module__+'.'+c.__name__ for c in type(service).__mro__],'requestQueueSize':service.request_queue_size,'socket':list(service.server_address),'accepting':service.socket.getsockopt(__import__('socket').SOL_SOCKET,__import__('socket').SO_ACCEPTCONN),'serverSourceSHA256':hashlib.sha256((APP/'server.py').read_bytes()).hexdigest(),'threadsAtListen':__import__('threading').active_count(),'context':context,'constructorOnlyBinding':True,'methodsChanged':False})
                return service
            S.ThreadingHTTPServer=factory;wired.append((S,original))
            if mode=='preview-backend':
                # Exact REG seed SQL/shape from the accepted native resource probe, before measurement.
                with S.db()as con:
                    for i in range(50000):
                        person='Іваненко Іван Іванович'if i==0 else'Петренко Петро Петрович'if i==1 else'Стороння особа '+str(i)
                        con.execute("INSERT INTO nazk_registry(source_id,full_name,sentence_date,raw_json)VALUES(?,?,'2025-01-01','{}')",('r-'+str(i),person))
                save('BROWSER-REGISTRY-SETUP.json',{'status':'PASS','registryRows':50000,'rows':10000,'tasks':False,'measurementStarted':False,'SQLSource':'unchanged accepted REG seed statement'})
        return module
    builtins.__import__=imported
    def restore():
        builtins.__import__=native
        for S,original in wired:S.ThreadingHTTPServer=original
    return restore
def main():
    p=argparse.ArgumentParser();p.add_argument('mode',choices=['resource','preview-backend']);a=p.parse_args();ctx=json.loads((OUT/'CONTEXT.json').read_bytes());check(sys.platform.startswith('linux')and os.getuid()==os.getgid()==10001 and os.getpid()==1,'TARGET_LINUX_UID10001_PID1');check(Path.cwd()==APP,'TARGET_CWD_APP')
    check(ctx['role']=='backend'and ctx['case']['rows']==10000 and ctx['case']['registry']in(31069,50000),'TARGET_CONTEXT_CASE')
    before=source();save('SOURCE-BEFORE.json',before);code=1;failure=None;restore=install_fixture_binding(a.mode,ctx)
    case=ctx['case'];jobhome=OUT/'job-state';os.environ['PQM_V330_JOB_HOME']=str(jobhome)
    script='validation/v330_gate_resources_v4.py'if a.mode=='resource'else'validation/v330_gate_linux_backend.py'
    args=[str(OUT/(case['id']+'.json')),'10000','--population','10000','--registry',str(case['registry']),*(['--tasks']if case['tasks']else[])]if a.mode=='resource'else['--rows','10000','--port','8787']
    try:
        sys.argv=[str(APP/'validation/v330_gate_child_v4.py'),script,*args]
        try:runpy.run_path(str(APP/'validation/v330_gate_child_v4.py'),run_name='__main__');code=0
        except SystemExit as e:code=0 if e.code is None else e.code if type(e.code)is int else 1
    except BaseException as e:failure=type(e).__name__+': '+str(e);traceback.print_exc();code=1
    finally:
        restore()
        try:after=source();save('SOURCE-AFTER.json',after);check(after==before,'TARGET_SOURCE_UNCHANGED');save('SOURCE-INVENTORY-AFTER.json',snapshot_source())
        except BaseException as e:failure=failure or repr(e);code=code or 1
        save('TRANSPORT-RESULT.json',{'status':'PASS'if code==0 else'FAIL','context':ctx,'pid':os.getpid(),'uid':os.getuid(),'gid':os.getgid(),'nativeScript':script,'nativeArgs':args,'nativeExitCode':code,'primaryError':failure,'observerChanged':False,'sourceRewrite':False,'holdOutsideMeasuredWorkload':True,'finishedAt':time.time()})
    return hold(code)
if __name__=='__main__':raise SystemExit(main())
