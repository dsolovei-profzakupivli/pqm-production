"""Current semantic Production contracts, on an explicitly configured owned fixture.

Never bootstrap a working server or infer fixture authorization from a pathname.
The acceptance runner supplies the existing isolated native server and output root.
"""
import copy,hashlib,json,logging,threading,time,unittest
from pathlib import Path
from unittest.mock import patch
from datetime import datetime,timezone,timedelta
from types import SimpleNamespace
from docx import Document
from declension import DeclensionResult
import runtime_experience

S=None
OUTPUT=None
def configure(server,output):
 global S,OUTPUT
 S=server;OUTPUT=Path(output).resolve(strict=True)

class Owned(unittest.TestCase):
 def setUp(self):
  self.assertIsNotNone(S,'An isolated native fixture must be explicitly configured')
  self.assertIsNotNone(OUTPUT)

class CivilCode(Owned):
 def item(self,shifted):
  return {'id':'own-warning','report_id':'UA-D-2026-12-25-999999','reason':'signingRefusal','author_name':'Замовник','author_code':'99000001','defendant_name':'Постачальник','defendant_code':'99000002','tender_pretty_id':'UA-SYNTHETIC','description':'Власна синтетична підстава','evidence_documents':[],'defendant_statements':[],'deadline_control':{'supplier_ready':True,'supplier_deadline':'2026-11-27'},'has_official_decision':False,'procurement_context':{'available':True,'winner_state':'confirmed','winner_selected_at':'2026-11-19','tender_date_published':'2026-11-18','day_3_shifted':shifted,'written_refusal_deadline':'2026-11-23'if shifted else'2026-11-22','written_refusal_within_deadline':False,'dk_code':'44110000-4','rejection_present':False,'rejection_ambiguous':False},'review':{'internal_decision':'warning','assigned_officer':'Тестова УО','protocol_number':'OWN-V333','protocol_date':'2026-11-30','written_refusal_date':'2026-11-24','written_refusal_number':'OWN-42','written_refusal_url':'https://example.invalid/own-refusal','decision_justification':'Ручне обґрунтування УО.\nДругий абзац без доповнень.','justification_manually_edited':True}}
 def actual_docx(self,shifted):
  item=self.item(shifted);before=copy.deepcopy(item)
  with patch.object(S,'require_local_violation_report_owned'),patch.object(S,'require_owned_violation_report'),patch.object(S,'violation_report_detail',return_value=item),patch.object(S,'violation_protocol_declensions',return_value=[]),patch.object(S,'_resolve_violation_protocol_metadata',return_value={}),patch.object(S,'decline_name',side_effect=lambda value,entity,case:DeclensionResult(value,'resolved','automatic',value,entity)),patch.object(S,'db',side_effect=AssertionError('Preparation must not access DB')),patch.object(S,'api_get',side_effect=AssertionError('No network')),patch.object(S,'build_violation_decision_justification',side_effect=AssertionError('Preserve manual text')):
   prepared=S.generate_violation_protocol(item['id'],{},prepare_only=True)
  self.assertFalse(prepared['flags']['has_civil_code_basis']);self.assertEqual(item,before)
  path=OUTPUT/('REG05-warning-'+str(shifted)+'.docx')
  S.build_violation_protocol_docx('warning',path,prepared['values'],prepared['values']['decision_justification'],[],[],prepared['flags'])
  doc=Document(path)
  import violation_protocol_docx as generator
  paragraphs=list({p._p:p.text for p in generator._all_paragraphs(doc)}.values());text='\n'.join(paragraphs)
  for line in item['review']['decision_justification'].splitlines():self.assertEqual(sum(p==line for p in paragraphs),1)
  self.assertNotIn('Цивільного кодексу України',text);self.assertNotIn('{{',text)
  (OUTPUT/(path.stem+'.json')).write_text(json.dumps({'sha256':hashlib.sha256(path.read_bytes()).hexdigest(),'text':text,'flags':prepared['flags']},ensure_ascii=False,indent=2),encoding='utf8')
 def test_shifted_warning_actual_docx(self):self.actual_docx(True)
 def test_unshifted_warning_actual_docx(self):self.actual_docx(False)
 def test_independent_scenarios(self):
  self.assertTrue(S.violation_civil_code_required({'reason':'signingRefusal'},{'day_3_shifted':True,'written_refusal_within_deadline':True},{'internal_decision':'decline'}))
  self.assertFalse(S.violation_civil_code_required({'reason':'contractBreach'},{'day_5_shifted':True,'rejection_present':True,'rejected_before_deadline':False},{'internal_decision':'warning'}))
  self.assertTrue(S.violation_civil_code_required({'reason':'contractBreach'},{'day_5_shifted':True,'rejection_present':True,'rejected_before_deadline':True},{'internal_decision':'decline'}))

