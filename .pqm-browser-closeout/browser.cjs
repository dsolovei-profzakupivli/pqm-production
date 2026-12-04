'use strict';
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const {execFileSync,spawn}=require('node:child_process');
const {createInterface}=require('node:readline');
const {chromium}=require('playwright');
const {accountTheme,assertTheme,core,go,layers,modal,press,supplierTypeKeyboard,winterPreference}=require('./layers.cjs');
const {cycle,decorations}=require('./motion.cjs');
const {catCalendar}=require('./calendar.cjs');

const commit='49946a7405d3bd7ca5e922c5d553094176a37c97';
const tree='0d7ae5e7c35ab6891957b262c0f66e265359a2e9';
const source=path.resolve(process.env.PQM_CANDIDATE);
const evidence=path.resolve(process.env.PQM_BROWSER_EVIDENCE);
const mode=process.argv[2]||'matrix';
const gitBase=process.env.PQM_GIT_DIR ? [`--git-dir=${process.env.PQM_GIT_DIR}`] : ['-C',source];
const git=(...args)=>execFileSync('git',[...gitBase,...args],{encoding:'utf8'}).trim();
assert.equal(git('rev-parse',`${commit}^{tree}`),tree);
if(!process.env.PQM_GIT_DIR){
  assert.equal(process.platform,'linux','Remote acceptance requires Linux');
  assert.equal(git('rev-parse','HEAD'),commit);
  assert.equal(git('status','--porcelain','--untracked-files=no'),'');
}
fs.mkdirSync(evidence,{recursive:true});
const emit=row=>fs.appendFileSync(path.join(evidence,`${mode}.jsonl`),JSON.stringify({commit,tree,platform:process.platform,scenario:mode,...row})+'\n');
const fixture=spawn(process.env.PQM_PYTHON||'python3',['-B','-u',path.join(source,'validation/v32_browser_fixture.py')],
  {cwd:source,stdio:['pipe','pipe','inherit']});
const responses=createInterface({input:fixture.stdout})[Symbol.asyncIterator]();
let serial=Promise.resolve();
let errorCount=0;
let cell=null;

const sizes=[[900,768],[1366,768],[1440,900],[1600,900],[1920,1080]];
const delay=(ms)=>new Promise(resolve=>setTimeout(resolve,ms));
const fail=error=>{errorCount++;emit({phase:'error',cell,error:String(error?.stack||error)});};
const formedStub={protocol_number:'FIXTURE-1',protocol_date:'2026-12-06',officer:'Fixture',status:'active',
  created_at:'2026-12-06T12:00:00Z',created_by:'fixture',count_all:25,count_admitted:25,count_rejected:0,history:[],
  items:Array.from({length:25},(_,i)=>({id:`fixture-${i}`,supplier_name:`Synthetic ${i}`,supplier_code:'01234567',
    pretty_id:'Fixture selection',protocol_decision:'admit'}))};
const chatStub={id:710,title:'Browser closeout synthetic chat',is_group:true,
  members:[{username:'sandbox.admin'},{username:'fixture.officer'}],unread_count:0};
const chatMessages=Array.from({length:18},(_,i)=>({id:71000+i,chat_id:710,sender_username:'fixture.officer',
  body:`Synthetic message ${i}`,created_at:'2026-12-06T12:00:00Z',marks:{reactions:[],work:{state:''}}}));

async function routeBridge(context, config, syntheticProduction=false) {
  await context.route('**/*',route=>{
    const req=route.request(), url=new URL(req.url());
    if(url.origin!==config.url)return route.abort();
    if(req.method()==='GET'&&url.pathname==='/api/protocol/formed/browser-closeout-fixture'){
      return route.fulfill({json:formedStub});
    }
    if(req.method()==='GET'&&url.pathname==='/api/chats')return route.fulfill({json:{items:[chatStub],unread:0}});
    if(req.method()==='GET'&&url.pathname==='/api/chats/710/messages')return route.fulfill({json:{items:chatMessages,has_older:false}});
    const operation=serial.then(async()=>{
      fixture.stdin.write(JSON.stringify({method:req.method(),path:url.pathname+url.search,
        headers:await req.allHeaders(),body:req.postDataBuffer()?.toString('base64')||''})+'\n');
      const line=await responses.next();
      if(line.done)throw Error('Synthetic HTTP fixture closed');
      const response=JSON.parse(line.value);
      if(response.error)throw Error(`${url.pathname}: ${response.error}`);
      if(response.status>=500)throw Error(`${req.method()} ${url.pathname}: HTTP ${response.status}`);
      let body=Buffer.from(response.body,'base64');
      if(syntheticProduction&&req.isNavigationRequest()&&url.pathname==='/'){
        const html=body.toString('utf8');
        assert(html.includes('data-pqm-environment="sandbox"'));
        body=Buffer.from(html.replace('data-pqm-environment="sandbox"','data-pqm-environment="production"'));
        for(const key of Object.keys(response.headers))if(key.toLowerCase()==='content-length')delete response.headers[key];
      }
      return route.fulfill({status:response.status,headers:response.headers,body});
    });
    serial=operation.catch(async error=>{fail(error);await route.abort().catch(()=>{});});
    return serial;
  });
}

