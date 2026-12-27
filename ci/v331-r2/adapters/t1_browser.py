from pathlib import Path
import ast,hashlib,json,os,queue,subprocess,sys,threading,time,traceback
from playwright.sync_api import sync_playwright
C=Path('/candidate');H=Path(__file__).resolve().parents[1];out=Path(sys.argv[1]);out.mkdir(parents=True,exist_ok=False)
from r2_job_context import root_owner,browser_private_paths
from r2_runtime import source
assert sys.platform.startswith('linux')and os.getuid()==os.getgid()==10001,'T1_ACTUAL_LINUX_UID10001'
source_before=source();owner,parent=root_owner();assert parent['phase']=='browser'and parent['role']=='browser'and parent['case']['id']=='r2-browser','T1_BROWSER_PARENT_CONTEXT'
home,tmp=browser_private_paths(Path(os.environ['HOME']),create=False);backend=out/'backend';backend.mkdir(mode=0o700)
assert not backend.is_symlink()and backend.resolve().is_relative_to(Path('/evidence/gate').resolve())and backend.stat().st_uid==backend.stat().st_gid==10001,'T1_OWNED_BACKEND_CONTEXT'
env={k:v for k,v in os.environ.items()if not k.startswith(('PQM_','RENDER','GOOGLE_','GH_','GITHUB_'))and k!='NODE_OPTIONS'};env.update(PYTHONUTF8='1',PYTHONDONTWRITEBYTECODE='1',PQM_V330_JOB_HOME=str(backend))
assert env['HOME']==str(home)and env['TMP']==env['TEMP']==env['TMPDIR']==str(tmp),'T1_INHERITED_PRIVATE_BROWSER_HOME_TMP'
(backend/'LAUNCH-CONTEXT.json').write_text(json.dumps({'owner':owner,'phase':'browser','role':'transport','base':str(backend),'jobHome':str(backend),'home':str(home),'tmp':str(tmp),'controllerPID':os.getpid(),'syntheticOnly':True}),encoding='utf8')
raw=(H/'adapters/r1_browser.py').read_bytes();tree=ast.parse(raw);constants={n.targets[0].id:ast.literal_eval(n.value)for n in tree.body if isinstance(n,ast.Assign)and len(n.targets)==1 and isinstance(n.targets[0],ast.Name)and n.targets[0].id in('G','LOAD','CONFIG')};G,LOAD=constants['G'],constants['LOAD']
p=subprocess.Popen([sys.executable,'-X','utf8','-B',str(Path('/execution/adapters/transport_child.py')),str(Path('/execution/adapters/r1_fixture.py')),'sandbox',str(out/'backend')],cwd=out,env=env,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,encoding='utf8')
report={'status':'ERROR','scope':'EXACT_SANDBOX_HISTORY_RESIZE_1280x720','actualLinux':True,'uid':os.getuid(),'gid':os.getgid(),'owner':owner,'source':source_before,'retiredToleranceChanged':False,'productBytesChanged':False,'measureFunctionSHA256':hashlib.sha256(G.encode()).hexdigest(),'samples':[],'actions':[],'scriptErrors':[]};page=None
CONTENT=r'''()=>{
 const root=document.getElementById('historyView'),vis=e=>!!e?.getClientRects().length,footer=[...root.querySelectorAll('footer,.pagination')].find(vis),banner=document.getElementById('sandboxWarning'),fb=footer.getBoundingClientRect(),bb=banner.getBoundingClientRect(),limit=vis(banner)?Math.min(innerHeight,bb.top):innerHeight;
 const box=e=>e.getBoundingClientRect().toJSON(),hit=(e,b)=>[[.15,.15],[.85,.15],[.15,.85],[.85,.85],[.5,.5]].every(([x,y])=>{const t=document.elementFromPoint(b.left+b.width*x,b.top+b.height*y);return t===e||e.contains(t)||t?.contains(e)}),inside=b=>b.top>=0&&b.bottom<=limit&&b.left>=0&&b.right<=innerWidth&&b.width>0&&b.height>0;
 const paint=(e,b)=>{for(let a=e;a;a=a.parentElement){const s=getComputedStyle(a),r=a.getBoundingClientRect();if(s.display==='none'||s.visibility!=='visible'||+s.opacity<=0)return false;if(['hidden','clip','auto','scroll'].includes(s.overflowX)&&(b.left<r.left+a.clientLeft||b.right>r.left+a.clientLeft+a.clientWidth))return false;if(['hidden','clip','auto','scroll'].includes(s.overflowY)&&(b.top<r.top+a.clientTop||b.bottom>r.top+a.clientTop+a.clientHeight))return false;}return true};
 const texts=[],walk=document.createTreeWalker(footer,NodeFilter.SHOW_TEXT);let n;while(n=walk.nextNode()){if(!n.textContent.trim()||!vis(n.parentElement))continue;const range=document.createRange();range.selectNodeContents(n);const rects=[...range.getClientRects()].filter(b=>b.width>0&&b.height>0).map(b=>({box:b.toJSON(),inside:inside(b)&&paint(n.parentElement,b),hit:hit(n.parentElement,b)}));if(rects.length)texts.push({text:n.textContent.trim(),rects});}
 const controls=[...footer.querySelectorAll('button')].map(e=>{const b=e.getBoundingClientRect();return {id:e.id,text:e.textContent,disabled:e.disabled,box:box(e),inside:inside(b)&&paint(e,b),hit:hit(e,b),focusable:e.tabIndex>=0}}),style=getComputedStyle(footer);
 const contentBottom=Math.max(...texts.flatMap(t=>t.rects.map(r=>r.box.bottom)),...controls.map(c=>c.box.bottom));return {footer:box(footer),banner:box(banner),limit,outerOverlap:Math.max(0,fb.bottom-limit),contentBottom,contentClearance:limit-contentBottom,text:footer.innerText,texts,controls,allVisibleTextUnclipped:texts.length>0&&texts.every(t=>t.rects.every(r=>r.inside&&r.hit)),allControlsAvailable:controls.length===2&&controls.every(c=>c.inside&&c.hit&&c.focusable),footerStyle:{paddingTop:style.paddingTop,paddingBottom:style.paddingBottom,borderTop:style.borderTopWidth,borderBottom:style.borderBottomWidth,overflow:style.overflow,fontFamily:style.fontFamily,fontSize:style.fontSize,lineHeight:style.lineHeight},viewport:[innerWidth,innerHeight],windowY:scrollY,theme:document.documentElement.dataset.theme,winter:document.documentElement.dataset.pqmWinter,activeView:root.hidden?'hidden':'history',documentHeight:document.documentElement.scrollHeight};}'''
