"""Run the accepted DML matrix against the actual coherent registry cache.

The E1/E2 study remains immutable. Its three SQL diagnostic FAIL are reported
separately and are deliberately not converted to PASS here.
"""
import sys,json,sqlite3,time
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT))
from validation.v31_4.e12_catalogue import load
import edr_cache_contract as contract
import edr_registry_cache as registry
import edr_classification_cache as classification
import edr_monitoring_projection as projection


def main():
 out=Path(sys.argv[1]);out.mkdir(parents=True,exist_ok=True)
 s=load(out)
 try:
  s.main_operations()
  strict=[r for r in s.RESULT if r['status']!='PASS']
  assert len(strict)==3 and all(r['status']=='FAIL_SQL_DIAGNOSTIC' for r in strict)
  path=out/'dml-cache-synthetic.sqlite3';results=[]
  for t,kind,sql,params,prep,rb,sp in s.CASES:
   registry.CACHE.clear();classification.clear()
   source=s.clone(False)
   if prep:prep(source);source.commit()
   contract.MIGRATION.install(source)
   c=s.setup_functions(sqlite3.connect(path));source.backup(c);source.close();c.execute('PRAGMA journal_mode=WAL')
   def cached():return registry.thaw(registry.get(path,s.f.sync.register_verification_sql_functions).rows)
   try:
    before=cached()
    if sp:c.execute('SAVEPOINT op')
    s.execute(c,sql,params)
    if rb:
     assert sorted(cached(),key=lambda x:x['supplier_code'])==sorted(before,key=lambda x:x['supplier_code'])
     if sp:c.execute('ROLLBACK TO op');c.execute('RELEASE op')
     else:c.rollback()
    else:c.commit()
    with contract.snapshot(path,s.f.sync.register_verification_sql_functions) as (ro,state):
     expected=projection.build(ro)['rows']
    actual=cached()
    assert sorted(actual,key=lambda x:x['supplier_code'])==sorted(expected,key=lambda x:x['supplier_code'])
    results.append(dict(table=t,operation=kind,status='PASS'))
   finally:c.close()
  report=dict(cache_equals_uncached=results,strict_sql_diagnostic_failures_unchanged=strict)
  (out/'actual-cache-dml-results.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf8')
  print(json.dumps({'actual_cache_matrix_pass':len(results),'strict_FAIL_SQL_DIAGNOSTIC_preserved':len(strict)}))
 finally:s.BASE.close()
if __name__=='__main__':main()
