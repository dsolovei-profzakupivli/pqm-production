"""Versioned independent first-Preview probe with Linux RSS and platform launch."""
import sys,json,os,time,subprocess,traceback,threading
from pathlib import Path
C=Path(__file__).resolve().parents[1];sys.path.insert(0,str(C));sys.path.insert(0,str(C/'validation'));OUT=Path(sys.argv[1]).resolve();OUT.mkdir(parents=True,exist_ok=True)
from validation.v330_gate_memory import process_memory,descendant_rss
if '--backend' in sys.argv:
 sys.path.insert(0,str(C/'validation'));import v330_fixture as f
 f.install_transport()
 with f.server.db() as c:
  for i in range(10000):f.seed(c,f'{66000000+i:08}',commit=False)
 f.GOOGLE_ROWS['ЮО']=[f.cells(f'{66000000+i:08}',M='м'*1024,N='Назва '+('н'*512),O='Назва '+('о'*256),I='2026-12-16T12:00:00+02:00') for i in range(10000)]
 service,thread,url=f.http_service();print(json.dumps({'url':url}),flush=True)
 try:input()
 finally:service.shutdown();service.server_close();thread.join(10);f.cleanup()
 sys.exit()
from playwright.sync_api import sync_playwright,BrowserType
if sys.platform.startswith('linux'):
 exe=os.environ.get('PQM_V330_CHROMIUM');assert exe and Path(exe).is_file()
 native=BrowserType.launch
 def launch(self,*args,**kw):
  kw.pop('channel',None);return native(self,*args,executable_path=exe,**kw)
 BrowserType.launch=launch
err=(OUT/'large-preview-backend.log').open('w',encoding='utf-8');proc=subprocess.Popen([os.environ.get('PQM_V330_TEST_PYTHON',sys.executable),'-B',__file__,str(OUT),'--backend'],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=err,text=True,encoding='utf-8',env={**os.environ,'PYTHONIOENCODING':'utf-8','PYTHONDONTWRITEBYTECODE':'1'});result={};stop=threading.Event();peaks={'backendRSS':0,'browserAndDriverSummedRSS':0,'harnessWithDescendantsRSS':0}
def monitor():
 while not stop.wait(.025):
  try:
   backend=process_memory(proc.pid);peaks['backendRSS']=max(peaks['backendRSS'],backend['rss'])
   tree=descendant_rss(os.getpid())
   if tree.get('status')=='MEASURED':
    peaks['harnessWithDescendantsRSS']=max(peaks['harnessWithDescendantsRSS'],tree['summedRSS'])
    peaks['browserAndDriverSummedRSS']=max(peaks['browserAndDriverSummedRSS'],sum(rss for pid,rss in tree['pids'].items() if pid not in (os.getpid(),proc.pid)))
  except (OSError,KeyError):pass
observer=threading.Thread(target=monitor);observer.start()
try:
 ready=json.loads(proc.stdout.readline());url=ready['url']
 with sync_playwright() as p:
  b=p.chromium.launch(channel='chrome',headless=True);ctx=b.new_context(viewport={'width':1536,'height':790},device_scale_factor=1)
  ctx.route('**/*',lambda route:route.continue_() if route.request.url.startswith(url) else route.abort())
  login=ctx.request.post(url+'/api/login',data={'username':'v330.admin','password':'LocalV330FixtureOnly!'});assert login.status==200
  key,value=login.headers['set-cookie'].split(';')[0].split('=',1);ctx.add_cookies([{'name':key,'value':value,'url':url,'httpOnly':True,'sameSite':'Strict'}])
  page=ctx.new_page();errors=[];responses=[];page.on('pageerror',lambda x:errors.append(str(x)))
  page.on('response',lambda x:responses.append(x) if '/supplier-edr-sync-status?' in x.url else None)
  page.goto(url,wait_until='networkidle');page.wait_for_function("currentMe?.role==='admin'")
  cdp=ctx.new_cdp_session(page);cdp.send('Performance.enable')
  def heap():return {x['name']:x['value'] for x in cdp.send('Performance.getMetrics')['metrics'] if x['name'] in ['JSHeapUsedSize','JSHeapTotalSize']}
  before=heap();page.evaluate("showModule('edrMonitoring');loadEdrMonitoring();loadSupplierEdrStatus()")
  page.locator('#edrMonitoringSync').click();page.locator('#googleReaderSheet').select_option('ЮО');start=time.perf_counter();page.locator('#googleReaderPreview').click()
  page.wait_for_function("document.querySelector('#googleReaderPhase').textContent.includes('Preview готовий')",timeout=180000);elapsed=time.perf_counter()-start
  assert '10' in page.locator('#googleReaderSummary').inner_text();assert page.locator('.google-reader-item').count()==20
  after=heap();payloads=[{'url':x.url,'contentLength':x.headers.get('content-length'),'requestSizes':x.request.sizes()} for x in responses]
  page.locator('#googleReaderDialog').screenshot(path=str(OUT/'large-preview.png'));assert not errors,errors
  result={'status':'PASS','memory':peaks,'memoryMethod':'procfs current RSS sampled every 25 ms; summed RSS may count shared pages more than once' if sys.platform.startswith('linux') else 'backend process RSS only; browser sum requires Linux','rows':10000,'previewToVisibleSeconds':elapsed,'browserHeapBefore':before,'browserHeapAfter':after,'statusResponses':payloads,'errors':errors,'visibleRows':20,'viewport':'1536x790, scale1'};ctx.close();b.close()
except Exception:result={'status':'ERROR','traceback':traceback.format_exc()}
finally:
 stop.set();observer.join(5)
 proc.stdin.write('stop\n');proc.stdin.flush();proc.communicate(timeout=30);err.close();result['backendExit']=proc.returncode
 (OUT/'large-preview.json').write_text(json.dumps(result,indent=2),encoding='utf-8')
print(json.dumps(result))
