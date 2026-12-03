import unittest,ast,hashlib,json,subprocess,zipfile,sqlite3
from pathlib import Path
from validation.v31_4.fixtures import f,reset,contract
ROOT=Path(__file__).resolve().parents[2]
BASE='d9ca23f494ad2d911ff0bba429f827a8998f77ff'

def baseline(name):
 archive=Path(__file__).with_name('baseline.zip')
 if hashlib.sha256(archive.read_bytes()).hexdigest()!='bc622324eddbf37903ebdaeadb472a9e4900b8d722dc22cf67e10fc151741b5b':raise ValueError('Historical baseline archive identity mismatch')
 with zipfile.ZipFile(archive) as z:return z.read(name).decode('utf8')
def funcs(source):return {n.name:n for n in ast.parse(source).body if isinstance(n,(ast.FunctionDef,ast.ClassDef))}
def dump(n):return ast.dump(n,include_attributes=False)

class Integrity(unittest.TestCase):
 def test_business_functions_and_historical_inputs_unchanged(self):
  for path in ['edr_sync_v2.py','qualification_resolution.py','supplier_activity.py','app.js','index.html','styles.css','edr_review_exports.py','edr_resource_slot.py','auth_access.py']:
   self.assertEqual((ROOT/path).read_text(encoding='utf-8-sig').replace('\r\n','\n'),baseline(path).replace('\r\n','\n'),path)
  old=funcs(baseline('server.py'));new=funcs((ROOT/'server.py').read_text(encoding='utf-8-sig'))
  allowed={'_edr_monitoring_rows','_edr_monitoring_dk_map','_filter_edr_monitoring_rows','edr_monitoring_filtered_codes','list_edr_monitoring','edr_monitoring_export_csv','Handler'}
  for name in old:
   if name not in allowed:self.assertEqual(dump(old[name]),dump(new[name]),name)
  a=old['Handler'];b=new['Handler']
  before_methods={n.name:n for n in a.body if isinstance(n,ast.FunctionDef)}
  after_methods={n.name:n for n in b.body if isinstance(n,ast.FunctionDef)}
  for name in before_methods:
   if name!='_do_GET':self.assertEqual(dump(before_methods[name]),dump(after_methods[name]),name)
  # Exactly one HTTP registry branch gains retryable 503; all other handlers
  # and authorization code must remain byte-equivalent in AST.
  def without_registry(node):
   import copy
   node=copy.deepcopy(node)
   class Strip(ast.NodeTransformer):
    def visit_If(self,n):
     if isinstance(n.test,ast.Compare) and any(isinstance(x,ast.Constant) and x.value in {'/api/edr-monitoring','/api/supplier-edr-export'} for x in n.test.comparators):return ast.Pass()
     return self.generic_visit(n)
   return Strip().visit(node)
  self.assertEqual(dump(without_registry(a)),dump(without_registry(b)))
  oldclass=funcs(baseline('supplier_classification.py'));nowclass=funcs((ROOT/'supplier_classification.py').read_text(encoding='utf-8-sig'))
  for name in oldclass:
   if name!='build_index':self.assertEqual(dump(oldclass[name]),dump(nowclass[name]),name)
  oldbody=oldclass['build_index'].body
  start=next(i for i,n in enumerate(oldbody) if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='tables' for t in n.targets))
  end=next(i for i,n in enumerate(oldbody[start:],start) if isinstance(n,ast.If) and 'before' in ast.unparse(n.test))
  self.assertEqual([dump(x) for x in oldbody[start:end]],[dump(x) for x in nowclass['_build_index_uncached'].body[1:-1]])
 def test_runtime_migration_exact_accepted_class_and_sql(self):
  with zipfile.ZipFile(Path(__file__).with_name('accepted_e12.zip')) as z:accepted=funcs(z.read('mechanism.py').decode('utf-8-sig'))
  actual=funcs((ROOT/'edr_cache_migration.py').read_text(encoding='utf-8-sig'))
  # E1/E2 remains immutable. Only the independently requested guarded rollback
  # method changes; its new transaction semantics have dedicated race tests.
  import copy
  comparable=copy.deepcopy(actual['Migration'])
  old_uninstall=next(n for n in accepted['Migration'].body if isinstance(n,ast.FunctionDef) and n.name=='uninstall')
  comparable.body=[copy.deepcopy(old_uninstall) if isinstance(n,ast.FunctionDef) and n.name=='uninstall' else n for n in comparable.body]
  self.assertEqual(dump(accepted['Migration']),dump(comparable))
  self.assertEqual(hashlib.sha256((ROOT/'migrations/v314_cache/install.sql').read_bytes()).hexdigest(),'4a95e070e5cb5e6e5f74fa4b63bd918d42836bca5492ea024b6bcfa4102c7c55')
 def test_three_strict_failures_are_preserved_as_failures(self):
  with zipfile.ZipFile(Path(__file__).with_name('accepted_e12.zip')) as z:records=json.loads(z.read('operation-results.json'))
  failures=[r for r in records if r['status']!='PASS']
  self.assertEqual(len(failures),3);self.assertTrue(all(r['status']=='FAIL_SQL_DIAGNOSTIC' for r in failures))
 def test_atomic_install_and_rollback_every_boundary(self):
  source=reset();contract.MIGRATION.uninstall(source)
  try:
   for point in range(1,48):
    c=sqlite3.connect(':memory:');source.backup(c)
    try:
     with self.assertRaises(RuntimeError):contract.MIGRATION.install(c,inject_after=point)
     self.assertFalse(c.execute("SELECT 1 FROM sqlite_master WHERE name=?",(contract.TABLE,)).fetchone())
    finally:c.close()
   for point in range(1,47):
    c=sqlite3.connect(':memory:');source.backup(c);contract.MIGRATION.install(c)
    try:
     with self.assertRaises(RuntimeError):contract.MIGRATION.uninstall(c,inject_after=point)
     contract.MIGRATION.check(c)
    finally:c.close()
   contract.MIGRATION.install(source);before=contract.MIGRATION.check(source);self.assertEqual(before,contract.MIGRATION.install(source))
   contract.MIGRATION.uninstall(source);contract.MIGRATION.install(source);self.assertNotEqual(before[2],contract.MIGRATION.check(source)[2])
   self.assertEqual(source.execute('PRAGMA integrity_check').fetchone()[0],'ok');self.assertEqual(source.execute('PRAGMA foreign_key_check').fetchall(),[])
  finally:source.close()
if __name__=='__main__':unittest.main()
