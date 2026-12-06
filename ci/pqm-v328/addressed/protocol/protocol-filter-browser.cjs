'use strict';
const assert = require('node:assert/strict');
const {chromium} = require('playwright');
const {spawn} = require('node:child_process');
const fs = require('node:fs');
const {once} = require('node:events');
const path = require('node:path');
const {createInterface} = require('node:readline');
const {randomUUID} = require('node:crypto');
const day = '2026-12-04';
const fixture = path.join(__dirname, 'protocol-transition-fixture.py');
const officers = ['прикладова','тестувальна','випробувальна','контрольна','перевіряльна','прикладна','не визначено'];
const endpoint = (page, pathname, condition) => page.waitForResponse(response => {
  const url = new URL(response.url());
  return url.pathname === pathname && condition(url.searchParams);
});
const queue = (page, summary, params = () => true) =>
  endpoint(page, '/api/uo-work-queue', q => (q.get('summary') || '') === summary && params(q));
async function enterQueue(page) {
  await page.locator('#workQueueNav').click();
  await page.locator('#workQueueView').waitFor();
  await page.waitForFunction(() => [...document.querySelectorAll('#queueProtocolOfficerCards [data-protocol-pending]')]
     .filter(node => !node.disabled && node.getAttribute('aria-disabled') !== 'true').length === 7);
}
async function visit(page, card, key, isPending) {
  const [response] = await Promise.all([
    endpoint(page, '/api/applications', q =>
      q.get('protocol_card_officer_key') === key && (q.get('protocol_decision') || '') === (isPending ? '__empty__' : '')),
    card.locator(isPending ? '[data-protocol-pending]' : '.protocol-officer-main').click()
  ]);
  assert.equal(response.status(), 200);
  await page.locator('#applicationsView').waitFor();
  const q = new URL(response.url()).searchParams;
  const data = await response.json();
  const filters = await page.evaluate(() => {
    const by = id => document.getElementById(id);
    const select = id => {
      const node = by(id);
      return {text:node.selectedOptions[0]?.textContent, value:node.value, active:node.classList.contains('filter-active')};
    };
    return {
      scope:by('applicationOfficerFilter').closest('section').querySelector('.filter-accordion-title').textContent,
      scopeVisible:!by('applicationOfficerFilter').closest('section').hidden,
      followsSave:!!by('queueRegistryScope'),
      officer: select('applicationOfficerFilter'), decision: select('protocolDecisionFilter'),
      dates:[by('dateFromFilter').value, by('dateToFilter').value],
      datesActive:['dateFromFilter','dateToFilter'].every(id=>by(id).classList.contains('filter-active')),
      panelSummary:by('applicationFiltersSummary').textContent.trim()
    };
  });
  return {q:Object.fromEntries([...q].filter(([,v])=>v)), ids:data.items.map(row => row.id).sort(), total:data.total, filters, url:response.url()};
}

