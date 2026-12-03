"""Additive V31.4 regression routing; historical assertions remain untouched."""
import ast,importlib,json,os,sys,unittest
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT))
from validation.v31_4.fixtures import f,contract,registry,classification
ROUTES={
 'validation.test_v3132_memory.StreamTests.test_business_sql_monitoring_and_storage_limits_unchanged':'validation.v31_4.test_integrity.Integrity.test_business_functions_and_historical_inputs_unchanged',
 'validation.test_v313_exports.ExportHTTP.test_authenticated_read_can_invalidate_cache_without_business_change':'validation.v31_4.test_http.HTTPTests.test_auth_before_hit_miss_and_revocation',
}


def flatten(suite):
 for item in suite:
  if isinstance(item,unittest.TestSuite):yield from flatten(item)
  else:yield item


def main():
 from validation import run_v3132_addressed as accepted
 mods=['validation.test_v313_exports','validation.test_v313_followup','validation.v31_2.test_v312','validation.test_v3132_memory','validation.test_v3131_resources','validation.test_v3131_instrumentation']
 native=f.reset
 def fixture():
  registry.CACHE.clear();classification.clear();c=native();contract.MIGRATION.install(c);return c
 modules=[importlib.import_module(n) for n in mods];routing=[]
 loader=unittest.defaultTestLoader;old=loader.loadTestsFromNames
 def load(names,*a,**kw):
  suite=old(names,*a,**kw);result=[]
  for test in flatten(suite):
   if test.id() in ROUTES:
    replacement=ROUTES[test.id()];routing.append({'historical':test.id(),'current':replacement});result.extend(flatten(old([replacement])))
   else:result.append(test)
  return unittest.TestSuite(result)
 with patch.object(loader,'loadTestsFromNames',load):
  from contextlib import ExitStack
  with ExitStack() as stack:
   for module in [f,*modules]:
    if getattr(module,'reset',None) is native:stack.enter_context(patch.object(module,'reset',fixture))
   result=accepted.main()
 print('V314_CURRENT_ROUTES',json.dumps(routing));return result
if __name__=='__main__':raise SystemExit(main())
