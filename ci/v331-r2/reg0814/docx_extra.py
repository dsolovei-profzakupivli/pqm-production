def run(g):
 import json,uuid,zipfile,io
 from lxml import etree
 S=g['S'];f=g['f'];call=g['call'];R=g['R'];check=g['check'];ds=g['ds'];checks=[]
 def save_forms(source,label,person=False):
  context=call('/api/declensions/context','POST',source)
  r=call('/api/declensions/name-versions','POST',{**source,'descriptor_digest':context['descriptor_digest'],'reuse_digest':context['reuse_digest'],'expected_identity_revision':context['identity_revision'],'request_id':str(uuid.uuid4())})['record']
  fields={kind+'.'+case:'ВЛАСНЕ '+label+' '+kind+' '+case for kind in (['full'] if person else ['full','short']) for case in ds.CASES}
  review=call('/api/declensions/review','POST',{'name_version_id':r['name_version_id'],'fields':fields})
  call('/api/declensions/records/'+r['name_version_id'],'PATCH',{'expected_revision':r['edit_revision'],'fields':fields,'request_id':str(uuid.uuid4()),'field_receipts':review['field_receipts'],'statement_version':review['statement_version']})
  return fields
 def verify_doc(document,label,expected):
  raw=call(document['download_url']);(R/('OWN-'+label+'.docx')).write_bytes(raw)
  with zipfile.ZipFile(io.BytesIO(raw)) as z:
   for p in z.namelist():
    if p.endswith(('.xml','.rels')):etree.fromstring(z.read(p))
   text='\n'.join(''.join(n.text or '' for n in etree.fromstring(z.read(p)).iter()) for p in z.namelist() if p.startswith('word/') and p.endswith('.xml'))
  check(label+' no unresolved token', '{{' not in text)
  for x in expected:check(label+' saved form '+x,x in text)
  checks.append({'label':label,'PASS':True,'expectedSavedForms':expected})
 # Real task, manager and registry records; only upstream transport is synthetic.
 code='00776655';person='ТЕСТЕНКО ТЕСТ ТЕСТОВИЧ';tax='0123456789'
 with S.db() as c:
  f.seed(c,code,commit=False,full_name='ТОВ «НЕЗАЛЕЖНИЙ НАЗК»',short_name='ТОВ «ННАЗК»')
  org={'identifier':{'id':code,'legalName':'ТОВ «НЕЗАЛЕЖНИЙ НАЗК»'},'name':'ТОВ «НЕЗАЛЕЖНИЙ НАЗК»','contactPoint':{'email':'synthetic@example.invalid'},'legalForm':'legal_entity'}
  c.execute('UPDATE submissions SET qualification_id=?,raw_json=? WHERE supplier_code=?',('own-q-'+code,json.dumps({'tenderers':[org]},ensure_ascii=False),code))
  c.execute("INSERT INTO application_fields(submission_id,manager_name)VALUES(?,?)",('v330-'+code,person))
  c.execute("INSERT INTO qualifications(id,framework_id,submission_id,status,raw_json,synced_at)VALUES(?,'v330',?,'active','{}','2026-12-29')",('own-q-'+code,'v330-'+code))
  c.execute("INSERT INTO registry_contracts(id,framework_id,qualification_id,supplier_code,status,raw_json,synced_at)VALUES(?,'v330',?,?,'active','{}','2026-12-29')",('own-rc-'+code,'own-q-'+code,code))
  S.establish_current_supplier_manager(c,code,person,observed_at='2026-12-29T12:00:00+02:00',literal_code=True)
  c.execute('UPDATE supplier_managers SET manager_tax_id=?,manager_tax_id_verified_at=?,manager_tax_id_verified_by=? WHERE supplier_code=?',(tax,'2026-12-29','v330.admin',code))
  c.execute("INSERT INTO nazk_registry(source_id,full_name,sentence_date,punishment_start,court_case_number,decision_url,raw_json)VALUES('own-reg08-nazk',?,'2025-01-01','2025-12-01','OWN-1','https://example.invalid/nazk','{}')",(person,))
  import nazk_v33
  nazk_v33.reconcile(c,code)
  task=c.execute("SELECT id FROM operational_tasks WHERE supplier_code=? AND task_type='nazk_check' AND status NOT IN('completed','cancelled')",(code,)).fetchone()[0]
  c.execute('UPDATE operational_tasks SET assigned_officer_id=33000 WHERE id=?',(task,));c.execute("UPDATE supplier_nazk_checks SET responsible_officer_id=33000,responsible_officer_name='ТЕСТОВА УО' WHERE supplier_code=?",(code,))
 S.refresh_supplier_registry_summary()
 supplier_source={'source_context':{'kind':'operational_task','id':task,'document_type':'nazk_supplier_request'}}
 supplier_fields=save_forms(supplier_source,'НАЗК ПОСТАЧАЛЬНИК')
 manager_source={'source_context':{'kind':'operational_task','id':task,'document_type':'nazk_supplier_request','name_target':'manager'}}
 manager_fields=save_forms(manager_source,'НАЗК КЕРІВНИК',person=True)
 context=call('/api/declensions/context','POST',supplier_source);check('OWN NAZK actual requirements all saved',all(x['status']=='resolved' for x in context['requirements']))
 document=call('/api/operational-tasks/'+task+'/documents/nazk-supplier-request','POST',{},201)['document']
 verify_doc(document,'NAZK',[manager_fields['full.genitive']]);check('OWN NAZK revision receipt',bool(document.get('metadata',{}).get('_declension_receipt',{}).get('form_revisions')))
 # Automatic P49.2: raw upstream records pass through the real backend resolver.
 rid='own-reg08-report';tid='own-reg08-tender';customer='ДЕМО ЦЕНТР НЕЗАЛЕЖНОГО ЗАМОВНИКА';cc='00998877'
 def org(code,name):return {'identifier':{'id':code,'legalName':name},'name':name}
 report={'id':rid,'violationReportID':'UA-D-2026-09-01-009988','status':'pending','datePublished':'2026-09-01T10:00:00+03:00','dateCreated':'2026-09-01T10:00:00+03:00','dateModified':'2026-09-01T10:00:00+03:00','defendantPeriod':{'endDate':'2026-09-05T18:00:00+03:00'},'tender_id':tid,'author':org(cc,customer),'defendants':[org(g['code'],g['full'])],'authority':org(S.ORGANIZER_EDRPOU,'СИНТЕТИЧНИЙ ОРГАНІЗАТОР'),'details':{'reason':'signingRefusal','description':'Синтетичне звернення','documents':[]},'defendantStatements':[],'decisions':[]}
 tender={'id':tid,'tenderID':'UA-2026-09-01-009988-a','date':'2026-09-01T08:00:00+03:00','dateCreated':'2026-09-01T08:00:00+03:00','datePublished':'2026-09-01T08:00:00+03:00','status':'active.qualification','items':[{'classification':{'id':'30190000-7','scheme':'ДК021'},'description':'Синтетичний предмет'}],'awards':[],'bids':[],'contracts':[],'criteria':[],'procuringEntity':report['author']}
 old_api=S.api_get
 def upstream(path,*args,**kwargs):
  if 'violation_reports' in str(path) or 'violationReports' in str(path):return {'data':report}
  if 'tenders' in str(path):return {'data':tender}
  raise RuntimeError('Unexpected upstream request in owned fixture')
 S.api_get=upstream
 try:
  S.save_violation_report(report)
  with S.db() as c:c.execute("INSERT INTO violation_report_reviews(report_id,review_status,assigned_officer,assigned_officer_id,internal_decision,decision_justification,protocol_number,protocol_date,customer_verified_full_name,customer_verified_short_name,written_refusal_date,written_refusal_number,written_refusal_url,updated_at,updated_by)VALUES(?,'in_review','ТЕСТОВА УО',33000,'decline','Власне перевірене обґрунтування.','OWN-REG08','2026-12-29',?,?,'2026-09-02','OWN-REF','https://example.invalid/ref','2026-12-29','v330.admin')",(rid,customer,'ДЕМО ЦЕНТР'))
  source={'source_context':{'kind':'violation_report','id':rid,'side':'customer','document_type':''}}
  customer_fields=save_forms(source,'ЗАМОВНИК')
  detail=call('/api/violation-reports/'+rid)
  gate=detail.get('protocol_readiness') or S.violation_protocol_readiness(detail)
  check('OWN automatic P49.2 selects actual protocol',gate['protocol_type']=='decline_p49_1_2')
  check('OWN automatic P49.2 ready',gate['ready'])
  document=call('/api/violation-reports/'+rid+'/protocol/generate','POST',{})
  verify_doc(document,'P49-2',[customer_fields['full.genitive'],customer_fields['full.accusative']])
 finally:S.api_get=old_api
 (R/'OWN-E2E.json').write_text(json.dumps(checks,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
