from pathlib import Path
from http.client import RemoteDisconnected
from http.server import ThreadingHTTPServer
import ctypes,hashlib,http.server,io,json,logging,os,shutil,socket,sqlite3,sys,threading,time,traceback,urllib.error,urllib.parse,urllib.request,uuid,zipfile
from own_fixture import S,f,loaded,protocol_payload,task_seeds,violation_seed
O=Path(os.environ['ACCEPT_OUTPUT']);F=S.formed_protocols;controls=[];requests=[];primaries=[];events=[];cookie='';service=None;handles=[];state={'fault':'normal','fired':False,'entries':[]};FOREIGN=b'INDEPENDENT R5 FOREIGN CONTROL -- retain identity and bytes\n'
TABLES=('formed_protocols','formed_protocol_members','application_fields','audit_log','generated_documents','operational_tasks','operational_task_events','violation_report_reviews','violation_report_review_events')
def save(n,d):(O/n).write_text(json.dumps(d,ensure_ascii=False,indent=2,default=str)+'\n',encoding='utf8')
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def fp(p):
 s=p.stat();return [s.st_dev,s.st_ino,s.st_size,sha(p)]
def snap():
 with S.db() as c:tables={t:[dict(r) for r in c.execute('SELECT * FROM '+t+' ORDER BY rowid')] for t in TABLES}
 files={str(p):{'fingerprint':fp(p),'bytes':p.stat().st_size,'sha256':sha(p)} for root in (S.PROTOCOLS_DIR,S.GENERATED_DOCUMENTS_DIR) for p in root.rglob('*') if p.is_file()}
 return {'tables':tables,'files':files}
def check(id,ok,detail):
 controls.append({'id':'INDEPENDENT.R5.'+id,'outcome':'PASS' if ok else 'FAIL','details':detail});save('PARTIAL.json',controls);print(id+' '+controls[-1]['outcome'],flush=True);assert ok,'PRODUCT_CONTROL_FAIL: '+id
def http(path,payload=None):
 global cookie
 rec={'path':path,'method':'POST' if payload is not None else 'GET','payload':payload,'start_ns':time.monotonic_ns()};requests.append(rec)
 q=urllib.request.Request(url+path,data=json.dumps(payload,ensure_ascii=False).encode() if payload is not None else None,headers={'Content-Type':'application/json','Origin':url,'Referer':url+'/','Cookie':cookie})
 try:
  try:r=urllib.request.urlopen(q,timeout=95)
  except urllib.error.HTTPError as e:r=e
  with r:
   b=r.read();data=json.loads(b) if 'json' in r.headers.get('Content-Type','') else b
   if path=='/api/login' and r.status==200:cookie=r.headers['Set-Cookie'].split(';')[0];rec['payload']={'username':payload['username'],'password':'REDACTED_SYNTHETIC'}
   rec.update(status=r.status,response=data if isinstance(data,dict) else {'bytes':len(b),'sha256':hashlib.sha256(b).hexdigest()},headers={k:v for k,v in r.headers.items() if k.lower() not in ('set-cookie',) });return r.status,data
 except (RemoteDisconnected,ConnectionError) as e:rec.update(status=None,error=repr(e));return None,{'transportError':repr(e)}
 finally:rec['end_ns']=time.monotonic_ns()
class Handler(S.Handler):
 def log_message(self,*a):pass
 def send_json(self,data,status=200):
  if self.path==state.get('route') and status in (200,201) and state['fault'] in ('lost-response','response-error') and not state['fired']:
   state['fired']=True;save(state['case']+'-COMMIT-BEFORE-RESPONSE.json',snap())
   if state['fault']=='lost-response':self.close_connection=True;self.connection.shutdown(socket.SHUT_RDWR);self.connection.close();return
   raise OSError('INDEPENDENT_RESPONSE_AFTER_COMMIT_FAILURE')
  return super().send_json(data,status)
