from pathlib import Path
from datetime import datetime,timezone
import json,os,time,urllib.request,sqlite3,hashlib,ast
assert os.name=='posix'and os.getuid()==10001
assert not os.getenv('PYTHONPATH')and not os.getenv('PYTHONSAFEPATH')
cmdline=Path('/proc/1/cmdline').read_bytes().split(b'\0');args=[x.decode()for x in cmdline if x]
assert args==['python','-B','/app/server.py'],args
until=time.monotonic()+100
while True:
 try:
  with urllib.request.urlopen('http://127.0.0.1:10000/api/health',timeout=2)as r:
   health=json.load(r);assert r.status==200 and health['ok'];break
 except OSError:
  if time.monotonic()>until:raise
  time.sleep(.5)
assert health['sync']['scheduler_enabled']and health['sync']['scheduler_running']
# Observe beyond the stock workers' ten-second startup delay on fresh synthetic data.
time.sleep(12)
with urllib.request.urlopen('http://127.0.0.1:10000/api/health',timeout=5)as r:
 health=json.load(r);assert r.status==200 and health['ok']
source=Path('/app/server.py').read_bytes();manifest=json.loads(Path('/etc/secrets/pqm-production-product1454-v332-seasonal-as03fb2c0.json').read_bytes())
expected=next(e['sha256']for e in manifest['Entries']if e['path']=='server.py');assert hashlib.sha256(source).hexdigest()==expected
main=next(n for n in ast.parse(source).body if isinstance(n,ast.FunctionDef)and n.name=='main')
calls=[n for n in ast.walk(main)if isinstance(n,ast.Call)and isinstance(n.func,ast.Name)and n.func.id=='apply_scheduler_settings']
assert len(calls)==1 and len(calls[0].keywords)==1 and calls[0].keywords[0].arg=='catch_up'and isinstance(calls[0].keywords[0].value,ast.Constant)and calls[0].keywords[0].value.value is True
entry=Path('/etc/secrets/pqm-production-startup-guard-v332-seasonal-as03fb2c0.py').read_bytes();assert entry==b"from pqm_prod_ops_v332_seasonal import startup_verify\nif __name__=='__main__':startup_verify()\n"

c=sqlite3.connect('file:/var/data/pqm_test_20260831.sqlite3?mode=ro',uri=True,isolation_level=None);c.execute('PRAGMA query_only=ON')
try:
 jobs=dict(c.execute('SELECT job_key,enabled FROM scheduler_job_settings'));features=dict(c.execute('SELECT feature_key,enabled FROM runtime_feature_settings'));writer=c.execute('SELECT enabled FROM google_writer_settings WHERE singleton=1').fetchone()[0]
 state=[list(r)for r in c.execute('SELECT job_key,last_status FROM scheduler_job_state')];leases=list(c.execute('SELECT job_key FROM scheduler_job_leases'))
 assert jobs=={'prozorro':1,'violation_reports':1,'nazk_registry':1}and features=={'google_integration':1}and writer==0
 assert not any(x[1]in('running','started')for x in state)and not leases
 assert c.total_changes==0
finally:c.close()
files=[]
for p in sorted(Path('/etc/secrets').iterdir()):
 assert p.is_file();files.append({'Name':p.name,'Bytes':p.stat().st_size,'SHA256':hashlib.sha256(p.read_bytes()).hexdigest()})
assert len(files)==8
v={'Result':'PASS_ACTUAL_ENTRYPOINT_HEALTH','UTC':datetime.now(timezone.utc).isoformat(),'Commit':os.getenv('RENDER_GIT_COMMIT'),'UID':os.getuid(),'Linux':os.uname().sysname,'PID1':args,'FixtureImportPathMutation':False,'PYTHONPATH':None,'HTTPHealth':200,'Jobs':jobs,'Google':1,'Writer':0,'State':state,'ActiveLeases':len(leases),'OperationalFiles':files,'StockInitialCatchUp':True,'StockArgumentProof':'Exact source SHA256 + literal main call + direct PID1 server.py + enabled scheduler runtime','AdapterPresent':False,'ObservedAfterWorkerStartupDelaySeconds':12,'ServerSourceSHA256':expected,'NormalReceiptSHA256':hashlib.sha256(Path('/var/data/pqm-v332-normal-operation-approved.json').read_bytes()).hexdigest()}
Path('/evidence/ACTUAL-ENTRY-HEALTH.json').write_text(json.dumps(v,indent=2),encoding='utf-8')
print(json.dumps(v))
