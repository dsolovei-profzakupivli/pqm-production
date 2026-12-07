'use strict';
const assert=require('node:assert/strict'), fs=require('node:fs'), path=require('node:path'), os=require('node:os');
const {spawn}=require('node:child_process'),{once}=require('node:events'),{createInterface}=require('node:readline');
const {chromium}=require('playwright');
const source=path.resolve(__dirname,'source');
const status=(r,p)=>new URL(r.url()).pathname===p;
const keys=['РР000001','АА000001','000001'];
const exact=['passport','second-passport','same-digits'];
const sorted=value=>value.items.map(row=>row.id).sort();
async function request(page, url, method='GET', data) {
 const target=new URL(url,page.url());
 assert.equal(target.origin,new URL(page.url()).origin,'core request must be same-origin');
 const observed=page.waitForResponse(r=>r.url()===target.href&&r.request().method()===method);
 const [response,payload]=await Promise.all([observed,page.evaluate(async ({url,method,data})=>{
  const r=await fetch(url,{method,credentials:'same-origin',redirect:'error',cache:'no-store',
   ...(data===undefined?{}:{headers:{'Content-Type':'application/json'},body:JSON.stringify(data)})});
  return {status:r.status,body:await r.text(),headers:Object.fromEntries(r.headers)};
 },{url:target.href,method,data})]);
 assert.equal(response.status(),payload.status);
 const peer=await response.serverAddr();
 assert(peer&&peer.ipAddress==='127.0.0.1'&&peer.port===Number(target.port),target.href);
 assert.equal(response.fromServiceWorker(),false);
 return payload;
}
function requireOk(result,url) {
 assert(result.status>=200&&result.status<300,url+' '+result.status+' '+result.body);
 return result;
}
const json=async(page,url)=>JSON.parse(requireOk(await request(page,url),url).body);
const passed=(name,result)=>console.log(name,JSON.stringify(result));
async function login(page,config,role){
 await page.goto(config.origin);
 assert.equal(await page.locator('html').getAttribute('data-pqm-boot'),'ready');
 await page.locator('#loginUsername').fill('sandbox.'+role);
 await page.locator('#loginPassword').fill(config.password);
 const [loginResponse]=await Promise.all([
  page.waitForResponse(r=>status(r,'/api/login')&&r.request().method()==='POST'),
  page.locator('#loginForm button[type=submit]').click()
 ]);
 assert.equal(loginResponse.status(),200);
 const peer=await loginResponse.serverAddr();
 assert(peer&&peer.ipAddress==='127.0.0.1'&&peer.port===config.port);
 assert.equal(loginResponse.fromServiceWorker(),false);
 await page.locator('#applicationShell').waitFor();
 const profile=await json(page,'/api/auth/me');
 assert.equal(profile.role,role);
 assert.equal(profile.username,'sandbox.'+role);
 return profile;
}
async function history(page){
 const legacy=[...exact].sort();
 for(const [i,code] of keys.entries()){
  const old=await json(page,'/api/application-history?'+new URLSearchParams({code}));
  assert.deepEqual(sorted(old),legacy);
  const now=await json(page,'/api/application-history?'+new URLSearchParams({code,code_exact:'1'}));
  assert.deepEqual(sorted(now),[exact[i]]);
  const same=await json(page,'/api/supplier-profile/'+encodeURIComponent(code));
  assert.equal(same.code,code);
  assert.deepEqual(same.application_history_groups.flatMap(x=>x.applications).map(x=>x.id),[exact[i]]);
 }
 const broad=await json(page,'/api/application-history?search=000001');
 assert.deepEqual(sorted(broad),legacy);
 const field=page.locator('#historyView [data-history="code"]');
 const get=(code)=>page.waitForResponse(r=>status(r,'/api/application-history')&&new URL(r.url()).searchParams.get('code')===code);
 const open=async code=>{
   const [response]=await Promise.all([get(code),page.evaluate(code=>openSupplierHistory(code),code)]);
   assert.equal(new URL(response.url()).searchParams.get('code_exact'),'1');
   return sorted(await response.json());
 };
 await page.evaluate(()=>showModule('history'));
 const a=get(keys[0]);
 await field.fill(keys[0]);
 assert.deepEqual(sorted(await (await a).json()),[exact[0]]);
 await page.evaluate(()=>showModule('edrMonitoring'));
 assert.deepEqual(await open(keys[1]),[exact[1]]);
 await page.locator('#pqmBack').click();
 await page.locator('#edrMonitoringView').waitFor();
 const restored=get(keys[0]);
 await page.goBack({waitUntil:'commit'});
 assert.deepEqual(sorted(await (await restored).json()),[exact[0]]);
 assert.equal(await field.inputValue(),keys[0]);
 passed('HISTORY', {legacy,exact,returns:['app','browser']});
}
async function staticResources(page,config){
 const response=requireOk(await request(page,'/'),'/');
 assert.match(response.headers['cache-control'],/no-store/);
 const hash=response.body.match(/src="(\/app\.js\?sha256=[a-f0-9]{64})"/)[1];
 assert.match((await request(page,hash)).headers['cache-control'],/immutable/);
 assert.equal((await request(page,hash.replace(/[a-f0-9]{64}$/, '0'.repeat(64)))).status,404);
 assert.match((await request(page,'/app.js')).headers['cache-control'],/no-store/);
 await page.reload();
 await page.locator('html[data-pqm-boot=ready]').waitFor();
 const client=await page.context().newCDPSession(page);
 await client.send('Page.reload',{ignoreCache:true});
 await page.locator('html[data-pqm-boot=ready]').waitFor();
 await page.route('**/.pqm-static-revision',route=>route.fulfill({body:'0'.repeat(64)+'\n'}));
 await page.clock.install();
 await page.clock.fastForward(1600);
 await page.evaluate(()=>{window.dispatchEvent(new Event('focus'))});
 await page.locator('#pqmVersionNotice').waitFor();
 await page.unroute('**/.pqm-static-revision');
 await page.route('**/app.js?sha256=*',route=>route.fulfill({status:404}));
 await page.reload();
 await page.locator('html[data-pqm-boot=failed]').waitFor();
 assert(await page.locator('#pqmBootNotice').isVisible());
 assert(!await page.locator('#applicationShell').isVisible());
 await page.unroute('**/app.js?sha256=*');
 await page.locator('#pqmBootNotice [data-pqm-reload]').click();
 await page.locator('html[data-pqm-boot=ready]').waitFor();
 passed('STATIC',{strongCache:true,oldTab:true,hardReload:true,missingCritical:true,retry:true});
}
async function protocolDrilldown(page){
 const pendingGroup=number=>'group-'+number+'-pending';
 const day='2026-11-28';
 const period='date_from='+day+'&date_to='+day;
 await page.locator('#workQueueNav').click();
 await page.locator('#queueProtocolFrom').fill(day);
 await page.locator('#queueProtocolTo').fill(day);
 await page.locator('#queueProtocolApply').click();
 const cards=page.locator('#queueProtocolOfficerCards .protocol-officer-card');
 await page.waitForFunction(()=>document.querySelectorAll('#queueProtocolOfficerCards [data-progress-ready=true]').length===7);
 const get=await json(page,'/api/uo-work-queue?summary=review-progress&group_by=protocol_officer&'+period);
 for(let n=1;n<=7;n++){
   const expected=get.items.find(x=>x.protocol_officer==='Group '+n);
   assert(expected);
   const card=cards.filter({hasText:'Group '+n});
   for(const pending of [false,true]){
    const [response]=await Promise.all([
     page.waitForResponse(r=>status(r,'/api/applications')&&new URL(r.url()).searchParams.get('protocol_card_officer_key')===expected.protocol_card_officer_key),
     card.locator(pending?'[data-protocol-pending]':'.protocol-officer-main').click()
    ]);
    const query=new URL(response.url()).searchParams;
    const ids=pending?[pendingGroup(n)]:['group-'+n+'-final',pendingGroup(n)];
    assert.deepEqual(sorted(await response.json()),ids);
    assert.equal(query.get('protocol_decision')||'',pending?'__empty__':'');
    assert.deepEqual(sorted(await json(page,'/api/applications/selection?'+query)),ids);
    assert.equal((await json(page,'/api/stats?'+query)).applications,ids.length);
    const back=page.locator('#pqmBack');
    await back.click();
    await cards.first().waitFor();
   }
 }
 passed('PROTOCOL_DRILLDOWN',{groups:7,links:14});
}
async function protocolReassignment(page){
 const pendingGroup=number=>'group-'+number+'-pending';
 async function patch(id, value,expected){
   const response=await request(page,'/api/applications/'+id,'PATCH',{protocol_officer:value});
   assert.equal(response.status,expected,response.body);
   return JSON.parse(response.body);
 }
 const expectPair=async(id,effective,stored)=>{
   const one=await json(page,'/api/applications?submission_id='+id);
   assert.equal(one.items[0].effective_protocol_officer,effective);
   assert.equal(one.items[0].protocol_officer_stored,stored);
 };
 await patch(pendingGroup(1),'Group 2',200);
 await expectPair(pendingGroup(1),'Group 2','Group 2');
 await patch(pendingGroup(2),'',200);
 await expectPair(pendingGroup(2),'Group 1','');
 await patch('group-3-final','Group 4',409);
 await expectPair('group-3-final','Group 3','Group 3');
 passed('PROTOCOL_REASSIGNMENT',{cases:['manual','framework fallback','frozen final']});
}
async function edrTypes(page){
 const groupTypes=['legal_entity','individual_entrepreneur','foreign_legal_entity','unknown'];
 const expectedCodes={
   legal_entity:[keys[0]],
   individual_entrepreneur:['0123456789','01234568',keys[1]],
   foreign_legal_entity:[keys[2],'01234560'],
   unknown:['00000000',...Array.from({length:7},(_,i)=>String(91234561+i))]
 };
 expectedCodes['']=Object.values(expectedCodes).flat();
 const freshnessByCode=new Map();
 const screen=()=>({
   codes:[...document.querySelectorAll('#edrMonitoringBody tr[data-edr-code]')].map(row=>row.dataset.edrCode).sort(),
   kpis:Object.fromEntries([...document.querySelectorAll('#edrMonitoringKpis [data-freshness]')]
     .map(button=>[button.dataset.freshness,Number(button.querySelector('strong').textContent)]))
 });
 const type=page.locator('#edrMonitoringType');
 const panel=page.locator('#edrMonitoringFilterPanel');
 const summary=page.locator('#edrMonitoringFilterSummary');
 const section=panel.locator('[data-edr-filter-section="entity_type"] .filter-accordion-toggle');
 async function openType(){
   await page.locator('#edrMonitoringFilterSummary[aria-expanded="false"]').waitFor();
   await summary.click();
   // The native open state precedes the toggle handler that collapses the sections.
   await page.locator('#edrMonitoringAdvanced[open] #edrMonitoringFilterSummary[aria-expanded="true"]').waitFor();
   assert.equal(await section.getAttribute('aria-expanded'),'false','type section starts collapsed');
   await type.waitFor({state:'hidden'});
   await section.click();
   await type.waitFor({state:'visible'});
   assert.equal(await section.getAttribute('aria-expanded'),'true','type section opens');
 }
 const qas=t=>page.waitForResponse(r=>status(r,'/api/edr-monitoring')&&(new URL(r.url()).searchParams.get('entity_type')||'')===t&&r.ok());
 async function csvCodes(listUrl){
   const resp=requireOk(await request(page,listUrl),listUrl);
   return resp.body.replace(/^\uFEFF/,'').trim().split(/\r?\n/).slice(1).map(line=>line.split(',')[0].replaceAll('"','')).sort();
 }
 async function compare(resp,t){
   const list=await resp.json();
   assert.equal(list.total,list.items.length);
   const ids=list.items.map(x=>x.supplier_code).sort();
   const expected=[...expectedCodes[t]].sort();
   assert.deepEqual(ids,expected,'exact EDR supplier codes for '+(t||'all'));
   if(!t)for(const item of list.items)freshnessByCode.set(item.supplier_code,item.freshness);
   const kpis={};
   for(const code of expected){
     const bucket=freshnessByCode.get(code);
     assert(bucket,'missing fixture freshness for '+code);
     kpis[bucket]=(kpis[bucket]||0)+1;
   }
   assert.deepEqual(list.kpis,kpis,'EDR KPI buckets for '+(t||'all'));
   await page.waitForFunction(({expected,kpis})=>{
     const table=[...document.querySelectorAll('#edrMonitoringBody tr[data-edr-code]')];
     const buttons=[...document.querySelectorAll('#edrMonitoringKpis [data-freshness]')];
     return JSON.stringify(table.map(row=>row.dataset.edrCode).sort())===JSON.stringify(expected)
       && buttons.length===6 && buttons.every(button=>
         button.querySelector('strong').textContent===String(kpis[button.dataset.freshness]||0));
   },{expected,kpis});
   const pending=page.locator('#edrMonitoringExport');
   await page.waitForFunction(t=>{
     const href=document.querySelector('#edrMonitoringExport').href;
     return href&&(new URL(href).searchParams.get('entity_type')||'')===t;
   },t);
   const url=await pending.getAttribute('href');
   assert.deepEqual(await csvCodes(url),expected,'filtered CSV supplier codes for '+(t||'all'));
   const selected=requireOk(await request(page,'/api/supplier-edr-export','POST',
     {supplier_codes:keys,view:'edr_monitoring',filters:{entity_type:t}}),'/api/supplier-edr-export');
   const selectedIds=selected.body.replace(/^\uFEFF/,'').trim().split(/\r?\n/).slice(1).map(line=>line.split(',')[0].replaceAll('"',''));
   assert.deepEqual(selectedIds.sort(),keys.filter(code=>expected.includes(code)).sort(),
     'selected CSV supplier codes for '+(t||'all'));
 }
 const first=qas('');
 await page.locator('#edrMonitoringNav').click();
 await compare(await first,'');
 for(const [i,t] of groupTypes.entries()){
   const next=groupTypes[(i+1)%groupTypes.length];
   await openType();
   await type.selectOption(t);
   const applied=qas(t);
   await page.locator('#edrMonitoringApply').click();
   await panel.waitFor({state:'hidden'});
   await compare(await applied,t);
   await openType();
   const appliedScreen=await page.evaluate(screen);
   await type.selectOption(next);
   assert.deepEqual(await page.evaluate(screen),appliedScreen,'draft leaves the applied table and KPI intact');
   assert.equal(await type.getAttribute('data-applied-filter-value'),t,'draft leaves the applied type intact');
   await page.locator('#historyNav').click();
   await page.locator('#historyView').waitFor();
   const filtered=qas(t);
   await page.locator('#pqmBack').click();
   await compare(await filtered,t);
   await openType();
   assert.equal(await type.inputValue(),next,'restored type draft');
   assert.equal(await type.getAttribute('data-applied-filter-value'),t,'restored applied type');
   await page.locator('#edrMonitoringClose').click();
   await panel.waitFor({state:'hidden'});
 }
 passed('EDR_TYPES',{groups:4,draftRestore:true,listKpiCsvAndGet:true});
}