def main(p):return not Path(p).name.startswith('.')
native_reserve=F.GenerationFiles.reserve;native_capture=F.GenerationFiles.capture;native_publish=F.GenerationFiles.publish;native_failed=F.GenerationFiles.failed;native_registration=F.GenerationFiles._registration
def replace(owner,target):
 assert target.resolve().is_relative_to(f.TEMP.resolve());old=fp(target);incoming=f.TEMP/('foreign-'+uuid.uuid4().hex);incoming.write_bytes(FOREIGN);new=fp(incoming);assert old[:2]!=new[:2]
 if old[2] and zipfile.is_zipfile(target):shutil.copyfile(target,O/(state['case']+'-actual-render.docx'))
 oldpath=f.TEMP/('rendered-'+uuid.uuid4().hex);os.replace(target,oldpath);os.replace(incoming,target);state.update(fired=True,foreign=target,foreignFP=new,oldOwned=oldpath,owner=owner,foreignEntry=owner._entry(target));save(state['case']+'-REPLACEMENT.json',{'old':old,'foreign':new,'afterReplace':fp(target)});(O/(state['case']+'-foreign.bin')).write_bytes(FOREIGN)
def reserve(self,*a,**kw):
 target=native_reserve(self,*a,**kw);state['entries'].append((self,self._entry(target)))
 if main(target) and state['fault']=='before-render' and not state['fired']:replace(self,target)
 return target
def lock(path):
 parent=Path(path).parent;handles.append((parent,parent.stat().st_mode&0o777));parent.chmod(0)
def unlock():
 for parent,mode in handles:parent.chmod(mode)
 handles.clear()
def capture(self,target,primary=None):
 fault=state['fault'];eligible=primary is None and main(target) and not state['fired']
 if eligible and fault in ('pre-capture','latched-capture'):
  assert zipfile.is_zipfile(target);replace(self,target)
  if fault=='latched-capture':
   try:native_capture(self,target)
   except F.GenerationFileGuard as e:state['firstRefusal']=str(e)
   else:raise AssertionError('PRODUCT_CONTROL_FAIL: first capture accepted foreign identity')
   expected=list(self._entry(target)['fingerprint'])
   try:native_capture(self,target)
   except F.GenerationFileGuard as e:state['secondRefusal']=str(e);assert list(self._entry(target)['fingerprint'])==expected;raise
   else:raise AssertionError('PRODUCT_CONTROL_FAIL: second capture reset refusal')
 result=native_capture(self,target,primary)
 if eligible and not state['fired']:
  if fault=='post-seal':replace(self,target)
  elif fault=='before-insert':state['fired']=True;raise RuntimeError('INDEPENDENT_POST_RENDER_PRE_INSERT')
  elif fault=='cleanup-failure':lock(target);state['fired']=True
 return result
def publish(self,source,target):
 if state['fault']=='renderer-temp' and not state['fired']:
  assert zipfile.is_zipfile(source);replace(self,Path(source))
 return native_publish(self,source,target)
def failed(self,primary):
 if state['fault']=='before-cleanup' and not state['fired']:
  target=next(e['path'] for _,e in state['entries'] if main(e['path']));replace(self,target)
 rec={'type':type(primary).__name__,'message':str(primary),'traceback':''.join(traceback.format_exception(primary)),'begin_ns':time.monotonic_ns()};native_failed(self,primary);unlock();rec['notes']=getattr(primary,'__notes__',[]);rec['end_ns']=time.monotonic_ns();primaries.append(rec)
def registration(self,entry):
 if state['fault']=='readback-failure':raise sqlite3.OperationalError('INDEPENDENT_READBACK_UNAVAILABLE')
 before=time.monotonic_ns();result=native_registration(self,entry);events.append({'kind':'registration','path':str(entry['path']),'result':result,'start_ns':before,'end_ns':time.monotonic_ns()});return result
F.GenerationFiles.reserve=reserve;F.GenerationFiles.capture=capture;F.GenerationFiles.publish=publish;F.GenerationFiles.failed=failed;F.GenerationFiles._registration=registration
native_exit=S.runtime_memory.ClosingConnection.__exit__
def exit_connection(c,*exception):
 fire=False
 if state['fault']=='postcommit-error' and exception[0] is None and not state['fired'] and c.in_transaction:
  for _,e in state['entries']:
   if not main(e['path']):continue
   if e['kind']=='formed':fire=bool(c.execute('SELECT 1 FROM formed_protocols WHERE id=?',(e['id'],)).fetchone())
   elif e['kind']=='task':fire=bool(c.execute('SELECT 1 FROM generated_documents WHERE id=?',(e['id'],)).fetchone())
   else:fire=bool(c.execute('SELECT 1 FROM violation_report_reviews WHERE report_id=? AND generated_protocol_filename=?',(e['id'],e['relative'])).fetchone())
   if fire:break
 start=time.monotonic_ns();result=native_exit(c,*exception);events.append({'kind':'stock-connection-exit-completed','exception':str(exception[0]),'start_ns':start,'end_ns':time.monotonic_ns()})
 if fire:state['fired']=True;raise OSError('INDEPENDENT_ERROR_AFTER_ACTUAL_COMMIT_CLOSE')
 return result
