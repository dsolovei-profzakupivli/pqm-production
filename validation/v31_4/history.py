"""Exact historical checks on baseline sources; no historical assertion editing."""
import hashlib,json,os,subprocess,sys,tempfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT))
BASE='d9ca23f494ad2d911ff0bba429f827a8998f77ff'
REPLACED=('server.py','supplier_classification.py','edr_monitoring_projection.py')
TARGETS=(
 'validation.test_v3132_memory.StreamTests.test_business_sql_monitoring_and_storage_limits_unchanged',
 'validation.test_v313_exports.ExportHTTP.test_authenticated_read_can_invalidate_cache_without_business_change',
 'validation.test_v3132_blockers.WalRevision.test_changes_during_build_are_not_published_as_current')

def main():
 out=Path(os.environ['PQM_V311_TEMP']);out.mkdir(parents=True,exist_ok=True)
 # Hard links avoid another full repository allocation. Only three exact
 # historical blobs are materialized. No staged file is edited by these tests.
 with tempfile.TemporaryDirectory(prefix='v314-history-',dir=out) as tmp:
  stage=Path(tmp)
  from validation.v31_4.test_integrity import baseline
  manifest=json.loads((Path(__file__).with_name('baseline-files.json')).read_text(encoding='utf8'))
  for name,record in manifest['files'].items():
   src=ROOT/name;dst=stage/name
   if not src.is_file():continue
   dst.parent.mkdir(parents=True,exist_ok=True)
   if name in REPLACED:dst.write_bytes(baseline(name).encode('utf8'))
   else:
    raw=src.read_bytes()
    if record['normalization']=='utf8-lf':raw=raw.replace(b'\r\n',b'\n')
    if hashlib.sha256(raw).hexdigest()!=record['sha256']:raise ValueError('Historical source changed '+name)
    os.link(src,dst)
  env={**os.environ,'PYTHONPATH':str(stage)}
  result=subprocess.run([sys.executable,'-B','-m','unittest',*TARGETS,'-v'],cwd=stage,env=env)
  print(json.dumps({'historical_baseline':BASE,'tests':TARGETS,'exit':result.returncode,'materialized_source_files':list(REPLACED),'unchanged_sources':'hard-linked only; no copies'}))
  return result.returncode
if __name__=='__main__':raise SystemExit(main())
