'use strict';
const assert=require('node:assert/strict'),fs=require('node:fs'),os=require('node:os'),path=require('node:path');
const {chromium}=require('playwright');
const root=process.cwd();
const reloadTime = '2026-12-05T23:00:00Z';
const timeZone = 'Europe/Kyiv';
process.env.PQM_FIXTURE_KYIV_DATE = new Intl.DateTimeFormat('sv-SE', {
  timeZone, year: 'numeric', month: '2-digit', day: '2-digit',
}).format(new Date(reloadTime));
const {withFixture}=require(path.join(root,'validation/production_supplier_classification_edr_browser.cjs'));
const isStats=r=>new URL(r.url()).searchParams.get('summary')==='application-statistics';
const status=async page=>{
  return page.evaluate(async()=>{
    const res=await fetch('/api/runtime-features',{cache:'no-store'}),data=await res.json();
    return {status:res.status,keys:Object.keys(data),scheduler:data.scheduler_jobs};
  });
};
async function check(page,theme,kind,command){
  const received=[];
  const observe=response=>received.push([new URL(response.url()).pathname,response.status()]);
  page.on('response',observe);
  try{
    const [response]=await Promise.all([page.waitForResponse(isStats),command()]);
    assert.equal(response.status(),200);
    assert.ok((await response.serverAddr()).port,'Expected an actual TCP peer');
    await page.waitForFunction(()=>{
      const ws=document.getElementById('queueStatisticsWorkspace'), panel=document.getElementById('workQueueView');
      const dates=['queueProtocolFrom','queueProtocolTo'].map(id=>document.getElementById(id).value);
      const total=Number(document.querySelector('#queueStatisticsKpis strong')?.textContent.replace(/\s/g,''));
      return !panel.hidden&&!ws.hidden&&ws.getAttribute('aria-busy')==='false'&&total>0&&dates.every(Boolean);
    });
    await page.waitForFunction(()=>document.documentElement.dataset.pqmWinter==='on'&&!document.getElementById('winter-snowman').disabled);
    const rendered=await page.evaluate(()=>{
      const nav=document.querySelector('#workQueueNav'),snow=document.querySelector('#winter-snowman img');
      return {theme:document.documentElement.dataset.theme,season:document.documentElement.dataset.pqmWinter,
        total:document.querySelector('#queueStatisticsKpis strong').textContent,
        dates:['queueProtocolFrom','queueProtocolTo'].map(id=>document.getElementById(id).value),
        css:[...document.styleSheets].map(s=>s.href).filter(Boolean).map(s=>new URL(s).pathname),
        navVisible:nav.getBoundingClientRect().width>0,snowImage:snow.complete&&snow.naturalWidth>0};
    });
    assert.equal(rendered.theme,theme);
    assert(rendered.css.includes('/theme.css')&&rendered.css.includes('/uo_work_page.css')&&rendered.css.includes('/pqm_winter.css'));
    assert(rendered.navVisible&&rendered.snowImage);
    assert(!received.some(([url,code])=>code>=400&&/\.(?:css|js|png|jpg|webp|svg)$/.test(url)));
    const feature=await status(page);
    assert.equal(feature.status,200);
    assert(Array.isArray(feature.scheduler)&&feature.scheduler.length>0,'Expected nonempty scheduler_jobs');
    console.log('RELOAD_PASS '+JSON.stringify({theme,kind,total:rendered.total,dates:rendered.dates,featureStatus:feature.status,
      schedulerPresent:true,schedulerJobCount:feature.scheduler.length,featureKeys:feature.keys}));
  }finally{page.off('response',observe);}
}
(async()=>{
  const temp=fs.mkdtempSync(path.join(os.tmpdir(),'pqm-30544-reload-'));
  const browser=await chromium.launch({executablePath:process.env.PQM_CHROMIUM_EXECUTABLE,
    args:['--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1']});
  try {
    await withFixture(browser,root,temp,'start-work-queue',async page=>{
      await page.context().unrouteAll({behavior:'wait'});
      const cdp=await page.context().newCDPSession(page);
      for(const theme of ['light','dark']){
        if(theme==='dark'){
          await page.locator('#accountSettingsBtn').click();
          await page.locator('#accountColorScheme').selectOption(theme);
          await page.locator('#accountSettingsSave').click();
          await page.locator('#accountSettingsDialog').waitFor({state:'hidden'});
          await page.waitForFunction(()=>document.documentElement.dataset.theme==='dark');
        }
        if(theme==='light')await check(page,theme,'initial',()=>page.locator('#workQueueNav').click());
        await check(page,theme,'reload',()=>page.reload());
        await check(page,theme,'hard-reload',()=>cdp.send('Page.reload',{ignoreCache:true}));
      }
    },{startModule:true,now:reloadTime,context:{viewport:{width:1536,height:790},deviceScaleFactor:1.25,timezoneId:timeZone}});
  }finally{await browser.close();fs.rmSync(temp,{recursive:true,force:true});}
})().catch(e=>{console.error(e);process.exitCode=1;});