async function verifyPanel(page,card,key,pending) {
  const filterButton=page.locator('#applicationFiltersSummary');
  const panel=page.locator('#applicationFilterPanel');
  const officer=panel.locator('[data-application-filter-section="protocol_officer"]');
  await page.locator('#pqmBack').waitFor();
  await page.screenshot({path:path.join(__dirname,'artifacts','PQM-V32.8-Protocol-Registry.png'),scale:'css',animations:'disabled'});
  await filterButton.click();
  await officer.locator('.filter-accordion-toggle').click();
  const active=officer.locator('option[data-inherited-protocol-option]');
  await active.waitFor({state:'attached'});
  const applied=await page.evaluate(()=>currentFilterParams());
  assert.equal(applied.protocol_card_officer_key,key);
  assert.equal(applied.officer,'');
  assert.equal(await filterButton.textContent(),'Фільтри · 3');
  await page.screenshot({path:path.join(__dirname,'artifacts','PQM-V32.8-Protocol-Filters.png'),scale:'css',animations:'disabled'});
  const readState=()=>page.evaluate(()=>currentFilterParams());
  const requestCount={n:0};
  const watch=req=>{if(new URL(req.url()).pathname==='/api/applications')requestCount.n++};
  page.on('request',watch);
  await panel.locator('#applicationFilterClose').click();
  await filterButton.click();
  await panel.locator('#applicationFilterApply').click();
  assert.deepEqual(await readState(),applied);
  assert.equal(requestCount.n,0);
  page.off('request',watch);
  await filterButton.click();
  const dates=panel.locator('[data-application-filter-section="application_date"]');
  await dates.locator('.filter-accordion-toggle').click();
  const dayChange=endpoint(page,'/api/applications',q=>q.get('date_to')==='2026-12-03'&&q.get('protocol_card_officer_key')===key);
  await dates.locator('#dateToFilter').fill('2026-12-03');
  await dates.locator('#dateToFilter').dispatchEvent('change');
  assert.deepEqual((await (await dayChange).json()).items,[]);
  const restoreDay=endpoint(page,'/api/applications',q=>q.get('date_to')===day&&q.get('protocol_card_officer_key')===key);
  await dates.locator('#dateToFilter').fill(day);
  await dates.locator('#dateToFilter').dispatchEvent('change');
  assert.deepEqual((await (await restoreDay).json()).items.map(row=>row.id),pending.ids);
  const selection=await page.evaluate(async()=>{
    const query=new URLSearchParams(currentFilterParams());
    const answers=await Promise.all(['/api/stats','/api/applications/selection'].map(async path=>{
      const response=await fetch(path+'?'+query);
      if(!response.ok)throw new Error(path+' HTTP '+response.status);
      return response.json();
    }));
    return {total:answers[0].applications,pending:answers[0].decision_undefined,selected:answers[1].items.map(row=>row.id)};
  });
  assert.equal(selection.total,1);
  assert.equal(selection.pending,1);
  assert.deepEqual(selection.selected,pending.ids);
  await panel.locator('#applicationFilterClose').click();
  await page.locator('#pqmBack').click();
  await page.locator('#workQueueView').waitFor();
  assert.equal(await page.locator('#queueProtocolFrom').inputValue(),day);
  assert.equal(await page.locator('#queueProtocolTo').inputValue(),day);
  await page.goForward();
  await page.locator('#applicationsView').waitFor();
  await page.waitForFunction(expected=>currentFilterParams().protocol_card_officer_key===expected,key);
  assert.equal(await filterButton.textContent(),'Фільтри · 3');
  await page.goBack();
  await page.locator('#workQueueView').waitFor();
  await page.goForward();
  await page.locator('#applicationsView').waitFor();
  await page.waitForFunction(expected=>currentFilterParams().protocol_card_officer_key===expected,key);

  await filterButton.click();
  await officer.locator('.filter-accordion-toggle').click();
  const native=officer.locator('#applicationOfficerFilter');
  const replacement=await native.locator('option').evaluateAll(options=>options.find(option=>option.dataset.protocolCardChoice&&option.textContent.toLocaleLowerCase('uk').includes('тестувальна')).value);
  await native.selectOption(replacement);
  assert.equal((await readState()).protocol_card_officer_key,key);
  assert.equal((await readState()).officer,'');
  const appliedReplacement=endpoint(page,'/api/applications',q=>!q.get('officer')&&q.get('protocol_card_officer_key')===replacement);
  await officer.locator('[data-application-filter-apply]').click();
  assert.deepEqual((await (await appliedReplacement).json()).items.map(row=>row.id),['queue-1-pending']);
  await panel.locator('#applicationFilterClose').click();

  await enterQueue(page);
  await visit(page,card,key,true);
  await filterButton.click();
  const removed=endpoint(page,'/api/applications',q=>!q.get('protocol_card_officer_key')&&!q.get('officer')&&q.get('protocol_decision')==='__empty__'&&q.get('date_to')===day);
  await officer.locator('[data-application-filter-reset]').click();
  assert.equal((await (await removed).json()).total,7);
  assert.equal(await filterButton.textContent(),'Фільтри · 2');
  await panel.locator('#applicationFilterClose').click();

  await enterQueue(page);
  await visit(page,card,key,true);
  await filterButton.click();
  const cleared=endpoint(page,'/api/applications',q=>!q.get('protocol_card_officer_key')&&!q.get('protocol_decision')&&!q.get('date_to'));
  await panel.locator('#applicationFilterClear').click();
  await cleared;
  assert.equal(await filterButton.textContent(),'Фільтри');
  if(await page.locator('#applicationFilters').evaluate(el=>el.open)) await panel.locator('#applicationFilterClose').click();
  return {applied,selection,replace:true,remove:true,clear:true,backForward:true};
}

