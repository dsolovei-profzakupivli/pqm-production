"""Addressed Production port Gate. Synthetic owned storage; no converter/remote I/O."""
from pathlib import Path
import argparse,json,os,shutil,subprocess,sys,tempfile
def main():
 p=argparse.ArgumentParser();p.add_argument('--root',type=Path,default=Path(__file__).resolve().parents[1]);p.add_argument('--evidence',type=Path);a=p.parse_args();root=a.root.resolve(strict=True)
 env={k:os.environ[k]for k in ('PATH','SystemRoot','WINDIR','TEMP','TMP','PYTHONHOME')if k in os.environ};env.update(PYTHONDONTWRITEBYTECODE='1',PYTHONUTF8='1',PYTHONIOENCODING='utf-8')
 with tempfile.TemporaryDirectory(prefix='pqm-production-v329-gate-')as tmp:
  out=a.evidence or Path(tmp)/'evidence';out.mkdir(parents=True,exist_ok=True)
  cmds=[[sys.executable,'-B',str(root/'validation/production_v329/targeted_checks.py'),'--root',str(root),'--out',str(out/'http')],[shutil.which('node')or'node',str(root/'validation/production_v329_declension_vm.cjs')]]
  for cmd in cmds:
   r=subprocess.run(cmd,cwd=root,env=env,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=180)
   log=r.stdout.decode('utf-8',errors='replace');print(log,flush=True)
   if r.returncode:
    failure=out/'http/failure.txt'
    if failure.exists():print(failure.read_text(encoding='utf-8'),flush=True)
    raise SystemExit(r.returncode)
  result=json.loads((out/'http/summary.json').read_bytes())
  if result['FAIL']or result['PASS']<41:raise SystemExit('STOP: mandatory addressed checks absent')
  print('PRODUCTION_V329_PREDEPLOY='+json.dumps(result,sort_keys=True),flush=True)
if __name__=='__main__':main()
