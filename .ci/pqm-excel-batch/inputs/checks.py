"""Addressed synthetic SQLite checks; frozen accepted tests remain untouched."""
from pathlib import Path
import ast,atexit,importlib.util,json,os,sqlite3,sys,tempfile,time,types,unittest
from contextlib import closing
from unittest.mock import patch
R=Path(__file__).resolve().parent;F=R.parent/'pqm-v329-classification-optimization-20261214'
env=sys.argv.pop(1);source=json.loads((R/'sources.json').read_bytes())[env];base=Path(source['baseIdentity']['baseCandidate']);payload=Path(source['payload']);accepted=Path(source['baseIdentity']['overlay']);sys.path.insert(0,str(base));sys.dont_write_bytecode=True
mini=tempfile.TemporaryDirectory(prefix='pqm-excel-pinned-units-');atexit.register(mini.cleanup);runtime=Path(mini.name)
for name,path in {'supplier_classification.py':accepted/'supplier_classification.py','supplier_manual_classification.py':payload/'supplier_manual_classification.py','supplier_country_catalog.json':base/'supplier_country_catalog.json','test_supplier_classification_access.py':accepted/'test_supplier_classification_access.py','supplier_classification_test_inputs/previous.txt':accepted/'supplier_classification_test_inputs/previous.txt'}.items():
 target=runtime/name;target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(path.read_bytes())
sys.path.insert(0,str(runtime))
def load(name,path):
 m=types.ModuleType(name);m.__file__=str(path);m.__package__='';sys.modules[name]=m;exec(compile(path.read_bytes(),str(path),'exec'),m.__dict__);return m
sc=load('supplier_classification',runtime/'supplier_classification.py');manual=load('supplier_manual_classification',runtime/'supplier_manual_classification.py');ar=load('admission_resolver',payload/'admission_resolver.py');previous=load('previous_admission',base/'admission_resolver.py');unit=load('test_supplier_classification_access',runtime/'test_supplier_classification_access.py')

class SnapshotHandoff(unittest.TestCase):
 setUp=unit.SupplierClassificationAccessTests.setUp
 tearDown=unit.SupplierClassificationAccessTests.tearDown
 add=unit.SupplierClassificationAccessTests.add
 change=unit.SupplierClassificationAccessTests.change
 def warm(self):return manual.register_effective_entity_type_sql(self.con)('00132012')
 def test_live_owner_avoids_primary(self):
  expected=self.warm()
  with sc._classification_snapshot(self.con)as token,patch.object(sc,'_primary_records',wraps=sc._primary_records)as primary:
   self.assertEqual(manual.register_effective_entity_type_sql(self.con,_snapshot=token)('00132012'),expected);self.assertEqual(primary.call_count,0)
 def test_arbitrary_begin_falls_back_and_stays_open(self):
  expected=self.warm();self.con.execute('BEGIN')
  with patch.object(sc,'_primary_records',wraps=sc._primary_records)as primary:
   self.assertEqual(self.warm(),expected);self.assertEqual(primary.call_count,1);self.assertTrue(self.con.in_transaction)
 def test_expired_owner_falls_back(self):
  self.warm()
  with sc._classification_snapshot(self.con)as token:pass
  with patch.object(sc,'_primary_records',wraps=sc._primary_records)as primary:
   manual.register_effective_entity_type_sql(self.con,_snapshot=token);self.assertEqual(primary.call_count,1)
 def test_other_connection_proof_falls_back(self):
  self.warm();other=sqlite3.connect(self.path);other.row_factory=sqlite3.Row
  try:
   with sc._classification_snapshot(other)as token,patch.object(sc,'_primary_records',wraps=sc._primary_records)as primary:
    manual.register_effective_entity_type_sql(self.con,_snapshot=token);self.assertEqual(primary.call_count,1)
  finally:other.close()
 def test_write_then_rollback_does_not_poison(self):
  expected=self.warm()
  with sc._classification_snapshot(self.con)as token:
   self.con.execute("UPDATE submissions SET raw_json='{}'WHERE id='a'")
   with patch.object(sc,'_primary_records',wraps=sc._primary_records)as primary:
    self.assertNotEqual(manual.register_effective_entity_type_sql(self.con,_snapshot=token)('00132012'),expected);self.assertEqual(primary.call_count,1)
  self.assertEqual(self.warm(),expected)
 def test_commit_during_owner_cannot_borrow_newer_cache(self):
  expected=self.warm();writer=sqlite3.connect(self.path);writer.row_factory=sqlite3.Row
  try:
   with sc._classification_snapshot(self.con)as token:
    writer.execute("UPDATE submissions SET raw_json='{}'WHERE id='a'");writer.commit();sc.build_index(writer)
    with patch.object(sc,'_primary_records',wraps=sc._primary_records)as primary:
     self.assertEqual(manual.register_effective_entity_type_sql(self.con,_snapshot=token)('00132012'),expected);self.assertEqual(primary.call_count,1)
   self.assertNotEqual(self.warm(),expected)
  finally:writer.close()
 def test_manual_set_change_cancel_remains_current(self):
  self.warm()
  for rev,kind,cancel in [(0,'branch',False),(1,'association',False),(2,None,True)]:
   with self.con:manual.save_many(self.con,[{'supplier_code':'00132012','expected_revision':rev,'subject_type':kind,'residency':'UA'}],actor='synthetic',officer_id=7,officer_name='СИНТЕТИЧНА УО',confirm_replace=True,cancel=cancel)
   with sc._classification_snapshot(self.con)as token:
    actual=manual.register_effective_entity_type_sql(self.con,_snapshot=token)('00132012')
    self.assertEqual(actual['manual_classification_revision'],rev+1);self.assertEqual(actual['effective_subject_type'],'legal_entity'if cancel else kind)
  self.assertEqual([r['action']for r in manual.history(self.con,'00132012')],['cancel','change','set'])
 def test_alias_commit_revalidates_next_snapshot(self):
  self.warm();self.add('0013\u00a02012','new-alias','UA','legal_entity');self.con.commit()
  with sc._classification_snapshot(self.con)as token:
   result=manual.register_effective_entity_type_sql(self.con,_snapshot=token)('00132012')
   self.assertEqual(result['classification_reason'],'identifier_text_conflict')
 def test_result_mutation_cannot_poison_handoff(self):
  self.warm()
  with sc._classification_snapshot(self.con)as token:
   a=manual.register_effective_entity_type_sql(self.con,_snapshot=token)('00132012');a['subject_nature_sources'].append('bad')
   b=manual.register_effective_entity_type_sql(self.con,_snapshot=token)('00132012');self.assertNotIn('bad',b['subject_nature_sources'])

