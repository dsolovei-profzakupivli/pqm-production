'use strict';

const assert = require('node:assert/strict');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const { chromium } = require('playwright');
const { withFixture } = require('./production_supplier_classification_edr_browser.cjs');

const identities = [['РР000001', 'passport'], ['АА000001', 'second-passport'], ['000001', 'same-digits']];
const legal = 'legal_entity';
const fop = 'individual_entrepreneur';

function watch(page, endpoint, matches = () => true) {
  return page.waitForResponse(response => {
    const url = new URL(response.url());
    return url.pathname === endpoint && matches(url.searchParams);
  }, { timeout: 10000 });
}

async function json(response) {
  const value = await response;
  assert(value.ok(), value.status() + ' ' + value.url());
  return value.json();
}

function http(page, url, init) {
  return page.evaluate(async ({ url, init }) => {
    const response = await fetch(url, init);
    return { status: response.status, body: await response.json() };
  }, { url, init });
}

function waitApplied(page, id, value) {
  return page.waitForFunction(([id, value]) => document.getElementById(id).dataset.appliedFilterValue === value, [id, value]);
}

async function identity(page) {
  const bidsRequests = [];
  page.on('request', request => {
    const url = new URL(request.url());
    if (/^\/api\/supplier-procurements\/[0-9]+$/.test(url.pathname)) bidsRequests.push(url.pathname);
  });
  const note = await http(page, '/api/suppliers/' + encodeURIComponent(identities[0][0]) + '/note', {
    method: 'PATCH', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ note: 'passport-only-note' }),
  });
  assert.equal(note.status, 200);
  for (const [code, id] of identities) {
    const table = watch(page, '/api/edr-monitoring');
    await page.locator('#edrMonitoringNav').click();
    await json(table);
    const encoded = encodeURIComponent(code);
    const profile = watch(page, '/api/supplier-profile/' + encoded);
    const google = watch(page, '/api/supplier-google-row/' + encoded);
    await page.locator('[data-edr-code="' + code + '"] .supplier-card-action').click();
    const data = await json(profile);
    assert.equal(data.code, code);
    assert.equal(data.contacts.current.email, id + '@example.invalid');
    assert.equal(data.contacts.current.submission_id, id);
    assert.equal(data.edr_profile.manager_name, 'Керівник ' + id);
    assert.equal(data.supplier_note.note, id === 'passport' ? 'passport-only-note' : '');
    assert.equal(data.application_history_groups.reduce((n, group) => n + group.applications_count, 0), 1);
    assert.equal((await google).status(), 503);
    const card = page.locator('#supplierProfileDialog');
    const history = watch(page, '/api/application-history', params => params.get('code') === code);
    await card.locator('#supplierAllApplications').click();
    const historyResponse = await history;
    assert.equal(new URL(historyResponse.url()).searchParams.get('code_exact'), '1');
    assert.deepEqual((await json(historyResponse)).items.map(row => row.id), [id]);
    await page.locator('#historySupplierCard').click();
    await card.locator('#supplierAllApplications').waitFor();
    if (code === '000001') {
      assert.equal(await card.locator('.supplier-edr-actions a[href$="/000001"]').count(), 1);
      const bids = watch(page, '/api/supplier-procurements/000001');
      await card.locator('[data-supplier-drill="wins"]').click();
      const result = await json(bids);
      assert.equal(result.supplier_code, '000001');
      assert.deepEqual(result.items.map(item => item.tender_id), ['numeric-bid']);
      assert.equal(result.wins_only, true);
    } else {
      await card.locator('[data-supplier-bids-unavailable]').waitFor();
      assert.equal(await card.locator('[data-supplier-drill]:visible').count(), 0);
      assert.equal(await card.locator('.supplier-edr-actions a[href*="clarity-project"]').count(), 0);
      assert.equal(bidsRequests.length, 0);
      const direct = await http(page, '/api/supplier-procurements/' + encoded);
      assert.equal(direct.status, 400);
      assert(!Object.hasOwn(direct.body, 'items'));
      await page.keyboard.press('Escape');
      await page.waitForFunction(() => !document.querySelector('#supplierProfileDialog').open &&
        !document.querySelector('#pqmBack').disabled);
    }
    console.log('PASS supplier identity ' + code + ' → ' + id);
  }
  assert.deepEqual(bidsRequests, ['/api/supplier-procurements/000001']);
  await page.locator('#procurementSupplierCode').fill('РР000001');
  await page.evaluate(() => loadSupplierProcurements());
  assert.match(await page.locator('#procurementSupplierBody').textContent(), /лише для цифрового ідентифікатора/);
  assert.deepEqual(bidsRequests, ['/api/supplier-procurements/000001']);
  const legacy = await http(page, '/api/application-history?code=000001');
  assert.deepEqual(legacy.body.items.map(row => row.id).sort(), identities.map(pair => pair[1]).sort());
  const noKey = await http(page, '/api/application-history?code_exact=1');
  assert.equal(noKey.body.total, 0);
  console.log('PASS passport Bids unavailable, exact numeric Bids and legacy history search');
}

