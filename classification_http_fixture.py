"""Owned synthetic storage and genuine shipped server/HTTP handlers; no external I/O."""
from pathlib import Path
import argparse,gc,json,logging,os,sqlite3,sys,threading
p=argparse.ArgumentParser();p.add_argument('--root',type=Path,required=True);p.add_argument('--data',type=Path,required=True);p.add_argument('--bootstrap',action='store_true');a=p.parse_args()
sys.dont_write_bytecode=True;sys.path.insert(0,str(a.root));data=a.data.resolve()
assert data.is_relative_to(Path(__import__('tempfile').gettempdir()).resolve())and data.name.startswith('pqm-supplier-card-')
# Windows-only URI compatibility already used in accepted local addressed harnesses.
if os.name=='nt':
 connect=sqlite3.connect
 def compatible(database,*args,**kw):
  if isinstance(database,str)and database.startswith('file:')and kw.get('uri'):
   raw,sep,q=database[5:].partition('?')
   if len(raw)>2 and raw[1]==':':database=Path(raw).resolve().as_uri()+('?' + q if sep else'')
  return connect(database,*args,**kw)
 sqlite3.connect=compatible
import server
if a.bootstrap:
 server.init_db();server.init_reference_tables(server.DB_PATH)
 from migrations.additive import migrate
 for name in ['target_schema.json','supplier_classification_v1.json']:
  schema=a.root/'migrations'/name
  if schema.is_file():migrate(server.DB_PATH,json.loads(schema.read_bytes()),data/'schema-bootstrap')
 stamp='2026-12-14T07:00:00+00:00';cases=[('00135390','legal_entity','UA'),('00292333',None,'UA'),('12345678','legal_entity','UA'),('0012345678','individual_entrepreneur','UA'),('1234567890','individual_entrepreneur','UA'),('DE-0009','legal_entity','DE'),('22334455','legal_entity','UA'),('99990000',None,None)]
 with server.db()as con:
  con.execute("CREATE TABLE sandbox_deployment_identity(environment TEXT,service_id TEXT,created_at TEXT)")
  con.execute("INSERT INTO sandbox_deployment_identity VALUES('sandbox','local-synthetic-fixture',?)",(stamp,))
  con.execute("INSERT INTO authorized_officers(id,full_name,role,active,created_at,updated_at)VALUES(32999,'ТЕСТОВА УО','УО',1,?,?)",(stamp,stamp))
  con.execute("INSERT INTO authorized_officers(id,full_name,role,active,created_at,updated_at)VALUES(33000,'ТЕСТОВА УО 2','УО',1,?,?)",(stamp,stamp))
  for role in ['admin','officer','viewer']:
   con.execute('INSERT INTO auth_users(username,password_hash,role,officer_id,active,created_at,updated_at,created_by)VALUES(?,?,?,?,1,?,?,?)',('fixture.'+role,server.hash_password(os.environ['PQM_FIXTURE_PASSWORD']),role,32999 if role=='admin'else 33000 if role=='officer'else None,stamp,stamp,'synthetic'))
  con.execute("INSERT INTO frameworks(id,pretty_id,dk_code,title,status,raw_json,synced_at)VALUES('fixture-framework','UA-F-SYNTHETIC','30190000-7','СИНТЕТИЧНИЙ ВІДБІР','active',?,?)",(json.dumps({'qualificationPeriod':{'endDate':'2099-12-31T00:00:00Z'}}),stamp))
  con.execute("INSERT INTO framework_officers(framework_id,officer,category,synced_at)VALUES('fixture-framework','ТЕСТОВА УО','СИНТЕТИЧНА КАТЕГОРІЯ',?)",(stamp,))
  for i,(code,form,country)in enumerate(cases):
   sid='fixture-'+str(i);name='СИНТЕТИЧНИЙ ПОСТАЧАЛЬНИК '+str(i)
   org={'identifier':{'id':code,'legalName':name},'name':name,'address':{}}
   if form:org['legalForm']=form
   if country:org['address']['countryCode']=country
   con.execute('INSERT INTO submissions(id,framework_id,supplier_code,supplier_name,date_published,qualification_id,raw_json,synced_at)VALUES(?,?,?,?,?,?,?,?)',(sid,'fixture-framework',code,name,stamp,sid,json.dumps({'tenderers':[org]},ensure_ascii=False),stamp))
   con.execute('INSERT INTO qualifications(id,framework_id,submission_id,status,raw_json,synced_at)VALUES(?,?,?,?,?,?)',(sid,'fixture-framework',sid,'active',json.dumps({'id':sid,'submissionID':sid,'date':stamp,'status':'active'}),stamp))
   con.execute('INSERT INTO application_fields(submission_id,protocol_officer,review_officer)VALUES(?,?,?)',(sid,'ТЕСТОВА УО','ТЕСТОВА УО'))
   con.execute('INSERT INTO registry_contracts(id,framework_id,qualification_id,supplier_code,status,raw_json,synced_at)VALUES(?,?,?,?,?,?,?)',('registry-'+sid,'fixture-framework',sid,code,'active','{}',stamp))
   con.execute('INSERT INTO supplier_edr_profiles(supplier_code,full_name,short_name,synced_at)VALUES(?,?,?,?)',(code,name,'СИНТЕТИЧНИЙ '+str(i),stamp))
 server.refresh_supplier_registry_summary()
 print('SYNTHETIC_SCHEMA_AND_EIGHT_SUPPLIERS_READY',flush=True)
