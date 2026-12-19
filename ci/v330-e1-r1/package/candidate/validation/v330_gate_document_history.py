"""V33 document-history gate: ten required cases, actual outcomes, never zero."""
from pathlib import Path
import argparse,json,os,sys,unittest
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT));sys.path.insert(0,str(ROOT/'validation/local_release_20260911'))
from validation.v330_gate_core import run
METHODS=('test_current_package_and_unchanged_history','test_history_sha_tree_and_original_runtime','test_direct_github_and_render_cli_keep_current_module_origin','test_render_delivered_suite_retains_explicit_staging_origin','test_wrong_explicit_module_origin_still_fails_closed','test_text_newlines_are_portable_and_binary_is_byte_exact','test_corrupt_archive_and_wrong_sha_fail_closed','test_historical_and_container_failures_propagate','test_historical_browser_fixture_has_sandbox_guard','test_github_and_render_require_current_and_historical_checks')

def main():
    p=argparse.ArgumentParser();p.add_argument('output');p.add_argument('--fault',choices=['empty','missing','not-executed']);a=p.parse_args()
    os.environ['PQM_RELEASE_SOURCE_ROOT']=str(ROOT)
    from validation.v330_gate_closure import install
    install()
    from validation.v329_historical_closure_v1 import install as historical
    historical(ROOT)
    import test_document_release_integrity_v1 as original
    suite=unittest.TestSuite(original.DocumentReleaseIntegrity(n) for n in METHODS)
    from validation.v329_current_contracts import route_suite
    suite=route_suite(suite)
    from validation.v330_gate_core import flatten
    replacements={'test_text_newlines_are_portable_and_binary_is_byte_exact','test_github_and_render_require_current_and_historical_checks'}
    expected=[('validation.v329_completed_test_document_release_integrity_v1' if n in replacements else 'test_document_release_integrity_v1')+'.DocumentReleaseIntegrity.'+n for n in METHODS]
    if len(expected)!=10:raise AssertionError('Document-history expected exactly ten cases')
    if a.fault=='empty':suite=unittest.TestSuite()
    if a.fault=='missing':suite=unittest.TestSuite(list(flatten(suite))[:-1])
    if a.fault=='not-executed':
        for t in flatten(suite):t.run=lambda result:result
    try:
        result=run(suite,expected,a.output)
        return 0 if result.wasSuccessful() and not result.skipped else 1
    except Exception as exc:
        previous=json.loads(Path(a.output).read_bytes()) if Path(a.output).exists() else {'testsRun':0,'expectedCount':10,'collectedCount':suite.countTestCases()}
        previous.update(status='FAIL',guard=str(exc),fault=a.fault)
        Path(a.output).write_text(json.dumps(previous,indent=2),encoding='utf-8')
        raise
if __name__=='__main__':raise SystemExit(main())