class AdmissionEquivalence(unittest.TestCase):
 def setUp(self):
  self.con=sqlite3.connect(':memory:');self.con.row_factory=sqlite3.Row
  self.con.executescript('''CREATE TABLE submissions(id TEXT PRIMARY KEY,supplier_code TEXT,qualification_id TEXT);
   CREATE INDEX ix_submissions_supplier ON submissions(supplier_code);
   CREATE TABLE qualifications(id TEXT PRIMARY KEY,submission_id TEXT,status TEXT,raw_json TEXT);
   CREATE INDEX ix_qualifications_status_submission ON qualifications(status,submission_id);
   CREATE TABLE supplier_edr_verification_events(supplier_code TEXT,event_type TEXT,occurred_at TEXT,source_submission_id TEXT,snapshot_json TEXT);''')
  self.add('00292333','one');self.add('DE-009','two');self.add('00135390','three')
 def tearDown(self):self.con.close()
 def add(self,code,sid,*,status='active',raw=None,backlink=None):
  q='q-'+sid;self.con.execute('INSERT INTO submissions VALUES(?,?,?)',(sid,code,q));self.con.execute('INSERT INTO qualifications VALUES(?,?,?,?)',(q,backlink or sid,status,raw if raw is not None else json.dumps({'id':q,'submissionID':sid,'status':'active','date':'2026-12-01T10:11:12+02:00'})))
 def check(self,codes):
  old=previous.admission_events(self.con,codes);new=ar.admission_events(self.con,codes)
  self.assertEqual(sorted(json.dumps(x,sort_keys=True)for x in old),sorted(json.dumps(x,sort_keys=True)for x in new));return new
 def test_complete_evidence_and_leading_zeros(self):self.assertEqual({x['supplier_code']for x in self.check(['00292333','00135390','DE-009'])},{'00292333','00135390','DE-009'})
 def test_empty_and_unknown_scope(self):self.assertEqual(self.check([]),[]);self.assertEqual(self.check(['292333','missing']),[])
 def test_inactive_and_bad_backlink(self):
  self.add('00292333','inactive',status='pending');self.add('00292333','wrong',backlink='not-wrong');self.assertEqual(len(self.check(['00292333'])),1)
 def test_json_proof_and_timestamp_validation(self):
  for sid,raw in [('bad','{broken'),('nodate','{}'),('wrong',json.dumps({'id':'q-wrong','submissionID':'wrong','status':'active','date':'2026-12-01'})),('mismatch',json.dumps({'id':'other','submissionID':'mismatch','status':'active','date':'2026-12-01T00:00:00Z'}))]:self.add('00292333',sid,raw=raw)
  self.assertEqual(len(self.check(['00292333'])),1)
 def test_historical_provenance_is_preserved(self):
  self.con.execute('INSERT INTO supplier_edr_verification_events VALUES(?,?,?,?,?)',('00292333','admission','2020-01-01T00:00:00Z','former',json.dumps({'submission_id':'former','decision':'admit'})))
  result=self.check(['00292333']);self.assertEqual(len(result),2);self.assertIn('snapshot_json',result[-1])
 def test_chunk_boundary_and_duplicate_request_codes(self):
  codes=[]
  for i in range(410):code=f'{i:08}';self.add(code,'batch-'+code);codes.append(code)
  self.assertEqual(len(self.check(codes+codes)),410)
 def test_query_plan_is_supplier_first(self):
  query=[];self.con.set_trace_callback(query.append);self.check(['00292333']);self.con.set_trace_callback(None)
  new=next(q for q in query if 'CROSS JOIN qualifications'in q)
  plan=[r[3]for r in self.con.execute('EXPLAIN QUERY PLAN '+new)];self.assertIn('ix_submissions_supplier',plan[0]);self.assertNotIn('status=',plan[0]);self.assertTrue(any('sqlite_autoindex_qualifications_1'in r for r in plan[1:]))

