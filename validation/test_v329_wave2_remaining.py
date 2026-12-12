"""V32.9 remaining-wave contracts; synthetic data, addressed checks only."""
from pathlib import Path
import sys,os,json,sqlite3,unittest,tempfile,io
from contextlib import closing
from datetime import datetime,timezone,timedelta
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
if sys.platform=='win32':
 from validation.run_local_release import install_windows_sqlite_uri_compatibility
 install_windows_sqlite_uri_compatibility()
import server,declension,declension_overrides as overrides,task_documents as td,operational_tasks as ot,marketplace_sync,uo_work_queue as queue
import supplier_classification as sc,supplier_manual_classification as sm
from validation.test_v329_docx_only import ArchiveHTTP
from validation.local_release_20260911.test_uo_work_queue import UoWorkQueueTests
from validation.local_release_20260911.test_nazk_workflow import NazkWorkflowTests
from openpyxl import load_workbook

class Cohorts(unittest.TestCase):
 setUp=UoWorkQueueTests.setUp;tearDown=UoWorkQueueTests.tearDown
 def test_half_open_kyiv_and_dst(self):
  for stamp,hours in [('2026-03-29T12:00:00+03:00',23),('2026-10-25T12:00:00+02:00',25),('2026-12-11T12:00:00+02:00',24)]:
   clause,args,day=queue.current_qualification_scope(datetime.fromisoformat(stamp));start,end=map(datetime.fromisoformat,args[:2])
   self.assertEqual(hours,(end.astimezone(timezone.utc)-start.astimezone(timezone.utc)).total_seconds()/3600)
   self.con.execute('DELETE FROM submissions');self.con.execute('DELETE FROM application_fields')
   self.con.execute("UPDATE frameworks SET raw_json=?",(json.dumps({'qualificationPeriod':{'endDate':'2099-01-01T00:00:00Z'}}),))
   dates=[('before',start-timedelta(seconds=1)),('start',start),('utc',start.astimezone(timezone.utc)+timedelta(minutes=1)),('last',end-timedelta(seconds=1)),('end',end),('future',end+timedelta(days=1))]
   for sid,value in dates:self.con.execute("INSERT INTO submissions VALUES (?,'f1','SYNTHETIC','00000000',?,'q-pending')",(sid,value.isoformat()))
   ids={r[0] for r in self.con.execute('SELECT s.id FROM submissions s JOIN frameworks f ON f.id=s.framework_id LEFT JOIN qualifications q ON q.id=s.qualification_id WHERE '+clause,args)}
   self.assertEqual({'start','utc','last'},ids)
   self.con.execute("UPDATE frameworks SET raw_json='{}'")
   self.assertEqual(0,self.con.execute('SELECT COUNT(*) FROM submissions s JOIN frameworks f ON f.id=s.framework_id LEFT JOIN qualifications q ON q.id=s.qualification_id WHERE '+clause,args).fetchone()[0])
 def test_summary_shared_with_drilldown_and_protocol_independent(self):
  fixed=datetime.fromisoformat('2026-12-11T12:00:00+02:00');original=queue.current_qualification_scope
  self.con.execute("UPDATE submissions SET date_published='2026-12-10T22:30:00Z' WHERE id='s1'")
  self.con.execute("UPDATE application_fields SET protocol_decision='admit',marketplace_decision='reject' WHERE submission_id='s1'")
  self.con.execute("UPDATE frameworks SET raw_json=?",(json.dumps({'qualificationPeriod':{'endDate':'2099-01-01T00:00:00Z'}}),))
  with patch.object(queue,'current_qualification_scope',side_effect=lambda:original(fixed)):
   a=queue.get_current_qualification_summary(self.con,{'protocol_to':'2020-01-01'});b=queue.get_current_qualification_summary(self.con,{'protocol_to':'2030-01-01'})
   self.assertEqual((a['total'],a['from']),(1,'2026-12-11'));self.assertEqual(a['total'],b['total'])
   clause,args=server.application_filter({'queue_current':['1']});self.assertEqual(['s1'],[r[0] for r in self.con.execute('SELECT s.id FROM submissions s JOIN frameworks f ON f.id=s.framework_id LEFT JOIN qualifications q ON q.id=s.qualification_id LEFT JOIN application_fields af ON af.submission_id=s.id LEFT JOIN framework_officers fo ON fo.framework_id=s.framework_id WHERE '+clause,args)])
 def test_review_groups_cover_same_cohort(self):
  from uo_work_progress import work_queue_application_statistics
  self.con.execute("UPDATE application_fields SET protocol_decision='admit',review_officer='' WHERE submission_id='s2'")
  self.con.execute("INSERT INTO application_fields(submission_id,protocol_decision,review_officer) VALUES ('s2','admit','') ON CONFLICT(submission_id) DO UPDATE SET protocol_decision='admit',review_officer=''")
  rows=work_queue_application_statistics(self.con,'1=1',[],review_progress=True)
  self.assertEqual(2,sum(r['total'] for r in rows));self.assertEqual({'Не визначено','Ще не розглянуто'},{r['review_officer'] for r in rows})

