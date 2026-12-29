"""Exact V33.3 origin archive, full byte closure; never whole failed CI PASS."""
from pathlib import Path,PurePosixPath
import hashlib,json,tarfile,zipfile
def sha(path):
 h=hashlib.sha256()
 with Path(path).open('rb')as f:
  for b in iter(lambda:f.read(1048576),b''):h.update(b)
 return h.hexdigest()
class Archive:
 def __init__(self,path,meta,run):
  assert meta['expired']is False and meta['workflow_run']['id']==run['id']and meta['workflow_run']['head_sha']==run['head_sha']and meta['digest']=='sha256:'+sha(path),'ORIGIN_PROVIDER_BINDING'
  self.files={};self.raw={};self.directories=[]
  with zipfile.ZipFile(path)as z:
   assert len(z.namelist())==3 and set(z.namelist())=={'evidence.tar.gz','evidence.tar.gz.sha256','export-receipt.json'}
   self.receipt=json.loads(z.read('export-receipt.json'));h=hashlib.sha256()
   with z.open('evidence.tar.gz')as s:
    for b in iter(lambda:s.read(1048576),b''):h.update(b)
   assert h.hexdigest()==self.receipt['archiveSHA256']and z.read('evidence.tar.gz.sha256').decode().split()==[h.hexdigest(),'evidence.tar.gz']
   with z.open('evidence.tar.gz')as s,tarfile.open(fileobj=s,mode='r|gz')as tar:
    for m in tar:
     p=PurePosixPath(m.name);assert not p.is_absolute()and '..'not in p.parts and p.parts[0]=='evidence'and not m.issym()and not m.islnk()
     if m.isdir():self.directories.append(m.name);continue
     assert m.isfile()and m.name not in self.files;h=hashlib.sha256();parts=[];size=0;capture=m.size<=16*1024**2 and m.name.endswith(('.json','.jsonl','.log','.sha256'))
     with tar.extractfile(m)as f:
      for b in iter(lambda:f.read(1048576),b''):size+=len(b);h.update(b);parts.append(b)if capture else None
     assert size==m.size;self.files[m.name]={'bytes':size,'sha256':h.hexdigest()}
     if capture:self.raw[m.name]=b''.join(parts)
  manifest=self.j('MANIFEST.json');rows=manifest['files'];wanted={'evidence/'+r['path']:r for r in rows}
  assert manifest['owner']==self.receipt['owner']and len(wanted)==len(rows)==self.receipt['members']
  assert set(self.files)==set(wanted)|{'evidence/MANIFEST.json','evidence/SEAL.sha256'}and self.files['evidence/MANIFEST.json']['sha256']==self.receipt['manifestSHA256']and self.raw['evidence/SEAL.sha256'].decode().split()==[self.receipt['manifestSHA256'],'MANIFEST.json']
  for n,r in wanted.items():assert self.files[n]=={'bytes':r['bytes'],'sha256':r['sha256']}
 def j(self,n):return json.loads(self.raw['evidence/'+n])
 def stage(self,root,prefixes,png=False):
  root=Path(root).resolve()
  for n in self.directories:
   if any(n.startswith('evidence/'+p)for p in prefixes):
    d=root/n.removeprefix('evidence/');assert d.resolve().is_relative_to(root);d.mkdir(parents=True,exist_ok=True)
  for n,b in self.raw.items():
   if any(n.startswith('evidence/'+p)for p in prefixes):
    p=root/n.removeprefix('evidence/');assert p.resolve().is_relative_to(root);p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(b)
  if png:
   raise AssertionError('PNG_BYTES_MUST_BE_STREAMED_FROM_ORIGINAL_VERIFIED_ARCHIVE')
