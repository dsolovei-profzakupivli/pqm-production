"""Production-mode HTTP integration on an owned disposable synthetic database."""
from pathlib import Path
import argparse,base64,csv,gc,hashlib,http.client,io,json,logging,os,secrets,sqlite3,subprocess,sys,tempfile,threading,traceback,urllib.parse
p=argparse.ArgumentParser();p.add_argument('--root',type=Path,required=True);p.add_argument('--out',type=Path,required=True);p.add_argument('--browser',action='store_true');a=p.parse_args();W=a.root.resolve();OUT=a.out.resolve();OUT.mkdir(parents=True,exist_ok=True)
sys.path[:0]=[str(W),str(W/'validation')];checks=[];secret=secrets.token_urlsafe(24);service=None;thread=None
if os.name=='nt':
 import re
 _connect=sqlite3.connect
 def compatible_connect(database,*args,**kwargs):
  if isinstance(database,str)and database.startswith('file:')and kwargs.get('uri'):
   raw,sep,query=database[5:].partition('?')
   if len(raw)>2 and raw[1]==':':database=Path(raw).resolve().as_uri()+('?' + query if sep else '')
  try:return _connect(database,*args,**kwargs)
  except sqlite3.OperationalError:
   (OUT/'sqlite-uri-error.json').write_text(json.dumps({'database':str(database),'args':str(args),'kwargs':str(kwargs)}),encoding='utf-8');raise
 sqlite3.connect=compatible_connect
def check(ok,name,**data):
 checks.append({'check':name,'status':'PASS'if ok else'FAIL',**data});(OUT/'checks.json').write_bytes((json.dumps(checks,ensure_ascii=False,indent=2,default=str)+'\n').encode())
 if not ok:raise AssertionError(name+' '+str(data))
def request(path,method='GET',body=None,role='admin'):
 headers={'Authorization':'Basic '+base64.b64encode(('fixture.'+role+':'+secret).encode()).decode()}if role else{}
 raw=json.dumps(body,ensure_ascii=False).encode()if body is not None else None
 if raw:headers['Content-Type']='application/json'
 c=http.client.HTTPConnection('127.0.0.1',service.server_port,timeout=30);c.request(method,path,raw,headers);r=c.getresponse();data=r.read();status=r.status;headers=dict(r.getheaders());c.close();return status,data,headers
def api(path,**kwargs):
 status,raw,_=request(path,**kwargs)
 try:return status,json.loads(raw)
 except Exception:raise AssertionError((path,status,raw[:500]))
