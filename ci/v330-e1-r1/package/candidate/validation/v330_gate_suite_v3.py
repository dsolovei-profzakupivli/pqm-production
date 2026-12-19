"""Pinned module inventory, actual full execution, fixture cleanup in fresh process."""
from pathlib import Path
import argparse,json,sys,unittest,os
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT));sys.path.insert(0,str(ROOT/'validation'))
from validation.v330_gate_core import run,flatten

def main():
    from validation.v330_gate_env import clean
    clean()
    p=argparse.ArgumentParser();p.add_argument('module');p.add_argument('output');p.add_argument('--collect',action='store_true');a=p.parse_args()
    try:
        suite=unittest.defaultTestLoader.loadTestsFromName(a.module)
        if a.collect:
            ids=[x.id() for x in flatten(suite)];Path(a.output).write_text(json.dumps(ids,indent=2),encoding='utf-8');return 0
        spec=json.loads((ROOT/'validation/v330_gate_current_ids_v3.json').read_bytes());expected=spec[a.module]['ids']
        result=run(suite,expected,a.output)
        return 0 if result.wasSuccessful() and not result.skipped else 1
    finally:
        f=sys.modules.get('v330_fixture')
        if f is not None and f.TEMP.exists():f.cleanup()
if __name__=='__main__':raise SystemExit(main())
