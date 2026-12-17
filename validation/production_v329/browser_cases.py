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
  # Permanent regression: terminal AMCU is a different renderer from document generation.
  # Only disposable fixture data is seeded; all views use genuine shipped HTTP responses.
  import copy,re
  check(bool(TASK),'terminal AMCU regression has canonical fixture task')
  close(page)
  with server.db()as con:
   prototype=dict(con.execute('SELECT * FROM operational_tasks WHERE id=?',(TASK,)).fetchone())
   document_prototype=dict(con.execute('SELECT * FROM generated_documents WHERE task_id=? ORDER BY created_at DESC LIMIT 1',(TASK,)).fetchone())
  fixture_cases=[]
  def insert_fixture_row(con,table,row):
   names=list(row);con.execute('INSERT INTO '+table+' ('+','.join('"'+n+'"'for n in names)+')VALUES('+','.join('?'for _ in names)+')',[row[n]for n in names])
  # Fixture PDF is an existing synthetic artifact, never a conversion during a GET.
  stream=b'BT /F1 12 Tf 20 60 Td (SYNTHETIC STORED PDF) Tj ET'
  objects=[b'<</Type/Catalog/Pages 2 0 R>>',b'<</Type/Pages/Count 1/Kids[3 0 R]>>',b'<</Type/Page/Parent 2 0 R/MediaBox[0 0 300 100]/Contents 4 0 R/Resources<</Font<</F1 5 0 R>>>>>>',b'<</Length '+str(len(stream)).encode()+b'>>\nstream\n'+stream+b'\nendstream',b'<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>']
  pdf=b'%PDF-1.4\n';offsets=[]
  for index,obj in enumerate(objects,1):offsets.append(len(pdf));pdf+=str(index).encode()+b' 0 obj\n'+obj+b'\nendobj\n'
  xref=len(pdf);pdf+=b'xref\n0 6\n0000000000 65535 f \n'+b''.join(('%010d 00000 n \n'%offset).encode()for offset in offsets)+b'trailer\n<</Size 6/Root 1 0 R>>\nstartxref\n'+str(xref).encode()+b'\n%%EOF\n'
  variants=[('completed',1,True,True),('completed',2,False,False),('cancelled',1,False,True),('cancelled',2,True,True),('cancelled',0,False,False)]
  with server.db()as con:
   for index,(state,count,metadata,pdf_present)in enumerate(variants):
    task_id=hashlib.md5(('owned-terminal-amcu-'+str(index)).encode()).hexdigest()
    row={**prototype,'id':task_id,'task_key':'owned-terminal-amcu-'+str(index),'status':state,'resolution_code':'amcu_excluded'if state=='completed'else'no_active_qualifications','resolution_text':'Синтетичний terminal regression','resolved_at':'2026-12-13T12:00:00+00:00','resolved_by':'fixture.admin'}
    insert_fixture_row(con,'operational_tasks',row)
    for table in ['operational_task_applications','operational_task_amcu_decisions','operational_task_qualifications']:
     for linked in con.execute('SELECT * FROM '+table+' WHERE task_id=?',(TASK,)).fetchall():insert_fixture_row(con,table,{**dict(linked),'task_id':task_id})
    for version in range(1,count+1):
     doc_id=hashlib.md5((task_id+':'+str(version)).encode()).hexdigest()
     filename='synthetic_70000000_TERMINAL_'+str(index)+'_v'+str(version)+'.docx'
     storage_name=doc_id+'/'+filename;target=server.GENERATED_DOCUMENTS_DIR/storage_name;target.parent.mkdir(parents=True,exist_ok=True)
     target.write_bytes((server.GENERATED_DOCUMENTS_DIR/document_prototype['storage_name']).read_bytes())
     if pdf_present:target.with_suffix('.pdf').write_bytes(pdf)
     resolved={'terminal_summary':{'label':'Синтетичний зміст протоколу','value':'СИНТЕТИЧНИЙ ЗМІСТ TERMINAL '+str(index)}}if metadata else{}
     insert_fixture_row(con,'generated_documents',{**document_prototype,'id':doc_id,'task_id':task_id,'filename':filename,'storage_name':storage_name,'version':version,'created_at':'2026-12-13T12:00:0'+str(version)+'+00:00','metadata_json':json.dumps(resolved,ensure_ascii=False)})
    fixture_cases.append({'id':task_id,'status':state,'documents':count,'metadata':metadata,'pdf':pdf_present,'index':index})
   # Adjacent render paths: exact existing backend, small synthetic task variants.
   adjacent=[]
   for index,(kind,state)in enumerate([('amcu_exclusion','in_progress'),('amcu_exclusion','ready_for_document'),('amcu_exclusion','awaiting_sync'),('nazk_check','completed'),('warning_block','completed'),('termination_exclusion','completed')]):
    task_id=hashlib.md5(('owned-terminal-adjacent-'+str(index)).encode()).hexdigest()
    extra={}
    if kind=='nazk_check':
     person='СИНТЕТИЧНА ОСОБА TERMINAL'
     cursor=con.execute('INSERT INTO supplier_nazk_checks(supplier_code,manager_name,workflow_status,result,started_at,completed_at,created_at,created_by,updated_at,updated_by)VALUES(?,?,?,?,?,?,?,?,?,?)',(prototype['supplier_code'],person,'completed','refuted',stamp,stamp,stamp,'fixture.admin',stamp,'fixture.admin'))
     extra={'source_context':json.dumps({'nazk_check_id':cursor.lastrowid,'person_name':person},ensure_ascii=False),'resolution_code':'nazk_refuted','assigned_officer_id':None}
    insert_fixture_row(con,'operational_tasks',{**prototype,'id':task_id,'task_key':'owned-terminal-adjacent-'+str(index),'task_type':kind,'status':state,**extra})
    adjacent.append((task_id,kind,state))
   check(not con.execute('PRAGMA foreign_key_check').fetchall(),'terminal fixture FK valid')
  terminal_failures=[];terminal_evidence=[];write_attempts=[];mutation_requests=[]
  def terminal_check(ok,name,**details):
   try:check(ok,name,**details)
   except AssertionError:terminal_failures.append(name)
  def database_digest(con):
   tables=[r[0]for r in con.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")]
   snapshot={}
   for table in tables:
    values=[json.dumps(tuple(r),ensure_ascii=False,default=lambda v:{'bytes':v.hex()}if isinstance(v,bytes)else str(v),separators=(',',':'))for r in con.execute('SELECT * FROM "'+table.replace('"','""')+'"')]
    snapshot[table]=hashlib.sha256('\n'.join(sorted(values)).encode()).hexdigest()
   return snapshot
  original_db=server.db
  def observed_db(*args,**kwargs):
   con=original_db(*args,**kwargs)
   def trace(sql):
    match=re.match(r'\s*(INSERT|UPDATE|DELETE|REPLACE|CREATE|ALTER|DROP|VACUUM)\b',sql,re.I)
    if match:write_attempts.append(match.group(1).upper())
   con.set_trace_callback(trace);return con
  def capture_mutations(req):
   if req.method not in ['GET','HEAD','OPTIONS']:mutation_requests.append({'method':req.method,'path':urllib.parse.urlsplit(req.url).path})
  page.on('request',capture_mutations)
  server.db=observed_db
  try:
   for dark in [False,True]:
    tag='dark'if dark else'light';close(page);page.evaluate('d=>document.documentElement.dataset.theme=d?"dark":"light"',dark)
    for case in fixture_cases:
     code='terminal '+tag+' '+case['status']+' docs'+str(case['documents'])+' meta'+str(case['metadata'])
     with original_db()as probe:
      probe.execute('PRAGMA query_only=ON');before=database_digest(probe);revision=probe.execute('PRAGMA data_version').fetchone()[0];writes_start=len(write_attempts);requests_start=len(mutation_requests)
      status,detail=api('/api/operational-tasks/'+case['id']);terminal_check(status==200,code+' actual HTTP detail')
      docs=detail['document_generation']['documents'];terminal_check(len(docs)==case['documents']and detail['status']==case['status'],code+' actual HTTP state and versions')
      for reopen in range(2):
       page.evaluate('async id=>{showModule("operationalTasks");await openOperationalTask(id)}',case['id'])
       body=page.locator('#operationalTaskBody');cards=body.locator('.operational-amcu-decision-cards')
       actual=body.inner_text();rendered=cards.count()==1 and cards.locator('article>h3').all_text_contents()==['Підстава','Рішення УО']
       terminal_check(rendered,code+' renders both cards open'+str(reopen),body=actual[:700])
       terminal_check('is not defined'not in actual and body.locator(':scope > p.request-warning').count()==0,code+' no caught error panel open'+str(reopen))
       terminal_check(page.locator('#operationalTaskSave').is_hidden(),code+' terminal read-only action open'+str(reopen))
       if rendered:
        headings=body.locator('h3').all_text_contents();terminal_check(headings.count('Підстава')==1 and headings.count('Рішення УО')==1,code+' no duplicate basis or decision open'+str(reopen),headings=headings)
        terminal_check('SYNTHETIC-1'in cards.inner_text(),code+' actual AMCU basis open'+str(reopen))
        terminal_check(cards.locator('.document-resolved-metadata-row').count()==int(case['metadata']),code+' metadata present or absent open'+str(reopen))
        if case['metadata']:terminal_check('СИНТЕТИЧНИЙ ЗМІСТ TERMINAL '+str(case['index'])in cards.inner_text(),code+' exact resolved metadata open'+str(reopen))
        terminal_check(body.locator('.operational-document-history').count()==int(case['documents']>1),code+' version history open'+str(reopen))
        for document in docs:
         terminal_check(body.locator('a[href="'+document['download_url']+'"]').count()>0,code+' exact DOCX link v'+str(document['version'])+' open'+str(reopen))
         pdf_url=document.get('stored_pdf_url')
         terminal_check(bool(pdf_url)==case['pdf'],code+' actual saved PDF availability v'+str(document['version'])+' open'+str(reopen))
         if pdf_url:terminal_check(body.locator('a[href="'+pdf_url+'"]').count()>0,code+' exact PDF link v'+str(document['version'])+' open'+str(reopen))
        if reopen==0 and case['index']in [0,3]:page.locator('#operationalTaskDialog').screenshot(path=str(OUT/(tag+'-terminal-'+case['status']+'.png')))
       close(page);terminal_check(not page.locator('#operationalTaskDialog').is_visible(),code+' closes open'+str(reopen))
      for document in docs:
       status,raw,_=request(document['download_url']);terminal_check(status==200 and raw.startswith(b'PK'),code+' real DOCX HTTP v'+str(document['version']))
       if document.get('stored_pdf_url'):
        status,raw,_=request(document['stored_pdf_url']);terminal_check(status==200 and raw==pdf,code+' exact saved PDF HTTP v'+str(document['version']))
      after=database_digest(probe);after_revision=probe.execute('PRAGMA data_version').fetchone()[0]
      evidence={'case':code,'dataVersionBefore':revision,'dataVersionAfter':after_revision,'allTableDigestsEqual':before==after,'writeStatements':write_attempts[writes_start:],'mutationRequests':mutation_requests[requests_start:]};terminal_evidence.append(evidence)
      terminal_check(before==after and revision==after_revision and not evidence['writeStatements']and not evidence['mutationRequests'],code+' viewing and downloads do not write DB',evidence=evidence)
    for task_id,kind,state in adjacent:
     status,payload=api('/api/operational-tasks/'+task_id);terminal_check(status==200 and payload.get('task_type')==kind,'terminal adjacent HTTP '+tag+' '+kind+' '+state)
     page.evaluate('async id=>{showModule("operationalTasks");await openOperationalTask(id)}',task_id)
     body=page.locator('#operationalTaskBody');terminal_check(body.locator('.operational-summary').count()==1 and'is not defined'not in body.inner_text(),'terminal adjacent '+tag+' '+kind+' '+state,body=body.inner_text()[:300]);close(page)
  finally:
   server.db=original_db;page.remove_listener('request',capture_mutations)
   (OUT/'terminal-readonly-evidence.json').write_text(json.dumps(terminal_evidence,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
  check(not terminal_failures,'terminal AMCU mandatory regression aggregate',failures=terminal_failures)
  check(not errors,'Production browser has no uncaught errors',errors=errors)
 finally:browser.close()
