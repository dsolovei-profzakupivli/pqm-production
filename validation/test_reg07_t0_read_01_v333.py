"""REG07-T0-READ-01. Explicitly configured own native HTTP/SQLite fixture only."""
import csv,io,json,unittest,urllib.request
from pathlib import Path

S=T=F=OUT=MAP=BASE=None
EXACT='2026-12-25T15:47:08.707001+02:00'

def configure(server,fixture_test,fixture,output,mapping,helpers):
 global S,T,F,OUT,MAP,BASE
 S,T,F,OUT,MAP,BASE=server,fixture_test,fixture,Path(output),mapping,helpers
 helpers.configure(server,fixture_test,fixture,output,mapping)

class T0Read(unittest.TestCase):
 def setUp(self):
  self.assertIsNotNone(BASE,'Explicit owned fixture must be configured')
  self.h=BASE.AdmissionTime(methodName='runTest');self.h.id=lambda:self.id();self.h.setUp();self.a=self.h.a;self.e=self.h.e
 def snapshot(self,k):
  with S.db() as c:
   return {'profile':self.h.rows(k)[0],'ledger':self.h.rows(k)[1],
           'marker':[tuple(r) for r in c.execute('SELECT * FROM runtime_feature_settings WHERE feature_key=?',(self.a.ACTIVATION_KEY,))],
           'schema':[tuple(r) for r in c.execute('SELECT type,name,tbl_name,sql FROM sqlite_master ORDER BY type,name')]}
 def evidence(self,label,**data):
  with (OUT/'READ-SIDE-TRACES.jsonl').open('a',encoding='utf8') as stream:stream.write(json.dumps({'testID':self.id(),'label':label,**data},ensure_ascii=False,default=str)+'\n')
 def corrupt(self,variant,k=None):
  with S.db() as c:
   if variant=='missing':c.execute('DELETE FROM runtime_feature_settings WHERE feature_key=?',(self.a.ACTIVATION_KEY,))
   elif variant in ('malformed','foreign'):
    marker=c.execute('SELECT updated_by FROM runtime_feature_settings WHERE feature_key=?',(self.a.ACTIVATION_KEY,)).fetchone();proof=json.loads(marker[0]);proof={} if variant=='malformed' else {**proof,'environment':'sandbox' if F.MODE=='production' else 'production'}
    c.execute('UPDATE runtime_feature_settings SET updated_by=? WHERE feature_key=?',(json.dumps(proof),self.a.ACTIVATION_KEY))
   else:self.assertEqual(variant,'valid')
   if k:c.execute("UPDATE application_fields SET protocol_date='2026-12-28',generated_protocol_date='2026-12-28' WHERE submission_id=?",(k['sid'],))
 def get_bytes(self,path):
  request=urllib.request.Request(T.url+path,headers={'Cookie':T.cookie})
  with urllib.request.urlopen(request,timeout=20) as response:self.assertEqual(response.status,200);return response.read()
 def consumers(self,k):
  with S.db() as c:
   before=c.total_changes
   current=self.e.current_verification_projections(c,[k['code']])[k['code']]
   canonical=self.e.canonical_supplier_edr_states(c,[k['code']])[k['code']]
   single=self.e.current_verification_event(c,k['code'])
   self.assertEqual(current['verification_date'],EXACT);self.assertEqual(current['verification_source'],self.a.PUBLICATION_SOURCE)
   self.assertEqual(canonical['verification_date'],EXACT);self.assertEqual(canonical['verification_event']['source'],self.a.PUBLICATION_SOURCE)
   self.assertEqual(single['occurred_at'],EXACT);self.assertEqual(single['source'],self.a.PUBLICATION_SOURCE)
   states=S.google_reader_cycle.states(c,[k['code']])[k['code']];self.assertEqual(states['values']['I'],EXACT);self.assertTrue(states['publication_time_trusted'])
   source=F.source(F.cells(k['code'],D=BASE.MANAGER,I='2026-12-26T12:00:00+02:00',L='ТЕСТОВА УО'))
   preview=S.google_reader_cycle.preview(c,source);item=preview['items'][0];self.assertEqual(item['conflicts'],[],item);self.assertTrue(item['changes'].get('I','').startswith('2026-12-26T12:00:00'))
   import supplier_registry_integration,supplier_selection
   integration=next(row for row in supplier_registry_integration.full_registry(c)['items'] if row['supplier_code']==k['code']);self.assertEqual(integration['verification_date'],EXACT)
   export=supplier_selection.export_rows(c,{'framework_id':[k['fid']],'registry_only':['1']},{k['code']});self.assertEqual(export[0]['values'][2],EXACT)
   self.assertEqual(c.total_changes,before,'Read-side probe must not write')
  api=self.h.api(k);self.assertEqual(api['edr_profile']['edr_checked_at'],EXACT);self.assertEqual(api['edr_profile']['verification_source'],self.a.PUBLICATION_SOURCE);self.assertEqual(api['edr_canonical']['verification_date'],EXACT)
  for columns in ('8','10'):
   raw=self.get_bytes('/api/supplier-edr-export?mode=selected&codes='+k['code']+'&columns='+columns)
   text=raw.decode('utf-8-sig');rows=list(csv.reader(io.StringIO(text)));self.assertEqual(len(rows[0]),int(columns));self.assertEqual(len(rows),2);self.assertIn(EXACT.replace('T',' ',1),rows[1]);(OUT/(self._testMethodName+'-'+columns+'.csv')).write_bytes(raw)
  raw=self.get_bytes('/api/suppliers-registry/export.xlsx?registry_only=1&framework_id='+k['fid'])
  from openpyxl import load_workbook
  workbook=load_workbook(io.BytesIO(raw),read_only=True);rows=list(workbook.active.values);workbook.close();self.assertEqual(rows[1][2].date().isoformat(),'2026-12-25')
  self.evidence('all consumers',source=k['q'],api=api,current=current,canonical=canonical,single=single,ReaderPreview=preview,registryProjection=integration,excelSource=export)
 def marker_case(self,variant):
  k=self.h.case(stamp=EXACT);self.h.applied(k);self.corrupt(variant,k);before=self.snapshot(k);self.h.sync(k)
  self.consumers(k);self.assertEqual(self.snapshot(k),before)
  self.evidence('marker variant '+variant,stored=before,after=self.snapshot(k))
  # New source decisions are still fail-closed; no read repair resets T0.
  if variant!='valid':
   other=self.h.case(stamp=EXACT);self.h.sync(other);self.assertEqual(self.h.rows(other),({},[]));self.assertEqual(self.snapshot(k),before)
 def test_REG07_T0_READ_01_missing(self):self.marker_case('missing')
 def test_REG07_T0_READ_01_malformed(self):self.marker_case('malformed')
 def test_REG07_T0_READ_01_foreign(self):self.marker_case('foreign')
 def test_valid_marker_unchanged_control(self):self.marker_case('valid')
 def test_pre_T0_stored_history_retains_day(self):
  for variant in ('valid','missing','malformed','foreign'):
   with self.subTest(marker=variant):
    self.h.setUp();k=self.h.case(stamp='2026-12-24T15:47:08.707001+02:00',profile='2026-12-24')
    with S.db() as c:self.e._insert_event(c,item={'supplier_code':k['code']},event_type='manual_edr',occurred_at='2026-12-24',officer='Історична УО',source='Historical independent observation',changed_fields=[],snapshot={'edr_status':'Зареєстровано'},created_at='2026-12-24')
    if variant=='valid':
     with S.db() as c:c.execute("UPDATE application_fields SET protocol_date='2026-12-24',generated_protocol_date='2026-12-24',protocol_generated_at='2026-12-24T12:00:00+02:00' WHERE submission_id=?",(k['sid'],))
     self.corrupt(variant)
    else:self.corrupt(variant,k)
    before=self.snapshot(k);self.h.sync(k);api=self.h.api(k)
    self.assertEqual(api['edr_profile']['edr_checked_at'],'2026-12-24');self.assertEqual(api['edr_canonical']['verification_date'],'2026-12-24')
    with S.db() as c:self.assertEqual(self.e.current_verification_projections(c,[k['code']])[k['code']]['verification_datetime_precision'],'day')
    self.assertEqual(self.snapshot(k),before);self.evidence('pre-T0 stored day '+variant,api=api,stored=before)
 def test_profile_only_unknown_time_retains_day(self):
  for variant in ('missing','malformed','foreign'):
   with self.subTest(marker=variant):
    self.h.setUp();k=self.h.case(stamp='2026-12-24T15:47:08.707001+02:00',profile='2026-12-24');self.corrupt(variant,k);before=self.snapshot(k);self.h.sync(k);api=self.h.api(k)
    with S.db() as c:current=self.e.current_verification_projections(c,[k['code']])[k['code']]
    self.assertEqual(api['edr_profile']['edr_checked_at'],'2026-12-24');self.assertEqual(api['edr_canonical']['verification_date'],'2026-12-24');self.assertEqual(current['verification_datetime_precision'],'day');self.assertEqual(current['verification_date'],'2026-12-24');self.assertEqual(self.snapshot(k),before)
    self.evidence('profile-only unknown day '+variant,api=api,current=current,stored=before)
 def test_pre_T0_virtual_requires_proven_cutoff(self):
  k=self.h.case(stamp='2026-12-24T15:47:08.707001+02:00')
  with S.db() as c:c.execute("UPDATE application_fields SET protocol_date='2026-12-24',generated_protocol_date='2026-12-24',protocol_generated_at='2026-12-24T12:00:00+02:00' WHERE submission_id=?",(k['sid'],))
  self.h.sync(k);self.assertEqual(self.h.rows(k),({},[]));api=self.h.api(k);self.assertEqual(api['edr_profile']['edr_checked_at'],'2026-12-24')
  self.corrupt('missing');before=self.snapshot(k);api=self.h.api(k);self.assertFalse(api['edr_profile'].get('edr_checked_at'));self.assertEqual(self.snapshot(k),before)
  with S.db() as c:self.assertEqual(c.execute('SELECT protocol_date FROM application_fields WHERE submission_id=?',(k['sid'],)).fetchone()[0],'2026-12-24')
  self.evidence('unproven virtual is excluded, historical application date untouched',api=api,stored=before)
 def test_frozen_export_fact_independent_of_T0(self):
  k=self.h.case(stamp=EXACT);self.h.applied(k);self.corrupt('foreign',k);before=self.snapshot(k)
  with S.db() as c:
   row=c.execute('SELECT raw_json FROM qualifications WHERE id=?',(k['qid'],)).fetchone();raw=json.loads(row[0]);raw['date']='2026-12-26T15:47:08.707001+02:00';c.execute('UPDATE qualifications SET raw_json=? WHERE id=?',(json.dumps(raw),k['qid']))
  self.consumers(k);self.assertEqual(self.snapshot(k),before)
 def test_native_Reader_Apply_and_stale_no_T0_repair(self):
  k=self.h.case(stamp=EXACT);self.h.applied(k);self.corrupt('missing',k)
  result=self.h.reader_http(k);self.assertEqual(result.get('last_success',{}).get('successful'),1)
  profile,events=self.h.rows(k);self.assertTrue(profile['edr_checked_at'].startswith('2026-12-27T12:00:00'));self.assertEqual(sum(e['event_type']=='qualification_publication' for e in events),1);self.assertEqual(sum(e['event_type']=='admission' for e in events),1)
  api=self.h.api(k);self.assertTrue(api['edr_profile']['edr_checked_at'].startswith('2026-12-27T12:00:00'));self.assertEqual(api['edr_profile']['verification_event_type'],'google_clarity')
  with S.db() as c:self.assertIsNone(self.a.activation(c));self.assertIsNone(c.execute('SELECT 1 FROM runtime_feature_settings WHERE feature_key=?',(self.a.ACTIVATION_KEY,)).fetchone())
  self.h.setUp();k=self.h.case(stamp=EXACT);self.h.applied(k);self.corrupt('malformed',k);marker=self.snapshot(k)['marker'];self.h.reader_http(k,stale=True);self.assertEqual(self.h.rows(k)[0]['edr_checked_at'],EXACT);self.assertEqual(self.snapshot(k)['marker'],marker);self.assertEqual(self.h.api(k)['edr_profile']['edr_checked_at'],EXACT)
 def test_actual_browser_exact_API_and_provenance(self):
  k=self.h.case(stamp=EXACT);self.h.applied(k);self.corrupt('missing',k);before=self.snapshot(k);self.h.sync(k)
  from reg07_browser import browser
  browser(T,k,MAP,OUT);self.assertEqual(self.snapshot(k),before)
 def test_legacy_optional_ledger_schema_read_only(self):
  import sqlite3
  from contextlib import closing
  with closing(sqlite3.connect(':memory:')) as c:
   c.row_factory=sqlite3.Row
   c.executescript('''CREATE TABLE submissions(id TEXT,supplier_code TEXT,qualification_id TEXT);
    CREATE TABLE qualifications(id TEXT,submission_id TEXT,status TEXT,raw_json TEXT);
    CREATE TABLE supplier_edr_verification_events(supplier_code TEXT,event_type TEXT,occurred_at TEXT,source_submission_id TEXT,snapshot_json TEXT);''')
   raw=json.dumps({'id':'q','submissionID':'s','status':'active','date':EXACT})
   c.execute('INSERT INTO submissions VALUES(?,?,?)',('s','001','q'));c.execute('INSERT INTO qualifications VALUES(?,?,?,?)',('q','s','active',raw));c.commit();c.execute('PRAGMA query_only=ON');before=c.total_changes
   self.assertEqual(self.a.current_admissions(c,{'001'})[0]['occurred_at'],EXACT);self.assertEqual(c.total_changes,before)
