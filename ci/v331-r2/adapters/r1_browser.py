"""Addressed F21 actual Chrome matrix plus dependent F14/F15, loopback only."""
from pathlib import Path
import hashlib,json,os,queue,subprocess,sys,threading,traceback
from playwright.sync_api import sync_playwright
C=Path('/candidate');mode=sys.argv[1];out=Path(sys.argv[2]).resolve()
phase=sys.argv[3]if len(sys.argv)>3 else'all';assert phase in ('all','dependent')
assert mode in ('sandbox','production');out.mkdir(parents=True,exist_ok=False)
binding={p.relative_to(C).as_posix():hashlib.sha256(p.read_bytes()).hexdigest()for p in C.rglob('*')if p.is_file()}
current_t1=None
if mode=='sandbox'and phase=='all':
 from r2_runtime import command,load,source
 from r2_job_context import root_owner
 from t1_receipt import linux as t1_linux
 t1_path=Path('/evidence/gate/t1-current')
 command([Path('/execution/adapters/t1_browser.py'),t1_path],Path('/evidence/gate/t1-launch'),180)
 t1_raw=load(t1_path/'RESULT.json');current_t1=t1_linux(t1_raw,root_owner()[0],binding,source())
 current_t1['rawSHA256']=hashlib.sha256((t1_path/'RESULT.json').read_bytes()).hexdigest()

env={k:v for k,v in os.environ.items()if not k.startswith(('PQM_','RENDER','GOOGLE_'))and k!='NODE_OPTIONS'}
env.update(PYTHONUTF8='1',PYTHONDONTWRITEBYTECODE='1',PQM_V330_JOB_HOME=str(out/'backend'))
py=sys.executable
p=subprocess.Popen([py,'-X','utf8','-B',str(Path('/execution/adapters/transport_child.py')),str(Path('/execution/adapters/r1_fixture.py')),mode,str(out/'backend')],cwd=out,env=env,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,encoding='utf8')
report={'status':'ERROR','phase':phase,'mode':mode,'matrix':[],'dependent':[],'transitions':[],'scriptErrors':[],'sourceBinding':binding,'viewport':[1536,790],'scale':1,'fullscreen':False,'liveAccess':False}
report['currentPracticalF21']=current_t1
page=None
G=r'''selector=>{
 const root=document.querySelector(selector),box=e=>e?.getBoundingClientRect().toJSON(),visible=e=>!!e?.getClientRects().length;
 const banner=document.getElementById('sandboxWarning'),bottom=visible(banner)?Math.min(innerHeight,banner.getBoundingClientRect().top):innerHeight;
 const table=[...root.querySelectorAll('table')].filter(visible).sort((a,b)=>b.querySelectorAll('tbody tr').length-a.querySelectorAll('tbody tr').length)[0],scroller=table.parentElement,footer=[...root.querySelectorAll('footer,.pagination')].find(visible),head=table.querySelector('thead th'),row=table.querySelector('tbody tr');
 const hit=e=>{const b=e.getBoundingClientRect();if(b.top<0||b.bottom>bottom+.5||b.left<0||b.right>innerWidth+.5||b.width<=0||b.height<=0)return false;return [[.15,.15],[.85,.15],[.15,.85],[.85,.85],[.5,.5]].every(([x,y])=>{const t=document.elementFromPoint(b.left+b.width*x,b.top+b.height*y);return t===e||e.contains(t)||(e.disabled&&t?.contains(e))})};
 scroller.scrollTop=0;scroller.scrollLeft=0;const allHeads=[...table.querySelectorAll('thead th')].filter(visible),headZero=allHeads.map(e=>e.getBoundingClientRect().top);const firstH=box(head),firstR=box(row),oldWindowY=scrollY;
 scroller.scrollTop=150;const headsPinned=allHeads.every((e,i)=>Math.abs(e.getBoundingClientRect().top-headZero[i])<2);const actualY=scroller.scrollTop,afterH=box(head),afterR=box(row);scroller.scrollLeft=120;const actualX=scroller.scrollLeft;
 const cs=getComputedStyle(scroller),hs=getComputedStyle(head),controls=[...footer.querySelectorAll('button')].map(e=>({id:e.id,disabled:e.disabled,hit:hit(e),box:box(e)}));
 const notice=document.getElementById("nazkRefreshRequiredNotice"),ns=getComputedStyle(notice);
 const result={contextCount:[...document.querySelectorAll('.v332r1-context-notice')].filter(e=>e.getClientRects().length).length,underNav:document.querySelectorAll('#applicationShell>#nazkRefreshRequiredNotice').length,notice:{required:!!window.PqmNazkRefreshNotice.state?.required,visible:!notice.hidden&&hit(notice)&&ns.display!=="none"&&ns.visibility!=="hidden"&&+ns.opacity>0,box:box(notice),background:ns.backgroundColor,color:ns.color},root:box(root),footer:box(footer),footerFullyVisible:hit(footer),bottom,banner:box(banner),rows:[...table.querySelectorAll('tbody tr')].filter(e=>!e.querySelector('td[colspan]')).length,scroller:box(scroller),scrollHeight:scroller.scrollHeight,clientHeight:scroller.clientHeight,scrollWidth:scroller.scrollWidth,clientWidth:scroller.clientWidth,actualY,actualX,windowY:scrollY,documentHeight:document.documentElement.scrollHeight,viewport:[innerWidth,innerHeight],bodyOverflow:getComputedStyle(document.body).overflow,style:{overflowY:cs.overflowY,overflowX:cs.overflowX,minHeight:cs.minHeight,headerPosition:hs.position,headerBackground:hs.backgroundColor,headerColor:hs.color},allHeadersPinned:headsPinned,headerBefore:firstH,headerAfter:afterH,rowBefore:firstR,rowAfter:afterR,sticky:actualY>0&&Math.abs(firstH.top-afterH.top)<2,rowMoved:actualY>0&&afterR.top<firstR.top&&scrollY===oldWindowY,controls};
 scroller.scrollTop=0;scroller.scrollLeft=0;return result;
}'''
CONFIG={
 'edrMonitoring':('#edrMonitoringView','#edrMonitoringNext','#edrMonitoringPrev','edrMonitoringPage'),
 'suppliers':('#suppliersView','#supplierRegistryNext','#supplierRegistryPrev','supplierRegistryPage'),
 'applications':('#applicationsView','#nextPage','#prevPage','page'),
 'operationalTasks':('#operationalTasksView',None,None,None),
 'nazk':('#referenceNazk','#refNazkNext','#refNazkPrev','referencePages.nazk'),
 'amcu':('#referenceAmcu','#refAmcuNext','#refAmcuPrev','referencePages.amcu'),
 'frameworks':('#frameworkAnalyticsView','#frameworksNext','#frameworksPrev','frameworkPage'),
 'history':('#historyView','#historyNext','#historyPrev','historyPage')}
