"""Additional blocking evidence, outside unchanged RC1/253+495 accounting."""
from pathlib import Path
from collections import Counter
import ast,hashlib,json,os,sys,time
H=Path(__file__).resolve().parent
def load(p):return json.loads(Path(p).read_bytes())
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def exact(d,ids,code):
 assert type(code)is int and code==0,'PRECONDITION_EXIT'
 from validation.v330_gate_accounting_v3 import actual
 return actual(d,ids,code)
def require(root,owner,execution):
 root=Path(root);p=load(H/'final-historical-proof.json');r=load(root/'evidence/FINAL-PRECONDITIONS.json')
 assert r['owner']==owner and r['executionSHA256']==execution and r['proofSHA256']==sha(H/'final-historical-proof.json'),'PRECONDITION_BINDING'
 assert r['status']=='PASS' and r['ordinaryGateAuthorized']is True and r['historical253RelabeledCurrent']is False
 assert len(r['confirmations'])==3
 background=load(root/'evidence/BACKGROUND-POSITIVE.json')
 assert sha(root/'evidence/BACKGROUND-POSITIVE.json')==r['backgroundProofSHA256']
 assert background['final']['owner']==owner and background['final']['exitCode']==0 and type(background['final']['exitCode'])is int
 b=background['binding'];assert b['terminalStatus']=='complete' and b['newCompletedResult']is True and b['requestedJobID']==b['storedJobID'] and b['actor']=='PQM manual document check'
 for helper in p['newHelperProofs']:
  f=root/'source'/helper['path'];assert sha(f)==helper['fileSHA256']
  n=next(n for n in ast.parse(f.read_bytes()).body if isinstance(n,ast.FunctionDef)and n.name==helper['symbol'].split('.')[-1])
  assert hashlib.sha256(ast.dump(n,include_attributes=False).encode()).hexdigest()==helper['ASTSHA256']
 for phase in ('methods','akvatinta','interruption'):
  folder=root/'evidence/containers'/phase
  assert r['confirmations'][phase]['actualCount']==p['actualCounts'][phase]
  state=load(folder/'EXTERNAL-RESULT.json');assert state['status']=='PASS' and state['executionStatus']=='PASS' and state['collectionStatus']=='PASS','CURRENT_EXTERNAL_PRECONDITION'
  assert type(state['containerExitCode'])is int and state['containerExitCode']==0 and state['OOMKilled']is False,'CURRENT_EXTERNAL_EXIT'
  binding=load(folder/'gate/BINDING.json');assert binding['owner']==owner and binding['executionSHA256']==execution and binding['source']==r['source']
  for entry in r['confirmations'][phase]['files']:
   f=folder/entry['path'];assert f.is_file()and sha(f)==entry['sha256'],'CURRENT_PRECONDITION_BYTES'
 assert p['trees']==owner['source']
 return r
def verify(folder,S):
 """Used by unchanged driver4 primary AND fresh always collection."""
 folder=Path(folder);folder=folder.parent if folder.name=='gate' else folder
 phase=folder.name;p=load(H/'final-historical-proof.json');want=p['confirmationIDs'][phase]
 gate=folder/'gate';b=load(gate/'BINDING.json');owner=S.current(S.ROOT)
 assert b['owner']==owner and b['executionSHA256']==os.environ['R2_EXECUTION_SHA'] and b['source']==S.CFG['frozenSource']|{'files':1496,'identitySHA256':S.CFG['sourceIdentitySHA256']}
 assert load(gate/'SOURCE-PRE.json')==load(gate/'SOURCE-POST.json')==b['source']
 plan=load(gate/'PLAN.json');assert plan['phase']==phase and plan['preconditionProofSHA256']==sha(H/'final-historical-proof.json')
 assert [(r['name'],r['expected'])for r in plan['jobs']]==[(r['name'],r['ids'])for r in want]
 result=S.D_ORIGINAL_VERIFY(gate)
 for r in plan['jobs']:exact(load(gate/r['relativeResult']),r['expected'],0)
 if phase=='methods':
  for group in p['groups']:
   target=gate/'native'/(group['mode']+'-'+group['group']);own=load(target/'OWNER.json');clean=load(target/'CLEANUP.json')
   assert own['synthetic']is True and own['runtimeRemoved']is True and own['source']=='/candidate'
   assert clean['status']=='PASS' and clean['runtimeRemoved']is True and not clean['primaryFailure']
 elif phase=='akvatinta':
  from v332_execution import verify_native
  verify_native(gate,phase,S.ROOT/'source')
 else:
  for mode in ('production','sandbox'):
   for kind in ('refresh','reconciliation','reader'):
    d=gate/(mode+'-'+kind);ready=load(d/'READY.json');killed=load(d/'KILLED.json');back=load(d/'READBACK.json')
    assert type(killed['exitCode'])is int and killed['exitCode']==-9 and killed['readySHA256']==sha(d/'READY.json')
    assert ready['ownerContext']['owner']==owner and back['ownerContext']['owner']==owner
    assert back['freshPID']!=ready['pid'] and back['killedPID']==ready['pid'] and back['status']=='PASS'
    assert all(back[k]is True for k in ('previousLastSuccessPreserved','noticeRevisionsPreserved','readerNoReplay','foreignOwnerRejected','committedBusinessPreserved'))
 return result
