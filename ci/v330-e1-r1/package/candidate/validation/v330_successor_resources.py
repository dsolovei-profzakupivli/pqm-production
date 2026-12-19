"""Real file-SQLite/HTTP resource probe, owned data and Google GET fixture only."""
import ctypes,hashlib,json,sqlite3,statistics,sys,threading,time,urllib.request,urllib.parse
from pathlib import Path
import v330_fixture as f
import nazk_v33 as v
import reference_directories as refs
S=f.server
runtime_files=('server.py','nazk_v33.py','nazk_workflow.py','operational_tasks.py','supplier_identity.py','nazk_registry_evidence.py','reference_directories.py','google_reader_cycle.py','scheduler_runtime.py')
source_hashes={name:hashlib.sha256((f.ROOT/name).read_bytes()).hexdigest() for name in runtime_files}
OUT=Path(sys.argv[1]).resolve();N=int(sys.argv[2]);TASKS='--tasks' in sys.argv
POP=int(sys.argv[sys.argv.index('--population')+1]) if '--population' in sys.argv else N
REG=int(sys.argv[sys.argv.index('--registry')+1]) if '--registry' in sys.argv else 10000
OLD='Іваненко Іван Іванович';NEW='Петренко Петро Петрович'
stop=threading.Event();writes=[];write_errors=[];locks=[];queries=[0];udf=[0];sizes={};response_sizes={};threads=[];service=None
phase=["setup"];metrics={key:{"queries":0,"udf":0,"locks":[],"writes":[],"errors":[],"taskWrites":0,"rss":0} for key in ("setup","preview","apply","nazk","readback")}
connect=sqlite3.connect
class Memory(ctypes.Structure):
    _fields_=[('cb',ctypes.c_ulong),('faults',ctypes.c_ulong),*[(n,ctypes.c_size_t) for n in ('peak','rss','p1','p2','p3','p4','p5','p6')]]
def memory():
    if sys.platform!='win32':
        import resource
        return {'peakRSS':resource.getrusage(resource.RUSAGE_SELF).ru_maxrss*1024}
    data=Memory();data.cb=ctypes.sizeof(data)
    proc=ctypes.windll.kernel32.GetCurrentProcess;proc.restype=ctypes.c_void_p
    get=ctypes.windll.psapi.GetProcessMemoryInfo;get.argtypes=[ctypes.c_void_p,ctypes.POINTER(Memory),ctypes.c_ulong]
    assert get(proc(),ctypes.byref(data),data.cb)
    return {'peakRSS':data.peak,'rss':data.rss}
def stats(values):
    return {'count':len(values),'maxSeconds':max(values,default=0),'p95Seconds':sorted(values)[min(len(values)-1,int(len(values)*.95))] if values else None}
def writer():
    con=connect(S.DB_PATH,timeout=2)
    try:
        while not stop.wait(.025):
            begin=time.perf_counter()
            try:con.execute('INSERT INTO independent_probe VALUES(?)',(time.time(),));con.commit();metrics[phase[0]]['writes'].append(time.perf_counter()-begin)
            except sqlite3.OperationalError as exc:metrics[phase[0]]['errors'].append(str(exc));con.rollback()
    finally:con.close()
def monitor():
    while not stop.wait(.025):
        metrics[phase[0]]['rss']=max(metrics[phase[0]]['rss'],memory().get('rss',0))
        for suffix in ('','-wal','-shm'):
            try:sizes[suffix or 'main']=max(sizes.get(suffix or 'main',0),Path(str(S.DB_PATH)+suffix).stat().st_size)
            except FileNotFoundError:pass
original=S.db
def instrumented(*args,**kwargs):
    con=connect(*args,**kwargs);held=[None]
    def trace(sql):
        item=metrics[phase[0]];item['queries']+=1
        if sql.upper().startswith(('INSERT','UPDATE','DELETE')) and any(table in sql.lower() for table in ('operational_tasks','supplier_nazk_checks','nazk_v33_facts','nazk_v33_proofs')):item['taskWrites']+=1
        if sql.upper().startswith('BEGIN'):held[0]=time.perf_counter()
        if sql.upper() in ('COMMIT','ROLLBACK') and held[0] is not None:item['locks'].append(time.perf_counter()-held[0]);held[0]=None
    con.set_trace_callback(trace)
    def literal(value):metrics[phase[0]]['udf']+=1;return str(value or '')
    con.create_function('LITERAL_CODE',1,literal,deterministic=True)
    return con

