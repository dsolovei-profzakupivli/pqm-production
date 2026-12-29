"""Fresh independent process: full provider artifact equality + full semantic readback.

Uses the existing owned read-only source. No source duplicate, test replay or
namespace weakening. Final two-lane CI SUCCESS remains separately mandatory.
"""
from pathlib import Path,PurePosixPath
import hashlib,json,os,subprocess,sys,tarfile,zipfile
import r2_host as S
from v334_host import install
from completion_archive import Archive
def compare_provider(file,root,archive):
 root=Path(root);before={p.relative_to(root/'evidence').as_posix():S.sha(p)for p in(root/'evidence').rglob('*')if p.is_file()}
 assert {'evidence/'+n for n in before}==set(archive.files),'REMOTE_COMPLETE_INVENTORY'
 with zipfile.ZipFile(file)as z,z.open('evidence.tar.gz')as stream,tarfile.open(fileobj=stream,mode='r|gz')as tar:
  for entry in tar:
   if not entry.isfile():continue
   n=PurePosixPath(entry.name);assert n.parts[0]=='evidence'and '..'not in n.parts and not n.is_absolute()
   relative=n.relative_to('evidence').as_posix();assert relative in before
   p=root/'evidence'/relative;h=hashlib.sha256()
   with tar.extractfile(entry)as source_file,p.open('rb')as local:
    while True:
     b=source_file.read(1024**2);other=local.read(len(b))if b else local.read(1);assert b==other,('REMOTE_RAW_MEMBER_MISMATCH',relative)
     if not b:break
     h.update(b)
   assert h.hexdigest()==before[relative]
 return before
def main(root):
 assert sys.platform.startswith('linux')and os.geteuid()==0,'REMOTE_ACTUAL_LINUX_HOST'
 lane=os.environ['PQM_EXECUTION_LANE'];install(lane,root);S.execution(os.environ['R2_EXECUTION_SHA']);S.owned(root)
 assert os.environ['FINAL_OUTCOME']=='success','ORIGINAL_POSTUPLOAD_FINAL_REQUIRED'
 ident=os.environ['ARTIFACT_ID'];assert ident.isdigit()
 def get(route):return json.loads(subprocess.check_output(['gh','api','--method','GET','repos/'+S.CFG['repository']+route]))
 meta=get('/actions/artifacts/'+ident);run=get('/actions/runs/'+os.environ['GITHUB_RUN_ID'])
 assert str(meta['workflow_run']['id'])==os.environ['GITHUB_RUN_ID'] and meta['workflow_run']['head_sha']==run['head_sha']==os.environ['GITHUB_SHA']
 assert run['head_branch']==S.CFG['branch']and run['run_attempt']==1 and meta['expired']is False
 assert meta['name']=='pqm-v334-'+lane+'-'+str(run['id'])+'-1'
 folder=root/'independent-remote';folder.mkdir(mode=0o700,exist_ok=False);file=folder/'artifact.zip'
 try:
  with file.open('xb')as out:subprocess.run(['gh','api','--method','GET','repos/'+S.CFG['repository']+'/actions/artifacts/'+ident+'/zip'],stdout=out,stderr=subprocess.PIPE,check=True,timeout=120)
  archive=Archive(file,meta,run);assert archive.receipt==S.load(root/'export-receipt.json')and archive.receipt['status']=='PASS'
  source=S.source(root/'source',posix=False);assert archive.j('SOURCE-PRE.json')==source
  # Check every raw member, including PNG/DOCX/binary children that the existing
  # Archive intentionally does not cache. Never accept manifest equality alone.
  before=compare_provider(file,root,archive)
  # A fresh process invokes full current predicates on exactly the bytes just
  # fetched from the provider; the original physical namespace stays available.
  verdict=S.validate(root);assert verdict['status']=='PASS'and verdict['owner']==S.current(root)
  after={p.relative_to(root/'evidence').as_posix():S.sha(p)for p in(root/'evidence').rglob('*')if p.is_file()};assert after==before,'REMOTE_READBACK_MUTATED_EVIDENCE'
  print(json.dumps({'status':'PASS_INDEPENDENT_PROVIDER_COMPLETE_SEMANTIC_READBACK','lane':lane,'owner':S.current(root),'artifact':meta['id'],'artifactDigest':meta['digest'],'manifestSHA256':archive.receipt['manifestSHA256'],'members':len(before),'executionSHA256':os.environ['R2_EXECUTION_SHA'],'moduleSHA256':S.sha(Path(__file__)),'freshProcessPID':os.getpid(),'source':source,'semanticVerdict':verdict,'originalEvidenceChanged':False,'newTestsExecuted':0,'twoLaneFinalCISuccess':'REQUIRES_POST_CI_UNION'},ensure_ascii=False))
 finally:
  # Only this task-owned duplicate provider transport envelope is temporary.
  assert folder.parent==root and folder.name=='independent-remote'and not folder.is_symlink()
  if file.exists():file.unlink()
  folder.rmdir()
if __name__=='__main__':main(Path(sys.argv[1]).resolve(strict=True))
