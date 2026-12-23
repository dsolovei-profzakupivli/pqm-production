from pathlib import Path
import hashlib,io,json,os,sqlite3,sys,threading,time,traceback,urllib.error,urllib.parse,urllib.request,uuid,zipfile
from own_fixture import S,f,loaded,task_seeds,violation_seed
O=Path(os.environ['ACCEPT_OUTPUT']);outcomes=[];requests=[];links=[];cookie='';service=None
def save(n,d):(O/n).write_text(json.dumps(d,ensure_ascii=False,indent=2)+'\n',encoding='utf8')
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def http(path,payload=None):
 global cookie
 q=urllib.request.Request(url+path,data=json.dumps(payload).encode() if payload is not None else None,headers={'Content-Type':'application/json','Cookie':cookie,'Origin':url,'Referer':url+'/'});rec={'path':path,'method':'POST' if payload is not None else 'GET','start_ns':time.monotonic_ns()};requests.append(rec)
 try:r=urllib.request.urlopen(q,timeout=95)
 except urllib.error.HTTPError as e:r=e
 with r:
  b=r.read();headers={k:v for k,v in r.headers.items() if k.lower()!='set-cookie'}
  if path=='/api/login' and r.status==200:cookie=r.headers['Set-Cookie'].split(';')[0]
  rec.update(HTTP=r.status,bytes=len(b),sha256=hashlib.sha256(b).hexdigest(),end_ns=time.monotonic_ns());return r.status,b,headers
def login(user='v330.officer'):assert http('/api/login',{'username':user,'password':'LocalV330FixtureOnly!'})[0]==200
def snapshot():
 with S.db() as c:d={t:[dict(r) for r in c.execute('SELECT * FROM '+t+' ORDER BY rowid')] for t in ('violation_reports','violation_report_reviews','violation_report_review_events','formed_protocols','generated_documents')}
 files={str(p):[p.stat().st_ino,p.stat().st_size,p.stat().st_mtime_ns,sha(p)] for p in S.PROTOCOLS_DIR.rglob('*') if p.is_file()};return {'DB':d,'files':files}
def record(id,detail,outcome='PASS'):
 outcomes.append({'id':'INDEPENDENT.R5.DOWNLOAD.'+id,'outcome':outcome,'details':detail});save('PARTIAL.json',outcomes);print(id+' '+outcome,flush=True)
def path(name):return '/api/protocol/files/'+urllib.parse.quote(name,safe='')
def get(id,route,want,data=None,stable=True):
 before=snapshot();status,body,headers=http(route);after=snapshot();save(id+'-RAW.json',{'request':requests[-1],'headers':headers,'errorBody':body.decode(errors='replace') if status!=200 else None,'before':before,'after':after});assert status==want,(id,status,body[:200])
 if want==200:
  assert data==body and zipfile.is_zipfile(io.BytesIO(body)) and headers['Content-Length']==str(len(body)) and headers['Content-Type'].startswith('application/vnd.openxmlformats-officedocument.wordprocessingml.document')
  with S.db() as c:row=c.execute('SELECT generated_protocol_metadata_json FROM violation_report_reviews WHERE report_id=?',(rid,)).fetchone()
  name=json.loads(row[0])['protocol_download']['filename'];assert headers['Content-Disposition']=="attachment; filename=protocol.docx; filename*=UTF-8''"+urllib.parse.quote(name,safe='')
 else:assert not body.startswith(b'PK\x03\x04') and b'INDEPENDENT_DOWNLOAD_CANARY' not in body and 'json' in headers.get('Content-Type','')
 if stable:assert before==after,'GET_MUTATED_DOCUMENT_DATA'
 record(id,{'URL':route,'HTTP':status,'responseSHA256':hashlib.sha256(body).hexdigest(),'noMutation':stable,'actualHeaders':headers})
def pointer(value):
 with S.db() as c:c.execute('UPDATE violation_report_reviews SET generated_protocol_filename=? WHERE report_id=?',(value,rid))
def generate():
 assert http('/api/violation-reports/'+rid)[0]==200
 status,body,_=http('/api/violation-reports/'+rid+'/protocol/generate',{});assert status==200,body;return json.loads(body)
