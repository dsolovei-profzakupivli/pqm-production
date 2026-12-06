'use strict';
const {chromium}=require('playwright');
const assert=require('node:assert/strict');
const {createHash,randomUUID}=require('node:crypto');
const {spawn}=require('node:child_process');
const {once}=require('node:events');
const {createInterface}=require('node:readline');
const fs=require('node:fs');
const path=require('node:path');
const here=__dirname;
const chrome=process.env.PQM_CHROMIUM_EXECUTABLE;
const delay=ms=>new Promise(resolve=>setTimeout(resolve,ms));
const profileRoot=path.join(here,'chrome-lab');
fs.mkdirSync(profileRoot,{recursive:true});
const report=[];
function record(name,result){
  report.push({name,...result});
  fs.writeFileSync(path.join(here,process.env.PQM_LAB_EVIDENCE||'version-browser-evidence.json'),JSON.stringify(report,null,2));
  console.log(name,JSON.stringify(result));
}
async function fixture(){
  const data=path.join(here,'synthetic-data',randomUUID());
  const child=spawn(process.env.PQM_LAB_PYTHON||'python',['-B','-u',path.join(here,'version-fixture.py'),data],{
    cwd:path.join(here,'trial'),stdio:['pipe','pipe','pipe']
  });
  child.stderr.pipe(fs.createWriteStream(path.join(here,'version-fixture.stderr.log')));
  const done=once(child,'close');
  const line=await createInterface({input:child.stdout})[Symbol.asyncIterator]().next();
  if(line.done)throw Error('Fixture stopped before listening');
  const config=JSON.parse(line.value);
  return {...config,switch(release){
    const marker=path.join(data,'published-release');
    const next=marker+'.next';
    fs.writeFileSync(next,release);
    fs.renameSync(next,marker);
  },async close(){child.stdin.end();await done}};
}
async function launch(profile,date='2026-12-06T11:00:00Z',viewport={width:1536,height:790}){
  fs.mkdirSync(profile,{recursive:true});
  const context=await chromium.launchPersistentContext(profile,{headless:true,executablePath:chrome,
    viewport,args:['--window-position=-24000,-24000','--disable-background-networking',
      '--disable-background-mode','--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE localhost, EXCLUDE 127.0.0.1']});
  const control=context.pages()[0]||await context.newPage();
  const cdp=await context.newCDPSession(control);
  await context.addInitScript(date=>{
    const NativeDate=Date,start=performance.now(),target=NativeDate.parse(date);
    class CalendarDate extends NativeDate{
      constructor(...args){super(...(args.length?args:[CalendarDate.now()]))}
      static now(){return target+Math.floor(performance.now()-start)}
    }
    globalThis.Date=CalendarDate;
    try{localStorage.setItem('pqm.winter.enabled.v1','1')}catch{}
  },date);
  return {context,cdp,async close(){await context.close().catch(()=>{})}};
}

