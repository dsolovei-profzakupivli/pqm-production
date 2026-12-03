import unittest,sqlite3,threading,time,json,subprocess,sys,os,weakref
from pathlib import Path
from dataclasses import replace
from unittest.mock import patch
from validation.v31_4.fixtures import f,reset,contract,registry,classification
import supplier_classification as types

class Boundaries(unittest.TestCase):
 def setUp(self):self.c=reset();self.addCleanup(self.c.close)
 def bundle(self):return f.server._edr_monitoring_bundle()
 def test_readonly_connection_and_no_implicit_install(self):
  contract.MIGRATION.uninstall(self.c)
  with self.assertRaises(contract.Unavailable):self.bundle()
  self.assertFalse(self.c.execute("SELECT 1 FROM sqlite_master WHERE name=?",(contract.TABLE,)).fetchone())
  contract.MIGRATION.install(self.c)
  with contract.snapshot(f.server.DB_PATH) as (c,s):
   self.assertEqual(c.execute('PRAGMA query_only').fetchone()[0],1)
   self.assertEqual(c.execute('PRAGMA read_uncommitted').fetchone()[0],0)
   with self.assertRaises(sqlite3.OperationalError):c.execute('DELETE FROM auth_users')
 def test_expired_deadline_and_progress_interrupt(self):
  with self.assertRaises(contract.Unavailable):
   with contract.snapshot(f.server.DB_PATH,deadline=time.monotonic()-.1):pass
  with self.assertRaises(contract.Unavailable):
   with contract.snapshot(f.server.DB_PATH,deadline=time.monotonic()+.01) as (c,s):
    c.execute('WITH RECURSIVE n(x) AS (VALUES(0) UNION ALL SELECT x+1 FROM n WHERE x<100000000) SELECT SUM(x) FROM n').fetchone()
 def test_twoprocess_committed_freshness(self):
  root=Path(__file__).resolve().parents[2]
  code="import edr_registry_cache as r,edr_sync_v2 as sync,sys,json; p=sys.argv[1];\nfor line in sys.stdin:\n b=r.get(p,sync.register_verification_sql_functions); print(json.dumps([b.key[4],[x['supplier_name'] for x in b.rows]]),flush=True)"
  children=[subprocess.Popen([sys.executable,'-B','-u','-c',code,str(f.server.DB_PATH)],cwd=root,stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True) for _ in range(2)]
  def read(child):child.stdin.write('read\n');child.stdin.flush();return json.loads(child.stdout.readline())
  try:
   first=[read(child) for child in children]
   self.c.execute("UPDATE supplier_edr_profiles SET full_name='PROCESS-NEW'");self.c.commit()
   second=[read(child) for child in children]
   for before,after in zip(first,second):self.assertNotEqual(before,after);self.assertEqual(after[1],['PROCESS-NEW','PROCESS-NEW'])
  finally:
   for child in children:child.stdin.close();child.wait(5);child.stdout.close()
 def test_maintenance_replacement_new_epoch_no_aba(self):
  import tempfile
  old=self.bundle();path=Path(f.server.DB_PATH)
  newpath=path.with_name('replacement.sqlite3');other=sqlite3.connect(newpath)
  self.c.backup(other);other.execute("UPDATE supplier_edr_profiles SET full_name='REPLACED'");other.execute('UPDATE '+contract.TABLE+" SET epoch='replacement-epoch'");other.commit();other.close()
  self.c.execute('PRAGMA wal_checkpoint(TRUNCATE)');self.c.close()
  # Maintenance replacement only: all connections are closed, no hot restore.
  for suffix in ('-wal','-shm'):
   extra=Path(str(path)+suffix)
   if extra.exists():extra.unlink()
  os.replace(newpath,path)
  fresh=self.bundle();self.assertIsNot(old,fresh);self.assertTrue(all(x['supplier_name']=='REPLACED' for x in fresh.rows))
 def test_calendar_and_config_invalidate_no_wal_dependency(self):
  first=self.bundle();native=contract.read_state
  def changed(c,i):
   state=native(c,i);return replace(state,calendar=('2026-12-04','2026-12-04'))
  with patch.object(contract,'read_state',side_effect=changed):
   second=self.bundle();self.assertIsNot(first,second);self.assertIs(second,self.bundle())
  with patch.dict(os.environ,{'PQM_ENV':'another-synthetic-env'}):self.assertIsNot(second,self.bundle())
 def test_short_sql_busy_deadline(self):
  # Exclusive rollback-journal lock; the read budget must be respected.
  self.c.execute('PRAGMA wal_checkpoint(TRUNCATE)');self.c.execute('PRAGMA journal_mode=DELETE');self.c.execute('BEGIN EXCLUSIVE')
  started=time.monotonic()
  try:
   with self.assertRaises(contract.Unavailable):registry.CACHE.get(f.server.DB_PATH,None,registry.load,budget=.05)
  finally:self.c.rollback();self.c.execute('PRAGMA journal_mode=WAL')
  self.assertLess(time.monotonic()-started,1)
 def test_bounded_generations_release_no_manual_gc(self):
  previous=None
  for i in range(8):
   bundle=self.bundle()
   if previous is not None:self.assertIsNone(previous())
   previous=weakref.ref(bundle)
   self.c.execute('UPDATE supplier_edr_profiles SET full_name=?',(str(i),));self.c.commit();del bundle
   self.bundle()
   self.assertIsNone(previous())
  self.assertLessEqual(len(classification._ready),2)
 def test_15603_registry_pages_hits_and_no_rebuild(self):
  # Qualification-backed suppliers, actual source queries and joins.
  for i in range(15601):
   code=str(30000000+i);sid='big-'+code
   self.c.execute("INSERT INTO submissions(id,framework_id,supplier_code,supplier_name,date_published,qualification_id,raw_json,synced_at) VALUES(?,'f-11111111',?,'SYNTHETIC','2026-10-22',?,'{}','fixture')",(sid,code,'q-'+sid))
   self.c.execute("INSERT INTO qualifications(id,framework_id,submission_id,status,decision_date,raw_json,synced_at) VALUES(?,'f-11111111',?,'active','2026-10-23','{}','fixture')",('q-'+sid,sid))
  self.c.commit();before=registry.CACHE.metrics['builds'];samples=[]
  for page in range(1,6):
   started=time.perf_counter();result=f.server.list_edr_monitoring({'page':[str(page)],'sort':['supplier_code']});samples.append((time.perf_counter()-started)*1000)
   self.assertEqual(result['total'],15603);self.assertEqual(len(result['items']),100)
  self.assertEqual(registry.CACHE.metrics['builds']-before,1)
  print('WINDOWS_15603_PAGE_MS',json.dumps(samples),flush=True)
  # A second, larger population checks generation replacement and pagination.
  for i in range(15601,20001):
   code=str(30000000+i);sid='big-'+code
   self.c.execute("INSERT INTO submissions(id,framework_id,supplier_code,supplier_name,date_published,qualification_id,raw_json,synced_at) VALUES(?,'f-11111111',?,'SYNTHETIC','2026-10-22',?,'{}','fixture')",(sid,code,'q-'+sid))
   self.c.execute("INSERT INTO qualifications(id,framework_id,submission_id,status,decision_date,raw_json,synced_at) VALUES(?,'f-11111111',?,'active','2026-10-23','{}','fixture')",('q-'+sid,sid))
  self.c.commit();result=f.server.list_edr_monitoring({'page':['201'],'sort':['supplier_code']})
  self.assertEqual(result['total'],20003);self.assertEqual(len(result['items']),3);self.assertEqual(registry.CACHE.metrics['builds']-before,2)


if __name__=='__main__':unittest.main()
