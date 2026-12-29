import importlib.util,json,sys,traceback,mimetypes,urllib.parse,atexit
from pathlib import Path
sys.dont_write_bytecode=True

from playwright.sync_api import sync_playwright
O=Path(__file__).resolve().parent;mode,label=sys.argv[1:3]
assert pw is not None and browser is not None  # owned/prestarted by versioned launcher
from v333_current_fixture import boot
f,g,R=boot(mode,label)
import test_v331r2_current as current
T=current.Current(methodName='runTest');T.setUpClass();T.setUp();S=current.S;closed=False;anchor=S.db();anchor.execute('SELECT 1')
def save(n,x):(R/n).write_text(json.dumps(x,ensure_ascii=False,indent=2,default=str),encoding='utf-8')
def cleanup():
 global closed
 if not closed:
  anchor.close();T.tearDownClass();closed=True;save('FIXTURE-CLEANUP.json',{'HTTPClosed':not T.thread.is_alive(),'fixtureRemoved':not f.TEMP.exists(),'browserClosed':False})
atexit.register(cleanup)
def load(name,path):
 spec=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(spec);sys.modules[name]=m;spec.loader.exec_module(m);return m
native=load('test_reg12_reg10_v333',g['source_path']('validation/test_reg12_reg10_v333.py'));native.configure(S,T,f)
module=load('reg12_reg10_browser_v333',g['source_path']('validation/reg12_reg10_browser_v333.py'))
ctx=browser.new_context(viewport={'width':1536,'height':950},device_scale_factor=1,locale='uk-UA');ctx.grant_permissions(['clipboard-read','clipboard-write'],origin=T.url)
assets=json.loads(g['source_path']('pqm-public-assets.json').read_bytes());page=ctx.new_page();page.set_default_timeout(12000);errors=[]
def route(r):
 u=urllib.parse.urlsplit(r.request.url);n=u.path.lstrip('/')
 if not r.request.url.startswith(T.url+'/'):return r.abort()
 if n in('','index.html'):
  raw=g['source_path']('index.html').read_bytes()
  if S.SANDBOX_MODE:raw=S.sandbox_runtime.decorate_html(raw)
  return r.fulfill(status=200,body=S.pqm_startup.guard(S.pqm_static.version_html(raw)),content_type='text/html; charset=utf-8')
 if n in assets:return r.fulfill(path=str(g['source_path'](n)),content_type=mimetypes.guess_type(n)[0]or'application/octet-stream')
 return r.continue_()
ctx.route('**/*',route);page.on('pageerror',lambda e:errors.append(str(e)))
try:
 assert ctx.request.post(T.url+'/api/login',data={'username':'v330.admin','password':'LocalV330FixtureOnly!'}).status==200
 page.goto(T.url,wait_until='domcontentloaded');page.wait_for_function("document.documentElement.dataset.pqmBoot==='ready'",timeout=45000)
 results=module.run(ctx,page,S,T,f,native,R,mode,save)
 assert len(results)==22 and len({r['id']for r in results})==22 and not errors,(len(results),errors)
 person=load('test_reg12_person_v333',g['source_path']('validation/test_reg12_person_v333.py'));person_results=person.run_browser(page,S,T,f,current.base,R,mode,save)
 assert len(person_results)==2 and not errors
 reg09=load('reg09_browser_v333',g['source_path']('validation/reg09_browser_v333.py'));reg09_results=reg09.run(page,S,T,f,R,mode,save)
 assert len(reg09_results)==9 and not errors
 save('SUMMARY.json',{'mode':mode,'actual':len(results)+len(person_results)+len(reg09_results),'primary':len(results),'person':len(person_results),'reg09':len(reg09_results),'outcomes':'PASS','pageErrors':errors})
except Exception:
 save('ERROR.json',{'traceback':traceback.format_exc()});print(traceback.format_exc(),flush=True)
 try:page.screenshot(path=str(R/'ERROR.png'))
 except Exception:pass
 raise
finally:save('PAGE-ERRORS.json',errors);cleanup()