class Executor:
 def __init__(self):self.jobs=[];self.fail=False;self.submits=0
 def submit(self,*args):
  self.submits+=1
  if self.fail:raise RuntimeError('OWN dispatch failure')
  self.jobs.append(args)
 def run(self):
  f,*args=self.jobs.pop(0);return f(*args)
class Timer:
 all=[]
 def __init__(self,delay,fn):self.delay=delay;self.fn=fn;self.cancelled=False;self.all.append(self)
 def start(self):pass
 def cancel(self):self.cancelled=True
 def fire(self):self.fn()

class Experience(Owned):
 def setUp(self):super().setUp();Timer.all=[];self.q=None
 def tearDown(self):
  if self.q:self.q.close()
 def queue(self,handler=lambda sid:None,**kw):
  self.executor=Executor();self.q=runtime_experience.ExperienceQueue(self.executor,handler,timer_factory=Timer,**kw);return self.q
 def test_cap128_backpressure_two_pumps(self):
  q=self.queue();error=[]
  def produce():
   try:q.enqueue([str(i)for i in range(129)])
   except RuntimeError as e:error.append(str(e))
  th=threading.Thread(target=produce,daemon=True);th.start();deadline=time.monotonic()+3
  while q.snapshot()['owned']<128 and time.monotonic()<deadline:time.sleep(.005)
  try:self.assertEqual(q.snapshot()['owned'],128);self.assertEqual(len(self.executor.jobs),2);self.assertTrue(th.is_alive());self.assertEqual(q.snapshot()['peak_owned'],128)
  finally:q.close();th.join(3)
  self.assertFalse(th.is_alive());self.assertEqual(error,['Contract queue is closed'])
 def test_quantum32_and_dedup(self):
  seen=[];q=self.queue(seen.append);self.assertEqual(q.enqueue([str(i)for i in range(70)]+['0','1']),70);self.executor.run();self.assertEqual(len(seen),32)
  while self.executor.jobs:self.executor.run()
  self.assertEqual(seen,[str(i)for i in range(70)]);self.assertEqual(q.snapshot()['owned'],0);self.assertLessEqual(q.snapshot()['peak_pumps'],2)
 def test_dispatch_failure_retains_and_recovers(self):
  seen=[];q=self.queue(seen.append);self.executor.fail=True
  with self.assertRaisesRegex(RuntimeError,'OWN dispatch'):q.enqueue(['own'])
  self.assertTrue(q.owns('own'));self.executor.fail=False;q.enqueue([])
  while self.executor.jobs:self.executor.run()
  self.assertEqual(seen,['own']);self.assertEqual(q.snapshot()['owned'],0)
 def test_retry_ownership_budget_epoch(self):
  results=[]
  def handler(sid):results.append(q.result_retry_state(sid,True));q.retry(sid)
  q=self.queue(handler);q.enqueue(['own']);self.executor.run();self.assertEqual(q.snapshot()['waiting'],1);self.assertEqual(q.snapshot()['owned'],1)
  Timer.all[-1].fire();self.executor.run();Timer.all[-1].fire();self.executor.run()
  self.assertEqual([r['attempts']for r in results],[1,2,2]);self.assertEqual(len(Timer.all),2);self.assertEqual(q.snapshot()['owned'],0)
  q.enqueue(['own']);q.restore_attempts('own',results[-1]);self.executor.run();self.assertEqual(len(Timer.all),2)
  self.assertEqual(results[-1]['epoch'],q.epoch)
 def test_server_production_uses_restored_queue(self):
  e=Executor();seen=[]
  with patch.object(S,'SANDBOX_MODE',False),patch.object(S,'contract_experience_enabled',return_value=True),patch.object(S,'CONTRACT_EXPERIENCE_EXECUTOR',e),patch.object(S,'CONTRACT_EXPERIENCE_PENDING',set()),patch.object(S,'CONTRACT_EXPERIENCE_QUEUE',None),patch.object(S,'contract_experience_worker',side_effect=seen.append):
   self.assertEqual(S.enqueue_contract_experience_search(['own','own','next']),2);q=S.CONTRACT_EXPERIENCE_QUEUE;self.q=q
   self.assertIsInstance(q,runtime_experience.ExperienceQueue)
   while e.jobs:e.run()
   self.assertEqual(seen,[['own'],['next']]);self.assertEqual(q.snapshot()['owned'],0)
 def test_sandbox_scope_lifecycle_unchanged(self):
  e=Executor();scope=set();seen=[]
  runtime=getattr(S,'sandbox_runtime',SimpleNamespace(attest_internal_target=lambda *a,**k:None))
  with patch.object(S,'SANDBOX_MODE',True),patch.object(S,'sandbox_runtime',runtime,create=True),patch.object(S,'contract_experience_enabled',return_value=True),patch.object(runtime,'attest_internal_target'),patch.object(S,'_sandbox_experience_drain'),patch.object(S,'CONTRACT_EXPERIENCE_SCOPE_PENDING',scope),patch.object(S,'CONTRACT_EXPERIENCE_EXECUTOR',e),patch.object(S,'CONTRACT_EXPERIENCE_QUEUE',None),patch.object(S,'_sandbox_experience_scope_worker',side_effect=seen.append):
   self.assertEqual(S.enqueue_contract_experience_search([],framework_id='own-framework'),1);self.assertEqual(S.enqueue_contract_experience_search([],framework_id='own-framework'),0);self.assertIsNone(S.CONTRACT_EXPERIENCE_QUEUE);e.run();self.assertEqual(seen,['own-framework'])
 def test_native_worker_persists_exhausted_retry_budget(self):
  sid='f3330000000000000000000000000001'
  with S.db()as con:
   con.execute("INSERT OR REPLACE INTO frameworks(id,pretty_id,status,raw_json,synced_at)VALUES('own-exp','OWN','active','{}',?)",(S.now_iso(),))
   con.execute("INSERT OR REPLACE INTO submissions(id,framework_id,supplier_code,supplier_name,raw_json,synced_at)VALUES(?,'own-exp','99000001','Власна фікстура','{}',?)",(sid,S.now_iso()))
   con.execute('INSERT OR IGNORE INTO application_fields(submission_id,updated_at)VALUES(?,?)',(sid,S.now_iso()))
  pending=set();e=Executor();q=runtime_experience.ExperienceQueue(e,lambda value:S.contract_experience_worker([value]),timer_factory=Timer,pending=pending);self.q=q
  result={'status':'unavailable','symbol':'⚪','message':'OWN technical unavailability','candidates':[]};reads=[]
  with patch.object(S,'SANDBOX_MODE',False),patch.object(S,'CONTRACT_EXPERIENCE_QUEUE',q),patch.object(S,'CONTRACT_EXPERIENCE_PENDING',pending),patch.object(S,'_stored_experience_is_fresh',return_value=False),patch.object(S,'search_supplier_contract_experience',return_value=result)as search:
   q.enqueue([sid]);e.run()
   for _ in range(2):Timer.all[-1].fire();e.run()
   self.assertEqual(search.call_count,3);self.assertEqual(len(Timer.all),2);self.assertEqual(q.snapshot()['owned'],0)
   with S.db()as con:stored=json.loads(con.execute('SELECT document_check_result_json FROM application_fields WHERE submission_id=?',(sid,)).fetchone()[0])
   checks=((stored.get('category_results')or{}).get('experience')or{}).get('checks')or[];check=next(x for x in checks if x['key']=='contract_experience');self.assertEqual(check['background_retry'],{'epoch':q.epoch,'attempts':2})
   q.enqueue([sid]);e.run();self.assertEqual(search.call_count,4);self.assertEqual(len(Timer.all),2);self.assertEqual(q.snapshot()['owned'],0)
   (OUTPUT/'REG04-stored-budget.json').write_text(json.dumps(stored,ensure_ascii=False,indent=2),encoding='utf8')

