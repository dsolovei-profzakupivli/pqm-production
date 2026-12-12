"""Add structured actual unittest outcomes without changing execution/assertions."""
import unittest,json,time,os,traceback,hashlib
from pathlib import Path
def run(suite):
 records=[];started=time.monotonic()
 class Result(unittest.TextTestResult):
  def startTest(self,test):super().startTest(test);self.began=time.monotonic()
  def record(self,test,status,detail=''):records.append(dict(id=test.id(),status=status,seconds=time.monotonic()-self.began,detail=detail[:1500],detailSHA256=hashlib.sha256(detail.encode()).hexdigest()))
  def addSuccess(self,test):super().addSuccess(test);self.record(test,'PASS')
  def addFailure(self,test,err):super().addFailure(test,err);self.record(test,'FAIL',''.join(traceback.format_exception(*err)))
  def addError(self,test,err):super().addError(test,err);self.record(test,'ERROR',''.join(traceback.format_exception(*err)))
  def addSkip(self,test,reason):super().addSkip(test,reason);self.record(test,'SKIP',reason)
 result=unittest.TextTestRunner(verbosity=2,resultclass=Result).run(suite)
 output=os.environ.get('PQM_V329_RESULTS_FILE')
 if output:Path(output).write_text(json.dumps(dict(testsRun=result.testsRun,seconds=time.monotonic()-started,failures=len(result.failures),errors=len(result.errors),skipped=len(result.skipped),outcomes=records),indent=2),encoding='utf-8')
 return result
