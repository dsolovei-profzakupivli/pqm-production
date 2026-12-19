"""Exact historical execution closure, confined to old runner's private directory."""
import base64,hashlib,json,os,subprocess,sys,zipfile,importlib.util,shutil
from pathlib import Path
INFRA=Path(__file__).resolve().parents[1]
PIN='c11377f4779e2a5d693a9a2407ee25998220416e01d549f865f50e62bbab27ac'
def sha(b):return hashlib.sha256(b).hexdigest()
def hydrate(target,source=INFRA):
 target=Path(target).resolve();source=Path(source).resolve()
 if target==source or not target.name.startswith('pqm-integrated-messages-v1-'):raise AssertionError('Historical isolation boundary')
 raw=(source/'validation/fixtures/v329_messages_execution_closure_v2.json').read_bytes()
 assert sha(raw)==PIN,'Historical closure pin mismatch'
 data=json.loads(raw)
 assert data['referenceCommit']=='86ea864399869e77a4b1f841098e01e04c5a5e74'and data['referenceTree']=='fe9e2000919923a6442f75da422a5217a17325c8'
 sys.path.insert(0,str(source))
 from validation.v329_historical_closure_v1 import install
 install(source)
 from validation.v32_historical_blobs import HistoricalBlobs
 h=HistoricalBlobs()
 for name,entry in data['entries'].items():
  p=(target/name).resolve();p.relative_to(target)
  reference=entry.get('reference',{})
  if 'file'in reference:b=(source/reference['file']).read_bytes()
  elif reference.get('historicalReader'):b=h.read(source,name,entry['oid'])
  elif 'archive'in reference:
   archive=source/reference['archive'];assert sha(archive.read_bytes())==reference['archiveSHA256']
   with zipfile.ZipFile(archive)as z:b=z.read(reference['member'])
  else:b=base64.b64decode(entry['base64'],validate=True)
  assert sha(b)==entry['sha256']and len(b)==entry['size']and hashlib.sha1(b'blob '+str(len(b)).encode()+b'\0'+b).hexdigest()==entry['oid'],name
  p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(b)
 assert not(source/'protocol_pdf.py').exists(),'Current runtime must stay converter-free'
 print('HISTORICAL EXECUTION CLOSURE: 113 exact sources; private old runtime only',flush=True)

def main():
 native=subprocess.run;native_copy=shutil.copytree;old_cwd=Path.cwd()
 def copytree(source,target,symlinks=False,ignore=None,copy_function=shutil.copy2,ignore_dangling_symlinks=False,dirs_exist_ok=False):
  def excluded(folder,names):return set(ignore(folder,names)if ignore else())|({'node_modules'}&set(names))
  return native_copy(source,target,symlinks,excluded,copy_function,ignore_dangling_symlinks,dirs_exist_ok)
 shutil.copytree=copytree
 if sys.argv[1:2]==['--inner']:
  tree=Path(sys.argv[2]).resolve();file=tree/'validation/run_integrated_messages_v1_integrity.py'
  def run(command,*args,**kwargs):
   if '-m'in command and'unittest'in command:
    hydrate(kwargs['cwd'])
   return native(command,*args,**kwargs)
 else:
  file=INFRA/'validation/run_messages_integrated_v1_history_addendum.py'
  sys.path.insert(0,str(INFRA/'validation'))
  os.chdir(INFRA)
  def run(command,*args,**kwargs):
   if any(str(x).replace('\\','/').endswith('validation/run_integrated_messages_v1_integrity.py')for x in command):
    command=[sys.executable,'-B',str(Path(__file__).resolve()),'--inner',str(kwargs['cwd'])]
   return native(command,*args,**kwargs)
 subprocess.run=run
 try:
  scope={'__name__':'_v329_exact_historical_runner','__file__':str(file)}
  exec(compile(file.read_bytes(),str(file),'exec'),scope)
  return scope['main']()
 finally:subprocess.run=native;shutil.copytree=native_copy;os.chdir(old_cwd)
if __name__=='__main__':raise SystemExit(main())
