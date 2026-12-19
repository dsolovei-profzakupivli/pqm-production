const fs = require('node:fs');
const path = require('node:path');
const assert = require('node:assert/strict');
const { chromium } = require('playwright');
const {spawn} = require('node:child_process');
const readline = require('node:readline');
const fixture = spawn(process.env.PQM_PYTHON || 'python3',
  ['-B','-u',path.join(__dirname,'v32_browser_fixture.py')],
  {cwd:path.resolve(__dirname,'..'),stdio:['pipe','pipe','inherit']});
const lines = readline.createInterface({input:fixture.stdout})[Symbol.asyncIterator]();
const out=process.env.PQM_V32_EVIDENCE;
if(out)fs.mkdirSync(out,{recursive:true});
const {verifyWorkQueueTheme}=require('./work_queue_theme_styles.cjs');
const {verifyWinterSnowman}=require('./winter_snowman_browser.cjs');
const {verifyDrilldowns}=require('./v32_drilldown_checks.cjs');
const {verifyV327Ui,verifyV327CounterNavigation}=require('./v327_ui_browser.cjs');
let config, requests=Promise.resolve();
async function forward(route) {
  const req=route.request(), url=new URL(req.url());
  if(url.origin!==config.url) return route.abort();
  const send = requests.then(async()=>{
    fixture.stdin.write(JSON.stringify({method:req.method(),path:url.pathname+url.search,
      headers:await req.allHeaders(),body:req.postDataBuffer()?.toString('base64')||''})+'\n');
    const {value}=await lines.next();
    if(!value) throw Error('Fixture closed');
    const response=JSON.parse(value);
    if(response.error) throw Error(url.pathname+': '+response.error);
    if(response.status>=500)throw Error(`${req.method()} ${url.pathname}: HTTP ${response.status}`);
    return route.fulfill({status:response.status,headers:response.headers,body:Buffer.from(response.body,'base64')});
  });
  requests=send.catch(error=>{process.exitCode=1;console.error(error);return route.abort()});
  return requests;
}
const date = days => new Date(Date.parse(config.today) - days*86400000).toISOString().slice(0,10);
async function entry(page) {
  await page.goto(config.url+"/?pqm-winter=1");
  await page.locator('#loginUsername').fill('sandbox.admin');
  await page.locator('#loginPassword').fill(config.password);
  await page.locator('#loginForm button[type=submit]').click();
  await page.locator('#applicationShell').waitFor();
  await page.locator('#workQueueNav').click();
  await page.locator('#queueProtocolFrom').waitFor();
}
async function period(page, days, count) {
  await page.locator('#queueProtocolFrom').fill(date(days));
  await page.locator('#queueProtocolTo').fill(date(days));
  await Promise.all([
    page.waitForResponse(response=>response.url().includes('/api/uo-work-queue?') && !response.url().includes('summary=') && response.ok()),
    page.locator('#queueProtocolApply').click(),
  ]);
  await page.waitForFunction(n=>document.querySelectorAll('#queueProtocolOfficerCards .protocol-officer-card').length===n,count);
  if(count) await page.waitForFunction(()=>[...document.querySelectorAll('#queueProtocolOfficerCards [data-progress-percent]')].every(node=>node.textContent.endsWith('%')));
}
(async()=>{
 const {value}=await lines.next();
 if(!value)throw Error('V32 fixture did not initialize');
 config=JSON.parse(value);
 const browser=await chromium.launch(process.env.PQM_CHROMIUM_EXECUTABLE ? {executablePath:process.env.PQM_CHROMIUM_EXECUTABLE} : {});
 try{
 for(const theme of ['light','dark']){
 const context=await browser.newContext({viewport:{width:1920,height:1080}});
 await context.route('**/*',forward);
 const page=await context.newPage();
 await page.clock.setFixedTime(new Date('2026-12-06T12:00:00Z'));
 await entry(page);
 await page.evaluate(theme=>PqmThemeUI.apply(theme),theme);
 await verifyWinterSnowman(page);
 console.log(theme+' V32.6 interactive snowman PASS');
 await page.locator('#queueDistributionRows button').first().waitFor();
 await period(page,1,6);
 const stats=page.locator('#queueStatisticsCard'), toggle=page.locator('#queueStatisticsVisibility');
 const controls=page.locator('.queue-display-settings summary');
 const defaultDisplay={statistics:true,kpis:true,trend:true,table:false,distribution:true};
 assert.equal(await stats.isVisible(),defaultDisplay.statistics,theme+' default statistics');
 assert.equal(await toggle.getAttribute('aria-expanded'),'true');
 for(const [key,checked] of Object.entries(defaultDisplay).filter(([key])=>key!=='statistics')){
   assert.equal(await page.locator('[data-queue-display='+key+']').isChecked(),checked,theme+' default '+key);
 }
 assert.equal(await page.locator('.queue-statistics-officers').isVisible(),false,theme+' table hidden by default');
 console.log(theme+' default table hidden PASS');
 const snap=()=>page.evaluate(()=>{
  const box=el=>{const {x,y,width,height}=el.getBoundingClientRect();return {x,y,width,height}};
  const left=document.querySelector('.queue-summary-left');
  const background=document.querySelector('#winter-landscape');
  const style=getComputedStyle(background,'::before');
  return {left:box(left),blocks:[...left.querySelectorAll('.qualification-summary-card')].map(el=>({box:box(el),data:el.innerText, cards:[...el.querySelectorAll(".qualification-summary-officer,.publication-kpi")].map(card=>({box:box(card),text:card.innerText,visible:getComputedStyle(card).visibility})), dates:[...el.querySelectorAll("input[type=date]")].map(input=>input.value)})),
   lane:box(document.querySelector('#workQueueSeasonalLane')),
   buttons:[...document.querySelectorAll(".queue-display-icon")].map(box), landscape:box(background), image:[style.backgroundImage,style.backgroundSize,style.backgroundPosition],
   horizontalOverflow:document.documentElement.scrollWidth>innerWidth};
 });
 await page.emulateMedia({reducedMotion:'no-preference'});
 const flying=await page.locator('#winter-sleigh').evaluate(el=>{
   const animation=el.getAnimations()[0];
   if(!animation)return false;
   animation.currentTime=6000;
   return animation.playState==='running';
 });
 assert(flying);
 for(const control of [toggle,controls]){
   await control.hover();
   assert(await control.evaluate(el=>{
     const r=el.getBoundingClientRect();
     return el.contains(document.elementFromPoint(r.x+r.width/2,r.y+r.height/2))
       && getComputedStyle(el,'::after').visibility==='visible'
       && getComputedStyle(el,'::after').content.includes(el.getAttribute('aria-label'));
   }));
 }
 await page.mouse.move(15,220);
 await toggle.focus();
 await page.keyboard.press('Tab');
 assert.equal(await controls.evaluate(el=>getComputedStyle(el,'::after').visibility),'visible');
 await controls.press('Enter');
 assert(await controls.evaluate(el=>el.parentElement.open));
 await controls.press('Enter');
 await controls.blur();
 await verifyWorkQueueTheme(page,theme);
 const before=await snap();
 const panel=await stats.boundingBox();
 for(const button of before.buttons)assert.equal(panel.y-button.y-button.height,5);
 assert.equal(before.blocks.length,2);
 assert(before.blocks.every(block=>block.box.height>0));
 assert.equal(before.lane.height,126);
 assert(!before.horizontalOverflow);
 if(out)await page.screenshot({path:path.join(out,theme+'-before.png')});
 await toggle.click();await stats.waitFor({state:'hidden'});
 assert.deepEqual(await snap(),before);
 assert.equal(await toggle.getAttribute('aria-expanded'),'false');
 assert.equal(await toggle.locator('.queue-eye-slash').isVisible(),false);
 assert.equal(await page.evaluate(()=>{
   const left=document.querySelector('.queue-summary-left').getBoundingClientRect();
   const grid=document.querySelector('.work-queue-operational-grid');
   return Math.abs(left.width*2+parseFloat(getComputedStyle(grid).columnGap)-grid.getBoundingClientRect().width)<1;
 }),true);
 if(out)await page.screenshot({path:path.join(out,theme+'-hidden.png')});
 await toggle.click();await stats.waitFor();
 const panelMap={trend:'.queue-statistics-trend',table:'.queue-statistics-officers',distribution:'.queue-statistics-distribution',kpis:'#queueStatisticsKpis'};
 await controls.click();
 // Establish the matrix precondition through the same controls used by the UO.
 for(const [key,selector] of Object.entries(panelMap)){
   await page.locator('[data-queue-display='+key+']').check();
   await page.locator(selector).waitFor();
 }
 for(const [key,selector] of Object.entries(panelMap)){
   const input=page.locator('[data-queue-display='+key+']');
   await input.uncheck();await page.locator(selector).waitFor({state:'hidden'});
   for(const [other,otherSelector] of Object.entries(panelMap))if(other!==key)assert(await page.locator(otherSelector).isVisible());
   await input.check();await page.locator(selector).waitFor();
 }
 await page.locator('[data-queue-display=trend]').uncheck();
 await controls.click();
 await page.locator('#queueStatisticsFilterToggle').click();
 await page.locator('[data-statistics-filter-section=supplier_type] .queue-statistics-section-toggle').click();
 await page.locator('[data-statistics-filter=supplier_type]').selectOption('legal_entity');
 await Promise.all([
   page.waitForResponse(response=>response.url().includes('summary=application-statistics')&&response.url().includes('entity_type=legal_entity')),
   page.locator('#queueStatisticsFilterApply').click()
 ]);
 const saved=()=>page.evaluate(()=>JSON.parse(localStorage.getItem('pqm.workQueue.statistics.v1:sandbox.admin')));
 assert.equal((await saved()).filters.selection.supplier_type,'legal_entity');
 await toggle.click();
 await page.reload();
 await page.locator('#applicationShell').waitFor();
 await page.locator('#workQueueNav').click();
 await stats.waitFor({state:'hidden'});
 assert.equal(await toggle.getAttribute('aria-expanded'),'false');
 assert.equal(await toggle.locator('.queue-eye-slash').isVisible(),false);
 await toggle.click();
 assert.equal(await page.locator('[data-statistics-filter=supplier_type]').inputValue(),'legal_entity');
 assert.equal(await page.locator('.queue-statistics-trend').isVisible(),false);
 await controls.click();
 await page.locator('#queueStatisticsDisplayReset').click();
 await page.locator('.queue-statistics-trend').waitFor();
 assert.equal(await stats.isVisible(),defaultDisplay.statistics,theme+' reset statistics');
 for(const [key,checked] of Object.entries(defaultDisplay).filter(([key])=>key!=='statistics')){
   assert.equal(await page.locator('[data-queue-display='+key+']').isChecked(),checked,theme+' reset '+key);
 }
 assert.equal(await page.locator('.queue-statistics-officers').isVisible(),false,theme+' reset keeps default table hidden');
 assert.equal((await saved()).filters.selection.supplier_type,'legal_entity');
 await controls.click();
 await page.locator('#queueStatisticsFilterToggle').click();
 await page.locator('#queueStatisticsFilterClose').click();
 await page.locator('#accountSettingsBtn').click();
 await page.locator('#accountSettingsDialog').waitFor();
 await page.locator('#pqmWinterEnabled').uncheck();
 await page.locator('#accountSettingsClose').click();
 await page.waitForFunction(()=>document.documentElement.dataset.pqmWinter==='off');
 await page.locator('#queueStatisticsFilterToggle').click();
 await page.locator('#queueStatisticsFilterClear').click();
 await page.locator('#queueStatisticsFilterClose').click();
 await page.locator('#queueDistributionRows button').first().waitFor();
 await verifyWorkQueueTheme(page,theme==='light'?'dark':'light');
 await verifyWorkQueueTheme(page,theme);
  await verifyDrilldowns(page,theme,config.roster);
 await verifyV327Ui(page,theme,out);
 await verifyV327CounterNavigation(page,theme);
 await context.unrouteAll({behavior:'wait'});await requests;await context.close();
 console.log(theme+' V32.3 PASS',JSON.stringify(before.left));
 }
 }finally{await browser.close();fixture.stdin.end()}
})().catch(error=>{console.error(error);fixture.stdin.end();process.exitCode=1});
