"""Adapt the current-tree supplier action source guard without changing its pinned predecessor."""
from pathlib import Path
import sys

source = Path(sys.argv[1]).read_text(encoding="utf-8")
old = r"assert.match(app,/installSupplierCodeAction\(cell,\(\)=>openSupplierProfile\(row\.dataset\.supplierCode\)\)/);"
new = r"""assert.match(app,/for\(const row of body\.querySelectorAll\('tr\[data-supplier-code\]'\)\)\{\s+const code=row\.dataset\.supplierCode;[\s\S]*?if\(currentMe\?\.permissions\?\.\['suppliers\.read'\]\)\{\s+installSupplierCodeAction\(row\.querySelector\('\.supplier-code-cell'\),\(\)=>openSupplierProfile\(code\)\);/);
assert.match(app,/installSupplierCodeAction\(cell,\(\)=>openSupplierProfile\(String\(item\.supplier_code\)\)\)/);"""
assert source.count(old) == 1
Path(sys.argv[2]).write_text(source.replace(old, new), encoding="utf-8", newline="\n")
