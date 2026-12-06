'use strict';
const assert = require('node:assert/strict');
const { spawn } = require('node:child_process');
const { once } = require('node:events');
const { createInterface } = require('node:readline');
const { randomUUID } = require('node:crypto');
const fs = require('node:fs');
const path = require('node:path');
const { chromium } = require('playwright');

const title = 'Актуальна УО протоколу';
const reset = 'Скинути фільтр актуальної УО протоколу';
const queueTitle = 'За актуальною УО протоколу';
const labels = {
  protocolOfficer: 'УО протоколу',
  effectiveProtocolOfficer: title,
  reviewOfficer: 'УО розгляду',
};
const day = '2026-12-04';
const evidence = path.join(__dirname, 'evidence');

function get(page, url, predicate = () => true) {
  return page.waitForResponse(response => {
    const request = new URL(response.url());
    return response.ok() && response.request().method() === 'GET' &&
      request.pathname === url && predicate(request.searchParams);
  });
}

async function officerValue(control) {
  await control.waitFor();
  return control.locator('option[value^="id:"]').first().getAttribute('value');
}

async function checkReset(button) {
  assert.equal(await button.getAttribute('aria-label'), reset);
  assert.equal(await button.getAttribute('title'), reset);
}

async function changeTheme(page, theme) {
  await page.locator('#accountSettingsBtn').click();
  const form = page.locator('#accountSettingsForm');
  await form.locator('#accountColorScheme').selectOption(theme);
  await Promise.all([
    page.waitForResponse(response => response.ok() && response.url().endsWith('/api/account') &&
      response.request().method() === 'PATCH'),
    form.locator('button[type="submit"]').click(),
  ]);
  await form.waitFor({state: 'hidden'});
  assert.equal(await page.locator('html').getAttribute('data-theme'), theme);
}

async function checkRegistry(page, theme) {
  await page.locator('#applicationsNav').click();
  await page.locator('#applicationsTable tbody tr[data-id]').first().waitFor();
  for (const [key, label] of Object.entries(labels)) {
    const th = page.locator('#applicationsTable th[data-column-key="' + key + '"]');
    assert.equal(await th.textContent().then(text => text.trim()), label);
  }
  await page.locator('#applicationsView details.toolbar-settings summary').click();
  await page.locator('#columnsBtn').click();
  const dialog = page.locator('#columnsDialog');
  await dialog.waitFor();
  await dialog.locator('#columnSettingsSearch').fill('УО');
  for (const [key, label] of Object.entries(labels)) {
    const row = dialog.locator('.column-item[data-key="' + key + '"]');
    assert.equal(await row.locator('strong').innerText(), label);
  }
  await dialog.getByRole('button', {name: 'Готово', exact: true}).click();
  await page.locator('#applicationFiltersSummary').click();
  const panel = page.locator('#applicationFilterPanel');
  const section = panel.locator('[data-application-filter-section="protocol_officer"]');
  const heading = section.locator('.filter-accordion-title');
  const field = section.locator('#applicationOfficerFilter');
  const clear = section.locator('[data-application-filter-reset]');
  assert.equal(await heading.innerText(), title);
  assert.equal(await field.getAttribute('aria-label'), title);
  assert.equal(await section.locator('label[for="applicationOfficerFilter"]').textContent(), title);
  await section.locator('.filter-accordion-toggle').click();
  const key = await officerValue(field);
  await field.selectOption(key);
  await Promise.all([
    get(page, '/api/applications', q => q.get('protocol_card_officer_key') === key),
    section.locator('[data-application-filter-apply]').click(),
  ]);
  const active = await heading.innerText();
  assert(active.startsWith(title + ' · '), active);
  await checkReset(clear);
  await page.screenshot({path: path.join(evidence, 'Reiestr-filtr-' + theme + '.png'), animations: 'disabled'});
  await Promise.all([
    get(page, '/api/applications', q => !q.get('protocol_card_officer_key')),
    clear.click(),
  ]);
  assert.equal(await heading.innerText(), title);
  await panel.locator('#applicationFilterClose').click();
  return {labels, appliedHeading: active, clearedHeading: title, reset};
}

