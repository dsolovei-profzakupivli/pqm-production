"""Addressed R2 checks, immutable attempt outputs and exact actual accounting."""
from pathlib import Path
import hashlib,json,os,subprocess,sys,time
sys.dont_write_bytecode=True
R=Path(os.environ['PQM_V330_R2_RUN_HOME']);C=Path('/candidate')
sys.path.insert(0,str(C))
from validation.v330_gate_accounting_v3 import actual
mode,group,attempt=sys.argv[1:4]
required=json.loads((C/'validation/v331r2_ids.json').read_bytes())[group]
out=R/'evidence'/(mode+'-'+group+'-'+attempt);out.mkdir(exist_ok=False)
binding={str(p.relative_to(C)).replace('\\','/'):hashlib.sha256(p.read_bytes()).hexdigest()
 for p in C.rglob('*')if p.is_file()and p.suffix in ('.py','.js','.json','.html','.css')}
env={**os.environ,'PYTHONUTF8':'1','PYTHONIOENCODING':'utf8','PYTHONDONTWRITEBYTECODE':'1','PQM_V330_JOB_HOME':str(out)}
python=sys.executable
args=[python,'-B','/execution/adapters/child.py','validation/test_v331r2_current.py',mode,group,str(out/'results.json')]
start=time.monotonic()
with(out/'stdout.log').open('xb')as stdout,(out/'stderr.log').open('xb')as stderr:
 p=subprocess.run(args,cwd=C,env=env,stdout=stdout,stderr=stderr,timeout=180)
d=json.loads((out/'results.json').read_bytes())if(out/'results.json').is_file()else{}
receipt={'mode':mode,'group':group,'exitCode':p.returncode,'status':'FAIL','seconds':time.monotonic()-start,'sourceBinding':binding}
try:
 receipt['accounting']=actual(d,required,p.returncode)
 assert all(hashlib.sha256((C/n).read_bytes()).hexdigest()==h for n,h in binding.items()),'SOURCE_CHANGED_DURING_JOB'
 receipt['status']='PASS'
except (AssertionError,KeyError,TypeError,ValueError)as error:receipt['guard']=str(error)
(out/'process.json').write_text(json.dumps(receipt,indent=2)+'\n',encoding='utf8')
print(json.dumps({k:v for k,v in receipt.items()if k!='sourceBinding'}))
raise SystemExit(0 if receipt['status']=='PASS'else 1)
