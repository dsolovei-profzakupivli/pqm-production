"""Owned synthetic SQLite + shipped HTTP server. No operational data or egress."""
import gc,json,logging,os,socket,sqlite3,sys,tempfile,threading,shutil
from contextlib import closing
from pathlib import Path

ROOT=Path('/candidate')
sys.path.insert(0,str(ROOT));sys.dont_write_bytecode=True
TEMP=Path(tempfile.mkdtemp(prefix='pqm-v330-tests-'))
MODE=os.environ.get('PQM_R2_TEST_MODE','sandbox')
assert MODE in {'sandbox','production'}
import sandbox_runtime
if MODE=='sandbox':os.environ.update(sandbox_runtime.POLICY)
else:
    for key in list(os.environ):
        if key.startswith(('PQM_SANDBOX','PQM_GOOGLE','GOOGLE_')):os.environ.pop(key,None)
    os.environ.update(PQM_ENV='web',PQM_SANDBOX='0',PQM_SAFE_MODE='0',PQM_AUTH_ENABLED='1',PQM_LOCAL_ROLE_IMPERSONATION='0',PQM_GOOGLE_EDR_ENABLED='1',PQM_ENABLE_GOOGLE='1')
os.environ.update(PQM_DATA_DIR=str(TEMP),PQM_DB_PATH=str(TEMP/'pqm_sandbox.sqlite3'),PQM_LOG_DIR=str(TEMP/'logs'),PQM_SANDBOX_LOCAL_FIXTURE='1',PQM_SANDBOX_EDR_GOOGLE='1',PQM_SANDBOX_EDR_REDIRECT_URI='https://pqm-sandbox.onrender.com/api/google-oauth/callback',PQM_SANDBOX_EDITS='1')
if os.name=='nt':
    original_sql_connect=sqlite3.connect
    def windows_uri(database,*args,**kwargs):
        if isinstance(database,str) and database.startswith('file:') and kwargs.get('uri'):
            raw,sep,query=database[5:].partition('?')
            if len(raw)>2 and raw[1]==':':database=Path(raw).resolve().as_uri()+('?' + query if sep else '')
        return original_sql_connect(database,*args,**kwargs)
    sqlite3.connect=windows_uri
if MODE=='production':
    os.environ.update(PQM_SANDBOX='0',PQM_SAFE_MODE='0',PQM_GOOGLE_OAUTH_DIR=str(TEMP/'owned_oauth'))
import server
if MODE=='production':
    # Test-owned configured source; no actual credentials or destination IDs.
    server.SUPPLIER_EDR_SHEET_ID='OWN-R2-PRODUCTION-ONLY'
    server.google_edr_effective_enabled=lambda:True
import google_reader_cycle as reader
UPGRADE_SOURCE=None
upgrade=os.environ.get('PQM_V330_R2_UPGRADE_DATABASE')
if upgrade:
    original=Path(upgrade).resolve(strict=True)
    owners=Path(os.environ['PQM_V330_R2_OWNER_EVIDENCE'])
    assert any(Path(json.loads(p.read_bytes())['database']).resolve()==original
               and json.loads(p.read_bytes()).get('syntheticOnly') is True
               for p in owners.glob('upgrade-owner-*.json')), 'NOT_OWN_UPGRADE_FIXTURE'
    with closing(sqlite3.connect(original.as_uri()+'?mode=ro',uri=True))as old:
        with closing(sqlite3.connect(server.DB_PATH))as own:old.backup(own)
    UPGRADE_SOURCE=str(original)
