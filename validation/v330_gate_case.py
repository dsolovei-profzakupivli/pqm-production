"""One explicit current contract in a fresh full module/fixture namespace."""
from pathlib import Path
import argparse,sys,os,unittest
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT));sys.path.insert(0,str(ROOT/'validation'))
from validation.v330_gate_core import run

def main():
    from validation.v330_gate_env import clean
    clean()
    p=argparse.ArgumentParser();p.add_argument('target');p.add_argument('output');args=p.parse_args()
    suite=unittest.defaultTestLoader.loadTestsFromName(args.target)
    try:
        result=run(suite,[args.target],args.output)
        return 0 if result.wasSuccessful() and not result.skipped else 1
    finally:
        f=sys.modules.get('v330_fixture')
        if f is not None and f.TEMP.exists():f.cleanup()
if __name__=='__main__':raise SystemExit(main())
