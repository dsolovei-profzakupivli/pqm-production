"""Offline shipped UI; synthetic rows only, no personal data or business writes."""
from pathlib import Path
import os
import json,urllib.parse,copy
from datetime import datetime,timezone
from playwright.sync_api import sync_playwright
import argparse
from v329_ui_inputs_v2 import load_inputs
parser=argparse.ArgumentParser();parser.add_argument('--out',type=Path,required=True);parser.add_argument('--root',type=Path,default=Path(__file__).resolve().parents[1]);args=parser.parse_args()
env=load_inputs(args.root,args.out)
ns=env['ns'];out=env['OUT'];rows=[];errors=[];exports=[]
warning='Ознаки сканованої копії. Очікується оригінальний електронний документ'
frameworks=[{'framework':{'id':'000-f-'+str(i).zfill(2),'pretty_id':'UA-F-SYNTH-'+str(i),'title':'Синтетичний відбір '+str(i)},'selection_id':'000-f-'+str(i).zfill(2),'cpv_code':'00100000-0','agreement_id':'000-a-'+str(i),'source_status':'active','counts':{'total':0,'active':0,'suspended':0,'terminated':0}} for i in range(14)]
def route(r):
 u=urllib.parse.urlsplit(r.request.url);q=urllib.parse.parse_qs(u.query)
 if u.path=='/api/framework-registry/export-count':
  payload=r.request.post_data_json;f=payload.get('filters',{});items=frameworks[:1] if f.get('search')=='only-first' else frameworks;ids=payload.get('framework_ids',[])
  return r.fulfill(json={'export_count':len([x for x in items if not ids or x['selection_id'] in ids])})
 if u.path=='/api/framework-registry':
  items=frameworks[:1] if q.get('search')==['only-first'] else frameworks
  if q.get('direction')==['desc']:items=list(reversed(items))
  page=int(q.get('page',['1'])[0]);r.fulfill(json={'items':items[(page-1)*10:page*10],'pages':max(1,(len(items)+9)//10),'total':len(items),'bids_available':False});return
 if u.path=='/api/framework-registry/export.xlsx':
  exports.append({'method':r.request.method,'body':r.request.post_data_json if r.request.method=='POST' else None,'query':q});r.fulfill(body=b'SYNTHETIC DOWNLOAD',content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet');return
 if u.path=='/api/edr-monitoring':
  r.fulfill(json={'items':[{'supplier_code':'00000111','supplier_name':'Синтетичний постачальник','freshness':'fresh'},{'supplier_code':'00000222','supplier_name':'Синтетичний постачальник 2','freshness':'fresh'}],'total':2,'pages':1,'kpis':{},'edr_statuses':[]});return
 return env['route'](r)
def close(page):page.evaluate("document.querySelectorAll('dialog[open]').forEach(d=>d.close())")
with sync_playwright() as p:
 browser=p.chromium.launch(headless=True,executable_path=os.environ.get('PQM_CHROMIUM_EXECUTABLE') or p.chromium.executable_path)
 try:
  for role in ['admin','officer','viewer']:
   ns['role']=role;c=browser.new_context(viewport={'width':1536,'height':790},device_scale_factor=1.25,timezone_id='Europe/Kyiv',locale='uk-UA',accept_downloads=True,service_workers='block');c.route('**/*',route)
   page=c.new_page();page.on('pageerror',lambda e:errors.append(str(e)));page.goto('https://pqm-ui.local/',wait_until='load');page.wait_for_timeout(500)
   for dark in [False,True]:
    for winter in [False,True]:
     close(page);page.evaluate("x=>{document.documentElement.dataset.theme=x.dark?'dark':'light';const i=document.querySelector('#pqmWinterEnabled');i.checked=x.winter;i.dispatchEvent(new Event('change',{bubbles:true}));showModule('frameworks');selectedRegistryFrameworks.clear();frameworkPage=1;frameworkDirection='asc';document.querySelector('#frameworksSearch').value='';loadFrameworkAnalytics()}",{'dark':dark,'winter':winter})
     page.wait_for_function("document.querySelectorAll('#frameworksBody [data-registry-framework]').length===10")
     assert page.locator('#frameworksSelectPage').evaluate("n=>n.closest('th').dataset.columnKey")=='вибір'
     assert '14' in page.locator('#frameworksExportList').inner_text();assert page.locator('#frameworksExportSelected').is_hidden()
     page.wait_for_function('!frameworkCountPending')
     with page.expect_download():page.locator('#frameworksExportList').click()
     assert exports[-1]['method']=='GET'
     checks=page.locator('#frameworksBody [data-registry-framework]');checks.first.check();assert page.locator('#frameworksSelectPage').evaluate('n=>n.indeterminate')
     page.locator('#frameworksSelectPage').check();assert page.evaluate('selectedRegistryFrameworks.size')==10
     page.locator('#frameworksNext').click();page.wait_for_function("document.querySelectorAll('#frameworksBody [data-registry-framework]').length===4")
     assert not page.locator('#frameworksSelectPage').is_checked();page.locator('#frameworksBody [data-registry-framework]').last.check();assert page.evaluate('selectedRegistryFrameworks.size')==11
     page.locator('[data-framework-sort="cpv_code"]').click();page.wait_for_function("frameworkPage===1&&document.querySelectorAll('#frameworksBody [data-registry-framework]').length===10")
     assert page.evaluate('selectedRegistryFrameworks.size')==11
     page.locator('#frameworksSearch').fill('only-first');page.wait_for_function("document.querySelectorAll('#frameworksBody [data-registry-framework]').length===1")
     assert page.evaluate('selectedRegistryFrameworks.size')==11
     page.wait_for_function('!frameworkCountPending')
     with page.expect_download():page.locator('#frameworksExportList').click()
     assert exports[-1]['method']=='POST' and len(exports[-1]['body']['framework_ids'])==11 and exports[-1]['body']['filters']['search']=='only-first'
     page.evaluate("selectedRegistryFrameworks.clear();updateFrameworkRegistryExport()")
     page.wait_for_function('!frameworkCountPending')
     assert page.locator('#frameworksExportList').inner_text()=='Перелік відборів · 1'
     # Compare the exact original Clarity header/page semantics, now shared.
     page.evaluate("edrMonitoringItems=[{supplier_code:'00000111'},{supplier_code:'00000222'}];edrMonitoringTotal=2;edrMonitoringSelected.clear();edrMonitoringSelected.add('00000111');updateEdrMonitoringSelection()")
     assert page.locator('#edrMonitoringSelectPage').evaluate('n=>n.indeterminate')
     page.evaluate("const n=document.querySelector('#edrMonitoringSelectPage');n.checked=true;n.dispatchEvent(new Event('change',{bubbles:true}))")
     assert page.evaluate('edrMonitoringSelected.size')==2;assert page.locator('#edrMonitoringSelectPage').is_checked()
     for person_status in ['ok','error']:
      data={'checks':[{'key':'mvs_extract','label':'Витяг МВС','status':'ok','detail':'Synthetic.pdf'},{'key':'mvs_document_form','label':'Форма документа','status':'warning','detail':warning},{'key':'mvs_person','label':'ПІБ','status':person_status,'detail':'Синтетичний результат'}],'counts':{'ok':1,'warning':1,'error':int(person_status=='error')},'official_verification_url':'https://czo.gov.ua/verify'}
      page.evaluate('(data)=>renderDocumentCheck(data)',data)
      field=page.locator('[data-check-key="mvs_document_form"]');assert field.is_visible() and warning in field.inner_text();assert field.get_attribute('data-check-status')=='warning'
      assert field.evaluate("n=>getComputedStyle(n).borderLeftColor") == field.locator('.document-check-value').evaluate("n=>getComputedStyle(n).color")
      assert page.locator('#officialSignatureCheck').get_attribute('href')=='https://czo.gov.ua/verify'
      assert field.evaluate('n=>n.getBoundingClientRect().right<=innerWidth')
      if role=='admin' and winter and person_status=='ok':page.screenshot(path=str(out/('form-dark.png' if dark else 'form-light.png')))
      close(page)
     for detail in ['Недостатньо технічних ознак для визначення форми документа.','Виявлено текстовий шар; оригінальність документа та чинність КЕП цим не підтверджуються.']:
      page.evaluate('(detail)=>renderDocumentCheck({checks:[{key:"mvs_document_form",label:"Форма документа",status:"neutral",detail}],counts:{ok:0,warning:0,error:0},official_verification_url:"https://czo.gov.ua/verify"})',detail)
      field=page.locator('[data-check-key="mvs_document_form"]');assert field.is_visible() and field.get_attribute('data-check-status')=='neutral';assert detail in field.inner_text();close(page)
     rows.append({'role':role,'dark':dark,'winter':winter,'status':'PASS','cases':['filtered all download','row/header selection','pagination','sorting','filters preserve selection','selected payload','clear/no selection','Clarity parity','scan warning independent of name','CZO link']})
   c.close();print(role+': UI matrix PASS',flush=True)
  assert not errors,errors
  assert not [r for r in ns['requests'] if r['method']!='GET'],'Unexpected business mutation'
 finally:browser.close()
(out/'targeted-ui.json').write_text(json.dumps({'status':'PASS','rows':rows,'errors':errors,'exports':exports,'viewport':[1536,790],'dpr':1.25,'browser':browser.version},ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
print('Targeted UI: 12 matrices PASS; no browser errors')
