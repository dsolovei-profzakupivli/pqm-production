"""Preserved infrastructure suite with explicit versioned WAL-build equivalent."""
import sys,unittest,json
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT))
from validation.v31_4.fixtures import f
from validation.v31_4.current_regression import flatten
MODULES=['validation.test_v3132_verdict','validation.test_v3132_identity','validation.test_v3132_mutations','validation.test_v3132_blockers','validation.test_v3132_diagnostics','validation.test_v3132_diagnostic_fixes']
OLD='validation.test_v3132_blockers.WalRevision.test_changes_during_build_are_not_published_as_current'
NEW='validation.v31_4.test_cache.CacheTests.test_relevant_commit_during_build_retries_coherent'

def main():
 loader=unittest.defaultTestLoader;tests=[];routes=[]
 for test in flatten(loader.loadTestsFromNames(MODULES)):
  if test.id()==OLD:tests.extend(flatten(loader.loadTestsFromName(NEW)));routes.append((OLD,NEW))
  else:tests.append(test)
 assert routes==[(OLD,NEW)]
 result=unittest.TextTestRunner(verbosity=2).run(unittest.TestSuite(tests))
 print('V314_INFRASTRUCTURE_ROUTES',json.dumps(routes));return 0 if result.wasSuccessful() else 1
if __name__=='__main__':raise SystemExit(main())
