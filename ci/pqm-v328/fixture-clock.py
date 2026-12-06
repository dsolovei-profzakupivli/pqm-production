"""Run the shipped synthetic work queue fixture with a fixed queue calendar."""
import os
from datetime import date
from pathlib import Path
import sys
from unittest.mock import patch

root = Path.cwd()
fixture_file = (root / "validation/edr_classification_browser_fixture.py").resolve()
if len(sys.argv) != 4 or Path(sys.argv[1]).resolve() != fixture_file:
    raise SystemExit("Expected the candidate work queue fixture")
if sys.argv[3] != "start-work-queue":
    raise SystemExit("Fixture clock is limited to start-work-queue")

sys.path[:0] = [str(fixture_file.parent), str(root)]
import edr_classification_browser_fixture as fixture
import uo_work_queue

fixed_date = date.fromisoformat(os.environ["PQM_FIXTURE_KYIV_DATE"])

class FixtureDate(date):
    @classmethod
    def today(cls):
        return cls(fixed_date.year, fixed_date.month, fixed_date.day)

with patch.object(uo_work_queue, "date", FixtureDate):
    fixture.serve(Path(sys.argv[2]), sys.argv[3])
