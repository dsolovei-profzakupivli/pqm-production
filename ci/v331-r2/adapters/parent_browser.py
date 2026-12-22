"""Addressed actual Chrome/HTTP checks using the existing native fixture tools."""
from pathlib import Path
import hashlib,json,os,queue,subprocess,sys,threading,traceback
from playwright.sync_api import sync_playwright
R=Path(os.environ['PQM_V330_R2_RUN_HOME']);C=Path('/candidate');mode,attempt=sys.argv[1:3]
out=R/'evidence'/('browser-'+mode+'-'+attempt);out.mkdir(exist_ok=False)
env={**os.environ,'PYTHONUTF8':'1','PYTHONIOENCODING':'utf8','PYTHONDONTWRITEBYTECODE':'1','PQM_V330_JOB_HOME':str(out/'backend'),'PQM_R2_TEST_MODE':mode}
env.pop('PQM_V330_R2_UPGRADE_DATABASE',None)
py=sys.executable
p=subprocess.Popen([py,'-B',str(Path('/execution/adapters/child.py')),'validation/v332_browser_fixture.py',mode],cwd=C,env=env,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,encoding='utf8')
report={'status':'ERROR','mode':mode,'checks':[],'http':[],'scriptErrors':[],'sourceBinding':{x.relative_to(C).as_posix():hashlib.sha256(x.read_bytes()).hexdigest()for x in C.rglob('*')if x.is_file()}}
page=None
def check(name,value,detail=None):
 report['checks'].append({'id':name,'status':'PASS'if value else'FAIL','detail':detail})
 if not value and page:
  page.screenshot(path=str(out/'failure-at-check.png'));(out/'failure-at-check.html').write_text(page.content(),encoding='utf8')
 assert value,name