async function events(site){
  const r=await fetch(site.origin+'/.pqm-lab-events');
  return (await r.json()).events;
}
async function observation(page){
  return page.evaluate(()=>({
    revision:document.documentElement.dataset.pqmRevision,
    boot:document.documentElement.dataset.pqmBoot,
    stale:document.documentElement.dataset.pqmStale,
    theme:document.documentElement.dataset.theme,
    standalone:matchMedia('(display-mode: standalone)').matches,
    serviceWorker:Boolean(navigator.serviceWorker?.controller),
    bg:getComputedStyle(document.querySelector('#winter-landscape'),'::before').getPropertyValue('--winter-landscape-image'),
    core:[...document.querySelectorAll('[data-pqm-critical]')].map(e=>e.getAttribute('href')||e.getAttribute('src')),
    visible:[...document.querySelectorAll('#applicationShell main')].filter(e=>e.getClientRects().length).map(e=>e.id)
  }));
}
async function ready(page){
  await page.waitForFunction(()=>document.documentElement.dataset.pqmBoot==='ready'&&
    document.documentElement.dataset.pqmWinter==='on'&&
    document.querySelector('#applicationShell')?.getClientRects().length&&
    document.querySelectorAll('#queueStatisticsKpis strong').length===4,null,{timeout:20000});
  const state=await observation(page);
  assert.deepEqual(state.visible,['workQueueView']);
  assert.equal(state.serviceWorker,false);
  return state;
}
async function theme(page,name){
  await page.evaluate(name=>window.PqmThemeUI.apply(name),name);
  await page.waitForFunction(name=>document.documentElement.dataset.theme===name&&
    getComputedStyle(document.querySelector('#winter-landscape'),'::before').getPropertyValue('--winter-landscape-image')
      .includes(name==='dark'?'night.jpg':'day.jpg'),name);
  const result=await observation(page);
  const url=result.bg.match(/url\("?([^"()]+)/)[1];
  await page.evaluate(url=>{const i=new Image();i.src=url;return i.decode()},url);
  return new URL(url,page.url()).href;
}
async function authenticate(page,site){
  await page.goto(site.origin+'/?view=workQueue');
  if(await page.locator('#loginUsername').isVisible()){
    await page.locator('#loginUsername').fill('fixture-admin');
    await page.locator('#loginPassword').fill(site.password);
    await page.locator('#loginForm button[type=submit]').click();
  }
  return ready(page);
}
async function appWindow(connection,manifestId){
  await connection.cdp.send('PWA.changeAppUserSettings',{manifestId,displayMode:'standalone'});
  const url=new URL('/?view=workQueue&pqm-lab-mode=installed',manifestId).href;
  const launched=await connection.cdp.send('PWA.launch',{manifestId,url});
  const deadline=Date.now()+10000;
  while(Date.now()<deadline){
    for(const page of connection.context.pages()){
      if(page.url()===url&&await page.evaluate(()=>matchMedia('(display-mode: standalone)').matches).catch(()=>false))return page;
      if(launched.targetId){
        const session=await connection.context.newCDPSession(page);
        const found=(await session.send('Target.getTargetInfo')).targetInfo.targetId===launched.targetId;
        await session.detach();
        if(found)return page;
      }
      if(await page.evaluate(()=>matchMedia('(display-mode: standalone)').matches).catch(()=>false))return page;
    }
    await delay(100);
  }
  const {targetInfos}=await connection.cdp.send('Target.getTargets');
  throw Error('Installed Chrome app window did not appear: '+JSON.stringify({
    launched,targets:targetInfos.map(t=>({targetId:t.targetId,type:t.type,url:t.url,attached:t.attached})),
    pages:connection.context.pages().map(p=>p.url())
  }));
}
async function bodyDigest(url){
  const response=await fetch(url);
  return {status:response.status,cache:response.headers.get('cache-control'),
    digest:createHash('sha256').update(Buffer.from(await response.arrayBuffer())).digest('hex')};
}
async function modes(site,kind){
  const app=kind==='installed';
  const profile=path.join(profileRoot,kind+'-'+randomUUID());
  const id=site.origin+'/pqm-version-lab';
  let instance=await launch(profile);
  let installed=false;
  try{
    site.switch('A');
    let page=instance.context.pages()[0]||await instance.context.newPage();
    const first=await authenticate(page,site);
    assert.equal(first.standalone,false);
    if(app){
      await instance.cdp.send('PWA.install',{manifestId:id,installUrlOrBundleUrl:site.origin+'/?view=workQueue'});
      installed=true;
      const os=await instance.cdp.send('PWA.getOsAppState',{manifestId:id});
      record(kind+'/registry',os);
      page=await appWindow(instance,id);
      assert.equal((await ready(page)).standalone,true);
      record(kind+'/installation',{os,standalone:true,registeredWorkers:await page.evaluate(async()=>(
        await navigator.serviceWorker.getRegistrations()).length)});
    }
    if(!app){
      let primaryGets=0;
      const count=request=>{
        const url=new URL(request.url());
        if(url.pathname==='/api/uo-work-queue'&&!url.searchParams.has('summary'))primaryGets++;
      };
      page.on('request',count);
      await page.evaluate(()=>Promise.all(Array.from({length:5},()=>loadWorkQueue())));
      page.off('request',count);
      assert.equal(primaryGets,1);
      await instance.context.setExtraHTTPHeaders({'X-PQM-Lab-Queue-502':'1'});
      await page.evaluate(()=>loadWorkQueue());
      const retry=page.locator('#queueOperationsNotice button');
      await retry.waitFor();
      assert.equal(await page.locator('#queueStatisticsKpis strong').count(),4);
      await instance.context.setExtraHTTPHeaders({});
      await retry.click();
      await page.locator('#queueOperationsNotice').waitFor({state:'hidden'});
      record(kind+'/v328-api',{primaryGets,statsDuring502:4,retryRestored:true});
    }
    const hot=await theme(page,'dark');
    const cool=await theme(page,'light');
    let start=(await events(site)).length;
    await theme(page,'dark');
    await theme(page,'light');
    const cached=(await events(site)).slice(start).filter(([,p])=>/\/winter\/(day|night)\.jpg/.test(p));
    assert.equal(cached.length,0);
    record(kind+'/theme-cache',{networkBackgrounds:cached.length,bothHashed:[cool,hot].every(url=>/\?sha256=[a-f0-9]{64}$/.test(url))});

    await instance.close();
    start=(await events(site)).length;
    instance=await launch(profile);
    if(app)page=await appWindow(instance,id);
    else page=instance.context.pages()[0]||await instance.context.newPage();
    if(!app)await page.goto(site.origin+'/?view=workQueue');
    if(await page.locator('#loginUsername').isVisible())await authenticate(page,site);
    const reopened=await ready(page);
    await theme(page,'dark');
    await theme(page,'light');
    const reopenedEvents=(await events(site)).slice(start);
    const reopenedBg=reopenedEvents.filter(([,p])=>/\/winter\/(day|night)\.jpg/.test(p));
    assert.equal(reopened.revision,first.revision);
    assert.equal(reopened.standalone,app);
    assert.equal(reopenedBg.length,0);
    assert.ok(reopenedEvents.some(([,p])=>p==='/'));
    record(kind+'/browser-restart',{standalone:reopened.standalone,htmlFromOrigin:true,networkBackgrounds:reopenedBg.length});

    start=(await events(site)).length;
    site.switch('B');
    const old=await bodyDigest(hot);
    assert.equal(old.status,404);
    assert.doesNotMatch(old.cache||'',/immutable/);
    await page.evaluate(()=>window.dispatchEvent(new Event('focus')));
    await page.locator('#pqmVersionNotice').waitFor({timeout:4500}).catch(async()=>{
      await page.evaluate(()=>window.dispatchEvent(new Event('focus')));
      await page.locator('#pqmVersionNotice').waitFor({timeout:5000});
    });
    await delay(1600);
    const observed=await observation(page);
    assert.equal(observed.revision,first.revision);
    assert.deepEqual(observed.core,first.core);
    const automatic=(await events(site)).slice(start).filter(([,p])=>p==='/').length;
    assert.equal(automatic,0);
    await page.locator('#pqmVersionNotice button').click();
    const fresh=await ready(page);
    assert.notEqual(fresh.revision,first.revision);
    assert.equal(fresh.stale,undefined);
    for(const name of ['/styles.css','/app.js']){
      const find=state=>state.core.find(url=>url.startsWith(name+'?'));
      const current=find(fresh);
      assert.notEqual(current,find(first));
      const absolute=new URL(current,site.origin);
      const resource=await bodyDigest(absolute);
      assert.equal(resource.status,200);
      assert.equal(absolute.searchParams.get('sha256'),resource.digest);
    }
    const freshDark=await theme(page,'dark');
    assert.notEqual(freshDark,hot);
    const freshAsset=await bodyDigest(freshDark);
    assert.equal(freshAsset.status,200);
    assert.equal(new URL(freshDark).searchParams.get('sha256'),freshAsset.digest);
    const requests=(await events(site)).slice(start);
    assert.equal(requests.filter(([,p])=>p==='/').length,1);
    const lastDocument=requests.findIndex(([,p])=>p==='/');
    const after=requests.slice(lastDocument);
    const oldHash=new URL(hot).search;
    assert.ok(after.every(([,p,q])=>p!=='/assets/winter/night.jpg'||'?'+q!==oldHash));
    record(kind+'/pinned-old-tab-and-recovery',{oldStatus:old.status,freshStatus:freshAsset.status,
      before:first.revision,after:fresh.revision,automaticReloads:automatic,manualReloads:1,
      oldAssetWasServed:false,standalone:fresh.standalone});

    {
      const stale=app?page:await instance.context.newPage();
      await instance.context.setExtraHTTPHeaders({'X-PQM-Lab-Stale-Document':'1'});
      const disrupted=await instance.context.newCDPSession(stale);
      await disrupted.send('Network.enable');
      await disrupted.send('Network.setCacheDisabled',{cacheDisabled:true});
      const statuses=[];
      disrupted.on('Network.responseReceived',e=>{
        if(e.response.status===404)statuses.push(new URL(e.response.url).pathname);
      });
      await stale.goto(site.origin+'/?view=workQueue');
      await stale.locator('#pqmBootNotice').waitFor();
      await stale.waitForFunction(()=>document.documentElement.dataset.pqmBoot==='failed');
      assert.equal(await stale.locator('#applicationsNav').isVisible(),false);
      await instance.context.setExtraHTTPHeaders({});
      await stale.locator('#pqmBootNotice button').click();
      assert.equal((await ready(stale)).standalone,app);
      assert.ok(statuses.includes('/styles.css')&&statuses.includes('/app.js'));
      record(kind+'/stale-critical-document',{status404:statuses,blockedUi:true,manualRecovery:true});
    }
  }finally{
    if(installed)await instance.cdp.send('PWA.uninstall',{manifestId:id}).catch(error=>record(kind+'/cleanup',{error:error.message}));
    await instance.close();
  }
}

module.exports={fixture,launch,events,theme,authenticate};
if(require.main===module)(async()=>{
  const site=await fixture();
  try{
    for(const kind of (process.env.PQM_LAB_MODE?[process.env.PQM_LAB_MODE]:['browser','installed'])){
      try{await modes(site,kind)}catch(error){record(kind+'/failure',{error:error.stack});process.exitCode=1;}
    }
  }finally{await site.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
