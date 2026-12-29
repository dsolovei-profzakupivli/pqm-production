from pathlib import Path
import os,sys,tempfile,socket
sys.dont_write_bytecode=True
which=sys.argv[3] if len(sys.argv)>3 else 'v332'
C=Path('/candidate');sys.path[:0]=[str(C),str(C/'validation')]
mode=sys.argv[1];control=Path(sys.argv[2]).resolve();(control/'tmp').mkdir(parents=True)
for key in list(os.environ):
 if key.startswith(('PQM_','RENDER','GOOGLE_')) or key=='NODE_OPTIONS':os.environ.pop(key,None)
os.environ.update(PQM_R2_TEST_MODE=mode,PQM_V330_JOB_HOME=str(control),PQM_LOG_DIR=str(control/'logs'),PYTHONDONTWRITEBYTECODE='1')
tempfile.tempdir=str(control/'tmp')
native=socket.socket.connect
def loopback(sock,address):
 if isinstance(address,tuple) and address[0] not in ('127.0.0.1','localhost','::1'):raise RuntimeError('INDEPENDENT_EGRESS_DENIED')
 return native(sock,address)
socket.socket.connect=loopback
"""Owned native-mode browser fixture; egress denied by the accepted child."""
import io,json,os,sys,urllib.parse,urllib.request
os.environ['PQM_R2_TEST_MODE']=sys.argv[1]
import test_v331r2_current as t
f=t.f;S=f.server
service,thread,url=f.http_service()
h=t.Identity('test_valid_same_person_and_protected_audit');h.url=url;h.cookie=''
try:
    h.assertEqual(h.http('/api/login',{'username':'v330.admin','password':'LocalV330FixtureOnly!'})[0],200)
    import test_v332_current as current
    k=current.Current('test_F11_full_historical_coverage_targeted_no_notice_or_receipt_change');k.url=url;k.cookie=h.cookie
    terminal,cid,eid=k.legacy();cancelled=next(x['id']for x in k.tasks()if x['id']!=terminal)
    status,done=k.http('/api/operational-tasks/'+terminal+'/historical-proof',k.historical_payload(terminal,eid));h.assertEqual(status,200,done)
    h.assertEqual(k.card(cancelled)['resolution_code'],'covered_by_historical_evidence')
    h.seed(code='00123457',count=0,identity='2234567890')
    h.seed(code='00123458',count=0,identity='3344567890')
    h.seed(code='00123459',count=0,identity='4455667890')
    with S.db()as con:
        h.fact(con,'1','2025-01-02');S.nazk_v33.reconcile(con,'00123457')
        active=con.execute("SELECT id FROM operational_tasks WHERE supplier_code='00123457'").fetchone()[0]
        f.seed(con,'2981209581',sheet='ФОП');con.execute("UPDATE submissions SET supplier_code='2981209581 ',raw_json=json_set(raw_json,'$.tenderers[0].identifier.id','2981209581 ') WHERE supplier_code='2981209581'")
        con.execute("UPDATE qualifications SET raw_json=json_set(raw_json,'$.id',id,'$.submissionID',submission_id,'$.status','active','$.date','2026-12-15T12:00:00+02:00') WHERE id LIKE 'q-%'")
    for i in range(205):h.seed(code=f'{20000000+i:08}',count=0)
    for i in range(12):h.seed(code=f'{40000000+i:08}',count=0)
    with S.db() as con:
        long='ДОВГЕ БАГАТОРЯДКОВЕ НАЙМЕНУВАННЯ ПОСТАЧАЛЬНИКА ДЛЯ ПЕРЕВІРКИ КОМПОНУВАННЯ ' * 5
        con.execute("UPDATE submissions SET supplier_name=? WHERE supplier_code LIKE '20%'",(long,))
        from reg10_current import LONG_REMARKS
        changed=con.execute("UPDATE application_fields SET protocol_remarks=? WHERE submission_id IN(SELECT id FROM submissions WHERE supplier_code LIKE '20%')",(LONG_REMARKS,))
        assert changed.rowcount==205,'REG10_EXACT_OWN_REMARKS_FIXTURE'
        con.execute("UPDATE supplier_edr_profiles SET full_name=? || supplier_code WHERE supplier_code LIKE '20%'",(long,))
        for i in range(100):
            con.execute("INSERT INTO nazk_registry(source_id,full_name,sentence_date,court_case_number,raw_json) VALUES(?,?,?,'F21','{}')",('F21-'+str(i),long+f' NAZK-F21-{i:03}','2026-12-22'))
            con.execute("INSERT INTO amcu_registry(row_key,offender_code,offender_name,decision_date,raw_json) VALUES(?,?,?,'2026-12-22','{}')",('F21-'+str(i),f'{30000000+i:08}',long+f' AMCU-F21-{i:03}'))
        for i in range(40):
            con.execute("INSERT INTO frameworks(id,pretty_id,title,status,raw_json,synced_at) VALUES(?,?,?,'active','{}','2026-12-22')",('f21-'+str(i),'UA-F-F21-'+str(i),long+f' FRAME-F21-{i:03}'))
        for i in range(205):
            con.execute("UPDATE submissions SET framework_id=? WHERE supplier_code=?",('f21-'+str(i%40),f'{20000000+i:08}'))
    with S.db()as con:
        columns=[row[1]for row in con.execute('PRAGMA table_info(operational_tasks)')]
        template=dict(con.execute('SELECT * FROM operational_tasks WHERE id=?',(active,)).fetchone())
        for i in range(105):
            row={**template,'id':f'F21-task-{i:03}','task_key':f'F21-owned-{i:03}','supplier_code':f'{20000000+i:08}','supplier_name_snapshot':long+f' TASK-F21-{i:03}'}
            con.execute('INSERT INTO operational_tasks('+','.join(columns)+')VALUES('+','.join('?'for _ in columns)+')',[row[key]for key in columns])
    with S.db()as con:
        for i in range(12):
            code=f'{40000000+i:08}';name=f'ТОВ «Постачальник NORMAL-F21-{i:03}»'
            con.execute('UPDATE submissions SET supplier_name=? WHERE supplier_code=?',(name,code))
            con.execute('UPDATE supplier_edr_profiles SET full_name=? WHERE supplier_code=?',(name,code))
            row={**template,'id':f'NORMAL-F21-task-{i:03}','task_key':f'NORMAL-F21-owned-{i:03}','supplier_code':code,'supplier_name_snapshot':name}
            con.execute('INSERT INTO operational_tasks('+','.join(columns)+')VALUES('+','.join('?'for _ in columns)+')',[row[key]for key in columns])
            con.execute("INSERT INTO nazk_registry(source_id,full_name,sentence_date,raw_json)VALUES(?,?,'2026-12-22','{}')",('NORMAL-F21-'+str(i),name))
            con.execute("INSERT INTO amcu_registry(row_key,offender_code,offender_name,decision_date,raw_json)VALUES(?,?,?,'2026-12-22','{}')",('NORMAL-F21-'+str(i),code,name))
            con.execute("INSERT INTO frameworks(id,pretty_id,title,status,raw_json,synced_at)VALUES(?,?,?,'active','{}','2026-12-22')",('normal-f21-'+str(i),'UA-F-NORMAL-F21-'+str(i),name))
    S.refresh_supplier_registry_summary();f.install_transport()
    f.GOOGLE_ROWS['ЮО']=[f.cells('00123458',D=t.base.NEW,I=46378.43316988426),f.cells('00123459')]
    f.GOOGLE_ROWS['ФОП']=[f.cells('2981209581',I=45321)]
    S._google_sheet_values=lambda tab:[list(S.edr_sync_v2.HEADERS),*([] if (control/'removed').exists() else f.GOOGLE_ROWS[tab])]
    original=S.sandbox_runtime.google_open if f.MODE=='sandbox'else urllib.request.urlopen
    def upstream(request,*args,**kwargs):
        if (control/'removed').exists():f.GOOGLE_ROWS['ЮО']=[]
        url=getattr(request,'full_url',str(request));query=urllib.parse.parse_qs(urllib.parse.urlsplit(url).query)
        if url.startswith('https://sheets.googleapis.com/')and query.get('fields')==['sheets(properties(sheetId,title))']and 'ranges'not in query:
            assert request.get_method()=='GET'
            return io.BytesIO(json.dumps({'sheets':[{'properties':{'sheetId':1 if tab=='ЮО'else 2,'title':tab}}for tab in ('ЮО','ФОП')]},ensure_ascii=False).encode())
        return original(request,*args,**kwargs)
    if f.MODE=='sandbox':S.sandbox_runtime.google_open=upstream
    else:urllib.request.urlopen=upstream
    print(json.dumps({'url':url,'terminal':terminal,'cancelled':cancelled,'active':active,'apply':'00123458','category':'00123459','legacy':'2981209581 ','submission':'v330-00123459','mode':f.MODE,'temp':str(f.TEMP)},ensure_ascii=True),flush=True)
    for line in sys.stdin:
        command=line.strip()
        if command=='STOP':break
        with S.db() as con:
            if command=='notice-on':S.nazk_v33.mark_reader_manager_change(con,'00123458')
            elif command=='notice-off':S.nazk_v33.acknowledge_notice(con,S.nazk_v33.notice_snapshot(con))
            else:raise ValueError('UNKNOWN_OWN_COMMAND')
        con.close()
        print(json.dumps({'command':command,'status':'DONE'}),flush=True)
finally:
    service.shutdown();service.server_close();thread.join(10)
    if f.TEMP.exists():f.cleanup()
