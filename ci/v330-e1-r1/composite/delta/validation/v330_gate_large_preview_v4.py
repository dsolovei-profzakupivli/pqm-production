"""Inherited full first Preview and backend, with durable primary-error evidence."""
from pathlib import Path
import sys
ROOT=Path(__file__).resolve().parents[1];sys.path[:0]=[str(ROOT),str(ROOT/'validation')]
from validation.v330_browser_evidence_v4 import execute
if __name__=='__main__':
    raise SystemExit(execute(ROOT/'validation/v330_gate_large_preview.py','preview',sys.argv[1],backend_script=Path(__file__).resolve()))
