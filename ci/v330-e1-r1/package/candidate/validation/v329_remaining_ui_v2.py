"""Addressed shipped-UI matrix; all responses synthetic; external network denied."""
from pathlib import Path
import os
import json,copy,urllib.parse,os,hashlib
from playwright.sync_api import sync_playwright
import argparse
from v329_ui_inputs_v2 import load_inputs
parser=argparse.ArgumentParser();parser.add_argument('--out',type=Path,required=True);parser.add_argument('--root',type=Path,default=Path(__file__).resolve().parents[1]);args=parser.parse_args()
env=load_inputs(args.root,args.out)
ns=env['ns'];out=env['OUT'];results=[];errors=[];requests=[]
source_hashes={name:hashlib.sha256((env['ROOT']/name).read_bytes()).hexdigest() for name in ['app.js','queue_statistics_ui.js','pqm-public-assets.json']}
identity=ns['identity']
def me(role):
 data=identity(role);data['permissions'].update({'declension.manage':role!='viewer','tasks.identity.correct':role=='admin','tasks.identity.audit':role=='admin'});return data
ns['identity']=me
APP={'id':'SYNTH-ROW','supplier_name':'SYNTHETIC SELECTABLE NAME','supplier_code':'00000123','pretty_id':'UA-F-2021-02-15-000002-a','framework_title':'Синтетичний відбір','decision':'Очікує рішення','date_published':'2026-12-11T10:00:00+02:00','documents':[]}
task=copy.deepcopy(ns['AMCU']);task.update(task_type='nazk_check',status='completed',version=3,task_person_is_current=True,current_manager={'id':1,'manager_name':'СИНТЕТИЧНА ОСОБА','manager_tax_id':''},nazk_current_state={'result':'confirmed','manager_name':'СИНТЕТИЧНА ОСОБА'},nazk_records=[],source_context={},identity_edit_context={'manager_id':1,'value':'','source':'Ручне уточнення'},qualification_summary={'current':{'active':1,'inactive':0},'coverage':{},'residual':{}})
docs=[copy.deepcopy(ns['DOC_NEW']),copy.deepcopy(ns['DOC_OLD'])]
for i,d in enumerate(docs):
 d['filename']='SYNTHETIC-'+str(i)+'.docx';d['display_filename']='Поточний запит до НАЗК.docx' if i==0 else 'Попередній запит до НАЗК.docx'
for key in ['officer_decision','basis_items','protocol_number','protocol_date']:task.pop(key,None)
task['source_context']={'person_name':'СИНТЕТИЧНА ОСОБА'}
task['nazk_evidence']={'id':1,'manager_id':1,'person_name':'СИНТЕТИЧНА ОСОБА','manager_name':'СИНТЕТИЧНА ОСОБА','result':'confirmed','workflow_status':'completed','person_rnokpp':'','registry_records':[]}
task['result_summary']={'label':'НАЗК · Підтверджено'}
task['document_generation']={'authority_request':{'documents':docs,'ready':True,'errors':[]},'documents':[{**docs[0],'document_type':'nazk_supplier_request','filename':'SYNTHETIC-SUPPLIER.docx','display_filename':'Запит постачальнику.docx'}],'can_manage':True}

ns['SUPPLIER']['application_history_groups']=[{'framework_pretty_id':'UA-F-2021-02-15-000002-a','framework_title':'Синтетичний відбір','dk_code':'00100000-0','marketplace_url':'https://my.zakupivli.pro/synthetic','current_qualification':{'id':'q','status':'active'}}]
ns['CLASSIFICATION']['effective'].update(supplier_type_compact='ЮО · US',registration_country_name='Сполучені Штати Америки')
ns['SUPPLIER']['supplier_classification']=copy.deepcopy(ns['CLASSIFICATION'])
STAT_ROWS=[{'review_officer':name,'protocol_officer':'СИНТЕТИЧНА УО','protocol_card_officer_key':'name:synthetic','status':status,'total':count,'reviewed':reviewed,'category':'Категорія','dk_code':'00100000-0','entity_type':'legal_entity'} for name,status,count,reviewed in [('СИНТЕТИЧНА УО','active',2,2),('Не визначено','active',1,1),('Ще не розглянуто','pending',2,0)]]

