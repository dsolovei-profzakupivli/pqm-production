"""Unshortened ordinary names, disclosure/controls and actual Apply stored-value guard."""
from pathlib import Path
import ast,hashlib,json,os,queue,sqlite3,subprocess,sys,threading,traceback
from playwright.sync_api import sync_playwright
R=Path(os.environ['PQM_V330_R2_RUN_HOME']);C=Path('/candidate');mode=sys.argv[1];attempt=sys.argv[2] if len(sys.argv)>2 else 'a1';out=R/'evidence'/('kpi-browser-'+mode+'-'+attempt);out.mkdir(exist_ok=False)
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

  requests=[];page.on('request',lambda r:requests.append({'method':r.method,'url':r.url.removeprefix(url)}))
  def filters():return page.evaluate('()=>Object.fromEntries(["Search","Type","Officer","DateFrom"].map(k=>[k,document.getElementById("operationalTask"+k).value]))')
  def set_filters():
   page.evaluate("async()=>{document.getElementById('operationalTaskSearch').value='00123456';document.getElementById('operationalTaskType').value='nazk_check';document.getElementById('operationalTaskOfficer').value='__unassigned__';document.getElementById('operationalTaskDateFrom').value='2026-01-01';await loadOperationalTasks()}")
   return filters()
  snapshot=stored()
  # Native label entry resets filters on subsequent KPI selection, as before R1.
  page.locator('#operationalTasksNav').click(position={'x':15,'y':15});set_filters()
  page.locator('[data-task-kpi="cancelled"]').click();page.wait_for_function("()=>document.getElementById('operationalTaskStatus').value==='cancelled'&&!document.getElementById('operationalTasksBody').textContent.includes('Завантаження')")
  check('direct-nav-cancelled-resets-existing-filters',all(v=='' for v in filters().values()),filters())
  # Native counter entry retains search/type/officer/date when selecting the KPI.
  badge=page.locator('#operationalTasksNav .action-count-badge');badge.wait_for(state='visible');badge.click()
  page.wait_for_function("()=>document.getElementById('operationalTaskStatus').value==='needs_action'")
  before=set_filters();page.locator('[data-task-kpi="cancelled"]').click()
  page.wait_for_function("()=>document.getElementById('operationalTaskStatus').value==='cancelled'&&!document.getElementById('operationalTasksBody').textContent.includes('Завантаження')")
  check('counter-nav-cancelled-preserves-existing-filters',before==filters() and all(before.values()),{'before':before,'after':filters()})
  row=page.locator('#operationalTasksBody tr[data-task-id]');check('cancelled-matches-real-task',row.count()==1 and row.first.get_attribute('data-task-id')==ready['cancelled'])
  row.first.click();page.locator('#operationalTaskDialog').wait_for(state='visible');page.wait_for_function("()=>document.getElementById('operationalTaskDialog').textContent.includes('Покрито належним історичним доказом')")
  history=page.locator('#operationalTaskBody details').filter(has=page.locator('summary')).filter(has_text='Історія задачі').last
  history.locator(':scope > summary').click();check('cancelled-history-actual-disclosure',history.get_attribute('open') is not None and len(history.inner_text())>30)
  page.locator('#operationalOpenSupplier').click();page.locator('#supplierProfileDialog').wait_for(state='visible')
  page.wait_for_function("()=>document.getElementById('supplierProfileBody').dataset.supplierCode==='00123456'")
  for _ in range(3):
   for item in page.locator('#supplierProfileBody details').all():
    if item.is_visible() and item.get_attribute('open') is None:item.locator(':scope > summary').click()
  docs=page.locator('#supplierProfileBody a[href="https://example.invalid/certificate"]')
  check('historical-document-links-retained-and-visible',docs.count()>0 and any(a.is_visible() for a in docs.all()),{'href':'https://example.invalid/certificate','count':docs.count()})
  page.screenshot(path=str(out/'historical-proof-document.png'),animations='disabled')
  check('kpi-card-history-stored-rows-unchanged',snapshot==stored(),{'tables':list(snapshot)})
  check('no-refresh-or-write-posts',not any(x['method'] not in ('GET','HEAD') for x in requests),requests)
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
