'use strict';
const assert = require('node:assert/strict');
const {spawn} = require('node:child_process');
const {once} = require('node:events');
const fs = require('node:fs');
const path = require('node:path');
const {createInterface} = require('node:readline');
const {randomUUID} = require('node:crypto');
const {chromium} = require('playwright');

const evidence = path.join(__dirname,'evidence');
fs.mkdirSync(evidence,{recursive:true});
const date = '2026-12-04';
const contextSettings = {viewport:{width:1536,height:790},deviceScaleFactor:1.25,timezoneId:'Europe/Kyiv'};
const get = (page, route, predicate) => page.waitForResponse(response => {
  const url=new URL(response.url());
  return url.pathname===route && response.request().method()==='GET' && predicate(url.searchParams);
});
const officerFilter = (key, pending) => q =>
  (q.get('protocol_card_officer_key')||'')===key && !q.get('officer') &&
  q.get('date_from')===date && q.get('date_to')===date &&
  (q.get('protocol_decision')||'')===(pending?'__empty__':'');
const results = [];

async function changed(page, key, pending, perform) {
  const [response] = await Promise.all([get(page,'/api/applications',officerFilter(key,pending)),perform()]);
  assert.equal(response.status(),200);
  const rows = await response.json();
  const result={key,pending,ids:rows.items.map(row=>row.id).sort(),total:rows.total};
  results.push(result);
  return result;
}

async function queue(page) {
  await page.locator('#workQueueNav').click();
  await page.locator('#workQueueView').waitFor();
  const from=page.locator('#queueProtocolFrom'),to=page.locator('#queueProtocolTo');
  await from.fill(date);
  await to.fill(date);
  await Promise.all([
    get(page,'/api/uo-work-queue',q=>q.get('summary')==='review-progress'&&q.get('date_from')===date),
    page.locator('#queueProtocolApply').click(),
  ]);
  await page.waitForFunction(() =>
    document.querySelectorAll('#queueProtocolOfficerCards [data-progress-ready="true"]').length>=7);
}

