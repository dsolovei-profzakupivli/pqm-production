'use strict';
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const os=require('node:os');
const {spawn}=require('node:child_process');
const {once}=require('node:events');
const {createInterface}=require('node:readline');
const {chromium}=require('playwright');

const phase=process.argv[2];
const source=path.resolve(process.argv[3]);
const evidence=path.join(__dirname,'evidence');
const selectors={
  operations:'#queueOperationsNotice',stats:'#queueStatisticsNotice',progress:'#queueProgressNotice',
  totals:'#queueProtocolTotal,#queueQualificationTotal',statsValues:'#queueStatisticsKpis strong',
};
const summaries={operations:'operations',stats:'application-statistics',progress:'review-progress'};
const kind=url=>url.pathname==='/api/uo-work-queue'?(url.searchParams.get('summary')||'operations'):'';
const urlOf=value=>new URL(value.url());
const counted=(requests,...types)=>Object.fromEntries(types.map(type=>[type,requests.filter(url=>kind(url)===summaries[type]).length]));
const print=(number,result)=>console.log('CHECK '+JSON.stringify({number,...result}));
const deferred=()=>{let resolve;const promise=new Promise(done=>{resolve=done;});return {promise,resolve};};

async function boxes(page){
  return page.evaluate(()=>{
    const box=node=>{if(!node)return null;const {x,y,width,height}=node.getBoundingClientRect();return [x,y,width,height];};
    const nodes=['.topbar','.queue-protocol-summary','.queue-current-summary','#queueStatisticsCard',
      '.queue-statistics-trend','.queue-statistics-officers-heading','#queueStatisticsGroup','.queue-statistics-table','#winter-snowman'];
    return {viewport:[innerWidth,innerHeight,devicePixelRatio,visualViewport.scale,scrollY],boxes:nodes.map(sel=>box(document.querySelector(sel))),
      kpis:[...document.querySelectorAll('#queueStatisticsKpis button')].map(node=>{
        const style=getComputedStyle(node);
        return {box:box(node),fill:style.backgroundColor,value:getComputedStyle(node.querySelector('strong')).fontSize};
      }),
      notices:[...document.querySelectorAll('.queue-request-notice')].map(node=>node.hidden)};
  });
}

function helpers(page){
  const requests=[];
  page.on('request',request=>{const url=urlOf(request);if(kind(url))requests.push(url);});
  const checkCounts=(expected)=>assert.deepEqual(counted(requests,...Object.keys(expected)),expected,requests.map(u=>u.search).join('\n'));
  const reset=()=>{requests.length=0;};
  const response=(component,check=()=>true)=>page.waitForResponse(r=>kind(urlOf(r))===summaries[component]&&check(r,urlOf(r)));
  const visible=component=>page.locator(selectors[component]).waitFor();
  const hidden=component=>page.locator(selectors[component]).waitFor({state:'hidden'});
  const noticeText=component=>page.locator(selectors[component]+' [role=status]').textContent();
  const noticeScope=component=>page.locator(selectors[component]+' .queue-request-scope').textContent();
  const retry=component=>page.locator(selectors[component]+' button');
  const numbers=()=>page.locator(selectors.totals).allTextContents();
  const kpis=()=>page.locator(selectors.statsValues).allTextContents();
  const statsReady=()=>page.waitForFunction(()=>document.querySelectorAll('#queueStatisticsKpis strong').length===4
    && document.querySelector('#queueStatisticsWorkspace').getAttribute('aria-busy')==='false');
  const progressReady=()=>page.locator('[data-protocol-officer][data-progress-ready=true]').first().waitFor();
  const ready=async()=>{await statsReady();await progressReady();await Promise.all(Object.keys(selectors).slice(0,3).map(hidden));};
  const operationsPeriod=async(from,to=from)=>{
    await page.locator('#queueProtocolFrom').fill(from);
    await page.locator('#queueProtocolTo').fill(to);
    await page.locator('#queueProtocolApply').click();
  };
  const statsPeriod=async(from,to=from)=>{
    await page.locator('#queueStatisticsFrom').fill(from);
    await page.locator('#queueStatisticsTo').fill(to);
    await page.locator('#queueStatisticsSearch').click();
  };
  const assertNotice=async(component,pattern)=>{
    await visible(component);
    await retry(component).waitFor();
    assert.match(await noticeText(component),pattern);
  };
  const batchRetry=component=>retry(component).evaluate(button=>{for(let i=0;i<6;i++)button.click();});
  return {requests,checkCounts,reset,response,visible,hidden,noticeText,noticeScope,retry,numbers,kpis,statsReady,progressReady,
    ready,operationsPeriod,statsPeriod,assertNotice,batchRetry};
}

