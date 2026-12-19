"""Actual two-process restart over one owned DB; no copied DB or external service."""
import json,os,sqlite3,sys,tempfile,threading,urllib.request,subprocess,shutil,logging,gc
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.dont_write_bytecode=True;sys.path.insert(0,str(ROOT))

def serve(server):
    class Handler(server.Handler):
        def log_message(self,*args):pass
    service=server.ThreadingHTTPServer(('127.0.0.1',0),Handler)
    thread=threading.Thread(target=service.serve_forever,daemon=True);thread.start()
    return service,thread,f'http://127.0.0.1:{service.server_port}'

def child(stage,path=None):
    scope=os.environ.get('PQM_NOTICE_RESTART_TEMP_ROOT')
    if scope:
        owner=Path(scope).resolve()
        assert owner.name.startswith('pqm-v330-restart-owner-') and owner.is_dir()
        tempfile.tempdir=str(owner)
    if stage=='stage':
        import v330_fixture as f
        import nazk_v33 as v
        S=f.server;temp=f.TEMP
        with S.db() as con:
            f.seed(con,commit=False)
            S.establish_current_supplier_manager(con,'00123456','Іваненко Іван Іванович',observed_at='2026-12-15T12:00:00+02:00',literal_code=True)
            con.execute("INSERT INTO operational_tasks(id,task_key,task_type,supplier_code,status,priority,created_at,updated_at,source_context,document_context) VALUES(?,?,'nazk_check','00123456','new','high','2026-12-15','2026-12-15','{}','{}')",('a'*32,'restart-old-task'))
            con.commit()
            result=f.apply(con,f.source(f.cells(D='Петренко Петро Петрович',I='2026-12-16T12:00:00+02:00')))
            assert result['manager_updates']==1 and v.notice(con)['required']
    else:
        temp=Path(path).resolve();assert temp.name.startswith('pqm-v330-tests-') and temp.is_relative_to(Path(tempfile.gettempdir()).resolve())
        db=temp/'pqm_sandbox.sqlite3';assert db.is_file()
        import sandbox_runtime
        os.environ.update(sandbox_runtime.POLICY)
        os.environ.update(PQM_DATA_DIR=str(temp),PQM_DB_PATH=str(db),PQM_LOG_DIR=str(temp/'logs'),PQM_SANDBOX_LOCAL_FIXTURE='1',PQM_SANDBOX_EDR_GOOGLE='1',PQM_SANDBOX_EDR_REDIRECT_URI='https://pqm-sandbox.onrender.com/api/google-oauth/callback',PQM_SANDBOX_EDITS='1')
        if os.name=='nt':
            connect=sqlite3.connect
            def uri(database,*args,**kwargs):
                if isinstance(database,str) and database.startswith('file:') and kwargs.get('uri'):
                    raw,sep,query=database[5:].partition('?')
                    if len(raw)>2 and raw[1]==':':database=Path(raw).resolve().as_uri()+('?' + query if sep else '')
                return connect(database,*args,**kwargs)
            sqlite3.connect=uri
        import socket
        original=socket.socket.connect
        def loopback(sock,address):
            if isinstance(address,tuple) and address[0] not in ('127.0.0.1','localhost','::1'):raise RuntimeError('External network denied')
            return original(sock,address)
        socket.socket.connect=loopback
        import server as S
        S.init_db();S.init_reference_tables(S.DB_PATH);S.rebuild_operational_tasks()
    service,thread,url=serve(S)
    with S.db() as con:
        import nazk_v33 as v
        notice=v.notice(con)
        states=[list(r) for r in con.execute('SELECT id,status,resolution_code FROM operational_tasks ORDER BY id')]
    print(json.dumps({'url':url,'temp':str(temp),'notice':notice,'tasks':states}),flush=True)
    try:input()
    finally:service.shutdown();service.server_close();thread.join(10);logging.shutdown();gc.collect()
    # Parent now owns this exact transient directory until both children finish.

if len(sys.argv)>1 and sys.argv[1] in ('--stage','--resume'):
    child(sys.argv[1][2:],sys.argv[2] if len(sys.argv)>2 else None)
else:
    OUT=Path(sys.argv[1]).resolve();children=[];owned=None;report={'status':'ERROR'}
    py=os.environ.get('PQM_V330_TEST_PYTHON','D:/AI/Codex/Projects/.pqm-ui-release-venv-20261117/Scripts/python.exe' if os.name=='nt' else sys.executable)
    owner_scope=Path(tempfile.mkdtemp(prefix='pqm-v330-restart-owner-')).resolve()
    def launch(args):
        process=subprocess.Popen([py,'-B',str(Path(__file__).resolve()),*args],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,encoding='utf-8',env={**os.environ,'PYTHONIOENCODING':'utf-8','PYTHONDONTWRITEBYTECODE':'1','PQM_NOTICE_RESTART_TEMP_ROOT':str(owner_scope)})
        children.append(process);line=process.stdout.readline()
        if not line:raise RuntimeError(process.stderr.read())
        return process,json.loads(line)
    def stop(process):
        process.stdin.write('\n');process.stdin.flush();out,err=process.communicate(timeout=30)
        assert process.returncode==0 and 'Traceback' not in err,(out,err)
    def read_notice(url):
        req=urllib.request.Request(url+'/api/login',data=json.dumps({'username':'v330.admin','password':'LocalV330FixtureOnly!'}).encode(),headers={'Content-Type':'application/json'})
        with urllib.request.urlopen(req,timeout=15) as response:cookie=response.headers['Set-Cookie'].split(';')[0]
        with urllib.request.urlopen(urllib.request.Request(url+'/api/nazk-refresh-required',headers={'Cookie':cookie}),timeout=15) as response:return json.load(response)
    try:
        first,before=launch(['--stage']);owned=Path(before['temp']).resolve()
        initial=read_notice(before['url']);assert initial['required'] and initial['suppliers']==1
        stop(first)
        second,after=launch(['--resume',str(owned)])
        restarted=read_notice(after['url']);assert restarted==initial
        assert after['tasks']==before['tasks'],'Restart must not reconcile NAZK tasks'
        stop(second)
        report={'status':'PASS','actualProcesses':2,'sameOwnedDatabase':True,'noticeBefore':initial,'noticeAfter':restarted,'tasksUnchanged':True,'externalCalls':0,'temporaryRemoved':False}
    except Exception:
        import traceback
        report['traceback']=traceback.format_exc()
    finally:
        for process in children:
            if process.poll() is None:
                try:stop(process)
                except Exception:report['unfinishedChild']=process.pid
        if owned and report['status']=='PASS':
            assert all(p.poll()==0 for p in children)
            assert owned.name.startswith('pqm-v330-tests-') and owned.is_relative_to(Path(tempfile.gettempdir()).resolve())
            OUT.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
            shutil.rmtree(owned);owner_scope.rmdir();report['temporaryRemoved']=True
        else:report['preservedDiagnosticTemp']=str(owned or owner_scope)
        OUT.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(report,ensure_ascii=False));sys.exit(0 if report['status']=='PASS' else 1)
