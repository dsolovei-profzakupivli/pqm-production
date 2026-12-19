"""CI-owned synthetic backend; exact attested fixture, no live storage."""
import os,sys,json,hashlib,importlib.util,base64,time
from datetime import datetime,timezone
from cohort_contract import load_context,seed_rows,ClockGuard,ZONE
from pathlib import Path
source=Path(sys.argv[1]);here=Path(__file__).parent;path=here/'accepted_fixture_v1.py'
if hashlib.sha256(path.read_bytes()).hexdigest()!='5b043803763397b2c4278f2583163281ac80365d29c68a9dca1c51a7d3c6c0bf':raise SystemExit('Fixture pin mismatch')
count=int(os.environ.get('PQM_CI_RECORDS','40'));assert count in(40,5000)
context_path=os.environ.get('PQM_COHORT_CONTEXT')
if not context_path:raise SystemExit('BLOCKED: cohort context is required')
context=load_context(context_path);guard=ClockGuard(context)
os.environ['TZ']='Europe/Kyiv'
if hasattr(time,'tzset'):time.tzset()
if datetime.now().date().isoformat()!=context['businessDay']:raise SystemExit('BLOCKED: backend local date differs from cohort Kyiv date')

spec=importlib.util.spec_from_file_location('accepted_fixture',path);f=importlib.util.module_from_spec(spec);spec.loader.exec_module(f);old=f.seed
def seed(server,secret,theme):
 old(server,secret,theme)
 guard.check()
 from profile_c_fixture import populate
 populate(server,context,count,secret,Path(sys.argv[2]))
 (server.DATA_DIR/'declension_overrides.csv').write_bytes((source/'config/declension_overrides.csv').read_bytes())
 size=sum(p.stat().st_size for p in server.DATA_DIR.glob('*.sqlite3*'));assert size<=64*1024**2
 (Path(sys.argv[2])/'backend.json').write_text(json.dumps(dict(pid=os.getpid(),records=count,databaseBytes=size,synthetic=True)),encoding='utf-8')

f.seed=seed
if __name__=='__main__':f.main()
