import unittest,tempfile,sqlite3,os,subprocess,sys,json
from pathlib import Path
from contextlib import closing
from validation.v31_4.fixtures import reset,contract
import sandbox_runtime
ROOT=Path(__file__).resolve().parents[2]

class MigrationCLI(unittest.TestCase):
 def test_native_sandbox_attestation_install_check_rollback_and_negatives(self):
  c=reset(installed=False)
  # reset may reuse an already migrated synthetic fixture in the same process.
  if c.execute("SELECT 1 FROM sqlite_master WHERE name=?",(contract.TABLE,)).fetchone():contract.MIGRATION.uninstall(c)
  try:
   with tempfile.TemporaryDirectory(prefix='pqm-v314-owned-') as folder:
    path=Path(folder)/'pqm_sandbox.sqlite3'
    c.execute("UPDATE sandbox_deployment_identity SET service_id='local-synthetic-fixture'");c.commit()
    with closing(sqlite3.connect(path)) as dst:c.backup(dst)
    env={k:v for k,v in os.environ.items() if not k.startswith(('PQM_','RENDER_'))}
    env.update(sandbox_runtime.POLICY,PQM_SANDBOX_LOCAL_FIXTURE='1',PQM_DATA_DIR=folder,PQM_DB_PATH=str(path),PQM_USERS_JSON='')
    def run(action,extra=(),environment=None):
     return subprocess.run([sys.executable,'-B',str(ROOT/'edr_cache_migration.py'),action,'--database',str(path),'--expected-source-schema',contract.PLAN['source_schema_sha256'],*extra],env=environment or env,cwd=ROOT,capture_output=True,text=True)
    result=run('install');self.assertEqual(result.returncode,0,result.stderr);epoch=json.loads(result.stdout)['epoch']
    self.assertEqual(run('check').returncode,0)
    self.assertNotEqual(run('rollback',['--expected-epoch','wrong']).returncode,0);self.assertEqual(run('check').returncode,0)
    self.assertNotEqual(run('install',environment={**env,'PQM_SANDBOX':'0'}).returncode,0)
    result=run('install');self.assertEqual(json.loads(result.stdout)['epoch'],epoch)
    self.assertEqual(run('rollback',['--expected-epoch',epoch]).returncode,0);self.assertNotEqual(run('check').returncode,0)
  finally:c.close()
if __name__=='__main__':unittest.main()