server.init_db();server.init_reference_tables(server.DB_PATH)
with server.db() as con:
    con.execute('CREATE TABLE sandbox_deployment_identity(environment TEXT,service_id TEXT,created_at TEXT)')
    con.execute("INSERT INTO sandbox_deployment_identity VALUES('sandbox','local-synthetic-fixture','2026-12-17')")
    con.execute("INSERT INTO authorized_officers(id,full_name,role,active,created_at,updated_at) VALUES(33000,'ТЕСТОВА УО','УО',1,'2026-12-17','2026-12-17')")
    con.execute("INSERT INTO authorized_officers(id,full_name,role,active,created_at,updated_at) VALUES(33001,'ТЕСТОВА УО 2','УО',1,'2026-12-17','2026-12-17')")
    for role in ('admin','officer','viewer'):
        con.execute('INSERT INTO auth_users(username,password_hash,role,officer_id,active,created_at,updated_at,created_by)VALUES(?,?,?,?,1,?,?,?)',('v330.'+role,server.hash_password('LocalV330FixtureOnly!'),role,33000 if role=='admin' else 33001 if role=='officer' else None,'2026-12-17','2026-12-17','synthetic'))
    con.execute("INSERT INTO frameworks(id,pretty_id,status,raw_json,synced_at) VALUES('v330','UA-F-SYNTHETIC','active','{}','2026-12-17')")

original_socket_connect=socket.socket.connect
def loopback_only(sock,address):
    if isinstance(address,tuple) and address[0] not in ('127.0.0.1','::1','localhost'):raise RuntimeError('V330_EXTERNAL_NETWORK_DENIED')
    return original_socket_connect(sock,address)
socket.socket.connect=loopback_only

CALLBACKS={key:(lambda *args,_fn=fn:_fn(*args,literal_code=True)) for key,fn in {
 'sync':server.sync_current_supplier_manager,'enrich':server.enrich_current_supplier_manager,
 'establish':server.establish_current_supplier_manager,'reestablish':server.reestablish_current_supplier_manager,
 'refresh':server.refresh_current_submission_nazk_controls,'reconcile':server.reconcile_supplier_nazk_after_edr_manager_change}.items()}

def memory():
    con=sqlite3.connect(':memory:');con.row_factory=sqlite3.Row
    with server.db() as base:base.backup(con)
    con.create_function('DIGITS',1,server.edr_sync_v2.normalize_code,deterministic=True)
    con.create_function('LITERAL_CODE',1,lambda v:str(v or ''),deterministic=True)
    con.create_function('NORMALIZE_NAME',1,server.normalize_manager_name,deterministic=True)
    return con

def seed(con,code='00123456',sheet='ЮО',*,commit=True,**values):
    fields={'full_name':'СИНТЕТИЧНИЙ ПОСТАЧАЛЬНИК','short_name':'ТЕСТ','manager_name':'Іваненко Іван Іванович','edr_status':'Зареєстровано','edr_checked_at':'2026-12-15T12:00:00+02:00','edr_officer':'ТЕСТОВА УО','synced_at':'2026-12-15','last_google_received_at':'2026-12-15T13:00:00+02:00',**values}
    con.execute('INSERT INTO supplier_edr_profiles(supplier_code,'+','.join(fields)+') VALUES('+','.join('?' for _ in range(len(fields)+1))+')',(code,*fields.values()))
    org={'identifier':{'id':code,'legalName':fields['full_name']},'name':fields['full_name'],'legalForm':'individual_entrepreneur' if sheet=='ФОП' else 'legal_entity','address':{'countryCode':'UA'}}
    con.execute('INSERT INTO submissions(id,framework_id,supplier_code,supplier_name,date_published,raw_json,synced_at)VALUES(?,?,?,?,?,?,?)',('v330-'+code,'v330',code,fields['full_name'],'2026-12-15',json.dumps({'tenderers':[org]},ensure_ascii=False),'2026-12-15'))
    if commit:con.commit()

def cells(code='00123456',**values):
    base={'B':code,'D':'Іваненко Іван Іванович','E':'Зареєстровано','I':'2026-12-15T12:00:00+02:00','L':'ТЕСТОВА УО','N':'СИНТЕТИЧНИЙ ПОСТАЧАЛЬНИК','O':'ТЕСТ',**values}
    return [base.get(chr(65+i),'') for i in range(15)]

def source(*rows,sheet='ЮО',opposite=()):
    return {'sheet':sheet,'headers':list(server.edr_sync_v2.HEADERS),'complete':True,'opposite_complete':True,'opposite_codes':list(opposite),'rows':[{'row':i+2,'values':row,'url':f'https://docs.google.com/spreadsheets/d/synthetic/edit#gid=1&range=B{i+2}'} for i,row in enumerate(rows)]}

