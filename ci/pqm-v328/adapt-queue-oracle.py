"""Keep the frozen browser test and update only its superseded cohort oracle in a throwaway copy."""
from pathlib import Path
import sys

path = Path(sys.argv[1]) / "validation/v328_ui_browser.cjs"
source = path.read_text(encoding="utf-8")
old = "  assert.equal(officerData.totals.total,3);"
new = """  assert.equal(officerData.totals.total,2);
  assert.deepEqual(officerData.items.map(item => [item.status, item.total]).sort(), [['active', 1], ['unsuccessful', 1]]);"""
assert source.count(old) == 1
path.write_text(source.replace(old, new), encoding="utf-8", newline="\n")
print("QUEUE_REVIEW_ORACLE=two reviewed applications, one per decision")
