"""Explicit 36+8 CI unit gate. Historical input is hashed and read as text only."""
from pathlib import Path
from collections import Counter
import argparse,hashlib,json,os,sys,time,traceback,unittest

HERE=Path(__file__).resolve().parent
PREVIOUS_SHA256='d46b8da1a2e89c1579cbfcfddaa5eff0958edd6e98f7cf3b4320eb36a1c83d16'
TEST_SHA256={
 'test_cohort_contract':'f4a9cbf90ae675d09e21e9c709d6fe19c8168c0250c32bcd0ce7c4f22143c2b5',
 'test_profile_c_unicode':'e2a046efd97d01f1554aeba9b27dff797cbf64e8d1d487cc361fdd89c5631bee',
}
EXPECTED={'test_cohort_contract':36,'test_profile_c_unicode':8}

def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()

def main():
 parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--out',type=Path,required=True);args=parser.parse_args();args.out.mkdir(parents=True,exist_ok=True)
 started=time.monotonic();report=dict(status='BLOCKED',testsRun=0,expectedByModule=EXPECTED,outcomes=[],previousFixture=None)
 def save():
  report['seconds']=time.monotonic()-started
  (args.out/'pinned-unit-results.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
 try:
  previous=HERE/'inputs/previous-profile-c-v1.txt'
  actual=sha(previous)
  if actual!=PREVIOUS_SHA256:raise RuntimeError('Pinned previous fixture SHA256 mismatch')
  report['previousFixture']=dict(path=str(previous),sha256=actual,bytes=previous.stat().st_size,usage='READ_ONLY_AST_TEXT_NOT_EXECUTED')
  for name,expected in TEST_SHA256.items():
   if sha(HERE/(name+'.py'))!=expected:raise RuntimeError('Accepted test SHA256 mismatch: '+name)
  # Override caller/default paths before importing the unchanged modules.
  os.environ['PQM_C2_PREVIOUS_FIXTURE']=str(previous)
  os.environ['PQM_C2_CANONICAL_SOURCE']=str(HERE.parents[1])
  sys.path.insert(0,str(HERE))
  suite=unittest.TestSuite(unittest.defaultTestLoader.loadTestsFromName(name)for name in EXPECTED)
  for name in EXPECTED:
   if Path(sys.modules[name].__file__).resolve()!=HERE/(name+'.py'):raise RuntimeError('Unexpected test module origin')
  if sys.modules['test_profile_c_unicode'].OLD.resolve()!=previous:raise RuntimeError('Previous input path was not applied')
  def flatten(node):
   if isinstance(node,unittest.TestSuite):
    for item in node:yield from flatten(item)
   else:yield node
  cases=list(flatten(suite));actual_counts=dict(Counter(c.__class__.__module__ for c in cases))
  if actual_counts!=EXPECTED or len({c.id()for c in cases})!=44:raise RuntimeError('Expected exactly 36+8 distinct tests')
  report.update(status='RUNNING',loadedByModule=actual_counts,testFiles={name:dict(path=str(HERE/(name+'.py')),sha256=sha(HERE/(name+'.py')))for name in EXPECTED},canonicalSource=os.environ['PQM_C2_CANONICAL_SOURCE'])
  class Result(unittest.TextTestResult):
   def startTest(self,test):
    super().startTest(test);self.began=time.monotonic();self.row=dict(id=test.id(),status='RUNNING');report['outcomes'].append(self.row)
   def stopTest(self,test):self.row['seconds']=time.monotonic()-self.began;super().stopTest(test)
   def record(self,status,detail=''):self.row.update(status=status,detail=detail)
   def addSuccess(self,test):super().addSuccess(test);self.record('PASS')
   def addFailure(self,test,err):super().addFailure(test,err);self.record('FAIL',''.join(traceback.format_exception(*err)))
   def addError(self,test,err):super().addError(test,err);self.record('ERROR',''.join(traceback.format_exception(*err)))
   def addSkip(self,test,reason):super().addSkip(test,reason);self.record('SKIP',reason)
   def addSubTest(self,test,subtest,err):
    super().addSubTest(test,subtest,err)
    if err:self.record('FAIL'if issubclass(err[0],test.failureException)else'ERROR',''.join(traceback.format_exception(*err)))
   def addExpectedFailure(self,test,err):super().addExpectedFailure(test,err);self.record('EXPECTED_FAILURE',''.join(traceback.format_exception(*err)))
   def addUnexpectedSuccess(self,test):super().addUnexpectedSuccess(test);self.record('UNEXPECTED_SUCCESS')
  result=unittest.TextTestRunner(verbosity=2,resultclass=Result).run(suite)
  # The read-only container also protects these bytes; recheck them for local runs.
  if sha(previous)!=PREVIOUS_SHA256 or any(sha(HERE/(name+'.py'))!=h for name,h in TEST_SHA256.items()):raise RuntimeError('Pinned input/test bytes changed during execution')
  passed=result.wasSuccessful()and result.testsRun==44 and not result.skipped and all(x['status']=='PASS'for x in report['outcomes'])and len(report['outcomes'])==44
  report.update(status='PASS'if passed else'FAIL',testsRun=result.testsRun,failures=len(result.failures),errors=len(result.errors),skipped=len(result.skipped),counts=dict(Counter(x['status']for x in report['outcomes'])))
  save();print(json.dumps(dict(status=report['status'],tests=result.testsRun,byModule=actual_counts,skipped=len(result.skipped))),flush=True);return 0 if passed else 1
 except Exception as exc:
  report.update(status='BLOCKED',reason=str(exc));save();print('PINNED UNIT GATE BLOCKED: '+str(exc),file=sys.stderr,flush=True);return 2

if __name__=='__main__':raise SystemExit(main())
