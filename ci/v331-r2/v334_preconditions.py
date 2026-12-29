"""Bind already executed fresh mandatory phases; never execute them a second time."""
from pathlib import Path
import os
import r2_host as S
from final_preconditions import load,sha,require,verify
def bind(root):
 assert not (root/'evidence/FINAL-PRECONDITIONS.json').exists(),'FRESH_BIND_ONCE'
 from v333_background import read
 read(root,fetch=True)
 d=S.driver(root);proof=load(S.HERE/'final-historical-proof.json');receipts={}
 for phase in ('methods','akvatinta','interruption'):
  folder=root/'evidence/containers'/phase
  assert load(root/'evidence'/('PHASE-'+phase+'.json'))['status']=='PASS'
  assessment=verify(folder/'gate',S)
  receipts[phase]={'actualCount':sum(len(r['ids']) for r in proof['confirmationIDs'][phase]),'files':[{'path':p.relative_to(folder).as_posix(),'sha256':sha(p)} for p in sorted((folder/'gate').rglob('*')) if p.is_file()]}
  if phase=='methods':receipts[phase]['F1']=assessment
 S.save(root/'evidence/FINAL-PRECONDITIONS.json',{'status':'PASS','owner':S.current(root),'source':S.source(root/'source',posix=False),'executionSHA256':os.environ['R2_EXECUTION_SHA'],'proofSHA256':sha(S.HERE/'final-historical-proof.json'),'backgroundProofSHA256':sha(root/'evidence/BACKGROUND-POSITIVE.json'),'confirmations':receipts,'ordinaryGateAuthorized':True,'historical253RelabeledCurrent':False,'sameMandatoryExecutionsNotReplay':True})
 return require(root,S.current(root),os.environ['R2_EXECUTION_SHA'])
