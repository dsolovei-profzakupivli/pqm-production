'use strict';
const {chromium}=require('playwright');
const assert=require('node:assert/strict');
const {randomUUID}=require('node:crypto');
const {spawn}=require('node:child_process');
const {once}=require('node:events');
const {createInterface}=require('node:readline');
const fs=require('node:fs');
const path=require('node:path');
const here=__dirname;
const evidence={};

async function fixture(label,trace=false){
  const root=path.join(here,label);
  const logFile=path.join(here,'compare-'+label+(trace?'-trace':'')+'-stderr.log');
  const child=spawn(process.env.PQM_PYTHON,['-B','-u',path.join(root,'validation','edr_classification_browser_fixture.py'),
    path.join(here,'synthetic-data',randomUUID()),'start-work-queue'],{cwd:root,stdio:['pipe','pipe','pipe'],
      env:{...process.env,PQM_HTTP_TRACE:trace?'1':'0'}});
  const stderr=fs.createWriteStream(logFile);
  child.stderr.pipe(stderr);
  const done=once(child,'close');
  const line=await createInterface({input:child.stdout})[Symbol.asyncIterator]().next();
  assert(!line.done,'Synthetic origin '+label);
  return {...JSON.parse(line.value),logFile,async close(){child.stdin.end();let [code]=await done;assert.equal(code,0)}};
}
async function contextFor(browser,site){
  const context=await browser.newContext({viewport:{width:1536,height:790},deviceScaleFactor:1.25,timezoneId:'Europe/Kyiv'});
  await context.addInitScript(()=>{
    const initial=Date.parse('2026-12-06T11:00:00Z'), start=performance.now(), RealDate=Date;
    globalThis.Date=class extends RealDate{
      constructor(...args){super(...(args.length?args:[Date.now()]));}
      static now(){return initial+Math.floor(performance.now()-start);}
    };
    localStorage.setItem('pqm.winter.enabled.v1','1');
  });
  const login=await context.request.post(site.origin+'/api/login',{data:{username:'fixture-admin',password:site.password}});
  assert.equal(login.status(),200);
  return context;
}
async function ready(page){
  await page.waitForFunction(()=>document.querySelector('#workQueueView')?.getClientRects().length&&
    Number(document.querySelector('#queueStatisticsKpis strong')?.textContent.replace(/\s/g,''))>0&&
    document.querySelector('#queueProtocolOfficerCards')?.children.length>0);
  await page.waitForFunction(()=>document.documentElement.dataset.pqmWinter==='on'&&
    !document.querySelector('#winter-snowman')?.disabled);
  return page.evaluate(()=>Math.round(performance.now()));
}
async function loadSnapshot(page){
  const readyMs=await ready(page);
  await page.waitForTimeout(1200);
  return page.evaluate(ms=>{
    const entries=performance.getEntriesByType('resource').filter(e=>{
      const u=new URL(e.name);
      return u.origin===location.origin&&/\.(?:css|js|png|jpe?g|webp|svg|gif|ico)$/i.test(u.pathname);
    });
    return {
      readyMs:ms,assets:entries.length,networkAssets:entries.filter(e=>e.transferSize>0).length,
      transferBytes:entries.reduce((n,e)=>n+e.transferSize,0),
      seasonalBytes:entries.filter(e=>/\/(?:winter|pqm-seasonal)\//.test(e.name)).reduce((n,e)=>n+e.transferSize,0),
      hashed:entries.filter(e=>new URL(e.name).searchParams.has('sha256')).length,
      cached:entries.filter(e=>e.transferSize===0 && e.decodedBodySize>0).length,
    };
  },readyMs);
}
async function measure(browser,site){
  const context=await contextFor(browser,site);
  try{
    const page=await context.newPage();
    await page.goto(site.origin+'/?view=workQueue',{waitUntil:'domcontentloaded'});
    const cold=await loadSnapshot(page);
    await page.reload({waitUntil:'domcontentloaded'});
    const reload=await loadSnapshot(page);
    return {cold,reload};
  }finally{await context.close()}
}
async function policies(browser,site,label){
  const clean=await browser.newContext();
  const signed=await contextFor(browser,site);
  try {
    const captures={};
    for(const [key,ctx,url] of [
      ['html',clean,'/'],['indexHtml',clean,'/index.html'],['health',clean,'/api/health'],
      ['anonymousAuth',clean,'/api/auth/me'],['authenticatedAuth',signed,'/api/auth/me'],
      ['account',signed,'/api/account'],['profiles',signed,'/api/application-profiles'],
      ['workQueue',signed,'/api/uo-work-queue'],['plainStyles',clean,'/styles.css'],
    ]){
      const r=await ctx.request.get(site.origin+url);
      const h=r.headers();
      captures[key]={status:r.status(),...Object.fromEntries(['cache-control','pragma','expires','vary'].map(n=>[n,h[n]??null]))};
    }
    if(label==='trial'){
      const r=await clean.request.get(site.origin+'/');
      const source=await r.text();
      const css=source.match(/\/styles\.css\?sha256=[a-f0-9]{64}/)[0];
      const hit=await clean.request.get(site.origin+css);
      assert.equal(hit.status(),200);
      assert.match(hit.headers()['cache-control'],/public, max-age=31536000, immutable/);
      const miss=await clean.request.get(site.origin+'/styles.css?sha256='+'0'.repeat(64));
      assert.equal(miss.status(),404);
      assert.doesNotMatch(miss.headers()['cache-control']??'',/immutable/);
      const revision=await clean.request.get(site.origin+'/.pqm-static-revision');
      assert.match(revision.headers()['cache-control'],/no-store/);
      evidence.staticHeaders={valid:hit.headers()['cache-control'],invalid:miss.headers()['cache-control'],revision:revision.headers()['cache-control']};
    }
    return captures;
  }finally{await clean.close();await signed.close()}
}
async function faults(browser,site){
  const c=await contextFor(browser,site);
  const page=await c.newPage();
  let blocked=null, hits=0;
  await c.route('**/*',async r=>{
    const u=new URL(r.request().url());
    if(u.origin!==site.origin)return r.abort();
    if(blocked?.(u)){
      hits++;
      return r.fulfill({status:503,body:'synthetic interruption'});
    }
    return r.continue();
  });
  try{
    const startup=[];
    for(const target of ['/styles.css','/app.js']){
      hits=0;
      blocked=u=>u.pathname===target;
      await page.goto(site.origin+'/?view=workQueue');
      await page.waitForFunction(()=>document.documentElement.dataset.pqmBoot==='failed');
      assert(await page.locator('#pqmBootNotice').isVisible());
      assert.equal(await page.locator('#applicationShell').isVisible(),false);
      assert(hits>0);
      blocked=null;
      await page.locator('#pqmBootNotice button').click();
      await ready(page);
      startup.push({target,status:503,blocked:true,manualRecovery:true});
    }
    hits=0;
    blocked=u=>u.pathname==='/assets/winter/day.jpg';
    await page.goto(site.origin+'/?view=workQueue');
    await page.evaluate(()=>PqmThemeUI.apply('light'));
    await ready(page);
    await page.waitForFunction(()=>document.querySelector('#winter-landscape')?.getClientRects().length);
    while(!hits)await page.waitForTimeout(50);
    assert(await page.locator('#workQueueView').isVisible());
    assert.equal(await page.locator('#pqmBootNotice').isVisible(),false);
    const decorative={status:503,available:true,hits};
    hits=0;
    blocked=u=>u.pathname==='/api/uo-work-queue'&&u.searchParams.get('summary')==='application-statistics';
    await page.goto(site.origin+'/?view=workQueue');
    await page.locator('#queueStatisticsNotice button').waitFor();
    await page.waitForFunction(()=>document.querySelector('#queueProtocolOfficerCards')?.children.length>0);
    assert.equal(await page.locator('#queueOperationsNotice').isVisible(),false);
    const statsFailure={status:503,leftReady:true,hits};
    blocked=null;
    await page.locator('#queueStatisticsNotice button').click();
    await ready(page);
    statsFailure.recovered=true;
    return {startup,decorative,statsFailure};
  }finally{await c.close()}
}
(async()=>{
  const browser=await chromium.launch({executablePath:process.env.PQM_CHROMIUM_EXECUTABLE,args:[
    '--disable-background-networking','--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE localhost, EXCLUDE 127.0.0.1']});
  const b=await fixture('baseline'),p=await fixture('trial');
  try{
    evidence.policy={baseline:await policies(browser,b,'baseline'),combined:await policies(browser,p,'trial')};
    assert.deepEqual(evidence.policy.baseline,evidence.policy.combined);
    evidence.faults=await faults(browser,p);
    evidence.measurements=[];
    for(let i=0;i<3;i++){
      const pair={};
      for(const k of i%2===0?['baseline','combined']:['combined','baseline']){
        pair[k]=await measure(browser,k==='baseline'?b:p);
      }
      evidence.measurements.push(pair);
      console.log('PAIR',JSON.stringify(pair));
    }
    assert(evidence.measurements.every(x=>x.combined.reload.cached>0&&x.combined.reload.transferBytes<x.baseline.reload.transferBytes));
  }finally{await p.close();await b.close();await browser.close()}
  const diagnostics=await fixture('trial',true);
  const traceId='637e4900-0164-148a';
  try {
    const response=await fetch(diagnostics.origin+'/api/health?probe=PQM-fake-sensitive',{headers:{
      'Rndr-Id':traceId, Cookie:'pqm=fake-test-value', Authorization:'Bearer fake-test-value'}});
    assert.equal(response.status,200);
    await response.arrayBuffer();
  } finally{await diagnostics.close();}
  const log=fs.readFileSync(diagnostics.logFile,'utf8');
  const line=log.split(/\r?\n/).filter(l=>l.startsWith('PQM_HTTP '))
    .map(l=>JSON.parse(l.slice(9))).find(row=>row.rndr_id===traceId);
  assert(line&&line.outcome==='complete_local_write'&&line.route==='health'&&Number(line.status)===200);
  assert(!log.includes('fake-sensitive')&&!log.includes('fake-test-value'));
  evidence.diagnostics=line;
  fs.writeFileSync(path.join(here,'combined-addressed-evidence.json'),JSON.stringify(evidence,null,2));
  console.log('COMBINED_ADDRESSED=PASS');
})().catch(error=>{
  fs.writeFileSync(path.join(here,'combined-addressed-evidence.json'),JSON.stringify(evidence,null,2));
  console.error(error);process.exitCode=1;
});

