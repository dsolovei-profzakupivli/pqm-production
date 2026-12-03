/* Original registry component in the real PQM shell; actual synthetic HTTP API. */
const {chromium}=require('playwright');
const fs=require('fs'),path=require('path'),assert=require('assert/strict');
const root=path.resolve(__dirname,'../..'),output=process.env.PQM_V314_OUTPUT;
const app=fs.readFileSync(path.join(root,'app.js'),'utf8');
const line=name=>{const s=app.split('\n').find(x=>x.startsWith('function '+name+'(')||x.startsWith('async function '+name+'('));assert(s,name);return s};
const component=`const $=s=>document.querySelector(s),$$=s=>[...document.querySelectorAll(s)],API='/api';
let frameworkOptions=[{}],edrMonitoringLoadSequence=0,edrMonitoringPage=1,edrMonitoringPages=1,edrMonitoringTotal=0,edrMonitoringItems=[],edrMonitoringSelected=new Set(),edrMonitoringSort='freshness',edrMonitoringDirection='asc';
let edrMonitoringStatusSelections={prozorro_status:new Set(),edr_status:new Set()};
const esc=x=>String(x??'').replace(/[&<>\"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','\"':'&quot;',"'":'&#39;'}[c]));
const displayDateOnly=x=>String(x||''),displayEdrDate=x=>String(x||'');
function saveEdrMonitoringFilters(){};function renderEdrMonitoringEdrStatuses(){};function applyEdrMonitoringColumns(){};function updateEdrMonitoringSelection(){};
`+app.split('\n').find(x=>x.startsWith('const edrFreshnessLabels='))+'\n'+['edrMonitoringParams','request','edrMonitoringLatestResponse','loadEdrMonitoring'].map(line).join('\n');
(async()=>{
 const browser=await chromium.launch({headless:true,channel:process.env.PQM_BROWSER_CHANNEL||undefined});let checks=0;const errors=[];
 try{
  for(const theme of ['light','dark']){
   const context=await browser.newContext({viewport:{width:1440,height:960}});await context.addCookies([{name:process.env.PQM_V314_COOKIE_NAME,value:process.env.PQM_V314_COOKIE,url:process.env.PQM_V314_URL}]);const page=await context.newPage();page.on('pageerror',e=>errors.push(e.message));
   await page.route('**/*.js*',r=>r.fulfill({body:'',contentType:'application/javascript'}));
   await page.goto(process.env.PQM_V314_URL,{waitUntil:'domcontentloaded'});
   await page.evaluate(theme=>{document.documentElement.dataset.theme=theme;document.querySelector('#loginGate').hidden=true;document.querySelector('#applicationShell').hidden=false;document.querySelectorAll('#applicationShell > main').forEach(x=>x.hidden=true);document.querySelector('#edrMonitoringView').hidden=false},theme);
   await page.addScriptTag({content:component});await page.evaluate(()=>loadEdrMonitoring());
   assert.equal(await page.locator('#edrMonitoringBody tr').count(),100);checks++;
   assert.equal(await page.locator('#edrMonitoringKpis strong').evaluateAll(es=>es.reduce((s,e)=>s+Number(e.textContent.replace(/\D/g,'')),0)),15603);checks++;
   assert.match(await page.locator('#edrMonitoringPageInfo').innerText(),/15.?603/);checks++;
   await page.evaluate(()=>{edrMonitoringPage=2;return loadEdrMonitoring()});assert.match(await page.locator('#edrMonitoringPageInfo').innerText(),/101–200/);checks++;
   await page.fill('#edrMonitoringSearch','11111111');await page.evaluate(()=>{edrMonitoringPage=1;return loadEdrMonitoring()});assert.equal(await page.locator('#edrMonitoringBody tr[data-edr-code]').count(),1);checks++;
   await page.fill('#edrMonitoringSearch','');await page.evaluate(()=>{const select=document.querySelector('#edrMonitoringDk');select.value='77770000-1';return loadEdrMonitoring()});assert.equal(await page.locator('#edrMonitoringBody tr[data-edr-code]').getAttribute('data-edr-code'),'22222222');checks++;
   await page.evaluate(()=>document.querySelector('#edrMonitoringDk').value='');await page.evaluate(()=>{edrMonitoringSort='supplier_code';edrMonitoringDirection='desc';return loadEdrMonitoring()});assert.equal(await page.locator('#edrMonitoringBody tr').count(),100);checks++;
   // Deliberately delayed actual response must not replace a newer selection.
   let delayed=false;
   await page.route('**/api/edr-monitoring?*',async r=>{if(!delayed){delayed=true;const response=await r.fetch();await new Promise(resolve=>setTimeout(resolve,250));return r.fulfill({response})}return r.continue()});
   await page.evaluate(async()=>{const old=loadEdrMonitoring();document.querySelector('#edrMonitoringSearch').value='22222222';const fresh=loadEdrMonitoring();await Promise.all([old,fresh])});assert.equal(await page.locator('#edrMonitoringBody tr[data-edr-code]').getAttribute('data-edr-code'),'22222222');checks++;
   await page.unroute('**/api/edr-monitoring?*');await page.evaluate(()=>window.scrollTo(0,0));await page.screenshot({path:path.join(output,`registry-${theme}.png`)});
   await page.route('**/api/edr-monitoring?*',r=>r.fulfill({status:503,json:{error:'Не вдалося перевірити актуальність реєстру ЄДР. Повторіть запит.',retryable:true}}));
   await page.evaluate(()=>loadEdrMonitoring());assert.match(await page.locator('#edrMonitoringBody').innerText(),/Повторіть запит/);assert(!/не знайдено/.test(await page.locator('#edrMonitoringBody').innerText()));checks+=2;
   await page.screenshot({path:path.join(output,`unavailable-${theme}.png`)});await context.close();
  }
  assert.deepEqual(errors,[]);checks++;
  const result={status:'PASS',checks,themes:['light','dark'],api:'actual local synthetic registry; browser 503 response injected, real server 503 separately HTTP-tested',harness:'unchanged shell and request/params/sequence/renderer functions; unrelated app startup and column/preferences helpers omitted'};
  fs.writeFileSync(path.join(output,'browser-result.json'),JSON.stringify(result,null,2));console.log(JSON.stringify(result));
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
