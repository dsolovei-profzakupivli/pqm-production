"""Addressed children using existing private path/owner transport contracts."""
from pathlib import Path
import os,sys
import r2_runtime as R
import r2_job_context as J
def environment(base,phase,mode):
 owner,parent=J.root_owner();assert parent['phase']==phase and mode in('sandbox','production'),'RC1_CHILD_PARENT'
 assert (phase,parent['role'])in(('resource-flow','backend'),('resource-browser','browser'),('current-oauth','backend')),'RC1_CHILD_ROLE'
 base,job,tmp=J.paths(base,'worker');home=job/'home';home.mkdir(mode=0o700,exist_ok=False);tmp.chmod(0o700)
 for p in(base,job,tmp,home):
  assert p.stat().st_uid==p.stat().st_gid==10001 and p==p.resolve(strict=True)and not p.is_symlink(),'RC1_CHILD_PATH_OWNER'
  p.chmod(0o700)
 env=os.environ.copy();env.pop('PQM_V330_R2_UPGRADE_DATABASE',None)
 env.update(HOME=str(home),PQM_V330_JOB_HOME=str(job),PQM_V330_R2_OWNER_EVIDENCE=str(job/'owner-evidence'),TMPDIR=str(tmp),TMP=str(tmp),TEMP=str(tmp),PQM_R2_TEST_MODE=mode,ACCEPT_OUTPUT=str(base/'actual'))
 R.save(base/'LAUNCH-CONTEXT.json',{'owner':owner,'phase':phase,'mode':mode,'base':str(base),'jobHome':str(job),'home':str(home),'tmp':str(tmp),'syntheticOnly':True})
 return env
def n09(out):
 root=Path(out);index=[]
 for mode in('production','sandbox'):
  for script in('matrix.py','download_checks.py','generation_guards.py','filesystem_checks.py'):
   if mode=='production'and script=='filesystem_checks.py':continue # mode-neutral11 once, same accepted scope
   target=root/'n09'/(mode+'-'+Path(script).stem);env=environment(target,'resource-flow',mode);Path(env['ACCEPT_OUTPUT']).mkdir()
   R.command([R.HERE/'rc1_control_child.py',script],target/'launch',600,env=env)
   from rc1_accounting import exact
   result=R.load(Path(env['ACCEPT_OUTPUT'])/'RESULT.json');exact(result['outcomes'],R.load(R.HERE/'rc1-control-inventory.json')['n09'][script])
   assert R.load(Path(env['ACCEPT_OUTPUT'])/'CLEANUP.json')['primaryEvidencePreserved']is True if script!='download_checks.py'else R.load(Path(env['ACCEPT_OUTPUT'])/'CLEANUP.json')['fixtureRemoved']is True
   index.append({'mode':mode,'script':script,'path':str((Path(env['ACCEPT_OUTPUT'])/'RESULT.json').relative_to(root)),'sha256':R.sha(Path(env['ACCEPT_OUTPUT'])/'RESULT.json'),'actualCases':len(result['outcomes'])})
 R.save(root/'n09-index.json',{'binding':J.root_owner()[0],'index':index,'currentExecutions':True,'reusedPriorPASS':False});return index