async function filters(page, options) {
  const { nav, panel, summary, control, section, apply, reset, globalApply, globalReset, close, endpoint } = options;
  const open = async () => {
    if (!await page.locator(panel).evaluate(element => element.open)) await page.locator(summary).click();
    if (!await page.locator(control).isVisible()) await page.locator(section + ' .filter-accordion-toggle').click();
  };
  const typeFrom = response => new URL(response.url()).searchParams.get('entity_type');
  const requests = [];
  page.on('request', request => {
    if (new URL(request.url()).pathname === endpoint) requests.push(typeFrom(request));
  });
  const initial = watch(page, endpoint);
  await page.locator(nav).click();
  const initialData = await json(initial);
  const assertApplied = async (value, expectedIds, actualData) => {
    await waitApplied(page, control.slice(1), value);
    const actual = actualData.items.map(row => row.id || row.supplier_code).sort();
    assert.deepEqual(actual, [...expectedIds].sort());
    if (options.kpi) assert.equal(await options.kpi(actualData, value), expectedIds.length);
    if (options.csv) await options.csv(value, expectedIds);
    return actual;
  };
  const all = initialData.items.map(row => row.id || row.supplier_code);
  await open();
  const beforeDraft = requests.length;
  await page.locator(control).selectOption(legal);
  await page.locator(apply).waitFor();
  assert.equal(requests.length, beforeDraft);
  assert.equal(await page.locator(control).getAttribute('data-applied-filter-value'), '');
  if (options.csv) await options.csv('', all);
  const sectionResponse = watch(page, endpoint, params => params.get('entity_type') === legal);
  await page.locator(apply).click();
  await assertApplied(legal, options.legal, await json(sectionResponse));
  assert.equal(await page.locator(panel).evaluate(element => element.open), true);
  await open();
  await page.locator(control).selectOption(fop);
  assert.equal(await page.locator(control).getAttribute('data-applied-filter-value'), legal);
  if (options.csv) await options.csv(legal, options.legal);
  const beforeClose = requests.length;
  await page.locator(close).click();
  assert.equal(await page.locator(panel).evaluate(element => element.open), false);
  assert.equal(requests.length, beforeClose);
  await open();
  assert.equal(await page.locator(control).inputValue(), fop);
  const globalResponse = watch(page, endpoint, params => params.get('entity_type') === fop);
  await page.locator(globalApply).click();
  await assertApplied(fop, options.fop, await json(globalResponse));
  assert.equal(await page.locator(panel).evaluate(element => element.open), false);
  await open();
  const resetResponse = watch(page, endpoint, params => params.get('entity_type') === '');
  await page.locator(reset).click();
  await assertApplied('', all, await json(resetResponse));
  await open();
  await page.locator(control).selectOption(legal);
  const applyAgain = watch(page, endpoint, params => params.get('entity_type') === legal);
  await page.locator(apply).click();
  await json(applyAgain);
  await open();
  await page.locator(control).selectOption(fop);
  const resetAll = watch(page, endpoint, params => params.get('entity_type') === '');
  await page.locator(globalReset).click();
  await assertApplied('', all, await json(resetAll));
  assert.equal(await page.locator(control).inputValue(), '');
  assert(!requests.slice(beforeDraft).includes(null));
  if (await page.locator(panel).evaluate(element => element.open)) await page.locator(close).click();
  console.log('PASS ' + endpoint + ' draft, per-section apply, close, global apply, reset and exact GET');
}

async function exercise(page) {
  await identity(page);
  const applicationSection = '[data-application-filter-section="entity_type"]';
  const edrSection = '[data-edr-filter-section="entity_type"]';
  await filters(page, {
    nav: '#applicationsNav', panel: '#applicationFilters', summary: '#applicationFiltersSummary',
    control: '#applicationEntityTypeFilter', section: applicationSection,
    apply: applicationSection + ' [data-application-filter-apply]', reset: applicationSection + ' [data-application-filter-reset]',
    globalApply: '#applicationFilterApply', globalReset: '#applicationFilterClear', close: '#applicationFilterClose',
    endpoint: '/api/applications', legal: ['legal', 'passport'], fop: ['fop', 'second-passport'],
    kpi: async (data, type) => {
      const received = await http(page, '/api/stats?' + new URLSearchParams({ entity_type: type }));
      assert.equal(received.status, 200);
      return received.body.applications;
    },
  });
  await filters(page, {
    nav: '#edrMonitoringNav', panel: '#edrMonitoringAdvanced', summary: '#edrMonitoringFilterSummary',
    control: '#edrMonitoringType', section: edrSection,
    apply: edrSection + ' [data-edr-filter-apply]', reset: edrSection + ' [data-edr-filter-clear]',
    globalApply: '#edrMonitoringApply', globalReset: '#edrMonitoringReset', close: '#edrMonitoringClose',
    endpoint: '/api/edr-monitoring', legal: ['00000012', 'РР000001'], fop: ['0012345678', 'АА000001'],
    kpi: async data => Object.values(data.kpis).reduce((sum, count) => sum + count, 0),
    csv: async (type, ids) => {
      await page.waitForFunction(type => new URL(document.querySelector('#edrMonitoringExport').href).searchParams.get('entity_type') === type, type);
      const csv = await page.evaluate(async () => {
        const response = await fetch(document.querySelector('#edrMonitoringExport').href);
        if (!response.ok) throw Error('Filtered CSV HTTP ' + response.status);
        return response.text();
      });
      const codes = csv.trim().split(/\r?\n/).slice(1).map(line => line.split(',')[0].replace(/^"|"$/g, '')).sort();
      assert.deepEqual(codes, [...ids].sort());
    },
  });
}

(async () => {
  const temp = fs.mkdtempSync(path.join(os.tmpdir(), 'pqm-v328-addressed-'));
  const browser = await chromium.launch({ executablePath: process.env.PQM_CHROMIUM_EXECUTABLE });
  try {
    await withFixture(browser, path.resolve(__dirname, '..'), temp, 'start-addressed', exercise, { startModule: true });
  } finally {
    await browser.close();
    fs.rmSync(temp, { recursive: true, force: true });
  }
})().catch(error => { console.error(error); process.exitCode = 1; });
