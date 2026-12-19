"""Execute only the new driver/collector tests, with exact actual accounting."""
from pathlib import Path
import argparse,contextlib,json,os,sys,unittest
R=Path(__file__).resolve().parent;sys.path[:0]=[str(R/'candidate'),str(R/'candidate/validation')]
from validation.v330_gate_core import run,flatten
p=argparse.ArgumentParser();p.add_argument('--output',required=True);args=p.parse_args()
out=Path(args.output).resolve();assert not out.is_relative_to(R/'candidate');out.mkdir(parents=True,exist_ok=False)
os.environ['PQM_CI_E1_R1_PROOFS']=str(out/'fixtures')
suite=unittest.defaultTestLoader.loadTestsFromName('validation.test_ci_e1_r1_v4')
required=json.loads((R/'TARGETED-IDS.json').read_bytes());assert len(required)==18
with (out/'test.log').open('w',encoding='utf-8')as log,contextlib.redirect_stderr(log):
    result=run(suite,required,out/'results.json')
print(json.dumps({'status':'PASS'if result.wasSuccessful()and not result.skipped else 'FAIL','testsRun':result.testsRun,'output':str(out)}))
raise SystemExit(0 if result.wasSuccessful()and not result.skipped else 1)
