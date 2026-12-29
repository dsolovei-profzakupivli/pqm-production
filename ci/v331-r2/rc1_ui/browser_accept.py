READINESS_JS="() => {\n  const d=window.__rc1Readiness={version:'RC1_READINESS_V1',sequence:0,reconcileSequence:0,reconciles:[],records:[],active:new Map(),trace:[],errors:[]};\n  d.state=()=>({module:activeModule,search:document.getElementById('searchInput').value,\n    filters:currentFilterParams(),page,pages,total,loading,generation:loadRowsGeneration,\n    profilesMetadataReady,applicationsRegistryInitialized,\n    initializationPending:Boolean(applicationsRegistryInitialization),registryReloadPending:Boolean(registryReloadPromise),\n    current:applicationRowsCurrent(),rowIDs:rows.map(r=>r.id),\n    domIDs:[...document.querySelectorAll('#applicationsTable tbody tr[data-id]')].map(r=>r.dataset.id),\n    bodyText:document.querySelector('#applicationsTable tbody')?.textContent,\n    latestLoad:d.records.filter(r=>r.generation===loadRowsGeneration).map(r=>({sequence:r.sequence,generation:r.generation,start:r.start,end:r.end??null,returned:r.returned??null,error:r.error??null})).at(-1)||null,activeLoads:[...d.active.keys()]});\n  const original=loadRows;\n  loadRows=function(...args){\n    const r={sequence:++d.sequence,start:performance.now(),before:d.state(),stack:new Error().stack};\n    const p=original.apply(this,args);if(!p||typeof p.then!=='function')throw Error('ORIGINAL_LOAD_PROMISE_REQUIRED');\n    r.generation=loadRowsGeneration;d.active.set(r.sequence,r);d.records.push(r);\n    p.then(value=>{r.end=performance.now();r.returned=value;d.active.delete(r.sequence);r.after=d.state()},error=>{r.end=performance.now();r.error=String(error);d.active.delete(r.sequence);d.errors.push(String(error))});\n    return p;\n  };\n  d.bootstrap=async()=>{\n    await authReady;\n    const pending=applicationsRegistryInitialization;\n    if(pending)await pending;\n    if(!applicationsRegistryInitialized||!profilesMetadataReady)await initializeApplicationsRegistry();\n    if(!applicationsRegistryInitialized||!profilesMetadataReady)throw Error('REGISTRY_BOOTSTRAP_NOT_COMPLETE');\n  };\n  d.ready=()=>{\n    const s=d.state();return (!s.latestLoad||(s.latestLoad.returned===true&&s.latestLoad.error===null))&&!s.initializationPending&&!s.registryReloadPending&&!s.loading&&s.current&&\n      s.profilesMetadataReady&&s.applicationsRegistryInitialized&&!s.activeLoads.length&&\n      JSON.stringify(s.rowIDs)===JSON.stringify(s.domIDs)&&s.module==='applications'&&d.errors.length===0;\n  };\n  d.capture=()=>{\n    if(!d.ready()||!d.state().latestLoad||d.state().latestLoad.returned!==true)throw Error('RC1_READINESS_NOT_SATISFIED');\n    const s=d.state();const geom=()=>{const sc=document.getElementById('tableScroll'),t=document.getElementById('applicationsTable'),f=document.getElementById('nextPage').parentElement;return {scroll:sc.getBoundingClientRect().toJSON(),table:t.getBoundingClientRect().toJSON(),footer:f.getBoundingClientRect().toJSON(),columns:getCols().map(c=>[c.key,c.width]),height:innerHeight,doc:document.documentElement.scrollHeight}};\n    return {state:s,geometry:geom(),sequence:d.sequence};\n  };\n  const reconcileOriginal=reconcileInlineDraft;\n  reconcileInlineDraft=function(...args){\n    const r={sequence:++d.reconcileSequence,start:performance.now(),settled:false};\n    const p=reconcileOriginal.apply(this,args);if(!p||typeof p.then!=='function')throw Error('ORIGINAL_RECONCILE_PROMISE_REQUIRED');\n    r.promise=p;d.reconciles.push(r);p.then(()=>{r.settled=true;r.end=performance.now()},e=>{r.settled=true;r.error=String(e);d.errors.push(String(e))});return p;\n  };\n  d.reconcileDone=async after=>{\n    const rs=d.reconciles.filter(r=>r.sequence>after);\n    if(rs.length!==1||rs[0].sequence!==after+1)throw Error('READINESS_EXACT_RECONCILE_INVOCATION');\n    await rs[0].promise;if(!rs[0].settled||rs[0].error)throw Error('READINESS_RECONCILE_NOT_COMPLETE');\n  };\n  return d.version;\n}\n"
READBACK_OBSERVER_JS="() => {\n  if (window.__rc1ReadbackObserver) throw Error('OBSERVER_ALREADY_INSTALLED');\n  const original = {reconcileInlineDraft, refreshOneRow, loadRows};\n  const o = window.__rc1ReadbackObserver = {\n    version: 'RC1_READBACK_COMPLETION_V1', records: [], sequence: 0, dispatch: null,\n    nonce: [...crypto.getRandomValues(new Uint8Array(16))].map(x=>x.toString(16).padStart(2,'0')).join('')\n  };\n  const ensure = (ok, label) => { if (!ok) throw Error(label); };\n  const event = (r, name) => r.events.push({event:name, at:performance.now(), sequence:r.sequence, id:r.id, key:r.key});\n  const thenable = p => p && typeof p.then === 'function';\n  o.ticket = (id, key) => {\n    ensure(id === 'v330-92002101' && ['protocolOfficer','managerName'].includes(key), 'READBACK_EXACT_TARGET');\n    return {id, key, after:o.sequence, nonce:o.nonce};\n  };\n  o.target = t => {\n    ensure(t.nonce === o.nonce, 'READBACK_FOREIGN_PAGE');\n    const rs = o.records.filter(r=>r.sequence>t.after && r.id===t.id && r.key===t.key);\n    ensure(rs.length === 1 && rs[0].sequence === t.after+1, 'READBACK_EXACT_ONE_INVOCATION');\n    return rs[0];\n  };\n  o.snapshot = t => {\n    const r=o.target(t);\n    return {version:o.version, nonce:o.nonce, sequence:r.sequence, after:t.after, id:r.id, key:r.key,\n      complete:r.settled, error:r.error, refreshCount:r.refreshCount, loadCount:r.loadCount,\n      refreshComplete:r.refreshComplete, loadComplete:r.loadComplete,\n      originalPromiseObserved:r.originalPromiseObserved, events:r.events.map(e=>({...e}))};\n  };\n  o.finished = t => { try { return o.target(t).settled; } catch(e) { return false; } };\n  o.final = async t => {\n    const r=o.target(t); ensure(thenable(r.promise),'READBACK_ORIGINAL_PROMISE_REQUIRED');\n    await r.promise;\n    ensure(r.settled && r.error===null && r.refreshCount===1 && r.loadCount===1 && r.refreshComplete && r.loadComplete,\n      'READBACK_FULL_CHAIN_REQUIRED');\n    return o.snapshot(t);\n  };\n  reconcileInlineDraft = function(state, ...rest) {\n    const id=String(state?.id), key=state?.key;\n    ensure(id==='v330-92002101' && ['protocolOfficer','managerName'].includes(key), 'READBACK_EXACT_TARGET');\n    ensure(inlineDrafts.get(JSON.stringify([id,key]))===state, 'READBACK_ACTUAL_DRAFT_IDENTITY');\n    ensure(!o.records.some(r=>!r.settled), 'READBACK_CONCURRENT_INVOCATION');\n    const r={sequence:++o.sequence,id,key,settled:false,error:null,refreshCount:0,loadCount:0,\n      refreshComplete:false,loadComplete:false,originalPromiseObserved:false,events:[]};\n    o.records.push(r);event(r,'reconcile.begin');\n    let p;\n    try { p=original.reconcileInlineDraft.call(this,state,...rest);ensure(thenable(p),'READBACK_ORIGINAL_PROMISE_REQUIRED'); }\n    catch(e) {r.error=String(e);r.settled=true;event(r,'reconcile.error');throw e;}\n    r.promise=p;r.originalPromiseObserved=true;\n    p.then(()=>{r.settled=true;event(r,'reconcile.end');},e=>{r.error=String(e);r.settled=true;event(r,'reconcile.error');});\n    return p;\n  };\n  refreshOneRow = function(row, ...rest) {\n    const rs=o.records.filter(r=>!r.settled && r.id===String(row?.id));\n    ensure(rs.length===1, 'READBACK_REFRESH_INVOCATION_BINDING');const r=rs[0];\n    r.refreshCount++;event(r,'refresh.begin');ensure(o.dispatch===null,'READBACK_REFRESH_CONTEXT');\n    let p;o.dispatch=r;\n    try {p=original.refreshOneRow.call(this,row,...rest);ensure(thenable(p),'READBACK_REFRESH_PROMISE');}\n    finally {o.dispatch=null;}\n    p.then(()=>{r.refreshComplete=true;event(r,'refresh.end');},e=>{r.error=String(e);event(r,'refresh.error');});\n    return p;\n  };\n  loadRows = function(...args) {\n    const r=o.dispatch;const p=original.loadRows.apply(this,args);\n    if(r){r.loadCount++;event(r,'load.begin');ensure(thenable(p),'READBACK_LOAD_PROMISE');\n      p.then(()=>{r.loadComplete=true;event(r,'load.end');},e=>{r.error=String(e);event(r,'load.error');});}\n    return p;\n  };\n  const installed={reconcileInlineDraft,refreshOneRow,loadRows};\n  o.restore=()=>{\n    ensure(!o.records.some(r=>!r.settled), 'READBACK_RESTORE_PENDING');\n    ensure(reconcileInlineDraft===installed.reconcileInlineDraft && refreshOneRow===installed.refreshOneRow && loadRows===installed.loadRows,\n      'READBACK_RESTORE_BINDING');\n    reconcileInlineDraft=original.reconcileInlineDraft;refreshOneRow=original.refreshOneRow;loadRows=original.loadRows;\n    return {version:o.version,nonce:o.nonce,restored:reconcileInlineDraft===original.reconcileInlineDraft &&\n      refreshOneRow===original.refreshOneRow && loadRows===original.loadRows,invocations:o.sequence};\n  };\n  return {version:o.version,nonce:o.nonce};\n}\n"
from pathlib import Path
import hashlib,importlib.util,json,os,queue,subprocess,sys,threading,time,traceback,urllib.parse
R=Path(__file__).resolve().parent;mode=sys.argv[1];label=sys.argv[2];O=Path(os.environ['ACCEPT_OUTPUT']);O.mkdir(mode=0o700,exist_ok=False)
for name in ('home','tmp','job'):(O/name).mkdir(mode=0o700)
env=dict(os.environ)
env.update(HOME=str(O/'home'),TMP=str(O/'tmp'),TEMP=str(O/'tmp'),TMPDIR=str(O/'tmp'),ACCEPT_OUTPUT=str(O),PQM_V330_JOB_HOME=str(O/'job'),PQM_R2_TEST_MODE=mode,PYTHONUTF8='1',PYTHONDONTWRITEBYTECODE='1',PQM_ENABLE_SCHEDULER='0',PQM_ENABLE_PROZORRO_SCHEDULER='0',PQM_ENABLE_VIOLATION_SCHEDULER='0',PQM_ENABLE_NAZK_SCHEDULER='0',PQM_ENABLE_BROWSER='0',PQM_ENABLE_BIDS_UPDATE='0',PQM_BIDS_MODE='disabled')
Q=queue.Queue();checks=[];errors=[];network=[];browser=None;child=None;case=1;indications=[]
def save(n,d):(O/n).write_text(json.dumps(d,ensure_ascii=False,indent=2)+'\n',encoding='utf8')
def rpc(op,**data):
 child.stdin.write(json.dumps(dict(op=op,**data))+'\n');child.stdin.flush();return Q.get(timeout=45)