def route(r):
 u=urllib.parse.urlsplit(r.request.url)
 if u.path.startswith('/api/'):requests.append({'method':r.request.method,'path':u.path})
 if u.path=='/api/uo-work-queue':
  q=urllib.parse.parse_qs(u.query)
  if q.get('summary')==['application-statistics']:
   items=[row for row in STAT_ROWS if not q.get('review_officer') or row['review_officer']==q['review_officer'][0]]
   total=sum(r['total'] for r in items);active=sum(r['total'] for r in items if r['status']=='active');pending=total-active
   return r.fulfill(json={'items':items,'totals':{'total':total,'active':active,'pending':pending,'unsuccessful':0},'kpi_totals':{'total':total,'active':active,'pending':pending,'unsuccessful':0},'filter_options':{'review_officer':[x['review_officer'] for x in STAT_ROWS],'protocol_officer_choices':[],'category':['Категорія'],'dk_code':['00100000-0']},'trend':[],'diagnostics':{}})
  if q.get('summary')==['review-progress']:return r.fulfill(json={'items':[]})
  result=copy.deepcopy(ns['QUEUE']);result['qualification_summary'].update(total=0,officers=[],categories=[]);return r.fulfill(json=result)
 if u.path=='/api/applications':return r.fulfill(json={'items':[APP],'page':1,'pages':1,'total':1})
 if u.path=='/api/stats':return r.fulfill(json={'applications':1,'suppliers':1,'pending':1,'decision_undefined':1,'marketplace_empty':0,'officers':[]})
 if u.path=='/api/operational-tasks/'+'a'*32:
  item=copy.deepcopy(task);item['identity_correction_allowed']=ns['role']=='admin';item['identity_audit_allowed']=ns['role']=='admin';item['document_generation']['can_manage']=ns['role']!='viewer';return r.fulfill(json=item)
 return env['route'](r)
def close(page):page.evaluate("document.querySelectorAll('dialog[open]').forEach(d=>d.close())")
def drag_text(page,selector):
 loc=page.locator(selector);loc.scroll_into_view_if_needed()
 geometry=loc.evaluate(r"""node=>{
  const rect=r=>({x:r.x,y:r.y,width:r.width,height:r.height,right:r.right});
  const lines=[],walker=document.createTreeWalker(node,NodeFilter.SHOW_TEXT);
  while(walker.nextNode()){
   const text=walker.currentNode;if(!text.textContent.trim())continue;
   const range=document.createRange();range.selectNodeContents(text);
   for(const r of range.getClientRects())if(r.width>0&&r.height>0)lines.push(rect(r));
  }
  lines.sort((a,b)=>a.y-b.y||a.x-b.x);const intervals=[];
  for(const r of lines){
   const y=r.y+r.height/2;let start=null;
   for(let x=Math.max(0,r.x+1);x<=Math.min(innerWidth-1,r.right-1);x+=1){
    const hit=document.elementFromPoint(x,y),safe=hit&&(hit===node||node.contains(hit))&&!hit.closest('button,a,input,select,textarea');
    if(safe&&start===null)start=x;
    if(start!==null&&(!safe||x+1>r.right-1)){
     const right=safe?x:x-1;if(right-start>8)intervals.push({x:start,right,y,width:right-start});start=null;
    }
   }
  }
  const line=intervals.find(r=>r.width>=32)||intervals[0];
  const points=line?{start:{x:line.x+1,y:line.y},end:{x:Math.min(line.right-1,line.x+130),y:line.y}}:null;
  const target=p=>{const e=p&&document.elementFromPoint(p.x,p.y);return e?{tag:e.tagName,id:e.id,class:e.className}:null};
  const style=getComputedStyle(node);
  return {box:rect(node.getBoundingClientRect()),lines,intervals,points,startTarget:target(points?.start),endTarget:target(points?.end),userSelect:style.userSelect,font:style.font,lineHeight:style.lineHeight};
 }""")
 assert geometry['points'],(selector,geometry)
 points=geometry['points'];page.evaluate('window.getSelection().removeAllRanges()')
 page.mouse.move(**points['start']);page.mouse.down();page.mouse.move(**points['end'],steps=16);page.mouse.up()
 value=page.evaluate('window.getSelection().toString()')
 (out/'native-selection-latest.json').write_text(json.dumps({'selector':selector,'geometry':geometry,'nativeSelection':value},ensure_ascii=False,indent=2),encoding='utf-8')
 assert len(value)>3,(selector,value,geometry)
 page.keyboard.press('Control+c');assert page.evaluate('navigator.clipboard.readText()')==value
 page.mouse.click((points['start']['x']+points['end']['x'])/2,points['start']['y'],button='right');page.keyboard.press('Escape')
 assert page.evaluate('window.getSelection().toString()')==value
 return value
