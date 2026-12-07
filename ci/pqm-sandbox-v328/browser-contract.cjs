'use strict';
const assert=require('node:assert/strict');
const {execFileSync}=require('node:child_process');
const fs=require('node:fs');
const {chromium}=require('playwright');
let conn,browser,db;
const report={};
let failures=0;
function emit(name,value){process.stdout.write(JSON.stringify({name,...value})+'\n');}
async function attempt(name, fn) {
 try{report[name]={status:'PASS',...await fn()};}
 catch(e){failures++;report[name]={status:'FAIL',message:e.message,stack:e.stack,diagnostic:e.scrollDiagnostic};}
 emit(name,report[name]);
}
function sql(code,...args) {
 assert(db.startsWith('/gate-run/db/') && db.endsWith('/pqm_sandbox.sqlite3'));
 return execFileSync('python3',['-B','-c',code,db,...args],{encoding:'utf8'}).trim();
}
const remote=(page,url,options={})=>page.evaluate(async ({url,options})=>{
 const response=await fetch(url,{...options,credentials:'same-origin'});
 const type=response.headers.get('content-type')||'';
 const body=type.includes('application/json')?await response.json():Array.from(new Uint8Array(await response.arrayBuffer()).slice(0,8));
 return {status:response.status,cache:response.headers.get('cache-control'),type,robots:response.headers.get('x-robots-tag'),body};
},{url,options});
const blob=(page,url,data)=>remote(page,url,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(data)});
const noPublic=result=>assert(!/(?:^|,)\s*(public|immutable|s-maxage)\b/i.test(result.cache||''),JSON.stringify(result));
function ok(result){assert.equal(result.status,200,JSON.stringify(result));return result;}
async function pageFor(role, fixedDate) {
 const context=await browser.newContext({viewport:{width:1536,height:790},deviceScaleFactor:1.25,timezoneId:'Europe/Kyiv',serviceWorkers:'block'});
 const tcp=observe(context,conn);
 let page,stage='open';
 const failedRequests=[];
 try{
  page=await context.newPage();
  page.setDefaultTimeout(15000);
  page.on('requestfailed',r=>{if(failedRequests.length<30)failedRequests.push({path:new URL(r.url()).pathname,error:r.failure()?.errorText});});
  if(fixedDate)await page.clock.setFixedTime(new Date(fixedDate));
  await page.goto(conn.origin);
  if(role) {
   stage='bootstrap';
   await page.locator('html[data-pqm-boot=ready]').waitFor({state:'attached'});
   stage='login form';
   await page.locator('#loginUsername').fill('sandbox.'+role);
   await page.locator('#loginPassword').fill(conn.password);
   stage='login response';
   const [response]=await Promise.all([
    page.waitForResponse(r=>new URL(r.url()).pathname==='/api/login'&&r.request().method()==='POST'),
    page.locator('#loginForm button[type=submit]').click()
   ]);
   assert.equal(response.status(),200);
   stage='signed-in session';
   await page.locator('#applicationShell').waitFor({state:'visible'});
   const user=ok(await remote(page,'/api/auth/me')).body;
   assert.equal(user.role,role);
   assert.equal(user.username,'sandbox.'+role);
  }
  return {page,context,tcp};
 }catch(error){
  error.scrollDiagnostic={role,stage,failedRequests};
  if(page&&!page.isClosed()) {
   try{
    Object.assign(error.scrollDiagnostic,await page.evaluate(()=>({
     boot:document.documentElement.dataset.pqmBoot,
     bootNotice:document.querySelector('#pqmBootNotice')?.innerText,
     gateHidden:document.querySelector('#loginGate')?.hidden,
     shellHidden:document.querySelector('#applicationShell')?.hidden
    })));
    await page.screenshot({path:'/evidence/bootstrap-fail-'+role+'-'+Date.now()+'.png',timeout:1500});
   }catch(capture){error.scrollDiagnostic.captureError=capture.message;}
  }
  await context.close();
  throw error;
 }
}
async function privacyAndGuards() {
 const routes=['/api/users/sandbox.admin/avatar','/api/account','/api/auth/me','/api/applications',
  '/api/applications/selection','/api/suppliers-registry','/api/admin/users','/api/suppliers-registry/export.xlsx'];
 const inSession=async (role,verify)=>{
  const {page,context,tcp}=await pageFor(role);
  try{
   const result=await verify(page);
   if(role)await tcp();
   return result;
  }finally{await context.close();}
 };
 const admin=await inSession('admin',async page=>{
  const initial=await page.locator('script[src*="/app.js?sha256="]').first().getAttribute('src');
  assert.match(initial,/sha256=[a-f0-9]{64}$/);
  const staticResponse=await page.request.get(new URL(initial,page.url()).href);
  assert.equal(staticResponse.status(),200);
  assert.match(staticResponse.headers()['cache-control'],/public,.*immutable/);
  const png='iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+/Lx0AAAAASUVORK5CYII=';
  ok(await blob(page,'/api/account/avatar',{content_type:'image/png',content:png}));
  assert.equal(ok(await remote(page,'/api/account')).body.username,'sandbox.admin');
  const cache={};
  for(const route of routes){
   const response=ok(await remote(page,route));
   noPublic(response);
   cache[route]=response.cache;
   if(route.endsWith('/avatar'))assert.match(response.cache,/^private/);
   if(route.endsWith('xlsx')){
    assert.match(response.type,/spreadsheetml/);
    assert.deepEqual(response.body.slice(0,4),[80,75,3,4]);
   }
   noPublic(await remote(page,route+'?'+initial.split('?')[1]));
  }
  const features=ok(await remote(page,'/api/runtime-features')).body;
  flags(features);
  const logical=()=>sql("import sqlite3,sys,hashlib; c=sqlite3.connect('file:'+sys.argv[1]+'?mode=ro',uri=True); print(hashlib.sha256('\\n'.join(c.iterdump()).encode()).hexdigest())");
  const before=logical();
  const naz=await remote(page,'/api/operational-tasks/nazk-preview');
  const after=logical();
  assert.equal(naz.status,200,JSON.stringify(naz));
  assert.equal(before,after,'NAZK Preview changed synthetic DB');
  noPublic(naz);
  return {cache,protectedRoutes:Object.keys(cache).length,publicStatic:staticResponse.headers()['cache-control'],
          xlsx:true,nazkPreview:naz.status,nazkReadOnly:before===after,sandboxMode:features.sandbox_mode};
 });
 for(const role of ['officer','viewer'])await inSession(role,async page=>{
  if(role==='viewer')assert.equal(ok(await remote(page,'/api/account')).body.username,'sandbox.viewer');
  assert.equal((await remote(page,'/api/admin/users')).status,403);
 });
 await inSession(null,async page=>{
  for(const route of routes){
   const response=await remote(page,route);
   assert.equal(response.status,401,route);
   noPublic(response);
  }
 });
 return {...admin,anonymousDenied:true,adminRoles:[200,403,403]};
}
function seedPages(){
 const extra=sql("import sqlite3,sys; c=sqlite3.connect(sys.argv[1]); rows=[(f'{81000000+i:08d}',f'Independent synthetic supplier {i:03}') for i in range(115)]; c.executemany(\"INSERT INTO supplier_registry_summary(supplier_code,supplier_name,active_count,refreshed_at) VALUES(?,?,1,'fixture-independent')\",rows); c.executemany(\"INSERT INTO registry_contracts(id,framework_id,supplier_code,status,raw_json,synced_at) VALUES(?,'sandbox-framework',?,'active','{}','2026-10-06T10:00:00Z')\",[(f'new-synthetic-{code}',code) for code,name in rows]); c.commit();print(len(rows))");
 assert.equal(extra,'115');
}
async function exerciseScrollKeys(page,pane,timeout){
 const handle=await pane.elementHandle();
 assert(handle,'missing scroll pane');
 const snapshot=p=>{
  const focused=document.activeElement;
  const audit=p.pqmScrollAudit;
  return {connected:p.isConnected,focus:focused===p,focusVisible:p.matches(':focus-visible'),
   active:focused?{id:focused.id,tag:focused.tagName}:null,
   scrollTop:p.scrollTop,scrollHeight:p.scrollHeight,clientHeight:p.clientHeight,
   pageScrollY:window.scrollY,observations:audit?.observations||[],events:audit?.events||[]};
 };
 let stage='setup';
 try{
  await handle.evaluate(p=>{
   const controller=new AbortController();
   const audit=p.pqmScrollAudit={controller,observations:[],events:[],current:null};
   const options={signal:controller.signal};
   const note=(type,extra={})=>{
    if(audit.observations.length>=160)audit.observations.shift();
    audit.observations.push({type,top:p.scrollTop,at:performance.now(),...extra});
   };
   p.addEventListener('keydown',e=>{
    if(e.key!=='End'&&e.key!=='Home')return;
    audit.events.push([e.key,e.isTrusted,p.contains(e.target)]);
    note('keydown',{key:e.key,trusted:e.isTrusted});
    if(audit.current?.key===e.key&&e.isTrusted&&p.contains(e.target)){
     audit.current.started=true;
     audit.current.initial=p.scrollTop;
    }
   },options);
   p.addEventListener('scroll',()=>{
    if(audit.current?.started&&p.scrollTop!==audit.current.initial)audit.current.moved=true;
    note('scroll');
   },options);
   p.addEventListener('scrollend',()=>{
    note('scrollend');
    if(audit.current?.moved)audit.current.ended=true;
   },options);
   p.addEventListener('focusout',()=>note('focusout'),options);
  });
  const press=async key=>{
   stage=key;
   assert((await handle.evaluate(snapshot)).focus,'pane lost keyboard focus before '+key);
   await handle.evaluate((p,key)=>{p.pqmScrollAudit.current={key,started:false,moved:false,ended:false};},key);
   await pane.press(key,{timeout});
   const result=await page.waitForFunction(p=>{
    const state=p.pqmScrollAudit?.current;
    if(!p.isConnected||!state?.ended)return false;
    return state.key==='End'?p.scrollTop>0&&p.scrollHeight-p.clientHeight-p.scrollTop<2:p.scrollTop<2;
   },handle,{timeout});
   await result.dispose();
  };
  await press('End');
  const bottom=await handle.evaluate(p=>{
   const row=p.querySelector('tbody tr:last-child'),r=row.getBoundingClientRect(),b=p.getBoundingClientRect(),h=p.querySelector('th').getBoundingClientRect();
   return {scrollTop:p.scrollTop,code:row.dataset.supplierCode,visible:r.bottom<=b.bottom+1&&r.top>=h.bottom-1};
  });
  stage='End visibility';
  assert(bottom.visible);
  await press('Home');
  const evidence=await handle.evaluate(snapshot);
  assert.deepEqual(evidence.events,[['End',true,true],['Home',true,true]]);
  return {bottom,events:evidence.events,settled:true};
 }catch(error){
  error.scrollDiagnostic={stage};
  try { Object.assign(error.scrollDiagnostic,await handle.evaluate(snapshot)); }
  catch(capture){ error.scrollDiagnostic.captureError=capture.message; }
  throw error;
 }finally{
  try { await handle.evaluate(p=>p.pqmScrollAudit?.controller.abort()); }catch{}
  await handle.dispose();
 }
}
async function keyboardAndPages(role,repeat){
 const {page,context,tcp}=await pageFor(role);
 let currentTheme='setup';
 let pane;
 const observation=[];
 try{
  const isList=r=>new URL(r.url()).pathname==='/api/suppliers-registry'&&r.ok();
  const first=page.waitForResponse(isList);await page.locator('#suppliersNav').click();
  const data=await (await first).json();
  assert.equal(data.items.length,100);
  const page1=data.items.map(item=>item.code);
  await page.locator('#supplierRegistryBody tr[data-supplier-code]').first().waitFor();
  pane=page.locator('#suppliersView .supplier-table-scroll[tabindex]');
  for(const theme of ['light','dark']){
   currentTheme=theme;
   await page.evaluate(theme=>PqmThemeUI.apply(theme),theme);
   await pane.focus();
   await page.keyboard.press('Shift+Tab');
   await page.keyboard.press('Tab');
   const focus=await pane.evaluate(p=>({current:p===document.activeElement,visible:p.matches(':focus-visible'),width:getComputedStyle(p).outlineWidth,style:getComputedStyle(p).outlineStyle,color:getComputedStyle(p).outlineColor}));
   assert.equal(focus.current,true);
   assert.equal(focus.visible,true);
   assert.equal(focus.width,'2px');
   assert.equal(focus.style,'solid');
   const keys=await exerciseScrollKeys(page,pane,15000);
   observation.push({theme,focus,...keys});
  }
  currentTheme='pagination';
  assert.equal(await page.locator('#supplierRegistryNext').isEnabled(),true,JSON.stringify({total:data.total,pages:data.pages}));
  const [second]=await Promise.all([page.waitForResponse(r=>isList(r)&&new URL(r.url()).searchParams.get('page')==='2'),page.locator('#supplierRegistryNext').click()]);
  const page2=(await second.json()).items.map(item=>item.code);
  assert.equal(page2.length,75);
  assert(page2.every(code=>!page1.includes(code)));
  const [back]=await Promise.all([page.waitForResponse(r=>isList(r)&&['1',null].includes(new URL(r.url()).searchParams.get('page'))),page.locator('#supplierRegistryPrev').click()]);
  assert.deepEqual((await back.json()).items.map(item=>item.code),page1);
  await tcp();
  return {role,observation,pages:[page1.length,page2.length],restore:true};
 }catch(error){
  error.scrollDiagnostic={role,repeat,theme:currentTheme,completed:observation,...error.scrollDiagnostic};
  if(pane&&await pane.count()===1){
   try { error.scrollDiagnostic.currentPane=await pane.evaluate(p=>({
    active:document.activeElement===p,focusVisible:p.matches(':focus-visible'),
    scrollTop:p.scrollTop,scrollHeight:p.scrollHeight,clientHeight:p.clientHeight,
    documentScrollY:window.scrollY
   }),undefined,{timeout:1500}); }
   catch(capture){ error.scrollDiagnostic.paneError=capture.message; }
  }
  try { await page.screenshot({path:'/evidence/keyboard-fail-'+repeat+'-'+role+'.png',timeout:1500}); }
  catch(capture){ error.scrollDiagnostic.screenshotError=capture.message; }
  throw error;
 }finally{await context.close();}
}
async function manualSandbox(){
 sql("import sqlite3,sys; c=sqlite3.connect(sys.argv[1]); c.execute('UPDATE auth_users SET officer_id=NULL'); ids=[r[0] for r in c.execute('SELECT id FROM authorized_officers WHERE active=1 ORDER BY id LIMIT 3')]; assert len(ids)==3; c.executemany('UPDATE auth_users SET officer_id=? WHERE username=?',zip(ids,['sandbox.admin','sandbox.officer','sandbox.viewer'])); c.commit()");
 async function api(role,route,payload){
  const authorization='Basic '+Buffer.from('sandbox.'+role+':'+conn.password).toString('base64');
  const r=await fetch(new URL(route,conn.origin),{method:payload?'POST':'GET',headers:{Authorization:authorization,'Content-Type':'application/json'},body:payload?JSON.stringify(payload):undefined,redirect:'error'});
  return {status:r.status,body:await r.json()};
 }
 const code='\u0420\u0420000001', exact=encodeURIComponent(code);
 const other='/api/supplier-classifications/000001';
 const detail='/api/supplier-classifications/'+exact, write='/api/suppliers/'+exact+'/classification';
 const get=async path=>ok(await api('admin',path)).body;
 const old=await get(detail), unchanged=await get(other);
 assert.equal(old.effective.revision,1);
 const update={operation:'set',expected_revision:old.effective.revision,subject_type:'individual_entrepreneur',residency:'UA',confirm_replace:true};
 const viewer=await api('viewer',write,update), officer=await api('officer',write,update);
 assert.equal(viewer.status,403,JSON.stringify(viewer.body));
 assert.equal(officer.status,200,JSON.stringify(officer.body));
 const saved=ok(officer).body.classification;
 assert.equal(saved.effective.revision,2);
 assert.equal(saved.effective.subject_type,'individual_entrepreneur');
 assert.equal(saved.history.length,2); assert.equal(saved.history[0].changed_by,'sandbox.officer');
 assert.equal((await api('admin',write,update)).status,409);
 const cancel=ok(await api('admin',write,{operation:'cancel',expected_revision:2,confirm_replace:true})).body.classification;
 assert.equal(cancel.effective.revision,3);
 assert.equal(cancel.history.length,3);
 assert.deepEqual(await get(other),unchanged);
 return {mode:'Sandbox',transport:'real TCP, synthetic Basic credentials',allowed:['admin','officer'],denied:['viewer'],revisions:[1,2,3],staleRevision:409,exactCode:code,decoyUnchanged:true};
}

