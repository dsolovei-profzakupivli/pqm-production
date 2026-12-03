"""Actual evidence CLI probes on isolated copies of a complete package."""
import argparse,os,sys,subprocess,tempfile,json,hashlib,copy
from pathlib import Path
p=argparse.ArgumentParser();p.add_argument('--phase',choices=['before','after'],required=True);p.add_argument('--package',required=True);p.add_argument('--root');p.add_argument('--temp-root');args=p.parse_args()
WORK=Path(__file__).resolve().parent;ROOT=Path(args.root) if args.root else WORK/'source';PACKAGE=Path(args.package);OUT=WORK/'evidence'/args.phase;OUT.mkdir(parents=True,exist_ok=True)
sys.path.insert(0,str(ROOT));from validation.v31_4.gate_workspace import seal
MARKER='V314_HISTORY_RESULT '
source_hashes={p.relative_to(PACKAGE).as_posix():hashlib.sha256(p.read_bytes()).hexdigest() for p in PACKAGE.rglob('*') if p.is_file()}
mutations={'valid':None,'invalid_digest':lambda r:r.update(source_sha256='?'*64),'lower_counts':lambda r:r.update(files=1000,hardlinks=997),'auditor_combined':lambda r:r.update(source_sha256='?'*64,files=1000,hardlinks=997)}
if args.phase=='after':
 mutations.update({'wrong_hex_digest':lambda r:r.update(source_sha256='0'*64),'upper_counts':lambda r:r.update(files=r['files']+1,hardlinks=r['hardlinks']+1),'missing_source':lambda r:r['source_files'].pop('validation/test_v313_exports.py'),'substituted_source':lambda r:r['source_files'].update({'validation/test_v313_exports.py':'f'*64}),'extra_source':lambda r:r['source_files'].update({'unapproved-extra.py':'a'*64}),'nonzero_history_exit':lambda r:r.update(exit=23),'nonzero_gate_history_exit':lambda r:None,'forged_docker_exclusion':lambda r:r.update(docker_excluded=['validation/test_v313_exports.py']),'missing_proof':lambda r:None})
rows=[]
for name,mutate in mutations.items():
 with tempfile.TemporaryDirectory(prefix='history-evidence-'+name+'-',dir=Path(args.temp_root) if args.temp_root else WORK) as tmp:
  folder=Path(tmp)/'native-gate';folder.mkdir();assert folder.stat().st_dev==PACKAGE.stat().st_dev,'Proof copy staging must share artifact filesystem; no copy fallback'
  for src in PACKAGE.rglob('*'):
   if src.is_file():dst=folder/src.relative_to(PACKAGE);dst.parent.mkdir(parents=True,exist_ok=True);os.link(src,dst)
  for filename in ['history.log','gate-evidence-manifest.json']:
   dst=folder/filename;raw=dst.read_bytes();dst.unlink();dst.write_bytes(raw)
  log=folder/'history.log';lines=log.read_text(encoding='utf8').splitlines();indices=[i for i,x in enumerate(lines) if x.startswith(MARKER)];assert len(indices)==1;index=indices[0];record=json.loads(lines[index][len(MARKER):])
  original=copy.deepcopy(record)
  if mutate:
   mutate(record)
   if name=='missing_proof':lines.pop(index)
   else:lines[index]=MARKER+json.dumps(record,ensure_ascii=False)
   log.write_text('\n'.join(lines)+'\n',encoding='utf8')
  if name=='nonzero_gate_history_exit':
   dst=folder/'gate-results.json';raw=dst.read_bytes();dst.unlink();gate=json.loads(raw)
   next(c for c in gate['children'] if c['name']=='history')['exit']=23
   dst.write_text(json.dumps(gate),encoding='utf8')
  seal(folder)
  child=subprocess.run([sys.executable,'-B','validation/v31_4/release_gate.py','--phase','evidence','--output',str(folder),'--browser'],cwd=ROOT,env={**os.environ,'PYTHONUTF8':'1','PYTHONDONTWRITEBYTECODE':'1'},capture_output=True,text=True,encoding='utf8')
  (OUT/(name+'.log')).write_text(child.stdout+child.stderr,encoding='utf8')
  expected=0 if name=='valid' or args.phase=='before' else 'nonzero'
  matched=child.returncode==0 if expected==0 else child.returncode!=0
  rows.append({'probe':name,'exit':child.returncode,'expected':expected,'matched':matched,'original_files':original['files'],'original_hardlinks':original['hardlinks'],'original_digest':original['source_sha256'],'claimed_files':record['files'],'claimed_hardlinks':record['hardlinks'],'claimed_digest':record['source_sha256'],'resealed':True})
assert all(hashlib.sha256((PACKAGE/n).read_bytes()).hexdigest()==h for n,h in source_hashes.items())
(OUT/'results.json').write_text(json.dumps({'source_package_unchanged':True,'validator_root':str(ROOT),'phase':args.phase,'probes':rows},indent=2),encoding='utf8');print(json.dumps(rows,indent=2));assert all(r['matched'] for r in rows)
