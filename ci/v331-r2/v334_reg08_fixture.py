"""Existing R2 owned fixture, full frozen handlers; bounded local stdio controls."""
from pathlib import Path
import http.cookiejar,http.server,json,mimetypes,os,shutil,sys,threading,traceback,urllib.request,urllib.error,urllib.parse
import r2_runtime as R
from v334_reg08_common import H,load,sha,module,kernel,channel_frame,compatibility_inputs
O=Path(os.environ['ACCEPT_OUTPUT']);mode,group=sys.argv[1:3]
nonce=os.environ['REG08_CHANNEL_NONCE'];sequence=0;operation='ready'
assert group in ('edr-legacy','edr-ui','edr-units','edr-data02','edr-wal','edr-cache','edr-perf-old','edr-perf-new','http485','http-negative18','browser59','rule-ui11','REG14-12','compatibility11','document-consumer-synthetic')
assert O.is_absolute() and O.is_relative_to('/evidence/gate') and not O.is_symlink()
from r2_job_context import transport_bindings
transport_bindings();R.source()
if group=='edr-perf-old':
 from v334_edr_performance import install_baseline
 install_baseline()
f=R.fixture(mode);S=f.server
edr_bench=None
edr_control={'mode':'pass','entered':threading.Event(),'released':threading.Event(),'count':0,'payload':None}
events=[];state={'compatibility':False};service=None;thread=None
def emit(d):
 d['_channel']=channel_frame(nonce,sequence,operation,os.getpid(),mode,group,R.CFG['frozenSource'],os.environ['R2_EXECUTION_SHA'])
 print('REG08 '+json.dumps(d,ensure_ascii=False,default=str),flush=True)
def persist(n,d):R.save(O/n,d)
class Handler(S.Handler):
 def log_message(self,*args):pass
 def read_json(self):
  data=super().read_json();self.reg08_request=data
  if group=='edr-ui'and self.path.split('?')[0]=='/api/supplier-edr-export':
   edr_control['payload']=data;events.append({'event':'actual-edr-request','mode':edr_control['mode'],'payload':data})
  return data
 def send_json(self,data,status=200):
  if self.path.startswith('/api/'):
   events.append({'method':self.command,'path':self.path,'status':status,'request':getattr(self,'reg08_request',None),'response':data})
  return super().send_json(data,status)
 def send_file(self,path,content_type,filename):
  p=Path(path);assert p.resolve().is_relative_to(Path(S.DB_PATH).parent.resolve()),'REG08_DOWNLOAD_OWN_FIXTURE'
  events.append({'method':self.command,'path':self.path,'status':200,'downloadSHA256':sha(p),'downloadBytes':p.stat().st_size,'contentType':content_type})
  return super().send_file(path,content_type,filename)
 def do_POST(self):
  if group=='edr-ui'and self.path.split('?')[0]=='/api/supplier-edr-export':
   edr_control['count']+=1;edr_control['entered'].set()
   if edr_control['mode']=='hold':assert edr_control['released'].wait(12),'EDR_UI_HOLD_EXPIRED'
   if edr_control['mode']=='503':self.read_json();return self.send_json({'error':'Синтетична помилка експорту'},503)
   if edr_control['mode']=='disconnect':
    import socket
    self.read_json();self.connection.shutdown(socket.SHUT_RDWR);self.connection.close();return
  return super().do_POST()
 def _do_GET(self):
  u=urllib.parse.urlsplit(self.path);name=u.path.lstrip('/') or 'index.html'
  if name=='index.html':
   raw=S.pqm_startup.guard(S.pqm_static.version_html((R.C/name).read_bytes()))
   self.send_response(200);self.send_header('Content-Type','text/html; charset=utf-8');self.send_header('Content-Length',str(len(raw)));self.end_headers();self.wfile.write(raw);return
  if state['compatibility'] and name=='declension_ui.js':
   p=H/'reg0814/compatibility'/name;raw=p.read_bytes()
   events.append({'method':'GET','path':self.path,'status':200,'asset':name,'assetSHA256':sha(p),'assetBytes':len(raw),'compatibility':True})
   self.send_response(200);self.send_header('Content-Type','application/javascript');self.send_header('Content-Length',str(len(raw)));self.end_headers();self.wfile.write(raw);return
  return super()._do_GET()
def client(role):
 jar=http.cookiejar.CookieJar();opener=urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))
 def call(path,method='GET',data=None):
  headers={'Content-Type':'application/json'}
  if list(jar):headers['Cookie']='; '.join(x.name+'='+x.value for x in jar)
  request=urllib.request.Request(url+path,data=None if data is None else json.dumps(data).encode(),method=method,headers=headers)
  try:
   with opener.open(request,timeout=30 if group=='document-consumer-synthetic'else 20)as response:code=response.status;raw=response.read();kind=response.headers.get('Content-Type','')
  except urllib.error.HTTPError as error:code=error.code;raw=error.read();kind=error.headers.get('Content-Type','')
  return code,json.loads(raw) if 'json'in kind else raw
 assert call('/api/login','POST',{'username':'v330.'+role,'password':'LocalV330FixtureOnly!'})[0]==200
 return call