def save(): (out/'RESULT.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf8')
try:
 q=queue.Queue();threading.Thread(target=lambda:q.put(p.stdout.readline()),daemon=True).start();ready=json.loads(q.get(timeout=100));report['fixture']=ready;url=ready['url']
 with sync_playwright()as engine:
  browser=engine.chromium.launch(executable_path='/usr/bin/chromium',headless=True);ctx=browser.new_context(viewport={'width':1536,'height':790},device_scale_factor=1,locale='uk-UA');ctx.route('**/*',lambda r:r.continue_()if r.request.url.startswith(url)else r.abort())
  login=ctx.request.post(url+'/api/login',data={'username':'v330.admin','password':'LocalV330FixtureOnly!'});assert login.status==200;k,v=login.headers['set-cookie'].split(';')[0].split('=',1);ctx.add_cookies([{'name':k,'value':v,'url':url}]);page=ctx.new_page();page.on('pageerror',lambda e:report['scriptErrors'].append(str(e)));page.goto(url+'?view=history',wait_until='networkidle');page.evaluate("()=>PqmThemeUI.apply('light')");page.evaluate('()=>{const c=document.getElementById("pqmWinterEnabled");c.checked=true;c.dispatchEvent(new Event("change",{bubbles:true}))}');page.wait_for_function('()=>document.documentElement.dataset.pqmWinter==="on"')
  page.evaluate(LOAD,{'module':'history','few':False});p.stdin.write('notice-on\n');p.stdin.flush();assert json.loads(p.stdout.readline())=={'command':'notice-on','status':'DONE'};page.evaluate('()=>PqmNazkRefreshNotice.refresh()');page.evaluate('()=>document.fonts.ready');page.evaluate('()=>new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)))')
  page.set_viewport_size({'width':1280,'height':720})
  page.evaluate('()=>document.fonts.ready')
  page.wait_for_function('''()=>{const root=document.getElementById('historyView'),f=root.querySelector('footer,.pagination'),b=document.getElementById('sandboxWarning');const rect=e=>{const r=e.getBoundingClientRect();return [r.x,r.y,r.width,r.height]};const text=[],w=document.createTreeWalker(f,NodeFilter.SHOW_TEXT);let n;while(n=w.nextNode()){if(n.textContent.trim()){const r=document.createRange();r.selectNodeContents(n);text.push(...Array.from(r.getClientRects()).map(b=>[b.x,b.y,b.width,b.height]));}}const v=JSON.stringify([rect(f),rect(b),...Array.from(f.querySelectorAll('button')).map(rect),...text]);const old=window.__pqmT1Stability;window.__pqmT1Stability={v,count:old&&old.v===v?old.count+1:0};return window.__pqmT1Stability.count>=3}''',polling='raf',timeout=20000)
  report['fontsReady']=True;report['consecutiveRelevantFramesStable']=True;last=0
  for target in(150,500,1000,2000):
   page.wait_for_timeout(target-last);last=target;legacy=page.evaluate(G,'#historyView');content=page.evaluate(CONTENT);report['samples'].append({'elapsedAfterResizeMS':target,'legacy':legacy,'content':content});save()
  assert all(s['content']['allVisibleTextUnclipped']and s['content']['allControlsAvailable']and s['content']['windowY']==0 for s in report['samples']),'ACTUAL_CONTENT_CLIPPED_OR_CONTROLS_UNAVAILABLE'
  settled=[{key:s['content'][key]for key in('footer','banner','contentBottom','viewport')}for s in report['samples'][-3:]];report['stableAfterResize']=all(x==settled[0]for x in settled);assert report['stableAfterResize'],'UNSTABLE_AFTER_RESIZE';page.screenshot(path=str(out/'history-resize-stable.png'))
  # Native mouse next and keyboard previous; no direct handler calls or data mutation.
  before=page.locator('#historyRows tr').first.inner_text();assert page.locator('#historyPrev').is_disabled()and page.locator('#historyNext').is_enabled()
  with page.expect_response(lambda r:'/api/application-history?'in r.url and r.request.method=='GET')as pending:page.locator('#historyNext').click()
  response=pending.value;data=response.json();assert response.status==200 and data['page']==2;page.wait_for_function('(id)=>historyItems[0]?.id===id',arg=data['items'][0]['id']);assert page.locator('#historyRows tr').first.inner_text()!=before
  report['actions'].append({'action':'mouseNext','HTTP':response.status,'request':response.url.removeprefix(url),'page':data['page'],'firstID':data['items'][0]['id'],'content':page.evaluate(CONTENT)})
  page.locator('#historyPrev').focus()
  with page.expect_response(lambda r:'/api/application-history?'in r.url and r.request.method=='GET')as pending:page.keyboard.press('Enter')
  response=pending.value;data=response.json();assert response.status==200 and data['page']==1;page.wait_for_function('(id)=>historyItems[0]?.id===id',arg=data['items'][0]['id']);assert page.locator('#historyRows tr').first.inner_text()==before
  report['actions'].append({'action':'keyboardPrevious','HTTP':response.status,'request':response.url.removeprefix(url),'page':data['page'],'firstID':data['items'][0]['id'],'content':page.evaluate(CONTENT)})
  scroller=page.locator('#historyRows').locator('..').locator('..');assert scroller.evaluate('e=>e.querySelector("#historyRows")!==null');scroller.hover(position={'x':400,'y':160});before_scroll=scroller.evaluate('e=>({top:e.scrollTop,left:e.scrollLeft})');head=page.locator('#historyView thead th').first.bounding_box();page.mouse.wheel(0,500);page.wait_for_timeout(200);after_scroll=scroller.evaluate('e=>({top:e.scrollTop,left:e.scrollLeft})');after_head=page.locator('#historyView thead th').first.bounding_box();assert after_scroll['top']>before_scroll['top']and page.evaluate('scrollY')==0 and abs(head['y']-after_head['y'])<2
  page.mouse.wheel(500,0);page.wait_for_timeout(200);horizontal=scroller.evaluate('e=>({top:e.scrollTop,left:e.scrollLeft,scrollWidth:e.scrollWidth,clientWidth:e.clientWidth})');assert horizontal['left']>after_scroll['left']
  report['scroll']={'before':before_scroll,'afterVertical':after_scroll,'afterHorizontal':horizontal,'headBefore':head,'headAfter':after_head,'windowY':page.evaluate('scrollY'),'originalStickyThresholdUnchanged':2,'content':page.evaluate(CONTENT)};page.screenshot(path=str(out/'history-after-scroll-and-pagination.png'));assert all(a['content']['allVisibleTextUnclipped']and a['content']['allControlsAvailable']for a in report['actions'])and report['scroll']['content']['allVisibleTextUnclipped']and report['scroll']['content']['allControlsAvailable']and not report['scriptErrors']
  report['browserVersion']=browser.version;report['runtime']=page.evaluate('()=>({userAgent:navigator.userAgent,devicePixelRatio,platform:navigator.platform})');report['status']='PASS_F21_CURRENT_PRACTICAL_ACCESS_V1';browser.close()
