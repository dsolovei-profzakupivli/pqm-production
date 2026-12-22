"""Unshortened ordinary names, disclosure/controls and actual Apply stored-value guard."""
from pathlib import Path
import ast,hashlib,json,os,queue,sqlite3,subprocess,sys,threading,traceback
from playwright.sync_api import sync_playwright
R=Path(os.environ['PQM_V330_R2_RUN_HOME']);C=Path('/candidate');mode=sys.argv[1];attempt=sys.argv[2] if len(sys.argv)>2 else 'a1';out=R/'evidence'/('extra-browser-'+mode+'-'+attempt);out.mkdir(exist_ok=False)
env={k:v for k,v in os.environ.items() if not k.startswith(('PQM_','RENDER','GOOGLE_')) and k!='NODE_OPTIONS'};env.update(PYTHONUTF8='1',PYTHONDONTWRITEBYTECODE='1',PQM_V330_JOB_HOME=str(out/'backend'))
py=sys.executable
p=subprocess.Popen([str(py),'-X','utf8','-B',str(Path('/execution/adapters/transport_child.py')),str(Path('/execution/adapters/extra_fixture.py')),mode,str(out/'backend')],cwd=out,env=env,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,encoding='utf8')
report={'status':'ERROR','mode':mode,'checks':[],'pageErrors':[],'sourceBinding':{x.relative_to(C).as_posix():hashlib.sha256(x.read_bytes()).hexdigest() for x in C.rglob('*') if x.is_file()}}
def line():
 q=queue.Queue();threading.Thread(target=lambda:q.put(p.stdout.readline()),daemon=True).start();return q.get(timeout=100)
def check(name,ok,detail=None):
 report['checks'].append({'id':name,'status':'PASS' if ok else 'FAIL','detail':detail});assert ok,name
