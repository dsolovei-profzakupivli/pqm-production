import sys,hashlib,json,subprocess,platform
from pathlib import Path
root=Path(sys.argv[1]);root.mkdir(parents=True,exist_ok=True)
def command(args):
 try:return subprocess.check_output(args,stderr=subprocess.STDOUT,text=True).strip()
 except Exception as ex:return {'unavailable':str(ex)}
(root/'provenance.json').write_text(json.dumps(dict(head=command(['git','rev-parse','HEAD']),tree=command(['git','rev-parse','HEAD^{tree}']),platform=platform.platform(),python=sys.version,docker=command(['docker','version']),images=command(['docker','image','inspect','pqm-ci:tested','pqm-ci:baseline'])),indent=2),encoding='utf-8')
manifest={str(p.relative_to(root)):dict(bytes=p.stat().st_size,sha256=hashlib.sha256(p.read_bytes()).hexdigest())for p in root.rglob('*')if p.is_file()and p.name!='SHA256-MANIFEST.json'}
(root/'SHA256-MANIFEST.json').write_text(json.dumps(manifest,indent=2),encoding='utf-8')