class Scenario(Owned):
 def inputs(self,reason='signingRefusal',hours=30):
  report={'id':'own-scenario','report_id':'UA-D-2026-12-25-999998','reason':reason,'tender_id':'own-tender','defendant_code':'99000001'};review={'internal_decision':'warning'};observed=time.time_ns()-int(hours*3600*10**9)
  context={key:False for key in S._SCENARIO_CONTEXT_REQUIRED[reason]};context.update(_scenario_context_metadata={'source_updated_at':datetime.fromtimestamp((observed-10**9)/10**9,timezone.utc).isoformat(),'observed_at_ns':observed})
  if reason=='contractBreach':context['contract_deadline']=(datetime.now(timezone.utc).date()-timedelta(days=2)).isoformat()
  candidate=S._scenario_context_from_card(report,review,context);self.assertIsNotNone(candidate);return report,review,context,candidate
 def basis(self,reason='signingRefusal'):
  r,v,c,k=self.inputs(reason)
  with S.db()as con:
   # Only the owned fixture: FK parent, preserving all unrelated source values.
   con.execute('INSERT OR REPLACE INTO violation_reports(id,report_id,reason,tender_id,defendant_code,raw_json,synced_at)VALUES(?,?,?,?,?,?,?)',(r['id'],r['report_id'],r['reason'],r['tender_id'],r['defendant_code'],'{}','2026-12-25T10:00:00+02:00'))
   con.execute('INSERT OR IGNORE INTO violation_report_reviews(report_id,updated_at)VALUES(?,?)',(r['id'],'2026-12-25T10:00:00+02:00'))
   r=dict(con.execute('SELECT * FROM violation_reports WHERE id=?',(r['id'],)).fetchone());v=S._review_dict(con.execute('SELECT * FROM violation_report_reviews WHERE report_id=?',(r['id'],)).fetchone());k=S._scenario_context_from_card(r,v,c)
   S._save_scenario_basis(con,k,c);b=dict(con.execute('SELECT * FROM violation_scenario_basis WHERE report_id=?',(r['id'],)).fetchone())
  return r,v,c,k,b
 def test_after24h_saved_facts_and_tamper(self):
  r,v,c,k,b=self.basis();self.assertIsNone(S._validated_scenario_context_snapshot(k,r,v));self.assertIsNotNone(S._scenario_from_basis(b,r,v)[0]);self.assertEqual(S._scenario_from_basis({**b,'basis_hash':'tampered'},r,v),(None,''))
 def test_changed_inputs_rejected(self):
  r,v,c,k,b=self.basis();self.assertEqual(S._scenario_from_basis(b,{**r,'tender_id':'different'},v),(None,''));self.assertEqual(S._scenario_from_basis(b,r,{**v,'written_refusal_number':'changed'}),(None,''))
 def test_calendar_deadline_recomputed(self):
  r,v,c,k,b=self.basis('contractBreach');self.assertTrue(S._scenario_from_basis(b,r,v)[0]['contract_deadline_expired'])
 def test_older_observation_cannot_overwrite(self):
  r,v,c,k,b=self.basis();old={**k,'source_updated_at_ns':k['source_updated_at_ns']-1,'observed_at_ns':k['observed_at_ns']-1}
  with S.db()as con:S._save_scenario_basis(con,old,c);actual=con.execute('SELECT snapshot_json FROM violation_scenario_basis WHERE report_id=?',(r['id'],)).fetchone()[0]
  self.assertEqual(actual,b['snapshot_json'])
 def test_schema_idempotent_and_no_backfill(self):
  with S.db()as con:before=con.execute('SELECT count(*)FROM violation_scenario_basis').fetchone()[0];schema=con.execute("SELECT sql FROM sqlite_master WHERE name='violation_scenario_basis'").fetchone()[0]
  S.init_db()
  with S.db()as con:after=con.execute('SELECT count(*)FROM violation_scenario_basis').fetchone()[0];schema2=con.execute("SELECT sql FROM sqlite_master WHERE name='violation_scenario_basis'").fetchone()[0]
  self.assertEqual(before,after);self.assertEqual(schema,schema2)
 def test_actual_list_after_ttl_reads_saved_facts(self):
  r,v,c,k,b=self.basis()
  with patch.object(S,'api_get',side_effect=AssertionError('List must not fetch a tender')):
   listing=S.list_violation_reports({'search':[r['report_id']]})
  item=next(x for x in listing['items']if x['id']==r['id']);self.assertEqual(item['scenario_context_source'],'saved_facts');self.assertTrue(item['scenario_summary'])
 def test_normal_sync_refreshes_durable_projection(self):
  r,v,context,k=self.inputs(hours=0)
  payload={'id':'own-sync-scenario','violationReportID':'UA-D-2026-12-25-999997','details':{'reason':'signingRefusal'},'tender_id':'own-tender','dateModified':S.now_iso(),'authority':{'name':'Власна фікстура','identifier':{'id':S.ORGANIZER_EDRPOU}},'defendants':[{'name':'Власна фікстура','identifier':{'id':'99000001'}}]}
  def api(url):
   self.assertIn('own-sync-scenario',url);return {'data':payload}
  with patch.object(S,'paginated_pages',return_value=iter([[{'id':payload['id'],'dateModified':payload['dateModified']}]])),patch.object(S,'api_get',side_effect=api),patch.object(S,'_resolve_violation_tender',return_value=('UA-OWN','')),patch.object(S,'build_procurement_context',return_value=context)as built,patch.object(S,'rebuild_operational_tasks')as rebuilt:
   S.sync_violation_reports_worker(claimed=True)
  self.assertFalse(S.VIOLATION_SYNC_STATE['message'].startswith('Помилка'),S.VIOLATION_SYNC_STATE);self.assertEqual(built.call_count,1);self.assertEqual(rebuilt.call_count,1)
  with S.db()as con:raw=con.execute('SELECT * FROM violation_scenario_basis WHERE report_id=?',(payload['id'],)).fetchone()
  self.assertIsNotNone(raw)