def rows(raw):return list(csv.reader(io.StringIO(raw.decode('utf-8-sig'),newline='')))
try:
 with tempfile.TemporaryDirectory(prefix='pqm-production-v329-',dir=OUT)as tmp:
  data=Path(tmp);(data/'declension_overrides.csv').write_bytes((W/'config/declension_overrides.csv').read_bytes())
  os.environ.update(PQM_ENV='production',PQM_SANDBOX='0',PQM_SAFE_MODE='0',PQM_DATA_DIR=tmp,PQM_DB_PATH=str(data/'synthetic.sqlite3'),PQM_PROTOCOLS_DIR=str(data/'protocols'),PQM_LOG_DIR=str(data/'logs'),PQM_CACHE_DIR=str(data/'cache'),PQM_ENABLE_GOOGLE='0',PQM_ENABLE_SCHEDULER='0',PQM_ENABLE_PROZORRO_SCHEDULER='0',PQM_ENABLE_VIOLATION_SCHEDULER='0',PQM_ENABLE_NAZK_SCHEDULER='0',PQM_BIDS_MODE='disabled',PQM_ENABLE_BIDS_UPDATE='0',PQM_ENABLE_BROWSER='0',PYTHONDONTWRITEBYTECODE='1',PYTHONUTF8='1')
  env=os.environ.copy();env.update(PQM_ENV='local',PYTHONPATH=str(W))
  setup="import server,json;from pathlib import Path;from migrations.additive import migrate;server.init_db();server.init_reference_tables(server.DB_PATH);migrate(server.DB_PATH,json.loads((server.ROOT/'migrations/target_schema.json').read_bytes()),Path(server.DATA_DIR)/'backup');migrate(server.DB_PATH,json.loads((server.ROOT/'migrations/supplier_classification_v1.json').read_bytes()),Path(server.DATA_DIR)/'backup')"
  boot=subprocess.run([sys.executable,'-B','-c',setup],env=env,cwd=W,capture_output=True);(OUT/'fixture-bootstrap.log').write_bytes(boot.stdout+boot.stderr);check(boot.returncode==0,'synthetic schema bootstrap',exitCode=boot.returncode)
  os.environ['PQM_ENV']='web'
  import server,declension,operational_tasks,task_documents
  check(server.IS_WEB_ENV and not server.SANDBOX_MODE and not server.SAFE_MODE,'actual Production mode without Sandbox restrictions')
  from integration.safe_startup import require_current_schema
  require_current_schema(server.DB_PATH,W);check(True,'Production schema guard accepts owned fixture')
  try:require_current_schema(data/'missing.sqlite3',W)
  except RuntimeError:check(not(data/'missing.sqlite3').exists(),'missing DB guard never creates a database')
  else:check(False,'missing DB guard')
  stamp='2026-12-13T10:00:00+02:00';NAME='ТОВАРИСТВО З ОБМЕЖЕНОЮ ВІДПОВІДАЛЬНІСТЮ "ЧЕРКАСИЕНЕРГОЗБУТ"'
  with server.db()as con:
   con.execute("INSERT INTO authorized_officers(id,full_name,role,active,created_at,updated_at)VALUES(32999,'ТЕСТЕНКО ТЕСТ ТЕСТОВИЧ','УО',1,?,?)",(stamp,stamp))
   for role in ['admin','officer','viewer']:
    con.execute('INSERT INTO auth_users(username,password_hash,role,officer_id,active,created_at,updated_at,created_by)VALUES(?,?,?,?,1,?,?,?)',('fixture.'+role,server.hash_password(secret),role,32999 if role=='officer'else None,stamp,stamp,'synthetic'))
   for i in range(2):
    con.execute('INSERT INTO frameworks(id,pretty_id,dk_code,title,status,raw_json,synced_at)VALUES(?,?,?,?,?,?,?)',(f'fixture-framework-{i}',f'UA-F-2026-12-13-00000{i+1}-a',f'3019000{i}-7',f'Синтетичний відбір {i}','active',json.dumps({'qualificationPeriod':{'endDate':'2099-12-31T00:00:00Z'}}),stamp))
    con.execute('INSERT INTO framework_officers(framework_id,officer,category,synced_at)VALUES(?,?,?,?)',(f'fixture-framework-{i}','ТЕСТЕНКО ТЕСТ ТЕСТОВИЧ',f'Синтетична категорія {i}',stamp))
   codes=['00000123','00000456','00000789']+list(map(str,range(70000000,70000037)))
   for i,code in enumerate(codes):
    sid=f'fixture-{i:03d}';fid=f'fixture-framework-{i%2}';name=NAME if code=='70000000'else f'ТОВ «СИНТЕТИЧНИЙ {i}»';raw=json.dumps({'tenderers':[{'identifier':{'id':code,'legalName':name},'name':name,'legalForm':'legal_entity','address':{'countryName':'Україна','countryCode':'UA'}}]},ensure_ascii=False)
    con.execute('INSERT INTO submissions(id,framework_id,supplier_code,supplier_name,date_published,qualification_id,raw_json,synced_at)VALUES(?,?,?,?,?,?,?,?)',(sid,fid,code,name,stamp,sid,raw,stamp))
    qstatus='active'if i<3 or i%2==0 else'pending'
    con.execute('INSERT INTO qualifications(id,framework_id,submission_id,status,raw_json,synced_at)VALUES(?,?,?,?,?,?)',(sid,fid,sid,qstatus,json.dumps({'date':stamp,'status':qstatus,'id':sid,'submissionID':sid}),stamp))
    con.execute('INSERT INTO application_fields(submission_id,protocol_officer,review_officer)VALUES(?,?,?)',(sid,'ТЕСТЕНКО ТЕСТ ТЕСТОВИЧ','ТЕСТЕНКО ТЕСТ ТЕСТОВИЧ'))
    con.execute('INSERT INTO registry_contracts(id,framework_id,qualification_id,supplier_code,status,raw_json,synced_at)VALUES(?,?,?,?,?,?,?)',('rc-'+sid,fid,sid,code,'active','{}',stamp))
   for code,full,short in [('00000123','ТОВ «СИНТЕТИЧНА, ПОВНА»',''),('00000456','','ТОВ «КОРОТКА»')]:con.execute('INSERT INTO supplier_edr_profiles(supplier_code,full_name,short_name,synced_at)VALUES(?,?,?,?)',(code,full,short,stamp))
   con.execute("INSERT INTO amcu_registry(row_key,decision_no,decision_date,authority,offender_name,offender_code,court_case_no,raw_json)VALUES('fixture-amcu','SYNTHETIC-1','2026-12-01','СИНТЕТИЧНИЙ АМКУ',?,'70000000','SYNTHETIC-CASE','{}')",(NAME,))
   operational_tasks.build(con)
   task=con.execute("SELECT id FROM operational_tasks WHERE supplier_code='70000000'AND task_type='amcu_exclusion'").fetchone();TASK=task[0]if task else None
   if TASK:
    con.execute("UPDATE operational_tasks SET assigned_officer_id=32999,protocol_number='SYNTHETIC-13',protocol_date='2026-12-13',status='in_progress'WHERE id=?",(TASK,));operational_tasks.set_amcu_extract(con,TASK,'fixture-amcu','https://example.invalid/synthetic','fixture.admin')
  server.refresh_supplier_registry_summary()
  CUSTOMER='КОМУНАЛЬНЕ ПІДПРИЄМСТВО «СИНТЕТИЧНИЙ ЗАМОВНИК»'
  server.save_violation_report({'id':'fixture-appeal','violationReportID':'SYNTHETIC-APPEAL-13','status':'pending','dateCreated':stamp,'datePublished':stamp,'dateModified':stamp,'author':{'name':CUSTOMER,'identifier':{'id':'99999990','legalName':CUSTOMER}},'defendants':[{'name':NAME,'identifier':{'id':'70000000','legalName':NAME}}],'authority':{'name':'СИНТЕТИЧНИЙ АДМІНІСТРАТОР','identifier':{'id':'40996564'}},'details':{'reason':'signingRefusal','description':'Синтетичний опис. '*300,'documents':[]},'defendantPeriod':{'startDate':stamp,'endDate':'2026-12-16T10:00:00+02:00'}})
  # No Google/Prozorro/other external connection is permitted in this test process.
  import socket
  original_connect=socket.socket.connect
  def local_connect(sock,address):
   if isinstance(address,tuple)and address[0]not in ('127.0.0.1','::1','localhost'):raise RuntimeError('TEST_NETWORK_DENIED')
   return original_connect(sock,address)
  socket.socket.connect=local_connect
  class Handler(server.Handler):
   def log_message(self,*args):pass
  service=server.ThreadingHTTPServer(('127.0.0.1',0),Handler);thread=threading.Thread(target=service.serve_forever);thread.start()
  try:
   exec((Path(__file__).parent/'http_cases.py').read_text(encoding='utf-8'),globals(),locals())
   if a.browser:exec((Path(__file__).parent/'browser_cases.py').read_text(encoding='utf-8'),globals(),locals())
  finally:service.shutdown();service.server_close();thread.join(10);logging.shutdown();gc.collect()
except Exception:
 (OUT/'failure.txt').write_text(traceback.format_exc(),encoding='utf-8');raise
finally:
 (OUT/'summary.json').write_bytes((json.dumps({'PASS':sum(x['status']=='PASS'for x in checks),'FAIL':sum(x['status']=='FAIL'for x in checks),'workingDBsUsed':False,'GoogleOperations':0,'SandboxRestrictionsEnabled':False},indent=2)+'\n').encode())