try:
 f.install_transport();S.ensure_runtime_templates()
 import declension_store as ds
 initialization=S.DECLENSION_STORE.initialize_empty()
 assert initialization['already_applied'] is True
 assert len(S.DECLENSION_STORE.list_rules()['rules'])==31
 if group in ('browser59','rule-ui11','REG14-12','compatibility11'):
  with S.db()as c:
   c.execute("INSERT INTO violation_reports(id,report_id,author_name,author_code,defendant_name,defendant_code,reason,raw_json,synced_at)VALUES(?,?,?,?,?,?,?,?,?)",('reg08-source','UA-D-2099-01-01-999999','ДЕМО ЦЕНТР ЗАМОВНИКА','00001234','ТОВ «СИНТЕТИЧНИЙ ПОСТАЧАЛЬНИК»','00005678','signingRefusal','{}','2099-01-01'))
   c.execute("INSERT INTO violation_report_reviews(report_id,internal_decision,customer_verified_full_name,customer_verified_short_name,review_notes,updated_at)VALUES(?,?,?,?,?,?)",('reg08-source','decline','ДЕМО ЦЕНТР ЗАМОВНИКА','ДЕМО ЦЕНТР','ПОЧАТКОВА ПРИМІТКА','2099-01-01'))
   c.execute('UPDATE violation_reports SET authority_code=? WHERE id=?',(S.ORGANIZER_EDRPOU,'reg08-source'))
 if group=='edr-ui':
  from v334_edr_performance import product_module
  with S.db()as con:product_module().seed_population(con,0,120,mode)
 if group.startswith('edr-perf-'):
  from v334_edr_performance import Bench
  edr_bench=Bench(S,mode,group.rsplit('-',1)[1],O)
 versions=S.pqm_static.versions
 S.pqm_static.versions=lambda:load(H/'reg0814/compatibility/pqm-public-assets.json') if state['compatibility'] else versions()
 service=http.server.ThreadingHTTPServer(('127.0.0.1',0),Handler);thread=threading.Thread(target=service.serve_forever,daemon=True);thread.start();url='http://127.0.0.1:'+str(service.server_port)
 clients={r:client(r) for r in ('admin','officer','viewer')}
 actual_backend={}
 if group.startswith('edr-perf-'):
  for name in('server','edr_sync_v2'):
   mod=sys.modules[name];actual_backend[name]=getattr(mod,'__edr_baseline_SHA256__',sha(R.C/(name+'.py')))
 ready={'ready':True,'mode':mode,'group':group,'url':url,'PID':os.getpid(),'kernel':kernel(os.getpid()),'DB':str(S.DB_PATH),'realm':S.DECLENSION_STORE.realm,'initialization':initialization,'source':R.source(),'fixtureModuleSHA256':sha(Path(f.__file__))}
 if group.startswith('edr-perf-'):ready['actualBackend']=actual_backend
 emit(ready);persist('READY.json',ready)
 for line in sys.stdin:
  req=json.loads(line);op=req['op'];assert req['nonce']==nonce and type(req['sequence'])is int and req['sequence']==sequence+1,'REG08_REQUEST_CHANNEL'
  sequence=req['sequence'];operation=op
  if op=='close':emit({'closing':True});break
  if op=='events':emit({'events':events});continue
  if group.startswith('edr-perf-'):emit(edr_bench.rpc(op));continue
  if group in('edr-units','edr-data02','edr-wal','edr-cache','edr-legacy')and op=='edr-controls':
   from v334_edr_performance import controls
   emit({'result':controls(f,mode,group,O)});continue
  if group=='edr-ui':
   if op.startswith('edr-arm-'):
    kind=op[len('edr-arm-'):];assert kind in('pass','hold','503','disconnect')
    edr_control.update(mode=kind,count=0,payload=None);edr_control['entered'].clear();edr_control['released'].clear();emit({'armed':kind});continue
   if op=='edr-started':emit({'started':edr_control['entered'].wait(3)});continue
   if op=='edr-release':edr_control['released'].set();emit({'released':True});continue
   if op=='edr-count':emit({'count':edr_control['count']});continue
   if op=='edr-payload':emit({'payload':edr_control['payload']});continue
  if op=='switch-compat':spec=compatibility_inputs();state['compatibility']=True;emit({'active':True,'identity':spec['trees']});continue
  if op=='http':
   path=R.C/'validation/test_reg0814_http.py' if group=='http485' else H/'reg0814/http_controls.py'
   control=module('reg08_actual_http',path)
   try:cases=control.run(S,clients['admin'],clients['officer'],clients['viewer'])
   finally:
    if isinstance(getattr(control.run,'last',None),list):persist('ACTUAL-ASSERTIONS-PARTIAL.json',{'mode':mode,'group':group,'PID':os.getpid(),'cases':control.run.last,'moduleSHA256':sha(path)})
   emit({'cases':cases,'events':events});continue
  if op=='documents':
   from v334_documents import run
   emit(run(S,f,clients['admin'],O));continue
  raise ValueError('REG08_UNKNOWN_CONTROL')
 assert S.DECLENSION_STORE.state()=='sqlite','REG08_SQLITE_ONLY_AUTHORITY'
finally:
 primary=sys.exc_info()[1];cleanup=[]
 edr_control['released'].set()
 if edr_bench:edr_bench.close()
 for label,fn in ([('shutdown',service.shutdown),('close',service.server_close)]if service else []):
  try:fn()
  except BaseException:cleanup.append({'step':label,'error':traceback.format_exc()})
 if thread:thread.join(5)
 persist('HTTP.json',events)
 if primary:persist('PRIMARY-FAILURE.json',{'status':'FAIL','traceback':traceback.format_exc()})
 try:f.cleanup()
 except BaseException:cleanup.append({'step':'fixture-cleanup','error':traceback.format_exc()})
 persist('CLEANUP.json',{'status':'FAIL'if cleanup else'PASS','errors':cleanup,'fixtureRemoved':not f.TEMP.exists(),'threadStopped':thread is None or not thread.is_alive(),'primaryFailure':repr(primary)if primary else None})
 if cleanup and primary is None:raise RuntimeError('REG08_FIXTURE_CLEANUP_FAILED')
