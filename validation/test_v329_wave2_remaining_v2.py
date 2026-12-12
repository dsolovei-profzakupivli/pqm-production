"""Current successor for explicit <=now and revision-required PATCH contracts.
Historical v1 assertions remain unchanged and available for historical runs.
"""
import sys,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from validation import test_v329_wave2_remaining as old
from datetime import datetime,timedelta,timezone
import json,tempfile

class Cohorts(old.Cohorts):
 # Replaced by explicit period-bound scenarios, retaining old source and evidence.
 test_half_open_kyiv_and_dst = None
 test_summary_shared_with_drilldown_and_protocol_independent = None
 def test_period_lower_bound_kyiv_offsets_dst_and_exact_cutoff(self):
  from zoneinfo import ZoneInfo
  for stamp in ['2026-03-29T12:00:00+03:00','2026-10-25T12:00:00+02:00','2026-12-11T12:00:00+02:00']:
   now=datetime.fromisoformat(stamp);first=now.date()-timedelta(days=2);start=datetime.combine(first,datetime.min.time(),ZoneInfo('Europe/Kyiv'))
   old.queue.register_current_clock(self.con);self.con.execute('DELETE FROM submissions');self.con.execute('DELETE FROM application_fields');self.con.execute("UPDATE frameworks SET raw_json=?",(json.dumps({'qualificationPeriod':{'endDate':'2099-01-01T00:00:00Z'}}),))
   values=[('before',start-timedelta(microseconds=1)),('start',start),('utc',start.astimezone(timezone.utc)),('middle',now-timedelta(days=1)),('now',now),('future',now+timedelta(microseconds=1))]
   for sid,value in values:self.con.execute("INSERT INTO submissions VALUES (?,'f1','SYNTHETIC','00000000',?,'q-pending')",(sid,value.isoformat()))
   clause,args,day=old.queue.current_qualification_scope(first.isoformat(),now);sql='SELECT s.id FROM submissions s JOIN frameworks f ON f.id=s.framework_id LEFT JOIN qualifications q ON q.id=s.qualification_id WHERE '+clause
   self.assertEqual({'start','utc','middle','now'},{r[0]for r in self.con.execute(sql,args)})
   for raw in [{},{'qualificationPeriod':{}},{'qualificationPeriod':{'endDate':'invalid'}},{'qualificationPeriod':{'endDate':now.isoformat()}}]:
    self.con.execute('UPDATE frameworks SET raw_json=?',(json.dumps(raw),));self.assertFalse(self.con.execute(sql,args).fetchall())
 def test_summary_shared_with_drilldown_and_manual_protocol_dependency(self):
  from unittest.mock import patch
  from validation.test_v329_queue_contract_v2 import FixedClock
  self.con.execute("UPDATE submissions SET date_published='2026-12-10T22:30:00Z' WHERE id='s1'")
  self.con.execute("UPDATE frameworks SET raw_json=?",(json.dumps({'qualificationPeriod':{'endDate':'2099-01-01T00:00:00Z'}}),))
  with patch.object(old.queue,'datetime',FixedClock):
   a=old.queue.get_current_qualification_summary(self.con,{'protocol_from':'2026-12-09','protocol_to':'2026-12-10'})
   b=old.queue.get_current_qualification_summary(self.con,{'protocol_from':'2026-12-11','protocol_to':'2026-12-11'})
   self.assertEqual((a['total'],a['from']),(1,'2026-12-11'));self.assertEqual(b['total'],0)
   old.queue.register_current_clock(self.con)
   clause,args=old.server.application_filter({'queue_current':['1'],'date_from':[a['from']],'queue_as_of':[a['as_of']]})
   self.assertEqual(['s1'],[r[0]for r in self.con.execute('SELECT s.id FROM submissions s JOIN frameworks f ON f.id=s.framework_id LEFT JOIN qualifications q ON q.id=s.qualification_id LEFT JOIN application_fields af ON af.submission_id=s.id LEFT JOIN framework_officers fo ON fo.framework_id=s.framework_id WHERE '+clause,args)])

class Forms(old.Forms):
 def test_all_cases_and_legacy_csv_roundtrip(self):
  with tempfile.TemporaryDirectory(prefix='pqm-v329-forms-v2-') as folder:
   path=Path(folder)/'overrides.csv';store=old.declension.OverrideStore(path)
   data={'entity_type':'legal_entity','original':'ТОВ «Синтетичне ім’я»','comment':'Ручна примітка',**{c:'форма '+c for c in old.declension.CASES if c!='nominative'}}
   saved=old.overrides.save_override(data,path=path);self.assertEqual(';'.join(old.overrides.FIELDS),path.read_text(encoding='utf-8-sig').splitlines()[0])
   for case in old.declension.CASES:
    result=old.declension.decline_name(data['original'],'legal_entity',case,store);self.assertEqual('resolved',result.status);self.assertEqual(data['original'] if case=='nominative' else ('форма '+case).upper(),result.value)
   legacy={k:v for k,v in data.items() if k in old.overrides.FIELDS};legacy['genitive']='нове'
   with self.assertRaises(old.overrides.OverrideRevisionError):old.overrides.save_override(legacy,saved['id'],path)
   old.overrides.save_override({**legacy,'expected_revision':saved['revision']},saved['id'],path)
   self.assertEqual('ФОРМА INSTRUMENTAL',old.overrides.list_overrides(path)[0]['instrumental']);self.assertEqual('НОВЕ',store.form(data['original'],'legal_entity','genitive'))

class HTTP(old.HTTP):
 @classmethod
 def setUpClass(cls):
  super().setUpClass()
  if cls.accepted:
   (cls.data/'declension_overrides.csv').write_bytes((Path(__file__).resolve().parents[1]/'config/declension_overrides.csv').read_bytes())

if __name__=='__main__':
 suite=unittest.TestSuite([unittest.defaultTestLoader.loadTestsFromTestCase(c) for c in (Cohorts,old.Sync,Forms,old.Nazk,old.DocumentGeneration)])
 suite.addTests(HTTP(name) for name in ['test_facets_sort_exports_and_permissions','test_identity_routes_preserve_artifacts_and_authorization','test_profile_new_kpis_and_scoped_supplier_excel'])
 raise SystemExit(not unittest.TextTestRunner(verbosity=2).run(suite).wasSuccessful())
