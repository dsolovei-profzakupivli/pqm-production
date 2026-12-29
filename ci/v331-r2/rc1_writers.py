"""RC1 stock HTTP writers. No SQL substitutes for accepted mutations.

Synthetic SQL below is limited to prerequisites. Every measured mutation uses
the shipped handler, actor, connection factory and transaction boundary.
"""
from pathlib import Path
import hashlib,io,json,threading,time,urllib.request,urllib.error,urllib.parse,uuid
PREFIX='V332R1.RC1.'
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
class Writers:
 def __init__(self,f,out):
  self.f=f;self.S=f.server;self.out=Path(out);self.requests=[];self.admissions={};self.windows={};self.results=[];self.lock=threading.RLock();self.sessions={};self.threads=[];self.errors=[];self.stop=threading.Event();self.owner={};self.current=None
  from adapters.resource_v4 import Journal
  self.out.mkdir(parents=True,exist_ok=True);self.http_ledger=Journal(self.out/'writer-http.jsonl');self.http_sequence=0;self.http_closed=False
 def save(self,name,data):
  p=self.out/name;p.parent.mkdir(parents=True,exist_ok=True)
  with self.lock:
   with p.open('w',encoding='utf8')as h:json.dump(data,h,ensure_ascii=False,indent=2,default=str);h.flush()
 def event(self,kind,record):
  with self.lock:
   self.http_sequence+=1;self.http_ledger.put({'seq':self.http_sequence,'event':kind,'pid':__import__('os').getpid(),'record':dict(record)})
 def readback(self,r):
  with self.lock:
   if 'readback_ns'not in r:r['readback_ns']=time.monotonic_ns();self.event('readback',r)
 def close(self):
  if self.http_closed:return
  self.event('collector-finish',{'binding':self.owner,'finished_ns':time.monotonic_ns()})
  self.http_ledger.close();self.http_closed=True;self.save('writer-requests.json',self.requests);p=self.out/'writer-http.jsonl';self.save('writer-http-ledger.json',{'binding':self.owner,'ledger':p.name,'bytes':p.stat().st_size,'sha256':sha(p),'events':self.http_sequence,'closed':True})
 def handler(self,base):
  owner=self
  class Admission(base):
   def _do_GET(self):owner.admit(self);return super()._do_GET()
   def _do_PATCH(self):owner.admit(self);return super()._do_PATCH()
   def _do_POST(self):owner.admit(self);return super()._do_POST()
   def _reader_cycle_api(self,path):owner.admit(self);return super()._reader_cycle_api(path)
  return Admission
 def admit(self,handler):
  token=handler.headers.get('X-PQM-RC1-Request')
  if token:
   phase=self.current;state=self.phase_state(phase)if phase in self.windows else None
   with self.lock:
    assert token not in self.admissions,'DUPLICATE_HTTP_ADMISSION'
    self.admissions[token]={'at_ns':time.monotonic_ns(),'phase':phase,'phaseState':state,'path':handler.path,'actor':getattr(handler,'auth_user',None),'role':getattr(handler,'auth_role',None),'officerID':getattr(handler,'auth_officer_id',None)}
 def phase_state(self,phase):
  if phase not in self.windows:return {'alive':False,'reason':'NO_MEASURED_WINDOW'}
  frame=self.windows[phase]
  with self.S.db()as con:
   if phase=='apply':
    row=con.execute("SELECT cycle_id,phase,payload FROM google_reader_current WHERE sheet='ЮО'").fetchone();payload=json.loads(row['payload'])if row else{}
    alive=bool(row and row['phase']=='applying'and row['cycle_id']==frame['cycleID']and payload.get('owner')==self.f.reader.PROCESS)
    return {'alive':alive,'cycleID':row['cycle_id']if row else None,'state':row['phase']if row else None,'sourceProcessOwner':payload.get('owner'),'expectedProcessOwner':self.f.reader.PROCESS,'observed_ns':time.monotonic_ns()}
   if phase=='nazk':
    import reference_directories as refs
    state=con.execute("SELECT last_status,last_owner,last_trigger FROM scheduler_job_state WHERE job_key='nazk_registry'").fetchone();lease=con.execute("SELECT * FROM scheduler_job_leases WHERE job_key='nazk_registry'").fetchone()
    with refs.NAZK_ACTIVE_LOCK:active=bool(refs.NAZK_ACTIVE)
    alive=bool(state and lease and active and state['last_status']=='running'and state['last_trigger']=='manual'and state['last_owner']==lease['owner_id']and self.S.scheduler_runtime.lease_is_current(con,'nazk_registry',lease['owner_id']))
    if alive:
     with self.lock:
      if 'leaseToken'not in frame:frame['leaseToken']=lease['owner_id']
      alive=lease['owner_id']==frame['leaseToken']
    return {'alive':alive,'leaseToken':lease['owner_id']if lease else None,'expectedLeaseToken':frame.get('leaseToken'),'active':active,'state':state['last_status']if state else None,'observed_ns':time.monotonic_ns()}
  return {'alive':False,'reason':'UNKNOWN_PHASE'}
 def start(self,url):
  self.url=url
  for role in ('admin','officer'):
   code,body,rec=self.http('/api/login',{'username':'v330.'+role,'password':'LocalV330FixtureOnly!'},role=role)
   assert code==200
 def http(self,path,body=None,*,method=None,role='officer',on_dispatch=None):
  token=uuid.uuid4().hex;r={'requestID':token,'path':path,'method':method or ('POST'if body is not None else'GET'),'role':role,'dispatch_ns':time.monotonic_ns(),'phase':self.current}
  with self.lock:self.requests.append(r);self.event('dispatch',r)
  q=urllib.request.Request(self.url+path,data=json.dumps(body,ensure_ascii=False).encode()if body is not None else None,method=r['method'],headers={'Cookie':self.sessions.get(role,''),'Content-Type':'application/json','Origin':self.url,'Referer':self.url+'/','X-PQM-RC1-Request':token})
  try:
   if on_dispatch is not None:on_dispatch(r)
   try:h=urllib.request.urlopen(q,timeout=60)
   except urllib.error.HTTPError as e:h=e
   with h:
    raw=h.read();data=json.loads(raw)if 'json'in h.headers.get('Content-Type','')else raw
    if path=='/api/login'and h.status==200:self.sessions[role]=h.headers['Set-Cookie'].split(';')[0]
    with self.lock:r.update(response_ns=time.monotonic_ns(),HTTP=h.status,body=data if isinstance(data,dict)else{'bytes':len(raw),'sha256':hashlib.sha256(raw).hexdigest()},headers={k:v for k,v in h.headers.items()if k.lower()!='set-cookie'})
    return h.status,data,r
  except BaseException as e:
   with self.lock:r.update(error=repr(e),response_ns=time.monotonic_ns())
   raise
  finally:
   with self.lock:r['admission']=self.admissions.get(token);self.event('response',r)
 def rows(self,sql,args=()):
  with self.S.db()as con:return [dict(r)for r in con.execute(sql,args)]
 def pending(self,codes):
  """Additional pending applications of existing supplier codes; no new cohort."""
  self.pending_ids={};self.protocol_ids=[];self.officer='СВІТЛАНА НАМЯСЕНКО';self.metadata='rc1_'+uuid.uuid4().hex
  with self.S.db()as con:
   con.execute('UPDATE authorized_officers SET full_name=? WHERE id=33001',(self.officer,))
   con.execute("UPDATE frameworks SET raw_json=? WHERE id='v330'",(json.dumps({'qualificationPeriod':{'endDate':'2099-01-01'}}),))
   for i,key in enumerate(('field.apply','field.nazk','decision.apply','decision.nazk','bulk.apply.0','bulk.apply.1','bulk.nazk.0','bulk.nazk.1','protocol.0','protocol.1','background')):
    code=codes[i%len(codes)];sid='rc1-'+uuid.uuid4().hex;qid='rc1-q-'+uuid.uuid4().hex;self.pending_ids[key]=sid
    row=con.execute('SELECT * FROM submissions WHERE supplier_code=? ORDER BY id LIMIT 1',(code,)).fetchone();assert row
    raw=json.loads(row['raw_json']);tenderers=raw.get('tenderers')or[]
    if tenderers:tenderers[0].setdefault('contactPoint',{})['email']='rc1-supplier@example.invalid'
    con.execute('INSERT INTO submissions(id,framework_id,supplier_code,supplier_name,date_published,raw_json,synced_at,qualification_id)VALUES(?,?,?,?,?,?,?,?)',(sid,'v330',code,row['supplier_name'],'2026-12-23',json.dumps(raw,ensure_ascii=False),'2026-12-23',qid))
    con.execute("INSERT INTO qualifications(id,framework_id,submission_id,status,raw_json,synced_at)VALUES(?,'v330',?,'pending','{}','2026-12-23')",(qid,sid))
    con.execute('INSERT INTO application_fields(submission_id,notes,protocol_officer,compliance_status,compliance_comments,protocol_remarks,manager_name,protocol_number,protocol_date,protocol_decision)VALUES(?,?,?,?,?,?,?,?,?,?)',(sid,'RC1 initial '+key,self.officer,'rejected','Пакет документів неповний','Немає необхідного документа','Іваненко Іван Іванович','RC1-TWO'if key.startswith('protocol.')else'','2026-12-23','reject'if key.startswith('protocol.')else''))
    if key.startswith('protocol.'):self.protocol_ids.append(sid)
  self.code=codes[0]
 def document_transport(self,*,pdf=False):
  """Own bytes at the existing download transport boundary; stock analysis/store."""
  self.restore_document_transport=lambda:None
  document={'id':'rc1-mvs-input','title':'Витяг МВС RC1.txt','url':'https://example.invalid/rc1/document','format':'text/plain'}
  content='Власний синтетичний документ RC1. Не офіційний доказ.'.encode()
  if pdf:
   import base64
   content=base64.b64decode((Path(__file__).resolve().parent/'fixtures/background-positive.pdf.b64').read_bytes(),validate=False)
   assert len(content)==1051617 and hashlib.sha256(content).hexdigest()=='26a9b24253d9f627a7c78e274a74dd10ec902aa2aff8377a6fb0efeb3d4f6544','EXACT_POSITIVE_PDF_FIXTURE'
   document.update(title='Власний синтетичний витяг МВС RC1.pdf',format='application/pdf')
  with self.S.db()as con:
   con.execute('UPDATE submissions SET documents_json=? WHERE id=?',(json.dumps([document]),self.pending_ids['background']))
   existing={'category_results':{'experience':{'checks':[{'key':'contract_experience','status':'neutral','detail':'RC1 prior category'}],'status':'neutral','checked_at':'2026-12-22'}}}
   con.execute('UPDATE application_fields SET document_check_result_json=? WHERE submission_id=?',(json.dumps(existing),self.pending_ids['background']))
  boundary=self.S.sandbox_runtime if self.S.SANDBOX_MODE else urllib.request
  attribute='external_read_open'if self.S.SANDBOX_MODE else'urlopen';native=getattr(boundary,attribute)
  def opener(request,*args,**kwargs):
   if getattr(request,'full_url',str(request))==document['url']:
    result=io.BytesIO(content);result.headers={'Content-Length':str(len(content)),'Content-Type':document['format']};return result
   return native(request,*args,**kwargs)
  setattr(boundary,attribute,opener)
  self.restore_document_transport=lambda:setattr(boundary,attribute,native)
 def document_name_prerequisite(self):
  """Valid declinable synthetic name in the existing first planned Google row.

  Keeps its long payload and all population/freshness/manager/task invariants.
  No persisted source row or historical assertion is edited.
  """
  row=self.f.GOOGLE_ROWS['ЮО'][0];assert row[1]==self.code
  before={'full':row[13],'short':row[14]};row[13]='ТОВАРИСТВО З ОБМЕЖЕНОЮ ВІДПОВІДАЛЬНІСТЮ "'+('н'*512)+'"';row[14]='ТОВ "RC1-XX'+('с'*256)+'"'
  assert len(row[13])>=len(before['full'])and len(row[14])>=len(before['short'])
  self.save('document-name-prerequisite.json',{'supplierCode':self.code,'before':before,'plannedAfter':{'full':row[13],'short':row[14]},'persistedSourceChanges':0,'onlyOwnFixture':True})
 def fields(self,sid):return self.rows('SELECT * FROM application_fields WHERE submission_id=?',(sid,))
 def audit(self,sid):return self.rows('SELECT * FROM audit_log WHERE submission_id=? ORDER BY id',(sid,))
 def result(self,id,requests,details):
  now=time.monotonic_ns()
  for r in requests:self.readback(r)
  entry={'id':PREFIX+id,'outcome':'PASS','requests':[r['requestID']for r in requests],'details':details}
  with self.lock:self.results.append(entry);self.save('writer-results.json',self.results)
  return entry
 def patch(self,id,sid,payload,field,value,*,audit_delta=1):
  before=self.fields(sid);audit=self.audit(sid);status,data,r=self.http('/api/applications/'+sid,payload,method='PATCH');after=self.fields(sid);events=self.audit(sid)
  proof={'before':before,'after':after,'auditBefore':audit,'auditAfter':events};self.save(id+'-readback.json',proof)
  assert status==200 and data.get('saved')and after[0][field]==value,(id,status,data,proof)
  assert after[0]['updated_by']=='v330.officer' and len(events)==len(audit)+audit_delta,(id,proof)
  new=events[len(audit):];assert all(x['changed_by']=='v330.officer'for x in new)
  self.readback(r)
  return r,proof
 def field(self,phase):
  id='W02.field.'+phase;sid=self.pending_ids['field.'+phase];value='RC1 field '+phase
  r,p=self.patch(id,sid,{'notes':value},'notes',value);return self.result(id,[r],p)
 def decision(self,phase):
  id='W03.decision.'+phase;sid=self.pending_ids['decision.'+phase];before=self.rows('SELECT * FROM submissions WHERE id=?',(sid,));q=self.rows('SELECT * FROM qualifications WHERE submission_id=?',(sid,))
  r,p=self.patch(id,sid,{'protocol_decision':'reject'},'protocol_decision','reject',audit_delta=2)
  assert self.rows('SELECT * FROM submissions WHERE id=?',(sid,))==before and self.rows('SELECT * FROM qualifications WHERE submission_id=?',(sid,))==q
  with self.S.db()as con:expected=self.S.canonical_officer_identity(con,'v330.officer',33001)
  assert p['after'][0]['review_officer']==expected and expected
  return self.result(id,[r],p)
 def bulk(self,phase):
  id='W04.bulk.'+phase;rs=[];proof=[]
  for i in range(2):
   sid=self.pending_ids['bulk.'+phase+'.'+str(i)];old=self.fields(sid)[0]['notes'];value='RC1 bulk '+phase+str(i);r,p=self.patch(id+'.'+str(i),sid,{'notes':value,'_expected_values':{'notes':old}},'notes',value);rs.append(r);proof.append(p)
  return self.result(id,rs,{'children':proof,'atomicity':'PER_ROW_STOCK_TRANSACTION'})
 def metadata_write(self,phase):
  id='W06.metadata.'+phase;kind='nazk_supplier_request';args=(kind,self.metadata)
  before=self.rows('SELECT * FROM document_metadata_templates WHERE document_type=? AND metadata_key=?',args);events=self.rows('SELECT * FROM document_metadata_template_events WHERE document_type=? AND metadata_key=? ORDER BY id',args)
  payload={'document_type':kind,'metadata_key':self.metadata,'label':'RC1 current metadata','template_text':'Власний RC1 '+phase}
  route='/api/admin/document-metadata'+(''if phase=='apply'else'/'+kind+'/'+self.metadata)
  status,data,r=self.http(route,payload,role='admin');after=self.rows('SELECT * FROM document_metadata_templates WHERE document_type=? AND metadata_key=?',args);new=self.rows('SELECT * FROM document_metadata_template_events WHERE document_type=? AND metadata_key=? ORDER BY id',args)
  assert status==(201 if phase=='apply'else 200) and data['saved']and data['changed'],(id,status,data)
  assert len(after)==1 and after[0]['template_text']==payload['template_text'] and after[0]['version']==(1 if phase=='apply'else 2)and after[0]['updated_by']=='v330.admin'
  assert len(new)==len(events)+1 and new[-1]['changed_by']=='v330.admin' and new[-1]['action']==('created'if phase=='apply'else'updated')
  return self.result(id,[r],{'before':before,'after':after,'eventsBefore':events,'eventsAfter':new})
 def protocol(self):
  id='W08.protocol.apply';payload={'protocol_number':'RC1-TWO','submission_ids':self.protocol_ids};before={s:(self.fields(s),self.audit(s))for s in self.protocol_ids}
  status,data,r=self.http('/api/protocol/generate',payload);assert status==200,(id,status,data)
  rows=self.rows('SELECT * FROM formed_protocols WHERE id=?',(data['protocol_id'],));members=self.rows('SELECT * FROM formed_protocol_members WHERE protocol_id=?',(data['protocol_id'],));assert len(rows)==1 and rows[0]['version']==1 and rows[0]['created_by']=='v330.officer'and len(members)==2
  after={s:(self.fields(s),self.audit(s))for s in self.protocol_ids}
  for s in self.protocol_ids:
   assert len(after[s][1])==len(before[s][1])+1 and after[s][1][-1]['changed_by']=='v330.officer'
   assert after[s][0][0]['generated_protocol_number']=='RC1-TWO'and after[s][0][0]['generated_protocol_decision']=='reject'and after[s][0][0]['protocol_generated_at']
  status,raw,download=self.http(data['download_url']);assert status==200 and hashlib.sha256(raw).hexdigest()==rows[0]['document_sha256'] and sha(self.S.PROTOCOLS_DIR/rows[0]['document_path'])==rows[0]['document_sha256']
  return self.result(id,[r],{'rows':rows,'members':members,'before':before,'after':after,'download':download})
 def note(self,phase,index,*,before_dispatch=None):
  value='RC1 officer '+phase+' '+str(index);args=(self.code,);before=self.rows('SELECT * FROM supplier_notes WHERE supplier_code=?',args);events=self.rows('SELECT * FROM supplier_note_events WHERE supplier_code=? ORDER BY id',args)
  # Both read-only prerequisites precede the final eligibility sample.
  # A declined attempt has no HTTP token, request, mutation or accounting row.
  if before_dispatch is not None and not before_dispatch():return None
  status,data,r=self.http('/api/suppliers/'+self.code+'/note',{'note':value},method='PATCH');after=self.rows('SELECT * FROM supplier_notes WHERE supplier_code=?',args);new=self.rows('SELECT * FROM supplier_note_events WHERE supplier_code=? ORDER BY id',args)
  assert status==200 and data['saved'] and after[0]['note']==value and after[0]['updated_by']=='v330.officer'
  assert len(new)==len(events)+1 and new[-1]['changed_by']=='v330.officer' and new[-1]['new_note']==value
  assert new[-1]['old_note']==(before[0]['note']if before else'')
  self.readback(r);return r,{'before':before,'after':after,'event':new[-1]}
 def run_finite(self,phase):
  try:
   cases=[lambda:self.field(phase),lambda:self.decision(phase),lambda:self.bulk(phase),lambda:self.metadata_write(phase)]
   if phase=='apply':cases.append(self.protocol)
   for case in cases:
    assert self.phase_state(phase)['alive'],'NOT_EXERCISED_PHASE_ALREADY_FINISHED'
    case()
  except BaseException as e:
   import traceback
   self.errors.append({'phase':phase,'error':repr(e),'traceback':traceback.format_exc()});self.save('writer-primary-errors.json',self.errors)
 def card(self,tid):
  code,data,_=self.http('/api/operational-tasks/'+tid);assert code==200;return data
 def evidence(self,tid):
  id='W05.evidence.nazk';item=self.card(tid);cid=item['nazk_check_id']
  queries={'evidence':('SELECT * FROM supplier_nazk_check_evidence WHERE check_id=? ORDER BY id',(cid,)),
    'checkEvents':('SELECT * FROM supplier_nazk_check_events WHERE check_id=? ORDER BY id',(cid,)),
    'taskEvents':('SELECT * FROM operational_task_events WHERE task_id=? ORDER BY id',(tid,)),
    'proof':('SELECT * FROM nazk_v33_proofs WHERE check_id=? ORDER BY id',(cid,))}
  before={k:self.rows(*q)for k,q in queries.items()}
  payload={'source':'supplier','information_source':'other','information_result':'neutral','response_date':'2026-12-23','incoming_number':'RC1-INFO','reference_url':'https://example.invalid/rc1/main','summary':'Власний нейтральний висновок RC1','comment':'Ізольована перевірка документування без спростування або завершення','record_ids':[r['source_id']for r in item['nazk_records']],
   'supporting_documents':[{'kind':'mvs_extract','date':'2026-12-22','number':'RC1-MVS','url':'https://example.invalid/rc1/mvs'},{'kind':'court_decision','date':'2025-01-01','number':'RC1-COURT','url':'https://example.invalid/rc1/court'}],
   'record_fingerprints':{r['source_id']:r['fact_fingerprint']for r in item['nazk_records']},'expected_version':item['version'],'expected_manager_id':item['current_manager']['id'],'expected_tax_id':item['nazk_current_state'].get('person_tax_id')or'','expected_manager_tax_id':item['identity_edit_context'].get('manager_value')or''}
  status,data,r=self.http('/api/operational-tasks/'+tid+'/responses',payload);after={k:self.rows(*q)for k,q in queries.items()};fresh=self.card(tid)
  self.save(id+'-readback.json',{'before':before,'after':after,'card':fresh,'HTTP':status,'response':data})
  assert status==200 and fresh['version']==item['version']+1 and fresh['status']==item['status'],(id,status,data)
  assert len(after['evidence'])==len(before['evidence'])+1 and after['proof']==before['proof']
  new=after['checkEvents'][len(before['checkEvents']):];assert len(new)==1 and new[0]['event_type']=='information_processed_v332'
  newtask=after['taskEvents'][len(before['taskEvents']):];assert len(newtask)==1 and newtask[0]['event_type']=='response_received'
  assert new[0]['event_by']==newtask[0]['actor']==after['evidence'][-1]['recorded_by']=='v330.officer'
  response=next(x for x in fresh['responses']if x['id']==after['evidence'][-1]['id']);assert len(response['processing']['documents'])==3 and not response['proofs']
  return self.result(id,[r],{'before':before,'after':after,'card':fresh})
 def task_document(self,tid):
  id='W07.document.nazk';before=self.card(tid);docs=self.rows('SELECT * FROM generated_documents WHERE task_id=? ORDER BY rowid',(tid,));events=self.rows('SELECT * FROM operational_task_events WHERE task_id=? ORDER BY id',(tid,))
  status,data,r=self.http('/api/operational-tasks/'+tid+'/documents/nazk-supplier-request',{});assert status==201,(id,status,data)
  after=self.card(tid);new=self.rows('SELECT * FROM generated_documents WHERE task_id=? ORDER BY rowid',(tid,));ev=self.rows('SELECT * FROM operational_task_events WHERE task_id=? ORDER BY id',(tid,))
  assert len(new)==len(docs)+1 and after['version']==before['version']and after['status']==before['status']
  assert len(ev)==len(events)+1 and ev[-1]['event_type']=='supplier_request_generated'
  row=new[-1];assert row['version']==max((x['version']for x in docs),default=0)+1
  assert row['created_by']==ev[-1]['actor']=='v330.officer'
  code,body,download=self.http('/api/operational-tasks/'+tid+'/documents/'+row['id']+'/download');assert code==200 and hashlib.sha256(body).hexdigest()==row['sha256']
  return self.result(id,[r],{'before':docs,'after':new,'taskBefore':before,'taskAfter':after,'eventsBefore':events,'eventsAfter':ev,'download':download})
 def unknown_prerequisite(self,tid):
  """One owner-approved actual HTTP prerequisite, explicitly outside mandatory35."""
  item=self.card(tid);manager=item['current_manager'];checkid=item['nazk_check_id'];queries={'supplier_managers':('SELECT * FROM supplier_managers WHERE id=?',(manager['id'],)),'supplier_nazk_checks':('SELECT * FROM supplier_nazk_checks WHERE id=?',(checkid,)),'operational_tasks':('SELECT * FROM operational_tasks WHERE id=?',(tid,)),'operational_task_events':('SELECT * FROM operational_task_events WHERE task_id=? ORDER BY id',(tid,)),'nazk_v33_proofs':('SELECT * FROM nazk_v33_proofs WHERE check_id=? ORDER BY id',(checkid,))};before={n:self.rows(*q)for n,q in queries.items()}
  assert not manager.get('manager_tax_id')and not item['nazk_current_state'].get('person_tax_id')
  payload={'unknown':True,'manager_tax_id':'','expected_version':item['version'],'expected_manager_id':manager['id'],'expected_tax_id':'','expected_manager_tax_id':''}
  code,data,r=self.http('/api/operational-tasks/'+tid+'/manager-tax-id',payload);fresh=self.card(tid);after={n:self.rows(*q)for n,q in queries.items()}
  assert code==200 and fresh['version']==item['version']+1 and fresh['source_context']['rnokpp_unknown']is True and fresh['current_manager']['id']==manager['id'] and fresh['status']==item['status'],(code,data)
  assert after['nazk_v33_proofs']==before['nazk_v33_proofs']and len(after['supplier_managers'])==len(before['supplier_managers'])and len(after['operational_tasks'])==len(before['operational_tasks'])
  assert len(after['operational_task_events'])==len(before['operational_task_events'])+1 and after['operational_task_events'][-1]['event_type']=='manager_identity_corrected'
  changes={n:{'before':[x for x,y in zip(before[n],after[n])if x!=y],'after':[y for x,y in zip(before[n],after[n])if x!=y]}for n in('supplier_managers','supplier_nazk_checks','operational_tasks')}
  assert all(len(d['before'])==len(d['after'])==1 for d in changes.values()),'PREREQUISITE_CHANGED_UNRELATED_ROWS'
  self.readback(r);self.save('W07-approved-prerequisite.json',{'ownerApproved':True,'mandatory35AdditionalIDs':0,'request':r,'beforeCard':item,'afterCard':fresh,'exactChanges':changes,'newEvent':after['operational_task_events'][-1],'proofsUnchanged':True});return fresh
 def background(self):
  id='W09.background.nazk';sid=self.pending_ids['background'];before=self.fields(sid);previous=json.loads(before[0]['document_check_result_json'])
  # Owner-approved route clarification: current UI GET with an actual selection.
  selection=urllib.parse.quote(json.dumps({'0':['mvs']}));code,data,r=self.http('/api/applications/'+sid+'/verify-documents/start?selection='+selection);assert code==202,(code,data)
  jobid=data['job_id'];deadline=time.monotonic()+600
  while True:
   code,state,_=self.http('/api/document-check-jobs/'+jobid+'?submission_id='+sid);assert code==200,(code,state)
   if state['status']!='running':break
   assert time.monotonic()<deadline,'EXISTING_DOCUMENT_JOB_DEADLINE';time.sleep(.1)
  after=self.fields(sid);result=json.loads(after[0]['document_check_result_json']);self.save(id+'-readback.json',{'before':before,'after':after,'job':state})
  assert state['status']=='complete',(id,state)
  assert result['document_check_job_id']==jobid and result['checks'] and after[0]['document_checked_at'] and after[0]['document_check_summary'] and after[0]['updated_by']=='PQM manual document check'
  assert result['category_results']['experience']==previous['category_results']['experience']
  with self.lock:r['terminal_ns']=time.monotonic_ns()
  return self.result(id,[r],{'before':before,'after':after,'job':state})
