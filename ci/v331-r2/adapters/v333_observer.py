"""External observer, exact-source renderers and native authenticated HTTP."""
from pathlib import Path
import hashlib,json,re,sys
from playwright.sync_api import sync_playwright
def function(src,name):
 start=src.index('function '+name+'(');line=src[start:src.index('\n',start)]
 return line if line.endswith('}')else src[start:src.index('\n}',start)+2]
def observe(data,mapping,R,cookie):
 app=Path(mapping['app.js']).read_text('utf8');index=Path(mapping['index.html']).read_text('utf8');styles=list(dict.fromkeys(re.findall(r'<link[^>]+rel="stylesheet"[^>]+href="([^"?]+)',index)))
 common="const $=s=>document.querySelector(s),$$=s=>[...document.querySelectorAll(s)];const esc=v=>String(v??'').replace(/[&<>\"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','\"':'&quot;',\"'\":'&#39;'}[c]));\n"
 helpers='\n'.join(l for l in app.splitlines()if l.startswith(('const titleCaseWord=','const formatOfficerName=')))
 scripts=common+helpers+'\n'+'\n'.join(function(app,n)for n in ['displayDate','displayDateOnly','supplierEdrDatesHtml','validSupplierCardClassification','installSupplierCardClassification','decorateEdrMonitoringRows'])
 dialog=re.search(r'<dialog\b[^>]*id="supplierClassificationDialog".*?</dialog>',index,re.S)[0]
 auto={'subject_type':'legal_entity','residency':'UA','registration_country_name':'Україна','revision':3,'google_group_label':'Юридична особа · Україна','source':'automatic'}
 manual={**auto,'changed_officer_name':'ОЛЕНА КОВАЛЬЧУК','changed_by':'owned-independent','changed_at':'2026-12-25T14:15:16.123456+02:00','source':'manual'}
 payload={'automatic':auto,'manual':manual,'effective':manual,'history':[{'revision':i,'action':a,'old_value':auto,'new_value':manual,**{k:manual[k]for k in ['changed_officer_name','changed_by','changed_at']}}for i,a in enumerate(['set','change','cancel'],1)]}
 outcomes=[];errors=[];requests=[]
 from adapters.v333_browser_home import private_browser_environment
 with private_browser_environment(R)as browser_env,sync_playwright()as pw:
  browser=pw.chromium.launch(executable_path='/usr/bin/chromium',headless=True,env=browser_env,args=['--no-sandbox','--no-proxy-server','--disable-background-networking'])
  try:
   for theme in ['light','dark']:
    ctx=browser.new_context(viewport={'width':1536,'height':790},locale='uk-UA',timezone_id='Europe/Kyiv',device_scale_factor=1)
    ctx.route('**/*',lambda route:route.continue_()if route.request.url.startswith(data['url']+'/')else route.abort());name,value=cookie.split('=',1);ctx.add_cookies([{'name':name,'value':value,'url':data['url']}])
    page=ctx.new_page();page.on('pageerror',lambda e:errors.append(str(e)));page.goto(data['url'],wait_until='domcontentloaded');page.wait_for_function("document.documentElement.dataset.pqmBoot==='ready'",timeout=45000);page.evaluate('async()=>await PqmBoot.afterForeground()');page.evaluate('t=>PqmThemeUI.apply(t)',theme)
    page.wait_for_function("document.documentElement.dataset.pqmWinter==='on'&&document.querySelector('img.halloween-cat')?.naturalWidth>0")
    scene=page.evaluate("()=>({environment:document.documentElement.dataset.pqmEnvironment,theme:document.documentElement.dataset.theme,winter:document.documentElement.dataset.pqmWinter,cat:document.documentElement.dataset.pqmCat,countScene:document.querySelectorAll('#winter-landscape').length,countSnowman:document.querySelectorAll('#winter-snowman').length,countCatControl:document.querySelectorAll('#halloweenDecorationEnabled').length,countWinterControl:document.querySelectorAll('#pqmWinterEnabled').length,overflow:document.documentElement.scrollWidth>innerWidth})")
    assert scene['countScene']==scene['countSnowman']==scene['countCatControl']==scene['countWinterControl']==1 and not scene['overflow']and scene['theme']==theme,scene
    page.screenshot(path=str(R/('REG01-'+theme+'.png')))
    outcomes.append({'id':'REG01-seasonal-'+theme,'outcome':'PASS','actual':scene})
    body='<html lang="uk"><meta charset="utf-8"><body><button id="supplierClassificationBulkOpen" hidden></button><div id="supplierRegistryClassificationActions" hidden><button id="supplierRegistryClassificationBulkOpen"></button><input id="supplierRegistrySelectPage"></div><main id="owned"><h1>Незалежна UI-фікстура V33.3</h1><dl id="dates" class="supplier-profile-grid"></dl><table><tbody id="edrMonitoringBody"><tr data-edr-code="'+data['code']+'"><td data-edr-column="supplier_name">Власний постачальник</td></tr></tbody></table><section id="ownCard" class="supplier-profile-section manual-classification-profile"></section></main>'+dialog+'</body></html>'
    page.route('**/__own_v333_probe',lambda route:route.fulfill(status=200,content_type='text/html',body=body));page.goto(data['url']+'/__own_v333_probe')
    for n in dict.fromkeys(styles+['practical_acceptance.css']):
     if n in mapping:page.add_style_tag(content=Path(mapping[n]).read_text('utf8'))
    page.evaluate('t=>document.documentElement.dataset.theme=t',theme)
    setup="let currentMe={permissions:{'suppliers.read':true,'suppliers.classification':true}},uiData,calls=[];const API='/api',edrMonitoringSelected=new Set(),supplierRegistrySelectedCodes=new Set();const toast=()=>{},invalidateRegistryStats=()=>{},displayEdrStatus=v=>v,formatEdrTerminationDetails=()=>'',installSupplierCodeAction=()=>{},openSupplierProfile=()=>{};let statsSignature='',edrMonitoringItems=[];async function request(path,options){calls.push({path,method:options?.method||'GET'});if(path.startsWith('/api/supplier-classifications/'))return uiData;const r=await fetch(path,options);if(!r.ok)throw Error('NativeHTTP '+r.status);return r.json();}\n"
    page.add_script_tag(content=setup+scripts);page.add_script_tag(content=Path(mapping['supplier_classification_ui.js']).read_text('utf8'))
    actual=page.evaluate("""async args=>{uiData=args.payload;edrMonitoringItems=[{supplier_code:args.code,supplier_name:'ВЛАСНА ФІКСТУРА',google_sheet_group_label:'Юридична особа · Україна',classification_source:'manual',edr_status:'Зареєстровано'}];const r=await fetch('/api/supplier-profile/'+args.code);if(!r.ok)throw Error('NativeAPI '+r.status);const d=await r.json();document.querySelector('#dates').innerHTML=supplierEdrDatesHtml(d.edr_profile);decorateEdrMonitoringRows();installSupplierCardClassification(document.querySelector('#ownCard'),uiData,args.code,'ВЛАСНИЙ',()=>true);const row=document.querySelector('.v331-verification-date'),a=document.querySelector('.supplier-classification-action'),c=document.querySelector('.manual-classification-chip');return {HTTP:r.status,date:d.edr_profile.edr_checked_at,provenance:d.edr_profile.verification_source,label:row.querySelector('dt').innerText,tooltip:row.querySelector('dd').title,shown:row.querySelector('dd').innerText,author:document.querySelector('.supplier-classification-audit').innerText.split('\\n')[0],action:a.getBoundingClientRect().toJSON(),chip:c.getBoundingClientRect().toJSON(),parentGap:getComputedStyle(a.parentElement).gap,background:getComputedStyle(document.body).backgroundColor,color:getComputedStyle(document.body).color,payloadUnchanged:JSON.stringify(uiData)===JSON.stringify(args.payload)}}""",{'payload':payload,'code':data['code']})
    assert actual['date']==data['stamp']and actual['provenance']=='Prozorro qualification.date'and actual['date']in actual['tooltip']and actual['label']=='Дата актуалізації',actual
    assert actual['author']=='Олена КОВАЛЬЧУК'and actual['action']['x']<actual['chip']['x']and actual['action']['width']==26 and actual['payloadUnchanged'],actual
    page.screenshot(path=str(R/('REG02-03-07-'+theme+'.png')))
    page.locator('#ownCard [data-edit-supplier-classification]').click();page.locator('.supplier-classification-facts').wait_for();page.locator('#supplierClassificationBody details').evaluate('e=>e.open=true')
    actual['modalAuthor']=page.locator('.supplier-classification-manual small').first.inner_text();actual['history']=page.locator('#supplierClassificationBody details li').all_text_contents()
    assert actual['modalAuthor']=='Олена КОВАЛЬЧУК'and len(actual['history'])==3 and all('Олена КОВАЛЬЧУК'in v for v in actual['history']),actual
    actual['calls']=page.evaluate('calls');assert all(c['method']=='GET'for c in actual['calls'])
    page.locator('#supplierClassificationDialog').screenshot(path=str(R/('REG03-history-'+theme+'.png')))
    outcomes.append({'id':'actual-native-profile-'+theme,'outcome':'PASS','actual':actual});ctx.close()
  finally:browser.close()
 assert not errors,errors
 cards=[e for e in outcomes if e['id'].startswith('actual')];assert cards[0]['actual']['background']!=cards[1]['actual']['background']
 (R/'BROWSER-INDEPENDENT.json').write_text(json.dumps({'outcomes':outcomes,'errors':errors,'appSHA256':hashlib.sha256(Path(mapping['app.js']).read_bytes()).hexdigest(),'scope':'Actual full app REG01 smoke; exact original REG02/03/07 renderers with own controlled UI data and real authenticated EDR HTTP; not full business E2E'},ensure_ascii=False,indent=2)+'\n',encoding='utf8')