async function supplierTable(page){
 const loaded=page.waitForResponse(r=>status(r,'/api/suppliers-registry')&&r.ok());
 await page.locator('#suppliersNav').click();
 const listing=await (await loaded).json();
 assert(listing.items.length>=30);
 const pane=page.locator('#suppliersView .supplier-table-scroll[tabindex]');
 await pane.waitFor();
 const result=[];
 for(const theme of ['light','dark']){
   await page.evaluate(theme=>PqmThemeUI.apply(theme),theme);
   await pane.focus();
   const keys=await exerciseScrollKeys(page,pane,22000);
   result.push({theme,...keys.bottom});
 }
 const testCode=keys[0];
 const filtered=await json(page,'/api/suppliers-registry?search='+encodeURIComponent(testCode));
 assert.deepEqual(filtered.items.map(item=>item.code),[testCode]);
 assert.equal(filtered.items[0].entity_type,'legal_entity');
 for(const [i,code] of keys.entries()){
   const list=await json(page,'/api/suppliers-registry?search='+encodeURIComponent(code));
   const item=list.items.find(item=>item.code===code);
   assert.equal(item.current_manager,'Manager '+exact[i]);
   assert.equal(item.edr_verification_date.slice(0,10),['2026-11-10','2026-11-12','2026-11-14'][i]);
 }
 passed('SUPPLIERS_HOME_END',{result,exactSearch:true});
}