def task_digest(con):
    return hashlib.sha256(json.dumps([dict(r) for r in con.execute('SELECT * FROM operational_tasks ORDER BY id')],sort_keys=True,ensure_ascii=False).encode()).hexdigest()
result={};start=time.perf_counter()
try:
    f.install_transport()
    with original() as con:
        con.execute('CREATE TABLE independent_probe(value REAL)')
        for i in range(REG):
            person=OLD if i==0 else NEW if i==1 else 'Стороння особа '+str(i)
            con.execute("INSERT INTO nazk_registry(source_id,full_name,sentence_date,raw_json)VALUES(?,?,'2025-01-01','{}')",('r-'+str(i),person))
        for i in range(POP):
            code=f'{71000000+i:08}';f.seed(con,code,commit=False)
            S.establish_current_supplier_manager(con,code,OLD,source='Google Sheets: ЮО',observed_at='2026-12-15',literal_code=True)
            if TASKS:
                sid='v330-'+code;qid='q-'+code
                con.execute('UPDATE submissions SET qualification_id=? WHERE id=?',(qid,sid))
                con.execute("INSERT INTO qualifications(id,framework_id,submission_id,status,raw_json,synced_at)VALUES(?,'v330',?,'active','{}','2026-12-17')",(qid,sid))
                con.execute("INSERT INTO registry_contracts(id,framework_id,qualification_id,supplier_code,status,raw_json,synced_at)VALUES(?,'v330',?,?,'active','{}','2026-12-17')",('rc-'+code,qid,code))
                v.reconcile(con,code)
    seed_seconds=time.perf_counter()-start
    f.GOOGLE_ROWS['ЮО']=[f.cells(f'{71000000+i:08}',D=NEW,I='2026-12-16T12:00:00.123+02:00',
        M='Примітка '+('м'*1024),N='Назва '+('н'*512),O='Скорочена '+('с'*256)) for i in range(N)]
    sqlite3.connect=instrumented
    service,thread,url=f.http_service();cookie=''
    def req(path,body=None):
        global cookie
        request=urllib.request.Request(url+path,data=json.dumps(body).encode() if body is not None else None,headers={'Content-Type':'application/json','Cookie':cookie})
        with urllib.request.urlopen(request,timeout=60) as response:
            if path=='/api/login':cookie=response.headers['Set-Cookie'].split(';')[0]
            raw=response.read();response_sizes[path]=max(response_sizes.get(path,0),len(raw));return json.loads(raw)
    req('/api/login',{'username':'v330.admin','password':'LocalV330FixtureOnly!'})
    for target in (writer,monitor):
        t=threading.Thread(target=target);t.start();threads.append(t)
    status_path='/api/supplier-edr-sync-status?sheet='+urllib.parse.quote('ЮО')+'&details=0'
    def wait():
        deadline=time.monotonic()+600
        while time.monotonic()<deadline:
            data=req(status_path)
            if data['phase'] in ('ready','completed','failed'):return data
            time.sleep(.1)
        raise TimeoutError('Resource probe deadline; no product timeout changed')
    phase[0]='preview';start=time.perf_counter();req('/api/supplier-edr-sync/preview',{'sheet':'ЮО'});preview=wait();pt=time.perf_counter()-start
    assert preview['phase']=='ready',preview
    assert 'items' not in preview
    with original() as con:
        plan=con.execute('SELECT length(CAST(plan_json AS BLOB)) FROM google_reader_current').fetchone()[0]
    checkpoint={'phase':'ready','rows':N,'population':POP,'tasks':TASKS,'registry':REG,'previewSeconds':pt,'memory':memory()}
    OUT.with_suffix('.checkpoint.json').write_text(json.dumps(checkpoint,ensure_ascii=False,indent=2),encoding='utf-8')
    with original() as con:before_tasks=task_digest(con)
    phase[0]='apply'
    start=time.perf_counter();req('/api/supplier-edr-sync',{'sheet':'ЮО','cycle_id':preview['cycle_id'],'preview_revision':preview['revision'],'confirmed':True});done=wait();at=time.perf_counter()-start
    assert done['phase']=='completed' and done['result']['successful']==N and done['result']['errors']==0,done
    assert done['result']['manager_updates']==N,done['result']
    phase[0]='readback'
    with original() as con:
        assert con.execute('SELECT COUNT(*) FROM supplier_google_receipts').fetchone()[0]==N
        assert task_digest(con)==before_tasks,'Apply changed operational tasks'
        assert v.notice(con)['suppliers']==N
    assert metrics['apply']['taskWrites']==0,metrics['apply']
    assert not metrics['apply']['errors'],metrics['apply']['errors']
    payload=[]
    for i in range(REG):
        person=OLD if i==0 else NEW if i==1 else 'Стороння Особа '+str(i)
        words=person.split()
        payload.append({'id':'r-'+str(i),'indLastNameOnOffenseMoment':words[0],
            'indFirstNameOnOffenseMoment':words[1],'indPatronymicOnOffenseMoment':words[2],
            'sentenceDate':'2025-01-01','courtCaseNumber':'resource-'+str(i)})
    upstream=json.dumps(payload,ensure_ascii=False).encode();del payload
    S.sandbox_runtime.fetch_nazk_bytes=lambda *args:upstream
    phase[0]='nazk';start=time.perf_counter();req('/api/nazk-registry/refresh',{'confirmed':True})
    deadline=time.monotonic()+600
    while True:
        with original() as con:
            state=con.execute("SELECT last_status,last_error FROM scheduler_job_state WHERE job_key='nazk_registry'").fetchone()
            lease=con.execute("SELECT 1 FROM scheduler_job_leases WHERE job_key='nazk_registry'").fetchone()
        with refs.NAZK_ACTIVE_LOCK:active=bool(refs.NAZK_ACTIVE)
        if state and state[0]!='running' and not lease and not active:break
        assert time.monotonic()<deadline,'Existing NAZK refresh timeout'
        time.sleep(.1)
    nt=time.perf_counter()-start
    assert state[0]=='ok',dict(state)
    phase[0]='readback'
    with original() as con:
        assert not v.notice(con)['required']
        cancelled=con.execute("SELECT COUNT(*) FROM operational_tasks WHERE resolution_code='manager_changed'").fetchone()[0]
        active=con.execute("SELECT COUNT(*) FROM operational_tasks WHERE task_type='nazk_check' AND status NOT IN ('completed','cancelled')").fetchone()[0]
        assert cancelled==(N if TASKS else 0),(cancelled,N)
        assert active==(POP if TASKS else 0),(active,POP)
        plans=[list(r) for r in con.execute("EXPLAIN QUERY PLAN SELECT * FROM nazk_registry WHERE NORMALIZE_NAME(full_name)='x'")]
        full_size=len(json.dumps(f.reader.status(con,'ЮО'),ensure_ascii=False).encode())
    assert source_hashes=={name:hashlib.sha256((f.ROOT/name).read_bytes()).hexdigest() for name in runtime_files},'Runtime source changed during resource probe'
    summary={name:{'sqlQueries':m['queries'],'literalUDFCalls':m['udf'],'taskWrites':m['taskWrites'],
        'transactionLocks':stats(m['locks']),'independentWrites':stats(m['writes']),
        'independentWriteErrors':m['errors'],'peakRSS':m['rss']} for name,m in metrics.items() if name in ('preview','apply','nazk')}
    result={'status':'PASS' if all(not metrics[name]['errors'] and metrics[name]['writes'] for name in ('apply','nazk')) else 'FAIL',
        'runtimeSha256':source_hashes,'rows':N,'population':POP,'dependentTasks':TASKS,'registryRows':REG,'seedSeconds':seed_seconds,
        'previewSeconds':pt,'applySeconds':at,'nazkRefreshSeconds':nt,'phases':summary,'peakMemory':memory(),'sqlitePeakBytes':sizes,
        'responseSizes':response_sizes,'fullStatusBytes':full_size,'planBytes':plan,'registryLookupExplain':plans,
        'googleCalls':f.GOOGLE_CALLS,'cancelledOldTasks':cancelled,'unfinishedTasks':active,'result':done['result']}

except Exception:
    import traceback
    result={'status':'ERROR','traceback':traceback.format_exc(),'rows':N,'population':POP,'dependentTasks':TASKS,'memory':memory()}
finally:
    stop.set()
    for t in threads:t.join(10)
    if service:service.shutdown();service.server_close();thread.join(10)
    sqlite3.connect=connect
    S.db=original
    OUT.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    f.cleanup()
print(json.dumps({k:value for k,value in result.items() if k in ('status','rows','population','previewSeconds','applySeconds','nazkRefreshSeconds','applyLiteralUDFCalls','sqlQueries','peakMemory','independentWriteErrors')},ensure_ascii=False))
sys.exit(0 if result.get('status')=='PASS' else 1)