else:
 import socket
 original_connect=socket.socket.connect
 def local_connect(sock,address):
  if isinstance(address,tuple)and address[0]not in ('127.0.0.1','::1','localhost'):raise RuntimeError('TEST_EXTERNAL_NETWORK_DENIED')
  return original_connect(sock,address)
 socket.socket.connect=local_connect
 import time
 from contextlib import contextmanager
 from urllib.parse import urlsplit,parse_qs
 stats={'classifyCalls':0,'batchCalls':0,'aliasMs':0.0,'primaryMs':0.0,'sqlCount':0,'classificationGlobalRank':0}
 original_classify=server.supplier_classification.classify
 def measured_classify(*args,**kwargs):
  stats['classifyCalls']+=1
  return original_classify(*args,**kwargs)
 server.supplier_classification.classify=measured_classify
 for attr,key in [('_alias_context','aliasMs'),('_primary_records','primaryMs')]:
  fn=getattr(server.supplier_classification,attr)
  def measured(*args,_fn=fn,_key=key,**kwargs):
   start=time.perf_counter()
   try:return _fn(*args,**kwargs)
   finally:stats[_key]+=(time.perf_counter()-start)*1000
  setattr(server.supplier_classification,attr,measured)
 original_batch=server.supplier_classification.build_index
 def measured_batch(*args,**kwargs):
  stats['batchCalls']+=1
  return original_batch(*args,**kwargs)
 server.supplier_classification.build_index=measured_batch
 original_db=server.db
 @contextmanager
 def measured_db():
  with original_db()as con:
   def trace(sql):
    stats['sqlCount']+=1
    if 'ROW_NUMBER() OVER(PARTITION BY supplier_code' in sql:stats['classificationGlobalRank']+=1
   con.set_trace_callback(trace)
   try:yield con
   finally:con.set_trace_callback(None)
 server.db=measured_db
 class Handler(server.Handler):
  def log_message(self,*args):pass
  def do_GET(self):
   parsed=urlsplit(self.path)
   if parsed.path=='/diag/integration-projection':
    with server.db()as con:value=server.supplier_registry_integration.eligible_full_registry(con)
    return self.send_json(value)
   if parsed.path=='/diag/classification-stats':return self.send_json(dict(stats))
   if parsed.path=='/diag/reset-classification-stats':
    for key in stats:stats[key]=0
    if parse_qs(parsed.query).get('cold')==['1']:server.supplier_classification._CACHE['records'].clear()
    return self.send_json({'reset':True})
   return super().do_GET()
 service=server.ThreadingHTTPServer(('127.0.0.1',0),Handler)
 thread=threading.Thread(target=service.serve_forever);thread.start()
 (data/'ready.json').write_text(json.dumps({'port':service.server_port,'sandboxMode':server.SANDBOX_MODE,'safeMode':server.SAFE_MODE,'db':str(server.DB_PATH),'root':str(server.ROOT)}),encoding='utf-8')
 try:assert sys.stdin.readline().strip()=='stop'
 finally:service.shutdown();service.server_close();thread.join(10)
logging.shutdown();gc.collect()
