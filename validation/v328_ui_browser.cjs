
'use strict';

const assert = require('node:assert/strict');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const { chromium } = require('playwright');
const { withFixture } = require('./production_supplier_classification_edr_browser.cjs');

const root = path.resolve(__dirname, '..');
const evidence = process.env.PQM_V328_EVIDENCE;
const moduleRequest = (page, pathname, matches = () => true) => page.waitForResponse(response => {
  const url = new URL(response.url());
  return url.pathname === pathname && matches(url.searchParams);
});
const summaryRequest = (page, name, matches = () => true) =>
  moduleRequest(page, '/api/uo-work-queue', params => (params.get('summary') || '') === name && matches(params));
const check = (label, details = {}) => console.log('V328 ' + JSON.stringify({ label, ...details }));

async function exactProfiles(page) {
  await page.locator('#edrMonitoringClose').click();
  await page.waitForFunction(() => !document.querySelector('#edrMonitoringAdvanced').open);
  for (const [code, name] of [['РР000001', 'passport'], ['АА000001', 'second-passport'], ['000001', 'same-digits']]) {
    const result = moduleRequest(page, '/api/supplier-profile/' + encodeURIComponent(code));
    await page.locator('#edrMonitoringBody [data-edr-code="' + code + '"] .supplier-card-action').click();
    const response = await result;
    assert.equal(response.status(), 200, await response.text());
    await page.waitForFunction(name => document.querySelector('#supplierProfileTitle').textContent.includes(name), 'Тест, ' + name);
    assert.match(await page.locator('#supplierProfileSubtitle').textContent(), new RegExp(code + '$'));
    const dialog = page.locator('#supplierProfileDialog');
    assert(await dialog.evaluate(element => element.open));
    await page.keyboard.press('Escape');
    await page.waitForFunction(() => !document.querySelector('#supplierProfileDialog').open);
    check('exact supplier card', { code, name });
  }
}

async function geometry(page) {
  const snowman = page.locator('#winter-snowman');
  await page.waitForFunction(() => {
    const button = document.querySelector('#winter-snowman');
    return button && !button.hidden && !button.disabled;
  });
  await snowman.click();
  await page.waitForFunction(() => [2,3,4,5,6,7,8,9].includes(Number(document.querySelector('#winter-snowman').dataset.frame)));
  check('winter snowman greeting');
  for (const winter of [true, false]) {
    await page.waitForFunction(enabled => document.documentElement.dataset.pqmWinter === (enabled ? 'on' : 'off'), winter);
    for (const theme of ['light', 'dark']) {
      assert.equal(await page.evaluate(theme => PqmThemeUI.apply(theme), theme), theme);
      if (winter) await page.waitForFunction(theme => getComputedStyle(document.querySelector('#winter-landscape'), '::before')
        .backgroundImage.includes(theme === 'light' ? 'day.jpg' : 'night.jpg'), theme);
      await page.evaluate(() => window.scrollTo(0,0));
      const data = await page.evaluate(() => {
        const q = selector => document.querySelector(selector);
        const rect = node => Object.fromEntries(['top','bottom','left','right','width','height'].map(key => [key, node.getBoundingClientRect()[key]]));
        const cards = [...q('#queueProtocolOfficerCards').children];
        const titles = cards.map(card => rect(card.querySelector('.protocol-officer-name')));
        const progress = cards.map(card => rect(card.querySelector('.protocol-officer-progress')));
        const values = cards.map(card => rect(card.querySelector('.protocol-officer-main')));
        return {
          viewport: [innerWidth,innerHeight,devicePixelRatio,visualViewport.scale, getComputedStyle(document.documentElement).zoom],
          scrollY, fullscreen: Boolean(document.fullscreenElement), protocol: rect(q('.queue-protocol-summary')),
          current: rect(q('.queue-current-summary')), lane: rect(q('#workQueueSeasonalLane')).height,
          protocolCards: cards.length, currentCards: q('#queueQualificationCards').children.length,
          numbers: [getComputedStyle(q('.protocol-officer-main strong')).fontSize,
            getComputedStyle(q('#queueQualificationCards strong')).fontSize,
            getComputedStyle(q('#queueStatisticsKpis strong')).fontSize],
          boxDetails: [...q('.queue-summary-left').children].map(card=>[...card.children].map(node=>[
            node.id||node.className||node.tagName,rect(node).height,rect(node).width,getComputedStyle(node).gridTemplateColumns,
            node.firstElementChild ? rect(node.firstElementChild).height : 0
          ])),
          categoryCards: q('#queueProtocolCategoryCards').children.length,
          clipped: [...q('.queue-summary-left').querySelectorAll('button, .protocol-progress-meta')].filter(
            node => node.scrollWidth > node.clientWidth + 1 || node.scrollHeight > node.clientHeight + 1
          ).map(node => node.textContent),
          aligned: cards.every((card,i) => titles[i].right >= progress[i].right - 1 && titles[i].bottom <= values[i].top + 1 &&
            progress[i].left >= values[i].right - 1 && progress[i].top >= values[i].top - 1 && progress[i].bottom <= values[i].bottom + 1),
          currentProgress: q('#queueQualificationCards').querySelectorAll('.protocol-officer-progress').length,
        };
      });
      check('geometry', { theme, winter, ...data });
      if (evidence) await page.screenshot({path:path.join(evidence, 'geometry-' + theme + '-' + (winter ? 'winter' : 'plain') + '.png')});
      assert.deepEqual(data.viewport,[1536,790,1.25,1,'1']);
      assert.equal(data.scrollY,0);
      assert.equal(data.fullscreen,false);
      assert.equal(data.lane,winter ? 126 : 0);
      assert.equal(data.protocolCards,7);
      assert.equal(data.currentCards,7);
      assert.equal(data.categoryCards,7);
      assert.deepEqual(data.numbers,['21px','24px','24px']);
      assert.equal(data.currentProgress,0);
      assert.deepEqual(data.clipped,[]);
      assert(data.aligned);
      for (const card of [data.protocol,data.current]) assert(card.top >= 0 && card.bottom <= 790 && card.left >= 0 && card.right <= 1536);
    }
    if (winter) {
      await page.locator('#accountSettingsBtn').click();
      await page.locator('#pqmWinterEnabled').uncheck();
      const closed = page.locator('#accountSettingsDialog').evaluate(element => new Promise(resolve =>
        element.addEventListener('close', () => resolve(true), {once:true})));
      await Promise.all([closed,page.locator('#accountSettingsClose').click()]);
    }
  }
}

