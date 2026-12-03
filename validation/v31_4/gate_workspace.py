"""Gate-only staging and evidence lifecycle. Never copies source instead of linking."""
import hashlib,json,os,shutil,subprocess,sys,tempfile,time,traceback,uuid
from pathlib import Path

VERSION='v314-gate-evidence-v1'
REQUIRED=('core','id-impact','witness','current','history','infrastructure','dml')
MACHINE=('id-impact-results.json','witness-concurrency.json','actual-cache-dml-results.json')
BROWSER=('browser/browser-result.json','browser/full-shell-result.json',
         'browser/registry-light.png','browser/registry-dark.png',
         'browser/unavailable-light.png','browser/unavailable-dark.png',
         'browser/full-shell-light.png','browser/full-shell-dark.png')

def strict(text):
 def pairs(items):
  d={}
  for k,v in items:
   if k in d:raise ValueError('Duplicate evidence key')
   d[k]=v
  return d
 def constant(v):raise ValueError('Nonfinite evidence value')
 return json.loads(text,object_pairs_hook=pairs,parse_constant=constant)

def digest(path):
 h=hashlib.sha256()
 with path.open('rb') as f:
  for b in iter(lambda:f.read(1048576),b''):h.update(b)
 return h.hexdigest()

def write(path,value):path.write_text(json.dumps(value,ensure_ascii=False,indent=2)+'\n',encoding='utf8')

def contract_digest(root):return hashlib.sha256((root/'validation/v31_4/contract.json').read_bytes().replace(b'\r\n',b'\n')).hexdigest()

def actual_files(folder):
 files={}
 for p in folder.rglob('*'):
  if p.is_symlink():raise ValueError('Symlink in evidence package')
  if p.is_file() and p.name!='gate-evidence-manifest.json':files[p.relative_to(folder).as_posix()]=p
 return files

def seal(folder):
 files=actual_files(folder)
 write(folder/'gate-evidence-manifest.json',{'version':VERSION,'files':{n:{'bytes':p.stat().st_size,'sha256':digest(p)} for n,p in sorted(files.items())}})

def validate_evidence(folder,expected_contract,require_browser=False):
 folder=Path(folder);manifest=strict((folder/'gate-evidence-manifest.json').read_text(encoding='utf8'))
 if manifest['version']!=VERSION:raise ValueError('Wrong Gate evidence version')
 actual=actual_files(folder);records=manifest['files']
 if set(actual)!=set(records):raise ValueError('Missing or unexpected Gate evidence')
 for n,p in actual.items():
  if records[n]!={'bytes':p.stat().st_size,'sha256':digest(p)}:raise ValueError('Gate evidence identity mismatch: '+n)
 report=strict((folder/'gate-results.json').read_text(encoding='utf8'))
 if report['status']!='PASS':raise ValueError('Gate did not complete successfully')
 identity=report['identity']
 if identity.get('status')!='PASS' or identity.get('contract_sha256')!=expected_contract or report['final_identity']!=identity:raise ValueError('Gate source identity mismatch')
 browser=report['browser']
 if type(browser) is not bool or require_browser and not browser:raise ValueError('Required browser Gate missing')
 names=[*REQUIRED,*(['browser'] if browser else [])]
 if report['expected_children']!=names or [r['name'] for r in report['children']]!=names:raise ValueError('Gate children missing/reordered')
 if any(type(r['exit']) is not int or r['exit']!=0 or r['log']!=r['name']+'.log' for r in report['children']):raise ValueError('Gate child failed')
 required={'gate-results.json','gate-paths.json','gate-cleanup.json',*MACHINE,*(n+'.log' for n in names),*(BROWSER if browser else ())}
 if not required<=set(actual):raise ValueError('Incomplete mandatory Gate artifact package')
 from validation.v31_4.history import validate_log
 validate_log((folder/'history.log').read_text(encoding='utf8'))
 paths=strict((folder/'gate-paths.json').read_text(encoding='utf8'));cleanup=strict((folder/'gate-cleanup.json').read_text(encoding='utf8'))
 if report['run_id']!=paths['run_id'] or cleanup!={'run_id':report['run_id'],'workspace_removed':True}:raise ValueError('Gate workspace cleanup missing')
 if not paths['hardlink_probes'] or not all(p['same_file'] is True for p in paths['hardlink_probes']):raise ValueError('Hard-link proof incomplete')
 probes=paths['hardlink_probes']
 if len({p['source'] for p in probes})!=len(probes) or len(probes)!=identity['protected_baseline_files']+identity['owned_files']+1:raise ValueError('Hard-link source coverage incomplete')
 if paths['source_dev']!=paths['workspace_dev'] or any(p['source_dev']!=paths['workspace_dev'] or p['stage_dev']!=paths['workspace_dev'] for p in probes):raise ValueError('Hard-link filesystem mismatch')
 if not all(r['temp']==paths['child_temp'] and r['output']==paths['working_evidence'] for r in report['children']):raise ValueError('Child path inheritance mismatch')
 return {'status':'PASS','run_id':report['run_id'],'manifest_sha256':digest(folder/'gate-evidence-manifest.json'),'children':names}