class ExportOwner(unittest.TestCase):
 """Control-flow tests only. Real business outputs are checked by probe.py."""
 setUp=unit.SupplierClassificationAccessTests.setUp
 tearDown=unit.SupplierClassificationAccessTests.tearDown
 add=unit.SupplierClassificationAccessTests.add
 def run_export(self,*,existing=False,registry=False,fail=False):
  tree=ast.parse((payload/'server.py').read_bytes());node=next(n for n in tree.body if isinstance(n,ast.FunctionDef)and n.name=='supplier_registry_excel')
  expected=manual.register_effective_entity_type_sql(self.con)('00132012');seen=[]
  if registry:
   self.con.execute('CREATE TABLE frameworks(id TEXT PRIMARY KEY)');self.con.execute("INSERT INTO frameworks VALUES('synthetic-framework')");self.con.commit()
   manual.register_effective_entity_type_sql(self.con)
  def listing(params,*,connection,_snapshot):
   seen.append((_snapshot['active'],connection.in_transaction));self.assertIs(_snapshot['connection'],connection)
   connection.execute('SELECT COUNT(*)FROM submissions').fetchone()
   # Exercise the early type-filter caller and subsequent final type column.
   self.assertEqual(manual.register_effective_entity_type_sql(connection,_snapshot=_snapshot)('00132012'),expected)
   return {'filtered_codes':['00132012'],'total':1}
  def rows(con,params,codes):
   self.assertTrue(con.in_transaction)
   if fail:raise RuntimeError('synthetic controlled export failure')
   return [{'values':['00132012','synthetic','2026-12-01T00:00:00Z','active','','']}]
  selection=types.SimpleNamespace(export_rows=rows,registry_members=lambda c,ids:[{'supplier_code':'00132012'}]);xlsx=types.SimpleNamespace(workbook=lambda rows,**kwargs:b'control-flow-only',HEADERS=(),WIDTHS=())
  namespace={'supplier_classification':sc,'supplier_manual_classification':manual,'list_qualified_suppliers':listing,'sqlite3':sqlite3,'Path':Path,'DB_PATH':str(self.path),'closing':closing,'time':time,'unicode_casefold':lambda x:str(x).casefold(),'re':__import__('re'),'edr_sync_v2':types.SimpleNamespace(normalize_person=lambda x:x,register_verification_sql_functions=lambda c:None)}
  exec(compile(ast.Module(body=[node],type_ignores=[]),'<exact export owner function>','exec'),namespace)
  if existing:self.con.execute('BEGIN')
  options={'registry_only':['1'],'framework_id':['synthetic-framework']}if registry else{'entity_type':['legal_entity']}
  with patch.dict(sys.modules,{'supplier_selection':selection,'supplier_xlsx':xlsx}),patch.object(sc,'_primary_records',wraps=sc._primary_records)as primary:
   if fail:
    with self.assertRaisesRegex(RuntimeError,'synthetic controlled'):namespace['supplier_registry_excel'](options,connection=self.con)
   else:self.assertEqual(namespace['supplier_registry_excel'](options,connection=self.con),b'control-flow-only')
   required_fallbacks=(2 if env=='production'and not fail and not registry else 1)if existing else 0
   self.assertEqual(primary.call_count,required_fallbacks)
  self.assertEqual(self.con.in_transaction,existing)
  if not registry:self.assertEqual(seen,[(not existing,True)])
 def test_owner_pins_before_first_business_read(self):self.run_export()
 def test_existing_begin_is_not_promoted(self):self.run_export(existing=True)
 def test_registry_owner_handoff(self):self.run_export(registry=True)
 def test_error_rolls_back_only_owned_read(self):self.run_export(fail=True)
 def test_error_preserves_external_transaction(self):self.run_export(existing=True,fail=True)

if __name__=='__main__':
 suite=unittest.defaultTestLoader.loadTestsFromTestCase(ExportOwner)if '--owner-only'in sys.argv else unittest.TestSuite([unittest.defaultTestLoader.loadTestsFromModule(unit),unittest.defaultTestLoader.loadTestsFromTestCase(SnapshotHandoff),unittest.defaultTestLoader.loadTestsFromTestCase(AdmissionEquivalence),unittest.defaultTestLoader.loadTestsFromTestCase(ExportOwner)])
 result=unittest.TextTestRunner(verbosity=2).run(suite);sys.exit(not result.wasSuccessful())