class Sync(unittest.TestCase):
 def test_conditional_fill_exact_relation_conflict_idempotence(self):
  with closing(sqlite3.connect(':memory:')) as con:
   con.executescript('CREATE TABLE submissions(id,framework_id,qualification_id);CREATE TABLE qualifications(id,framework_id,submission_id,status);CREATE TABLE application_fields(submission_id PRIMARY KEY,marketplace_decision,protocol_decision,protocol_number);CREATE TABLE audit_log(submission_id,changed_at,changed_by,field_name,old_value,new_value);')
   con.execute("INSERT INTO submissions VALUES ('s','f','q')");con.execute("INSERT INTO qualifications VALUES ('q','f','s','active')");con.execute("INSERT INTO application_fields VALUES ('s','','','')")
   q={'id':'q','submissionID':'s','status':'active'}
   self.assertEqual('filled',marketplace_sync.apply(con,'f',q,'synthetic'))
   self.assertEqual(('admit','',''),con.execute('SELECT marketplace_decision,protocol_decision,protocol_number FROM application_fields').fetchone())
   self.assertEqual('preserved',marketplace_sync.apply(con,'f',q,'later'));self.assertEqual(1,con.execute('SELECT COUNT(*) FROM audit_log').fetchone()[0])
   con.execute("UPDATE application_fields SET marketplace_decision='reject'")
   self.assertEqual('conflict_preserved',marketplace_sync.apply(con,'f',q,'later'));marketplace_sync.apply(con,'f',q,'again')
   self.assertEqual(2,con.execute('SELECT COUNT(*) FROM audit_log').fetchone()[0]);self.assertEqual('reject',con.execute('SELECT marketplace_decision FROM application_fields').fetchone()[0])
   con.execute("UPDATE application_fields SET marketplace_decision=''");con.execute("UPDATE submissions SET qualification_id='other'")
   self.assertEqual('unproven_relation',marketplace_sync.apply(con,'f',q,'later'))
   self.assertEqual('not_applicable',marketplace_sync.apply(con,'f',{**q,'status':'pending'},'later'))
   con.execute("UPDATE submissions SET qualification_id='q'");con.execute("UPDATE qualifications SET status='unsuccessful'")
   self.assertEqual('filled',marketplace_sync.apply(con,'f',{**q,'status':'unsuccessful'},'later'))
   self.assertEqual('reject',con.execute('SELECT marketplace_decision FROM application_fields').fetchone()[0])
   self.assertTrue(all('PQM auto' in r[0] for r in con.execute('SELECT changed_by FROM audit_log')))