async function diagnostic(page,setMode){
  const q=helpers(page);
  await page.locator('#workQueueNav').click();
  await q.ready();
  q.reset();
  await page.reload();
  await q.ready();
  q.checkCounts({operations:1,stats:1,progress:1});
  const initialNumbers=await q.numbers();
  const initialKpis=await q.kpis();
  assert.deepEqual(initialNumbers,['21','7']);
  print(1,{operations:initialNumbers,statistics:initialKpis});

  // Keep the operational request outstanding while statistics completes on TCP.
  setMode('503:operations');
  const gate=deferred();
  const caught=deferred();
  const opsUrl=url=>kind(url)==='operations';
  const delay=async route=>{
    caught.resolve();
    await gate.promise;
    await route.continue();
  };
  await page.route(opsUrl,delay);
  q.reset();
  const ops503=q.response('operations',r=>r.status()===503);
  await page.reload({waitUntil:'domcontentloaded'});
  try{
    await caught.promise;
    await q.statsReady();
    assert.deepEqual(await q.kpis(),initialKpis);
    assert.deepEqual(await q.numbers(),['—','—']);
    await q.visible('operations');
    assert.match(await q.noticeText('operations'),/Завантаження/);
    assert.equal(await page.locator('.work-queue-details').getAttribute('open'),null);
  }finally{gate.resolve();}
  const onWire=await ops503;
  assert.ok((await onWire.serverAddr()).port);
  await q.assertNotice('operations',/тимчасово недоступні/);
  q.checkCounts({operations:1,stats:1,progress:0});
  await page.unroute(opsUrl,delay);

  setMode('normal');
  q.reset();
  const operationRecovery=q.response('operations',r=>r.ok());
  await q.batchRetry('operations');
  await operationRecovery;
  await q.progressReady();
  await q.hidden('operations');
  q.checkCounts({operations:1,stats:0,progress:1});
  assert.deepEqual(await q.numbers(),initialNumbers);
  print(6,{component:'operations',requests:counted(q.requests,'operations','stats','progress')});
  print(10,{component:'operations',clicks:6,issued:1});

  const offline=route=>route.abort('internetdisconnected');
  await page.route(opsUrl,offline);
  const disconnected=page.waitForEvent('requestfailed',{predicate:r=>kind(urlOf(r))==='operations'});
  q.reset();
  await page.reload();
  assert.equal((await disconnected).failure().errorText,'net::ERR_INTERNET_DISCONNECTED');
  await q.assertNotice('operations',/тимчасово недоступні/);
  await q.statsReady();
  assert.deepEqual(await q.numbers(),['—','—']);
  q.checkCounts({operations:1,stats:1,progress:0});
  await page.unroute(opsUrl,offline);
  print(2,{injectedTcp503:true,networkError:true,statisticsIndependent:true,statisticsBeforeOperations:true});

  setMode('503:application-statistics');
  await page.reload();
  await q.progressReady();
  await q.assertNotice('stats',/тимчасово недоступна/);
  assert.deepEqual(await q.kpis(),[]);
  assert.deepEqual(await q.numbers(),initialNumbers);
  print(3,{operations:await q.numbers()});
  setMode('normal');
  q.reset();
  const statsRecovery=q.response('stats',r=>r.ok());
  await q.batchRetry('stats');
  await statsRecovery;
  await q.statsReady();
  await q.hidden('stats');
  q.checkCounts({operations:0,stats:1,progress:0});
  print(6,{component:'stats',requests:counted(q.requests,'operations','stats','progress')});
  print(10,{component:'stats',clicks:6,issued:1});

  setMode('503:review-progress');
  await page.reload();
  await q.statsReady();
  await q.assertNotice('progress',/тимчасово недоступний/);
  assert.deepEqual(await q.numbers(),initialNumbers);
  assert.deepEqual(new Set(await page.locator('[data-protocol-pending]').allTextContents()),new Set(['—']));
  assert.equal((await page.locator('[data-protocol-main]').all()).length,14);
  assert.equal(await page.locator('[data-protocol-main]').first().getAttribute('aria-disabled'),null);
  print(4,{operations:await q.numbers(),progress:'—'});
  setMode('normal');
  q.reset();
  const progressRecovery=q.response('progress',r=>r.ok());
  await q.batchRetry('progress');
  await progressRecovery;
  await q.progressReady();
  await q.hidden('progress');
  q.checkCounts({operations:0,stats:0,progress:1});
  print(6,{component:'progress',requests:counted(q.requests,'operations','stats','progress')});
  print(10,{component:'progress',clicks:6,issued:1});

  const pendingNumbers=await page.locator('[data-protocol-pending]').allTextContents();
  setMode('503:review-progress');
  await q.operationsPeriod('2026-12-04');
  await q.assertNotice('progress',/тимчасово недоступний/);
  assert.deepEqual(await page.locator('[data-protocol-pending]').allTextContents(),pendingNumbers);
  assert.match(await q.noticeScope('progress'),/Попередні дані.*04\.12\.2026/);
  assert.equal(await page.locator('[data-protocol-pending]').first().getAttribute('aria-disabled'),'true');
  assert.equal(await page.locator('[data-protocol-main]').first().getAttribute('aria-disabled'),null);
  print(7,{component:'progress',retained:pendingNumbers});

  setMode('503:operations,application-statistics');
  q.reset();
  await page.reload();
  await q.assertNotice('operations',/тимчасово недоступні/);
  await q.assertNotice('stats',/тимчасово недоступна/);
  assert.deepEqual(await q.kpis(),[]);
  assert.deepEqual(await q.numbers(),['—','—']);
  q.checkCounts({operations:1,stats:1,progress:0});
  print(5,{requests:counted(q.requests,'operations','stats','progress')});

  setMode('503:operations');
  q.reset();
  await q.batchRetry('stats');
  await q.statsReady();
  await q.hidden('stats');
  assert.deepEqual(await q.numbers(),['—','—']);
  await q.assertNotice('operations',/тимчасово недоступні/);
  q.checkCounts({operations:0,stats:1,progress:0});
  setMode('normal');
  await q.batchRetry('operations');
  await q.ready();

  // Retain confirmed data and its filters when new requested filters fail.
  const initialStatisticsFrom=await page.locator('#queueStatisticsFrom').inputValue();
  const initialStatisticsTo=await page.locator('#queueStatisticsTo').inputValue();
  const beforeRows=await page.locator('#workQueueBody').textContent();
  setMode('503:operations,application-statistics');
  await q.operationsPeriod('2026-11-02');
  await q.assertNotice('operations',/тимчасово недоступні/);
  assert.equal(await page.locator('#workQueueBody').textContent(),beforeRows);
  assert.deepEqual(await q.numbers(),initialNumbers);
  assert.match(await q.noticeScope('operations'),/Попередні дані.*04\.12\.2026/);
  assert.doesNotMatch(await q.noticeScope('operations'),/02\.11\.2026/);
  await page.locator('[data-protocol-main]').first().evaluate(button=>button.click());
  assert.match(page.url(),/view=workQueue/);

  await page.locator('[data-decision-kpi=active]').click();
  await q.assertNotice('stats',/тимчасово недоступна/);
  assert.deepEqual(await q.kpis(),initialKpis);
  assert.match(await q.noticeScope('stats'),/Попередні дані.*Без фільтрів/);
  const staleStatistic=page.locator('#queueStatisticsRows [data-statistics-action][aria-disabled=true]').first();
  await staleStatistic.waitFor();
  await staleStatistic.evaluate(button=>button.click());
  assert.match(page.url(),/view=workQueue/);
  print(7,{operations:await q.numbers(),statistics:await q.kpis(),staleDrilldownBlocked:true});

  setMode('normal');
  const opsRetry=q.response('operations',(r,u)=>r.ok()&&u.searchParams.get('protocol_from')==='2026-11-02');
  await q.retry('operations').click();
  await opsRetry;
  await q.hidden('operations');
  const statsRetry=q.response('stats',(r,u)=>r.ok()&&u.searchParams.get('decision_status')==='active');
  await q.retry('stats').click();
  await statsRetry;
  await q.statsReady();

  // Actual zero values, followed by late successful and failed responses.
  const restoredOps=q.response('operations',(r,u)=>r.ok()&&u.searchParams.get('protocol_from')==='2026-12-04');
  await q.operationsPeriod('2026-12-04');
  await restoredOps;
  await q.progressReady();
  const statsRestored=q.response('stats',(r,u)=>r.ok()&&!u.searchParams.has('decision_status'));
  await page.locator('#queueStatisticsKpis [data-decision-kpi=""]').click();
  await statsRestored;
  await q.statsReady();
  await q.statsPeriod('2020-01-01');
  await q.statsReady();
  assert.deepEqual(await q.kpis(),['0','0','0','0']);
  const opsZero=q.response('operations',(r,u)=>r.ok()&&u.searchParams.get('protocol_from')==='2020-01-01');
  await q.operationsPeriod('2020-01-01');
  await opsZero;
  await q.hidden('operations');
  assert.equal((await q.numbers())[0],'0');
  print(11,{actualOperationalZero:(await q.numbers())[0],actualStatisticsZeros:await q.kpis()});

  for(const [component,oldDate,newDate,oldStatus] of [
    ['operations','2026-12-01','2026-12-04',200],['operations','2026-12-02','2026-12-04',503],
    ['stats','2020-01-02',initialStatisticsFrom,200],['stats','2020-01-03',initialStatisticsFrom,503],
  ]){
    const hold=deferred(),started=deferred();
    const dateParam=component==='operations'?'protocol_from':'date_from';
    const filter=url=>kind(url)===summaries[component]&&url.searchParams.get(dateParam)===oldDate&&!url.searchParams.has('decision_status');
    const release=async route=>{
      started.resolve();
      await hold.promise;
      if(oldStatus===503)await route.fulfill({status:503,json:{error:'late diagnostic 503'}});
      else await route.continue();
    };
    await page.route(filter,release);
    q.reset();
    const setter=component==='operations'?q.operationsPeriod:q.statsPeriod;
    let changedStatus=false;
    try{
      await setter(oldDate);
      await started.promise;
      await q.visible(component);
      let fresh;
      if(component==='stats'){
        const statusFilteredAndNewDate=q.response('stats',(r,u)=>r.ok()&&u.searchParams.get(dateParam)===newDate&&u.searchParams.get('decision_status')==='active');
        await page.locator('[data-decision-kpi=active]').click();
        changedStatus=true;
        fresh=statusFilteredAndNewDate;
      }else fresh=q.response(component,(r,u)=>r.ok()&&u.searchParams.get(dateParam)===newDate);
      await setter(newDate,component==='stats'?initialStatisticsTo:newDate);
      await fresh;
      await q.hidden(component);
      const displayed=component==='operations'?await q.numbers():await q.kpis();
      assert.deepEqual(displayed,component==='operations'?initialNumbers:initialKpis);
      assert.match(page.url(),/view=workQueue/);
      const late=q.response(component,(r,u)=>filter(u)&&r.status()===oldStatus);
      hold.resolve();
      await (await late).finished();
      await page.evaluate(()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve))));
      await q.hidden(component);
      assert.deepEqual(component==='operations'?await q.numbers():await q.kpis(),displayed);
      print(9,{component,lateStatus:oldStatus,newerPeriod:newDate,retained:displayed});
      if(changedStatus){
        const cleared=q.response('stats',(r,u)=>r.ok()&&!u.searchParams.has('decision_status'));
        await page.locator('#queueStatisticsKpis [data-decision-kpi=""]').click();
        await cleared;
        await q.statsReady();
      }
    }finally{hold.resolve();await page.unroute(filter,release);}
  }
  for(const [oldDate,status] of [['2026-12-01',200],['2026-12-02',503]]){
    const blocked=deferred(),unblock=deferred();
    const isOldProgress=url=>kind(url)===summaries.progress&&url.searchParams.get('date_from')===oldDate;
    const delayProgress=async route=>{
      blocked.resolve();
      await unblock.promise;
      if(status===503)await route.fulfill({status,json:{error:'late diagnostic progress 503'}});
      else await route.continue();
    };
    await page.route(isOldProgress,delayProgress);
    try{
      await q.operationsPeriod(oldDate);
      await blocked.promise;
      const fresh=q.response('progress',(r,u)=>r.ok()&&u.searchParams.get('date_from')==='2026-12-04');
      await q.operationsPeriod('2026-12-04');
      await fresh;
      await q.hidden('progress');
      const late=q.response('progress',(r,u)=>isOldProgress(u)&&r.status()===status);
      unblock.resolve();
      await (await late).finished();
      await page.evaluate(()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve))));
      await q.hidden('progress');
      assert.deepEqual(await page.locator('[data-protocol-pending]').allTextContents(),pendingNumbers);
      print(9,{component:'progress',lateStatus:status,retained:pendingNumbers});
    }finally{unblock.resolve();await page.unroute(isOldProgress,delayProgress);}
  }
  print(8,{changedPeriodDuringLoad:true,changedStatusDuringLoad:true});
}