except BaseException:
 report['traceback']=traceback.format_exc()
 try:
  if page:page.screenshot(path=str(out/'failure.png'));report['failureHTML']=page.content()
 except Exception:pass
finally:
 try:stdout,stderr=p.communicate('STOP\n',timeout=30)
 except BaseException:p.terminate();stdout,stderr=p.communicate(timeout=10)
 (out/'stdout.log').write_text(stdout,encoding='utf8');(out/'stderr.log').write_text(stderr,encoding='utf8');report['fixtureExit']=p.returncode
 try:
  source_after=source();assert source_before==source_after;report['sourceAfter']=source_after;report['sourceBinding']={x.relative_to(C).as_posix():hashlib.sha256(x.read_bytes()).hexdigest()for x in C.rglob('*')if x.is_file()}
 except BaseException:
  report['status']='ERROR';report['sourceFailure']=traceback.format_exc()
 save()
print(json.dumps({'status':report['status'],'fixtureExit':report['fixtureExit'],'stable':report.get('stableAfterResize'),'overlaps':[x['content']['outerOverlap']for x in report['samples']],'clearances':[x['content']['contentClearance']for x in report['samples']],'traceback':report.get('traceback')}));raise SystemExit(0 if report['status']=='PASS_F21_CURRENT_PRACTICAL_ACCESS_V1'and p.returncode==0 else 1)
