"""Independent candidate files; preserve frozen predecessor and all evidence."""
from pathlib import Path
import hashlib,shutil
R=Path(__file__).resolve().parent;P=R.parent/'pqm-v330-acceptance-fixes-local-20261218'
assert hashlib.sha256((P/'MANIFEST.json').read_bytes()).hexdigest()=='48c72f25540df430f1708aa90899e326321c943bb9ddc50f4d549f922e40193a'
for src in (P/'candidate').rglob('*'):
    if src.is_file():
        dest=R/'candidate'/src.relative_to(P/'candidate');dest.parent.mkdir(parents=True,exist_ok=True)
        if dest.exists():assert dest.read_bytes()==src.read_bytes()
        else:shutil.copyfile(src,dest)
for name in ('package_identity.py','verify_inherited_payload.py'):
    if not (R/name).exists():shutil.copyfile(P/name,R/name)
(R/'evidence').mkdir(exist_ok=True);(R/'closure').mkdir(exist_ok=True)
shutil.copyfile(P/'closure/INDEX.json',R/'closure/INDEX.json')
print('Independent source copy ready; no prior evidence copied or edited')
