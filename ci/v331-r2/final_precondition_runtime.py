"""Original assertions in original transport; only group dispatch is addressed."""
from pathlib import Path
import argparse,os,sys,traceback,subprocess
import r2_runtime as R
from final_preconditions import load,sha,exact
from r2_job_context import transport_environment
def methods(out,proof):
 R.prepare_home();jobs=[]
 for group in proof['groups']:
  name=group['mode']+'-'+group['group'];target=out/'native'/name;target.mkdir(parents=True)
  env=transport_environment(target,'methods');env['PQM_R2_TEST_MODE']=group['mode']
  if group['group']=='current':
   from f03_identity import verify_group
   args=[R.HERE/'adapters/transport_child.py',R.HERE/'adapters/f03_observed.py',group['mode'],target/'results.json'];folder=out/'launch'/name;folder.mkdir(parents=True)
   timed=False
   with(folder/'stdout.log').open('xb')as stdout,(folder/'stderr.log').open('xb')as stderr:
    child=subprocess.Popen([sys.executable,'-B',*map(str,args)],cwd=R.C,stdout=stdout,stderr=stderr,env=env)
    try:code=child.wait(timeout=180)
    except subprocess.TimeoutExpired:
     timed=True;child.kill();code=child.wait(timeout=10)
   R.save(folder/'PROCESS.json',{'argv':list(map(str,args)),'pid':child.pid,'exitCode':code,'timedOut':timed,'source':R.CFG['frozenSource']})
   d=verify_group(target,group,R.load('/work/OWNER.json'));kind='f03-current-v2'
  else:
   R.command([R.HERE/'adapters/child.py',group['script'],*group['argvTail'],target/'results.json'],out/'launch'/name,180,env=env)
   d=load(target/'results.json');exact(d,group['requiredIDs'],0);kind='unittest'
  R.save(out/(name+'.json'),d)
  jobs.append({'name':'r2-'+name,'kind':kind,'expected':group['requiredIDs'],'relativeResult':name+'.json','status':'PASS','exitCode':0})
 # Full fresh Gate retains the existing ten accounting negative controls.
 home=R.prepare_home()
 R.command([R.HERE/'adapters/validate_contracts.py'],out/'launch/negative-controls',180)
 control=R.load(home/'evidence/CONTRACT-ACCOUNTING.json')
 assert len(control['actualResultControls'])==10 and all(x['rejected']for x in control['actualResultControls'])and control['mandatoryInstances']==222
 R.save(out/'negative-controls.json',control)
 return jobs
def main():
 p=argparse.ArgumentParser();p.add_argument('--phase',choices=['methods','akvatinta','interruption'],required=True);p.add_argument('--output',required=True);a=p.parse_args()
 assert os.name=='posix' and os.getuid()==os.getgid()==10001
 sys.path[:0]=[str(R.C),str(R.C/'validation'),str(R.HERE),str(R.HERE/'adapters')]
 out=Path(a.output);out.mkdir(parents=True,exist_ok=False);before=R.source();R.prepare_home();R.save(out/'SOURCE-PRE.json',before);jobs=[];code=1
 from validation.v330_gate_artifacts_v3 import persist
 try:
  proof=load(R.HERE/'final-historical-proof.json')
  if a.phase=='methods':jobs=methods(out,proof)
  else:
   if a.phase=='akvatinta':
    from v332_execution import addressed
    ids=addressed(out,a.phase)
   else:ids=R.interruption(out)
   R.save(out/'phase-outcomes.json',R.report(ids));jobs=[{'name':'r2-'+a.phase,'kind':'unittest','expected':ids,'relativeResult':'phase-outcomes.json','status':'PASS','exitCode':0}]
  after=R.source();assert after==before
  assert [(j['name'],j['expected'])for j in jobs]==[(j['name'],j['ids'])for j in proof['confirmationIDs'][a.phase]]
  for j in jobs:(out/(j['name']+'.log')).write_text('Actual stdout/stderr, results and cleanup retained in native/ and launch/.\n')
  R.save(out/'PLAN.json',{'strictLinux':True,'phase':a.phase,'preconditionProofSHA256':sha(R.HERE/'final-historical-proof.json'),'jobs':[{k:v for k,v in j.items()if k not in ('status','exitCode')}for j in jobs]})
  R.save(out/'SOURCE-POST.json',after);R.save(out/'BINDING.json',{'phase':a.phase,'source':before,'executionSHA256':sha(R.HERE/'execution-manifest.json'),'owner':load('/work/OWNER.json')})
  persist(out,{'status':'PASS','sourceUnchanged':True,'jobs':jobs});code=0
 except BaseException:
  R.save(out/'FAILURE.json',{'status':'FAIL','traceback':traceback.format_exc()});persist(out,{'status':'FAIL','sourceUnchanged':False,'jobs':jobs});traceback.print_exc()
 return R.hold(code) if os.getpid()==1 else code
if __name__=='__main__':raise SystemExit(main())
