from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys

root = Path.cwd()
assets = json.loads((root / "pqm-public-assets.json").read_text(encoding="utf-8"))
assert len(assets) == 114
for name, expected in assets.items():
    raw = (root / name).read_bytes()
    assert sha256(raw).hexdigest() == expected, name
    if "--image" not in sys.argv:
        original = subprocess.check_output(["git", "cat-file", "blob", f"HEAD:{name}"])
        assert raw == original, name
print(f"PUBLIC_ASSETS_PASS={len(assets)}")