async function checkQueue(page, theme) {
  await page.locator('#workQueueNav').click();
  await page.locator('#workQueueView').waitFor();
  for (const id of ['queueProtocolOfficerCards', 'queueQualificationCards']) {
    const heading = page.locator('#' + id).locator('xpath=preceding-sibling::h3[1]');
    assert.equal(await heading.innerText(), queueTitle);
  }
  await page.locator('#queueStatisticsFrom').fill(day);
  await page.locator('#queueStatisticsTo').fill(day);
  const statistics = (q, key) => q.get('summary') === 'application-statistics' &&
    q.get('date_from') === day && (q.get('protocol_card_officer_key') || '') === key;
  await Promise.all([
    get(page, '/api/uo-work-queue', q => statistics(q, '')),
    page.locator('#queueStatisticsFilters').evaluate(form => form.requestSubmit()),
  ]);
  await page.locator('#queueStatisticsGroup').selectOption('protocol_officer');
  await page.locator('#queueDistributionGroup').selectOption('protocol_officer');
  for (const id of ['queueStatisticsGroup', 'queueDistributionGroup']) {
    assert.equal(await page.locator('#' + id + ' option:checked').innerText(), title);
  }
  await page.locator('#queueStatisticsFilterToggle').click();
  const section = page.locator('#queueStatisticsFilterPanel [data-statistics-filter-section="protocol_officer"]');
  assert.equal(await section.locator('.filter-accordion-title').innerText(), title);
  const field = section.locator('select');
  assert.equal(await field.getAttribute('aria-label'), title);
  await section.locator('.queue-statistics-section-toggle').click();
  const key = await officerValue(field);
  await field.selectOption(key);
  await Promise.all([
    get(page, '/api/uo-work-queue', q => statistics(q, key)),
    section.locator('[data-statistics-filter-apply]').click(),
  ]);
  const clear = section.locator('[data-statistics-filter-reset]');
  await checkReset(clear);
  await page.screenshot({path: path.join(evidence, 'Robota-UO-' + theme + '.png'), animations: 'disabled'});
  await Promise.all([
    get(page, '/api/uo-work-queue', q => statistics(q, '')),
    clear.click(),
  ]);
  await page.locator('#queueStatisticsFilterClose').click();
  return {leftHeadings: [queueTitle, queueTitle], analyticsDimension: title, reset};
}

async function main() {
  const fixture = path.join(__dirname, 'browser-fixture.py');
  const child = spawn(process.env.PQM_PYTHON, ['-B', '-u', fixture, path.join(__dirname, 'synthetic', randomUUID())],
    {cwd: path.join(__dirname, 'candidate'), stdio: ['pipe', 'pipe', 'pipe']});
  child.stderr.pipe(fs.createWriteStream(path.join(evidence, 'fixture.log')));
  const exit = once(child, 'close');
  let browser;
  try {
    const line = await createInterface({input: child.stdout})[Symbol.asyncIterator]().next();
    assert(!line.done, 'Synthetic server must start');
    const site = JSON.parse(line.value);
    browser = await chromium.launch({executablePath: process.env.PQM_CHROMIUM_EXECUTABLE,
      args: ['--disable-background-networking','--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE localhost, EXCLUDE 127.0.0.1']});
    const page = await browser.newPage({viewport: {width: 1536, height: 790}, deviceScaleFactor: 1.25, timezoneId: 'Europe/Kyiv'});
    page.setDefaultTimeout(12000);
    await page.clock.setFixedTime(new Date('2026-12-06T11:00:00Z'));
    const html = await page.goto(site.origin);
    const markup = await html.text();
    assert(markup.includes('<label for="applicationOfficerFilter">' + title + '</label>'));
    assert.equal(markup.split('<h3>' + queueTitle + '</h3>').length, 3);
    await page.locator('#loginUsername').fill('fixture-admin');
    await page.locator('#loginPassword').fill(site.password);
    await page.locator('#loginForm button[type=submit]').click();
    await page.locator('#applicationsTable tbody tr[data-id]').first().waitFor();
    const results = {};
    for (const theme of ['light', 'dark']) {
      await changeTheme(page, theme);
      results[theme] = {registry: await checkRegistry(page, theme), queue: await checkQueue(page, theme)};
      console.log(theme + ' PASS: columns, registry filter, queue headings and analytics');
    }
    fs.writeFileSync(path.join(evidence, 'terminology-results.json'), JSON.stringify(results, null, 2) + '\n');
  } finally {
    if (browser) await browser.close();
    child.stdin.end();
    await exit;
  }
}

main().catch(error => { console.error(error); process.exitCode = 1; });