S.runtime_memory.ClosingConnection.__exit__=exit_connection
native_writestr=zipfile.ZipFile.writestr
def write_xml(z,name,*a,**kw):
 p=Path(z.filename).absolute() if isinstance(z.filename,(str,os.PathLike)) else None;part=name.filename if isinstance(name,zipfile.ZipInfo) else name
 if state['fault']=='render-failure' and not state['fired'] and p and any(p.is_relative_to(root) for root in (S.PROTOCOLS_DIR,S.GENERATED_DOCUMENTS_DIR)) and part=='word/document.xml':state['fired']=True;raise OSError('INDEPENDENT_ACTUAL_RENDER_XML_FAILURE')
 return native_writestr(z,name,*a,**kw)
zipfile.ZipFile.writestr=write_xml
ACTIONS={'supplier':'nazk-supplier-request','authority':'nazk-authority-request','amcu':'amcu-exclusion-protocol','termination':'termination-exclusion-protocol'}
def operation(kind,label):
 if kind=='protocol':
  payload=protocol_payload('INDEPENDENT-R5-'+label);status,ready=http('/api/protocol/readiness',payload);assert status==200 and ready['ready'];return '/api/protocol/generate',payload
 if kind=='violation':assert http('/api/violation-reports/'+rid)[0]==200;return '/api/violation-reports/'+rid+'/protocol/generate',{}
 return '/api/operational-tasks/'+tids[kind]+'/documents/'+ACTIONS[kind],{}
def faults(kind,fault):
 with S.db() as c:
  for n in ('independent_fail','independent_commit'):c.execute('DROP TRIGGER IF EXISTS '+n)
  c.execute('CREATE TABLE IF NOT EXISTS independent_parent(id INTEGER PRIMARY KEY)');c.execute('CREATE TABLE IF NOT EXISTS independent_deferred(ref INTEGER REFERENCES independent_parent(id) DEFERRABLE INITIALLY DEFERRED)')
  target='formed_protocols' if kind=='protocol' else 'violation_report_reviews' if kind=='violation' else 'generated_documents';clause='UPDATE OF generated_protocol_filename ON '+target if kind=='violation' else 'INSERT ON '+target
  if fault in ('insert-failure','post-seal','before-cleanup','readback-failure','cleanup-failure'):c.execute("CREATE TRIGGER independent_fail BEFORE "+clause+" BEGIN SELECT RAISE(ABORT,'INDEPENDENT_INSERT_FAILURE');END")
  elif fault=='downstream-failure':
   table='formed_protocol_members' if kind=='protocol' else 'violation_report_review_events' if kind=='violation' else 'operational_task_events';when=" WHEN NEW.event_type='protocol_generated'" if kind=='violation' else " WHEN NEW.event_type IN ('supplier_request_generated','nazk_authority_request_generated','amcu_exclusion_protocol_generated','termination_exclusion_protocol_generated')" if kind!='protocol' else ''
   c.execute("CREATE TRIGGER independent_fail BEFORE INSERT ON "+table+when+" BEGIN SELECT RAISE(ABORT,'INDEPENDENT_DOWNSTREAM_FAILURE');END")
  elif fault=='audit-failure':c.execute("CREATE TRIGGER independent_fail BEFORE INSERT ON audit_log WHEN NEW.field_name='formed_protocol_created' BEGIN SELECT RAISE(ABORT,'INDEPENDENT_AUDIT_FAILURE');END")
  elif fault=='commit-failure':c.execute('CREATE TRIGGER independent_commit AFTER '+clause+' BEGIN INSERT INTO independent_deferred VALUES(314159);END')
def retained_get(kind,entry):
 path='/api/protocol/files/'+urllib.parse.quote(entry['path'].name,safe='') if kind=='violation' else '/api/protocol/formed/'+entry['id']+'/download' if kind=='protocol' else '/api/operational-tasks/'+tids[kind]+'/documents/'+entry['id']+'/download'
 before=fp(entry['path']);status,body=http(path);assert status==404 and isinstance(body,dict) and fp(entry['path'])==before;return {'URL':path,'HTTP':status,'physicallyPresent':True,'fingerprint':before,'noDOCXBytes':True}
