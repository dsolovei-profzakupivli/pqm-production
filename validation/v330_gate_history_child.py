"""Actual historical unittest IDs/counts: never infer execution from exit code."""
from pathlib import Path
import json
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path.cwd()))
sys.path.append(str(ROOT))
sys.path.append(str(ROOT / 'validation'))
import validation
validation.__path__.append(str(ROOT / 'validation'))
from validation.v330_gate_closure import install
install()
from validation.v330_gate_core import run

required, output = Path(sys.argv[1]), Path(sys.argv[2])
names = [name for name in sys.argv[3:] if name not in ('-v', '--verbose')]
expected = json.loads(required.read_bytes())
result = run(unittest.defaultTestLoader.loadTestsFromNames(names), expected, output)
raise SystemExit(0 if result.wasSuccessful() and not result.skipped else 1)