async function run(browser, label) {
  const dataDir = path.join(__dirname, 'synthetic-data', randomUUID());
  const child = spawn(process.env.PQM_PYTHON, ['-B','-u',fixture,dataDir],
    {cwd:path.join(__dirname,label),stdio:['pipe','pipe','pipe']});
  child.stderr.pipe(fs.createWriteStream(path.join(__dirname,'protocol-transition-'+label+'-stderr.log')));
  const exit = once(child,'close');
  const context = await browser.newContext({viewport:{width:1536,height:790}, deviceScaleFactor:1.25, timezoneId:'Europe/Kyiv'});
  try {
    const config = await createInterface({input:child.stdout})[Symbol.asyncIterator]().next();
    assert(!config.done, label + ' fixture origin');
    const {origin,password} = JSON.parse(config.value);
    await context.route('**/*', route => new URL(route.request().url()).origin === origin ? route.continue() : route.abort());
    const page = await context.newPage();
    page.setDefaultTimeout(15000);
    await page.clock.setFixedTime(new Date('2026-12-05T23:00:00Z'));
    await page.goto(origin+'/?view=workQueue');
    await page.locator('#loginUsername').fill('fixture-admin');
    await page.locator('#loginPassword').fill(password);
    await page.locator('#loginForm button[type=submit]').click();
    await page.locator('#applicationShell').waitFor();
    if (!await page.locator('#workQueueView').isVisible()) await page.locator('#workQueueNav').click();
    await page.locator('#queueProtocolFrom').fill(day);
    await page.locator('#queueProtocolTo').fill(day);
    await Promise.all([
      queue(page,'',q=>q.get('protocol_from')===day),
      queue(page,'review-progress',q=>q.get('date_from')===day),
      page.locator('#queueProtocolApply').click()
    ]);
    await enterQueue(page);
    const cardSelector = '#queueProtocolOfficerCards [data-protocol-officer]';
    const cohortKeys = await page.locator(cardSelector).evaluateAll(cards=>cards.map(card=>card.dataset.protocolCardKey));
    assert.equal(new Set(cohortKeys).size,7);
    const checked = [];
    for (const key of cohortKeys) {
      const card = page.locator(cardSelector).and(page.locator('[data-protocol-card-key='+JSON.stringify(key)+']'));
      const name = (await card.getAttribute('data-protocol-officer'));
      const officerIndex = officers.findIndex(value=>name.toLocaleLowerCase('uk').includes(value)||value==='не визначено'&&name==='Не призначено');
      assert(officerIndex>=0, name);
      const main = await visit(page,card,key,false);
      assert.deepEqual(main.ids,['admit','pending','reject'].map(s=>'queue-'+officerIndex+'-'+s));
      await enterQueue(page);
      const pending = await visit(page,card,key,true);
      assert.deepEqual(pending.ids,['queue-'+officerIndex+'-pending']);
      assert.equal(pending.q.date_from,day);
      assert.equal(pending.q.date_to,day);
      assert.equal(pending.q.protocol_decision,'__empty__');
      assert.equal(pending.q.officer,undefined);
      assert.equal(pending.q.protocol_officer,undefined);
      assert.notEqual(pending.filters.officer.text,'Усі УО протоколу');
      assert.equal(pending.filters.officer.active,true);
      assert.equal(pending.filters.decision.active,true);
      assert.equal(pending.filters.datesActive,true);
      assert(pending.filters.scopeVisible && !pending.filters.followsSave);
      assert.match(pending.filters.scope,/УО протоколу/);
      let comparisons,panelChecks;
      if (officerIndex===0) {
        comparisons = await page.evaluate(async ({url,name,otherOfficer})=>{
          const read=async (param,combined,label=name)=>{
            const destination=new URL(url);
            if (!combined) destination.searchParams.delete('protocol_card_officer_key');
            destination.searchParams.set(param,label);
            const res=await fetch(destination);
            if (!res.ok) throw new Error('HTTP '+res.status);
            return (await res.json()).items.map(row=>row.id).sort();
          };
          return {
            ordinary:await read('officer',false),
            text:await read('protocol_officer',false),
            stacked:await read('officer',true),
            conflictingTextOnly:await read('officer',false,otherOfficer),
            conflictingWithExact:await read('officer',true,otherOfficer)
          };
        },{url:pending.url,name,otherOfficer:'Вікторія ТЕСТУВАЛЬНА'});
        assert.deepEqual(comparisons, {
          ordinary:pending.ids,
          text:pending.ids,
          stacked:pending.ids,
          conflictingTextOnly:['queue-1-pending'],
          conflictingWithExact:pending.ids,
        });
        panelChecks=await verifyPanel(page,card,key,pending);
      }
      const {url:rawPending,...pendingSummary}=pending, {url:rawMain,...mainSummary}=main;
      checked.push({key,name,main:mainSummary,pending:pendingSummary,comparisons,panelChecks});
      await enterQueue(page);
    }

    const categoryCard=page.locator('#queueProtocolCategoryCards [data-protocol-category]').filter({hasText:'Категорія 1'}).first();
    const [categoryResult]=await Promise.all([
      endpoint(page,'/api/applications',q=>q.get('queue_card_category')==='Категорія 1'),
      categoryCard.click()
    ]);
    assert.deepEqual((await categoryResult.json()).items.map(row=>row.id).sort(),['queue-0-admit','queue-0-pending','queue-0-reject']);
    await page.locator('#applicationFiltersSummary').click();
    const categorySection=page.locator('[data-application-filter-section="scope_category"]');
    await categorySection.waitFor();
    assert.match(await categorySection.locator('.filter-accordion-title').textContent(),/Категорія 1/);
    const [categoryReset]=await Promise.all([
      endpoint(page,'/api/applications',q=>!q.get('queue_card_category')&&q.get('date_to')===day),
      categorySection.locator('[data-application-filter-reset]').click()
    ]);
    assert.equal((await categoryReset.json()).total,21);
    await page.locator('#applicationFilterClose').click();
    await enterQueue(page);
    const [scopedQueue]=await Promise.all([
      queue(page,'',q=>q.get('category')==='Категорія 1'),
      page.evaluate(()=>{
        const category=document.getElementById('queueCategory');
        category.value='Категорія 1';
        category.dispatchEvent(new Event('change',{bubbles:true}));
      })
    ]);
    assert(scopedQueue.ok());
    await page.waitForFunction(()=>document.querySelectorAll('#queueProtocolOfficerCards [data-protocol-card-key]').length===1);
    const scopedCard=page.locator('#queueProtocolOfficerCards [data-protocol-card-key]').first();
    const scopedKey=await scopedCard.getAttribute('data-protocol-card-key');
    const restricted=await visit(page,scopedCard,scopedKey,true);
    assert.equal(restricted.q.queue_category,'Категорія 1');
    assert.deepEqual(restricted.ids,['queue-0-pending']);
    assert.equal(restricted.filters.panelSummary,'Фільтри · 4');
    await page.locator('#applicationFiltersSummary').click();
    await categorySection.waitFor();
    assert.match(await categorySection.locator('.filter-accordion-title').textContent(),/Категорія 1/);
    await page.screenshot({path:path.join(__dirname,'artifacts','PQM-V32.8-Protocol-Category.png'),scale:'css',animations:'disabled'});
    console.log('CATEGORY_SCOPE_PASS');

    return checked;
  } finally {
    await context.close();
    child.stdin.end();
    const [exitCode]=await exit;
    assert.equal(exitCode,0);
  }
}
(async()=>{
  const browser = await chromium.launch({executablePath:process.env.PQM_CHROMIUM_EXECUTABLE});
  try {
    const results={};
    for (const [output, source] of [['candidate','candidate']]) {
      results[output]=await run(browser,source);
      fs.writeFileSync(path.join(__dirname,'protocol-transition-'+output+'.json'),JSON.stringify(results[output],null,2));
      console.log('PASS '+output+' '+results[output].length);
    }
    fs.writeFileSync(path.join(__dirname,'protocol-transition-diagnostic.json'),JSON.stringify(results,null,2));
    console.log('FILTER_PROTOCOL_PASS '+results.candidate.length);
  } finally {await browser.close();}
})().catch(error=>{console.error(error);process.exitCode=1});
