"""Targeted actual Chrome flows on native-mode, stock-upgraded owned SQLite."""
from pathlib import Path
import hashlib,json,os,queue,subprocess,sys,threading,traceback,time,urllib.parse
from playwright.sync_api import sync_playwright
R=Path(os.environ['PQM_V330_R2_RUN_HOME']);C=Path('/candidate');mode,attempt=sys.argv[1:3]
out=R/'evidence'/('browser-'+mode+'-'+attempt);out.mkdir(exist_ok=False)
upgrade=json.loads((R/'evidence'/('upgrade-owner-'+mode+'-linux.json')).read_bytes())
env={**os.environ,'PYTHONUTF8':'1','PYTHONIOENCODING':'utf8','PYTHONDONTWRITEBYTECODE':'1','PQM_V330_JOB_HOME':str(out/'backend'),'PQM_V330_R2_UPGRADE_DATABASE':upgrade['database']}
python=sys.executable
p=subprocess.Popen([python,'-B','/execution/adapters/child.py','validation/v331r2_browser_fixture.py',mode],cwd=C,env=env,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,encoding='utf8')
binding={n:hashlib.sha256((C/n).read_bytes()).hexdigest()for n in ('server.py','app.js','nazk_v33.py','operational_tasks.py','supplier_classification_ui.js','supplier_manual_classification.py','validation/v331r2_fixture.py','validation/v331r2_browser_fixture.py','validation/test_v331r2_current.py')}
report={'status':'ERROR','mode':mode,'checks':[],'http':[],'scriptErrors':[],'sourceBinding':binding}
page=None
def check(name,value):
 report['checks'].append({'id':name,'status':'PASS'if value else'FAIL'});assert value,name
