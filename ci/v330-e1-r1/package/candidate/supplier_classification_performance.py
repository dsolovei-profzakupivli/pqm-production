"""Addressed browser verification using the genuine isolated HTTP fixture."""
from pathlib import Path
import argparse,base64,json,os,sys
from playwright.sync_api import sync_playwright
from test_supplier_classification_http import SupplierClassificationHttpTests as Fixture
p=argparse.ArgumentParser();p.add_argument('--out',type=Path,required=True);a=p.parse_args();a.out.mkdir(parents=True,exist_ok=False)
checks=[];errors=[]
def check(value,label):
 checks.append({'check':label,'result':'PASS'if value else'FAIL'});assert value,label
started=False
try:
 Fixture.setUpClass();started=True;origin='http://127.0.0.1:'+str(Fixture.port)
 auth='Basic '+base64.b64encode(('fixture.admin:'+Fixture.password).encode()).decode()
 with sync_playwright()as play:
  binary=os.environ.get('PQM_CHROMIUM_EXECUTABLE')
  local=Path('C:/Users/User/AppData/Local/ms-playwright/chromium-1228/chrome-win64/chrome.exe')
  if not binary and os.name=='nt'and local.is_file():binary=str(local)
  browser=play.chromium.launch(**({'executable_path':binary}if binary else{}))
  try:
   for theme in ['light','dark']:
    context=browser.new_context(viewport={'width':1536,'height':790},device_scale_factor=1,locale='uk-UA',timezone_id='Europe/Kyiv',extra_http_headers={'Authorization':auth},service_workers='block')
    context.route('**/*',lambda r:r.continue_()if r.request.url.startswith(origin+'/')or r.request.url.startswith('data:')else r.abort())
    page=context.new_page();page.on('pageerror',lambda e:errors.append(str(e)));page.on('dialog',lambda d:d.accept());page.goto(origin)
    page.wait_for_function("document.documentElement.dataset.pqmBoot==='ready'&&document.documentElement.dataset.pqmThemeReady==='true'&&typeof currentMe!=='undefined'&&!!currentMe")
    page.wait_for_function("!!document.querySelector('#personalThemeStyles')?.sheet");page.evaluate('(t)=>PqmThemeUI.apply(t)',theme)
    for code in ['00135390','0012345678','DE-0009','99990000']:
     page.evaluate('(c)=>openSupplierProfile(c)',code);page.wait_for_function("c=>document.querySelector('.manual-classification-profile')?.dataset.supplierCode===c&&document.querySelector('.manual-classification-profile')?.dataset.classificationState==='ready'",arg=code)
     _,expected=Fixture.request('/api/supplier-classifications/'+code)
     presentation=page.evaluate('(v)=>({a:PqmSupplierClassification.compact(v.automatic),e:PqmSupplierClassification.compact(v.effective)})',expected)
     text=page.locator('.manual-classification-profile').inner_text();check(presentation['a']in text and presentation['e']in text,theme+' actual card result '+code)
     page.locator('[data-edit-supplier-classification]').click();page.locator('#supplierClassificationBody .supplier-classification-facts').wait_for()
     text=page.locator('#supplierClassificationBody').inner_text();check(presentation['a']in text and presentation['e']in text,theme+' actual modal agrees '+code)
     page.locator('#supplierClassificationDialog button[value=close]').first.click()
    code='12345678';page.evaluate('(c)=>openSupplierProfile(c)',code);page.locator('.supplier-note-toggle').click();note=page.locator('#supplierProfileNote');note.fill('НЕЗБЕРЕЖЕНА СИНТЕТИЧНА ПРИМІТКА')
    page.evaluate("window.originalCardNode=document.querySelector('.supplier-profile-overview');window.originalNoteNode=document.querySelector('#supplierProfileNote')")
    for operation,subject in [('set','branch'),('change','association'),('cancel',None)]:
     page.locator('[data-edit-supplier-classification]').click();page.locator('#supplierClassificationBody .supplier-classification-facts').wait_for()
     if operation=='cancel':button=page.locator('#supplierClassificationCancel')
     else:page.locator('#supplierClassificationBody select[name=subject]').select_option(subject);button=page.locator('#supplierClassificationSave')
     with page.expect_response(lambda r:'/api/suppliers/'+code+'/classification'in r.url and r.request.method=='POST')as saved:button.click()
     response=saved.value;body=response.json();check(response.status==200,theme+' genuine browser '+operation)
     revision=body['classification']['effective']['revision'];page.wait_for_function("r=>document.querySelector('.manual-classification-profile')?.dataset.classificationRevision===String(r)",arg=revision)
     expected=page.evaluate('(v)=>PqmSupplierClassification.compact(v.effective)',body['classification']);check(expected in page.locator('.manual-classification-profile').inner_text(),theme+' response.classification applied '+operation)
     check(note.input_value()=='НЕЗБЕРЕЖЕНА СИНТЕТИЧНА ПРИМІТКА'and page.evaluate("window.originalCardNode===document.querySelector('.supplier-profile-overview')&&window.originalNoteNode===document.querySelector('#supplierProfileNote')"),theme+' notes and DOM preserved '+operation)
    geometry=page.evaluate("()=>{const o=document.querySelector('.supplier-profile-overview');return{count:o.children.length,heights:[...o.children].map(x=>x.getBoundingClientRect().height),widths:[...o.children].map(x=>x.getBoundingClientRect().width)}}")
    check(geometry['count']==3 and max(geometry['heights'])==min(geometry['heights']),theme+' three equal existing cards')
    w=geometry['widths'];check(abs(w[0]/w[1]-.75)<.01 and abs(w[2]/w[1]-.75)<.01,theme+' proportions retained')
    check(page.locator('#supplierProfileBody>.supplier-classification-action').count()==0,theme+' no duplicated strip')
    page.locator('#supplierProfileDialog').screenshot(path=str(a.out/(theme+'-supplier-card.png')));context.close()
  finally:browser.close()
 check(not errors,'no browser page errors')
finally:
 if started:Fixture.tearDownClass()
 (a.out/'results.json').write_text(json.dumps({'checks':checks,'pageErrors':errors,'PASS':sum(x['result']=='PASS'for x in checks),'FAIL':sum(x['result']=='FAIL'for x in checks),'positiveResponsesSynthesized':False,'externalRequests':0},ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
 print(json.dumps({'PASS':sum(x['result']=='PASS'for x in checks),'FAIL':sum(x['result']=='FAIL'for x in checks)}))
