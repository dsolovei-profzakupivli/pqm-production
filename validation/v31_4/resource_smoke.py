"""Explicit reduced LOCAL smoke, never a Linux/cgroup resource GO."""
import argparse,json,os,subprocess,sys,time,urllib.request,shutil
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT))
from validation.v3132_evidence import smoke_context
from validation.v31_4.resource_verdict import verify_setup

def main():
 parser=argparse.ArgumentParser();parser.add_argument('--output',type=Path,required=True);args=parser.parse_args()
 args.output.mkdir(parents=True,exist_ok=True);results=[]
 if os.name!='nt':raise ValueError('Windows protocol smoke only; Linux uses the full resource workflow')
 for group in ['A','B','C_conflicts','C_actual']:
  folder=args.output/group;folder.mkdir(exist_ok=False)
  env={**os.environ,'PQM_RESOURCE_OUTPUT':str(folder),'PYTHONDONTWRITEBYTECODE':'1'}
  with (folder/'server.log').open('wb') as log:
   server=subprocess.Popen([sys.executable,'-u','-B','validation/v31_4/resource_server.py','--smoke','--group',group],cwd=ROOT,env=env,stdout=log,stderr=subprocess.STDOUT)
   try:
    deadline=time.monotonic()+90
    while not (folder/'smoke-process.json').exists():
     if server.poll() is not None or time.monotonic()>deadline:raise RuntimeError('smoke server identity missing')
     time.sleep(.05)
    actual=json.loads((folder/'smoke-process.json').read_text())
    context=smoke_context(actual['pid'],group);(folder/'resource-context.json').write_text(json.dumps(context))
    while not (folder/'server-ready.json').exists():
     if server.poll() is not None or time.monotonic()>deadline:raise RuntimeError('V31.4 fixture readiness failed: '+group)
     time.sleep(.05)
    # Ready file precedes listen() by a few instructions; actual HTTP readiness is required.
    while True:
     try:
      with urllib.request.urlopen('http://127.0.0.1:18081/__fixture/state',timeout=2) as r:assert r.status==200
      break
     except OSError:
      if time.monotonic()>deadline:raise
      time.sleep(.05)
    with (folder/'client.log').open('wb') as out:
     client=subprocess.run([sys.executable,'-B','validation/v3132_resource_client.py','--smoke','--group',group,'--output',str(folder)],cwd=ROOT,env=env,stdout=out,stderr=subprocess.STDOUT,timeout=240)
    if client.returncode:raise RuntimeError('Actual smoke workload failed: '+group)
    setup=verify_setup(folder,context);result=json.loads((folder/'client-result.json').read_text())
    assert result['success'] is True and result['completed_preview_cycles']==5 and result['smoke_only'] is True
    results.append({'group':group,'status':'LOCAL_SMOKE_PASS','new_preview_cycles':5,'setup':setup,'linux_resource_acceptance':False})
   finally:
    server.terminate();server.wait(timeout=15)
  # Only this run's synthetic DB/Grid data, after process exit; preserve all evidence.
  synthetic=folder/'synthetic-data'
  if synthetic.exists():
   assert synthetic.resolve().is_relative_to(args.output.resolve());shutil.rmtree(synthetic)
 (args.output/'smoke-results.json').write_text(json.dumps(results,indent=2));print(json.dumps(results))
 return 0
if __name__=='__main__':raise SystemExit(main())
