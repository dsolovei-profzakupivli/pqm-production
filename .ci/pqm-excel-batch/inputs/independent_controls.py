from pathlib import Path
import sys,runpy,sqlite3,unittest,threading,random,json,ast
from unittest.mock import patch
R=Path(__file__).resolve().parent;P=Path('C:/Users/User/Documents/Codex/pqm-v329-excel-batch-fix-20261214');env=sys.argv[1]
sys.argv=[str(P/'checks.py'),env];ns=runpy.run_path(str(P/'checks.py'),run_name='independent_loaded_controls')
sc=ns['sc'];manual=ns['manual'];ar=ns['ar'];old=ns['previous'];unit=ns['unit']
class Independent(unittest.TestCase):
 setUp=unit.SupplierClassificationAccessTests.setUp
 tearDown=unit.SupplierClassificationAccessTests.tearDown
 add=unit.SupplierClassificationAccessTests.add
 def warm(self):return manual.register_effective_entity_type_sql(self.con)('00132012')
 def test_service_write_requires_one_validation_not_zero(self):
  expected=self.warm();self.con.execute('CREATE TABLE own_service(x)');self.con.commit()
  with sc._classification_snapshot(self.con)as token,patch.object(sc,'_primary_records',wraps=sc._primary_records)as primary:
   self.assertEqual(manual.register_effective_entity_type_sql(self.con,_snapshot=token)('00132012'),expected)
   manual.register_effective_entity_type_sql(self.con,_snapshot=token);self.assertEqual(primary.call_count,1)
 def test_savepoint_rollback_invalidates_live_proof(self):
  expected=self.warm()
  with sc._classification_snapshot(self.con)as token:
   self.con.execute('SAVEPOINT own');self.con.execute("UPDATE submissions SET raw_json='{}'WHERE id='a'");self.con.execute('ROLLBACK TO own');self.con.execute('RELEASE own')
   with patch.object(sc,'_primary_records',wraps=sc._primary_records)as primary:
    self.assertEqual(manual.register_effective_entity_type_sql(self.con,_snapshot=token)('00132012'),expected);self.assertEqual(primary.call_count,1)
 def test_expired_proof_with_new_transaction_cannot_borrow_cache(self):
  expected=self.warm()
  with sc._classification_snapshot(self.con)as token:pass
  self.con.execute('BEGIN')
  with patch.object(sc,'_primary_records',wraps=sc._primary_records)as primary:
   self.assertEqual(manual.register_effective_entity_type_sql(self.con,_snapshot=token)('00132012'),expected);self.assertEqual(primary.call_count,1)
  self.assertTrue(self.con.in_transaction);self.con.rollback()
 def test_two_simultaneous_owners_are_connection_bound(self):
  expected=self.warm();barrier=threading.Barrier(2);results=[];errors=[]
  def worker():
   con=sqlite3.connect(self.path);con.row_factory=sqlite3.Row
   try:
    with sc._classification_snapshot(con)as token:
     barrier.wait(timeout=5);self.assertIs(token['connection'],con)
     results.append(manual.register_effective_entity_type_sql(con,_snapshot=token)('00132012'));barrier.wait(timeout=5)
    self.assertFalse(con.in_transaction)
   except BaseException as e:errors.append(repr(e))
   finally:con.close()
  threads=[threading.Thread(target=worker)for _ in range(2)]
  for t in threads:t.start()
  for t in threads:t.join(10)
  self.assertFalse(any(t.is_alive()for t in threads));self.assertEqual(errors,[]);self.assertEqual(results,[expected,expected])
 def test_point_does_not_enter_batch_or_global_primary(self):
  queries=[];self.con.set_trace_callback(queries.append)
  with patch.object(sc,'build_index',side_effect=AssertionError('GLOBAL BUILD FORBIDDEN')):
   point=sc.resolve_one(self.con,'00132012')
  self.con.set_trace_callback(None);self.assertEqual(point,unit.previous_oracle().build_index(self.con)['00132012'])
  ranking=[q for q in queries if 'ROW_NUMBER'in q.upper()];self.assertEqual(ranking,[])
 def test_server_has_no_additional_public_snapshot_route(self):
  tree=ast.parse((P/env/'files/server.py').read_bytes())
  # Handoff is an internal Python argument, never populated from request params.
  for fn in [n for n in tree.body if isinstance(n,ast.FunctionDef)and n.name in ['list_qualified_suppliers','supplier_registry_excel']]:
   text=ast.get_source_segment((P/env/'files/server.py').read_text(encoding='utf-8'),fn)
   self.assertNotIn("params.get('_snapshot'",text);self.assertNotIn('params["_snapshot"]',text)
class SQLOracle(ns['AdmissionEquivalence']):
 def test_independent_randomized_full_evidence_and_order(self):
  rng=random.Random(761);codes=['00000001','0000001','DE-01','00 А','00135390']
  for j in range(90):
   code=rng.choice(codes);sid='own-'+str(j);status=rng.choice(['active','pending','unsuccessful']);self.add(code,sid,status=status)
  # Compare all ordered canonical events, not a digest of counts alone.
  before=old.admission_events(self.con,codes+codes);after=ar.admission_events(self.con,codes+codes)
  (R/(env+'-raw-event-order.json')).write_text(json.dumps({'old':before,'new':after},ensure_ascii=False,indent=2),encoding='utf-8')
  canonical=lambda rows:sorted(json.dumps(v,ensure_ascii=False,sort_keys=True)for v in rows)
  self.assertEqual(canonical(after),canonical(before))
  self.assertEqual(canonical(ar.current_admissions(self.con,codes)),canonical(old.current_admissions(self.con,codes)))
if __name__=='__main__':
 suite=unittest.TestSuite([unittest.defaultTestLoader.loadTestsFromTestCase(Independent),unittest.TestSuite([SQLOracle('test_independent_randomized_full_evidence_and_order')])])
 result=unittest.TextTestRunner(verbosity=2).run(suite);sys.exit(not result.wasSuccessful())