try:
 q=queue.Queue();threading.Thread(target=lambda:q.put(p.stdout.readline()),daemon=True).start();line=q.get(timeout=60)
 if not line:raise RuntimeError('Backend did not start')
 ready=json.loads(line);report['fixture']=ready;url=ready['url']
 with sync_playwright()as engine:
  browser=engine.chromium.launch(executable_path='/usr/bin/chromium',headless=True)
  ctx=browser.new_context(viewport={'width':1536,'height':790},locale='uk-UA')
  ctx.route('**/*',lambda route:route.continue_()if route.request.url.startswith(url)else route.abort())
  login=ctx.request.post(url+'/api/login',data={'username':'v330.admin','password':'LocalV330FixtureOnly!'});check('login',login.status==200)
  key,value=login.headers['set-cookie'].split(';')[0].split('=',1);ctx.add_cookies([{'name':key,'value':value,'url':url}])
  page=ctx.new_page();page.on('pageerror',lambda e:report['scriptErrors'].append(str(e)));page.on('dialog',lambda d:d.accept())
  page.on('response',lambda r:report['http'].append({'url':r.url.removeprefix(url),'status':r.status})if'/api/'in r.url else None)
  page.goto(url,wait_until='networkidle');check('boot-ready',page.locator('html').get_attribute('data-pqm-boot')=='ready')
  for theme in ('light','dark'):
   page.evaluate('(theme)=>PqmThemeUI.apply(theme)',theme)
   page.evaluate('(id)=>openOperationalTask(id)',ready['active']);page.locator('.operational-add-response').click()
   form=page.locator('.v332-information-form');form.wait_for()
   check('one-result-and-date-'+theme,form.locator('[data-op="information_result"]').count()==1 and form.locator('[data-op="certificate_date"]').is_visible()and not form.locator('[data-op="response_date"]').is_visible())
   check('confirmations-not-prefilled-'+theme,not form.locator('[data-information-person]').is_checked()and not form.locator('[data-information-document]').is_checked())
   geometry=form.evaluate('(e)=>{const b=e.getBoundingClientRect(),p=e.closest(".operational-workspace").getBoundingClientRect(),c=getComputedStyle(e);return {width:b.width,parent:p.width,background:c.backgroundColor,color:c.color,border:c.borderColor}}')
   check('full-width-themed-form-'+theme,geometry['width']>=geometry['parent']*.9 and geometry['background']not in ('transparent','rgba(0, 0, 0, 0)')and geometry['background']!=geometry['color'],geometry)
   for source in ('nazk_reply','court_review','other','certificate'):
    form.locator('[data-op="information_source"]').select_option(source)
    check('source-date-'+theme+'-'+source,form.locator('[data-op="certificate_date"]').is_visible()==(source=='certificate'))
    if source=='court_review':
     form.locator('[data-nazk-record]').first.check();check('court-known-fields-'+theme,bool(form.locator('[data-op="court_case_number"]').input_value())and bool(form.locator('[data-op="reference_url"]').input_value()))
   form.locator('[data-op="information_source"]').select_option('court_review')
   form.locator('[data-add-document]').click();supporting=form.locator('[data-supporting-document]').first
   supporting.locator('[data-doc-field="kind"]').select_option('mvs_extract');supporting.locator('[data-doc-field="date"]').fill('2026-12-22');supporting.locator('[data-doc-field="number"]').fill('MVS-'+theme);supporting.locator('[data-doc-field="url"]').fill('https://example.invalid/mvs-'+theme)
   form.locator('[data-add-document]').click();form.locator('[data-supporting-document]').last.locator('[data-remove-document]').click();check('add-remove-supporting-documents-'+theme,form.locator('[data-supporting-document]').count()==1)
   form.locator('[data-op="comment"]').fill('OWN one shared researched conclusion')
   form.locator('[data-inline-save]').scroll_into_view_if_needed();check('save-accessible-at-100-percent-'+theme,form.locator('[data-inline-save]').bounding_box()['y']<790)
   page.screenshot(path=str(out/('unified-form-'+theme+'.png')))
   form.locator('[data-op="information_result"]').select_option('neutral');form.locator('[data-op="incoming_number"]').fill('OWN-'+theme)
   form.locator('[data-op="reference_url"]').fill('https://example.invalid/owned-document-'+theme)
   with page.expect_response(lambda r:r.url.endswith('/responses')and r.request.method=='POST')as saved:form.locator('[data-inline-save]').click()
   check('save-neutral-document-'+theme,saved.value.status==200)
   check('one-conclusion-two-documents-'+theme,len(saved.value.json()['responses'][0]['processing']['documents'])==2 and saved.value.json()['responses'][0]['processing']['documents'][1]['kind']=='mvs_extract')
   page.locator('.nazk-information-entry').first.wait_for();check('saved-compact-'+theme,not page.locator('.nazk-information-entry').first.get_attribute('open'))
   page.screenshot(path=str(out/('document-'+theme+'.png')))
   page.locator('.operational-edit-response').first.click();form=page.locator('.v332-information-form');form.wait_for();check('edit-same-document-'+theme,form.locator('[data-op="incoming_number"]').input_value()=='OWN-'+theme)
   check('supporting-document-reopened-'+theme,form.locator('[data-doc-field="kind"]').input_value()=='mvs_extract'and form.locator('[data-doc-field="number"]').input_value()=='MVS-'+theme)
   form.locator('[data-inline-cancel]').click()
   page.locator('#operationalTaskDialog .detail-window-toggle').click()
   page.locator('.operational-add-response').click();check('floating-form-'+theme,page.locator('.v332-information-form').is_visible())
   page.locator('[data-inline-cancel]').click();page.locator('#operationalTaskDialog .dialog-close').first.click()
   page.evaluate('(id)=>openOperationalTask(id)',ready['terminal']);page.locator('[data-historical-evidence]').click();page.locator('[data-op="reason"]').wait_for()
   check('historical-reason-and-explicit-checkboxes-'+theme,page.locator('[data-op="reason"]').input_value()=='Документальне підтвердження раніше встановленого результату спростування'and not page.locator('[data-same-person]').is_checked()and not page.locator('[data-verified-document]').is_checked())
   page.locator('#operationalTaskDialog .dialog-close').first.click()
  page.evaluate('(code)=>openSupplierProfile(code)',ready['category']);page.locator('.supplier-history-exact').first.wait_for()
  parent_url=page.url;parent_code=page.locator('#supplierProfileBody').get_attribute('data-supplier-code')
  with page.expect_popup()as child:page.locator('.supplier-history-exact').first.click()
  child=child.value;child.wait_for_load_state('networkidle');check('exact-history-new-tab',child.locator('#historyRows tr').count()==1 and 'submission_id='+ready['submission']in child.url)
  check('parent-card-stays-open',page.locator('#supplierProfileDialog').evaluate('(e)=>e.open')and page.url==parent_url and page.locator('#supplierProfileBody').get_attribute('data-supplier-code')==parent_code)
  check('history-documents-available',child.locator('[data-history-docs]').count()==1);child.close()
  page.locator('#supplierProfileBody .supplier-classification-action').click();dialog=page.locator('#supplierClassificationDialog');dialog.locator('[name="subject"]').select_option('nonexistent')
  dialog.locator('#supplierClassificationSave').click();page.wait_for_function("()=>!document.getElementById('supplierClassificationDialog').open")
  page.wait_for_function("()=>document.getElementById('supplierProfileBody').textContent.includes('Не підлягає синхронізації з Google')")
  check('category-no-clarity-no-target','Не підлягає синхронізації з Google'in page.locator('#supplierProfileBody').inner_text())
  page.locator('#supplierProfileBody a').filter(has_text='Google ЄДР').wait_for();check('category-keeps-google-link',page.locator('#supplierProfileBody a').filter(has_text='Google ЄДР').count()==1)
  check('category-nazk-not-applicable','Перевірка не застосовується'in page.locator('#supplierProfileBody .supplier-nazk-current').inner_text())
  check('category-amcu-not-applicable',page.locator('[data-amcu-applicability]').inner_text()=='Перевірка не застосовується')
  page.screenshot(path=str(out/'category.png'));page.locator('#supplierProfileDialog .dialog-close').first.click()
  page.evaluate('(code)=>openSupplierProfile(code)',ready['legacy']);page.locator('#supplierProfileBody .supplier-classification-action').wait_for();check('legacy-card-ui','Постачальника не знайдено'not in page.locator('#supplierProfileBody').inner_text())
  page.locator('#supplierProfileBody .supplier-classification-action').click();dialog.locator('[name="subject"]').wait_for();check('legacy-classification-ui',dialog.locator('[name="subject"]').is_visible());dialog.locator('.dialog-close').click();page.locator('#supplierProfileDialog .dialog-close').first.click()
  page.evaluate("()=>{showModule('edrMonitoring');document.getElementById('edrMonitoringSearch').value='00123458';return loadEdrMonitoring()}")
  page.locator('#edrMonitoringBody tr[data-edr-code]').wait_for();check('compact-classification-icon',page.locator('#edrMonitoringBody .supplier-classification-action').first.inner_text()=='✎')
  before_manager=page.locator('#edrMonitoringBody tr[data-edr-code="00123458"] [data-edr-column="manager_name"]').inner_text()
  page.locator('#edrMonitoringSync').click();reader=page.locator('#googleReaderDialog');reader.locator('#googleReaderSheet').select_option('ЮО');reader.locator('#googleReaderPreview').click();reader.locator('#googleReaderApply').wait_for(state='visible');page.wait_for_function("()=>!document.getElementById('googleReaderApply').disabled")
  check('reader-human-dates','01.01.46378'not in reader.inner_text()and 'мілісекунди'not in reader.inner_text()and '22.12.2026'in reader.inner_text())
  check('reader-grammar','Оновити 1 постачальника'in reader.locator('#googleReaderApply').inner_text())
  check('no-script-errors',not report['scriptErrors'],report['scriptErrors']);check('source-binding-unchanged',all(hashlib.sha256((C/n).read_bytes()).hexdigest()==h for n,h in report['sourceBinding'].items()));report['status']='PASS';browser.close()
except BaseException:
 report['traceback']=traceback.format_exc()
 try:
  if page:page.screenshot(path=str(out/'failure.png'))
 except Exception:pass
finally:
 try:stdout,stderr=p.communicate('\n',timeout=30)
 except BaseException:p.terminate();stdout,stderr=p.communicate(timeout=5)
 (out/'stdout.log').write_text(stdout,encoding='utf8');(out/'stderr.log').write_text(stderr,encoding='utf8');report['backendExit']=p.returncode
 (out/'results.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf8');print(json.dumps({'status':report['status'],'checks':len(report['checks']),'traceback':report.get('traceback')}))
raise SystemExit(0 if report['status']=='PASS'and report['backendExit']==0 else 1)