async function login(page, config) {
  await page.goto(config.url);
  await page.locator('#loginUsername').fill('sandbox.admin');
  await page.locator('#loginPassword').fill(config.password);
  await page.locator('#loginForm button[type=submit]').click();
  await page.locator('#applicationShell').waitFor();
  await go(page,'#workQueueNav','#workQueueView');
  await page.locator('#queueDistributionRows button').first().waitFor({timeout:25000});
}

async function inventory(page, record, theme) {
  await assertTheme(page,theme);
  // Compare static source inventory to delivered markup, and separately exercise runtime-created layers.
  const html=fs.readFileSync(path.join(source,'index.html'),'utf8');
  const declared=[...html.matchAll(/<dialog\b[^>]*\bid="([^"]+)"/g)].map(m=>m[1]);
  const runtime=await page.locator('dialog[id]').evaluateAll(items=>items.map(el=>el.id));
  assert(declared.every(id=>runtime.includes(id)));
  for(const id of runtime) {
    if(/^(accountSettingsDialog|columnsDialog|cardsDialog|newChatDialog|historyColumnsDialog)$/.test(id))continue;
    const selector='#'+id;
    record({phase:'started',layer:selector,mode:'native-layer-on-real-DOM'});
    const result=await modal(page,selector,()=>page.locator(selector).evaluate(el=>{
      if(el.id==='supplierEdrApplyDialog')showSupplierEdrApplyResult({last_result:'success',last_result_summary:{successful:1}});
      el.showModal();
    }),'native-layer-on-real-DOM');
    record({phase:'finished',status:'PASS',...result});
  }
  await go(page,'#historyNav','#historyView');
  record({phase:'started',layer:'#historyColumnsDialog'});
  record({phase:'finished',status:'PASS',...await modal(page,'#historyColumnsDialog',()=>press(page,'#historyColumnsButton'))});
  await go(page,'#suppliersNav','#suppliersView');
  record({phase:'started',layer:'.system-width-dialog'});
  record({phase:'finished',status:'PASS',...await modal(page,'.system-width-dialog',()=>press(page,'#suppliersView .system-width-button'))});
  await go(page,'#applicationsNav','#applicationsView');
  record({phase:'started',layer:'#formedProtocolDialog'});
  record({phase:'finished',status:'PASS',...await modal(page,'#formedProtocolDialog',()=>page.evaluate(()=>openFormedProtocol('browser-closeout-fixture')),'application-renderer/synthetic-GET')});
  record({phase:'started',layer:'#auditValueDialog'});
  await page.evaluate(()=>{
    renderAudit({pages:1,total:1,items:[{changed_at:'2026-12-06T12:00:00Z',changed_by:'fixture',submission_id:'fixture',
      field_name:'fixture',old_value:'Old data '.repeat(450),new_value:'New data '.repeat(500)}]});
    document.querySelector('#auditDialog').showModal();
  });
  record({phase:'finished',status:'PASS',...await modal(page,'#auditValueDialog',()=>press(page,'#auditBody [data-audit-row]'),'nested-audit/synthetic-read-only')});
  await page.locator('#auditDialog .dialog-close').click();
  await page.locator('#auditDialog').waitFor({state:'hidden'});
  await go(page,'#workQueueNav','#workQueueView');
}