try:
 q=queue.Queue();worker=threading.Thread(target=lambda:q.put(p.stdout.readline()),daemon=True);worker.start();line=q.get(timeout=45);worker.join(2)
 if not line:raise RuntimeError('Own backend did not start: '+p.stderr.read())
 ready=json.loads(line);report['fixture']=ready;url=ready['url'];tid=ready['terminal']
 with sync_playwright()as engine:
  browser=engine.chromium.launch(executable_path=os.environ['PQM_V330_CHROMIUM'],headless=True)
  ctx=browser.new_context(viewport={'width':1536,'height':790},locale='uk-UA')
  ctx.route('**/*',lambda route:route.continue_()if route.request.url.startswith(url)else route.abort())
  login=ctx.request.post(url+'/api/login',data={'username':'v330.admin','password':'LocalV330FixtureOnly!'});check('login',login.status==200)
  key,value=login.headers['set-cookie'].split(';')[0].split('=',1);ctx.add_cookies([{'name':key,'value':value,'url':url}])
  page=ctx.new_page();page.on('pageerror',lambda e:report['scriptErrors'].append(str(e)))
  page.on('dialog',lambda dialog:dialog.accept())
  page.on('response',lambda response:report['http'].append({'url':response.url.removeprefix(url),'status':response.status})if '/api/'in response.url else None)
  page.goto(url,wait_until='networkidle');page.wait_for_function("typeof currentMe!=='undefined'&&currentMe?.role==='admin'")
  check('stock-upgrade-used',bool(ready['upgradedFrom']))
  for theme,target in (('light','2234567890'),('dark','1234567890')):
   page.evaluate("theme=>{document.documentElement.dataset.theme=theme}",theme)
   page.evaluate('(id)=>openOperationalTask(id)',tid);page.locator('#operationalTaskDialog').wait_for()
   page.locator('[data-identity-correct]').click();form=page.locator('[data-identity-form]');form.locator('[data-identity-kind]').select_option('other')
   check('terminal-document-controls-'+theme,all(form.locator(s).is_visible()for s in ('[data-identity-document]','label:has-text("ту саму особу") [data-identity-confirm]','label:has-text("належність наявних доказів") [data-identity-confirm]','[data-tax-reason]')))
   form.locator('[data-tax-value]').fill(target);form.locator('[data-tax-reason]').fill('OWN R2 browser same-person '+theme)
   with page.expect_response(lambda r:r.url.endswith('/manager-tax-correction')and r.request.method=='POST')as response:form.locator('[data-tax-save]').click()
   check('missing-document-rejected-'+theme,response.value.status==400)
   check('draft-retained-'+theme,form.locator('[data-tax-reason]').input_value()=='OWN R2 browser same-person '+theme)
   form.locator('[data-identity-document]').fill('https://example.invalid/owned-identity-document');form.locator('label:has-text("ту саму особу") [data-identity-confirm]').check();form.locator('label:has-text("належність наявних доказів") [data-identity-confirm]').check()
   seasons=('on','off')if page.locator('#pqmWinterEnabled').count()else('unavailable',)
   report.setdefault('seasonApplicability',{})[theme]=list(seasons)
   for season in seasons:
    page.evaluate("value=>{localStorage.setItem('pqm.winter.enabled.v1',value==='on'?'1':'0');window.dispatchEvent(new StorageEvent('storage',{key:'pqm.winter.enabled.v1'}))}",season)
    form.locator('[data-identity-document]').focus()
    style=form.evaluate("e=>{const i=e.querySelector('[data-identity-document]'),s=getComputedStyle(i);return {background:s.backgroundColor,color:s.color,outline:s.outlineStyle,width:s.outlineWidth,scheme:s.colorScheme,season:document.documentElement.dataset.pqmWinter}}")
    report.setdefault('computedStyles',[]).append({'theme':theme,'requestedSeason':season,**style})
    if season!='unavailable':page.wait_for_function('(expected)=>document.documentElement.dataset.pqmWinter===expected',arg=season)
    check('theme-focus-'+theme+'-'+season,style['background']!=style['color']and style['background']!='rgba(0, 0, 0, 0)'and style['outline']!='none'and style['width']!='0px'and (season=='unavailable'or style['season']==season))
   with page.expect_response(lambda r:r.url.endswith('/manager-tax-correction')and r.request.method=='POST')as response:form.locator('[data-tax-save]').click()
   data=response.value.json();check('terminal-save-history-'+theme,response.value.status==200 and data['status']=='completed'and data['nazk_current_state']['completed_at']==ready['beforeCompletedAt']and data['nazk_current_state']['person_tax_id']==target)
   page.wait_for_function("()=>!document.querySelector('[data-tax-save]')")
   page.locator('[data-identity-audit]').click();page.wait_for_function("()=>document.querySelector('[data-identity-audit-panel]')?.textContent.includes('owned-identity-document')")
   check('protected-audit-'+theme,'v330.admin'in page.locator('[data-identity-audit-panel]').inner_text())
   page.locator('#operationalTaskDialog .detail-window-toggle').click();box=page.locator('#operationalTaskDialog>form').bounding_box()
   check('floating-reachable-'+theme,box['y']>=0 and box['y']+box['height']<=791 and page.locator('[data-identity-correct]').is_visible())
   page.screenshot(path=str(out/('identity-'+theme+'.png')))
   page.locator('#operationalTaskDialog .detail-window-toggle').click();page.locator('#operationalTaskDialog .dialog-close').first.click()

   # Category is opened from the actual supplier card action, not a mocked modal.
   page.evaluate('(code)=>openSupplierProfile(code)',ready['category']);page.locator('#supplierProfileDialog').wait_for()
   page.locator('#supplierProfileBody .supplier-classification-action').click()
   category=page.locator('#supplierClassificationDialog');category.locator('[name="subject"]').wait_for()
   check('category-option-'+theme,category.locator('[name="subject"] option[value="nonexistent"]').inner_text()=='Неіснуючі / тестові')
   category.locator('[name="subject"]').select_option('nonexistent')
   check('category-no-residency-'+theme,category.locator('[name="residency"]').is_disabled()and not category.locator('[name="residency"]').is_visible())
   with page.expect_response(lambda r:'/classification'in r.url and r.request.method=='POST')as response:category.locator('#supplierClassificationSave').click()
   check('category-save-'+theme,response.value.status==200 and response.value.json()['classification']['effective']['subject_type']=='nonexistent')
   page.wait_for_function("()=>!document.getElementById('supplierClassificationDialog').open")
   page.locator('#supplierProfileDialog .dialog-close').first.click()
   page.evaluate("()=>{showModule('suppliers');return loadQualifiedSuppliersFiltered()}")
   check('category-counter-'+theme,int(page.locator('#supplierRegistryNonexistent').inner_text())==1)
   page.evaluate('(code)=>openSupplierProfile(code)',ready['category']);page.locator('#supplierProfileBody .supplier-classification-action').click();category.locator('[name="subject"]').wait_for()
   check('category-reopen-'+theme,category.locator('[name="subject"]').input_value()=='nonexistent'and 'Неіснуючі / тестові'in category.inner_text())
   page.screenshot(path=str(out/('category-'+theme+'.png')))
   with page.expect_response(lambda r:'/classification'in r.url and r.request.method=='POST')as response:category.locator('#supplierClassificationCancel').click()
   check('category-cancel-'+theme,response.value.status==200 and response.value.json()['classification']['effective']['source']=='automatic_v3')
   page.wait_for_function("()=>!document.getElementById('supplierClassificationDialog').open");page.locator('#supplierProfileDialog .dialog-close').first.click()
  # Active same-person correction and primary entry are distinct UI actions.
  page.evaluate('(id)=>openOperationalTask(id)',ready['active']);page.locator('[data-identity-same]').click();page.locator('[data-identity-kind]').select_option('other')
  check('active-same-person-controls',page.locator('label:has-text("ту саму особу") [data-identity-confirm]').is_visible()and page.locator('[data-identity-document]').is_visible()and page.locator('label:has-text("підтверджено зміну фізичної особи") [data-identity-confirm]').count()==0)
  form=page.locator('[data-identity-form]');form.locator('[data-identity-kind]').select_option('other');form.locator('[data-tax-value]').fill('3234567890');form.locator('[data-tax-reason]').fill('OWN active typo');form.locator('[data-identity-document]').fill('https://example.invalid/active');form.locator('label:has-text("ту саму особу") [data-identity-confirm]').check()
  with page.expect_response(lambda r:r.url.endswith('/manager-tax-correction')and r.request.method=='POST')as response:form.locator('[data-tax-save]').click()
  check('active-same-person-save',response.value.status==200 and response.value.json()['id']==ready['active']and response.value.json()['status']=='in_progress')
  page.wait_for_function("()=>!document.querySelector('[data-tax-save]')");page.locator('[data-identity-correct]').click()
  check('actual-person-explicit-control',page.locator('label:has-text("підтверджено зміну фізичної особи") [data-identity-confirm]').is_visible()and page.locator('label:has-text("ту саму особу") [data-identity-confirm]').count()==0)
  page.locator('#operationalTaskDialog .dialog-close').first.click()

  page.evaluate("()=>{showModule('suppliers');return loadQualifiedSuppliersFiltered()}")
  for code in (ready['category'],'00123456'):page.locator('input[aria-label="Вибрати '+code+'"]').check()
  page.locator('#supplierRegistryClassificationBulkOpen').click();bulk=page.locator('#supplierClassificationDialog')
  bulk.locator('[name="subject"]').select_option('nonexistent')
  check('bulk-no-residency',not bulk.locator('[name="residency"]').is_visible())
  bulk.locator('#supplierClassificationPreview').click();page.wait_for_function("()=>!document.getElementById('supplierClassificationSave').hidden")
  check('bulk-preview-two',bulk.locator('.supplier-classification-preview li').count()==2)
  with page.expect_response(lambda r:r.url.endswith('/supplier-classifications/bulk/apply'))as response:bulk.locator('#supplierClassificationSave').click()
  check('bulk-apply-two',response.value.status==200 and response.value.json()['changed_count']==2)
  page.wait_for_function("()=>!document.getElementById('supplierClassificationDialog').open")

  page.evaluate('(id)=>openOperationalTask(id)',ready['primary']);page.locator('.operational-add-response').click()
  stale=page.locator('#operationalTaskDialog .operational-inline-form')
  stale.locator('[data-op="information_result"]').select_option('refutes');stale.locator('[data-op="certificate_date"]').fill('2026-08-25')
  stale.locator('[data-op="reference_url"]').fill('https://example.invalid/stale-person');stale.locator('[data-op="summary"]').fill('OWN stale person draft')
  before_task=ctx.request.get(url+'/api/operational-tasks/'+ready['primary']).json()

  # Reader uses actual current backend after upgrade; Apply updates manager/notice.
  page.evaluate('()=>previewSupplierEdrSync()');reader=page.locator('#googleReaderDialog');reader.wait_for()
  reader.locator('#googleReaderSheet').select_option('ЮО');reader.locator('#googleReaderPreview').click()
  for _ in range(100):
   state=ctx.request.get(url+'/api/supplier-edr-sync-status?'+urllib.parse.urlencode({'sheet':'ЮО'})).json()
   if state['phase']not in ('idle','loading'):break
   time.sleep(.05)
  report['readerDiagnostic']=state
  page.screenshot(path=str(out/'reader-preview.png'))
  reader.locator('#googleReaderApply').wait_for(state='visible');page.wait_for_function("()=>!document.getElementById('googleReaderApply').disabled")
  check('reader-production-preview',reader.locator('#googleReaderRows article').count()>=1)
  reader.locator('#googleReaderApply').click();page.wait_for_function("()=>document.getElementById('googleReaderPhase').textContent.startsWith('Apply завершено')")
  check('reader-actual-apply','Оновлення завершено'in reader.locator('#googleReaderApply').inner_text())
  reader.evaluate('(e)=>e.close()');page.evaluate('()=>window.PqmNazkRefreshNotice.refresh()');page.locator('#nazkRefreshRequiredNotice').wait_for(state='visible')
  check('notice-after-apply','1 постачальників'in page.locator('#nazkRefreshRequiredNotice').inner_text())
  after_task=ctx.request.get(url+'/api/operational-tasks/'+ready['primary']).json()
  check('reader-no-task-version-write',after_task['version']==before_task['version'])
  with page.expect_response(lambda r:r.url.endswith('/'+ready['primary']+'/responses')and r.request.method=='POST')as response:stale.locator('[data-inline-save]').click()
  check('stale-manager-proof-rejected',response.value.status==400)
  check('stale-proof-draft-retained',stale.locator('[data-op="summary"]').input_value()=='OWN stale person draft')
  page.reload(wait_until='networkidle');page.locator('#nazkRefreshRequiredNotice').wait_for(state='visible')
  check('notice-after-reload','Необхідно оновити реєстр НАЗК'in page.locator('#nazkRefreshRequiredNotice').inner_text())
  page.screenshot(path=str(out/'notice.png'))
  check('no-script-errors',not report['scriptErrors'])
  check('source-binding-unchanged',all(hashlib.sha256((C/n).read_bytes()).hexdigest()==h for n,h in binding.items()))
  report['status']='PASS';ctx.close();browser.close()
except BaseException:
 report['traceback']=traceback.format_exc()
 try:
  if page:page.screenshot(path=str(out/'failure.png'))
 except Exception:pass
finally:
 try:
  if p.poll()is None:p.stdin.write('stop\n');p.stdin.flush()
  stdout,stderr=p.communicate(timeout=20)
 except BaseException:p.terminate();stdout,stderr=p.communicate(timeout=5)
 (out/'stdout.log').write_text(stdout,encoding='utf8');(out/'stderr.log').write_text(stderr,encoding='utf8');report['backendExit']=p.returncode
 (out/'results.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf8')
 print(json.dumps({'status':report['status'],'checks':len(report['checks']),'traceback':report.get('traceback')}))
raise SystemExit(0 if report['status']=='PASS'and report['backendExit']==0 else 1)
