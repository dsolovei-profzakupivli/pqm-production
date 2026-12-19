"""Addressed historical regression under the isolated fixture/egress guard."""
import sys,unittest,json,os
from pathlib import Path
import v330_fixture as f
OUTPUT=Path(sys.argv[1]).resolve()
os.chdir(f.ROOT)
sys.path.insert(0,str(f.ROOT/'validation/local_release_20260911'))
names=['test_edr_sync_v2','test_edr_google_nazk_manager_reconcile','test_nazk_workflow','test_nazk_manager_cycle_acceptance','test_operational_tasks','test_supplier_classification','test_supplier_classification_access','test_supplier_manual_classification']
if len(sys.argv)>2:names=[sys.argv[2]]
excluded='test_supplier_manual_classification.SupplierManualClassificationTests.test_all_subject_types_route_only_to_supported_internal_groups'
def flatten(suite):
    for item in suite:
        if isinstance(item,unittest.TestSuite):yield from flatten(item)
        else:yield item
suite=unittest.TestSuite();deferred=[]
for name in names:
    loaded=unittest.defaultTestLoader.loadTestsFromName(name)
    for case in flatten(loaded):
        if case._testMethodName=='test_all_subject_types_route_only_to_supported_internal_groups':deferred.append({'test':case.id(),'reason':'Historical V32.9 explicitly forbids the newly authorized nonexistent group; frozen test preserved, V33 contract tests replace this assertion.'})
        else:suite.addTest(case)
try:
    result=unittest.TextTestRunner(verbosity=2).run(suite)
    OUTPUT.write_text(json.dumps({'testsRun':result.testsRun,'failures':[{'test':test.id(),'detail':detail} for test,detail in result.failures],'errors':[{'test':test.id(),'detail':detail} for test,detail in result.errors],'skipped':[(test.id(),reason) for test,reason in result.skipped],'deferredVersionedContract':deferred,'status':'PASS' if result.wasSuccessful() else 'FAIL'},ensure_ascii=False,indent=2),encoding='utf-8')
    sys.exit(0 if result.wasSuccessful() else 1)
finally:f.cleanup()
