"""Independent fixture controller: stock handlers, owned DB, loopback only."""
from pathlib import Path
import hashlib,http.server,json,mimetypes,os,socket,sys,threading,time,traceback,types,urllib.parse
R=Path(__file__).resolve().parent;C=Path('/candidate');K=C;O=Path(os.environ['ACCEPT_OUTPUT'])
import r2_runtime as runtime
from r2_job_context import transport_bindings
transport_bindings();runtime.source();f=runtime.fixture(os.environ['PQM_R2_TEST_MODE'])
S=f.server;ctl={'overlay':True,'fault':'normal'};events=[];assets=[];release=threading.Event();lock=None;service=None;t=None;background_fixture=None
original_versions=S.pqm_static.versions
S.pqm_static.versions=lambda:json.loads((K/'pqm-public-assets.json').read_bytes()) if ctl['overlay'] else original_versions()
def save(name,value):(O/name).write_text(json.dumps(value,ensure_ascii=False,indent=2)+'\n',encoding='utf8')
def snapshot():
 with S.db() as c:
  fields=[dict(x) for x in c.execute("SELECT * FROM application_fields WHERE submission_id LIKE 'v330-920021%' ORDER BY submission_id")]
  audit=[dict(x) for x in c.execute("SELECT * FROM audit_log WHERE submission_id LIKE 'v330-920021%' ORDER BY id")]
  notes=[dict(x) for x in c.execute("SELECT * FROM supplier_notes WHERE supplier_code LIKE '920021%'")]
 return {'fields':fields,'audit':audit,'notes':notes}
class Handler(S.Handler):
 def log_message(self,*a):pass
 def read_json(self):
  data=super().read_json()
  if hasattr(self,'record'):self.record['body']=data
  return data
 def send_response(self,code,message=None):
  if hasattr(self,'record'):self.record.update(status=code,end_ns=time.monotonic_ns())
  return super().send_response(code,message)
 def _do_GET(self):
  u=urllib.parse.urlsplit(self.path);name=u.path.lstrip('/') or 'index.html'
  events.append({'method':'GET','path':self.path,'ns':time.monotonic_ns()})
  if name in ('app.js','styles.css','index.html'):
   if name=='index.html':
    raw=S.pqm_static.read_public(C/name)
    if S.SANDBOX_MODE:raw=S.sandbox_runtime.decorate_html(raw)
    raw=S.pqm_startup.guard(S.pqm_static.version_html(raw))
    if ctl['overlay']:
     for n in ('app.js','styles.css'):raw=raw.replace(hashlib.sha256((C/n).read_bytes()).hexdigest().encode(),hashlib.sha256((K/n).read_bytes()).hexdigest().encode())
    cache=S.pqm_static.NO_STORE
   else:
    raw=((K/name) if ctl['overlay'] else C/name).read_bytes();cache=S.pqm_static.cache_control(name,u.query,raw)
    if cache is None:return self.send_error(404)
   assets.append({'name':name,'overlay':ctl['overlay'],'sha256':hashlib.sha256(raw).hexdigest(),'cache':cache,'query':u.query})
   self.send_response(200);self.send_header('Content-Type',mimetypes.guess_type(name)[0] or 'text/plain');self.send_header('Content-Length',str(len(raw)));self.send_header('Cache-Control',cache);self.end_headers();self.wfile.write(raw);return
  return super()._do_GET()
 def _do_PATCH(self):
  self.record={'method':'PATCH','path':self.path,'fault':ctl['fault'],'ns':time.monotonic_ns()};events.append(self.record);self.fault=ctl['fault']
  if self.path.startswith('/api/applications/v330-920021') and self.path.count('/')==3 and self.fault in ('reject','drop-before'):
   self.read_json()
   if self.fault=='reject':return self.send_json({'error':'INDEPENDENT precommit rejection','code':'OWN_FIXTURE'},409)
   return self.drop()
  return super()._do_PATCH()
 def drop(self):
  self.record['socketClosed']=True;self.close_connection=True;self.connection.shutdown(socket.SHUT_RDWR);self.connection.close()
 def send_json(self,data,status=200):
  if hasattr(self,'record'):self.record['response']=data
  if status==200 and isinstance(data,dict) and data.get('saved') is True and getattr(self,'fault',None) in ('drop-after','late'):
   self.record['committedBeforeResponse']=snapshot();self.record['commitObserved_ns']=time.monotonic_ns()
   if self.fault=='drop-after':return self.drop()
   assert release.wait(35),'INDEPENDENT late controller not released'
  return super().send_json(data,status)