class Forms(unittest.TestCase):
 def test_all_cases_and_legacy_csv_roundtrip(self):
  with tempfile.TemporaryDirectory(prefix='pqm-v329-forms-') as d:
   path=Path(d)/'overrides.csv';store=declension.OverrideStore(path)
   data={'entity_type':'legal_entity','original':'ТОВ «Синтетичне ім’я»','comment':'Ручна примітка',**{case:'форма '+case for case in declension.CASES if case!='nominative'}}
   saved=overrides.save_override(data,path=path)
   self.assertEqual(';'.join(overrides.FIELDS),path.read_text(encoding='utf-8-sig').splitlines()[0])
   for case in declension.CASES:
    result=declension.decline_name(data['original'],'legal_entity',case,store)
    self.assertEqual('resolved',result.status);self.assertEqual(data['original'] if case=='nominative' else ('форма '+case).upper(),result.value)
   self.assertEqual('Ручна примітка',overrides.list_overrides(path)[0]['comment'])
   legacy={k:v for k,v in data.items() if k in overrides.FIELDS};legacy['genitive']='нове'
   overrides.save_override(legacy,saved['id'],path)
   self.assertEqual('ФОРМА INSTRUMENTAL',overrides.list_overrides(path)[0]['instrumental'])
   self.assertEqual('НОВЕ',store.form(data['original'],'legal_entity','genitive'))
 def test_effective_type_keeps_actual_country_separate_from_residency(self):
  for subject,label,country in [('legal_entity','ЮО','US'),('individual_entrepreneur','ФОП','UA'),('person','ФО','UA'),('unknown','Не визначено','US')]:
   shown=sc.compact_presentation({'effective_subject_type':subject,'automatic_registration_country':country,'residency_status':'UA'})
   self.assertEqual(label+' · '+country,shown['supplier_type_compact']);self.assertTrue(shown['registration_country_name'])
  self.assertEqual('ЮО · —',sc.compact_presentation({'effective_subject_type':'legal_entity','automatic_registration_country':'not-a-country','residency_status':'UA'})['supplier_type_compact'])
 def test_legal_dictionary_and_quoted_name(self):
  for case in declension.CASES:
   for prefix in ['ТОВ','ТДВ','ПП','АКЦІОНЕРНЕ ТОВАРИСТВО','ФЕРМЕРСЬКЕ ГОСПОДАРСТВО','КОМУНАЛЬНЕ ПІДПРИЄМСТВО']:
    result=declension.decline_name(prefix+' «Тест-Ім’я»','legal_entity',case)
    self.assertEqual('resolved',result.status,(prefix,case));self.assertIn('«Тест-Ім’я»',result.value)
    self.assertFalse(result.value.startswith(('У ','В ','НА ')))
 def test_fop_shared_full_short_initials(self):
  for case in declension.CASES:
   full=declension.decline_name('ФОП ІВАНЕНКО ІВАН ІВАНОВИЧ','fop',case)
   short=declension.decline_short_name('ФОП ІВАНЕНКО ІВАН ІВАНОВИЧ','fop',case)
   self.assertEqual('resolved',full.status,(case,full));self.assertEqual('resolved',short.status)
   self.assertTrue(short.value.startswith('ФОП '));self.assertTrue(short.value.endswith('І.І.'));self.assertNotIn('І. І.',short.value)