def run(root):
 import r2_host as S
 assert sys.platform.startswith('linux')and os.geteuid()==0,'ACTUAL_LINUX_ROOT_HOST_REQUIRED'
 S.execution(os.environ['R2_EXECUTION_SHA'])
 root=Path(root);S.owned(root);assert load(root/'evidence/host/IMAGE.json')['status']=='PASS'
 assert load(root/'evidence/PHASE-retention.json')['status']=='PASS'
 native=Path(os.environ['NATIVE_RUN_ROOT']).resolve(strict=True)
 assert native.parent==Path(os.environ['RUNNER_TEMP']).resolve() and native.name=='pqm-v332-r5-native-'+os.environ['GITHUB_RUN_ID']+'-'+os.environ['GITHUB_RUN_ATTEMPT']
 final=load(native/'final-upload/FINAL.json');binding=load(native/'evidence/container/gate/diagnostic/BINDING.json')
 assert final['owner']==S.current(root) and type(final['exitCode'])is int and final['exitCode']==0 and final['executionStatus']=='complete' and not final['errors']
 assert binding['newCompletedResult']is True and binding['terminalStatus']=='complete' and binding['storedJobID']==binding['requestedJobID'] and binding['actor']=='PQM manual document check'
 S.save(root/'evidence/BACKGROUND-POSITIVE.json',{'final':final,'binding':binding,'source':native.as_posix(),'originalNativeFinalSHA256':sha(native/'final-upload/FINAL.json'),'separateArtifactRetained':True})
 d=S.driver(root);oldcreate=S.create_adapter
 def create(args,phase,folder):
  command=oldcreate(args,phase,folder)
  if phase in ('methods','akvatinta','interruption'):
   i=command.index('/execution/r2_runtime.py');command[i]='/execution/final_precondition_runtime.py'
  return command
 S.create_adapter=create;d.verify=lambda folder:verify(folder,S)
 proof=load(H/'final-historical-proof.json');receipts={};started=time.monotonic()
 for phase in ('methods','akvatinta','interruption'):
  p=S.profile(phase);folder=root/'evidence/containers'/phase
  result=d.run_container(S.CFG['image']['image'],folder,root/'closure',p['memory'],p['cpus'])
  assert result['status']=='PASS','ACTUAL_PRECONDITION_FAIL'
  verify(folder,S)
  receipts[phase]={'actualCount':sum(len(r['ids'])for r in proof['confirmationIDs'][phase]),'files':[{'path':q.relative_to(folder).as_posix(),'sha256':sha(q)}for q in sorted((folder/'gate').rglob('*'))if q.is_file()]}
 S.save(root/'evidence/FINAL-PRECONDITIONS.json',{'status':'PASS','owner':S.current(root),'source':S.source(root/'source',posix=False),'executionSHA256':os.environ['R2_EXECUTION_SHA'],'proofSHA256':sha(H/'final-historical-proof.json'),'backgroundProofSHA256':sha(root/'evidence/BACKGROUND-POSITIVE.json'),'confirmations':receipts,'elapsedSeconds':time.monotonic()-started,'ordinaryGateAuthorized':True,'historical253RelabeledCurrent':False})
 require(root,S.current(root),os.environ['R2_EXECUTION_SHA'])
if __name__=='__main__':
 try:run(sys.argv[1])
 except BaseException:
  import traceback
  primary=traceback.format_exc()
  try:
   import r2_host as S
   root=Path(sys.argv[1]);S.owned(root);S.save(root/'evidence/FINAL-PRECONDITIONS-FAILURE.json',{'status':'FAIL','owner':S.current(root),'traceback':primary,'primaryFailurePreserved':True,'ordinaryGateAuthorized':False})
  except BaseException:traceback.print_exc()
  raise
