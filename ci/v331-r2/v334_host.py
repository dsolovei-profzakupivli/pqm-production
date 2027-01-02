"""Versioned two-lane binding around the existing exact driver4 lifecycle."""
from pathlib import Path
import argparse,os,sys
import r2_host as S
import r2_runtime as R
from v334_reg08_common import load,sha
def install(lane,root):
 assert lane in ('release-current','reg0814'),'V334_CLOSED_LANE'
 assert os.environ['PQM_EXECUTION_LANE']==lane,'V334_ENV_LANE'
 S.ROOT=root;original_current=S.current
 S.current=lambda root:original_current(root)|{'lane':lane}
 phases=list(S.CFG['v334']['lanes'][lane]);S.CFG['mandatoryPhases']=phases;R.CFG['mandatoryPhases']=phases
 S.CFG['phaseDeadlines']['reg0814']=S.CFG['v334']['reg0814DeadlineSeconds']
 prior_profile=S.profile;S.profile=lambda phase:S.CFG['profiles']['browser']if phase=='reg0814'else prior_profile(phase)
 prior_required=S.required;S.required=lambda phase:[('r2-reg0814',[r['mode']+'.'+r['group'] for r in __import__('v334_semantic').expected_rows()])]if phase=='reg0814'else prior_required(phase)
 old_semantic=S.semantic
 def semantic(folder,phase=None):
  folder=Path(folder);phase=phase or load(folder/'PLAN.json')['phase']
  if phase!='reg0814':
   result=old_semantic(folder,phase)
   if phase=='methods':
    d=load(folder/'negative-controls.json');assert len(d['actualResultControls'])==10 and all(r['rejected']is True for r in d['actualResultControls'])and d['mandatoryInstances']==222,'V334_INHERITED_NEGATIVE_ACCOUNTING'
    process=load(folder/'launch/negative-controls/PROCESS.json');assert process['exitCode']==0 and process['argv']==['/execution/adapters/validate_contracts.py']and process['source']==S.CFG['frozenSource']
   if phase=='resource-flow':
    from v334_edr_performance import verify_benchmark
    result['EDRPerformance']=verify_benchmark(folder/'edr-performance',S.current(root),os.environ['R2_EXECUTION_SHA'],S.source(root/'source',posix=False))
   return result
  assert lane=='reg0814';plan=load(folder/'PLAN.json');assert [(r['name'],r['expected'])for r in plan['jobs']]==S.required(phase)
  S.D_ORIGINAL_VERIFY(folder)
  from v334_semantic import verify
  return verify(folder,S.current(root),os.environ['R2_EXECUTION_SHA'],S.source(root/'source',posix=False))
 S.semantic=semantic
 old_priors=S.verify_priors
 def priors(root,*,fresh=False,observations=None):
  if lane=='release-current':
   original=old_priors(root,fresh=fresh,observations=observations)
   return {'primary':{'status':'PASS_ORIGINAL_REFERENCE_ONLY_NO_CURRENT_CREDIT','originalComponentProof':original['primary'],'currentOutcomesImported':0,'allCurrentComponentsRequireFresh':True}}
  assert phases==['reg0814','postidentity']
  return {}
 S.verify_priors=priors
 old_import=S.import_prior
 def import_prior(root):
  if lane=='release-current':return old_import(root)
  S.owned(root);S.save(root/'evidence/PRIOR-EVIDENCE.json',{'status':'PASS','currentOwner':S.current(root),'historicalComponentsOnly':True,'priors':{},'originalMetadata':{},'currentOutcomesImported':0,'reason':'REG08 lane admits no historical outcomes'})
 S.import_prior=import_prior
 old_validate=S.validate
 def validate(root):
  owner=S.current(root);image=load(root/'evidence/host/IMAGE.json');platform=load(root/'evidence/PLATFORM-PREFLIGHT.json')
  assert image['owner']==platform['owner']==owner and image['runtime']==S.CFG['image'],'V334_CURRENT_IMAGE_PLATFORM_OWNER'
  assert (root/'OWNER.json').read_bytes()==(root/'evidence/original-run-root/OWNER.json').read_bytes(),'V334_ORIGINAL_OWNER_BYTES'
  if lane=='release-current':
   result=old_validate(root)
   from final_preconditions import require
   require(root,S.current(root),os.environ['R2_EXECUTION_SHA'])
   from v334_edr_performance import verify_benchmark
   result.update(coverage='V334_ALL_MANDATORY_CURRENT_GATE_NO_OLD_PASS_IMPORTED',lane=lane,currentSourceFiles=1519,EDRPerformance=verify_benchmark(root/'evidence/containers/resource-flow/gate/edr-performance',S.current(root),os.environ['R2_EXECUTION_SHA'],S.source(root/'source',posix=False)))
   return result
  S.verify_preflight_boundary(root);S.owned(root);driver=S.driver(root)
  for name in ['prepare','retention',*phases]:
   d=load(root/'evidence'/('PHASE-'+name+'.json'));assert d['status']=='PASS'and d['owner']==S.current(root)
  assert load(root/'evidence/PLATFORM-PREFLIGHT.json')['status']=='PASS'
  assert load(root/'evidence/host/IMAGE.json')['status']=='PASS' and load(root/'evidence/host/ALWAYS.json')['status']=='PASS'and load(root/'evidence/host/CLEANUP.json')['status']=='PASS'
  driver.validate_selfcheck(root/'evidence/containers',S.CFG['image']['image'])
  for name in ['selfcheck-'+s for s in ('success','fail','kill','oom')]+phases:
   f=root/'evidence/containers'/name;state=load(f/'EXTERNAL-RESULT.json');before=load(f/'container-inspect-always.json')[0];after=load(f/'container-inspect-always-after-logs.json')[0];logs=load(f/'container-always-retrieval.json')
   assert driver.assess(f,state,before,after,logs,prior=True)['status']=='PASS'
   if not name.startswith('selfcheck-'):
    assert load(root/'evidence'/('PHASE-'+name+'.json'))['external']==state
    assert load(f/'CGROUP-COMPLETION.json')['containerId']==state['containerId']
  from v334_semantic import verify
  proof=S.source(root/'source',posix=False);assert proof==load(root/'evidence/SOURCE-PRE.json')
  native=verify(root/'evidence/containers/reg0814/gate',S.current(root),os.environ['R2_EXECUTION_SHA'],proof)
  assert load(root/'evidence/containers/postidentity/gate/SOURCE-POST.json')==proof
  return {'status':'PASS','lane':lane,'owner':S.current(root),'source':proof,'currentPhases':phases,'REG0814':native,'releaseGO':False,'independentRemoteSemanticReadback':'STILL_REQUIRED'}
 S.validate=validate
def main():
 p=argparse.ArgumentParser();p.add_argument('phase');p.add_argument('--root',required=True);a=p.parse_args()
 assert sys.platform.startswith('linux') and os.geteuid()==0,'ACTUAL_LINUX_ROOT_REQUIRED'
 root=Path(a.root);assert root.is_absolute()and root==root.resolve()and '..'not in root.parts
 lane=os.environ['PQM_EXECUTION_LANE'];install(lane,root)
 if a.phase=='bind-preconditions':
  assert lane=='release-current';S.execution(os.environ['R2_EXECUTION_SHA']);S.owned(root)
  from v334_preconditions import bind
  bind(root)
 else:S.main()
if __name__=='__main__':main()
