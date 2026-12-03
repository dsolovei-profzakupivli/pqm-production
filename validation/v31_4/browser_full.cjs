/* Full unchanged PQM scripts + actual isolated API, no component stubs. */
const {chromium}=require('playwright');
const fs=require('fs'),path=require('path'),assert=require('assert/strict');
(async()=>{
 const browser=await chromium.launch({headless:true,channel:process.env.PQM_BROWSER_CHANNEL||undefined});const errors=[],bad=[],writes=[];let checks=0;
 try{
  for(const theme of ['light','dark']){
   const context=await browser.newContext({viewport:{width:1440,height:960}});
   await context.addCookies([{name:process.env.PQM_V314_COOKIE_NAME,value:process.env.PQM_V314_COOKIE,url:process.env.PQM_V314_URL}]);const page=await context.newPage();page.on('pageerror',e=>errors.push(e.message));
   page.on('response',r=>{if(r.status()>=500)bad.push({url:r.url(),status:r.status()})});page.on('request',r=>{if(!['GET','HEAD'].includes(r.method()))writes.push({method:r.method(),url:r.url()})});
   await page.route('**/*',r=>{if(!r.request().url().startsWith(process.env.PQM_V314_URL))return r.abort();return r.continue()});
   await page.goto(process.env.PQM_V314_URL+'/?view=edrMonitoring',{waitUntil:'domcontentloaded'});
   await page.waitForFunction(()=>!document.querySelector('#applicationShell').hidden&&typeof showModule==='function');
   await page.evaluate(theme=>{globalThis.PqmThemeUI?.apply(theme);showModule('edrMonitoring')},theme);
   // App startup owns its load. Capture a completed visible state atomically;
   // awaiting one superseded load does not imply the latest load has rendered.
   const first=await page.waitForFunction(()=>{const count=document.querySelectorAll('#edrMonitoringBody tr[data-edr-code]').length;return count===100&&edrMonitoringTotal===15603&&edrMonitoringPage===1?{count,info:document.querySelector('#edrMonitoringPageInfo').textContent}:false});
   const initial=await first.jsonValue();assert.equal(initial.count,100);checks++;
   assert.match(initial.info,/15.?603/);checks++;
   await page.locator('#edrMonitoringNext').click();await page.waitForFunction(()=>document.querySelector('#edrMonitoringPageInfo').textContent.includes('101–200'));checks++;
   // Use the real debounced input route. A second manual load can return null
   // when superseded while the legitimate debounced request is still rendering.
   await page.fill('#edrMonitoringSearch','11111111');
   const found=await page.waitForFunction(()=>{const rows=document.querySelectorAll('#edrMonitoringBody tr[data-edr-code]');return rows.length===1&&rows[0].dataset.edrCode==='11111111'&&edrMonitoringPage===1&&edrMonitoringTotal===1?{count:rows.length}:false});
   assert.equal((await found.jsonValue()).count,1);checks++;
   await page.evaluate(()=>window.scrollTo(0,0));await page.screenshot({path:path.join(process.env.PQM_V314_OUTPUT,`full-shell-${theme}.png`)});
   await context.close();
  }
  assert.deepEqual(errors,[]);assert.deepEqual(bad,[]);checks+=2;
  const result={status:'PASS',checks,themes:['light','dark'],shell:'all original scripts, real local synthetic API; no app/component stubs',page_errors:errors,http500:bad,non_read_requests:writes};
  fs.writeFileSync(path.join(process.env.PQM_V314_OUTPUT,'full-shell-result.json'),JSON.stringify(result,null,2));console.log(JSON.stringify(result));
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