async function matrix(page, windowSession, windowId, extension, config) {
  const baselineDpr=await page.evaluate(()=>devicePixelRatio);
  const debug=mode==='preflight';
  const retained=JSON.parse(fs.readFileSync(path.join(__dirname,'prior-run.json'))).retainedCells;
  for(const [width,height] of debug?[[Number(process.env.PQM_PREFLIGHT_WIDTH||1440),Number(process.env.PQM_PREFLIGHT_HEIGHT||900)]]:sizes){
    await windowSession.send('Browser.setWindowBounds',{windowId,bounds:{width,height,left:0,top:0}});
    for(const zoom of debug?[1]:[1,.9]){
      const measuredZoom=await extension.evaluate(async({origin,zoom})=>{
        const [tab]=await chrome.tabs.query({url:origin+'/*'});
        await chrome.tabs.setZoom(tab.id,zoom);
        return chrome.tabs.getZoom(tab.id);
      },{origin:config.url,zoom});
      assert.equal(measuredZoom,zoom);
      await page.waitForFunction(dpr=>Math.abs(devicePixelRatio-dpr)<.01,baselineDpr*zoom);
      for(const theme of ['light','dark'])for(const winter of debug?[true]:[true,false]){
        if(!debug&&retained.some(row=>row.width===width&&row.height===height&&row.zoom===zoom&&row.theme===theme&&row.winter===winter))continue;
        cell={width,height,zoom,measuredZoom,theme,winter};
        const suffix=`${width}x${height}-${zoom}-${theme}-${winter?'winter':'control'}`;
        try {
          const appearance=await accountTheme(page,theme);
          await go(page,'#workQueueNav','#workQueueView');
          if((await page.evaluate(()=>document.documentElement.dataset.pqmWinter))!==(winter?'on':'off')){
            await winterPreference(page,winter);
          }
          const observed=await page.evaluate(()=>({outerWidth,outerHeight,innerWidth,innerHeight,dpr:devicePixelRatio,
            overflow:document.documentElement.scrollWidth>innerWidth,
            styleZoom:getComputedStyle(document.documentElement).zoom,
            star:document.querySelector('#winter-nav-star')?.getAnimations().some(a=>a.playState==='running')??false}));
          assert.deepEqual([observed.outerWidth,observed.outerHeight],[width,height]);
          assert(!observed.overflow,'Horizontal overflow on Work Queue');
          assert.equal(Number(observed.styleZoom),1,'CSS zoom is not native browser zoom');
          assert.equal(observed.star,winter,'Winter animation state differs from the fixture setting');
          emit({phase:'matrix-start',cell,observed,appearance,themeObserved:await assertTheme(page,theme)});
          const record=row=>emit({cell,...row});
          if(!debug&&(width===900||width===1920)){
            await press(page,'#accountSettingsBtn');
            await page.locator('#accountSettingsDialog').waitFor();
            emit({phase:'theme-verified',cell,group:'account screenshot',themeObserved:await assertTheme(page,theme)});
            await page.screenshot({path:path.join(evidence,`popup-${width}-${zoom}-${theme}-${winter?'winter':'control'}.png`)});
            await page.locator('#accountSettingsClose').click();
          }
          await core(page,record,theme);
          await inventory(page,record,theme);
          const themeObserved=await assertTheme(page,theme);
          await page.screenshot({path:path.join(evidence,`${mode}-${suffix}.png`)});
          emit({phase:'matrix-finish',cell,status:'PASS',themeObserved});
        }catch(error){
          if(debug)throw error;
          fail(error);
          await page.screenshot({path:path.join(evidence,`matrix-failure-${suffix}.png`),timeout:3000}).catch(()=>{});
          await page.reload();
          await page.locator('#applicationShell').waitFor();
        }
      }
    }
  }
}