async function geometry(page){
  const q=helpers(page);
  await page.locator('#workQueueNav').click();
  await q.statsReady();
  await q.progressReady();
  const rows=[];
  for(const winter of ['on','off']){
    if(winter==='off'){
      await page.locator('#accountSettingsBtn').click();
      await page.locator('#pqmWinterEnabled').uncheck();
      await page.locator('#accountSettingsClose').click();
      await page.locator('#accountSettingsDialog').waitFor({state:'hidden'});
    }
    await page.waitForFunction(value=>document.documentElement.dataset.pqmWinter===value,winter);
    for(const theme of ['light','dark']){
      await page.evaluate(theme=>PqmThemeUI.apply(theme),theme);
      await page.evaluate(async()=>{await document.fonts.ready;window.scrollTo(0,0);await new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)));});
      const geometry=await boxes(page);
      assert.deepEqual(geometry.viewport,[1536,790,1.25,1,0]);
      assert(geometry.boxes[2][1]+geometry.boxes[2][3]<=790);
      if(phase==='geometry'){
        const base=readJson('geometry-base.json').find(item=>item.theme===theme && item.winter===winter);
        assert.deepEqual(geometry.boxes,base.boxes);
        assert.deepEqual(geometry.kpis,base.kpis);
        assert(geometry.notices.every(Boolean));
        await page.screenshot({path:path.join(evidence,'PQM-V32.8-queue-'+winter+'-'+theme+'.png'),animations:'disabled'});
      }
      rows.push({winter,theme,...geometry});
    }
  }
  fs.writeFileSync(path.join(evidence,phase+'.json'),JSON.stringify(rows,null,2)+'\n');
  console.log('GEOMETRY '+JSON.stringify({phase,cases:rows.length}));
}