def case(kind,fault):
 unlock();state.clear();state.update(fault='normal',fired=False,entries=[]);label=kind+'.'+fault;route,payload=operation(kind,label);faults(kind,fault);before=snap();start=len(requests);begin=len(primaries);eventStart=len(events);state.update(fault=fault,route=route,case=label)
 status,body=http(route,payload);unlock();after=snap();entries=[e for _,e in state['entries'] if main(e['path'])];new={p:r for p,r in after['files'].items() if p not in before['files']};detail={'HTTP':status,'response':body,'before':before,'after':after,'primary':primaries[begin:],'events':events[eventStart:],'entries':[{k:str(v) if isinstance(v,Path) else v for k,v in e.items()} for _,e in state['entries']],'newFiles':new,'actualGenerationRequests':sum(r['path']==route and r['payload']==payload for r in requests[start:])};save(label+'-RAW.json',detail)
 assert detail['actualGenerationRequests']==1 and all(after['files'].get(p)==v for p,v in before['files'].items()),'PRODUCT_CONTROL_FAIL: previous file changed or replay'
 if fault=='normal':
  assert status in (200,201),body;path=body['download_url'] if kind in ('protocol','violation') else '/api/operational-tasks/'+tids[kind]+'/documents/'+body['document']['id']+'/download';code,data=http(path);assert code==200 and zipfile.is_zipfile(io.BytesIO(data));entry=entries[0];assert hashlib.sha256(data).hexdigest()==sha(entry['path']);(O/(label+'-download.docx')).write_bytes(data);detail['download']={'URL':path,'HTTP':code,'sha256':hashlib.sha256(data).hexdigest(),'bytes':len(data)}
  if kind=='protocol':assert len(after['tables']['formed_protocols'])==len(before['tables']['formed_protocols'])+1 and len(after['tables']['formed_protocol_members'])==len(before['tables']['formed_protocol_members'])+2
  elif kind!='violation':assert len(after['tables']['generated_documents'])==len(before['tables']['generated_documents'])+1
 elif fault in ('lost-response','response-error','postcommit-error'):
  assert state['fired'] and status not in (200,201) and len(new)==1
  entry=entries[0];registration=native_registration(state['entries'][0][0],entry);assert registration=='COMMITTED';path='/api/protocol/files/'+urllib.parse.quote(entry['path'].name,safe='') if kind=='violation' else '/api/protocol/formed/'+entry['id']+'/download' if kind=='protocol' else '/api/operational-tasks/'+tids[kind]+'/documents/'+entry['id']+'/download';code,data=http(path);assert code==200 and hashlib.sha256(data).hexdigest()==sha(entry['path']);detail['committedDownload']={'URL':path,'HTTP':code,'sha256':sha(entry['path'])};detail['freshRegistration']=registration
 elif fault in ('readback-failure','cleanup-failure'):
  assert status not in (200,201) and before['tables']==after['tables'] and new and primaries[begin:];assert any('UNRESOLVED_OR_CLEANUP_FAILED' in n for p in primaries[begin:] for n in p['notes']);detail['retainedGET']=retained_get(kind,entries[0]);shutil.copyfile(entries[0]['path'],O/(label+'-retained.docx'))
 elif fault in ('before-render','pre-capture','latched-capture','post-seal','before-cleanup','renderer-temp'):
  assert state['fired'] and status not in (200,201) and before['tables']==after['tables'] and primaries[begin:];foreign=state['foreign'];assert foreign.is_file() and fp(foreign)==state['foreignFP'] and foreign.read_bytes()==FOREIGN;assert state['foreignEntry'].get('invalid')
  if fault=='latched-capture':assert state.get('firstRefusal') and state.get('secondRefusal')
  if kind=='violation':detail['retainedGET']=retained_get(kind,state['foreignEntry'])
  detail['foreignPreserved']={'path':str(foreign),'fingerprint':fp(foreign),'latched':state['foreignEntry']['invalid']}
 else:
  assert status not in (200,201) and before['tables']==after['tables'] and new=={} and primaries[begin:],(label,status,new)
  if fault in ('render-failure','before-insert'):assert state['fired']
  if fault=='commit-failure':assert any('FOREIGN KEY constraint failed' in p['message'] for p in primaries[begin:]);
 save(label+'-RAW.json',detail);check(label,True,{'raw':label+'-RAW.json','HTTP':status,'generationRequests':1,'previousFilesPreserved':True,'primary':[p['type']+': '+p['message'] for p in primaries[begin:]]});state.update(fault='normal')