(async()=>{
  const line=await responses.next();
  assert(!line.done,'Synthetic HTTP fixture did not initialize');
  const config=JSON.parse(line.value);
  const context=await chromium.launchPersistentContext('',{
    headless:true,executablePath:process.env.PQM_CHROMIUM_EXECUTABLE||chromium.executablePath(),
    ignoreDefaultArgs:['--disable-extensions'],args:['--enable-unsafe-extension-debugging','--screen-info={0,0 2200x1400}'],viewport:null,
  });
  const page=context.pages()[0];
  page.on('pageerror',fail);
  page.setDefaultTimeout(6500);
  try {
    const ws=await context.newCDPSession(page);
    const browser=await context.browser().newBrowserCDPSession();
    const version=await browser.send('Browser.getVersion');
    assert(/Chrome\//.test(version.product),version.product);
    emit({phase:'browser',product:version.product,revision:version.revision,userAgent:version.userAgent});
    const {windowId}=await ws.send('Browser.getWindowForTarget');
    await ws.send('Browser.setWindowBounds',{windowId,bounds:{width:1960,height:1080,left:0,top:0}});
    let extension;
    if(mode==='matrix'||mode==='preflight'||mode==='preflight-controls'){
      const {id}=await browser.send('Extensions.loadUnpacked',{path:path.join(__dirname,'native-zoom-extension')});
      extension=await context.newPage();
      await extension.goto(`chrome-extension://${id}/control.html`);
    }
    await routeBridge(context,config,mode==='calendar-production-marker');
    await page.bringToFront();
    const winterDate=new Date('2026-12-06T12:00:00Z');
    await page.clock.setFixedTime(mode==='calendar-production-marker'?new Date('2026-12-05T21:59:59.999Z'):winterDate);
    await login(page,config);
    if(mode==='matrix'||mode==='preflight')await matrix(page,ws,windowId,extension,config);
    else if(mode==='preflight-controls'){
      assert(process.env.PQM_GIT_DIR,'Controls preflight is local only');
      const nativeZoom=await extension.evaluate(async origin=>{
        const [tab]=await chrome.tabs.query({url:origin+'/*'});
        await chrome.tabs.setZoom(tab.id,.9);
        return chrome.tabs.getZoom(tab.id);
      },config.url);
      assert.equal(nativeZoom,.9);
      const light=await accountTheme(page,'light');
      await page.evaluate(()=>PqmThemeUI.apply('dark'));
      await assertTheme(page,'dark');
      await press(page,'#accountSettingsBtn');
      await page.locator('#accountSettingsDialog').waitFor();
      await assert.rejects(assertTheme(page,'dark'),/Actual theme differs/);
      const restored=await assertTheme(page,'light');
      await press(page,'#accountSettingsClose');
      const dark=await accountTheme(page,'dark');
      await page.reload();
      await page.locator('#applicationShell').waitFor();
      const reloaded=(await accountTheme(page,'dark')).before;
      assert.equal(reloaded,'dark','Dark theme was not persisted in the account');
      emit({check:'account theme and incorrect draft label rejected',light,dark,restored,reloaded,status:'PASS'});
      await go(page,'#workQueueNav','#workQueueView');
      await press(page,'#queueStatisticsFilterToggle');
      await press(page,'[data-statistics-filter-section=supplier_type] .queue-statistics-section-toggle');
      const select=page.locator('#queueStatisticsFilterPanel select[data-statistics-filter=supplier_type]');
      await select.selectOption('unknown');
      const keyboardValues=await supplierTypeKeyboard(page,select);
      const realPress=page.keyboard.press;
      page.keyboard.press=async function(key){if(key==='ArrowDown')return;return realPress.call(this,key);};
      try { await assert.rejects(supplierTypeKeyboard(page,select),/Supplier type after ArrowDown/); }
      finally { page.keyboard.press=realPress; }
      emit({check:'exact keyboard movement and no-op rejection',nativeZoom,keyboardValues,status:'PASS'});
      await page.screenshot({path:path.join(evidence,'preflight-controls.png')});
    }
    else if(mode.startsWith('cycle-')){
      const theme=mode.split('-')[1];
      emit({phase:'theme-verified',theme,appearance:await accountTheme(page,theme)});
      await cycle(page,1,row=>emit({theme,...row}),layers);
      await assertTheme(page,theme);
      await page.screenshot({path:path.join(evidence,`${mode}.png`)});
    }else if(mode.startsWith('decorations-')){
      const theme=mode.split('-')[1];
      emit({phase:'theme-verified',theme,appearance:await accountTheme(page,theme)});
      const {verifyWinterSnowman}=require(path.join(source,'validation/winter_snowman_browser.cjs'));
      // The inherited snowman probe uses its own viewport sequence. Keep the native-window matrix separate.
      await page.setViewportSize({width:1960,height:1080});
      await verifyWinterSnowman(page);
      emit({phase:'snowman-sequence',theme,status:'PASS'});
      await decorations(page,row=>emit({theme,...row}),layers);
      await assertTheme(page,theme);
      await page.screenshot({path:path.join(evidence,`${mode}.png`)});
    }else if(mode==='calendar-production-marker'){
      await delay(300);
      const state=await page.evaluate(()=>({environment:document.documentElement.dataset.pqmEnvironment,
        early:document.documentElement.dataset.pqmSandboxWinterEarlyAccess,winter:document.documentElement.dataset.pqmWinter,
        winterNodes:!!document.querySelector('#winter-landscape,#winter-sleigh,#winter-nav-star')}));
      assert.equal(state.environment,'production');
      assert.equal(state.early,'on','same early marker must be present in this negative fixture');
      assert.notEqual(state.winter,'on');assert(!state.winterNodes);
      emit({phase:'negative-non-sandbox',state,status:'PASS',coverage:'runtime guard on exact JS with a synthetic environment marker'});
    }else if(mode.includes('calendar')){
      // Reuse the accepted calendar helper for boundary flag permutations and the independent cat path.
      if(mode.startsWith('calendar-early-'))process.argv.push('--early-boundaries');
      await catCalendar(page,emit,winterPreference,accountTheme,assertTheme);
      await page.screenshot({path:path.join(evidence,`${mode}.png`)});
    }else throw Error(`Unknown acceptance mode: ${mode}`);
    assert.equal(errorCount,0,'Browser or fixture errors occurred');
    emit({phase:'complete',status:'PASS'});
  }catch(error){
    fail(error);
    await page.screenshot({path:path.join(evidence,`${mode}-failure.png`),timeout:3000}).catch(()=>{});
    throw error;
  }finally{
    await context.unrouteAll({behavior:'wait'});await serial;await context.close();
    fixture.stdin.end();
  }
})().catch(error=>{console.error(error);fixture.stdin.end();process.exitCode=1;});
