"""Registered exact-source bridge for current tests; no sparse copy or fallback."""
from pathlib import Path
import os,re,time
import r2_runtime as R
from r2_job_context import root_owner
D=R.HERE/'inputs/current-controls'
def boot(mode,label):
 assert mode in('production','sandbox')and re.fullmatch(r'[a-z0-9-]+',label)
 owner,context=root_owner();out=Path(os.environ['PQM_V330_JOB_HOME']);group=os.environ['V333_CURRENT_GROUP'];assert context['phase']=='v333-contracts'and context['role']=='backend'and owner['source']==R.CFG['frozenSource']
 assert out==out.resolve(strict=True)and not out.is_symlink()and out.is_relative_to(Path('/evidence/gate/changed'))and out.name==mode+'-'+group==label,'CURRENT_EXACT_OWNED_LANE'
 assert os.getuid()==os.getgid()==out.stat().st_uid==out.stat().st_gid==10001
 before=R.source();f=R.fixture(mode);f.install_transport();identity=R.load(R.HERE/'source-identity.json');entries={e['path']:e for e in identity['productEntries']+identity['validationEntries']}
 def source_path(n):
  assert n in entries and '..'not in Path(n).parts;p=R.C/n;assert p.is_file()and not p.is_symlink()and p.resolve().is_relative_to(R.C)and R.sha(p)==entries[n]['sha256'];return p
 loaded=[]
 import sys
 for name,m in sorted(sys.modules.items()):
  raw=getattr(m,'__file__',None)
  if raw and Path(raw).is_relative_to(R.C):p=Path(raw);n=p.relative_to(R.C).as_posix();source_path(n);loaded.append({'module':name,'actualSource':str(p),'sha256':R.sha(p)})
 with f.server.db()as con:assert con.execute("SELECT count(*)FROM runtime_feature_settings WHERE feature_key='edr_admission_time_v1'").fetchone()[0]==0
 R.save(out/'SOURCE-BINDING.json',{'mode':mode,'group':group,'overlay':True,'loadedModules':loaded,'trees':R.CFG['frozenSource'],'source':before,'PID':os.getpid(),'UID':os.getuid(),'owner':owner,'nonce':os.environ['V333_CURRENT_NONCE'],'nativeLinux':True,'startupT0Rows':0,'nativeImportedAtMonotonic':time.monotonic()})
 return f,{'source_path':source_path},out
