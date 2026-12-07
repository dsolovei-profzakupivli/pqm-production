"""Validate the exact public byte set and the archive-to-container boundary."""
from hashlib import sha256
import json
from pathlib import Path
import re
import subprocess
import sys

root = Path.cwd()
gate = Path(__file__).resolve().parent
contract = json.loads((gate / "contract.json").read_bytes())
assets = json.loads((root / "pqm-public-assets.json").read_bytes())
assert len(assets) == contract["public_assets"]
for name, expected in assets.items():
    path = root / name
    assert path.is_relative_to(root) and path.resolve().is_relative_to(root)
    raw = path.read_bytes()
    assert re.fullmatch("[a-f0-9]{64}", expected) and sha256(raw).hexdigest() == expected, name
    if len(sys.argv) == 3:
        repo, candidate = sys.argv[1:]
        original = subprocess.check_output(["git", "-C", repo, "cat-file", "blob", f"{candidate}:{name}"])
        assert raw == original, name
print(f"PUBLIC_ASSETS_PASS={len(assets)}")
