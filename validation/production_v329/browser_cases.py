from playwright.sync_api import sync_playwright
errors=[]
def close(page):page.evaluate("document.querySelectorAll('dialog[open]').forEach(n=>n.close())")
with sync_playwright()as play:
 browser=play.chromium.launch(executable_path=os.environ.get('PQM_CHROMIUM_EXECUTABLE')or'C:/Users/User/AppData/Local/ms-playwright/chromium-1228/chrome-win64/chrome.exe',headless=True)
 try:
  context=browser.new_context(viewport={'width':1536,'height':790},locale='uk-UA',timezone_id='Europe/Kyiv',http_credentials={'username':'fixture.admin','password':secret},extra_http_headers={'Authorization':'Basic '+base64.b64encode(('fixture.admin:'+secret).encode()).decode()},accept_downloads=True,service_workers='block')
  context.route('**/*',lambda r:r.continue_()if urllib.parse.urlsplit(r.request.url).hostname=='127.0.0.1'else r.abort())
  page=context.new_page()
  def pageerror(e):
   errors.append(str(e));(OUT/'page-errors.json').write_text(json.dumps(errors,ensure_ascii=False),encoding='utf-8')
  page.on('pageerror',pageerror);page.goto('http://127.0.0.1:'+str(service.server_port)+'/')
  (OUT/'initial-state.json').write_text(json.dumps(page.evaluate('({user:typeof currentMe,selection:typeof PqmPracticalSelection,scripts:Array.from(document.scripts).map(n=>n.src)})'),ensure_ascii=False,indent=2),encoding='utf-8')
  page.wait_for_function('!!currentMe&&typeof PqmPracticalSelection==="object"')
  check(page.locator('.brand.prod-brand').count()==1,'actual Production branding served without Sandbox decorator')
  for dark in [False,True]:
   tag='dark'if dark else'light';close(page);page.evaluate('d=>document.documentElement.dataset.theme=d?"dark":"light"',dark)
   page.evaluate('showModule("references");setReferenceTab("declension")');page.locator('#declensionAdd').click();page.locator('#declensionOriginal').fill(NAME)
   try:page.wait_for_function("document.querySelector('#declensionGenitive').value==='РУЧНА КОНТРОЛЬНА ФОРМА'&&!document.querySelector('#declensionSave').disabled")
   except Exception:
    (OUT/'preview-state.json').write_text(json.dumps(page.evaluate("({original:document.querySelector('#declensionOriginal').value,genitive:document.querySelector('#declensionGenitive').value,status:document.querySelector('#declensionAutoStatus').textContent,me:currentMe})"),ensure_ascii=False,indent=2),encoding='utf-8');page.screenshot(path=str(OUT/'failed-preview.png'));raise
   check(page.locator('#declensionGenitive').input_value()=='РУЧНА КОНТРОЛЬНА ФОРМА','actual DOM input preview respects saved manual priority '+tag)
   page.locator('#declensionOtherCases').click();check(bool(page.locator('#declensionInstrumental').input_value())and page.locator('#declensionVocative').is_visible(),'seven cases DOM '+tag)
   page.locator('#declensionDialog').screenshot(path=str(OUT/('declension-'+tag+'.png')));close(page)
   page.evaluate('openSupplierProfile("70000000")');page.locator('.supplier-profile-overview').wait_for();page.locator('#supplierProfileDialog').screenshot(path=str(OUT/('supplier-'+tag+'.png')))
   check(page.locator('.supplier-type-summary').count()==1,'supplier classification summary '+tag)
   close(page);page.evaluate('showModule("requests");openViolationReportById("fixture-appeal")');page.locator('.violation-top-row').wait_for();page.locator('#requestDetailsDialog').screenshot(path=str(OUT/('appeal-before-'+tag+'.png')))
   result=page.evaluate("""()=>{const d=document.querySelector('#requestDetailsDialog'),b=d.querySelector('.pqm-modal-content'),h=d.querySelector('.violation-top-row');const before=h.getBoundingClientRect().toJSON();b.scrollTop=b.scrollHeight;return{before,after:h.getBoundingClientRect().toJSON(),scroll:b.scrollTop,rootScroll:d.scrollHeight>d.clientHeight+2}}""")
   check(result['scroll']>0 and abs(result['before']['y']-result['after']['y'])<2 and not result['rootScroll'],'three appeal summary blocks pinned above scrolled work area '+tag,geometry=result)
   page.locator('#requestDetailsDialog').screenshot(path=str(OUT/('appeal-after-'+tag+'.png')));close(page)
   page.locator('#frameworksNav').click();page.wait_for_function('!frameworkCountPending&&frameworkRegistryItems.length>0');page.locator('#frameworksSelectPage').check();check(page.evaluate('selectedRegistryFrameworks.size')==2,'real framework selection '+tag)
   with page.expect_download()as download:page.locator('#frameworksExportList').click()
   artifact=OUT/('frameworks-'+tag+'.xlsx');download.value.save_as(artifact);check(artifact.read_bytes().startswith(b'PK'),'real selected framework workbook '+tag)
   page.screenshot(path=str(OUT/('frameworks-'+tag+'.png')))
  close(page);page.evaluate('showModule("administration");setAdminTab("accounts")');page.locator('#adminAccountsPanel').wait_for();check(page.locator('#adminUsersBody tr').count()>=3,'actual account management uses Production auth users')
  if TASK:
   page.evaluate('(id)=>{showModule("operationalTasks");openOperationalTask(id)}',TASK);page.locator('.operational-generate-amcu').wait_for(state='visible');page.locator('.operational-generate-amcu').click();page.wait_for_function("document.querySelector('.operational-amcu-generated')!==null")
   status,item=api('/api/operational-tasks/'+TASK);doc=item['document_generation']['documents'][0];status,raw,_=request(doc['download_url']);check(status==200 and raw.startswith(b'PK'),'actual Constructor DOCX generated through Production UI')
   from docx import Document
   text='\n'.join(p.text for p in Document(io.BytesIO(raw)).paragraphs);check('РУЧНА КОНТРОЛЬНА ФОРМА'in text,'Production Constructor preserves manual declension priority');(OUT/'synthetic-amcu.docx').write_bytes(raw)
  check(not errors,'Production browser has no uncaught errors',errors=errors)
 finally:browser.close()
