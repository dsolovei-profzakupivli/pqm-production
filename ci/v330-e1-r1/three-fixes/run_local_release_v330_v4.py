"""Actual V33 current gate over immutable V32.9 staging, with exact case accounting."""
from pathlib import Path
import argparse,hashlib,json,os,runpy,sys,unittest
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT));sys.path.insert(0,str(ROOT/'validation'))

def main():
    p=argparse.ArgumentParser();p.add_argument('output');p.add_argument('--collect',action='store_true');p.add_argument('--focus',nargs='*');a=p.parse_args()
    out=Path(a.output).resolve();out.mkdir(parents=True,exist_ok=True)
    os.environ.update(PQM_V330_GATE_OUTPUT=str(out),PQM_RELEASE_SOURCE_ROOT=str(ROOT),PQM_RELEASE_MODE='baseline_candidate',PYTHONUTF8='1',PYTHONDONTWRITEBYTECODE='1')
    from validation.v330_private_staging_v4 import install_current
    install_current(ROOT)
    from validation.v330_gate_closure import install
    install()
    from validation import v329_result_recording as recording
    def run(suite):
        extra=('validation.test_v329_document_check_policy','validation.test_application_documents_source_indexes','validation.test_document_partial_selection','validation.test_document_partial_http','validation.test_mvs_parameter_statuses','validation.test_v329_mvs_parameter_analysis')
        suite.addTests(unittest.defaultTestLoader.loadTestsFromNames(extra))
        from validation.v330_gate_routes_v3 import route
        suite=route(suite)
        from validation.v330_gate_core import run as checked,flatten
        cases=list(flatten(suite))
        if a.focus:
            names=set(a.focus);cases=[x for x in cases if x.id() in names]
            assert names=={x.id() for x in cases},'Unknown focus IDs'
            suite=unittest.TestSuite(cases)
        expected=[x.id() for x in cases]
        if a.collect:
            (out/'collected.json').write_text(json.dumps({'count':len(expected),'ids':expected},indent=2),encoding='utf-8');raise SystemExit(0)
        # Imports resolve after the inherited private staging/route assembly.
        import contextlib,importlib
        from validation.v330_private_staging_v4 import clarity_copies,routed_taxonomy
        clarity=importlib.import_module('validation.sandbox_clarity_history')
        routes=importlib.import_module('validation.v330_gate_routes')
        with contextlib.ExitStack()as scope:
            scope.enter_context(clarity_copies(clarity,ROOT))
            scope.enter_context(routed_taxonomy(routes,ROOT))
            return checked(suite,expected,out/'results.json')
    recording.run=run
    from validation import run_local_release_v329 as old
    sys.argv=[str(ROOT/'validation/run_local_release_v329.py')]
    return old.main()
if __name__=='__main__':raise SystemExit(main())
