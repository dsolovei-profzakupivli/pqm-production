"""Root-source mutation probes use a disposable gitless hard-link source copy."""
import argparse,os,sys,tempfile,subprocess,json,hashlib
from pathlib import Path
p=argparse.ArgumentParser();p.add_argument('--root');p.add_argument('--package');p.add_argument('--temp-root');a=p.parse_args()
WORK=Path(__file__).resolve().parent;ROOT=Path(a.root) if a.root else WORK/'source';PACKAGE=Path(a.package) if a.package else WORK/'native-evidence';OUT=WORK/'evidence/after-root';OUT.mkdir(parents=True,exist_ok=True)
manifest=json.loads((ROOT/'validation/v31_4/baseline-files.json').read_text(encoding='utf8'));owned=json.loads((ROOT/'validation/v31_4/contract.json').read_text(encoding='utf8'));names=sorted(set(manifest['files'])|set(owned['owned_files'])|{'validation/v31_4/contract.json'});results=[]
with tempfile.TemporaryDirectory(prefix='history-root-cli-',dir=Path(a.temp_root) if a.temp_root else WORK) as tmp:
 clone=Path(tmp)/'source';clone.mkdir();assert clone.stat().st_dev==ROOT.stat().st_dev,'Source clone must share source filesystem; no copy fallback'
 for name in names:
  src=ROOT/name
  if src.is_file():dst=clone/name;dst.parent.mkdir(parents=True,exist_ok=True);os.link(src,dst)
 assert not (clone/'.git').exists()
 target=clone/'validation/test_v313_exports.py';original=target.read_bytes();original_root=hashlib.sha256((ROOT/'validation/test_v313_exports.py').read_bytes()).hexdigest();target.unlink()
 for name in ['missing_mandatory_root_source','substituted_root_source']:
  if name=='substituted_root_source':target.write_bytes(b'pass\n')
  result=subprocess.run([sys.executable,'-B','validation/v31_4/release_gate.py','--phase','evidence','--output',str(PACKAGE),'--browser'],cwd=clone,env={**os.environ,'PYTHONUTF8':'1','PYTHONDONTWRITEBYTECODE':'1'},capture_output=True,text=True,encoding='utf8');assert result.returncode!=0;results.append({'probe':name,'exit':result.returncode,'gitless':True});(OUT/(name+'.log')).write_text(result.stdout+result.stderr,encoding='utf8')
 assert hashlib.sha256((ROOT/'validation/test_v313_exports.py').read_bytes()).hexdigest()==original_root
(OUT/'results.json').write_text(json.dumps({'probes':results,'protected_source_unchanged':True},indent=2));print(json.dumps(results))