with sync_playwright() as p:
 browser=p.chromium.launch(headless=True,executable_path=os.environ.get('PQM_CHROMIUM_EXECUTABLE') or p.chromium.executable_path)
 try:
  for role in os.environ.get('PQM_UI_ROLES','admin,officer,viewer').split(','):
   ns['role']=role;c=browser.new_context(viewport={'width':1536,'height':790},device_scale_factor=1.25,timezone_id='Europe/Kyiv',locale='uk-UA',service_workers='block',permissions=['clipboard-read','clipboard-write']);c.route('**/*',route)
   page=c.new_page();page.on('pageerror',lambda e:errors.append(str(e)));page.goto('https://pqm-ui.local/',wait_until='load');page.wait_for_timeout(600);page.evaluate('authReady');page.wait_for_timeout(200)
   for dark in [False,True]:
    for winter in [False,True]:
     close(page);page.evaluate("x=>{document.documentElement.dataset.theme=x.dark?'dark':'light';const w=document.querySelector('#pqmWinterEnabled');w.checked=x.winter;w.dispatchEvent(new Event('change',{bubbles:true}));showModule('applications');profile().kpis=kpiDefinitions.map(([key])=>key);profile().columns=columns.map(c=>({...c,visible:['select','number','participant','edrpou','qualificationId','decision'].includes(c.key)}));render()}",{'dark':dark,'winter':winter})
     page.wait_for_function("document.querySelector('#applicationsTable [data-column-key=participant] .cell-main')")
     before=page.evaluate('({activeRow,selected:[...selected],cols:JSON.stringify(profile().columns),sortKey,sortDirection})')

     try:drag_text(page,'#applicationsTable tbody [data-column-key="participant"] .cell-main')
     except Exception:
      page.screenshot(path=str(out/'failure.png'));(out/'partial-ui.json').write_text(json.dumps({'results':results,'role':role,'dark':dark,'winter':winter,'state':page.evaluate('({module:activeModule,visible:[...document.querySelectorAll("main>section")].map(n=>({id:n.id,hidden:n.hidden})),auth:currentMe?.role})'),'errors':errors},ensure_ascii=False,indent=2),encoding='utf-8');raise
     assert before==page.evaluate('({activeRow,selected:[...selected],cols:JSON.stringify(profile().columns),sortKey,sortDirection})')
     page.evaluate('window.getSelection().removeAllRanges()')
     # Zero-valued marketplace card remains active by mouse and keyboard; other axes survive.
     page.evaluate("filterSelections.status.clear();filterSelections.status.add('Допущено');filterSelections.marketplace.clear();page=3;updateApplicationFilterStyles()")
     card=page.locator('[data-kpi-card="marketplace_empty"]');card.click();page.wait_for_function("filterSelections.marketplace.has('__empty__')&&page===1")
     assert page.evaluate("filterSelections.status.has('Допущено')")
     assert card.get_attribute('aria-pressed')=='true';assert 'active' in card.get_attribute('class')
     card.focus();page.keyboard.press('Space');page.wait_for_function('filterSelections.marketplace.size===0')
     card.focus();page.keyboard.press('Enter');page.wait_for_function("filterSelections.marketplace.has('__empty__')")
     styles=card.evaluate("n=>{const s=getComputedStyle(n);return {background:s.backgroundColor,color:s.color,border:s.borderColor,outline:s.outlineColor}}")
     assert styles['background']!='rgba(0, 0, 0, 0)'
     # History has normal text selection and stable column preferences.
     page.evaluate("showModule('history');historyItems=[{id:'synthetic-history',supplier_name:'SYNTHETIC HISTORY SELECTABLE',supplier_code:'00000123',date_published:'2026-12-11',documents:[]}];renderHistoryTable()")
     hist=page.evaluate('JSON.stringify(historyColumns)');drag_text(page,'#historyRows [data-history-column="supplier"]');assert hist==page.evaluate('JSON.stringify(historyColumns)')
     close(page);page.evaluate('window.getSelection().removeAllRanges()')
     page.evaluate("async()=>{showModule('workQueue');await openWorkQueueView();document.querySelector('#queueStatisticsReset').click()}")
     page.wait_for_function("document.querySelectorAll('#queueStatisticsRows tr').length===3")
     assert page.locator('#queueQualificationCards').inner_text()=='Поточних заявок немає'
     page.evaluate("if(document.querySelector('#queueStatisticsCard').hidden)document.querySelector('#queueStatisticsVisibility').click();for(const key of ['table','distribution']){const input=document.querySelector('[data-queue-display='+key+']');input.checked=true;input.dispatchEvent(new Event('change',{bubbles:true}))};const group=document.querySelector('#queueStatisticsGroup');group.value='review_officer';group.dispatchEvent(new Event('change',{bubbles:true}));const distribution=document.querySelector('#queueDistributionGroup');distribution.value='review_officer';distribution.dispatchEvent(new Event('change',{bubbles:true}))")
     assert 'Ще не розглянуто' in page.locator('#queueStatisticsRows').inner_text();assert 'Не визначено' in page.locator('#queueStatisticsRows').inner_text()
     assert page.locator('#queueStatisticsRows tr').count()==3
     assert page.locator('.queue-statistics-table tfoot td').first.inner_text()=='5'
     assert page.locator('#queueDistributionRows .queue-distribution-row').count()==3
     unreviewed=page.locator('#queueStatisticsRows tr').filter(has_text='Ще не розглянуто');unreviewed.locator('[data-statistics-action]').first.click();page.wait_for_function("currentFilterParams().review_officer==='Ще не розглянуто'")
     assert page.evaluate("currentFilterParams().protocol_decision")=='';assert page.evaluate("formatOfficerName('Ще не розглянуто')")=='Ще не розглянуто'
     task['status']='completed';page.evaluate("openOperationalTask('a'.repeat(32))")
     page.wait_for_selector('[data-authority-document-control] .operational-document-version')
     control=page.locator('[data-authority-document-control]');assert 'МЕТАДАНІ НОВОГО ДОКУМЕНТА' in control.inner_text()
     history=control.locator('details.operational-document-history');assert not history.evaluate('n=>n.open');history.locator('summary').click();assert 'МЕТАДАНІ СТАРОГО ДОКУМЕНТА' in control.inner_text();history.locator('summary').click();assert not history.evaluate('n=>n.open')
     assert control.locator('.operational-generate-authority-request').count()==0
     assert page.locator('.operational-generate-supplier-request').count()==0
     assert page.locator('[data-identity-correct]').count()==(1 if role=='admin' else 0)
     assert page.locator('.operational-generated-control').count()==1
     if role=='admin':
      page.locator('[data-identity-correct]').click();assert page.locator('[data-tax-reason]').is_visible();assert page.locator('[data-tax-source]').is_visible();page.locator('[data-tax-cancel]').click()
     if role=='admin' and winter:page.screenshot(path=str(out/('remaining-dark.png' if dark else 'remaining-light.png')))
     close(page)
     for status in ['in_progress','cancelled']:
      task['status']=status;page.evaluate("openOperationalTask('a'.repeat(32))");page.wait_for_selector('[data-authority-document-control] .operational-document-version')
      assert 'МЕТАДАНІ НОВОГО ДОКУМЕНТА' in page.locator('[data-authority-document-control]').inner_text()
      assert not page.locator('[data-authority-document-control] details').evaluate('n=>n.open')
      generate=page.locator('.operational-generate-authority-request')
      if status=='cancelled':assert generate.count()==0
      else:assert generate.is_disabled()==(role=='viewer')
      close(page)
     task['status']='completed'
     page.evaluate("openDeclensionEditor({entity_type:'fop',original:'ФОП ІВАНЕНКО ІВАН ІВАНОВИЧ',instrumental:'РУЧНА ФОРМА'},'dative',{subject_label:'Синтетичний документ'})")
     assert page.locator('[data-declension-case="dative"]').is_visible();assert page.locator('[data-declension-case="instrumental"]').is_hidden();page.locator('#declensionOtherCases').click();assert page.locator('#declensionInstrumental').is_visible();assert page.locator('#declensionInstrumental').input_value()=='РУЧНА ФОРМА'
     assert page.locator('#declensionSave').is_hidden()==(role=='viewer');close(page)
     page.evaluate("async()=>{showModule('suppliers');await openSupplierProfile('01234567')}");page.wait_for_timeout(100)
     link=page.locator('#supplierProfileDialog a').filter(has_text='UA-F-2021-02-15-000002-a')
     assert link.count()==1;assert 'framework_tenderer=01234567' in link.get_attribute('href');assert link.get_attribute('target')=='_blank'
     assert page.locator('#supplierProfileDialog a').filter(has_text='Всі заявки на майданчику').count()==1
     assert 'ЮО · US' in page.locator('.supplier-profile-classification').inner_text() if page.locator('.supplier-profile-classification').count() else 'ЮО · US' in page.locator('#supplierProfileDialog').inner_text()
     # Shared URL builder preserves literal identifiers and leading zeros.
     url=page.evaluate("supplierFrameworkProzorroUrl('UA-F-2021-02-15-000002-a','0003753309459')")
     assert url.endswith('framework_tenderer=0003753309459')
     assert page.evaluate("supplierFrameworkProzorroUrl('UA-F-А /','00+/')").endswith('framework_tenderer=00%2B%2F')
     close(page);page.wait_for_timeout(250)
     results.append({'role':role,'dark':dark,'winter':winter,'status':'PASS','styles':styles})
   c.close();print(role+': remaining UI PASS',flush=True)
  assert source_hashes=={name:hashlib.sha256((env['ROOT']/name).read_bytes()).hexdigest() for name in source_hashes},'Sources changed during UI run'
  assert not errors,errors
  assert not [r for r in requests if r['method']!='GET'],requests
 finally:browser.close()
(out/'remaining-ui.json').write_text(json.dumps({'status':'PASS','browser':browser.version,'viewport':[1536,790],'dpr':1.25,'results':results,'errors':errors,'mutations':0,'source_hashes':source_hashes},ensure_ascii=False,indent=2),encoding='utf-8')
