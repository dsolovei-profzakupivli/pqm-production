from pathlib import Path
import hashlib,io,json,os,sys,threading,traceback,urllib.error,urllib.request,zipfile
from own_fixture import S,f,loaded,protocol_payload,task_seeds,violation_seed
O=Path(os.environ['ACCEPT_OUTPUT']);cookie='';requests=[];outcomes=[];service=None;ACTIONS={'supplier':'nazk-supplier-request','authority':'nazk-authority-request','amcu':'amcu-exclusion-protocol','termination':'termination-exclusion-protocol'}
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def save(n,d):(O/n).write_text(json.dumps(d,ensure_ascii=False,indent=2)+'\n',encoding='utf8')
def snapshot():
 with S.db() as c:d={t:[dict(r) for r in c.execute('SELECT * FROM '+t+' ORDER BY rowid')] for t in ('formed_protocols','formed_protocol_members','application_fields','audit_log','generated_documents','operational_tasks','operational_task_events','violation_report_reviews','violation_report_review_events')}
 return {'DB':d,'files':{str(p):sha(p) for root in (S.PROTOCOLS_DIR,S.GENERATED_DOCUMENTS_DIR) for p in root.rglob('*') if p.is_file()}}
def http(path,payload=None):
 global cookie
 q=urllib.request.Request(url+path,data=json.dumps(payload).encode() if payload is not None else None,headers={'Origin':url,'Referer':url+'/','Cookie':cookie,'Content-Type':'application/json'})
 try:r=urllib.request.urlopen(q,timeout=95)
 except urllib.error.HTTPError as e:r=e
 with r:
  raw=r.read();body=json.loads(raw) if 'json' in r.headers.get('Content-Type','') else raw
  if path=='/api/login' and r.status==200:cookie=r.headers['Set-Cookie'].split(';')[0]
  requests.append({'path':path,'payload':{'username':payload['username'],'password':'REDACTED_SYNTHETIC'} if path=='/api/login' else payload,'HTTP':r.status,'response':body if isinstance(body,dict) else {'bytes':len(raw),'sha256':hashlib.sha256(raw).hexdigest()}});return r.status,body
def login(user='officer'):assert http('/api/login',{'username':'v330.'+user,'password':'LocalV330FixtureOnly!'})[0]==200
def check(id,d):outcomes.append({'id':'INDEPENDENT.R5.GUARDS.'+id,'outcome':'PASS','details':d});save('PARTIAL.json',outcomes)
try:
 tids=task_seeds();rid=violation_seed();service,thread,url=f.http_service();login()
 for kind in ('protocol','supplier','authority','amcu','termination','violation'):
  if kind=='protocol':route='/api/protocol/generate';payload=protocol_payload('INDEPENDENT-R5-GUARDS');assert http('/api/protocol/readiness',payload)[1]['ready']
  elif kind=='violation':route='/api/violation-reports/'+rid+'/protocol/generate';payload={};assert http('/api/violation-reports/'+rid)[0]==200
  else:route='/api/operational-tasks/'+tids[kind]+'/documents/'+ACTIONS[kind];payload={}
  status,result=http(route,payload);assert status in (200,201);download=result['download_url'] if kind in ('protocol','violation') else '/api/operational-tasks/'+tids[kind]+'/documents/'+result['document']['id']+'/download';code,raw=http(download);assert code==200 and zipfile.is_zipfile(io.BytesIO(raw));baseline=snapshot();officer=cookie;cookie='';anonymous=http(download)[0];assert anonymous==401;cookie=officer;login('viewer');denied=http(route,payload)[0];assert denied==403;login();assert snapshot()==baseline
  detail={'anonymousDownload':anonymous,'viewerGeneration':denied,'before':baseline}
  if kind=='protocol':
   duplicate,body=http(route,payload);assert duplicate==409 and snapshot()==baseline
   with S.db() as c:S.formed_protocols.cancel(c,result['protocol_id'],'v330.officer',True,'Own version regression prerequisite')
   status,new=http(route,payload);assert status==200
   with S.db() as c:version=c.execute('SELECT version FROM formed_protocols WHERE id=?',(new['protocol_id'],)).fetchone()[0]
   assert version==2 and all(snapshot()['files'].get(p)==h for p,h in baseline['files'].items());detail.update(duplicateHTTP=duplicate,nextVersion=version)
  elif kind=='violation':
   with S.db() as c:old=c.execute('SELECT decision_justification FROM violation_report_reviews WHERE report_id=?',(rid,)).fetchone()[0];c.execute("UPDATE violation_report_reviews SET decision_justification='' WHERE report_id=?",(rid,))
   code,body=http(route,payload);assert code in (409,422)
   with S.db() as c:c.execute('UPDATE violation_report_reviews SET decision_justification=? WHERE report_id=?',(old,rid))
   assert snapshot()==baseline;detail['readinessHTTP']=code
  else:
   bad,body=http(route,{'template_key':'FORBIDDEN_OWN_CLIENT','path':'../outside.docx'});assert bad==422 and snapshot()==baseline
   other=tids['amcu'] if kind in ('supplier','authority') else tids['supplier'];wrong,body=http('/api/operational-tasks/'+other+'/documents/'+ACTIONS[kind],{});assert wrong==422 and snapshot()==baseline
   previous=result['document']['version'];status,new=http(route,{});assert status==201 and new['document']['version']==previous+1 and all(snapshot()['files'].get(p)==h for p,h in baseline['files'].items());detail.update(forbiddenContextHTTP=bad,wrongTaskTypeHTTP=wrong,nextVersion=new['document']['version'])
  detail['after']=snapshot();save(kind+'-RAW.json',detail);check(kind,{'raw':kind+'-RAW.json','actualACLReadinessVersionGuards':True})
 save('RESULT.json',{'status':'PASS_INDEPENDENT_GENERATION_GUARDS','mode':f.MODE,'outcomes':outcomes,'Linux':'ACTUAL_NATIVE_CONTROL_ONLY','release':'NO_GO'})
except BaseException:save('FAILURE.json',{'traceback':traceback.format_exc(),'outcomes':outcomes});raise
finally:
 save('REQUESTS.json',requests);save('LOADED-SOURCES.json',loaded)
 if service:service.shutdown();service.server_close();thread.join(10)
 save('FINAL-STATE.json',snapshot());f.cleanup();save('CLEANUP.json',{'fixtureRemoved':not f.TEMP.exists(),'serverStopped':service is None or not thread.is_alive(),'primaryEvidencePreserved':True})