class Nazk(unittest.TestCase):
 setUp=NazkWorkflowTests.setUp;tearDown=NazkWorkflowTests.tearDown;seed_supplier=NazkWorkflowTests.seed_supplier;seed_submission=NazkWorkflowTests.seed_submission
 def seed(self):
  mid=self.seed_supplier();self.seed_submission()
  with closing(server.db()) as con:
   with con:
    con.execute("INSERT INTO qualifications(id,framework_id,submission_id,status,documents_json,raw_json,synced_at) VALUES ('qualification-submission-1','framework-1','submission-1','active','[]','{}','synthetic')")
    con.execute("UPDATE submissions SET qualification_id='qualification-submission-1' WHERE id='submission-1'")
    con.execute("UPDATE frameworks SET raw_json=?",(json.dumps({'qualificationPeriod':{'endDate':'2099-12-31T00:00:00+02:00'}}),))
    con.execute("INSERT INTO registry_contracts(id,framework_id,qualification_id,supplier_code,status,milestones_json,raw_json,synced_at) VALUES ('c','framework-1','qualification-submission-1','10000001','active','[]','{}','synthetic')")
    import nazk_workflow
    result=nazk_workflow.reconcile_supplier_nazk(con,'10000001',apply=True);self.assertTrue(result.get('created'),result);materialized=ot.materialize_nazk_tasks(con,'synthetic',supplier_codes=['10000001']);self.assertEqual(1,materialized['created'],{'materialized':materialized,'active':ot._active_application_map(con),'q':[tuple(r) for r in con.execute('SELECT id,framework_id,submission_id,status FROM qualifications')],'s':[tuple(r) for r in con.execute('SELECT id,framework_id,qualification_id FROM submissions')]})
    tid=con.execute("SELECT id FROM operational_tasks WHERE task_type='nazk_check'").fetchone()[0]
  return tid,mid
 def test_identity_cas_unknown_terminal_protected_audit(self):
  tid,mid=self.seed()
  with closing(server.db()) as con:
   with con:
    item=ot.detail(con,tid);payload={'expected_manager_id':mid,'expected_version':item['version'],'expected_tax_id':'','manager_tax_id':'2345678901'}
    updated=ot.set_task_manager_tax_id(con,tid,payload['manager_tax_id'],'Synthetic',payload=payload)
    self.assertEqual('2345678901',updated['nazk_current_state']['person_tax_id'])
    self.assertNotIn('2345678901',json.dumps(updated['events']))
    with self.assertRaises(ValueError):ot.set_task_manager_tax_id(con,tid,'2345678902','Synthetic',payload=payload)
    payload.update(expected_version=updated['version'],expected_tax_id='2345678901',unknown=True)
    unknown=ot.set_task_manager_tax_id(con,tid,'','Synthetic',payload=payload)
    self.assertTrue(unknown['source_context']['rnokpp_unknown']);self.assertEqual('',unknown['nazk_current_state']['person_tax_id'])
    con.execute("UPDATE operational_tasks SET status='completed',resolution_code='confirmed' WHERE id=?",(tid,))
    item=ot.detail(con,tid);payload.update(expected_version=item['version'],expected_tax_id='',unknown=False,reason='Synthetic correction')
    with self.assertRaises(ValueError):ot.set_task_manager_tax_id(con,tid,'2345678902','Synthetic',payload=payload)
    done=ot.set_task_manager_tax_id(con,tid,'2345678902','Synthetic',payload=payload,administrative=True)
    self.assertEqual(('completed','confirmed'),(done['status'],done['resolution_code']));self.assertTrue(done['source_context']['identity_review_required'])
    self.assertNotIn('2345678902',json.dumps(done['events']));self.assertIn('2345678902',json.dumps(ot.identity_audit(con,tid)))
    self.assertEqual([],td.documents(con,tid))
 def test_tied_record_choice_and_stale_fingerprint(self):
  records=[{'source_id':str(i),'sentence_date':'2026-11-19','punishment_start':'2026-12-01','court_case_number':str(i)} for i in (576672,576674)]
  item={'nazk_records':records}
  with self.assertRaises(ValueError):td._authority_record(item)
  item['source_context']={'selected_nazk_record':'576672','selected_nazk_record_fingerprint':td.record_fingerprint(records[0])}
  self.assertEqual('576672',td._authority_record(item)['source_id'])
  records[0]['court_case_number']='changed'
  with self.assertRaises(ValueError):td._authority_record(item)



 def test_real_sync_ingestion_fills_final_row_without_touching_inner_fields(self):
  tid,mid=self.seed()
  with closing(server.db()) as con:
   con.execute("UPDATE application_fields SET protocol_number='SYNTHETIC-KEEP',protocol_decision='',marketplace_decision='' WHERE submission_id='submission-1'");con.commit()
   before=dict(con.execute("SELECT * FROM application_fields WHERE submission_id='submission-1'").fetchone())
  qualification={'id':'qualification-submission-1','submissionID':'submission-1','status':'active','dateModified':'2026-12-11T12:00:00+02:00'}
  framework={'id':'framework-1','prettyID':'UA-F-SYNTHETIC','status':'active'}
  def pages(fid,resource,cursor=None):return iter([[qualification]]) if resource=='qualifications' else iter([])
  with patch.object(server,'save_framework',return_value=True),patch.object(server,'scoped_pages',side_effect=pages),patch.object(server,'enqueue_contract_experience_search'),patch.object(server.evidence_shadow,'enabled',return_value=False):
   server.sync_one_framework('framework-1',framework);server.sync_one_framework('framework-1',framework)
  with closing(server.db()) as con:
   after=dict(con.execute("SELECT * FROM application_fields WHERE submission_id='submission-1'").fetchone())
   self.assertEqual({**before,'marketplace_decision':'admit'},after)
   self.assertEqual(1,con.execute("SELECT COUNT(*) FROM audit_log WHERE submission_id='submission-1' AND field_name='marketplace_decision'").fetchone()[0])