function readJson(name){
  return JSON.parse(fs.readFileSync(path.join(evidence,name),'utf8'));
}

(async()=>{
  const data=fs.mkdtempSync(path.join(os.tmpdir(),'pqm-v328-resilience-'));
  const setMode=mode=>fs.writeFileSync(path.join(data,'fault'),mode);
  setMode('normal');
  const worker=spawn(process.env.PQM_PYTHON,['-B','-u',path.join(__dirname,'fault_fixture.py'),data],{
    cwd:source,stdio:['pipe','pipe','inherit'],
  });
  const closed=once(worker,'close');
  const lines=createInterface({input:worker.stdout})[Symbol.asyncIterator]();
  let browser;
  try{
    const ready=await lines.next();
    assert(!ready.done);
    const config=JSON.parse(ready.value);
    assert.match(config.origin,/^http:\/\/127\.0\.0\.1:\d+$/);
    browser=await chromium.launch({executablePath:process.env.PQM_CHROMIUM_EXECUTABLE});
    const context=await browser.newContext({viewport:{width:1536,height:790},deviceScaleFactor:1.25,timezoneId:'Europe/Kyiv'});
    await context.route('**/*',route=>urlOf(route.request()).origin===config.origin?route.continue():route.abort());
    const page=await context.newPage();
    page.setDefaultTimeout(18000);
    await page.clock.setFixedTime(new Date('2026-12-05T20:00:00Z'));
    await page.goto(config.origin);
    await page.locator('#loginUsername').fill('fixture-admin');
    await page.locator('#loginPassword').fill(config.password);
    await page.locator('#loginForm button[type=submit]').click();
    await page.locator('#applicationShell').waitFor();
    if(phase==='faults')await diagnostic(page,setMode);
    else await geometry(page);
    console.log('QUEUE_RESILIENCE=PASS '+phase);
  }finally{
    if(browser)await browser.close();
    worker.stdin.end();
    const [code]=await closed;
    assert.equal(code,0);
    fs.rmSync(data,{recursive:true,force:true});
  }
})().catch(error=>{console.error(error);process.exitCode=1;});
