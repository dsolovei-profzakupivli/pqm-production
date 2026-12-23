"""Actual shipped fencing/notice tests, selected afresh on current native source."""
from pathlib import Path
import os,unittest
from datetime import timedelta
import r2_runtime as R
def run(out):
 f=R.fixture(os.environ['PQM_R2_TEST_MODE']);import test_v331r2_current as t
 sr=t.S.scheduler_runtime;db=t.S.DB_PATH;when=sr.utc_now();key='nazk_registry';called=[]
 expired=sr.claim(db,key,trigger='manual',now=when-timedelta(seconds=181),owner_id='RC1-EXPIRED',manual_authorized=True,actor='v330.admin');assert expired=='RC1-EXPIRED'
 with t.S.db()as con:
  for owner in ('RC1-FOREIGN',expired):
   try:sr.require_current_lease(con,key,owner)
   except sr.LeaseLost:pass
   else:raise AssertionError('FOREIGN_OR_EXPIRED_LEASE_ACCEPTED')
 assert sr.finish(db,key,expired,require_current=True,on_success=lambda con:called.append(True))is False and not called
 current=sr.claim(db,key,trigger='manual',owner_id='RC1-CURRENT',manual_authorized=True,actor='v330.admin');assert current=='RC1-CURRENT'
 assert sr.finish(db,key,expired,require_current=True,on_success=lambda con:called.append(True))is False and not called
 with t.S.db()as con:sr.require_current_lease(con,key,current)
 assert sr.finish(db,key,current,status='error',error='RC1 isolated fencing control',require_current=True)
 selected=['test_failed_job_completion_cannot_commit_notice_ack','test_ack_failure_rolls_back_job_success_and_ack_together','test_outdated_or_repeated_ack_cannot_erase_new_generation']
 suite=unittest.TestSuite([t.Notice(n)for n in selected]);r=unittest.TestResult();suite.run(r)
 R.save(out/'RESULT.json',{'status':'PASS'if r.wasSuccessful()and r.testsRun==len(selected)and not r.skipped else'FAIL','outcomes':[{'id':n,'outcome':'PASS'if not any(x._testMethodName==n for x,_ in r.errors+r.failures)else'FAIL'}for n in selected],'testsRun':r.testsRun,'errors':[(str(x),msg)for x,msg in r.errors+r.failures],'mode':f.MODE,'currentExecution':True,'actualForeignExpiredSupersededFencing':True,'staleSuccessCallbackCalls':called})
 assert r.wasSuccessful()and r.testsRun==len(selected)and not r.skipped,'CURRENT_FENCING_ACTUAL_FAILURE'
