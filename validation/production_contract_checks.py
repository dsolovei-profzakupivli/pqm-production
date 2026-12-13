"""Only the unchanged, named Production invariants relevant to this port."""
import os,subprocess,sys,tempfile
from pathlib import Path
root=Path(__file__).resolve().parents[1]
if not(root/'server.py').exists():root=Path(sys.argv[1]).resolve()
with tempfile.TemporaryDirectory(prefix='pqm-production-contracts-')as tmp:
 env=os.environ.copy();env.update(PQM_ENV='local',PQM_SANDBOX='0',PQM_DATA_DIR=tmp,PQM_LOG_DIR=tmp,PQM_CACHE_DIR=tmp,PQM_DB_PATH=str(Path(tmp)/'synthetic.sqlite3'),PQM_ENABLE_GOOGLE='0',PQM_ENABLE_SCHEDULER='0',PQM_ENABLE_PROZORRO_SCHEDULER='0',PQM_ENABLE_VIOLATION_SCHEDULER='0',PQM_ENABLE_NAZK_SCHEDULER='0',PQM_RELEASE_SCHEMA_ONLY='1',PYTHONPATH=str(root),PYTHONDONTWRITEBYTECODE='1',PYTHONUTF8='1')
 for module in ['validation.test_production_supplier_classification','validation.local_release_20260911.test_violation_scenario_context_cache']:
  subprocess.run([sys.executable,'-B','-m','unittest',module,'-v'],cwd=root,env=env,check=True,timeout=180)