def diagnostic_controls():
 class BrokenLog(logging.Handler):
  def emit(self,record):raise OSError('INDEPENDENT_DIAGNOSTIC_LOG_FAILURE')
 logger=logging.getLogger('pqm');old=logger.handlers[:];propagate=logger.propagate;logger.handlers=[BrokenLog()];logger.propagate=False
 try:
  for unknown in (False,True):
   ident=uuid.uuid4().hex;primary=RuntimeError('INDEPENDENT_PRIMARY_CONTROL');caught=None;path=None
   try:
    with F.generation_files(S.DB_PATH,S.PROTOCOLS_DIR,S.GENERATED_DOCUMENTS_DIR) as owner:
     path=owner.reserve('formed',ident,Path('_formed')/ident/'diagnostic.docx');fd,temp=owner.tempfile(path);os.write(fd,b'OWN DIAGNOSTIC ARTIFACT');os.close(fd);owner.publish(temp,path);owner.capture(path)
     if unknown:
      def unavailable(entry):raise sqlite3.OperationalError('INDEPENDENT_DIAGNOSTIC_READBACK_FAILURE')
      owner._registration=unavailable
     raise primary
   except BaseException as e:caught=e
   ok=caught is primary and path.exists()==unknown and any('DIAGNOSTIC_LOGGING_FAILED' in n for n in primary.__notes__);check('diagnostic.'+('unknown' if unknown else 'absent'),ok,{'primarySameObject':caught is primary,'artifactExists':path.exists(),'notes':getattr(caught,'__notes__',[])})
 finally:logger.handlers=old;logger.propagate=propagate
try:
 tids=task_seeds();rid=violation_seed();service=ThreadingHTTPServer(('127.0.0.1',0),Handler);thread=threading.Thread(target=service.serve_forever,daemon=True);thread.start();url='http://127.0.0.1:'+str(service.server_port);assert http('/api/login',{'username':'v330.officer','password':'LocalV330FixtureOnly!'})[0]==200
 for kind in ('protocol','supplier','authority','amcu','termination','violation'):
  for fault in ('normal','render-failure','before-insert','insert-failure','downstream-failure','commit-failure','lost-response','response-error','postcommit-error','readback-failure','cleanup-failure','pre-capture'):case(kind,fault)
  if kind=='protocol':case(kind,'audit-failure');case(kind,'latched-capture')
  if kind=='violation':
   for fault in ('before-render','post-seal','before-cleanup','renderer-temp'):case(kind,fault)
 diagnostic_controls();save('RESULT.json',{'status':'PASS_INDEPENDENT_DIRECTED_MATRIX','mode':f.MODE,'outcomes':controls,'fullRC1':'NOT_RUN','full748':'NOT_RUN','Linux':'ACTUAL_NATIVE_CONTROL_ONLY','release':'NO_GO'})
except BaseException:
 retained=[]
 for i,(owner,e) in enumerate(state['entries']):
  p=e['path']
  if p.is_file() and p.resolve().is_relative_to(f.TEMP.resolve()):dest=O/('PRIMARY-ARTIFACT-'+str(i)+'.bin');shutil.copyfile(p,dest);retained.append({'path':dest.name,'sha256':sha(dest)})
 save('FAILURE.json',{'traceback':traceback.format_exc(),'outcomes':controls,'state':{k:str(v) for k,v in state.items() if k!='entries'},'retained':retained});raise
finally:
 unlock();state['fault']='normal';save('REQUESTS.json',requests);save('PRIMARY-ERRORS.json',primaries);save('LOADED-SOURCES.json',loaded);save('TRANSACTION-EVENTS.json',events)
 if service:service.shutdown();service.server_close();thread.join(10)
 save('FINAL-STATE.json',snap());f.cleanup();save('CLEANUP.json',{'fixtureRemoved':not f.TEMP.exists(),'serverStopped':service is None or not thread.is_alive(),'primaryEvidencePreserved':True})