def emit(value):print('ACCEPT '+json.dumps(value,ensure_ascii=False),flush=True)
try:
 f.install_transport()
 with S.db() as c:
  for i in range(1,73):
   code='920021'+str(i).zfill(2);f.seed(c,code,commit=False,full_name='Незалежний постачальник '+str(i)+(' довге багаторядкове найменування '*5 if i%3==0 else ''))
   c.execute('INSERT INTO application_fields(submission_id,notes,protocol_number,protocol_officer) VALUES(?,?,?,?)',('v330-'+code,'Початкове '+str(i),'','ТЕСТОВА УО 2'))
 with S.db()as c:
  c.execute("UPDATE application_fields SET protocol_officer=''WHERE submission_id IN('v330-92002170','v330-92002171')")
  c.execute("INSERT INTO frameworks(id,pretty_id,status,raw_json,synced_at)VALUES('own-rc1-inherited','UA-F-OWN-RC1-INHERITED','active','{}','2026-12-29')")
  c.execute("UPDATE submissions SET framework_id='own-rc1-inherited'WHERE id='v330-92002171'")
  c.execute("INSERT INTO framework_service_directory(pretty_id,framework_id,responsible_officer,source,synced_at)VALUES('UA-F-OWN-RC1-INHERITED','own-rc1-inherited','ТЕСТОВА УО 2','PQM','2026-12-29')")
 from rc1_writers import Writers
 background_fixture=Writers(f,O);background_fixture.pending_ids={'background':'v330-92002101'};background_fixture.document_transport(pdf=True)
 service=http.server.ThreadingHTTPServer(('127.0.0.1',0),Handler);t=threading.Thread(target=service.serve_forever,daemon=True);t.start()
 emit({'ready':True,'url':'http://127.0.0.1:'+str(service.server_port),'mode':f.MODE,'fixture':str(f.TEMP),'DB':str(S.DB_PATH),'rows':72,'dbFactory':S.db.__module__})
 for line in sys.stdin:
  q=json.loads(line);op=q['op']
  if op=='mode':ctl.update(q['values']);release.clear();emit(dict(ctl))
  elif op=='snapshot':emit({'DB':snapshot(),'events':events,'assets':assets})
  elif op=='release':release.set();emit({'released':True})
  elif op=='foreign':
   with S.db() as c:c.execute('UPDATE application_fields SET notes=?,updated_by=? WHERE submission_id=?',(q['value'],'independent-other-actor','v330-920021'+str(q['row']).zfill(2)))
   emit({'changed':True})
  elif op=='scope':
   with S.db() as c:c.execute('UPDATE application_fields SET protocol_officer=? WHERE submission_id=?',(q['officer'],'v330-92002102'))
   emit({'scope':q['officer']})
  elif op=='active':
   with S.db() as c:c.execute('UPDATE authorized_officers SET active=? WHERE id=33001',(int(q['value']),))
   emit({'active':q['value']})
  elif op=='rollback':
   with S.db() as c:
    c.execute('DROP TRIGGER IF EXISTS independent_rollback')
    if q['value']:c.execute("CREATE TRIGGER independent_rollback BEFORE INSERT ON audit_log WHEN NEW.submission_id LIKE 'v330-920021%' BEGIN SELECT RAISE(ABORT,'INDEPENDENT audit failure after update');END")
   emit({'rollback':q['value']})
  elif op=='lock':
   if q['value']:lock=S.db();lock.execute('BEGIN IMMEDIATE')
   else:lock.rollback();lock.close();lock=None
   emit({'locked':q['value']})
  elif op=='close':emit({'closing':True});break
  else:raise ValueError(op)
finally:
 primary=sys.exc_info()[1];cleanup_errors=[]
 def cleanup_step(name,action):
  try:action()
  except BaseException:cleanup_errors.append({'step':name,'traceback':traceback.format_exc()})
 release.set()
 if lock:
  cleanup_step('lock-rollback',lock.rollback);cleanup_step('lock-close',lock.close)
 if service:
  if t is not None and t.ident is not None:cleanup_step('server-shutdown',service.shutdown)
  cleanup_step('server-close',service.server_close)
  if t is not None and t.ident is not None:cleanup_step('server-join',lambda:t.join(10))
 cleanup_step('final-snapshot',lambda:save('HOST-FINAL.json',{'DB':snapshot(),'events':events,'assets':assets}))
 if background_fixture is not None:
  restore=getattr(background_fixture,'restore_document_transport',None)
  if restore is not None:cleanup_step('transport-restore',restore)
  cleanup_step('writer-close',background_fixture.close)
 cleanup_step('fixture-cleanup',f.cleanup)
 stopped=t is None or not t.is_alive();removed=not f.TEMP.exists()
 cleanup_step('receipt',lambda:save('CLEANUP.json',{'ownedFixtureRemoved':removed,'serverStopped':stopped,'noLiveSystems':True,'primaryError':repr(primary)if primary else None,'errors':cleanup_errors}))
 if primary is None and(cleanup_errors or not stopped or not removed):raise RuntimeError('UI_FIXTURE_CLEANUP_FAILED: '+repr(cleanup_errors))