async function oldColumns(page) {
 const columns=[{key:'code',width:314,visible:true,order:0,pin:'left'},
   {key:'supplier',width:411,visible:true,order:1},{key:'decision',width:90,visible:true,order:2}];
 const keys=await page.evaluate(()=>historyColumnDefaults.map(c=>c.key));
 for(const key of keys.filter(key=>key!=='review_officer'&&!columns.some(c=>c.key===key))){
   columns.push({key,width:100,visible:true,order:columns.length});
 }
 requireOk(await request(page,'/api/history-columns','POST',{columns}),'/api/history-columns');
 await page.reload();
 await page.locator('#historyNav').click();
 await page.locator('#historyView thead [data-history-column=review_officer]').waitFor();
 const result=await page.evaluate(()=>historyColumns.slice(0,4).map(c=>[c.key,c.width,c.pin||'']));
 assert.deepEqual(result,[['code',314,'left'],['supplier',411,''],['decision',90,''],['review_officer',110,'']]);
 passed('LEGACY_HISTORY_COLUMNS',{result,restoredAfterReload:true});
}
const {observe,exerciseScrollKeys}=require('./browser-contract.cjs');
const blocks=[
 ...['admin','officer','viewer'].map(role=>['role-'+role,role,async page=>{
  const features=await json(page,'/api/runtime-features');
  assert.equal(features.sandbox_mode,true);
  for(const theme of ['light','dark']){
   await page.evaluate(theme=>PqmThemeUI.apply(theme),theme);
   assert.equal(await page.locator('html').getAttribute('data-theme'),theme);
  }
  passed('ROLE',{role,themes:['light','dark']});
 }]),
 ['history','admin',history], ['static','admin',staticResources],
 ['protocol-drilldown','admin',protocolDrilldown], ['protocol-reassignment','admin',protocolReassignment],
 ['edr-types','admin',edrTypes], ['suppliers','admin',supplierTable], ['columns','admin',oldColumns]
];

