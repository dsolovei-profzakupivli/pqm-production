"""Independent variations of the specified time/packet/activation contracts."""
import copy,json,unittest
from pathlib import Path
def make(m):
 class Independent(m.AdmissionTime):
  def evidence(self,label,k,**values):
   with (m.OUTPUT/'OWN-TRACES.jsonl').open('a',encoding='utf8')as out:out.write(json.dumps({'case':self.id(),'label':label,'source':k['q'],'stored':self.rows(k),**values},ensure_ascii=False,default=str)+'\n')
  def test_U01_missing_or_bad_marker_keeps_exact_current_projection(self):
   for variant in ['missing','malformed','foreign']:
    with self.subTest(variant=variant):
     # Reuse one own decision, never fake a projection or replace an assertion.
     self.setUp();k=self.case(stamp='2026-12-25T15:47:08.707001+02:00');self.applied(k);before=self.rows(k)
     with m.S.db()as c:
      marker=dict(c.execute('SELECT *FROM runtime_feature_settings WHERE feature_key=?',(self.a.ACTIVATION_KEY,)).fetchone())
      if variant=='missing':c.execute('DELETE FROM runtime_feature_settings WHERE feature_key=?',(self.a.ACTIVATION_KEY,))
      else:
       proof=json.loads(marker['updated_by']);proof={}if variant=='malformed'else{**proof,'environment':'sandbox'if m.F.MODE=='production'else'production'}
       c.execute('UPDATE runtime_feature_settings SET updated_by=? WHERE feature_key=?',(json.dumps(proof),self.a.ACTIVATION_KEY))
      c.execute("UPDATE application_fields SET protocol_date='2026-12-28',generated_protocol_date='2026-12-28' WHERE submission_id=?",(k['sid'],))
     self.sync(k);api=self.api(k);self.evidence(variant,k,original=before,api=api)
     self.assertEqual(self.rows(k),before)
     self.assertEqual(api['edr_profile']['edr_checked_at'],k['q']['date'])
     self.assertEqual(api['edr_canonical']['verification_date'],k['q']['date'])
  def test_U02_complete_newer_packet_and_manager_all_fields_preserved(self):
   k=self.case(stamp='2026-12-25T15:47:08.707001+02:00',profile='2026-12-25T15:47:08.707002+02:00',edr_status='Припинено')
   with m.S.db()as c:
    c.execute("UPDATE supplier_edr_profiles SET edr_notes='INDEPENDENT PROVENANCE',source_sheet='ЮО',source_row=77,full_name='FULL NEWER PACKET'WHERE supplier_code=?",(k['code'],))
    managers=[dict(r)for r in c.execute('SELECT *FROM supplier_managers WHERE supplier_code=?',(k['code'],))]
   before=self.rows(k);self.sync(k);after=self.rows(k);api=self.api(k)
   self.evidence('newer packet',k,before=before,api=api)
   self.assertEqual(after[0],before[0]);self.assertFalse(self.a.event_proof(after[1][-1])['projection_eligible'])
   with m.S.db()as c:self.assertEqual([dict(r)for r in c.execute('SELECT *FROM supplier_managers WHERE supplier_code=?',(k['code'],))],managers)
   self.assertEqual(api['edr_profile']['edr_checked_at'],before[0]['edr_checked_at'])
  def test_U03_late_manager_prerequisite_single_frozen_packet(self):
   k=self.case(stamp='2026-12-25T15:47:08.707003+02:00')
   with m.S.db()as c:c.execute("UPDATE application_fields SET manager_name=''WHERE submission_id=?",(k['sid'],))
   self.sync(k);first=self.rows(k);self.assertEqual(len(first[1]),1);self.assertFalse(first[0])
   with m.S.db()as c:c.execute('UPDATE application_fields SET manager_name=?WHERE submission_id=?',(m.MANAGER,k['sid']))
   self.sync(k);after=self.rows(k);self.evidence('late manager',k,before=first)
   self.assertEqual(after[1][0],first[1][0]);self.assertEqual(len(after[1]),2);self.assertEqual(after[0]['edr_checked_at'],k['q']['date'])
   self.sync(k);self.assertEqual(self.rows(k),after)
  def test_U04_no_fallback_with_rich_other_timestamps(self):
   for stamp in [None,'2026-12-25','2026-12-25T15:47:08.7070001+02:00']:
    with self.subTest(stamp=stamp):
     k=self.case(stamp=stamp);k['q'].update(dateModified='2026-12-26T20:30:40.999999+02:00',datePublished='2026-12-25T15:47:08+02:00')
     self.sync(k);self.evidence('no fallback',k,api=self.api(k));self.assertEqual(self.rows(k),({},[]))
  def test_U05_restart_init_no_T0_reset_or_schema_changes(self):
   with m.S.db()as c:
    marker=[tuple(r)for r in c.execute('SELECT *FROM runtime_feature_settings')];schema=[tuple(r)for r in c.execute('SELECT type,name,tbl_name,sql FROM sqlite_master ORDER BY type,name')]
   m.S.init_db()
   with m.S.db()as c:
    self.assertEqual([tuple(r)for r in c.execute('SELECT *FROM runtime_feature_settings')],marker)
    self.assertEqual([tuple(r)for r in c.execute('SELECT type,name,tbl_name,sql FROM sqlite_master ORDER BY type,name')],schema)
  def test_U06_rollback_source_profile_manager_and_events(self):
   k=self.case(stamp='2026-12-25T15:47:08.707005+02:00',profile='2026-12-24T11:12:13+02:00');before=self.rows(k)
   with m.S.db()as c:managers=[dict(r)for r in c.execute('SELECT *FROM supplier_managers WHERE supplier_code=?',(k['code'],))]
   original=self.e._insert_event
   def fail(*a,**kw):original(*a,**kw);raise RuntimeError('INDEPENDENT_ATOMIC_ABORT')
   with m.patch.object(self.e,'_insert_event',side_effect=fail),self.assertRaisesRegex(RuntimeError,'INDEPENDENT_ATOMIC_ABORT'):self.sync(k)
   self.assertEqual(self.rows(k),before)
   with m.S.db()as c:self.assertEqual([dict(r)for r in c.execute('SELECT *FROM supplier_managers WHERE supplier_code=?',(k['code'],))],managers)
   self.sync(k);self.assertEqual(self.rows(k)[0]['edr_checked_at'],k['q']['date']);self.evidence('rollback retry',k,before=before)
 return [Independent(n)for n in sorted(Independent.__dict__)if n.startswith('test_U')]