def consume():
 with (O/'host-stdout.log').open('w',encoding='utf8') as out:
  for line in child.stdout:
   out.write(line);out.flush()
   if line.startswith('ACCEPT '):Q.put(json.loads(line[7:]))
def check(id,ok,detail=None):
 checks.append({'id':'INDEPENDENT.'+id,'outcome':'PASS' if ok else 'FAIL','details':detail});save('PARTIAL.json',checks)
 print(json.dumps({'mode':mode,'id':id,'outcome':checks[-1]['outcome']}),flush=True)
 assert ok,'PRODUCT_CONTROL_FAIL: '+id
def snapshot():return rpc('snapshot')
def db(row=None):
 d=snapshot()['DB'];sid='v330-920021'+str(row or case).zfill(2)
 return {'field':next(x for x in d['fields'] if x['submission_id']==sid),'audit':[x for x in d['audit'] if x['submission_id']==sid]}
def count():return sum(e['method']=='PATCH' for e in snapshot()['events'])
try:
 err=(O/'host-stderr.log').open('w',encoding='utf8');python=Path(sys.executable)
 child=subprocess.Popen([str(python),'-X','utf8','-u','-B',str(R/'fixture_host.py')],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=err,text=True,encoding='utf8',env=env,cwd=O)
 reader=threading.Thread(target=consume,daemon=True);reader.start();save('HOST-START.json',{'pid':child.pid});ready=Q.get(timeout=80);save('READY.json',ready);url=ready['url']
 from playwright.sync_api import sync_playwright
 with sync_playwright() as pw:
  browser=pw.chromium.launch(executable_path='/usr/bin/chromium',headless=True,args=['--no-proxy-server','--disable-background-networking'])
  ctx=browser.new_context(viewport={'width':1536,'height':790},locale='uk-UA');ctx.route('**/*',lambda r:r.continue_() if urllib.parse.urlsplit(r.request.url).hostname in ('127.0.0.1','localhost','::1') else r.abort())
  def login(role='officer'):assert ctx.request.post(url+'/api/login',data={'username':'v330.'+role,'password':'LocalV330FixtureOnly!'}).status==200
  login();page=ctx.new_page();page.on('pageerror',lambda e:errors.append(str(e)));page.on('dialog',lambda d:d.accept())
  def response(r):
   if '/api/applications' in r.url and r.request.method in ('PATCH','POST'):network.append({'method':r.request.method,'url':r.url,'status':r.status,'body':r.request.post_data})
  page.on('response',response)
  readiness_snapshots=[]
  def await_registry_ready():
   page.wait_for_function('window.__rc1Readiness.ready()')
   page.evaluate('async()=>{await document.fonts.ready;await new Promise(requestAnimationFrame)}')
   page.wait_for_function('window.__rc1Readiness.ready()')
  def boot():
   page.goto(url,wait_until='domcontentloaded');page.wait_for_function("document.documentElement.dataset.pqmBoot==='ready'",timeout=60000)
   page.evaluate(READINESS_JS);page.evaluate('async()=>await window.__rc1Readiness.bootstrap()');await_registry_ready()

  def show(row):
   global case
   if row:case=row
   page.evaluate("async(code)=>{showModule('applications');document.getElementById('searchInput').value=code;page=1;await loadRows()}",'920021'+str(row).zfill(2) if row else '920021');page.wait_for_selector('td[data-key="notes"]');await_registry_ready()
  def cols():page.evaluate("()=>{for(const c of profile().columns)if(['notes','protocolNumber'].includes(c.key))c.visible=true;renderInPlace()}")
  def state(key='notes',row=None):return page.evaluate("""({id,key})=>{const r=rows.find(x=>x.id===id),s=inlineDraft(r||{id},key),td=[...document.querySelectorAll('tr[data-id]')].find(t=>t.dataset.id===id)?.querySelector('[data-key="'+key+'"]'),e=document.getElementById('saveState');return {draft:s?{base:s.base,value:s.value,status:s.status,revision:s.revision,flight:s.flight,observed:s.observed,message:s.message}:null,persisted:r?.[key],storedOfficer:r?.protocolOfficerStored,text:td?.textContent,editor:td?.querySelector('input,select')?.value,indicator:e.dataset.inlineState,color:getComputedStyle(e.querySelector('i')).backgroundColor}}""",{'id':'v330-920021'+str(row or case).zfill(2),'key':key})
  def begin(value,key='notes'):
   cell=page.locator('td[data-key="'+key+'"]').first;cell.scroll_into_view_if_needed();cell.click();inp=cell.locator('input');inp.fill(value);return inp
  def settle():page.wait_for_function("!document.getElementById('saveState').classList.contains('saving')",timeout=95000)
  def edit(value,key='notes',wait=True):
   inp=begin(value,key)
   page.evaluate("()=>{window.__rc1SaveStart=performance.now();window.__rc1Saving=null;const o=new MutationObserver(()=>{const e=document.getElementById('saveState');if(e.classList.contains('saving')||e.dataset.inlineState==='saving'){window.__rc1Saving=performance.now();o.disconnect()}});o.observe(document.getElementById('saveState'),{attributes:true,subtree:true})}")
   inp.press('Enter')
   if wait:
    settle();observed=page.evaluate('({start:window.__rc1SaveStart,observed:window.__rc1Saving})');assert observed['observed'] is not None
    base=time.monotonic_ns();indications.append({'kind':'saving','dispatch_ns':base,'observed_ns':base+int((observed['observed']-observed['start'])*1e6),'limitSeconds':1})
   return state(key)
  def action(kind,key='notes',row=None,wait_readback=True):
   ticket=page.evaluate('window.__rc1Readiness.reconcileSequence')if kind=='check'else None
   pop=page.locator('#inlineDraftActions')
   if pop.count() and pop.evaluate("e=>e.matches(':popover-open')"):pop.evaluate('(e)=>e.hidePopover()')
   page.locator('#saveState').click();name=json.dumps(['v330-920021'+str(row or case).zfill(2),key],separators=(',',':'))
   btn=next(x for x in page.locator('[data-inline-action="'+kind+'"]').all() if x.get_attribute('data-draft')==name);btn.click()
   if kind!='cancel':settle()
   if kind=='check'and wait_readback:
    page.evaluate('async t=>await window.__rc1Readiness.reconcileDone(t)',ticket);await_registry_ready()
  def cancel_all():
   while page.evaluate('inlineDrafts.size'):
    s=page.evaluate('[...inlineDrafts.values()].map(s=>({key:s.key,id:s.id}))[0]');action('cancel',s['key'],int(s['id'][-2:]))
  def geom():
   await_registry_ready()
   geometry=page.evaluate("""()=>{if(!window.__rc1Readiness.ready())throw Error('GEOMETRY_READINESS_REQUIRED');const s=document.getElementById('tableScroll'),t=document.getElementById('applicationsTable'),f=document.getElementById('nextPage').parentElement;return {scroll:s.getBoundingClientRect().toJSON(),table:t.getBoundingClientRect().toJSON(),footer:f.getBoundingClientRect().toJSON(),columns:getCols().map(c=>[c.key,c.width]),height:innerHeight,doc:document.documentElement.scrollHeight}}""")
   packet=page.evaluate('window.__rc1Readiness.capture()')
   assert packet['geometry']==geometry,'GEOMETRY_SNAPSHOT_CHANGED'
   packet.update(mode=mode,producerPID=os.getpid(),moduleSHA256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),source='e91c135f02970baba2843df4f0ec925b010934da')
   readiness_snapshots.append(packet);save('LAYOUT-READINESS.json',{'version':'RC1_LAYOUT_READINESS_V1','snapshots':readiness_snapshots})
   return geometry
  def observe_readback(key):
   identity='v330-920021'+str(case).zfill(2)
   ticket=page.evaluate("({id,key})=>window.__rc1ReadbackObserver.ticket(id,key)",{'id':identity,'key':key})
   action('check',key,wait_readback=False)
   base={'version':'RC1_READBACK_COMPLETION_V1','mode':mode,'id':identity,'key':key,'producerPID':os.getpid(),'moduleSHA256':hashlib.sha256(Path(__file__).read_bytes()).hexdigest()}
   early=base|{'kind':'EARLY','state':state(key),'completion':page.evaluate('(t)=>window.__rc1ReadbackObserver.snapshot(t)',ticket)}
   save('READBACK-EARLY-'+key+'.json',early)
   page.wait_for_function('(t)=>window.__rc1ReadbackObserver.finished(t)',arg=ticket)
   completion=page.evaluate('async(t)=>await window.__rc1ReadbackObserver.final(t)',ticket)
   final=base|{'kind':'FINAL','state':state(key),'completion':completion}
   save('READBACK-FINAL-'+key+'.json',final)
  def install_readback_observer():page.evaluate(READBACK_OBSERVER_JS)
  def restore_readback_observer():save('READBACK-OBSERVER-RESTORED.json',page.evaluate('()=>window.__rc1ReadbackObserver.restore()'))
  rpc('mode',values={'overlay':False});boot();show(0);base=geom();rpc('mode',values={'overlay':True});boot();show(0);new=geom()
  check('20a.baseline-layout',all(abs(base[p][k]-new[p][k])<1 for p in ('scroll','table','footer') for k in ('x','y','width','height')) and base['columns']==new['columns'],{'base':base,'successor':new});show(1);cols()
  initial=db();n=count();s=edit('Незалежне збереження '+mode);after=db()
  check('01.positive',count()==n+1 and after['field']['notes']=='Незалежне збереження '+mode and len(after['audit'])==len(initial['audit'])+1 and after['audit'][-1]['changed_by']=='v330.officer' and s['draft'] is None and s['indicator']=='saved',{'before':initial,'after':after,'UI':s})
  rpc('mode',values={'fault':'reject'});before=db();n=count();draft='  Точна чернетка «'+mode+'»  ';s=edit(draft)
  check('02.precommit-rejection',db()==before and count()==n+1 and s['draft']['status']=='error',{'UI':s,'DB':db()})
  check('05.draft-retention',s['draft']['value']==draft and s['text']==draft and s['persisted']==before['field']['notes'] and s['indicator']=='error',s)
  page.evaluate('()=>renderInPlace()');cell=page.locator('td[data-key="notes"]');cell.click();check('06.render-reopen',cell.locator('input').input_value()==draft,state());cell.locator('input').press('Tab');page.screenshot(path=str(O/'rejected-exact-draft.png'))
  rpc('mode',values={'fault':'normal'});n=count();before=db();action('retry');page.wait_for_function('inlineDrafts.size===0');after=db()
  check('13.explicit-retry',count()==n+1 and after['field']['notes']==draft.strip() and len(after['audit'])==len(before['audit'])+1 and after['audit'][-1]['changed_by']=='v330.officer',{'after':after,'UI':state()})
  rpc('mode',values={'fault':'drop-after'});n=count();before=db();s=edit('Відповідь втрачена після commit');after=db()
  check('07.unknown-committed',count()==n+1 and after['field']['notes']=='Відповідь втрачена після commit' and len(after['audit'])==len(before['audit'])+1 and after['audit'][-1]['changed_by']=='v330.officer' and s['draft']['status']=='unknown' and s['indicator']=='unknown',{'before':before,'after':after,'UI':s})
  before=db();n=count();action('check');page.wait_for_function("[...inlineDrafts.values()][0]?.observed==='Відповідь втрачена після commit'");s=state()
  check('09.readonly-reconcile',db()==before and count()==n and s['draft']['status']=='unknown' and s['persisted']==before['field']['notes'] and 'Авторство' in s['draft']['message'],s)
  page.evaluate('()=>renderInPlace()');time.sleep(.25);check('11.no-auto-replay',count()==n and state()['indicator']=='unknown',{'patches':count(),'UI':state()})
  page.screenshot(path=str(O/'committed-unknown.png'));before=db();action('cancel');check('12.explicit-cancel',db()==before and state()['draft'] is None,{'DB':db(),'UI':state()})
  rpc('mode',values={'fault':'drop-before'});before=db();n=count();s=edit('Без commit');check('08.unknown-without-commit',db()==before and count()==n+1 and s['draft']['status']=='unknown',{'UI':s,'DB':db()})
  rpc('foreign',row=1,value='Стороннє актуальне');n=count();action('check');page.wait_for_function("[...inlineDrafts.values()][0]?.status==='conflict'");s=state();check('10.foreign-conflict',s['draft']['value']=='Без commit' and s['draft']['observed']=='Стороннє актуальне' and count()==n and page.locator('[data-inline-action="retry"]').is_disabled(),s);action('cancel')
  rpc('mode',values={'fault':'reject'});edit('Поле А');edit('Поле Б','protocolNumber');check('14.two-fields',page.evaluate('inlineDrafts.size')==2 and state()['draft']['value']=='Поле А' and state('protocolNumber')['draft']['value']=='Поле Б',{'notes':state(),'protocol':state('protocolNumber')})
  show(2);edit('Інша заявка');show(1);check('15.two-applications',page.evaluate('inlineDrafts.size')==3 and state()['text']=='Поле А' and state('notes',2)['draft']['value']=='Інша заявка');cancel_all()
  rpc('mode',values={'fault':'late'});n=count();edit('Перша підтверджена',wait=False)
  deadline=time.monotonic()+15
  while db()['field']['notes']!='Перша підтверджена':assert time.monotonic()<deadline;time.sleep(.05)
  begin('Новіша чернетка').press('Tab');rpc('release');settle();s=state();check('16.late-response-newer-draft',db()['field']['notes']=='Перша підтверджена' and s['draft']['value']=='Новіша чернетка' and s['draft']['base']=='Перша підтверджена' and s['indicator']=='draft' and count()==n+1,s);page.screenshot(path=str(O/'late-response.png'));action('cancel')
  rpc('mode',values={'fault':'normal'});rpc('rollback',value=True);before=snapshot()['DB'];s=edit('Повинен відкотитися');rpc('rollback',value=False)
  check('04.atomic-rollback',snapshot()['DB']==before and s['draft']['value']=='Повинен відкотитися' and s['indicator']=='unknown',{'UI':s,'wholeFixtureBefore':before,'wholeFixtureAfter':snapshot()['DB']});action('cancel')
  show(2);rpc('scope',officer='ТЕСТОВА УО');s=edit('Чинний контракт applications.edit');check('17.assignment-contract',s['draft'] is None and db(2)['field']['notes']=='Чинний контракт applications.edit',{'UI':s,'DB':db(2),'contract':'application edit allowed, assignment restriction belongs to appeals'});rpc('scope',officer='ТЕСТОВА УО 2')
  rpc('active',value=False);before=db();s=edit('Неактивна УО');rpc('active',value=True);check('17a.active-officer-guard',db()==before and s['draft']['status']=='error',s);action('cancel')
  login('viewer');boot();show(1);before=db();page.locator('td[data-key="notes"]').click();editors=page.locator('td[data-key="notes"] input').count();denied=page.evaluate("async()=>{const r=await fetch('/api/applications/v330-92002101',{method:'PATCH',headers:{'Content-Type':'application/json'},body:JSON.stringify({notes:'Несанкціонований запис'})});return {status:r.status,body:await r.text()}}")
  check('17b.viewer-acl',editors==0 and denied['status']==403 and db()==before,denied);login();boot();show(0)
  page.locator('tbody .row-check').nth(0).check();page.locator('tbody .row-check').nth(1).check();selectedIds=page.evaluate('[...selected]');before=snapshot()['DB'];page.locator('#bulkBtn').click();page.locator('[data-enable="protocolNumber"]').check();page.locator('[data-bulk="protocolNumber"]').fill('INDEPENDENT-BULK');page.evaluate("()=>{window.__rc1BulkStart=performance.now();window.__rc1Bulk=[];new MutationObserver(()=>window.__rc1Bulk.push({at:performance.now(),text:document.getElementById('bulkSummary').textContent})).observe(document.getElementById('bulkSummary'),{childList:true,subtree:true,characterData:true})}");page.locator('#applyBulkBtn').click();page.wait_for_function('!bulkInFlight',timeout=30000);bulk_actual=page.evaluate("()=>({rows:bulkOperation.map(x=>x.id),progress:window.__rc1Bulk,requests:performance.getEntriesByType('resource').filter(x=>x.startTime>=window.__rc1BulkStart).map(x=>({path:new URL(x.name).pathname,end:x.responseEnd}))})");save('BULK-INDICATION-RAW.json',bulk_actual)
  for rownum,sid in enumerate(bulk_actual['rows'],1):
   response=next(x['end']for x in bulk_actual['requests']if x['path']=='/api/applications/'+sid);shown=next(x['at']for x in bulk_actual['progress']if ('Опрацьовано '+str(rownum)+' із')in x['text']or(rownum==2 and'Збереження підтверджено: 2'in x['text']));indications.append({'kind':'bulk-row','row':sid,'dispatch_ns':int(response*1e6),'observed_ns':int(shown*1e6),'clock':'browser performance clock','limitSeconds':2});operation=page.evaluate('bulkOperation');after=snapshot()['DB']
  changed=[x for x in after['fields'] if x['protocol_number']=='INDEPENDENT-BULK'];check('18.guarded-bulk',len(changed)==2 and sum(x['status']=='confirmed' for x in operation)==2 and len(after['audit'])==len(before['audit'])+2,{'operation':operation,'selected':selectedIds,'changed':changed});page.locator('#bulkDialog').evaluate('(e)=>e.close()')
  show(1);page.evaluate('()=>openSupplierNote(rows[0])');page.locator('#supplierNoteText').fill('Окрема діалогова нотатка');page.locator('#supplierNoteSave').click();page.wait_for_function("!document.getElementById('supplierNoteDialog').open");notes=snapshot()['DB']['notes'];check('19.note-dialog',any(x['note']=='Окрема діалогова нотатка' for x in notes),notes)
  page.evaluate("()=>{for(const c of profile().columns)if(['managerName','protocolOfficer'].includes(c.key))c.visible=true;renderInPlace()}");rpc('mode',values={'fault':'drop-after'})
  install_readback_observer()
  cell=page.locator('td[data-key="protocolOfficer"]');cell.scroll_into_view_if_needed();cell.click();sel=cell.locator('select');opts=sel.locator('option').evaluate_all('(es)=>es.map(e=>e.value)');desired=next(v for v in opts if v and v!=sel.input_value());sel.select_option(desired);page.wait_for_function("inlineDrafts.size>0 && ![...inlineDrafts.values()][0].flight");observe_readback('protocolOfficer');page.wait_for_function("[...inlineDrafts.values()][0]?.observed!==undefined");s=state('protocolOfficer');check('21.officer-readback-projection',db()['field']['protocol_officer']==desired and s['storedOfficer']==desired and s['draft']['status']=='unknown',s);action('cancel','protocolOfficer')
  edit('Незалежний Керівник','managerName');observe_readback('managerName');page.wait_for_function("[...inlineDrafts.values()][0]?.observed==='Незалежний Керівник'");s=state('managerName');check('22.manager-readback-projection',db()['field']['manager_name']=='Незалежний Керівник' and s['persisted']=='Незалежний Керівник' and s['draft']['status']=='unknown',s);action('cancel','managerName')
  restore_readback_observer()
  from changed_consumers import run as changed_consumers_run
  changed_consumers_run(locals())
  rpc('mode',values={'fault':'normal'});show(0);geometry=[]
  for width in (1536,1100):
   page.set_viewport_size({'width':width,'height':790})
   for theme in ('light','dark'):
    page.evaluate('(v)=>PqmThemeUI.apply(v)',theme)
    for winter in ((False,True) if mode=='sandbox' else (False,)):
     if mode=='sandbox':page.evaluate('(v)=>{const e=document.getElementById("pqmWinterEnabled");e.checked=v;e.dispatchEvent(new Event("change",{bubbles:true}))}',winter)
     await_registry_ready()
     metrics=page.evaluate("""()=>{const sc=document.getElementById('tableScroll'),head=document.querySelector('#applicationsTable thead th');sc.scrollTop=0;const top=head.getBoundingClientRect().top;sc.scrollTop=100;sc.scrollLeft=140;const r=sc.getBoundingClientRect(),next=document.getElementById('nextPage'),footer=next.parentElement;return {height:innerHeight,doc:document.documentElement.scrollHeight,headBefore:top,headAfter:head.getBoundingClientRect().top,headPosition:getComputedStyle(head).position,scrollTop:sc.scrollTop,scrollLeft:sc.scrollLeft,scrollHeight:sc.scrollHeight,clientHeight:sc.clientHeight,overflowY:getComputedStyle(sc).overflowY,footer:footer.getBoundingClientRect().toJSON(),next:next.getBoundingClientRect().toJSON(),nextVisible:next.checkVisibility({checkVisibilityCSS:true,checkOpacity:true}),scroll:r.toJSON(),search:document.getElementById('searchInput').getBoundingClientRect().toJSON()}}""")
     page.screenshot(path=str(O/f'geometry-{width}-{theme}-{winter}.png'));geometry.append(dict(width=width,theme=theme,winter=winter,metrics=metrics))
  page.set_viewport_size({'width':1536,'height':790});page.locator('tbody .row-check').first.check();selectedBefore=page.evaluate('[...selected]');page.evaluate('()=>renderInPlace()');selectedAfter=page.evaluate('[...selected]');page.locator('#nextPage').click();page.wait_for_function('page===2');await_registry_ready();page2=page.evaluate('({page,search:document.getElementById("searchInput").value,ids:rows.map(r=>r.id)})');page.locator('#prevPage').click();page.wait_for_function('page===1');await_registry_ready()
  check('20.geometry-filters-scroll',all(g['metrics']['footer']['bottom']<=791 and g['metrics']['doc']<=791 and g['metrics']['nextVisible'] and abs(g['metrics']['headBefore']-g['metrics']['headAfter'])<2 and g['metrics']['scrollTop']>0 for g in geometry) and selectedBefore==selectedAfter and page2['search']=='920021',{'measurements':geometry,'selectionBefore':selectedBefore,'selectionAfter':selectedAfter,'page2':page2})
  show(1);rpc('mode',values={'fault':'reject'});edit('Чернетка видима');presentations=[]
  for status in ('error','unknown'):
   if status=='unknown':action('cancel');rpc('mode',values={'fault':'drop-before'});edit('Невизначений стан видимий')
   for width in (1536,1100):
    page.set_viewport_size({'width':width,'height':790})
    for theme in ('light','dark'):
     page.evaluate('(v)=>PqmThemeUI.apply(v)',theme)
     for winter in ((False,True) if mode=='sandbox' else (False,)):
      if mode=='sandbox':page.evaluate('(v)=>{const e=document.getElementById("pqmWinterEnabled");e.checked=v;e.dispatchEvent(new Event("change",{bubbles:true}))}',winter)
      x=page.locator('#saveState').evaluate("""e=>{const r=e.getBoundingClientRect(),s=document.createElement('span');s.style.color='var(--'+(e.dataset.inlineState==='error'?'red':'amber')+')';document.body.append(s);const expected=getComputedStyle(s).color;s.remove();const hit=document.elementFromPoint(r.x+r.width/2,r.y+r.height/2);return {status:e.dataset.inlineState,rect:r.toJSON(),visible:e.checkVisibility({checkOpacity:true,checkVisibilityCSS:true}),color:getComputedStyle(e.querySelector('i')).backgroundColor,expected,hit:hit===e||e.contains(hit)}}""");presentations.append(dict(status=status,width=width,theme=theme,winter=winter,actual=x));page.screenshot(path=str(O/f'indicator-{status}-{width}-{theme}-{winter}.png'))
  check('20b.compact-themes',all(x['actual']['visible'] and x['actual']['hit'] and x['actual']['status']==x['status'] and x['actual']['color']==x['actual']['expected'] for x in presentations),presentations);action('cancel');page.set_viewport_size({'width':1536,'height':790})
  rpc('mode',values={'fault':'normal'});login();ctx.request.get(url+'/api/auth/me');before=snapshot()['DB'];n=count();rpc('lock',value=True);start=time.monotonic();print('ACTUAL_BUSY_STARTED '+mode,flush=True);s=edit('Заблоковано до commit');elapsed=time.monotonic()-start;rpc('lock',value=False);after=snapshot()['DB'];check('03.actual-db-busy',elapsed>=55 and before==after and count()==n+1 and s['draft']['value']=='Заблоковано до commit' and s['indicator']=='unknown',{'seconds':elapsed,'UI':s,'before':before,'after':after});page.screenshot(path=str(O/'actual-busy.png'));action('cancel')
  K=Path('/candidate');manifest=json.loads((K/'pqm-public-assets.json').read_bytes());actual=snapshot()['assets'];static=[]
  for name in ('app.js','styles.css'):
   response=ctx.request.get(url+'/'+name+'?sha256='+manifest[name]);bad=ctx.request.get(url+'/'+name+'?sha256='+'0'*64);static.append({'name':name,'status':response.status,'sha256':hashlib.sha256(response.body()).hexdigest(),'cache':response.headers.get('cache-control'),'staleStatus':bad.status});assert response.status==200 and hashlib.sha256(response.body()).hexdigest()==manifest[name] and bad.status==404
  check('assets.actual-overlay',all(any(a['name']==s['name'] and a['overlay'] and a['sha256']==s['sha256'] for a in actual) for s in static),static)
  show(1);page.evaluate('()=>openDocs(rows[0])');page.locator('#docsMvsFile').select_option('0');background_start=time.monotonic_ns();page.locator('#verifyDocumentsBtn').click();page.wait_for_selector('#documentCheckDialog .check-loading',timeout=2000);indications.append({'kind':'background','dispatch_ns':background_start,'observed_ns':time.monotonic_ns(),'limitSeconds':2});page.wait_for_function("document.getElementById('documentCheckDialog').open&&!document.querySelector('#documentCheckDialog .check-loading')",timeout=600000);background_db=db()['field'];background_result=json.loads(background_db['document_check_result_json']);check('RC1.background-current',bool(background_result.get('document_check_job_id')) and background_db['updated_by']=='PQM manual document check',{'DB':background_db,'UI':page.locator('#documentCheckBody').inner_text()});page.screenshot(path=str(O/'RC1-background-current.png'));save('INDICATIONS.json',indications)
  save('PAGE-ERRORS.json',{'pageErrors':errors,'outcome':'FAIL'if errors else'PASS'});assert not errors,'PRODUCT_CONTROL_FAIL: page-errors'
  save('NETWORK.json',network);save('RESULT.json',{'status':'PASS_CURRENT_NATIVE_UI_CONTROLS','mode':mode,'checks':checks,'pageErrors':errors,'ChromeVersion':browser.version,'sourceIdentity':'e91c135f02970baba2843df4f0ec925b010934da','Linux':'ACTUAL_NATIVE_UI_CONTROL_SCOPE','RC1':'NOT_RUN','release':'NO_GO'})
  ctx.close();browser.close();browser=None
except BaseException:
 save('FAILURE.json',{'traceback':traceback.format_exc(),'checks':checks,'pageErrors':errors,'network':network})
 try:page.screenshot(path=str(O/'FAILURE.png'))
 except BaseException:pass
 raise
finally:
 if browser:
  try:browser.close()
  except BaseException:pass
 if child:
  if child.poll() is None:
   try:rpc('release');rpc('close')
   except BaseException:pass
   child.stdin.close();child.wait(timeout=50)
  reader.join(5);err.close();save('HOST-PROCESS.json',{'exitCode':child.returncode,'readerStopped':not reader.is_alive()})