if(require.main===module)(async()=>{
 const config=JSON.parse(fs.readFileSync('/gate-run/service.json','utf8'));
 const browser=await chromium.launch();
 const results={};
 try{
  const addressed=process.argv[2]==='--edr-types-only';
  assert(process.argv.length===(addressed?3:2),'expected no arguments or --edr-types-only');
  for(const [name,role,exercise] of (addressed?blocks.filter(([name])=>name==='edr-types'):blocks)){
   let context,page;
   try{
    context=await browser.newContext({viewport:{width:1536,height:790},deviceScaleFactor:1.25,timezoneId:'Europe/Kyiv',serviceWorkers:'block'});
    const tcp=observe(context,config);
    page=await context.newPage();
    page.setDefaultTimeout(22000);
    page.on('pageerror',err=>console.error('PAGEERROR',name,err.stack));
    await login(page,config,role);
    await exercise(page,config);
    await tcp();
    results[name]={status:'PASS'};
   }catch(error){
    results[name]={status:'FAIL',message:error.message,stack:error.stack,scroll:error.scrollDiagnostic};
    console.error('CORE_FAIL',name,error.stack);
    if(page&&!page.isClosed()){
     try { await page.screenshot({path:'/evidence/core-fail-'+name+'.png',timeout:1500}); }
     catch(capture){ results[name].captureError=capture.message; }
    }
   }finally{
    if(context)await context.close();
    const evidence=addressed?'edr-types-contract.json':'core-contract.json';
    fs.writeFileSync('/evidence/'+evidence,JSON.stringify(results,null,2)+'\n');
   }
  }
 }finally{await browser.close();}
 if(Object.values(results).some(result=>result.status!=='PASS'))process.exitCode=1;
})().catch(error=>{console.error(error);process.exitCode=1;});
module.exports={request,requireOk,login};
