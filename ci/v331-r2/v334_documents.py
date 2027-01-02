"""Four synthetic-only real HTTP document consumers; no captured working inputs."""
from pathlib import Path
from io import BytesIO
from zipfile import ZipFile
import hashlib,json,os,shutil,stat
import r2_runtime as R
from v334_reg08_common import H,load,sha,module
IDS=['AMCU.saved-full-short-forms.HTTP-DOCX','application.manual-nominative.HTTP-DOCX','NAZK.saved-manager-genitive.HTTP-DOCX','P49.2.saved-customer-RZ.HTTP-DOCX']
EXPECTED=[['ПЕРЕВІРЕНО full genitive','ПЕРЕВІРЕНО full accusative','ПЕРЕВІРЕНО short genitive','ПЕРЕВІРЕНО short accusative'],['ПЕРЕВІРЕНО full nominative'],['ВЛАСНЕ НАЗК КЕРІВНИК full genitive'],['ВЛАСНЕ ЗАМОВНИК full genitive','ВЛАСНЕ ЗАМОВНИК full accusative']]
FILES=['HTTP-AMCU.docx','HTTP-APPLICATION.docx','OWN-NAZK.docx','OWN-P49-2.docx']
def inputs(S):
 import template_runtime
 manifest=load(H/'reg0814/documents/manifest.json');installed=[]
 assert manifest['workingTemplatesUsed'] is False and manifest['source']==R.CFG['frozenSource']
 for row in manifest['fixtures']:
  original=H/'reg0814/documents'/(row['key']+'.docx');assert sha(original)==row['sha256'] and original.stat().st_size==row['bytes']
  target=Path(S.TEMPLATES[row['key']]) if row['key']in S.TEMPLATES else template_runtime.template_path(row['key'])
  assert target.resolve().is_relative_to(Path(S.DB_PATH).parent.resolve()),'REG08_SYNTHETIC_TEMPLATE_ROOT'
  target.parent.mkdir(parents=True,exist_ok=True)
  if target.exists() or target.is_symlink():
   current=target.lstat()
   assert not target.is_symlink() and stat.S_ISREG(current.st_mode) and current.st_nlink==1,'REG08_SYNTHETIC_TEMPLATE_FILE'
   if os.name=='posix':assert current.st_uid==os.geteuid(),'REG08_SYNTHETIC_TEMPLATE_OWNER'
   target.chmod(0o600)
  shutil.copyfile(original,target);installed.append({'key':row['key'],'sha256':sha(target)})
  if row['key']=='application_protocol':os.environ['PQM_APPLICATION_PROTOCOL_TEMPLATE']=str(target)
 return installed
def run(S,f,client,out):
 import declension_store as ds
 installed=inputs(S);checks=[]
 def check(id,ok):
  checks.append({'id':id,'status':'PASS'if ok else'FAIL'});R.save(out/'DOCUMENT-PARTIAL.json',checks);assert ok,id
 def call(path,method='GET',payload=None,expected=200):
  status,value=client(path,method,payload);check('HTTP '+method+' '+path+' '+str(expected),status==expected);return value
 control=module('reg08_amcu_app_consumer',H/'reg0814/document_amcu_application.py')
 ctx=control.accepted_amcu_application(S,f,call,out,check,ds,lambda n,d:R.save(out/n,d))
 extra=module('reg08_additional_doc_consumers',H/'reg0814/docx_extra.py')
 extra.run({'S':S,'f':f,'call':call,'R':out,'check':check,'ds':ds,**ctx})
 cases=[]
 for id,name,wanted in zip(IDS,FILES,EXPECTED):
  file=out/name;assert file.is_file()
  raw=file.read_bytes();text=xml(raw)
  assert '{{'not in text and all(value in text for value in wanted),('REG08_DOCUMENT_SAVED_FORMS',id)
  cases.append({'id':id,'status':'PASS','file':name,'sha256':sha(file),'bytes':len(raw),'expectedSavedForms':wanted})
 return {'status':'PASS','cases':cases,'checks':checks,'inputFixtures':installed,'source':R.CFG['frozenSource'],'mode':f.MODE,'workingTemplateAcceptance':False}
def xml(raw):
 from lxml import etree
 with ZipFile(BytesIO(raw))as z:
  assert z.testzip()is None
  texts=[]
  for n in z.namelist():
   if n.endswith(('.xml','.rels')):
    node=etree.fromstring(z.read(n))
    if n.startswith('word/')and n.endswith('.xml'):texts.append(''.join(node.itertext()))
  return '\n'.join(texts)
def verify(folder,data,events,mode):
 folder=Path(folder);assert data['status']=='PASS' and data['source']==R.CFG['frozenSource'] and data['mode']==mode and data['workingTemplateAcceptance']is False
 assert [r['id']for r in data['cases']]==IDS and len(data['inputFixtures'])==4
 expected=load(H/'reg0814/documents/manifest.json')['fixtures'];assert {r['key']:r['sha256']for r in data['inputFixtures']}=={r['key']:r['sha256']for r in expected}
 assert data['checks'] and all(r['status']=='PASS'for r in data['checks'])
 for r,name,wanted in zip(data['cases'],FILES,EXPECTED):
  p=folder/name;assert r['status']=='PASS' and r['file']==name and sha(p)==r['sha256'] and p.stat().st_size==r['bytes'] and r['expectedSavedForms']==wanted
  text=xml(p.read_bytes());assert '{{'not in text and all(x in text for x in wanted)
 routes=['/documents/amcu-exclusion-protocol','/api/protocol/generate','/documents/nazk-supplier-request','/api/violation-reports/own-reg08-report/protocol/generate']
 for route in routes:assert any(e['method']=='POST'and e['path'].endswith(route)and e['status']in(200,201)for e in events),'REG08_DOCUMENT_REAL_HTTP_CREATE'
 for row in data['cases']:
  assert any(e.get('method')=='GET'and e.get('status')==200 and e.get('downloadSHA256')==row['sha256']for e in events),'REG08_REAL_DOWNLOAD_BYTES'
 assert any(e['path'].startswith('/api/declensions/records/')and e['method']=='PATCH'and e['status']==200 for e in events),'REG08_DOCUMENT_CONFIRMED_FORMS'
 return {'group':'document-consumer-synthetic','mode':mode,'actualCount':4,'actualOrderedIDs':IDS,'workingTemplateAcceptance':False}