class DocumentGeneration(unittest.TestCase):
 from validation.local_release_20260911.test_nazk_authority_request import NazkAuthorityRequestTests as _base
 setUp=_base.setUp
 def test_selected_record_and_identity_are_immutable_per_document_version(self):
  from validation.local_release_20260911.test_nazk_authority_request import fixture
  import hashlib
  name='ІВАНЕНКО ІВАН ІВАНОВИЧ'
  records=[{'source_id':str(i),'full_name':name,'sentence_date':'2026-11-19','punishment_start':'2026-12-01','court_case_number':case,'offense_name':'Синтетичне порушення'} for i,case in [(576672,'450/5676/26'),(576674,'450/5677/26')]]
  con,item=fixture(self.root,supplier_code='12345678',manager_name=name,manager_tax_id='2345678901',supplier_name='ТОВ «СИНТЕТИЧНИЙ»',edr_source='ЮО',records=records);self.addCleanup(con.close)
  item['source_context']={'selected_nazk_record':'576672','selected_nazk_record_fingerprint':td.record_fingerprint(records[0])}
  original_metadata=td.document_metadata.resolve_all
  def configured_metadata(*args,**kwargs):return {**original_metadata(*args,**kwargs),'identity_snapshot':{'label':'Користувацьке поле','value':'KEEP USER METADATA'},'nazk_record_snapshot':{'label':'Інше поле','value':'KEEP SECOND FIELD'}}
  with patch.object(td.document_metadata,'resolve_all',side_effect=configured_metadata):
   with con:
    con.execute('BEGIN IMMEDIATE');first=td.generate_authority(con,item,self.schema,self.storage,'Synthetic')
  self.assertEqual('KEEP USER METADATA',first['metadata']['identity_snapshot']['value']);self.assertEqual('KEEP SECOND FIELD',first['metadata']['nazk_record_snapshot']['value'])
  path,_=td.download(con,item['id'],first['id'],self.storage);raw=path.read_bytes();metadata=json.dumps(first['metadata'],sort_keys=True)
  self.assertEqual('576672',first['metadata']['__pqm_v329_nazk_record_snapshot']['source_id'])
  item['source_context']={'selected_nazk_record':'576674','selected_nazk_record_fingerprint':td.record_fingerprint(records[1])}
  with con:
   con.execute('BEGIN IMMEDIATE');con.execute("UPDATE supplier_managers SET manager_tax_id='2345678902' WHERE id=1");second=td.generate_authority(con,item,self.schema,self.storage,'Synthetic')
  self.assertEqual('576674',second['metadata']['__pqm_v329_nazk_record_snapshot']['source_id']);self.assertNotEqual(first['metadata']['__pqm_v329_identity_snapshot']['rnokpp_sha256'],second['metadata']['__pqm_v329_identity_snapshot']['rnokpp_sha256'])
  self.assertEqual(raw,path.read_bytes());self.assertEqual(hashlib.sha256(raw).hexdigest(),first['sha256'])
  previous=next(d for d in td.documents(con,item['id']) if d['id']==first['id']);self.assertEqual(metadata,json.dumps(previous['metadata'],sort_keys=True))
  self.assertEqual('in_progress',con.execute('SELECT status FROM operational_tasks').fetchone()[0]);self.assertEqual(0,con.execute('SELECT COUNT(*) FROM operational_task_channels').fetchone()[0])
 def test_explicit_unknown_only_when_template_permits_and_stale_person_rejected(self):
  from validation.local_release_20260911.test_nazk_authority_request import fixture
  import template_catalog,template_runtime
  con,item=fixture(self.root,manager_name='ІВАНЕНКО ІВАН ІВАНОВИЧ',manager_tax_id='1111111111');self.addCleanup(con.close)
  fields=template_catalog.validate(template_catalog.load(),self.schema);config=template_runtime.registered(td.AUTHORITY_KEY)
  with self.assertRaises(ValueError):td.resolve_context(con,item,fields,config,['manager.rnokpp'],td.AUTHORITY_KEY)
  item['source_context']={'rnokpp_unknown':True};optional={**config,'required_fields':[k for k in config['required_fields'] if k!='manager.rnokpp']}
  result=td.resolve_context(con,item,fields,optional,['manager.rnokpp'],td.AUTHORITY_KEY);self.assertEqual('—',result['manager.rnokpp'])
  item['task_person_is_current']=False
  with self.assertRaises(ValueError):td.resolve_context(con,item,fields,optional,['manager.rnokpp'],td.AUTHORITY_KEY)

