'use strict';
const assert=require('node:assert/strict'), fs=require('node:fs'), path=require('node:path'), os=require('node:os');
const {spawn}=require('node:child_process'),{once}=require('node:events'),{createInterface}=require('node:readline');
const {chromium}=require('playwright');
const source=path.resolve(__dirname,'source');
const status=(r,p)=>new URL(r.url()).pathname===p;
const keys=['РР000001','АА000001','000001'];
const exact=['passport','second-passport','same-digits'];
const sorted=value=>value.items.map(row=>row.id).sort();
const json=async(page,url,data)=>{const r=await (data?page.request.post(new URL(url,page.url()).href,{data}):page.request.get(new URL(url,page.url()).href)); assert(r.ok(),url+' '+r.status()+' '+(r.ok()?'':await r.text()));return await r.json();};
const passed=(name,result)=>console.log(name,JSON.stringify(result));
async function login(page,config,role){
 await page.goto(config.origin);
 assert.equal(await page.locator('html').getAttribute('data-pqm-boot'),'ready');
 await page.locator('#loginUsername').fill('sandbox.'+role);
 await page.locator('#loginPassword').fill(config.password);
 await page.locator('#loginForm button[type=submit]').click();
 await page.locator('#applicationShell').waitFor();
 const profile=await json(page,'/api/auth/me');
 assert.equal(profile.role,role);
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
 const response=await page.request.get(new URL('/',page.url()).href);
 assert.match(response.headers()['cache-control'],/no-store/);
 const hash=(await response.text()).match(/src="(\/app\.js\?sha256=[a-f0-9]{64})"/)[1];
 assert.match((await page.request.get(new URL(hash,page.url()).href)).headers()['cache-control'],/immutable/);
 assert.equal((await page.request.get(new URL(hash.replace(/[a-f0-9]{64}$/, '0'.repeat(64)),page.url()).href)).status(),404);
 assert.match((await page.request.get(new URL('/app.js',page.url()).href)).headers()['cache-control'],/no-store/);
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
async function targeted(page){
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
 async function patch(id, value,expected){
   const response=await page.request.patch(new URL('/api/applications/'+id,page.url()).href,
       {data:{protocol_officer:value}});
   assert.equal(response.status(),expected,await response.text());
   return await response.json();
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
 const groupTypes=['legal_entity','individual_entrepreneur','foreign_legal_entity','unknown'];
 const type=page.locator('#edrMonitoringType');
 const search=page.locator('#edrMonitoringSearch');
 const qas=t=>page.waitForResponse(r=>status(r,'/api/edr-monitoring')&&(new URL(r.url()).searchParams.get('entity_type')||'')===t&&r.ok());
 async function csvCodes(listUrl){
   const resp=await page.request.get(new URL(listUrl,page.url()).href);
   assert(resp.ok(),await resp.text());
   return (await resp.text()).replace(/^\uFEFF/,'').trim().split(/\r?\n/).slice(1).map(line=>line.split(',')[0].replaceAll('"','')).sort();
 }
 async function compare(resp,t){
   const list=await resp.json();
   assert.equal(list.total,list.items.length);
   assert.equal(Object.values(list.kpis).reduce((a,b)=>a+b,0),list.total);
   const ids=list.items.map(x=>x.supplier_code).sort();
   const expected={legal_entity:keys[0],individual_entrepreneur:keys[1],foreign_legal_entity:keys[2]}[t];
   if(expected)assert(ids.includes(expected));
   const pending=page.locator('#edrMonitoringExport');
   await page.waitForFunction(t=>new URL(document.querySelector('#edrMonitoringExport').href).searchParams.get('entity_type')===t,t);
   const url=await pending.getAttribute('href');
   assert.deepEqual(await csvCodes(url),ids);
   const selected=await page.request.post(new URL('/api/supplier-edr-export',page.url()).href,
     {data:{supplier_codes:keys,view:'edr_monitoring',filters:{entity_type:t}}});
   assert(selected.ok(),await selected.text());
   const selectedIds=(await selected.text()).replace(/^\uFEFF/,'').trim().split(/\r?\n/).slice(1).map(line=>line.split(',')[0].replaceAll('"',''));
   assert.deepEqual(selectedIds,expected?[expected]:[]);
   return ids;
 }
 const first=qas('');
 await page.locator('#edrMonitoringNav').click();
 await first;
 for(const [i,t] of groupTypes.entries()){
   const next=groupTypes[(i+1)%groupTypes.length];
   await page.locator('#edrMonitoringFilterSummary').click();
   await page.locator('#edrMonitoringFilterPanel').waitFor();
   if(!await type.isVisible())await page.locator('[data-edr-filter-section="entity_type"] .edr-monitoring-filter-heading').click();
   await type.selectOption(t);
   const applied=qas(t);
   await page.locator('#edrMonitoringApply').click();
   await compare(await applied,t);
   if(!await page.locator('#edrMonitoringFilterPanel').isVisible())await page.locator('#edrMonitoringFilterSummary').click();
   if(!await type.isVisible())await page.locator('[data-edr-filter-section="entity_type"] .edr-monitoring-filter-heading').click();
   await type.selectOption(next);
   const filtered=qas(t);
   await page.evaluate(()=>showModule('history'));
   await page.locator('#pqmBack').click();
   await compare(await filtered,t);
   assert.equal(await type.inputValue(),next);
   assert.equal(await type.getAttribute('data-applied-filter-value'),t);
   if(await page.locator('#edrMonitoringFilterPanel').isVisible())await page.locator('#edrMonitoringClose').click();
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
   await page.keyboard.press('End');
   await page.waitForFunction(()=>{const p=document.querySelector('#suppliersView .supplier-table-scroll[tabindex]');return p.scrollTop>0&&p.scrollHeight-p.scrollTop-p.clientHeight<2;});
   const last=await pane.evaluate(p=>{const row=p.querySelector('tbody tr:last-child'),r=row.getBoundingClientRect(),b=p.getBoundingClientRect(),h=p.querySelector('th').getBoundingClientRect();return {code:row.dataset.supplierCode,visible:r.bottom<=b.bottom+1&&r.top>=h.bottom-1};});
   assert(last.visible);
   await page.keyboard.press('Home');
   await page.waitForFunction(()=>document.querySelector('#suppliersView .supplier-table-scroll[tabindex]').scrollTop<2);
   result.push({theme,...last});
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
 const response=await page.request.post(new URL('/api/history-columns',page.url()).href,{data:{columns}});
 assert(response.ok(), await response.text());
 await page.reload();
 await page.locator('#historyNav').click();
 await page.locator('#historyView thead [data-history-column=review_officer]').waitFor();
 const result=await page.evaluate(()=>historyColumns.slice(0,4).map(c=>[c.key,c.width,c.pin||'']));
 assert.deepEqual(result,[['code',314,'left'],['supplier',411,''],['decision',90,''],['review_officer',110,'']]);
 passed('LEGACY_HISTORY_COLUMNS',{result,restoredAfterReload:true});
}
(async()=>{
 const config=JSON.parse(fs.readFileSync('/gate-run/service.json','utf8'));
 let browser;
 try{
  browser=await chromium.launch();
  const roles=['admin','officer','viewer'];
  for(const role of roles){
   const context=await browser.newContext({viewport:{width:1536,height:790},deviceScaleFactor:1.25,timezoneId:'Europe/Kyiv'});
   const tcp=require('./browser-contract.cjs').observe(context,config);
   const page=await context.newPage();page.setDefaultTimeout(22000);
   page.on('pageerror',err=>console.error('PAGEERROR',err.stack));
   await login(page,config,role);
   const features=await json(page,'/api/runtime-features');
   assert.equal(features.sandbox_mode,true);
   for(const theme of ['light','dark']){
     await page.evaluate(theme=>PqmThemeUI.apply(theme),theme);
     assert.equal(await page.locator('html').getAttribute('data-theme'),theme);
   }
   passed('ROLE',{role,themes:['light','dark']});
   if(role==='admin'){
    const checks=process.argv.slice(2);
    if(!checks.length||checks.includes('history'))await history(page);
    if(!checks.length||checks.includes('static'))await staticResources(page,config);
    if(checks.includes('targeted'))await targeted(page);
    if(checks.includes('suppliers'))await supplierTable(page);
    if(checks.includes('columns'))await oldColumns(page);
   }
   await tcp();
   await context.close();
  }
 } finally{if(browser)await browser.close();}
})().catch(error=>{console.error(error);process.exitCode=1});
