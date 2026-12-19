"""Exact execution accounting. Empty, missing, duplicate and unexecuted cases fail."""
import collections,hashlib,json,time,traceback,unittest
from pathlib import Path

def flatten(suite):
    if isinstance(suite,unittest.TestSuite):
        for item in suite:yield from flatten(item)
    else:yield suite

def inventory(suite,expected):
    ids=[case.id() for case in flatten(suite)]
    if not expected or not ids:raise AssertionError('ZERO_TESTS: nonempty required inventory')
    if collections.Counter(ids)!=collections.Counter(expected):
        raise AssertionError('CASE_INVENTORY_MISMATCH: missing='+str(list((collections.Counter(expected)-collections.Counter(ids)).elements())[:10])+' extra='+str(list((collections.Counter(ids)-collections.Counter(expected)).elements())[:10]))
    return ids

def run(suite,expected,output,*,verbosity=2):
    ids=inventory(suite,expected);records=[];started=time.monotonic()
    class Result(unittest.TextTestResult):
        def startTest(self,test):super().startTest(test);self.began=time.monotonic()
        def record(self,test,status,detail=''):
            records.append({'id':test.id(),'status':status,'seconds':time.monotonic()-self.began,'detail':detail[-4000:],'detailSHA256':hashlib.sha256(detail.encode()).hexdigest()})
        def addSuccess(self,test):super().addSuccess(test);self.record(test,'PASS')
        def addFailure(self,test,err):super().addFailure(test,err);self.record(test,'FAIL',''.join(traceback.format_exception(*err)))
        def addError(self,test,err):super().addError(test,err);self.record(test,'ERROR',''.join(traceback.format_exception(*err)))
        def addSkip(self,test,reason):super().addSkip(test,reason);self.record(test,'SKIP',reason)
        def addExpectedFailure(self,test,err):super().addExpectedFailure(test,err);self.record(test,'EXPECTED_FAILURE',''.join(traceback.format_exception(*err)))
        def addUnexpectedSuccess(self,test):super().addUnexpectedSuccess(test);self.record(test,'UNEXPECTED_SUCCESS')
    result=unittest.TextTestRunner(verbosity=verbosity,resultclass=Result).run(suite)
    executed=collections.Counter(row['id'] for row in records)
    complete=result.testsRun==len(expected) and executed==collections.Counter(expected)
    report={'schema':1,'status':'PASS' if result.wasSuccessful() and complete else 'FAIL','testsRun':result.testsRun,'expectedCount':len(expected),'expectedIds':expected,'collectedIds':ids,'seconds':time.monotonic()-started,'complete':complete,'outcomes':records}
    Path(output).write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8',newline='\n')
    if not complete:raise AssertionError('EXECUTION_LOSS: actual outcomes do not cover required IDs')
    return result
