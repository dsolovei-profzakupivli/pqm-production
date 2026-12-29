"""Versioned A01-A40: explicitly configured owned native HTTP/SQLite fixture only."""
import copy,hashlib,io,json,sqlite3,threading,time,tracemalloc,unittest,urllib.request,urllib.parse
from datetime import datetime,timezone
from pathlib import Path
from unittest.mock import patch
from zoneinfo import ZoneInfo

S=T=F=OUTPUT=MAPPING=None
STAMP='2026-12-25T14:15:16.123456+02:00'
MANAGER='Петренко Петро Петрович'
OLD='Іваненко Іван Іванович'
counter=0

def configure(server,fixture_test,fixture,output,mapping):
 global S,T,F,OUTPUT,MAPPING
 S,T,F,OUTPUT,MAPPING=server,fixture_test,fixture,Path(output),mapping

class Clock(datetime):
 @classmethod
 def now(cls,tz=None):return datetime(2026,12,25,6,tzinfo=timezone.utc).astimezone(tz or timezone.utc)

class AdmissionTime(unittest.TestCase):
 def setUp(self):
  self.assertIsNotNone(S,'Explicit isolated native fixture required')
  T.setUp();self.a=S.edr_sync_v2.admission_resolver;self.e=S.edr_sync_v2
  with S.db() as c:
   c.execute('BEGIN IMMEDIATE')
   with patch.object(self.a,'datetime',Clock):self.a.activate(c,expected_environment=F.MODE,release_as='03fb2c0a2fd1bec0041bce680c184d3d5cd9abcb',actor='owned.activation')
 def case(self,*,stamp=STAMP,status='active',profile=None,edr_status='Зареєстровано',complete=True,source_mode=None,code=None):
  global counter
  counter+=1;n=counter;sid=f'e707{n:028d}';code=code or f'9907{n:04d}';fid='reg07-f-'+str(n);qid='reg07-q-'+str(n);cid='reg07-c-'+str(n);ag='reg07-ag-'+str(n)
  fw={'id':fid,'prettyID':f'UA-F-2026-12-25-{n:06d}','status':'active','frameworkType':'electronicCatalogue','procuringEntity':{'identifier':{'id':S.ORGANIZER_EDRPOU}},'agreementID':ag,'classification':{'id':'03100000-2'},'dateModified':'2026-12-25T09:00:00+02:00'}
  sub={'id':sid,'status':'complete','qualificationID':qid,'frameworkID':fid,'datePublished':'2026-12-25T09:01:02+02:00','tenderers':[{'name':'ТОВ ВЛАСНА ФІКСТУРА REG07','identifier':{'id':code,'scheme':'UA-EDR'},'address':{'countryName':'Україна','countryCode':'UA'}}]}
  q={'id':qid,'frameworkID':fid,'submissionID':sid,'qualificationType':'electronicCatalogue','status':status,'date':stamp,'dateModified':'2026-12-28T18:33:44.987654+02:00'}
  if source_mode:q['mode']=source_mode
  contract={'id':cid,'qualificationID':qid,'status':'active','suppliers':[{'identifier':{'id':code}}]}
  S.save_framework(fw)
  with S.db() as c:
   c.execute('INSERT INTO submissions(id,framework_id,supplier_code,supplier_name,qualification_id,raw_json,synced_at)VALUES(?,?,?,?,?,?,?)',(sid,fid,code,'ТОВ ВЛАСНА ФІКСТУРА REG07',qid,json.dumps(sub),S.now_iso()))
   c.execute('INSERT INTO qualifications(id,framework_id,submission_id,status,raw_json,synced_at)VALUES(?,?,?,?,?,?)',(qid,fid,sid,'pending','{}',S.now_iso()))
   c.execute('INSERT INTO application_fields(submission_id,updated_at)VALUES(?,?)',(sid,S.now_iso()))
   if profile is not None:
    c.execute('INSERT INTO supplier_edr_profiles(supplier_code,edr_status,edr_checked_at,edr_officer,manager_name,full_name,synced_at)VALUES(?,?,?,?,?,?,?)',(code,edr_status,profile,'Стара УО',OLD,'СТАРИЙ ПОВНИЙ ПАКЕТ',S.now_iso()))
    S.establish_current_supplier_manager(c,code,OLD,observed_at='2026-12-24T12:00:00+02:00',literal_code=True)
  st,response=T.http('/api/applications/'+sid,{'protocol_date':'2026-12-25','manager_name':MANAGER},'PATCH');self.assertEqual(st,200,response)
  with S.db() as c:
   c.execute("UPDATE application_fields SET protocol_number='OWN-REG07',protocol_officer='Власна УО',protocol_decision='admit',marketplace_decision='admit',generated_protocol_number='OWN-REG07',generated_protocol_date='2026-12-25',generated_protocol_decision='admit',protocol_generated_at='2026-12-25T10:15:16+02:00' WHERE submission_id=?",(sid,))
   if complete:
    c.execute('INSERT INTO formed_protocols(id,protocol_number,protocol_date,officer,series_key,version,status,created_at,created_by,document_path,document_sha256,count_all,count_admitted,count_rejected)VALUES(?,?,?,?,?,1,?,?,?,?,?,1,1,0)',('p-'+sid,'OWN-REG07','2026-12-25','Власна УО','series-'+sid,'active',S.now_iso(),'owned.fixture','own-unserved-reg07','0'*64))
    c.execute('INSERT INTO formed_protocol_members VALUES(?,?,0,?,1)',('p-'+sid,sid,'{}'))
  return {'sid':sid,'code':code,'fid':fid,'qid':qid,'cid':cid,'ag':ag,'fw':fw,'sub':sub,'q':q,'contract':contract,'contracts':True}
 def sync(self,k):
  def scoped(fid,kind,cursor=None):
   self.assertEqual(fid,k['fid']);return iter([[k['sub']] if kind=='submissions' else [k['q']]])
  def pages(url,cursor=None):
   self.assertIn('/agreements/'+k['ag']+'/contracts',url);return iter([[k['contract']] if k['contracts'] else []])
  before=self.rows(k);error=None
  try:
   with patch.object(S,'scoped_pages',side_effect=scoped),patch.object(S,'paginated_pages',side_effect=pages),patch.object(S,'enqueue_contract_experience_search',return_value=0):return S.sync_one_framework(k['fid'],framework=k['fw'])
  except BaseException as exc:error=repr(exc);raise
  finally:
   with (OUTPUT/'NATIVE-TRANSITIONS.jsonl').open('a',encoding='utf8') as stream:stream.write(json.dumps({'testID':self.id(),'sourceQualification':k['q'],'before':before,'after':self.rows(k),'error':error},ensure_ascii=False)+'\n')
 def rows(self,k):
  with S.db() as c:
   p=c.execute('SELECT * FROM supplier_edr_profiles WHERE supplier_code=?',(k['code'],)).fetchone()
   return dict(p) if p else {},[dict(x) for x in c.execute('SELECT * FROM supplier_edr_verification_events WHERE supplier_code=? ORDER BY id',(k['code'],))]
 def api(self,k):
  status,data=T.http('/api/supplier-profile/'+k['code']);self.assertEqual(status,200,data);return data
 def applied(self,k):
  self.sync(k);p,events=self.rows(k);self.assertEqual(p['edr_checked_at'],k['q']['date']);self.assertEqual([e['event_type'] for e in events],['qualification_publication','admission']);self.assertTrue(self.a.event_proof(events[1])['projection_eligible']);return p,events
 def test_A01_primary_exact_publication(self):
  k=self.case();p,events=self.applied(k);data=self.api(k);self.assertEqual(data['edr_profile']['edr_checked_at'],STAMP);self.assertEqual(data['edr_profile']['verification_source'],self.a.PUBLICATION_SOURCE);self.assertNotEqual(p['edr_checked_at'],k['q']['dateModified']);self.assertEqual(json.loads(events[1]['snapshot_json'])['source_original'],STAMP)
  (OUTPUT/'A01-NATIVE-HTTP.json').write_text(json.dumps({'mode':F.MODE,'profile':p,'events':events,'api':data},ensure_ascii=False,indent=2)+'\n',encoding='utf8')
 def test_A02_repeated_qualification_new_identity(self):
  first=self.case();before=self.applied(first);other=self.case(stamp='2026-12-26T14:15:16.123456+02:00',code=first['code']);self.sync(other)
  profile,events=self.rows(first);self.assertEqual(profile['edr_checked_at'],other['q']['date']);self.assertEqual(events[:2],before[1]);self.assertEqual(len(events),4);self.assertNotEqual(first['qid'],other['qid'])
 def test_A03_repeat_sync_no_edr_write(self):
  k=self.case();before=self.applied(k)
  with patch.object(self.a,'publication',wraps=self.a.publication) as calls:self.sync(k);self.assertEqual(calls.call_count,0)
  self.assertEqual(self.rows(k),before)
 def test_A04_dateModified_is_not_clock(self):
  k=self.case();before=self.applied(k);k['q']['dateModified']='2026-12-29T23:59:59.999999+02:00';self.sync(k);self.assertEqual(self.rows(k),before)
 def test_A05_arbitrary_metadata_change(self):
  k=self.case();before=self.applied(k);k['q']['documents']=[{'id':'metadata-only'}];self.sync(k);self.assertEqual(self.rows(k),before)
 def test_A06_same_decision_changed_date_conflicts(self):
  k=self.case();before=self.applied(k);k['q']['date']='2026-12-26T14:15:16.123456+02:00';self.sync(k);self.assertEqual(self.rows(k),before)
  import supplier_selection
  with S.db() as c:self.assertEqual(supplier_selection.registry_members(c,[k['fid']])[0]['admission_at'],STAMP)
 def test_A07_pending_not_admission(self):
  k=self.case(status='pending');self.sync(k);self.assertEqual(self.rows(k),({},[]));self.assertFalse(self.api(k)['edr_profile'].get('edr_checked_at'))
 def test_A08_unsuccessful_not_admission(self):
  k=self.case(status='unsuccessful');self.sync(k);self.assertEqual(self.rows(k),({},[]));self.assertFalse(self.api(k)['admission_publications'])
  prior=self.case();before=self.applied(prior);rejected=self.case(status='unsuccessful',code=prior['code']);self.sync(rejected);self.assertEqual(self.rows(prior),before)
 def test_A09_local_admit_without_published_active(self):
  k=self.case(status='pending');self.sync(k);self.assertEqual(self.rows(k),({},[]))
 def test_A10_no_timestamp_fallback(self):
  for stamp in (None,'','2026-12-25','2026-12-25T14:15:16','bad','2026-02-30T12:00:00+02:00'):
   with self.subTest(stamp=stamp):
    k=self.case(stamp=stamp);self.sync(k);self.assertEqual(self.rows(k),({},[]));self.assertFalse(self.api(k)['edr_profile'].get('edr_checked_at'))
 def test_A11_identity_guards(self):
  for field,value in [('frameworkID','foreign'),('submissionID','foreign'),('qualificationType','foreign')]:
   with self.subTest(field=field):
    k=self.case();k['q'][field]=value;self.sync(k);self.assertEqual(self.rows(k),({},[]))
 def test_A12_multiple_qualification_ids_not_sid_dedup(self):
  k=self.case();self.applied(k);q=copy.deepcopy(k['q']);q['id']+='-second';q['date']='2026-12-26T14:15:16.123456+02:00'
  with S.db() as c:
   c.execute('INSERT INTO qualifications(id,framework_id,submission_id,status,raw_json,synced_at)VALUES(?,?,?,?,?,?)',(q['id'],k['fid'],k['sid'],'active',json.dumps(q),S.now_iso()));r=self.a.publication(c,q['id'],S.now_iso());self.assertEqual(r['reason'],'created')
  self.assertEqual(len([e for e in self.rows(k)[1] if e['event_type']=='qualification_publication']),2)
 def preserve(self,profile,status='Припинено'):
  k=self.case(profile=profile,edr_status=status);before=self.rows(k)[0]
  with S.db() as c:manager=[tuple(r) for r in c.execute('SELECT * FROM supplier_managers WHERE supplier_code=?',(k['code'],))]
  self.sync(k);p,events=self.rows(k);self.assertEqual(p,before);self.assertEqual(len(events),2);self.assertFalse(self.a.event_proof(events[-1])['projection_eligible'])
  with S.db() as c:self.assertEqual([tuple(r) for r in c.execute('SELECT * FROM supplier_managers WHERE supplier_code=?',(k['code'],))],manager)
  return k
 def test_A13_newer_same_day_preserved_whole(self):self.preserve('2026-12-25T16:00:00.123457+02:00')
 def test_A14_newer_next_day_preserved_whole(self):self.preserve('2026-12-26T12:00:00+02:00')
 def test_A15_older_check_updated(self):
  k=self.case(profile='2026-12-24T12:00:00+02:00',edr_status='Припинено');self.applied(k);self.assertEqual(self.rows(k)[0]['edr_officer'],'Власна УО')
 def test_A16_equal_instant_preserves_independent_check(self):self.preserve('2026-12-25T12:15:16.123456Z')
 def test_A17_historical_day_unknown_order(self):
  self.preserve('2026-12-25');self.preserve('2026-12-25T00:00:00.000+02:00')
 def test_A18_previous_historical_day_new_decision(self):
  k=self.case(profile='2026-12-24');self.applied(k)
 def test_A19_invalid_or_unknown_current_time(self):
  for stamp in ('invalid',''):
   with self.subTest(stamp=stamp):self.preserve(stamp)
 def test_A20_full_microseconds_all_projections(self):
  k=self.case();self.applied(k)
  with S.db() as c:
   current=self.e.current_verification_projections(c,[k['code']])[k['code']];canonical=self.e.canonical_supplier_edr_states(c,[k['code']])[k['code']]
   self.assertEqual(current['verification_date'],STAMP);self.assertEqual(canonical['verification_date'],STAMP);self.assertEqual(S.google_reader_cycle.states(c,[k['code']])[k['code']]['values']['I'],STAMP)
   import supplier_registry_integration
   integration=next(row for row in supplier_registry_integration.full_registry(c)['items'] if row['supplier_code']==k['code']);self.assertEqual(integration['verification_date'],STAMP);self.assertEqual(integration['verification_datetime_precision'],'instant')
   snapshot=self.e.source_snapshot({'ФОП':[list(self.e.HEADERS)],'ЮО':[list(self.e.HEADERS),F.cells(k['code'],D=MANAGER,I='2026-12-27T12:00:00+02:00')]})
   legacy=self.e.build_preview(c,snapshot,sandbox_mode=F.MODE=='sandbox');self.assertEqual(legacy['items'][0]['datetime_gate']['reason'],'newer')
  self.assertEqual(S._supplier_edr_excel_datetime(STAMP).microsecond,123456)
  self.assertEqual(S._clarity_export_timestamp(STAMP),STAMP.replace('T',' ',1))
  self.assertEqual(S.google_reader_cycle.date_info(STAMP)['kind'],'invalid')
 def test_A21_one_microsecond_boundary(self):
  self.preserve('2026-12-25T14:15:16.123457+02:00');k=self.case(profile='2026-12-25T14:15:16.123455+02:00');self.applied(k)
 def test_A22_equivalent_timezone_repeat(self):
  k=self.case();before=self.applied(k);k['q']['date']='2026-12-25T12:15:16.123456Z';self.sync(k);self.assertEqual(self.rows(k),before)
 def test_A23_offset_crosses_calendar_day(self):
  k=self.case(stamp='2026-12-26T00:10:00.123456+14:00',profile='2026-12-25T11:00:00+02:00');self.applied(k);self.assertEqual(self.a.source_instant(k['q']['date']).isoformat(),'2026-12-25T10:10:00.123456+00:00')
  self.assertEqual(self.e.freshness_state('Активний',k['q']['date'],today=datetime(2026,12,28).date())['age_days'],3)
 def test_A24_genuine_midnight(self):
  k=self.case(stamp='2026-12-26T00:00:00+02:00');self.applied(k)
  with S.db() as c:
   st=S.google_reader_cycle.states(c,[k['code']])[k['code']];self.assertTrue(st['publication_time_trusted']);self.assertTrue(S.google_reader_cycle.date_info(st['values']['I'],trusted_current=True)['known'])
  self.assertFalse(S.google_reader_cycle.date_info('2026-12-26T00:00:00+02:00')['known'])
  other=self.case(stamp='2026-12-26T00:00:00.000001+02:00',code=k['code']);self.sync(other);self.assertEqual(self.rows(k)[0]['edr_checked_at'],other['q']['date'])
 def test_A25_unsupported_precision_rejected(self):
  k=self.case(stamp='2026-12-25T14:15:16.1234567+02:00');self.sync(k);self.assertEqual(self.rows(k),({},[]))
 def test_A26_no_historical_backfill(self):
  k=self.case(stamp='2026-12-24T14:15:16.123456+02:00',profile='2026-12-24');before=self.rows(k);self.sync(k);self.assertEqual(self.rows(k),before)
 def test_A27_delayed_contract_uses_frozen_time(self):
  k=self.case();k['contracts']=False;self.sync(k);self.assertEqual(len(self.rows(k)[1]),1);k['contracts']=True;self.applied(k)
 def test_A28_publication_without_complete_packet(self):
  k=self.case(complete=False);self.sync(k);p,events=self.rows(k);self.assertFalse(p);self.assertEqual(len(events),1);data=self.api(k);self.assertEqual(data['admission_publications'][0]['occurred_at'],STAMP);self.assertFalse(data['edr_profile'].get('edr_checked_at'))
  with S.db() as c:
   c.execute('INSERT INTO formed_protocols(id,protocol_number,protocol_date,officer,series_key,version,status,created_at,created_by,document_path,document_sha256,count_all,count_admitted,count_rejected)VALUES(?,?,?,?,?,1,?,?,?,?,?,1,1,0)',('p-'+k['sid'],'OWN-REG07','2026-12-25','Власна УО','series-'+k['sid'],'active',S.now_iso(),'owned.fixture','own-unserved-reg07','0'*64))
   c.execute('INSERT INTO formed_protocol_members VALUES(?,?,0,?,1)',('p-'+k['sid'],k['sid'],'{}'))
  self.applied(k);self.assertEqual(self.rows(k)[1][0],events[0])
 def test_A29_rollback_and_retry(self):
  k=self.case();original=self.e._insert_event
  def fail(*args,**kwargs):original(*args,**kwargs);raise RuntimeError('OWN REG07 failure after admission insert')
  with patch.object(self.e,'_insert_event',side_effect=fail),self.assertRaisesRegex(RuntimeError,'OWN REG07'):self.sync(k)
  self.assertEqual(self.rows(k),({},[]));self.applied(k)
 def test_A30_concurrent_same_decision(self):
  k=self.case()
  with S.db() as c:
   c.execute('UPDATE qualifications SET status=?,raw_json=? WHERE id=?',('active',json.dumps(k['q']),k['qid']))
   c.execute('INSERT INTO registry_contracts(id,framework_id,qualification_id,supplier_code,status,raw_json,synced_at)VALUES(?,?,?,?,?,?,?)',(k['cid'],k['fid'],k['qid'],k['code'],'active',json.dumps(k['contract']),S.now_iso()))
  self.assertEqual(self.rows(k),({},[]));errors=[];reasons=[]
  def job():
   try:
    with S.db() as c:
     c.execute('BEGIN IMMEDIATE');reasons.append(self.a.publication(c,k['qid'],S.now_iso())['reason']);self.e.materialize_effective_admission(c,k['cid'],S.now_iso())
   except Exception as exc:errors.append(repr(exc))
  workers=[threading.Thread(target=job) for _ in range(4)]
  for w in workers:w.start()
  for w in workers:w.join(10)
  self.assertFalse(any(w.is_alive() for w in workers));self.assertEqual(errors,[]);self.assertEqual(reasons.count('created'),1);self.assertEqual(len(self.rows(k)[1]),2);self.assertEqual(self.rows(k)[0]['edr_checked_at'],STAMP)
  (OUTPUT/'A30-CONCURRENCY.json').write_text(json.dumps({'workers':4,'firstCreationReasons':reasons,'errors':errors,'storedAfter':self.rows(k)},ensure_ascii=False,indent=2)+'\n',encoding='utf8')
 def reader_http(self,k,*,stale=False):
  cells=F.cells(k['code'],D=MANAGER,I='2026-12-27T12:00:00+02:00',E='Зареєстровано',L='ТЕСТОВА УО',M='REG07 Google receipt')
  source=F.source(cells)
  with patch.object(S,'google_reader_source',return_value=source):
   status,result=T.http('/api/supplier-edr-sync/preview',{'sheet':'ЮО'});self.assertEqual(status,202,result);cycle=result['cycle_id']
   def wait(phase):
    end=time.monotonic()+15
    while time.monotonic()<end:
     st,data=T.http('/api/supplier-edr-sync-status?sheet='+urllib.parse.quote('ЮО'));self.assertEqual(st,200,data)
     if data.get('phase') in phase:return data
     time.sleep(.025)
    self.fail('Owned Reader deadline: '+repr(data))
   preview=wait({'ready','failed'});self.assertEqual(preview['phase'],'ready',preview)
   if stale:
    with S.db() as c:c.execute('UPDATE supplier_edr_profiles SET edr_notes=? WHERE supplier_code=?',('OWN changed after Preview',k['code']))
   status,result=T.http('/api/supplier-edr-sync',{'sheet':'ЮО','cycle_id':cycle,'preview_revision':preview['revision'],'confirmed':True});self.assertEqual(status,202,result)
   done=wait({'completed','failed'});self.assertEqual(done['phase'],'completed',done)
  (OUTPUT/('READER-'+('stale' if stale else 'newer')+'.json')).write_text(json.dumps({'preview':preview,'result':done},ensure_ascii=False,indent=2)+'\n',encoding='utf8')
  return done
 def test_A31_native_http_reader_apply_and_stale(self):
  k=self.case();self.applied(k);done=self.reader_http(k);self.assertEqual(done.get('last_success',{}).get('successful'),1);self.assertTrue(self.rows(k)[0]['edr_checked_at'].startswith('2026-12-27T12:00:00'))
  k=self.case();self.applied(k);self.reader_http(k,stale=True);self.assertEqual(self.rows(k)[0]['edr_checked_at'],STAMP)
 def test_A32_old_google_receipt_not_new_check(self):
  k=self.case();self.applied(k)
  with S.db() as c:
   source=F.source(F.cells(k['code'],D=MANAGER,I='2026-12-24T12:00:00+02:00'));result=F.apply(c,source)
  self.assertEqual(self.rows(k)[0]['edr_checked_at'],STAMP)
 def test_A33_missing_completeness_not_fixed_by_time(self):
  k=self.case();
  with S.db() as c:c.execute("UPDATE formed_protocols SET officer='' WHERE id=?",('p-'+k['sid'],))
  self.sync(k);self.assertEqual(len(self.rows(k)[1]),1);self.assertFalse(self.rows(k)[0])
  k=self.case()
  with S.db() as c:c.execute("UPDATE application_fields SET manager_name='' WHERE submission_id=?",(k['sid'],))
  self.sync(k);self.assertEqual(len(self.rows(k)[1]),1);self.assertFalse(self.rows(k)[0])
 def test_A34_local_protocol_change_no_redate(self):
  k=self.case();before=self.applied(k)
  with S.db() as c:c.execute("UPDATE application_fields SET protocol_date='2026-12-28',generated_protocol_date='2026-12-28' WHERE submission_id=?",(k['sid'],))
  self.sync(k);self.assertEqual(self.rows(k),before);self.assertEqual(self.api(k)['edr_profile']['edr_checked_at'],STAMP)
 def test_A35_legacy_events_preserved_exact(self):
  k=self.case(stamp='2026-12-24T14:15:16.123456+02:00',profile='2026-12-24')
  with S.db() as c:
   self.e._insert_event(c,item={'supplier_code':k['code'],'source_submission_id':k['sid']},event_type='admission',occurred_at='2026-12-24',officer='Історична УО',source='PQM effective admission',changed_fields=[],snapshot={'submission_id':k['sid'],'decision':'admit','protocol_date':'2026-12-24'},created_at='2026-12-24')
  before=self.rows(k);self.sync(k);self.assertEqual(self.rows(k),before)
 def test_A36_fast_flow_new_active_first_seen(self):
  k=self.case()
  with S.db() as c:c.execute('DELETE FROM qualifications WHERE id=?',(k['qid'],))
  self.applied(k)
 def test_A37_mode_independent_semantics(self):
  self.assertEqual(S.SANDBOX_MODE,F.MODE=='sandbox');k=self.case();self.applied(k);self.assertEqual(self.api(k)['edr_canonical']['verification_date'],STAMP)
 def test_A38_prozorro_test_mode_boundary(self):
  k=self.case(source_mode='test');self.sync(k);p,events=self.rows(k)
  if F.MODE=='production':self.assertEqual((p,events),({},[]))
  else:self.assertEqual(p['edr_checked_at'],STAMP);self.assertEqual(self.a.event_proof(events[0])['source_mode'],'test')
 def test_A39_activation_restart_foreign_invalid_and_schema(self):
  with S.db() as c:before=dict(c.execute('SELECT * FROM runtime_feature_settings WHERE feature_key=?',(self.a.ACTIVATION_KEY,)).fetchone());schema=[tuple(r) for r in c.execute('SELECT type,name,tbl_name,sql FROM sqlite_master ORDER BY type,name')]
  with S.db() as c:
   c.execute('BEGIN IMMEDIATE');self.a.activate(c,expected_environment=F.MODE,release_as='1'*40,actor='owned.restart')
  with S.db() as c:
   self.assertEqual(dict(c.execute('SELECT * FROM runtime_feature_settings WHERE feature_key=?',(self.a.ACTIVATION_KEY,)).fetchone()),before)
   self.assertEqual([tuple(r) for r in c.execute('SELECT type,name,tbl_name,sql FROM sqlite_master ORDER BY type,name')],schema)
  for variant in ('missing','disabled','malformed','foreign'):
   with self.subTest(variant=variant):
    with S.db() as c:
     c.execute('DELETE FROM runtime_feature_settings WHERE feature_key=?',(self.a.ACTIVATION_KEY,));c.execute('INSERT INTO runtime_feature_settings VALUES(?,?,?,?)',tuple(before[k] for k in ('feature_key','enabled','updated_at','updated_by')))
    k=self.case()
    with S.db() as c:
     c.execute('DELETE FROM runtime_feature_settings WHERE feature_key=?',(self.a.ACTIVATION_KEY,));v=dict(before)
     if variant=='disabled':
      proof=json.loads(v['updated_by']);proof['activation_state']='disabled';v['updated_by']=json.dumps(proof)
     if variant=='malformed':v['updated_by']='{}'
     if variant=='foreign':
      proof=json.loads(v['updated_by']);proof['environment']='production' if F.MODE=='sandbox' else 'sandbox';v['updated_by']=json.dumps(proof)
     if variant!='missing':c.execute('INSERT INTO runtime_feature_settings VALUES(?,?,?,?)',tuple(v[k] for k in ('feature_key','enabled','updated_at','updated_by')))
    self.sync(k);self.assertEqual(self.rows(k),({},[]))
 def test_A40_native_API_Excel_browser_and_resource_path(self):
  k=self.case();self.applied(k);data=self.api(k)
  import supplier_selection
  with S.db() as c:
   export=supplier_selection.export_rows(c,{'framework_id':[k['fid']],'registry_only':['1']},{k['code']});self.assertEqual(export[0]['values'][2],STAMP)
  request=urllib.request.Request(T.url+'/api/suppliers-registry/export.xlsx?registry_only=1&framework_id='+k['fid'],headers={'Cookie':T.cookie})
  with urllib.request.urlopen(request,timeout=20) as response:self.assertEqual(response.status,200);raw=response.read()
  from openpyxl import load_workbook
  workbook=load_workbook(io.BytesIO(raw),read_only=True);values=list(workbook.active.values);workbook.close();self.assertEqual(values[1][2].date().isoformat(),'2026-12-25')
  (OUTPUT/'A40-EXPORT.xlsx').write_bytes(raw)
  from reg07_browser import browser
  browser(T,k,MAPPING,OUTPUT)
  with S.db() as c:
   c.execute('BEGIN IMMEDIATE');count=[0];c.set_trace_callback(lambda sql:count.__setitem__(0,count[0]+1));tracemalloc.start();start=time.perf_counter();before=c.total_changes
   for _ in range(200):self.a.publication(c,k['qid'],S.now_iso());self.e.materialize_effective_admission(c,k['cid'],S.now_iso())
   elapsed=time.perf_counter()-start;current,peak=tracemalloc.get_traced_memory();tracemalloc.stop();c.set_trace_callback(None);self.assertEqual(c.total_changes,before)
   stats={'scope':'200 replay publication/full-packet paths on one own decision; no full resource workload','elapsedSeconds':elapsed,'SQLStatements':count[0],'ledgerProfileRowChanges':c.total_changes-before,'tracedPeakBytes':peak,'schemaDelta':0}
  (OUTPUT/'RESOURCE-REG07.json').write_text(json.dumps(stats,indent=2)+'\n',encoding='utf8')
  targets=[self.case() for _ in range(20)]
  with S.db() as c:
   for target in targets:
    c.execute('UPDATE qualifications SET status=?,raw_json=? WHERE id=?',('active',json.dumps(target['q']),target['qid']))
    c.execute('INSERT INTO registry_contracts(id,framework_id,qualification_id,supplier_code,status,raw_json,synced_at)VALUES(?,?,?,?,?,?,?)',(target['cid'],target['fid'],target['qid'],target['code'],'active',json.dumps(target['contract']),S.now_iso()))
  with S.db() as c:
   from reg07_metrics import rss
   rss_before=rss();c.execute('BEGIN IMMEDIATE');count=[0];c.set_trace_callback(lambda sql:count.__setitem__(0,count[0]+1));before=c.total_changes;tracemalloc.start();start=time.perf_counter()
   for target in targets:self.assertEqual(self.a.publication(c,target['qid'],S.now_iso())['reason'],'created');self.assertTrue(self.e.materialize_effective_admission(c,target['cid'],S.now_iso()))
   elapsed=time.perf_counter()-start;current,peak=tracemalloc.get_traced_memory();tracemalloc.stop();c.set_trace_callback(None);rss_after=rss()
   first={'scope':'20 first publication/full-packet writes; caller transaction; preparation excluded','decisions':20,'newLedgerEvents':c.execute("SELECT COUNT(*) FROM supplier_edr_verification_events WHERE supplier_code IN ("+','.join('?' for _ in targets)+')',[target['code'] for target in targets]).fetchone()[0],'elapsedSeconds':elapsed,'SQLStatements':count[0],'allRowChangesIncludingExistingShadowHooks':c.total_changes-before,'tracedPeakBytes':peak,'processRSSBefore':rss_before,'processRSSAfter':rss_after}
   self.assertEqual(first['newLedgerEvents'],40)
  (OUTPUT/'RESOURCE-FIRST-WRITE.json').write_text(json.dumps(first,indent=2)+'\n',encoding='utf8')