async function browserCache(){
 const context=await browser.newContext();
 try {
  const page=await context.newPage();
  const app=()=>page.evaluate(()=>performance.getEntriesByType('resource').find(x=>new URL(x.name).pathname==='/app.js')?.toJSON());
  await page.goto(conn.origin,{waitUntil:'load'});
  const first=await app();
  assert(first?.transferSize>0,JSON.stringify(first));
  const fresh=await context.newPage();
  await fresh.goto(conn.origin,{waitUntil:'load'});
  const warm=await fresh.evaluate(()=>performance.getEntriesByType('resource').find(x=>new URL(x.name).pathname==='/app.js')?.toJSON());
  assert(warm&&warm.transferSize===0,JSON.stringify(warm));
  await page.reload({waitUntil:'load'});
  await page.locator('html[data-pqm-boot=ready]').waitFor({state:'attached'});
  const ordinary=await app();
  assert(ordinary?.decodedBodySize>0);
  const session=await page.context().newCDPSession(page);
  const loaded=page.waitForEvent('load');
  await session.send('Page.reload',{ignoreCache:true});
  await loaded;
  await page.locator('html[data-pqm-boot=ready]').waitFor({state:'attached'});
  const forced=await app();
  assert(forced?.transferSize>0,JSON.stringify(forced));
  return {first:first.transferSize,warm:warm.transferSize,ordinary:ordinary.transferSize,forced:forced.transferSize};
 }finally{await context.close();}
}

