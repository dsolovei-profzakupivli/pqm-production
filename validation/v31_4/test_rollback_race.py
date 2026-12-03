"""Two-connection epoch regression; local databases only, including old defect."""
import hashlib,json,sqlite3,tempfile,threading,time,types,unittest,zipfile,subprocess,sys,os
from pathlib import Path
from unittest.mock import patch
from contextlib import closing
from validation.v31_4.fixtures import reset,contract
import edr_cache_migration as current

class RollbackRace(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory(prefix='v314-epoch-');self.addCleanup(self.tmp.cleanup)
  self.path=Path(self.tmp.name)/'fixture.sqlite3'
  c=reset();d=sqlite3.connect(self.path);c.backup(d);c.close();d.close()
 def connect(self,**kw):
  c=sqlite3.connect(self.path,**kw);self.addCleanup(c.close);return c
 def business(self,c):
  names=[r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' AND name!=? ORDER BY name",(current.TABLE,))]
  return [(n,c.execute('SELECT * FROM "'+n+'" ORDER BY rowid').fetchall()) for n in names]
 def cli_race(self,module):
  a=self.connect();before=self.business(a);epoch=contract.MIGRATION.check(a)[2];a.close();new=[]
  original=sqlite3.connect
  def replace():
   with closing(original(self.path)) as b:
    contract.MIGRATION.uninstall(b);new.append(contract.MIGRATION.install(b)[2])
  class Interleave(sqlite3.Connection):
   fired=False
   def execute(s,sql,*args):
    if sql=='BEGIN IMMEDIATE' and not s.fired:s.fired=True;replace()
    return super().execute(sql,*args)
  def connect(*args,**kwargs):return original(*args,**kwargs,factory=Interleave)
  migration=module.Migration(contract.PLAN)
  with patch('sandbox_runtime.attest_internal_target',return_value=str(self.path)),patch.object(contract,'MIGRATION',migration),patch.object(module.sqlite3,'connect',connect):
   try:module.main(['rollback','--database',str(self.path),'--expected-source-schema',contract.PLAN['source_schema_sha256'],'--expected-epoch',epoch]);error=None
   except ValueError as e:error=str(e)
  c=original(self.path)
  try:return error,current.own_objects(c),before==self.business(c),new
  finally:c.close()
 def test_exact_old_cli_race_destroys_new_installation(self):
  p=Path(__file__).with_name('rollback_before.zip');self.assertEqual(hashlib.sha256(p.read_bytes()).hexdigest(),'58592d0147af160a18931f3f764547f0e3c4f7f53955e79b653a22bd9637b8df')
  old=types.ModuleType('old_epoch');exec(zipfile.ZipFile(p).read('edr_cache_migration.py'),old.__dict__)
  error,objects,unchanged,epochs=self.cli_race(old)
  self.assertIsNone(error);self.assertFalse(objects);self.assertTrue(unchanged);self.assertEqual(len(epochs),1)
 def test_same_interleaving_current_cli_refuses_and_keeps_all_47(self):
  error,objects,unchanged,epochs=self.cli_race(current)
  self.assertEqual(error,'Rollback epoch mismatch');self.assertEqual(len(objects),47);self.assertTrue(unchanged)
  with self.connect() as c:
   self.assertEqual(contract.MIGRATION.check(c)[2],epochs[0]);before=contract.MIGRATION.check(c)[3]
   c.execute("UPDATE supplier_edr_profiles SET full_name='after refusal' WHERE supplier_code='11111111'");c.commit()
   self.assertGreater(contract.MIGRATION.check(c)[3],before)
 def test_stale_epoch_after_completed_reinstall(self):
  with self.connect() as a,self.connect() as b:
   old=contract.MIGRATION.check(a)[2];contract.MIGRATION.uninstall(b);new=contract.MIGRATION.install(b)
   with self.assertRaisesRegex(ValueError,'epoch mismatch'):contract.MIGRATION.uninstall(a,expected_epoch=old)
   self.assertFalse(a.in_transaction);self.assertEqual(contract.MIGRATION.check(a),new);self.assertEqual(len(current.own_objects(a)),47)
 def test_correct_epoch_and_all_failure_boundaries_atomic(self):
  with self.connect() as c:
   epoch=contract.MIGRATION.check(c)[2];before=self.business(c)
   for i in range(1,47):
    with self.assertRaises(RuntimeError):contract.MIGRATION.uninstall(c,inject_after=i,expected_epoch=epoch)
    self.assertEqual(len(current.own_objects(c)),47);self.assertEqual(contract.MIGRATION.check(c)[2],epoch);self.assertEqual(before,self.business(c))
   self.assertEqual(contract.MIGRATION.uninstall(c,expected_epoch=epoch)[2],epoch);self.assertFalse(current.own_objects(c));self.assertEqual(before,self.business(c))
 def test_lock_timeout_changes_nothing(self):
  with self.connect() as a,self.connect(timeout=.02) as b:
   epoch=contract.MIGRATION.check(a)[2];a.execute('BEGIN IMMEDIATE')
   with self.assertRaises(sqlite3.OperationalError):contract.MIGRATION.uninstall(b,expected_epoch=epoch)
   self.assertFalse(b.in_transaction);a.rollback();self.assertEqual(contract.MIGRATION.check(b)[2],epoch)
 def test_two_concurrent_rollbacks_only_one_removes_schema(self):
  with self.connect() as c:epoch=contract.MIGRATION.check(c)[2];before=self.business(c)
  barrier=threading.Barrier(2);results=[]
  def worker():
   with closing(sqlite3.connect(self.path,timeout=2)) as c:
    barrier.wait()
    try:contract.MIGRATION.uninstall(c,expected_epoch=epoch);results.append('removed')
    except ValueError:results.append('refused')
  threads=[threading.Thread(target=worker) for _ in range(2)]
  for t in threads:t.start()
  for t in threads:t.join(5);self.assertFalse(t.is_alive())
  self.assertCountEqual(results,['removed','refused'])
  with self.connect() as c:self.assertFalse(current.own_objects(c));self.assertEqual(self.business(c),before)
 def test_caller_transaction_and_savepoint_refused(self):
  with self.connect() as c:
   old=contract.MIGRATION.check(c);c.execute('SAVEPOINT caller')
   with self.assertRaisesRegex(ValueError,'Caller transaction'):contract.MIGRATION.uninstall(c,expected_epoch=old[2])
   c.execute('ROLLBACK TO caller');c.execute('RELEASE caller');self.assertEqual(contract.MIGRATION.check(c),old)
 def test_crashed_uninstall_transaction_recovers(self):
  code="""import sqlite3,sys,os
c=sqlite3.connect(sys.argv[1]);c.execute('BEGIN IMMEDIATE')
names=c.execute("SELECT name FROM sqlite_master WHERE type='trigger' AND name GLOB 'edr_cache_v314_*'").fetchall()
for n in names[:5]:c.execute('DROP TRIGGER '+n[0])
os._exit(23)
"""
  result=subprocess.run([sys.executable,'-B','-c',code,str(self.path)],capture_output=True);self.assertEqual(result.returncode,23)
  with self.connect() as c:self.assertEqual(len(current.own_objects(c)),47);contract.MIGRATION.check(c)

if __name__=='__main__':unittest.main()
