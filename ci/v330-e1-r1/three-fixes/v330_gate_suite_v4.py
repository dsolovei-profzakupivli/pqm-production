"""Pinned module inventory, actual full execution, fixture cleanup in fresh process."""
from pathlib import Path
import argparse,json,sys,unittest,os
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT));sys.path.insert(0,str(ROOT/'validation'))
from validation.v330_gate_core import run,flatten

def main():
    from validation.v330_gate_env import clean
    clean()
    p=argparse.ArgumentParser();p.add_argument('module');p.add_argument('output');p.add_argument('--collect',action='store_true');p.add_argument('--taxonomy-http-probe',action='store_true');p.add_argument('--taxonomy-routed-case',action='store_true');a=p.parse_args()
    import contextlib,tempfile
    assert not(a.taxonomy_http_probe and a.taxonomy_routed_case),'ONE_TAXONOMY_MODE_REQUIRED'
    assert not a.taxonomy_routed_case or a.module=='test_v330_taxonomy','EXACT_ROUTED_TAXONOMY_MODULE'
    scope=contextlib.ExitStack()
    try:
        if a.module=='test_v330_taxonomy':
            import test_supplier_manual_classification as original
            from validation.v330_taxonomy_fixture_v4 import fixture_scope
            scratch=Path(scope.enter_context(tempfile.TemporaryDirectory(prefix='pqm-v330-taxonomy-')))
            events=scope.enter_context(fixture_scope(original,scratch))
        suite=unittest.defaultTestLoader.loadTestsFromName(a.module)
        if a.taxonomy_http_probe:
            assert a.module=='test_v330_taxonomy'
            suite=unittest.defaultTestLoader.loadTestsFromName('test_supplier_manual_classification.ManualClassificationHttpTests.test_admin_post_saves_manual_classification_through_real_http_route')
        if a.taxonomy_routed_case:
            from validation.v330_private_staging_v4 import TAXONOMY_TARGET
            suite=unittest.defaultTestLoader.loadTestsFromName(TAXONOMY_TARGET)
        if a.collect:
            ids=[x.id() for x in flatten(suite)];Path(a.output).write_text(json.dumps(ids,indent=2),encoding='utf-8');return 0
        spec=json.loads((ROOT/'validation/v330_gate_current_ids_v3.json').read_bytes());expected=spec[a.module]['ids']
        if a.taxonomy_http_probe:expected=['test_supplier_manual_classification.ManualClassificationHttpTests.test_admin_post_saves_manual_classification_through_real_http_route']
        if a.taxonomy_routed_case:expected=[TAXONOMY_TARGET]
        result=run(suite,expected,a.output)
        return 0 if result.wasSuccessful() and not result.skipped else 1
    finally:
        if a.module=='test_v330_taxonomy':Path(a.output+'.temp-sites.json').write_text(json.dumps(events,indent=2),encoding='utf-8')
        scope.close()
        f=sys.modules.get('v330_fixture')
        if f is not None and f.TEMP.exists():f.cleanup()
if __name__=='__main__':raise SystemExit(main())