try:
 task_seeds();rid=violation_seed();service,thread,url=f.http_service();login()
 first=generate();old=S.PROTOCOLS_DIR/first['filename'];oldbytes=old.read_bytes();get('current-positive',first['download_url'],200,oldbytes);history=snapshot()['DB']['violation_report_review_events'];second=generate();name=second['filename'];target=S.PROTOCOLS_DIR/name;body=target.read_bytes();assert name!=first['filename'] and old.read_bytes()==oldbytes;assert snapshot()['DB']['violation_report_review_events'][:len(history)]==history
 get('previous-current-now404',first['download_url'],404);get('regenerated-current200',second['download_url'],200,body)
 for label,filename in [('legacy-no-binding','Протокол_попередній_2020.docx'),('unregistered-physical','independent-unregistered.docx'),('history-only','independent-history.docx')]:
  p=S.PROTOCOLS_DIR/filename;p.write_bytes(body)
  if label=='history-only':
   with S.db() as c:c.execute("INSERT INTO violation_report_review_events(report_id,event_type,field_name,old_value,new_value,changed_at,changed_by)VALUES(?,'protocol_generated','generated_protocol_filename',NULL,?,'2026-12-23','OWN')",(rid,filename))
  get(label,path(filename),404);assert p.read_bytes()==body
 canary=S.PROTOCOLS_DIR/'independent-canary.docx';canary.write_bytes(b'INDEPENDENT_DOWNLOAD_CANARY - MUST NOT BE SERVED');get('foreign-physical',path(canary.name),404);get('missing-physical',path('independent-missing.docx'),404)
 for label,encoded in [('traversal','..%2F'+name),('backslash','..%5C'+name),('absolute',urllib.parse.quote(str(target),safe='')),('formed','_formed%2Fid%2Fdoc.docx'),('trailing',urllib.parse.quote(name+' ',safe='')),('stream',urllib.parse.quote(name+':alt',safe='')),('case',urllib.parse.quote(name.upper(),safe=''))]:get(label,'/api/protocol/files/'+encoded,404)
 temp=S.PROTOCOLS_DIR/'.n09-independent.docx';temp.write_bytes(body);pointer(temp.name);get('bound-intermediate',path(temp.name),404);pointer(name)
 pointer('nested/'+name);get('bound-nested','/api/protocol/files/nested%2F'+name,404);pointer(name)
 with S.db() as c:authority=c.execute('SELECT authority_code FROM violation_reports WHERE id=?',(rid,)).fetchone()[0];c.execute("UPDATE violation_reports SET authority_code='12345678' WHERE id=?",(rid,))
 get('foreign-authority',path(name),404)
 with S.db() as c:
  c.execute('UPDATE violation_reports SET authority_code=? WHERE id=?',(authority,rid));row=dict(c.execute('SELECT * FROM violation_reports WHERE id=?',(rid,)).fetchone());row.update(id='independent-other-report',report_id='INDEPENDENT-OTHER');c.execute('INSERT INTO violation_reports('+','.join(row)+') VALUES('+','.join('?' for _ in row)+')',tuple(row.values()));c.execute('INSERT INTO violation_report_reviews(report_id,generated_protocol_filename,updated_at,updated_by) VALUES(?,?,?,?)',('independent-other-report',name,'2026-12-23','OWN'))
 get('ambiguous-references',path(name),404)
 with S.db() as c:c.execute("UPDATE violation_report_reviews SET generated_protocol_filename='' WHERE report_id='independent-other-report'")
 try:
  with S.db() as c:c.execute('INSERT INTO violation_report_reviews(report_id,generated_protocol_filename,updated_at,updated_by) VALUES(?,?,?,?)',('independent-no-report',canary.name,'2026-12-23','OWN'))
 except sqlite3.IntegrityError:record('orphan-reference-stock-FK',{'actualSQLiteFKRefusal':True})
 else:raise AssertionError('STOCK_FK_NOT_ENFORCED')
 get('orphan-no-join',path(canary.name),404)
 native_chain=S.formed_protocols.GenerationFiles._safe_chain;count=[0]
 def change_reference(p):
  result=native_chain(p)
  if p==target:
   count[0]+=1
   if count[0]==2:pointer('')
  return result
 S.formed_protocols.GenerationFiles._safe_chain=staticmethod(change_reference)
 try:get('pointer-changed-during-read',path(name),404,stable=False);assert count[0]>=2
 finally:S.formed_protocols.GenerationFiles._safe_chain=staticmethod(native_chain);pointer(name)
 for kind in ('hardlink','symlink','directory-symlink'):
  alias=f.TEMP/('native-'+kind) if kind=='directory-symlink' else S.PROTOCOLS_DIR/('native-'+kind+'.docx')
  try:
   if kind=='hardlink':os.link(target,alias)
   elif kind=='symlink':alias.symlink_to(target)
   else:
    alias.symlink_to(S.PROTOCOLS_DIR,target_is_directory=True)
  except (OSError,RuntimeError) as e:raise AssertionError('NATIVE_PRIMITIVE_REQUIRED: '+kind) from e
  links.append((kind,alias));originalRoot=S.PROTOCOLS_DIR
  try:
   if kind=='directory-symlink':S.PROTOCOLS_DIR=alias;get('native-'+kind,path(name),404,stable=False)
   else:pointer(alias.name);get('native-'+kind,path(alias.name),404)
  finally:
   S.PROTOCOLS_DIR=originalRoot;pointer(name)
   if kind=='directory-symlink':alias.unlink()
   else:alias.unlink()
   links.pop()
  assert target.read_bytes()==body
 officer=cookie;cookie='';get('anonymous-current',path(name),401);get('anonymous-unbound',path(canary.name),401);cookie=officer
 with S.db() as c:
  S.auth_access.save_role(c,{'code':'inddeny','label':'Own denied','base_role':'viewer','permissions':{'applications.read':False,'appeals.read':True}},'v330.admin');S.auth_access.save_user(c,{'username':'independent.denied','password':'LocalV330FixtureOnly!','role_code':'inddeny','active':True},'v330.admin',{})
 login('independent.denied');get('permission403-current',path(name),403);get('permission403-unbound',path(canary.name),403)
 with S.db() as c:
  S.auth_access.save_role(c,{'code':'indread','label':'Own application read','base_role':'viewer','permissions':{'applications.read':True,'appeals.read':False}},'v330.admin');S.auth_access.save_user(c,{'username':'independent.reader','password':'LocalV330FixtureOnly!','role_code':'indread','active':True},'v330.admin',{})
 login('independent.reader');get('applications-read200',path(name),200,body);assert http('/api/violation-reports/'+rid)[0]==403;login()
 get('final-current200',path(name),200,body);get('final-old404',first['download_url'],404);assert old.read_bytes()==oldbytes and target.read_bytes()==body and snapshot()['DB']['violation_report_review_events'][:len(history)]==history;record('history-files-retained',{'oldSHA256':sha(old),'currentSHA256':sha(target),'oldHistoryPrefixUnchanged':True})
 save('RESULT.json',{'status':'PASS_AVAILABLE_INDEPENDENT_DOWNLOAD_CHECKS','mode':f.MODE,'outcomes':outcomes,'Linux':'ACTUAL_NATIVE_CONTROL_ONLY','release':'NO_GO'})
except BaseException:save('FAILURE.json',{'traceback':traceback.format_exc(),'outcomes':outcomes});raise
finally:
 for kind,p in reversed(links):
  assert p.absolute().is_relative_to(f.TEMP.resolve())
  if kind=='directory-symlink':p.unlink()
  else:p.unlink(missing_ok=True)
 save('REQUESTS.json',requests);save('LOADED-SOURCES.json',loaded)
 if service:service.shutdown();service.server_close();thread.join(10)
 save('FINAL-STATE.json',snapshot());f.cleanup();save('CLEANUP.json',{'fixtureRemoved':not f.TEMP.exists(),'serverStopped':service is None or not thread.is_alive(),'historicalDeleted':False})
