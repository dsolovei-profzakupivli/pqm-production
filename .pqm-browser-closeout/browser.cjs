'use strict';
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const {execFileSync,spawn}=require('node:child_process');
const {createInterface}=require('node:readline');
const {chromium}=require('playwright');
const {accountTheme,assertTheme,clickStableChat,core,go,modal,press,winterPreference}=require('./layers.cjs');

const commit='49946a7405d3bd7ca5e922c5d553094176a37c97';
const tree='0d7ae5e7c35ab6891957b262c0f66e265359a2e9';
const source=path.resolve(process.env.PQM_CANDIDATE);
const evidence=path.resolve(process.env.PQM_BROWSER_EVIDENCE);
const mode=process.argv[2]||'remaining';
assert(['remaining','probe'].includes(mode));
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
let runErrors=0;
const runFailed=error=>{
  runErrors++;
  emit({phase:'run-error',error:String(error?.stack||error)});
};
const formedStub={protocol_number:'FIXTURE-1',protocol_date:'2026-12-06',officer:'Fixture',status:'active',
  created_at:'2026-12-06T12:00:00Z',created_by:'fixture',count_all:25,count_admitted:25,count_rejected:0,history:[],
  items:Array.from({length:25},(_,i)=>({id:`fixture-${i}`,supplier_name:`Synthetic ${i}`,supplier_code:'01234567',
    pretty_id:'Fixture selection',protocol_decision:'admit'}))};
const chatStub={id:710,title:'Browser closeout synthetic chat',is_group:true,
  members:[{username:'sandbox.admin'},{username:'fixture.officer'}],unread_count:0};
const chatMessages=Array.from({length:18},(_,i)=>({id:71000+i,chat_id:710,sender_username:'fixture.officer',
  body:`Synthetic message ${i}`,created_at:'2026-12-06T12:00:00Z',marks:{reactions:[],work:{state:''}}}));

function chatResponse(method, url, body, state) {
  const pathname=url.pathname;
  if(method==='GET'&&pathname==='/api/chats')return {items:[chatStub],unread:0};
  if(method==='GET'&&pathname==='/api/chats/710/messages'){
    const after=Number(url.searchParams.get('after')||0);
    const before=Number(url.searchParams.get('before')||Infinity);
    const requestedKnown=new Set((url.searchParams.get('known')||'').split(',').map(Number));
    return {items:chatMessages.filter(item=>item.id>after&&item.id<before),
      updates:chatMessages.filter(item=>requestedKnown.has(item.id)),
      known_ids:chatMessages.filter(item=>requestedKnown.has(item.id)).map(item=>item.id),
      pages:1,has_older:false,has_more:false,new_count:0};
  }
  if(method==='POST'&&pathname==='/api/chats/710/read'){
    assert(chatMessages.some(item=>item.id===body?.message_id),'Unknown message in synthetic read receipt');
    state.readThrough=Math.max(state.readThrough,body.message_id);
    return {read:true,message_id:state.readThrough};
  }
  throw Error(`Unexpected synthetic chat route ${method} ${pathname}`);
}