function observe(context, config, options={}) {
 const events=[];
 const pending=[];
 context.on('response', response=>{
  const req=response.request(), url=new URL(response.url());
  if(url.origin!==config.origin || !(url.pathname.startsWith('/api/') || req.isNavigationRequest()))return;
  const p=(async()=>{
   const status=response.status(), addr=await response.serverAddr();
   events.push({path:url.pathname,method:req.method(),status,addr});
   if(status>=200&&status<300){
    assert(addr, 'Positive response without a TCP peer: '+url.pathname);
    assert.equal(addr.ipAddress,'127.0.0.1');
    assert.equal(addr.port,config.port);
    assert.equal(response.fromServiceWorker(),false);
   } else if(!addr&&status>=500) assert(options.controlledErrors,'Unexpected non-TCP response: '+url.pathname);
  })().then(()=>null,error=>error);
  pending.push(p);
 });
 return async()=>{
  for(const error of await Promise.all(pending))if(error)throw error;
  assert(events.some(x=>x.path==='/'&&x.status===200&&x.addr));
  assert(events.some(x=>x.path.startsWith('/api/')&&x.status===200&&x.addr));
  console.log('TCP '+JSON.stringify(events));
 };
}
module.exports={observe,exerciseScrollKeys};

function flags(value) {
 assert.equal(value.environment,'test_web');
 assert.equal(value.sandbox_mode,true);
 assert.equal(value.safe_mode,true);
 assert.equal(value.bids_mode,'disabled');
 for(const key of ['bids_update','powerbi','scheduler','prozorro_scheduler','violation_reports_scheduler','nazk_scheduler'])assert.equal(value[key],false,key);
 assert.equal(value.google_integration.oauth_connected,false);
 assert.equal(value.google_integration.client_configured,false);
 assert.equal(value.google_integration.last_edr_sync_at,null);
 assert(value.scheduler_jobs.length>0);
 const keys=value.scheduler_jobs.map(job=>job.job);
 for(const key of ['prozorro','violation_reports','nazk_registry'])assert(keys.includes(key),key);
 assert(value.scheduler_jobs.every(job=>job.enabled===false&&!job.running));
 return keys;
}
async function reloading(){
 const cases=[];
 for(const theme of ['light','dark']){
  const {page,context,tcp}=await pageFor('admin','2026-12-06T12:00:00Z');
  try{
   const saved=await remote(page,'/api/account',{method:'PATCH',headers:{'Content-Type':'application/json'},body:JSON.stringify({color_scheme:theme})});
   assert.equal(saved.status,200);
   const cdp=await context.newCDPSession(page);
   for(const hard of [false,true]){
    const request=page.waitForResponse(res=>new URL(res.url()).pathname==='/api/runtime-features'&&res.status()===200);
    if(hard){
     const loaded=page.waitForEvent('load');
     await cdp.send('Page.reload',{ignoreCache:true});
     await loaded;
    }else await page.reload({waitUntil:'load'});
    await page.locator('#applicationShell').waitFor();
    if(!await page.locator('#workQueueView').isVisible())await page.locator('#workQueueNav').click();
    await page.locator('#winter-snowman').waitFor();
    assert.equal(await page.locator('html').getAttribute('data-theme'),theme);
    assert.deepEqual(await page.evaluate(()=>[innerWidth,innerHeight,devicePixelRatio,visualViewport.scale]),[1536,790,1.25,1]);
    const result=await request;
    const address=await result.serverAddr();
    assert.equal(address.port,conn.port);
    cases.push({theme,hard,status:result.status(),jobs:flags(await result.json()),address});
    await page.screenshot({path:'/evidence/runtime-'+theme+'-'+(hard?'hard':'normal')+'.png'});
   }
   await tcp();
  }finally{await context.close();}
 }
 return {cases};
}
async function halloween(){
 const context=await browser.newContext({viewport:{width:1536,height:790},deviceScaleFactor:1.25,timezoneId:'Europe/Kyiv',serviceWorkers:'block',reducedMotion:'reduce'});
 try{
  const page=await context.newPage();
  await page.clock.setFixedTime(new Date('2026-10-15T12:00:00Z'));
  const cdp=await context.newCDPSession(page);
  const asset='/assets/halloween-workqueue-dark.webp';
  const list=new Map();
  cdp.on('Network.requestWillBeSent',e=>{const url=new URL(e.request.url);if(url.pathname===asset)list.set(e.requestId,{query:url.search});});
  cdp.on('Network.requestServedFromCache',e=>{if(list.has(e.requestId))list.get(e.requestId).memory=true;});
  cdp.on('Network.responseReceived',e=>{if(list.has(e.requestId))Object.assign(list.get(e.requestId),{status:e.response.status,disk:e.response.fromDiskCache,cache:Object.entries(e.response.headers).find(([key])=>key.toLowerCase()==='cache-control')?.[1]});});
  cdp.on('Network.loadingFinished',e=>{if(list.has(e.requestId))list.get(e.requestId).bytes=e.encodedDataLength;});
  await cdp.send('Network.enable');
  await page.goto(conn.origin);
  await page.locator('#loginUsername').fill('sandbox.admin');
  await page.locator('#loginPassword').fill(conn.password);
  await page.locator('#loginForm button[type=submit]').click();
  await page.locator('#applicationShell').waitFor();
  async function paint(){
   await page.locator('#workQueueNav').click();
   await page.evaluate(()=>PqmThemeUI.apply('dark'));
   await page.waitForFunction(()=>document.documentElement.dataset.pqmSeasonalState==='ready'&&document.documentElement.dataset.halloween==='on');
   const layer=await page.locator('#workQueueView').evaluate(n=>['::before','::after'].map(p=>getComputedStyle(n,p).backgroundImage));
   const url=layer[0].match(/url\("([^"]+)"\)/)[1];
   assert.equal(layer[0],layer[1]);
   assert.match(url,/halloween-workqueue-dark\.webp\?sha256=[a-f0-9]{64}$/);
   return url;
  }
  async function collected(){
   const end=Date.now()+10000;
   while(Date.now()<end&&![...list.values()].some(r=>r.bytes!==undefined))await new Promise(resolve=>setTimeout(resolve,25));
   assert.equal(list.size,1);
   return [...list.values()][0];
  }
  const url=await paint();
  const hash=new URL(url).searchParams.get('sha256');
  const cold=await collected();
  assert.equal(cold.query,'?sha256='+hash);
  assert.equal(cold.status,200);
  assert.match(cold.cache,/^public,.*immutable/);
  assert(cold.bytes>0);
  list.clear();
  await page.reload({waitUntil:'load'});
  await page.locator('#applicationShell').waitFor();
  assert.equal(await paint(),url);
  const warm=await collected();
  assert.equal(warm.query,cold.query);
  assert.equal(warm.bytes,0);
  assert(warm.memory||warm.disk);
  const response=await page.request.get(url);
  assert.equal(require('node:crypto').createHash('sha256').update(await response.body()).digest('hex'),hash);
  await page.screenshot({path:'/evidence/halloween-dark.png',animations:'disabled'});
  return {url,cold,warm};
 }finally{await context.close();}
}
async function missingStatic(){
 const {page,context}=await pageFor('admin','2026-12-06T12:00:00Z');
 try{
  const saved=await remote(page,'/api/account',{method:'PATCH',headers:{'Content-Type':'application/json'},body:JSON.stringify({color_scheme:'light'})});
  assert.equal(saved.status,200);
  const cases=[];
  const css=(await page.locator('link[href*="/styles.css?sha256="]').first().getAttribute('href')).split('?')[0];
  for(const path of [css,'/app.js']){
   const pattern=url=>url.pathname===path&&url.searchParams.has('sha256');
   const fault=route=>route.abort('failed');
   await page.route(pattern,fault);
   await page.reload();
   await page.locator('html[data-pqm-boot=failed]').waitFor();
   assert(await page.locator('#pqmBootNotice').isVisible());
   assert(!await page.locator('#applicationShell').isVisible());
   await page.unroute(pattern,fault);
   await page.locator('#pqmBootNotice [data-pqm-reload]').click();
   await page.locator('#applicationShell').waitFor();
   cases.push(path);
  }
  const pattern=url=>url.pathname==='/assets/winter/day.jpg';
  const fault=route=>route.abort('failed');
  await page.route(pattern,fault);
  const missing=page.waitForEvent('requestfailed',{predicate:r=>pattern(new URL(r.url()))});
  await page.reload();
  await page.locator('#applicationShell').waitFor();
  await page.evaluate(()=>PqmThemeUI.apply('light'));
  await page.locator('#workQueueNav').click();
  await page.locator('#workQueueView').waitFor();
  assert.equal(await page.locator('html').getAttribute('data-pqm-boot'),'ready');
  await missing;
  await page.unroute(pattern,fault);
  const get=page.waitForResponse(r=>pattern(new URL(r.url()))&&r.ok());
  await page.reload();
  if(!await page.locator('#workQueueView').isVisible())await page.locator('#workQueueNav').click();
  assert.equal((await get).status(),200);
  return {cases,decorative:'/assets/winter/day.jpg'};
 }finally{await context.close();}
}

if(require.main===module)(async()=>{
 try{
  conn=JSON.parse(fs.readFileSync('/gate-run/service.json','utf8'));
  assert.match(conn.origin,/^http:\/\/127\.0\.0\.1:\d+$/);
  db=conn.database;
  browser=await chromium.launch();
  assert.equal(require('playwright/package.json').version,'1.62.1');
  assert.equal(browser.version(),'151.0.7922.34');
  await attempt('protected-cache-and-guards',privacyAndGuards);
  await attempt('manual-classification-sandbox',manualSandbox);
  await attempt('real-browser-cache',browserCache);
  await attempt('reload-runtime-winter',reloading);
  await attempt('halloween-cache',halloween);
  await attempt('missing-static',missingStatic);
  seedPages();
  for(let repeat=1;repeat<=3;repeat++){
   for(const role of ['admin','officer','viewer'])await attempt('keyboard-'+repeat+'-'+role,()=>keyboardAndPages(role,repeat));
  }
 }finally{if(browser)await browser.close();}
})().catch(error=>{console.error(error);failures++;}).finally(()=>{
 fs.writeFileSync('/evidence/browser-contract.json',JSON.stringify(report,null,2)+'\n');
 if(failures)process.exitCode=1;
});
