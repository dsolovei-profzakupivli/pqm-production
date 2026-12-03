import pathlib,sys,json,tempfile,sqlite3,threading
import os
R=pathlib.Path(__file__).resolve().parents[2];sys.path.insert(0,str(R));O=pathlib.Path(os.environ['PQM_V314_OUTPUT']);O.mkdir(parents=True,exist_ok=True)
from validation.v31_4.e12_catalogue import load
S=load(O)
out=[]
for rollback in (False,True):
 with tempfile.TemporaryDirectory(prefix='witness-concurrent-',dir=O) as folder:
  path=pathlib.Path(folder)/'synthetic.sqlite3';w=S.setup_functions(sqlite3.connect(path));S.BASE.backup(w);S.MIG.install(w);before=S.revision(w)
  w.execute('BEGIN IMMEDIATE');w.execute("UPDATE OR IGNORE auth_users SET active=1 WHERE username='inactive-map'")
  assert S.revision(w)==before
  started=threading.Event();finished=threading.Event();errors=[]
  def second():
   c=S.setup_functions(sqlite3.connect(path,timeout=5))
   try:
    started.set();c.execute("UPDATE auth_users SET active=2 WHERE username='inactive-map'");c.commit()
   except BaseException as e:errors.append(repr(e))
   finally:c.close();finished.set()
  t=threading.Thread(target=second);t.start();assert started.wait(3);assert not finished.wait(.1)
  w.rollback() if rollback else w.commit();assert finished.wait(5);t.join();assert not errors
  assert S.revision(w)==before;state=S.MIG.check(w);p=json.loads(state[7]);assert len(p)<=10 and all(v[1]==0 for v in p.values())
  out.append({'first_writer_rollback':rollback,'second_writer_waited_for_lock':True,'no_stale_witness_revision':True,'pending_bytes':len(state[7].encode()),'errors':errors});w.close()
S.BASE.close();(O/'witness-concurrency.json').write_text(json.dumps(out,indent=2),encoding='utf-8');print('Two writer concurrency/rollback cases PASS')