def probe_links(root,stage,names):
 probes=[];target=stage/'.hardlink-probe'
 for name in names:
  src=root/name
  if not src.is_file():continue  # verify() already enforces mandatory sources.
  if src.is_symlink():raise ValueError('Unsupported source symlink: '+name)
  os.link(src,target)  # Actual filesystem test, not a /tmp or st_dev assumption.
  try:
   if not os.path.samefile(src,target):raise ValueError('Hard-link probe mismatch')
   probes.append({'source':name,'source_dev':src.stat().st_dev,'stage_dev':target.stat().st_dev,'same_file':True})
  finally:target.unlink()
 return probes

def export_proofs(source,target):
 for p in source.iterdir():
  if p.is_symlink():raise ValueError('Symlink working evidence')
  if p.is_file() and p.suffix in {'.json','.jsonl','.log'}:shutil.copyfile(p,target/p.name)
 browser=source/'browser'
 if browser.is_dir():
  for p in browser.iterdir():
   if p.is_symlink():raise ValueError('Symlink browser evidence')
   if p.is_file() and p.suffix in {'.png','.json','.log'}:
    (target/'browser').mkdir(exist_ok=True);shutil.copyfile(p,target/'browser'/p.name)

def execute(root,output,work_parent,proof,sources,make_jobs,verify,browser):
 root=Path(root).resolve();output=Path(output).resolve();work_parent=Path(work_parent).resolve()
 if output==root or output.is_relative_to(root) or root.is_relative_to(output):raise ValueError('Final evidence must be outside source root')
 if not work_parent.is_dir():raise ValueError('Work root must be an existing directory')
 # Exclusive claim prevents two runs mixing into one artifact directory.
 output.mkdir(parents=True,exist_ok=False)
 token=uuid.uuid4().hex;workspace=Path(tempfile.mkdtemp(prefix='.v314-gate-',dir=work_parent))
 child_temp=workspace/'children';working=workspace/'proofs';child_temp.mkdir();working.mkdir()
 env={**os.environ,'PQM_V311_TEMP':str(child_temp),'PQM_V314_OUTPUT':str(working),'PYTHONDONTWRITEBYTECODE':'1'}
 expected=[*REQUIRED,*(['browser'] if browser else [])]
 report={'run_id':token,'identity':proof,'children':[],'expected_children':expected,'browser':browser,'status':'RUNNING','linux_resources':'NOT_RUN'}
 paths={'run_id':token,'source_root':str(root),'workspace':str(workspace),'child_temp':str(child_temp),'working_evidence':str(working),'final_evidence':str(output),'source_dev':root.stat().st_dev,'workspace_dev':workspace.stat().st_dev,'artifact_dev':output.stat().st_dev,'caller_temp_hint':os.environ.get('PQM_V311_TEMP'),'hardlink_probes':[]}
 code=1
 try:
  paths['hardlink_probes']=probe_links(root,child_temp,sources)
  jobs=make_jobs(working)
  if [n for n,_ in jobs]!=expected:raise ValueError('Wrong mandatory child plan')
  for name,command in jobs:
   started=time.monotonic()
   with (working/(name+'.log')).open('wb') as log:
    child=subprocess.run([sys.executable,'-B',*command],cwd=root,env=env,stdout=log,stderr=subprocess.STDOUT)
   report['children'].append({'name':name,'exit':child.returncode,'seconds':time.monotonic()-started,'log':name+'.log','temp':str(child_temp),'output':str(working),'command':command})
   write(working/'gate-results.json',report);print(name,child.returncode,flush=True)
   if child.returncode:
    code=child.returncode;report['status']='FAIL';break
  else:
   report['final_identity']=verify()
   if report['final_identity']!=proof:raise ValueError('Candidate changed during Gate')
   report['status']='PASS';code=0
 except BaseException as e:
  report.update(status='ERROR',error_type=type(e).__name__,error=str(e));(working/'gate-error.log').write_text(traceback.format_exc(),encoding='utf8');code=1
 finally:
  write(working/'gate-paths.json',paths);write(working/'gate-results.json',report)
  try:export_proofs(working,output)
  except BaseException:
   # Keep this run's only evidence if export is impossible; never erase it.
   write(output/'gate-cleanup.json',{'run_id':token,'workspace_removed':False,'retained_workspace':str(workspace)})
   raise
  assert workspace.resolve().parent==work_parent and workspace.name.startswith('.v314-gate-')
  shutil.rmtree(workspace)
  write(output/'gate-cleanup.json',{'run_id':token,'workspace_removed':not workspace.exists()})
  seal(output)
 if code==0:
  try:validate_evidence(output,proof['contract_sha256'],require_browser=browser)
  except Exception as e:
   report.update(status='ERROR',error_type=type(e).__name__,error=str(e));write(output/'gate-results.json',report);seal(output);raise
 return code