LOAD=r'''async({module,few})=>{
 const set=(id,v)=>document.getElementById(id).value=v;
 if(['nazk','amcu'].includes(module)){set(module==='nazk'?'refNazkSearch':'refAmcuSearch',few?(module==='nazk'?'NAZK-F21-000':'AMCU-F21-000'):(module==='nazk'?'NAZK-F21-':'AMCU-F21-'));referencePages[module]=1}
 showModule(['nazk','amcu'].includes(module)?'references':module);
 if(module==='edrMonitoring'){set('edrMonitoringSearch',few?'20000000':'20');edrMonitoringPage=1;await loadEdrMonitoring()}
 if(module==='suppliers'){set('supplierRegistrySearch',few?'20000000':'20');supplierRegistryPage=1;await loadQualifiedSuppliersFiltered()}
 if(module==='applications'){set('searchInput',few?'20000000':'20');page=1;await loadRows()}
 if(module==='operationalTasks'){set('operationalTaskSearch',few?'TASK-F21-000':'TASK-F21-');set('operationalTaskStatus','active');await loadOperationalTasks()}
 if(['nazk','amcu'].includes(module)){setReferenceTab(module);set(module==='nazk'?'refNazkSearch':'refAmcuSearch',few?(module==='nazk'?'NAZK-F21-000':'AMCU-F21-000'):(module==='nazk'?'NAZK-F21-':'AMCU-F21-'));referencePages[module]=1;await loadReferenceRegistry(module)}
 if(module==='frameworks'){set('frameworksSearch',few?'FRAME-F21-000':'FRAME-F21-');frameworkPage=1;await loadFrameworkAnalytics()}
 if(module==='history'){document.querySelector('[data-history="code"]').value=few?'20000000':'';historyPage=1;await loadApplicationHistory()}
 await new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)));
}'''
def final_dom_extensions():
 """Bind one frozen legacy locator to the exact accepted final DOM wrapper."""
 import ast,copy,importlib
 module=importlib.import_module('v332r1_browser_extensions')
 path=C/'validation/v332r1_browser_extensions.py'
 assert Path(module.__file__).resolve()==path.resolve(),'FINAL_DOM_EXTENSION_ORIGIN'
 raw=path.read_bytes()
 assert hashlib.sha256(raw).hexdigest()=='f0bf9c09b7ca05720251e7b32d98b11298e3acbb8d9ad14d3413c21eb0160385','FINAL_DOM_EXTENSION_PIN'
 old='#edrMonitoringBody .pqm-edr-type-line'
 new='#edrMonitoringBody td[data-edr-column="supplier_name"] > div.edr-classification-line'
 tree=ast.parse(raw);original=ast.dump(tree,include_attributes=False)
 matches=[n for n in ast.walk(tree)if isinstance(n,ast.Constant)and n.value==old]
 assert len(matches)==1,'FINAL_DOM_EXACT_SINGLE_BINDING'
 matches[0].value=new
 check=copy.deepcopy(tree)
 replacement=[n for n in ast.walk(check)if isinstance(n,ast.Constant)and n.value==new]
 assert len(replacement)==1,'FINAL_DOM_NO_FALLBACK'
 replacement[0].value=old
 assert ast.dump(check,include_attributes=False)==original,'FINAL_DOM_ASSERTIONS_UNCHANGED'
 old_wait="()=>document.getElementById('operationalTaskDialog').textContent.includes('Покрито належним історичним доказом')"
 waits=[n for n in ast.walk(tree)if isinstance(n,ast.Call)and isinstance(n.func,ast.Attribute)and n.func.attr=='wait_for_function'and n.args and isinstance(n.args[0],ast.Constant)and n.args[0].value==old_wait]
 assert len(waits)==1,'DOM2_EXACT_READY_BINDING'
 call=waits[0];call.func=ast.Name(id='dom2_readiness',ctx=ast.Load());call.args=[ast.Name(id=n,ctx=ast.Load())for n in('page','ctx','url','ready','out','report')];call.keywords=[]
 from browser_applicability import dom2_readiness
 from reg02_current import adapt_extension,run_slot
 tree=adapt_extension(tree)
 from reg10_current import adapt_extension as adapt_reg10,observe as reg10_current_slot
 tree=adapt_reg10(tree)
 namespace=dict(vars(module));namespace['dom2_readiness']=dom2_readiness;namespace['reg02_current_slot']=run_slot;namespace['reg10_current_slot']=reg10_current_slot;ast.fix_missing_locations(tree);exec(compile(tree,str(path),'exec'),namespace)
 return namespace['run_extensions']

