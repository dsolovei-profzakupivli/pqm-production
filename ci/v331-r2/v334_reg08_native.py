"""One actual frozen storage suite and the accepted two activation controls."""
from pathlib import Path
from collections import Counter
import json,os,sqlite3,sys,threading,unittest
import r2_runtime as R
from v334_reg08_common import H,load,sha,module
def child(kind,out):
 m=module('reg08_actual_storage',R.C/'validation/test_reg0814_store.py');cases=[]
 if kind in ('storage23','initialization15'):
  class Result(unittest.TextTestResult):
   def addSuccess(self,test):
    super().addSuccess(test);cases.append({'id':test.id().split('.',1)[1],'status':'PASS'})
  test_class=m.StoreContract if kind=='storage23'else module('reg08_initializer',R.C/'validation/test_reg0814_initialization.py').Initialization
  suite=unittest.defaultTestLoader.loadTestsFromTestCase(test_class)
  result=unittest.TextTestRunner(verbosity=2,resultclass=Result).run(suite)
  assert result.wasSuccessful() and result.testsRun==(23 if kind=='storage23'else 15) and not result.skipped,'REG08_ACTUAL_STORAGE_SUITE'
  expected=next(r for r in load(H/'reg0814/inventory.json')if r['group']==kind)
  assert Counter(x['id']for x in cases)==Counter(expected['referenceOrderedIDs'])
 else:
  c=m.StoreContract();c.setUp();c.initialize_fixture()
  try:
   payload={'match_text':'OWN CONCURRENT PREFIX','forms':{k:'OWN '+k for k in m.ds.CASES},'entity_types':['other'],'name_kinds':['full'],'active':False,'expected_revision':0}
   ids=[c.store.save_rule({**payload,'request_id':'own-draft-'+str(i)},actor='own-admin')['rule_id']for i in range(2)]
   rows=c.store.list_rules()['rules'];rules=[next(r for r in rows if r['rule_id']==rid)for rid in ids]
   barrier=threading.Barrier(2);outcomes=[]
   def worker(rule,i):
    store=m.ds.Store(lambda:sqlite3.connect(c.path,timeout=5),realm='synthetic');p=c.rule_payload(rule,active=True,request_id='own-simultaneous-'+str(i));barrier.wait(timeout=5)
    try:store.save_rule(p,actor='own-admin',rule_id=rule['rule_id']);outcomes.append('saved')
    except m.ds.Conflict:outcomes.append('conflict')
   threads=[threading.Thread(target=worker,args=(r,i))for i,r in enumerate(rules)]
   for t in threads:t.start()
   for t in threads:t.join(10)
   assert sorted(outcomes)==['conflict','saved'] and all(not t.is_alive()for t in threads)
   cases.append({'id':'simultaneous activation one winner one conflict','status':'PASS'})
   assert sum(r['active']for r in c.store.list_rules()['rules']if r['match_text']=='OWN CONCURRENT PREFIX')==1
   cases.append({'id':'only one overlapping rule active','status':'PASS'})
  finally:c.tearDown()
 R.save(out,{'status':'PASS','mode':'synthetic-shared','group':kind,'cases':cases,'pid':os.getpid(),'source':R.source(),'owner':R.load('/work/OWNER.json'),'executionSHA256':sha(H/'execution-manifest.json')})
def run(out):
 # Existing bounded private HOME/TMP and unchanged R.command exit/log capture.
 from v334_reg0814 import private
 rows=[]
 for kind in ('storage23','initialization15','simultaneous-activation'):
  folder=out/kind;env=private(folder)
  R.command([H/'v334_reg08_native.py','--child',kind,folder/'RESULT.json'],folder/'launch',180,env=env)
  result=load(folder/'RESULT.json');assert result['status']=='PASS' and len(result['cases'])==(23 if kind=='storage23'else 15 if kind=='initialization15'else 2)
  rows.append({'group':kind,'mode':'synthetic-shared','path':kind+'/RESULT.json','sha256':sha(folder/'RESULT.json'),'actualCount':len(result['cases'])})
 return rows
if __name__=='__main__':
 assert sys.argv[1]=='--child' and sys.platform.startswith('linux') and os.getuid()==os.getgid()==10001
 child(sys.argv[2],Path(sys.argv[3]))