class HTTP(ArchiveHTTP):
 def test_facets_sort_exports_and_permissions(self):
  path=self.data/'pqm_sandbox.sqlite3'
  with closing(sqlite3.connect(path)) as con:
   for i,(decision,market,status,end) in enumerate([('admit','','pending','2027-01-01T00:00:00Z'),('reject','admit','active','2026-12-31T23:59:00-02:00'),('','reject','unsuccessful','2026-12-31T23:30:00Z'),('','','pending',''),('admit','admit','active','2026-12-30T00:00:00Z')]):
    fid='v329-f-'+str(i);sid='v329-s-'+str(i);qid='v329-q-'+str(i)
    con.execute("INSERT INTO frameworks(id,pretty_id,title,dk_code,status,raw_json,synced_at) VALUES (?,?,'V329-SYNTH-FACET','00100000-0','active',?,'fixture')",(fid,'UA-F-V329-'+str(i),json.dumps({'qualificationPeriod':{'endDate':end}})))
    con.execute("INSERT INTO submissions(id,framework_id,supplier_name,supplier_code,qualification_id,date_published,raw_json,synced_at) VALUES (?,?,'V329-SYNTH-FACET',?,?,'2026-12-11T10:00:00+02:00','{}','fixture')",(sid,fid,'0000000'+str(i),qid))
    con.execute("INSERT INTO qualifications(id,framework_id,submission_id,status,raw_json,synced_at) VALUES (?,?,?,?,'{}','fixture')",(qid,fid,sid,status))
    con.execute('INSERT INTO application_fields(submission_id,protocol_decision,marketplace_decision) VALUES (?,?,?)',(sid,decision,market))
   con.commit()
  for role in ['admin','officer','viewer']:
   status,data,_=self.request('/api/stats?search=V329-SYNTH-FACET&protocol_decision=admit&status=active',role)
   self.assertEqual(200,status,data);self.assertEqual((1,1,1,1,1),(data['applications'],data['pending'],data['admitted'],data['decision_yes'],data['decision_no']))
   self.assertEqual(1,data['marketplace_admit'])
   status,data,_=self.request('/api/framework-registry?search=V329-SYNTH-FACET&sort=valid_until&direction=asc',role)
   self.assertEqual(200,status);self.assertEqual(['v329-f-4','v329-f-2','v329-f-0','v329-f-1','v329-f-3'],[x['framework_id'] for x in data['items']])
   status,data,_=self.request('/api/framework-registry?search=V329-SYNTH-FACET&sort=valid_until&direction=desc',role)
   self.assertEqual(['v329-f-1','v329-f-0','v329-f-2','v329-f-4','v329-f-3'],[x['framework_id'] for x in data['items']])
   if role!='admin':
    self.assertEqual(403,self.request('/api/operational-tasks/'+'a'*32+'/identity-audit',role)[0])
    self.assertEqual(403,self.request('/api/operational-tasks/'+'a'*32+'/manager-tax-correction',role,'POST',{})[0])
  status,stats,_=self.request('/api/uo-work-queue?summary=application-statistics&date_from=2026-12-11&date_to=2026-12-11','admin');self.assertEqual(200,status,stats);self.assertEqual(stats['totals']['total'],sum(r['total'] for r in stats['items']));self.assertTrue(any(r['review_officer']=='Ще не розглянуто' for r in stats['items']))
  status,listing,_=self.request('/api/applications?search=V329-SYNTH-FACET&review_officer=%D0%A9%D0%B5%20%D0%BD%D0%B5%20%D1%80%D0%BE%D0%B7%D0%B3%D0%BB%D1%8F%D0%BD%D1%83%D1%82%D0%BE','admin');self.assertEqual(200,status,listing);self.assertEqual({'v329-s-2','v329-s-3'},{r['id'] for r in listing['items']})
  self.assertEqual(401,self.request('/api/stats',None)[0])
  self.assertEqual(401,self.request('/api/operational-tasks/'+'a'*32+'/identity-audit',None)[0])


 def test_identity_routes_preserve_artifacts_and_authorization(self):
  from docx import Document
  import hashlib
  tid='c'*32;code='87654321';name='СИНТЕТИЧНИЙ ІВАН ІВАНОВИЧ';dbpath=self.data/'pqm_sandbox.sqlite3'
  storage=self.data/'generated_documents';storage.mkdir(exist_ok=True)
  doc=Document();doc.add_paragraph('SYNTHETIC IMMUTABLE DOCUMENT');artifact=storage/'wave2-immutable.docx';doc.save(artifact);digest=hashlib.sha256(artifact.read_bytes()).hexdigest()
  with closing(sqlite3.connect(dbpath)) as con:
   mid=con.execute("INSERT INTO supplier_managers(supplier_code,manager_name,normalized_name,is_current,source,created_at,updated_at) VALUES (?,?,?,1,'synthetic','fixture','fixture')",(code,name,name.casefold())).lastrowid
   check=con.execute("INSERT INTO supplier_nazk_checks(supplier_code,manager_id,manager_name,workflow_status,result,started_at,created_at,created_by,updated_at,updated_by,person_tax_id) VALUES (?,?,?,'waiting_response','confirmed','fixture','fixture','synthetic','fixture','synthetic','2345678901')",(code,mid,name)).lastrowid
   for rid,case in [('576672','450/5676/26'),('576674','450/5677/26')]:
    con.execute("INSERT INTO nazk_registry(source_id,full_name,court_case_number,sentence_date,punishment_start,raw_json) VALUES (?,?,?,'2026-11-19','2026-12-01','{}')",(rid,name,case))
    con.execute("INSERT INTO supplier_nazk_check_matches(check_id,nazk_source_id,match_status,created_at) VALUES (?,?,'candidate','fixture')",(check,rid))
   con.execute("INSERT INTO operational_tasks(id,task_key,task_type,supplier_code,status,source_context,created_at,updated_at) VALUES (?,?,'nazk_check',?,'in_progress',?,'fixture','fixture')",(tid,'wave2-http-identity',code,json.dumps({'nazk_check_id':check,'person_name':name})))
   con.execute("INSERT INTO supplier_nazk_check_channels(check_id,channel,status,sent_at,document_number,recorded_at) VALUES (?,'nazk','waiting','2026-12-01','SYNTHETIC-SENT','fixture')",(check,))
   con.execute("INSERT INTO supplier_nazk_check_evidence(check_id,source,document_number,recorded_at,recorded_by) VALUES (?,'nazk','SYNTHETIC-ANSWER','fixture','synthetic')",(check,))
   con.execute("INSERT INTO generated_documents(id,task_id,supplier_code,document_type,template_key,template_reference,filename,storage_name,created_at,created_by,generation_provider,status,document_date,version,sha256,metadata_json) VALUES (?,?,?,'nazk_authority_request','nazk_authority_request','fixture',?,?,'2026-12-11T10:00:00Z','synthetic','synthetic','generated','2026-12-11',1,?,?)",('d'*32,tid,code,artifact.name,artifact.name,digest,json.dumps({'subject':{'label':'Тема','value':'SYNTHETIC ORIGINAL SNAPSHOT','config_version':1}})))
   con.commit()
   snapshots={table:[tuple(r) for r in con.execute('SELECT * FROM '+table)] for table in ['generated_documents','supplier_nazk_check_channels','supplier_nazk_check_evidence']}
  url='/api/operational-tasks/'+tid
  status,item,_=self.request(url,'admin');self.assertEqual(200,status,item)
  self.assertEqual('SYNTHETIC ORIGINAL SNAPSHOT',item['document_generation']['authority_request']['documents'][0]['resolved_metadata'][0]['resolved_text'])
  payload={'manager_tax_id':'2345678902','expected_manager_id':mid,'expected_version':item['version'],'expected_tax_id':'2345678901','source':'Synthetic source'}
  self.assertEqual(403,self.request(url+'/manager-tax-id','viewer','POST',payload)[0])
  status,item,_=self.request(url+'/manager-tax-id','admin','POST',payload);self.assertEqual(200,status,item)
  self.assertEqual('2345678902',item['nazk_current_state']['person_tax_id']);self.assertNotIn('2345678902',json.dumps(item['events']))
  self.assertEqual(400,self.request(url+'/manager-tax-id','admin','POST',payload)[0])
  status,item,_=self.request(url+'/nazk-record-selection','admin','POST',{'source_id':'576672','expected_version':item['version']});self.assertEqual(200,status,item)
  self.assertEqual('576672',item['source_context']['selected_nazk_record'])
  self.assertEqual(400,self.request(url+'/nazk-record-selection','admin','POST',{'source_id':'not-linked','expected_version':item['version']})[0])
  with closing(sqlite3.connect(dbpath)) as con:
   con.execute("UPDATE operational_tasks SET status='completed',resolution_code='nazk_confirmed' WHERE id=?",(tid,));con.execute("UPDATE supplier_nazk_checks SET workflow_status='completed' WHERE id=?",(check,));con.commit()
  status,item,_=self.request(url,'admin');self.assertEqual(200,status)
  payload.update(expected_version=item['version'],expected_tax_id='2345678902',manager_tax_id='2345678903',reason='Synthetic administrative correction')
  self.assertEqual(400,self.request(url+'/manager-tax-id','admin','POST',payload)[0])
  self.assertEqual(403,self.request(url+'/manager-tax-correction','officer','POST',payload)[0]);self.assertEqual(403,self.request(url+'/manager-tax-correction','viewer','POST',payload)[0])
  self.assertEqual(400,self.request(url+'/manager-tax-correction','admin','POST',{**payload,'reason':''})[0])
  status,done,_=self.request(url+'/manager-tax-correction','admin','POST',payload);self.assertEqual(200,status,done)
  self.assertEqual(('completed','nazk_confirmed','confirmed'),(done['status'],done['resolution_code'],done['nazk_current_state']['result']))
  self.assertTrue(done['source_context']['identity_review_required']);self.assertNotIn('2345678903',json.dumps(done['events']))
  self.assertEqual(400,self.request(url+'/nazk-record-selection','admin','POST',{'source_id':'576674','expected_version':done['version']})[0])
  status,audit,_=self.request(url+'/identity-audit','admin');self.assertEqual(200,status);self.assertIn('2345678903',json.dumps(audit))
  for role in ['admin','officer','viewer']:
   status,raw,_=self.request(url+'/documents/'+'d'*32+'/download',role);self.assertEqual(200,status);self.assertEqual(digest,hashlib.sha256(raw).hexdigest())
   status,visible,_=self.request(url,role);self.assertEqual(200,status);self.assertNotIn('_protected',json.dumps(visible['events']))
  with closing(sqlite3.connect(dbpath)) as con:
   self.assertEqual(snapshots,{table:[tuple(r) for r in con.execute('SELECT * FROM '+table)] for table in snapshots})
  self.assertEqual(digest,hashlib.sha256(artifact.read_bytes()).hexdigest())

 def test_profile_new_kpis_and_scoped_supplier_excel(self):
  payload={'name':'V329 synthetic KPI profile','columns':[{'key':'participant','visible':True,'order':0,'width':240}],'kpis':['marketplace_empty','marketplace_admit','marketplace_reject','applications'],'sorts':[]}
  status,saved,_=self.request('/api/application-profiles','officer','POST',payload);self.assertEqual(201,status,saved)
  status,listing,_=self.request('/api/application-profiles','officer');self.assertEqual(200,status)
  self.assertEqual(payload['kpis'],next(p for p in listing['items'] if p['id']==saved['id'])['kpis'])
  with closing(sqlite3.connect(self.data/'pqm_sandbox.sqlite3')) as con:
   stamp='2026-12-10T10:00:00+02:00'
   con.execute("INSERT INTO frameworks(id,pretty_id,title,dk_code,status,raw_json,synced_at) VALUES ('excel-v329','UA-F-EXCEL-V329','SYNTHETIC EXCEL','00100000-0','active',?,'fixture')",(json.dumps({'qualificationPeriod':{'endDate':'2099-01-01T00:00:00+02:00'}}),))
   raw={'tenderers':[{'name':'ТОВ «СИНТЕТИЧНИЙ»','identifier':{'id':'00000987'},'address':{'countryName':'Україна'},'contactPoint':{'email':'=literal@example.invalid','telephone':'+380000000000'}}]}
   con.execute("INSERT INTO submissions(id,framework_id,supplier_code,supplier_name,date_published,qualification_id,raw_json,synced_at) VALUES ('excel-s','excel-v329','00000987','ТОВ «СИНТЕТИЧНИЙ»',?,'excel-q',?,'fixture')",(stamp,json.dumps(raw)))
   con.execute("INSERT INTO qualifications(id,framework_id,submission_id,status,raw_json,synced_at) VALUES ('excel-q','excel-v329','excel-s','active',?,'fixture')",(json.dumps({'id':'excel-q','status':'active','date':stamp,'submissionID':'excel-s'}),))
   con.execute("INSERT INTO registry_contracts(id,framework_id,qualification_id,supplier_code,status,raw_json,synced_at) VALUES ('excel-c','excel-v329','excel-q','00000987','active',?,'fixture')",(json.dumps({'date':stamp}),));con.commit()
  for role in ['admin','officer','viewer']:
   status,raw,_=self.request('/api/suppliers-registry/export.xlsx?registry_only=1&framework_id=excel-v329',role);self.assertEqual(200,status,raw[:200])
   sheet=load_workbook(io.BytesIO(raw)).active;self.assertEqual(7,sheet.max_column);self.assertEqual('Тип постачальника',sheet['G1'].value);self.assertEqual('ЮО · UA',sheet['G2'].value);self.assertEqual('00000987',sheet['A2'].value);self.assertEqual('s',sheet['E2'].data_type)

if __name__=='__main__':
 suite=unittest.TestSuite([unittest.defaultTestLoader.loadTestsFromTestCase(c) for c in (Cohorts,Sync,Forms,Nazk,DocumentGeneration)])
 suite.addTests(HTTP(name) for name in ['test_facets_sort_exports_and_permissions','test_identity_routes_preserve_artifacts_and_authorization','test_profile_new_kpis_and_scoped_supplier_excel'])
 raise SystemExit(not unittest.TextTestRunner(verbosity=2).run(suite).wasSuccessful())