try:
 ready=json.loads(line());report['fixture']=ready;url=ready['url'];db=(Path(ready['temp'])/'pqm_sandbox.sqlite3').resolve();assert db.is_relative_to(out.resolve()) and db.parent.name.startswith('pqm-v330-tests-')
 def stored():
  con=sqlite3.connect(db.as_uri()+'?mode=ro',uri=True)
  try:return {name:con.execute('SELECT * FROM '+name+' ORDER BY rowid').fetchall() for name in ('operational_tasks','supplier_nazk_checks','reference_sync_state')}
  finally:con.close()
 with sync_playwright() as engine:
  browser=engine.chromium.launch(executable_path='/usr/bin/chromium',headless=True)
  ctx=browser.new_context(viewport={'width':1536,'height':790},device_scale_factor=1,locale='uk-UA');ctx.route('**/*',lambda r:r.continue_() if r.request.url.startswith(url) else r.abort())
  login=ctx.request.post(url+'/api/login',data={'username':'v330.admin','password':'LocalV330FixtureOnly!'});assert login.status==200
  key,value=login.headers['set-cookie'].split(';')[0].split('=',1);ctx.add_cookies([{'name':key,'value':value,'url':url}]);page=ctx.new_page();page.on('pageerror',lambda e:report['pageErrors'].append(str(e)))
  page.goto(url+'?view=operationalTasks',wait_until='networkidle');assert page.locator('html').get_attribute('data-pqm-boot')=='ready'
  p.stdin.write('notice-on\n');p.stdin.flush();assert json.loads(line())['status']=='DONE';page.evaluate('()=>PqmNazkRefreshNotice.refresh()')
  for theme in ('light','dark'):
   page.evaluate('(v)=>PqmThemeUI.apply(v)',theme)
   page.evaluate("async()=>{showModule('operationalTasks');document.getElementById('operationalTaskSearch').value='400000';document.getElementById('operationalTaskStatus').value='active';await loadOperationalTasks()}")
   info=page.locator('#operationalTasksView').evaluate('''root=>{const t=[...root.querySelectorAll('table')].filter(e=>e.getClientRects().length).sort((a,b)=>b.querySelectorAll('tbody tr').length-a.querySelectorAll('tbody tr').length)[0],s=t.parentElement,b=s.getBoundingClientRect(),h=t.tHead.getBoundingClientRect();const rows=[...t.querySelectorAll('tbody tr[data-task-id]')].map(e=>({text:e.textContent,box:e.getBoundingClientRect().toJSON(),font:getComputedStyle(e.querySelector('td')).fontSize}));return {rows,scroller:b.toJSON(),header:h.toJSON(),fullyVisible:rows.filter(r=>r.box.top>=h.bottom-1&&r.box.bottom<=b.bottom+1).length}}''')
   check('ordinary-full-names-'+theme,len(info['rows'])==12 and all('NORMAL-F21' not in x['text'] for x in info['rows']) and info['fullyVisible']>=4,info)
   page.screenshot(path=str(out/('ordinary-'+theme+'.png')),animations='disabled')
   # Expanding a real long cell must preserve exact text, links and its row controls.
   page.evaluate("async()=>{showModule('frameworks');document.getElementById('frameworksSearch').value='FRAME-F21-';frameworkPage=1;await loadFrameworkAnalytics()}")
   button=page.locator('#frameworkAnalyticsView tbody .pqm-expand-toggle:visible').first;button.wait_for();row=button.locator('xpath=ancestor::tr');text=button.locator('..').locator('.pqm-expandable-text')
   snapshot=lambda:row.evaluate('(e)=>({links:[...e.querySelectorAll("a")].map(a=>({href:a.getAttribute("href"),text:a.textContent})),controls:[...e.querySelectorAll("button")].map(b=>({data:[...b.attributes].filter(a=>a.name.startsWith("data-")).map(a=>[a.name,a.value]),disabled:b.disabled})),text:e.textContent})')
   before=snapshot();full=text.text_content();height=text.bounding_box()['height'];button.click();after=snapshot()
   check('expanded-text-links-controls-'+theme,text.text_content()==full and len(full)>300 and text.bounding_box()['height']>height and before['links']==after['links'] and before['controls']==after['controls'],{'characters':len(full),'links':before['links'],'controls':before['controls']})
   button.click()
  # Save two actual custom widths and retain both after server readback/reload.
  page.evaluate("async()=>{showModule('operationalTasks');document.getElementById('operationalTaskSearch').value='400000';await loadOperationalTasks()}")
  page.locator('#operationalTasksView .operational-task-toolbar .system-width-button').click();dialog=page.locator('.system-width-dialog');fields=dialog.locator('input[data-column]');assert fields.count()>=2
  keys=[fields.nth(i).get_attribute('data-column') for i in range(2)]
  for i,width in enumerate(('147','303')):fields.nth(i).fill(width)
  with page.expect_response(lambda r:'/api/admin/table-widths' in r.url and r.request.method=='POST') as response:dialog.locator('button.primary').click()
  check('custom-width-save',response.value.status==200);page.reload(wait_until='networkidle');page.locator('#operationalTasksView .operational-task-toolbar .system-width-button').click()
  check('two-user-widths-persist',all(page.locator('.system-width-dialog input[data-column="'+k+'"]').input_value()==v for k,v in zip(keys,('147','303'))),dict(zip(keys,('147','303'))))
  page.locator('.system-width-dialog').evaluate('(e)=>e.close()')
  # Shipped Google Apply: actual data update plus unchanged stored task/check/statistics rows.
  page.evaluate("async()=>{showModule('edrMonitoring');document.getElementById('edrMonitoringSearch').value='20';edrMonitoringPage=2;edrMonitoringSort='supplier_code';edrMonitoringDirection='asc';await loadEdrMonitoring()}")
  page.evaluate('(code)=>openSupplierProfile(code)',ready['apply']);page.wait_for_function("()=>document.getElementById('supplierProfileBody').dataset.supplierCode==='00123458'")
  previous=page.locator('#supplierProfileBody').inner_text();page.evaluate('()=>{const s=document.querySelector("#edrMonitoringView .table-scroll");s.scrollLeft=120;s.scrollTop=100}')
  STATE='()=>({search:document.getElementById("edrMonitoringSearch").value,page:edrMonitoringPage,sort:edrMonitoringSort,direction:edrMonitoringDirection,x:document.querySelector("#edrMonitoringView .table-scroll").scrollLeft,y:document.querySelector("#edrMonitoringView .table-scroll").scrollTop})'
  state=page.evaluate(STATE);before=stored();requests=[];page.on('request',lambda r:requests.append({'method':r.method,'url':r.url.removeprefix(url)}))
  page.evaluate('()=>document.getElementById("edrMonitoringSync").click()');reader=page.locator('#googleReaderDialog');reader.locator('#googleReaderSheet').select_option('ЮО');reader.locator('#googleReaderPreview').click();page.wait_for_function("()=>!document.getElementById('googleReaderApply').disabled")
  reader.locator('#googleReaderApply').click();page.wait_for_function("()=>document.getElementById('googleReaderPhase').textContent.includes('Apply завершено')");page.wait_for_function("()=>document.getElementById('supplierProfileBody').textContent.includes('Петренко')")
  page.wait_for_function('(before)=>JSON.stringify(('+STATE+')())===JSON.stringify(before)',arg=state)
  check('apply-stored-data-and-page-xy',previous!=page.locator('#supplierProfileBody').inner_text() and page.evaluate(STATE)==state and state['x']>0 and state['y']>0,{'before':state,'after':page.evaluate(STATE)})
  check('apply-stored-task-check-last-success-unchanged',stored()==before,{'tables':list(before),'rows':{n:len(v) for n,v in before.items()}})
  check('one-apply-no-nazk-refresh',sum(x['method']=='POST' and x['url']=='/api/supplier-edr-sync' for x in requests)==1 and not any(x['method']=='POST' and 'nazk' in x['url'] for x in requests),requests)
  check('no-page-errors',not report['pageErrors'],report['pageErrors']);report['status']='PASS';browser.close()
except BaseException:
 report['traceback']=traceback.format_exc()
 try:page.screenshot(path=str(out/'failure.png'),animations='disabled')
 except Exception:pass
finally:
 stdout,stderr=p.communicate('STOP\n',timeout=30);report['fixtureExit']=p.returncode
 (out/'stdout.log').write_text(stdout,encoding='utf8');(out/'stderr.log').write_text(stderr,encoding='utf8');(out/'results.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf8')
 print(json.dumps({k:v for k,v in report.items() if k in ('status','traceback','fixtureExit')}))
raise SystemExit(0 if report['status']=='PASS' and report['fixtureExit']==0 else 1)