async function routeBridge(context, config, state) {
  await context.route('**/*',route=>{
    const req=route.request(),url=new URL(req.url());
    if(url.origin!==config.url)return route.abort();
    const operation=serial.then(async()=>{
      if(req.method()==='GET'&&url.pathname==='/api/protocol/formed/browser-closeout-fixture'){
        return route.fulfill({json:formedStub});
      }
      if(/^\/api\/chats(?:\/|$)/.test(url.pathname)){
        const json=chatResponse(req.method(),url,req.method()==='POST'?req.postDataJSON():null,state);
        emit({phase:'fixture-chat-api',method:req.method(),path:url.pathname,status:200,readThrough:state.readThrough});
        return route.fulfill({json});
      }
      fixture.stdin.write(JSON.stringify({method:req.method(),path:url.pathname+url.search,
        headers:await req.allHeaders(),body:req.postDataBuffer()?.toString('base64')||''})+'\n');
      const line=await responses.next();
      if(line.done)throw Error('Synthetic HTTP fixture closed');
      const response=JSON.parse(line.value);
      if(response.error)throw Error(`${url.pathname}: ${response.error}`);
      if(response.status>=500)throw Error(`${req.method()} ${url.pathname}: HTTP ${response.status}`);
      return route.fulfill({status:response.status,headers:response.headers,body:Buffer.from(response.body,'base64')});
    });
    serial=operation.catch(async error=>{runFailed(error);await route.abort().catch(()=>{});});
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
    if(/^(accountSettingsDialog|columnsDialog|cardsDialog|newChatDialog|historyColumnsDialog|formedProtocolDialog|auditValueDialog)$/.test(id))continue;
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

const plan=JSON.parse(fs.readFileSync(path.join(__dirname,'baseline.json')));
const targets=plan.cells.filter(row=>row.missing.length);
assert.deepEqual(targets.map(row=>row.cell),[[900,768,.9,'dark',false],[1600,900,1,'dark',false]]);
assert(targets.every(row=>row.missing.length===33));
const suffix=cell=>`${cell.width}x${cell.height}-${cell.zoom}-${cell.theme}-control`;

async function remaining(page, ws, windowId, extension, config, chat) {
  let cellErrors=0;
  const baselineDpr=await page.evaluate(()=>devicePixelRatio);
  for(const target of targets){
    const [width,height,zoom,theme,winter]=target.cell;
    const cell={width,height,zoom,theme,winter};
    const record=row=>emit({cell,...row});
    const passed=[];
    try {
      await ws.send('Browser.setWindowBounds',{windowId,bounds:{width,height,left:0,top:0}});
      const measuredZoom=await extension.evaluate(async({origin,zoom})=>{
        const [tab]=await chrome.tabs.query({url:origin+'/*'});
        await chrome.tabs.setZoom(tab.id,zoom);
        return chrome.tabs.getZoom(tab.id);
      },{origin:config.url,zoom});
      assert.equal(measuredZoom,zoom);
      await page.waitForFunction(dpr=>Math.abs(devicePixelRatio-dpr)<.01,baselineDpr*zoom);
      const appearance=await accountTheme(page,theme);
      if((await page.evaluate(()=>document.documentElement.dataset.pqmWinter))!=='off')await winterPreference(page,false);
      const observed=await page.evaluate(()=>({outerWidth,outerHeight,innerWidth,innerHeight,dpr:devicePixelRatio,
        overflow:document.documentElement.scrollWidth>innerWidth,styleZoom:getComputedStyle(document.documentElement).zoom,
        winter:document.documentElement.dataset.pqmWinter}));
      assert.deepEqual([observed.outerWidth,observed.outerHeight],[width,height]);
      assert.equal(observed.winter,'off');
      assert.equal(Number(observed.styleZoom),1);
      assert(!observed.overflow,'Horizontal overflow');
      record({phase:'matrix-start',measuredZoom,observed,appearance,themeObserved:await assertTheme(page,theme)});
      const layer=row=>{
        if(row.phase==='started'||row.phase==='finished'){
          assert(target.missing.includes(row.layer),`Layer outside outstanding scope: ${row.layer}`);
        }
        if(row.phase==='finished'){
          assert(!passed.includes(row.layer),`Duplicate layer: ${row.layer}`);
          passed.push(row.layer);
        }
        record(row);
      };
      chat.readThrough=0;
      await core(page,layer,theme);
      await serial;
      assert.equal(chat.readThrough,71017,'Synthetic latest read receipt was not handled');
      record({phase:'chat-read-verified',messageId:chat.readThrough});
      await inventory(page,layer,theme);
      assert.deepEqual([...passed].sort(),target.missing);
      await assertTheme(page,theme);
      await page.screenshot({path:path.join(evidence,`remaining-${suffix(cell)}.png`)});
      record({phase:'matrix-finish',status:'PASS',passed:passed.length});
    }catch(error){
      cellErrors++;
      record({phase:'cell-error',error:String(error?.stack||error)});
      await page.screenshot({path:path.join(evidence,`remaining-failure-${suffix(cell)}.png`),timeout:3000}).catch(()=>{});
      if(target!==targets.at(-1)){
        await page.reload();
        await page.locator('#applicationShell').waitFor();
      }
    }
  }
  return cellErrors;
}

async function probes(context) {
  assert(process.env.PQM_GIT_DIR,'Local probes only');
  const page=await context.newPage();
  const state={readThrough:0};
  const endpoint=path=>new URL(path,'https://127.0.0.1');
  assert.equal(chatResponse('GET',endpoint('/api/chats'),null,state).items[0].id,710);
  assert.equal(chatResponse('GET',endpoint('/api/chats/710/messages?after=71016'),null,state).items[0].id,71017);
  assert.deepEqual(chatResponse('POST',endpoint('/api/chats/710/read'),{message_id:71017},state),{read:true,message_id:71017});
  assert.throws(()=>chatResponse('POST',endpoint('/api/chats/710/read'),{message_id:1},state),/Unknown message/);
  assert.throws(()=>chatResponse('GET',endpoint('/api/chats/711/messages'),null,state),/Unexpected synthetic chat route/);
  emit({phase:'probe',check:'matched read route and rejected unknown chat and receipt',status:'PASS'});
  await page.setContent('<header class="topbar">Test header</header><button id="chat">Chat</button>');
  await page.evaluate(()=>{
    window.clicked=0;
    document.getElementById('chat').onclick=()=>window.clicked++;
    requestAnimationFrame(()=>{
      const button=document.getElementById('chat'), fresh=button.cloneNode(true);
      fresh.onclick=button.onclick;button.replaceWith(fresh);
    });
  });
  await clickStableChat(page,'#chat',emit);
  assert.equal(await page.evaluate(()=>window.clicked),1);
  emit({phase:'probe',check:'ordinary click after replacement',status:'PASS'});
  // Modal top layer blocks an ordinary pointer, with no changes to the product.
  await page.setContent('<button id="chat">Chat</button><dialog class="topbar">Blocking modal</dialog>');
  await page.evaluate(()=>document.querySelector('dialog').showModal());
  await assert.rejects(clickStableChat(page,'#chat',emit), /intercepts pointer events|does not receive/);
  emit({phase:'probe',check:'persistent overlay rejected',status:'PASS'});
  await page.close();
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
  page.on('pageerror',runFailed);
  page.setDefaultTimeout(6500);
  let cellErrors=0;
  try {
    const ws=await context.newCDPSession(page);
    const browser=await context.browser().newBrowserCDPSession();
    const version=await browser.send('Browser.getVersion');
    assert(/Chrome\//.test(version.product),version.product);
    emit({phase:'browser',product:version.product,revision:version.revision,userAgent:version.userAgent});
    if(mode==='probe'){
      await probes(context);
    }else{
      const {windowId}=await ws.send('Browser.getWindowForTarget');
      const {id}=await browser.send('Extensions.loadUnpacked',{path:path.join(__dirname,'native-zoom-extension')});
      const extension=await context.newPage();
      await extension.goto(`chrome-extension://${id}/control.html`);
      const chat={readThrough:0};
      await routeBridge(context,config,chat);
      await page.bringToFront();
      await page.clock.setFixedTime(new Date('2026-12-06T12:00:00Z'));
      await login(page,config);
      cellErrors=await remaining(page,ws,windowId,extension,config,chat);
    }
  }catch(error){
    runFailed(error);
    console.error(error);
    await page.screenshot({path:path.join(evidence,'run-failure.png'),timeout:3000}).catch(()=>{});
  }finally{
    await context.unrouteAll({behavior:'wait'});await serial;await context.close();
    fixture.stdin.end();
  }
  emit({phase:'run-finish',status:cellErrors||runErrors?'FAIL':'PASS',cellErrors,runErrors});
  process.exitCode=cellErrors||runErrors?1:0;
})().catch(error=>{runFailed(error);console.error(error);fixture.stdin.end();process.exitCode=1;});