async function main() {
  const child=spawn(process.env.PQM_PYTHON,['-B','-u',path.join(__dirname,'browser-fixture.py'),
    path.join(__dirname,'synthetic-browser',randomUUID())],
    {cwd:path.join(__dirname,'candidate'),stdio:['pipe','pipe','pipe']});
  child.stderr.pipe(fs.createWriteStream(path.join(evidence,'fixture.log')));
  const exited=once(child,'close');
  let browser;
  try {
    const line=await createInterface({input:child.stdout})[Symbol.asyncIterator]().next();
    assert(!line.done,'fixture server');
    const site=JSON.parse(line.value);
    browser=await chromium.launch({executablePath:process.env.PQM_CHROMIUM_EXECUTABLE,
      args:['--disable-background-networking','--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE localhost, EXCLUDE 127.0.0.1']});
    const page=await browser.newPage(contextSettings);
    await page.clock.setFixedTime(new Date('2026-12-06T11:00:00Z'));
    await page.goto(site.origin);
    await page.locator('#loginUsername').fill('fixture-admin');
    await page.locator('#loginPassword').fill(site.password);
    await page.locator('#loginForm button[type=submit]').click();
    await page.locator('#applicationShell').waitFor();
    await queue(page);
    const cards=page.locator('#queueProtocolOfficerCards .protocol-officer-card');
    const a=cards.filter({hasText:'ПРИКЛАДОВА'});
    const b=cards.filter({hasText:'ТЕСТУВАЛЬНА'});
    const ka=await a.getAttribute('data-protocol-card-key'),kb=await b.getAttribute('data-protocol-card-key');
    const originalCards=await cards.evaluateAll(nodes=>nodes.map(node=>({
      key:node.dataset.protocolCardKey,total:node.querySelector('.protocol-officer-main strong').textContent,
      remaining:node.querySelector('[data-protocol-pending]').textContent,
      percent:node.querySelector('[data-progress-percent]').textContent,
      label:node.querySelector('.protocol-officer-name').textContent,
    })));
    assert.equal(originalCards.length,7);
    assert.equal(originalCards.find(card=>card.key==='unassigned').label,'Не визначено');
    await page.screenshot({path:path.join(evidence,'PQM-V32.8-Robota-UO.png')});
    const names=['ПРИКЛАДОВА','ТЕСТУВАЛЬНА','ВИПРОБУВАЛЬНА','КОНТРОЛЬНА','ПЕРЕВІРЯЛЬНА','ПРИКЛАДНА','Не визначено'];
    for(const [index,name] of names.entries()){
      if(!index)continue;
      const card=cards.filter({hasText:name});
      const key=await card.getAttribute('data-protocol-card-key');
      const totals=await changed(page,key,false,()=>card.locator('.protocol-officer-main').click());
      assert.deepEqual(totals.ids,['admit','pending','reject'].map(suffix=>'queue-'+index+'-'+suffix));
      await queue(page);
      const onlyPending=await changed(page,key,true,()=>card.locator('[data-protocol-pending]').click());
      assert.deepEqual(onlyPending.ids,['queue-'+index+'-pending']);
      await queue(page);
    }
    const all=await changed(page,ka,false,()=>a.locator('.protocol-officer-main').click());
    assert.deepEqual(all.ids,['queue-0-admit','queue-0-pending','queue-0-reject']);
    await queue(page);
    const pending=await changed(page,ka,true,()=>a.locator('[data-protocol-pending]').click());
    assert.deepEqual(pending.ids,['queue-0-pending']);
    const kpi=key=>page.locator('#officerCards [data-protocol-card-key="'+key+'"]');
    await page.waitForFunction(key=>document.querySelector('#officerCards [data-protocol-card-key="'+key+'"]')?.getAttribute('aria-pressed')==='true',ka);
    assert.equal(await kpi(kb).isVisible(),true);
    await page.screenshot({path:path.join(evidence,'PQM-V32.8-Reiestr.png')});
    const cleared=await changed(page,'',true,()=>kpi(ka).click());
    assert.equal(cleared.total,7);
    assert.equal(await page.locator('#applicationFiltersSummary').textContent(),'Фільтри · 2');
    assert.deepEqual((await changed(page,ka,true,()=>kpi(ka).click())).ids,pending.ids);
    assert.deepEqual((await changed(page,kb,true,()=>kpi(kb).click())).ids,['queue-1-pending']);
    const button=page.locator('#applicationFiltersSummary');
    const panel=page.locator('#applicationFilterPanel');
    const section=panel.locator('[data-application-filter-section="protocol_officer"]');
    await button.click();
    const select=section.locator('#applicationOfficerFilter');
    if(!await select.isVisible())await section.locator('.filter-accordion-toggle').click();
    await select.waitFor();
    await page.screenshot({path:path.join(evidence,'PQM-V32.8-Filtry.png')});
    await select.selectOption(ka);
    assert.equal(await page.evaluate(()=>currentFilterParams().protocol_card_officer_key),kb);
    await changed(page,ka,true,()=>section.locator('[data-application-filter-apply]').click());
    await panel.locator('#applicationFilterClose').click();
    const unchanged=await page.evaluate(()=>currentFilterParams());
    await button.click();
    await panel.locator('#applicationFilterApply').click();
    assert.deepEqual(await page.evaluate(()=>currentFilterParams()),unchanged);
    await page.locator('#pqmBack').click();
    await page.locator('#workQueueView').waitFor();
    await page.goForward();
    await page.locator('#applicationsView').waitFor();
    await page.waitForFunction(expected=>currentFilterParams().protocol_card_officer_key===expected,ka);
    await button.click();
    await changed(page,'',true,()=>section.locator('[data-application-filter-reset]').click());
    if(await panel.isVisible())await panel.locator('#applicationFilterClose').click();

    await queue(page);
    await changed(page,ka,true,()=>a.locator('[data-protocol-pending]').click());
    const manual=page.locator('tr[data-id="queue-0-pending"] td[data-key="protocolOfficer"]');
    const submissionUrl=url=>url.pathname==='/api/applications/queue-0-pending';
    const reject=route=>route.request().method()==='PATCH'?
      route.continue({postData:JSON.stringify({...route.request().postDataJSON(),protocol_officer:'Невідома УО'})}):
      route.fallback();
    await page.route(submissionUrl,reject);
    await manual.click();
    const editor=manual.locator('select');
    const next=await editor.locator('option').evaluateAll(options=>
      options.find(option=>option.textContent.includes('ТЕСТУВАЛЬНА')).value);
    const rejection=page.waitForResponse(r=>submissionUrl(new URL(r.url()))&&r.request().method()==='PATCH');
    await editor.selectOption(next);
    assert.equal((await rejection).status(),400);
    await editor.waitFor({state:'detached'});
    assert.equal(await manual.count(),1);
    await page.unroute(submissionUrl,reject);

    let captured,release;
    const held=new Promise(resolve=>{captured=resolve});
    const gate=new Promise(resolve=>{release=resolve});
    let intercepted=false;
    const registryUrl=url=>url.pathname==='/api/applications'&&officerFilter(ka,true)(url.searchParams);
    const stale=async route=>{
      if(intercepted)return route.fallback();
      intercepted=true;
      const response=await route.fetch();
      const previous=await response.json();
      captured(previous.items.map(row=>row.id));
      await gate;
      await route.fulfill({response});
    };
    await page.route(registryUrl,stale);
    const savedRow=await page.evaluate(()=>rows.find(row=>row.id==='queue-0-pending'));
    await page.evaluate(()=>{void loadRows()});
    assert.deepEqual(await held,['queue-0-pending']);
    const patchResponse=page.waitForResponse(r=>r.url().endsWith('/api/applications/queue-0-pending')&&r.request().method()==='PATCH');
    const moved=await changed(page,ka,true,()=>page.evaluate(async ({savedRow,next})=>{
      await saveField(savedRow,'protocolOfficer',next);
      void loadRows();
    },{savedRow,next}));
    assert.equal((await patchResponse).status(),200);
    assert.deepEqual(moved.ids,[]);
    const late=get(page,'/api/applications',officerFilter(ka,true));
    release();
    await late;
    await page.unroute(registryUrl,stale);
    await page.evaluate(()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve))));
    assert.equal(await manual.count(),0);
    await queue(page);
    assert.deepEqual((await changed(page,kb,true,()=>b.locator('[data-protocol-pending]').click())).ids,
      ['queue-0-pending','queue-1-pending']);
    const patchClear=page.waitForResponse(r=>r.url().endsWith('/api/applications/queue-0-pending')&&r.request().method()==='PATCH');
    await manual.click();
    assert.deepEqual((await changed(page,kb,true,()=>editor.selectOption(''))).ids,['queue-1-pending']);
    assert.equal((await patchClear).status(),200);
    await page.locator('#administrationNav').click();
    await page.locator('[data-admin-tab="frameworks"]').click();
    const adminRow=page.locator('tr[data-directory-id="QUEUE-0"]');
    const owner=adminRow.locator('[data-admin-field="responsible_officer"]');
    await owner.selectOption(next);
    const adminSaved=page.waitForResponse(r=>r.url().endsWith('/api/admin/frameworks/QUEUE-0')&&r.request().method()==='PATCH');
    await adminRow.locator('.admin-framework-save').click();
    assert.equal((await adminSaved).status(),200);
    await queue(page);
    assert.deepEqual((await changed(page,kb,true,()=>b.locator('[data-protocol-pending]').click())).ids,
      ['queue-0-pending','queue-1-pending']);
    const fixed=await changed(page,ka,false,()=>page.locator('#officerCards [data-protocol-card-key="'+ka+'"]').count()
      .then(()=>queue(page)).then(()=>a.locator('.protocol-officer-main').click()));
    assert.deepEqual(fixed.ids,['queue-0-admit','queue-0-reject']);
    await queue(page);
    await page.locator('#queueStatisticsFrom').fill(date);
    await page.locator('#queueStatisticsTo').fill(date);
    const [analytics]=await Promise.all([
      get(page,'/api/uo-work-queue',q=>q.get('summary')==='application-statistics'&&q.get('date_from')===date),
      page.locator('#queueStatisticsFilters').evaluate(form=>form.requestSubmit()),
    ]);
    const analyticsData=await analytics.json();
    assert.equal(analyticsData.totals.total,21);
    assert.equal(analyticsData.items.reduce((sum,row)=>sum+row.reviewed,0),14);
    const group=page.locator('#queueStatisticsGroup');
    await group.selectOption('review_officer');
    const tableTotal=page.locator('.queue-statistics-table tfoot button').first();
    await page.waitForFunction(() => document.querySelector('.queue-statistics-table tfoot button')?.textContent.trim()==='14');
    const reviewTotal=await tableTotal.textContent();
    await group.selectOption('protocol_officer');
    await page.waitForFunction(() => document.querySelector('.queue-statistics-table tfoot button')?.textContent.trim()==='21');
    const protocolTotal=await tableTotal.textContent();
    const analyticsB=page.locator('#queueStatisticsRows tr').filter({has: page.locator('[data-dimension-value="'+kb+'"]')});
    const analyticsIds=await changed(page,kb,false,()=>analyticsB.locator('td button').first().click());
    assert.deepEqual(analyticsIds.ids,['queue-0-pending','queue-1-admit','queue-1-pending','queue-1-reject']);
    fs.writeFileSync(path.join(evidence,'browser-results.json'),JSON.stringify({originalCards,results,reviewTotal,protocolTotal},null,2));
    console.log('Addressed Playwright scenarios PASS');
  } finally {
    if(browser)await browser.close();
    child.stdin.end();
    await exited;
  }
}
main().catch(error=>{console.error(error);process.exitCode=1});