def ready(con,src):
    selected=src['sheet'];cycle=reader.begin(con,selected,'v330.admin');con.commit()
    reader.prepare(con,selected,cycle,src);con.commit()
    state=reader.status(con,selected);return cycle,state

def apply(con,src,changed_source=None,callbacks=None):
    cycle,state=ready(con,src)
    reader.claim(con,src['sheet'],cycle,state['revision'],'v330.admin');con.commit()
    return reader.execute(con,src['sheet'],cycle,changed_source or src,callbacks or CALLBACKS)

def http_service():
    class Handler(server.Handler):
        def log_message(self,*args):pass
    service=server.ThreadingHTTPServer(('127.0.0.1',0),Handler)
    thread=threading.Thread(target=service.serve_forever,daemon=True);thread.start()
    return service,thread,f'http://127.0.0.1:{service.server_port}'

GOOGLE_ROWS={'ФОП':[],'ЮО':[]};GOOGLE_CALLS=[];GOOGLE_FAILURE=None
def install_transport():
    """Replace only OAuth/network boundary; API handlers and planner remain shipped."""
    import io,urllib.parse
    server._google_access_token=lambda:'synthetic-not-a-real-token'
    server.google_oauth_status=lambda:{'enabled':True,'configured':True,'authorized':True,'client_state':'configured','token_state':'connected','message':'Ізольований локальний OAuth fixture'}
    def grid_read(request,timeout=None):
        assert request.get_method()=='GET' and request.full_url.startswith('https://sheets.googleapis.com/v4/spreadsheets/'+server.SUPPLIER_EDR_SHEET_ID+'?')
        params=urllib.parse.parse_qs(urllib.parse.urlsplit(request.full_url).query);area=params['ranges'][0]
        selected=area.split("'")[1];codes_only=area.endswith('!B:B');GOOGLE_CALLS.append({'method':request.get_method(),'sheet':selected,'range':'B:B' if codes_only else 'A:O'})
        if GOOGLE_FAILURE:raise RuntimeError(GOOGLE_FAILURE)
        rows=[list(server.edr_sync_v2.HEADERS),*GOOGLE_ROWS[selected]]
        data=[]
        for row in rows:
            values=[]
            for value in ([row[1]] if codes_only else row):
                effective={'numberValue':value} if type(value) in (int,float) else {'stringValue':str(value)}
                values.append({'formattedValue':str(value),'effectiveValue':effective})
            data.append({'values':values})
        body={'properties':{'timeZone':'Europe/Kyiv'},'sheets':[{'properties':{'title':selected,'sheetId':1 if selected=='ЮО' else 2},'data':[{'startRow':0,'startColumn':1 if codes_only else 0,'rowData':data}]}]}
        return io.BytesIO(json.dumps(body,ensure_ascii=False).encode())
    if MODE=='sandbox':sandbox_runtime.google_open=grid_read
    else:
        import urllib.request
        original_open=urllib.request.urlopen
        def isolated_open(request,*args,**kwargs):
            url=getattr(request,'full_url',str(request))
            if url.startswith('https://sheets.googleapis.com/'):
                return grid_read(request,*args,**kwargs)
            if not url.startswith(('http://127.0.0.1:','http://localhost:')):
                raise RuntimeError('R2_EXTERNAL_NETWORK_DENIED')
            return original_open(request,*args,**kwargs)
        urllib.request.urlopen=isolated_open

def cleanup():
    logging.shutdown();gc.collect()
    home=Path(os.environ['PQM_V330_JOB_HOME']).resolve()
    assert not home.is_relative_to(ROOT)
    if (TEMP/'logs').exists():shutil.copytree(TEMP/'logs',home/'fixture-logs')
    assert TEMP.name.startswith('pqm-v330-tests-') and TEMP.resolve().is_relative_to(Path(tempfile.gettempdir()).resolve())
    shutil.rmtree(TEMP)
