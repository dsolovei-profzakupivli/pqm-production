"""Current affected495, with the same three actual OAuth tests credited once."""
from pathlib import Path
import json,hashlib
import r2_runtime as R
def current_receipts(evidence,source,owner,execution):
 from rc1_historical import expected,current_identity
 from rc1_accounting import exact
 from v332_execution import verify_native
 current_identity(source);root=Path(evidence);actual=[]
 for component,phase in (('path-guards','path-guards'),('browser','browser'),('browser-extra','browser-extra'),('browser-parent','browser-parent')):
  wanted=expected()[component]['affected'];folder=root/'containers'/phase/'gate';binding=R.load(folder/'BINDING.json')
  assert binding['owner']==owner and binding['executionSHA256']==execution and binding['source']==R.load(root/'SOURCE-PRE.json'),'CURRENT_HISTORICAL_BINDING'
  verify_native(folder,phase,source)
  if component=='path-guards':
   native=folder/'native/path-guards-sandbox';result=R.load(native/'results.json');rows=[{'id':r['id'],'outcome':r['status']}for r in result['outcomes']if r['id']in wanted]
   exact(rows,list(wanted.elements()));assert len(rows)==3 and result['status']=='PASS'and result['complete']is True
   raw=R.load(folder/'launch/path-guards-sandbox/PROCESS.json');guard=R.load(native/'GUARDS.json')
   assert type(raw['exitCode'])is int and raw['exitCode']==0 and guard['actualLinux']is True and guard['uid']==10001 and guard['sourceReadonly']is True
   receipt=native/'results.json';shared=True
  else:
   receipt=folder/'phase-outcomes.json';result=R.load(receipt);rows=[{'id':r['id'],'outcome':r['status']}for r in result['outcomes']]
   exact(rows,list(wanted.elements()));assert result['testsRun']==len(rows)and result['status']=='PASS';shared=False
  assert R.load(root/('PHASE-'+phase+'.json'))['status']=='PASS'
  actual.append({'component':component,'phase':phase,'actualCases':len(rows),'receipt':receipt.relative_to(root).as_posix(),'receiptSHA256':R.sha(receipt),'sameActualOAuthExecutionShared':shared})
 assert sum(r['actualCases']for r in actual)==495,'CURRENT_HISTORICAL_495'
 return {'status':'PASS_CURRENT_AFFECTED_495','components':actual,'historical253RelabeledCurrent':False,'standaloneDuplicateOAuthExecutions':0}