async function exerciseWorkQueue(page) {
  const openQueue = async () => {
    const result = summaryRequest(page,'');
    await page.locator('#workQueueNav').click();
    assert((await result).ok());
  };
  const initial = summaryRequest(page,'application-statistics');
  await openQueue();
  assert((await initial).ok());
  await page.locator('#queueProtocolFrom').fill('2026-12-04');
  await page.locator('#queueProtocolTo').fill('2026-12-04');
  const [left, progress] = await Promise.all([
    summaryRequest(page,'',params => params.get('protocol_from')==='2026-12-04'),
    summaryRequest(page,'review-progress',params => params.get('date_from')==='2026-12-04'),
    page.locator('#queueProtocolApply').click(),
  ]);
  assert(left.ok(),await left.text());
  assert(progress.ok(),await progress.text());
  await page.waitForFunction(() => [...document.querySelectorAll('#queueProtocolOfficerCards [data-protocol-pending]')].filter(node => !node.disabled).length===7);
  await geometry(page);

  const getStatistics = async (action, expectedStatus, accept = () => true) => {
    const result = summaryRequest(page,'application-statistics',params => {
      const statuses = params.getAll('decision_status').flatMap(value => value.split(',')).sort();
      return statuses.join(',') === expectedStatus.join(',') && accept(params);
    });
    await action();
    const response = await result;
    assert(response.ok(),await response.text());
    const data = await response.json();
    await page.waitForFunction(() => document.querySelector('#queueStatisticsWorkspace').getAttribute('aria-busy') === 'false');
    assert(await page.locator('#workQueueView').isVisible());
    return data;
  };
  await page.locator('#queueStatisticsFrom').fill('2026-12-04');
  await page.locator('#queueStatisticsTo').fill('2026-12-04');
  const baseline = await getStatistics(() => page.locator('#queueStatisticsSearch').click(), [],
    params => params.get('date_from')==='2026-12-04' && params.get('date_to')==='2026-12-04');
  assert.deepEqual(baseline.kpi_totals,{total:21,active:7,unsuccessful:7,pending:7});
  const kpi = code => page.locator('[data-decision-kpi="'+code+'"]');
  const active = await getStatistics(() => kpi('active').click(), ['active']);
  assert.equal(active.totals.total,7);
  assert.deepEqual(active.kpi_totals,baseline.kpi_totals);
  assert(active.items.every(item => item.status==='active'));
  assert.equal(active.trend.reduce((sum,day) => sum+day.submitted,0),7);
  assert.equal(await kpi('active').getAttribute('aria-pressed'),'true');
  await page.locator('#queueStatisticsFilterToggle').click();
  const section = page.locator('[data-statistics-filter-section="decision_status"]');
  await section.locator('.queue-statistics-section-toggle').click();
  assert(await section.locator('[value="active"]').isChecked());
  await section.locator('[value="pending"]').check();
  assert.equal(await kpi('pending').getAttribute('aria-pressed'),'false');
  const multi = await getStatistics(() => page.locator('#queueStatisticsFilterApply').click(), ['active','pending']);
  assert.equal(multi.totals.total,14);
  assert.equal(await kpi('pending').getAttribute('aria-pressed'),'true');
  assert.deepEqual(multi.kpi_totals,baseline.kpi_totals);
  const toggled = await getStatistics(() => kpi('active').click(), ['pending']);
  assert.equal(toggled.totals.total,7);
  const cleared = await getStatistics(() => kpi('').click(), []);
  assert.equal(cleared.totals.total,21);
  const category = page.locator('#queueDistributionRows [data-dimension-value="Категорія 1"]');
  const categoryData = await getStatistics(() => category.click(), [], params => params.has('category'));
  assert.deepEqual(categoryData.kpi_totals,{total:3,active:1,unsuccessful:1,pending:1});
  assert.equal(await category.getAttribute('aria-pressed'),'true');
  assert.match(await page.locator('#queueDistributionRows [data-statistics-action]').textContent(), /100,00%/);
  const officerLink = page.locator('#queueStatisticsRows [data-statistics-dimension]').first();
  const officerData = await getStatistics(() => officerLink.click(), [], params => params.has('category') && params.has('review_officer'));
  assert.equal(officerData.totals.total,3);
  await getStatistics(() => officerLink.click(), [], params => params.has('category') && !params.has('review_officer'));
  await getStatistics(() => category.click(), [], params => !params.has('category'));
  const distributor = page.locator('#queueDistributionGroup');
  await distributor.selectOption('dk_code');
  const firstDk = page.locator('#queueDistributionRows [data-dimension-value="00000001-0"]');
  const dkData = await getStatistics(() => firstDk.click(), [], params => params.has('dk_code'));
  assert.deepEqual(dkData.kpi_totals,{total:3,active:1,unsuccessful:1,pending:1});
  await getStatistics(() => firstDk.click(), [], params => !params.has('dk_code'));
  await distributor.selectOption('entity_type');
  const type = page.locator('#queueDistributionRows [data-dimension-value="legal_entity"]');
  const typed = await getStatistics(() => type.click(), [], params => params.get('entity_type')==='legal_entity');
  assert.deepEqual(typed.kpi_totals, baseline.kpi_totals);
  await getStatistics(() => type.click(), [], params => !params.has('entity_type'));
  await distributor.selectOption('category');

  const pathMatches = url => url.pathname==='/api/uo-work-queue' &&
    url.searchParams.get('summary')==='application-statistics' && url.searchParams.get('decision_status')==='unsuccessful';
  let release;
  const waitForRelease = new Promise(resolve => {release=resolve;});
  let started;
  const requested = new Promise(resolve => {started=resolve;});
  let intercepted=0;
  const delay = async route => {
    intercepted++;
    started();
    await waitForRelease;
    return route.fallback();
  };
  await page.route(pathMatches,delay);
  const deferredResponse = summaryRequest(page,'application-statistics',params => params.get('decision_status')==='unsuccessful');
  try {
    await kpi('unsuccessful').click();
    await requested;
    assert.equal(await page.locator('#queueStatisticsWorkspace').getAttribute('aria-busy'),'true');
    assert.equal(await category.locator('..').locator('[data-statistics-action]').getAttribute('aria-disabled'),'true');
    await getStatistics(() => kpi('').click(), []);
    await kpi('unsuccessful').click();
    await getStatistics(() => kpi('').click(), []);
  } finally {release();}
  assert((await deferredResponse).ok());
  await page.unroute(pathMatches,delay);
  assert.equal(intercepted,1);
  assert.equal(await kpi('').getAttribute('aria-pressed'),'true');
  assert.equal(await page.locator('#queueStatisticsRows tr').count(),7);

  const failure = route => route.fulfill({status:503,contentType:'application/json',body:'{"error":"fixture unavailable"}'});
  await page.route(pathMatches,failure,{times:1});
  const failed = summaryRequest(page,'application-statistics',params => params.get('decision_status')==='unsuccessful');
  await kpi('unsuccessful').click();
  assert.equal((await failed).status(),503);
  await page.waitForFunction(() => document.querySelector('#queueStatisticsWorkspace').getAttribute('aria-busy')==='false');
  const unavailable = page.locator('#queueStatisticsNotice');
  await unavailable.waitFor();
  assert.match(await unavailable.locator('[role=status]').textContent(), /Статистика тимчасово недоступна/);
  await unavailable.getByRole('button', {name:'Повторити завантаження статистики'}).waitFor();
  assert.equal(await category.locator('..').locator('[data-statistics-action]').getAttribute('aria-disabled'),'true');
  await getStatistics(() => kpi('').click(), []);
  check('analytics loading, late response, duplicate request, and HTTP 503 recovery');

  const svg = page.locator('#queueStatisticsTrendSvg');
  await svg.click();
  await svg.press('Enter');
  assert(await page.locator('#workQueueView').isVisible());
  check('analytics facets, multiple statuses, group toggles, trend');

  await getStatistics(() => kpi('active').click(), ['active']);
  const registry = moduleRequest(page,'/api/applications',params => params.get('category')==='Категорія 1' && params.has('status'));
  await category.locator('..').locator('[data-statistics-action]').click();
  const response = await registry;
  assert(response.ok(),await response.text());
  assert.deepEqual((await response.json()).items.map(item=>item.id), ['queue-0-admit']);
  check('distribution numeric drilldown');

  await openQueue();
  const officerRow = page.locator('#queueStatisticsRows tr').filter({
    has:page.locator('[data-dimension-value="Олександра Прикладова"]'),
  });
  const officerRegistry = moduleRequest(page,'/api/applications',params =>
    params.get('review_officer')==='Олександра Прикладова' && params.get('status')==='Допущено');
  await officerRow.locator('[data-statistics-action]').first().click();
  const officerResponse = await officerRegistry;
  assert(officerResponse.ok(),await officerResponse.text());
  assert.deepEqual((await officerResponse.json()).items.map(item=>item.id), ['queue-0-admit']);
  check('officer table numeric drilldown');

  const protocolCards = page.locator('#queueProtocolOfficerCards [data-protocol-officer]');
  const cohortKeys = await protocolCards.evaluateAll(cards => cards.map(card => card.dataset.protocolCardKey));
  assert.equal(new Set(cohortKeys).size,7);
  for (const key of cohortKeys) {
    await openQueue();
    const card = protocolCards.and(page.locator('[data-protocol-card-key=' + JSON.stringify(key) + ']'));
    await card.locator('.protocol-officer-main strong').waitFor();
    const label = (await card.locator('.protocol-officer-name').textContent()).toLocaleLowerCase('uk');
    const index = ['прикладова','тестувальна','випробувальна','контрольна','перевіряльна','прикладна','не визначено'].findIndex(
      surname => label.includes(surname));
    assert(index >= 0, 'Unexpected protocol officer: ' + label);
    const totals = moduleRequest(page,'/api/applications',params => params.get('protocol_card_officer_key')===key);
    await card.locator('.protocol-officer-main').click();
    const totalResponse = await totals;
    assert(totalResponse.ok(),await totalResponse.text());
    const total = await totalResponse.json();
    assert.equal(total.total,3);
    const actual = total.items.map(item=>item.id).sort();
    const cohort = actual[0]?.match(/^queue-(\d)-admit$/)?.[1];
    assert(cohort !== undefined);
    assert.equal(Number(cohort),index);
    assert.deepEqual(actual,['admit','pending','reject'].map(suffix=>'queue-'+cohort+'-'+suffix));
    await openQueue();
    const pending = moduleRequest(page,'/api/applications',params =>
      params.get('protocol_card_officer_key')===key && params.get('protocol_decision')==='__empty__');
    await card.locator('[data-protocol-pending]').click();
    const pendingResponse = await pending;
    assert(pendingResponse.ok(),await pendingResponse.text());
    assert.deepEqual((await pendingResponse.json()).items.map(item=>item.id),['queue-'+cohort+'-pending']);
    check('protocol cohort', {key,total:actual,pending:'queue-'+cohort+'-pending'});
  }
  check('protocol cohorts 7/7');
}

(async () => {
  const temp = fs.mkdtempSync(path.join(os.tmpdir(),'pqm-v328-ui-'));
  const browser = await chromium.launch({executablePath:process.env.PQM_CHROMIUM_EXECUTABLE || undefined});
  if(evidence) fs.mkdirSync(evidence,{recursive:true});
  try {
    if (process.argv.includes('--profiles')) await withFixture(browser,root,path.join(temp,'profiles'),'start',exactProfiles);
    else await withFixture(browser,root,path.join(temp,'work-queue'),'start-work-queue',exerciseWorkQueue,{
      startModule: true, now:'2026-12-05T23:00:00Z', context:{viewport:{width:1536,height:790},deviceScaleFactor:1.25,timezoneId:'Europe/Kyiv'},
    });
  } finally {
    await browser.close();
    fs.rmSync(temp,{recursive:true,force:true});
  }
})().catch(error => {console.error(error); process.exitCode=1;});