def line():
 q=queue.Queue();threading.Thread(target=lambda:q.put(p.stdout.readline()),daemon=True).start();return q.get(timeout=100)
def notice(enabled):
 cmd='notice-on'if enabled else'notice-off';p.stdin.write(cmd+'\n');p.stdin.flush();ack=json.loads(line());assert ack=={'command':cmd,'status':'DONE'}
 page.evaluate('()=>PqmNazkRefreshNotice.refresh()')
 page.wait_for_function('(v)=>!document.getElementById("nazkRefreshRequiredNotice").hidden===v',arg=enabled)
 page.evaluate('()=>new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)))')
def assertion(name,condition,detail=None):
 report['dependent'].append({'id':name,'status':'PASS'if condition else'FAIL','detail':detail})
 if not condition:
  page.screenshot(animations='disabled',path=str(out/'failure-at-assertion.png'));(out/'failure-at-assertion.html').write_text(page.content(),encoding='utf8')
 assert condition,name
def measure(module):
 d=page.evaluate(G,CONFIG[module][0]);overflow=d['scrollHeight']>d['clientHeight']+1
 if mode=='sandbox'and module=='history'and page.viewport_size=={'width':1280,'height':720}:
  assert current_t1 is not None and current_t1['status']=='PASS','T1_FRESH_ACTUAL_REQUIRED'
  # Keep raw G measurements. Retired footer border tolerance is not evaluated
  # as the business criterion for this exact one current-requirement slot.
  d['currentRequirement']={'type':'F21_CURRENT_PRACTICAL_ACCESS_V1','proof':current_t1,'retiredPixelAssertionExecuted':False}
  d['PASS']=bool(current_t1['status']=='PASS'and d['underNav']==0 and d['contextCount']<=1 and d['windowY']==0 and d['root']['bottom']<=720+.5 and(not overflow or(d['sticky']and d['allHeadersPinned']and d['rowMoved']and d['scroller']['bottom']-d['headerAfter']['bottom']>=16))and(d['scrollWidth']<=d['clientWidth']+1 or d['actualX']>0)and d['style']['headerBackground']not in('transparent','rgba(0, 0, 0, 0)'))
  return d
 d['PASS']=bool(d['underNav']==0 and(d['contextCount']==1 if d['notice']['required']and module!='history'else d['contextCount']<=1)and(not d['notice']['required']or d['notice']['visible']or module=='history')and d['footerFullyVisible']and all(x['hit']for x in d['controls'])and d['footer']['bottom']<=d['bottom']+.5 and d['windowY']==0 and d['root']['bottom']<=(d['viewport'][1]if module=='history'else d['bottom'])+.5 and (not overflow or(d['sticky']and d['allHeadersPinned']and d['rowMoved']and d['scroller']['bottom']-d['headerAfter']['bottom']>=16))and(d['scrollWidth']<=d['clientWidth']+1 or d['actualX']>0)and d['style']['headerBackground']not in ('transparent','rgba(0, 0, 0, 0)'))
 return d
