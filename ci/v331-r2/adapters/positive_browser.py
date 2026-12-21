from pathlib import Path
import hashlib,json,os,queue,subprocess,sys,threading,traceback
from playwright.sync_api import sync_playwright
O=Path(os.environ['PQM_V330_R2_RUN_HOME']);C=Path('/candidate')
mode=sys.argv[1];out=O/'evidence'/('positive-browser-'+mode);out.mkdir(exist_ok=False)
owner=json.loads((O/'evidence'/('upgrade-owner-'+mode+'-linux.json')).read_bytes());env={**os.environ,'PYTHONDONTWRITEBYTECODE':'1','PYTHONUTF8':'1','PYTHONIOENCODING':'utf8','PQM_V330_JOB_HOME':str(out),'PQM_V330_R2_UPGRADE_DATABASE':owner['database']}
binding={p.relative_to(C).as_posix():hashlib.sha256(p.read_bytes()).hexdigest()for p in C.rglob('*')if p.is_file()}
p=subprocess.Popen([sys.executable,'-B',str(Path('/execution/adapters/positive_backend.py')),mode],cwd=C,env=env,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,encoding='utf8')
report={'status':'ERROR','mode':mode,'checks':[],'scriptErrors':[],'sourceBinding':binding};page=None
def check(n,v):report['checks'].append({'id':n,'status':'PASS'if v else'FAIL'});assert v,n
try:
 q=queue.Queue();w=threading.Thread(target=lambda:q.put(p.stdout.readline()),daemon=True);w.start();ready=json.loads(q.get(timeout=45));w.join(2);url=ready['url'];tid=ready['task'];report['fixture']=ready
 with sync_playwright()as pw:
  b=pw.chromium.launch(executable_path=os.environ['PQM_V330_CHROMIUM'],headless=True);ctx=b.new_context(viewport={'width':1536,'height':790},locale='uk-UA',device_scale_factor=1);ctx.route('**/*',lambda r:r.continue_()if r.request.url.startswith(url)else r.abort())
  r=ctx.request.post(url+'/api/login',data={'username':'v330.admin','password':'LocalV330FixtureOnly!'});check('login',r.status==200);k,v=r.headers['set-cookie'].split(';')[0].split('=',1);ctx.add_cookies([{'name':k,'value':v,'url':url}])
  page=ctx.new_page();page.on('pageerror',lambda e:report['scriptErrors'].append(str(e)));page.goto(url,wait_until='networkidle');page.wait_for_function("typeof currentMe!=='undefined'&&currentMe?.role==='admin'")
  page.evaluate('(id)=>openOperationalTask(id)',tid);page.locator('#operationalTaskDialog .operational-add-response').click();form=page.locator('#operationalTaskDialog .operational-inline-form')
  for n,v in [('response_date','2026-12-21'),('incoming_number','OWN-R2-POSITIVE'),('reference_url','https://example.invalid/OWN-R2-POSITIVE'),('document_reference','OWN R2 documentary original'),('certificate_date','2026-08-25'),('summary','OWN R2 full positive documentary form')]:form.locator('[data-op="'+n+'"]').fill(v)
  form.locator('[data-op="information_result"]').select_option('refutes');form.locator('[data-op="proof_kind"]').select_option('certificate')
  report['initialFormCoverage']=form.locator('.v331-coverage-count').inner_text()
  page.wait_for_function("()=>document.querySelector('.operational-inline-form .v331-coverage-count')?.textContent.includes('2 із 2')");check('actual-server-full-coverage','2 із 2'in form.locator('.v331-coverage-count').inner_text())
  for theme in ('light','dark'):
   page.evaluate("t=>document.documentElement.dataset.theme=t",theme);check('form-visible-'+theme,form.locator('[data-inline-save]').is_visible());page.screenshot(path=str(out/('proof-form-'+theme+'.png')))
  with page.expect_response(lambda r:r.url.endswith('/'+tid+'/responses')and r.request.method=='POST')as response:form.locator('[data-inline-save]').click()
  check('actual-positive-POST',response.value.status==200);report['savedResponse']=response.value.json();check('document-save-completed',report['savedResponse']['status']=='completed')
  page.wait_for_function("()=>!document.querySelector('#operationalTaskDialog .operational-inline-form')");page.locator('#operationalTaskDialog .dialog-close').first.click();page.evaluate('(id)=>openOperationalTask(id)',tid)
  page.wait_for_function("()=>document.getElementById('operationalTaskBody').textContent.includes('OWN-R2-POSITIVE')");check('reopened-document-kept','OWN-R2-POSITIVE'in page.locator('#operationalTaskBody').inner_text());page.screenshot(path=str(out/'completed-reopened.png'))
  check('no-script-errors',not report['scriptErrors']);check('source-unchanged',all(hashlib.sha256((C/n).read_bytes()).hexdigest()==h for n,h in binding.items()));report['status']='PASS';ctx.close();b.close()
except BaseException:
 report['traceback']=traceback.format_exc()
 try:
  if page:page.screenshot(path=str(out/'failure.png'))
 except BaseException:pass
finally:
 try:p.stdin.write('stop\n');p.stdin.flush();stdout,stderr=p.communicate(timeout=20)
 except BaseException:p.terminate();stdout,stderr=p.communicate(timeout=5)
 (out/'stdout.log').write_text(stdout,encoding='utf8');(out/'stderr.log').write_text(stderr,encoding='utf8');report['backendExit']=p.returncode
 (out/'results.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf8')
print(json.dumps({'status':report['status'],'checks':len(report['checks']),'backendExit':p.returncode,'traceback':report.get('traceback')}));raise SystemExit(0 if report['status']=='PASS'and p.returncode==0 else 1)
