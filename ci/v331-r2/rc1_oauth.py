"""Three affected historical OAuth outcomes on exact current source."""
import os,unittest
from pathlib import Path
import r2_runtime as R
def run(out):
 from validation.v330_gate_oauth_v3 import OAuthReader
 from validation.v330_gate_core import run as execute
 from rc1_historical import expected
 ids=list(expected()['path-guards']['affected'].elements());suite=unittest.defaultTestLoader.loadTestsFromNames(ids)
 result=execute(suite,ids,out/'oauth-results.json');assert result.wasSuccessful()and result.testsRun==3 and not result.skipped
 report=R.load(out/'oauth-results.json')
 R.save(out/'oauth-actual.json',{'outcomes':[{'id':r['id'],'outcome':r['status']}for r in report['outcomes']],'uid':os.getuid(),'gid':os.getgid(),'sourceReadonly':not os.access('/candidate',os.W_OK),'currentExecution':True})
 verify(out)
 return ids

def verify(out):
 from rc1_accounting import exact
 from rc1_historical import expected
 ids=list(expected()['path-guards']['affected'].elements());report=R.load(Path(out)/'oauth-results.json');actual=R.load(Path(out)/'oauth-actual.json')
 rows=[{'id':r['id'],'outcome':r['status']}for r in report['outcomes']];exact(rows,ids)
 assert type(report['testsRun'])is int and report['testsRun']==report['expectedCount']==3 and report['status']=='PASS'and report['complete']is True,'OAUTH_ACTUAL_EXECUTION_REQUIRED'
 assert actual['outcomes']==rows and actual['uid']==actual['gid']==10001 and actual['sourceReadonly']is True and actual['currentExecution']is True,'OAUTH_CURRENT_NATIVE_RECEIPT'
 return rows