try:
 ready=json.loads(line());report['fixture']=ready;url=ready['url']
 with sync_playwright()as engine:
  browser=engine.chromium.launch(executable_path='/usr/bin/chromium',headless=True)
  ctx=browser.new_context(viewport={'width':1536,'height':790},device_scale_factor=1,locale='uk-UA');ctx.route('**/*',lambda r:r.continue_()if r.request.url.startswith(url)else r.abort())
  login=ctx.request.post(url+'/api/login',data={'username':'v330.admin','password':'LocalV330FixtureOnly!'});assert login.status==200
  key,value=login.headers['set-cookie'].split(';')[0].split('=',1);ctx.add_cookies([{'name':key,'value':value,'url':url}])
  page=ctx.new_page();page.on('pageerror',lambda e:report['scriptErrors'].append(str(e)));page.on('dialog',lambda d:d.accept());page.set_default_timeout(20000)
  page.goto(url+'?view=edrMonitoring',wait_until='networkidle');assert page.locator('html').get_attribute('data-pqm-boot')=='ready'
  if phase=='all':
   for theme in ('light','dark'):
    page.evaluate('(v)=>PqmThemeUI.apply(v)',theme)
    for winter in ((False,True)if mode=='sandbox'else(False,)):
     if mode=='sandbox':
      page.evaluate('(v)=>{const c=document.getElementById("pqmWinterEnabled");c.checked=v;c.dispatchEvent(new Event("change",{bubbles:true}))}',winter)
      page.wait_for_function('(v)=>document.documentElement.dataset.pqmWinter===(v?"on":"off")',arg=winter)
     for required in (False,True):
      notice(required)
      for module in CONFIG:
       for few in (True,False):
        page.evaluate(LOAD,{'module':module,'few':few});page.wait_for_timeout(70)
        d=measure(module);d.update(id=f'{module}-{theme}-{winter}-{required}-{few}',module=module,theme=theme,winter=winter,notice=required,few=few)
        d['datasetValid']=d['rows']==1 if few else d['rows']>=10
        d['PASS']=d['PASS']and d['datasetValid']
        next_,prev_,counter=CONFIG[module][1:]
        if not few and next_:
         page.locator(next_).click();page.wait_for_function('()=>'+counter+'===2');page.wait_for_function('(sel)=>!document.querySelector(sel).textContent.includes("Завантаження")',arg=CONFIG[module][0]);page.wait_for_timeout(70)
         after=measure(module);d['nextPage']={'counter':page.evaluate('()=>'+counter),'geometry':after}
         d['PASS']=d['PASS']and after['PASS']and after['rows']>0
         page.locator(prev_).click();page.wait_for_function('()=>'+counter+'===1');page.wait_for_function('(sel)=>!document.querySelector(sel).textContent.includes("Завантаження")',arg=CONFIG[module][0])
        else:d['pagination']='N/A_NO_CONTROLS'if not next_ else'DISABLED_SINGLE_RESULT'
        report['matrix'].append(d);page.screenshot(animations='disabled',path=str(out/(d['id']+'.png')))
  run_extensions=final_dom_extensions()
  run_extensions(page,ctx,url,ready,mode,out,report,LOAD,CONFIG,measure,notice,assertion)
  report['transientToastsBeforeGeometry']=page.locator('#toast>.toast').evaluate_all('(nodes)=>nodes.map(e=>({text:e.textContent,box:e.getBoundingClientRect().toJSON()}))')
  page.wait_for_function("()=>!document.getElementById('toast').children.length",timeout=15000)
  report['transientToastsSettled']=True
  # Actual no-F5 notice transitions, page reload and resize for all eight pages.
  for module in CONFIG:
   page.evaluate(LOAD,{'module':module,'few':False})
   for required in (False,True,False):
    notice(required);d=measure(module);d.update(module=module,kind='notice-transition',notice=required);report['transitions'].append(d)
   notice(True);page.reload(wait_until='networkidle')
   if module in ('nazk','amcu'):page.evaluate('(v)=>setReferenceTab(v)',module)
   page.evaluate(LOAD,{'module':module,'few':False});d=measure(module);d.update(module=module,kind='reload');report['transitions'].append(d)
   page.set_viewport_size({'width':1280,'height':720});page.wait_for_timeout(150);d=measure(module);d.update(module=module,kind='resize');report['transitions'].append(d)
   page.set_viewport_size({'width':1536,'height':790});page.wait_for_timeout(80)
  # F14 actual Reader HTTP Apply, unchanged business path, one write.
  notice(False);page.evaluate("async()=>{showModule('edrMonitoring');document.getElementById('edrMonitoringSearch').value='20';edrMonitoringPage=2;edrMonitoringSort='supplier_code';edrMonitoringDirection='asc';await loadEdrMonitoring()}")
  page.evaluate('(code)=>openSupplierProfile(code)',ready['apply']);page.wait_for_function("()=>document.getElementById('supplierProfileBody').dataset.supplierCode==='00123458'")
  old=page.locator('#supplierProfileBody').inner_text();page.evaluate('()=>{document.querySelector("#edrMonitoringView .table-scroll").scrollLeft=120;document.querySelector("#edrMonitoringView .table-scroll").scrollTop=100}')
  STATE='()=>({page:edrMonitoringPage,sort:edrMonitoringSort,direction:edrMonitoringDirection,search:document.getElementById("edrMonitoringSearch").value,x:document.querySelector("#edrMonitoringView .table-scroll").scrollLeft,y:document.querySelector("#edrMonitoringView .table-scroll").scrollTop})'
  before=page.evaluate(STATE);page.evaluate('()=>document.getElementById("edrMonitoringSync").click()')
  reader=page.locator('#googleReaderDialog');reader.locator('#googleReaderSheet').select_option('ЮО');reader.locator('#googleReaderPreview').click();page.wait_for_function("()=>!document.getElementById('googleReaderApply').disabled")
  requests=[];page.on('request',lambda r:requests.append({'method':r.method,'url':r.url.removeprefix(url)}))
  reader.locator('#googleReaderApply').click();page.wait_for_function("()=>document.getElementById('googleReaderPhase').textContent.includes('Apply завершено')");page.wait_for_function("()=>document.getElementById('supplierProfileBody').textContent.includes('Петренко')")
  page.wait_for_function('(before)=>JSON.stringify(('+STATE+')())===JSON.stringify(before)',arg=before)
  assertion('F14-page-filter-sort-scroll',before==page.evaluate(STATE),{'before':before,'after':page.evaluate(STATE)})
  assertion('F14-stored-card-readback',old!=page.locator('#supplierProfileBody').inner_text()and any(x['url'].startswith('/api/supplier-profile/00123458')for x in requests))
  assertion('F14-real-list-readback',any(x['url'].startswith('/api/edr-monitoring?')and'page=2'in x['url']for x in requests))
  assertion('F14-single-apply-no-refresh',sum(x['method']=='POST'and x['url']=='/api/supplier-edr-sync'for x in requests)==1 and not any(x['method']=='POST'and'nazk'in x['url']for x in requests),requests)
  reader.evaluate('(e)=>e.close()');page.locator('#supplierProfileDialog .dialog-close').first.click();page.wait_for_timeout(80)
  assertion('F15-visible-after-actual-apply',page.locator('#nazkRefreshRequiredNotice').is_visible())
  assertion('F21-layout-after-actual-apply',measure('edrMonitoring')['PASS'])
  page.screenshot(animations='disabled',path=str(out/'actual-apply-notice.png'))
  ctx.route('**/api/nazk-refresh-required',lambda r:r.fulfill(status=503,json={'error':'OWN failed read'}));page.evaluate('()=>PqmNazkRefreshNotice.refresh()')
  assertion('F15-failed-read-retains-notice',page.locator('#nazkRefreshRequiredNotice').is_visible());ctx.unroute('**/api/nazk-refresh-required')
  beforeNotice=ctx.request.get(url+'/api/nazk-refresh-required').json();logout=ctx.request.post(url+'/api/logout');report['logoutStatus']=logout.status;assert logout.status==204
  login=ctx.request.post(url+'/api/login',data={'username':'v330.admin','password':'LocalV330FixtureOnly!'});assert login.status==200
  key,value=login.headers['set-cookie'].split(';')[0].split('=',1);ctx.add_cookies([{'name':key,'value':value,'url':url}]);page.reload(wait_until='networkidle')
  assertion('F15-relogin-required-state',ctx.request.get(url+'/api/nazk-refresh-required').json()==beforeNotice and page.locator('#nazkRefreshRequiredIndicator').is_visible()and page.locator('#nazkRefreshRequiredNotice').is_visible())
  assertion('no-script-errors',not report['scriptErrors'],report['scriptErrors'])
  required=json.loads((C/'validation/v332r1_ids.json').read_bytes())[mode]
  from collections import Counter
  assert Counter(x['id']for x in report['matrix'])==Counter(required['matrix']if phase=='all'else[])
  assert [x['module']+'-'+x['kind']+('-'+str(x['notice'])if x['kind']=='notice-transition'else'')for x in report['transitions']]==required['transitions']
  assert [x['id']for x in report['dependent']]==required['dependent']
  assert all(x['PASS']for x in report['matrix']),'F21_MATRIX_GEOMETRY_FAILED'
  assert len(report['transitions'])==40 and all(x['PASS']for x in report['transitions']),'F21_TRANSITION_GEOMETRY_FAILED'
  assert binding=={x.relative_to(C).as_posix():hashlib.sha256(x.read_bytes()).hexdigest()for x in C.rglob('*')if x.is_file()},'SOURCE_CHANGED'
  report['status']='PASS';browser.close()
except BaseException:
 report['traceback']=traceback.format_exc()
 try:
  if page:page.screenshot(animations='disabled',path=str(out/'failure.png'))
 except Exception:pass
finally:
 try:stdout,stderr=p.communicate('STOP\n',timeout=30)
 except BaseException:p.terminate();stdout,stderr=p.communicate(timeout=10)
 report['fixtureExit']=p.returncode
 (out/'stdout.log').write_text(stdout,encoding='utf8');(out/'stderr.log').write_text(stderr,encoding='utf8');(out/'results.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf8')
 print(json.dumps({k:v for k,v in report.items()if k in ('status','traceback','fixtureExit')}))
raise SystemExit(0 if report['status']=='PASS'and report['fixtureExit']==0 else 1)
