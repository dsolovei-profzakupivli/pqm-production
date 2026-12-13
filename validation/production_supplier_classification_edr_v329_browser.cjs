// Current UI: 8/10 columns; original Production API, identity and classification assertions retained.
const assert = require('node:assert/strict');
const { createInterface } = require('node:readline');
const { spawn, execFileSync } = require('node:child_process');
const { once } = require('node:events');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');

const LEGAL = '00000012';
const PASSPORT = 'РР000001';
const SECOND_PASSPORT = 'АА000001';
const FOP = '0012345678';
const UNKNOWN = ['КК000099', '000001'];
const LEGAL_TYPE = 'legal_entity';
const FOP_TYPE = 'individual_entrepreneur';
const HEADERS = ['Код ЄДРПОУ', 'Стара Назва', 'Старий Статус', 'Старий ПІБ Керівника',
  'Фактична дата перевірки ЄДР', 'Статус Prozorro', 'Дата останньої заявки', 'УО'];
const PYTHON = process.env.PQM_PYTHON || 'python3';
const FIXTURE = path.join(__dirname, 'edr_classification_browser_fixture.py');

async function openEdrFilterPanel(page) {
  const panel = page.locator('#edrMonitoringAdvanced');
  if (await panel.evaluate(element => element.open)) return;
  await panel.evaluate(element => {
    delete element.dataset.edrOpenSettled;
    function onToggle(event) {
      if (event.target !== element || !element.open) return;
      element.removeEventListener('toggle', onToggle);
      element.dataset.edrOpenSettled = 'true';
    }
    element.addEventListener('toggle', onToggle);
  });
  await page.locator('#edrMonitoringFilterSummary').click();
  // Opening the drawer collapses its sections in the asynchronous toggle handler.
  await page.locator('#edrMonitoringAdvanced[open][data-edr-open-settled]').waitFor();
}

async function withFixture(browser, root, directory, mode, run, options = {}) {
  const memory = process.env.PQM_EDR_IN_MEMORY === '1';
  if (memory) assert.equal(process.platform, 'win32', 'Linux classification acceptance requires real loopback TCP');
  const child = spawn(PYTHON, ['-B', '-u', FIXTURE, directory, mode],
    { cwd: root, stdio: ['pipe', 'pipe', 'inherit'] });
  const exit = once(child, 'close');
  const lines = createInterface({ input: child.stdout })[Symbol.asyncIterator]();
  let context;
  try {
    const ready = await lines.next();
    assert(!ready.done, 'Synthetic HTTP fixture must start');
    const config = JSON.parse(ready.value);
    if (memory) assert.equal(config.origin, 'https://127.0.0.1');
    else assert.match(config.origin, /^http:\/\/127\.0\.0\.1:\d+$/);
    console.log(`EDR_HTTP_TRANSPORT=${memory ? 'ISOLATED_HANDLER' : 'REAL_LOOPBACK_TCP'}`);
    context = await browser.newContext({ viewport: { width: 1440, height: 900 }, ...options.context });
    let serial = Promise.resolve();
    await context.route('**/*', route => {
      const requ = route.request(), url = new URL(requ.url());
      if (url.origin !== config.origin) return route.abort();
      if (!memory) return route.continue();
      const next = serial.then(async () => {
        child.stdin.write(JSON.stringify({ method: requ.method(), path: url.pathname + url.search,
          headers: await requ.allHeaders(), body: requ.postDataBuffer()?.toString('base64') || '' }) + '\n');
        const { value, done } = await lines.next();
        assert(!done, 'HTTP fixture closed before writing a response');
        const response = JSON.parse(value);
        return route.fulfill({ status: response.status, headers: response.headers, body: Buffer.from(response.body, 'base64') });
      });
      serial = next.catch(() => route.abort().catch(() => {}));
      return next;
    });
    const page = await context.newPage();
    if (options.now) await page.clock.setFixedTime(new Date(options.now));
    await page.goto(config.origin);
    await page.locator('#loginUsername').fill('fixture-admin');
    await page.locator('#loginPassword').fill(config.password);
    await page.locator('#loginForm button[type=submit]').click();
    await page.locator('#applicationShell').waitFor();
    if (!options.startModule) {
      const monitoring = page.waitForResponse(response => response.url().includes('/api/edr-monitoring?') && response.ok());
      await page.locator('#edrMonitoringNav').click();
      await monitoring;
      await openEdrFilterPanel(page);
    }
    await run(page, 'Basic ' + Buffer.from(`fixture-officer:${config.password}`).toString('base64'), config.sandbox);
  } finally {
    if (context) await context.close();
    child.stdin.end();
    const [code] = await exit;
    assert.equal(code, 0, 'Synthetic HTTP fixture must exit successfully');
  }
}

async function http(page, url, payload, officerAuth) {
  const response = await page.evaluate(async ({ url, payload, officerAuth }) => {
    const options = payload === undefined ? {} : { method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload) };
    if (officerAuth) {
      options.credentials = 'omit';
      options.headers.Authorization = officerAuth;
    }
    const result = await fetch(url, options);
    return { status: result.status, data: await result.json() };
  }, { url, payload, officerAuth });
  assert.equal(response.status, 200, JSON.stringify({ url, ...response }));
  return response.data;
}

async function runEdrClassification(browser, options = {}) {
  const root = options.root || path.resolve(__dirname, '..');
  const temp = fs.mkdtempSync(path.join(os.tmpdir(), 'pqm-classification-edr-'));
  const evidence = options.evidence || process.env.PQM_CLASSIFICATION_EVIDENCE;
  if (evidence) fs.mkdirSync(evidence, { recursive: true });
  const failures = [];
  function check(label, actual, expected) {
    try {
      assert.deepEqual(actual, expected);
    } catch {
      failures.push({ label, actual, expected });
    }
    console.log('EDR', JSON.stringify({ label, actual, expected }));
  }
  const codeList = rows => rows.map(row => row[0]).sort();
  const details = (page, code) => http(page, `/api/supplier-classifications/${encodeURIComponent(code)}`);
  const setManual = (page, auth, code, type, revision) => http(page, `/api/suppliers/${encodeURIComponent(code)}/classification`,
    { operation: 'set', expected_revision: revision, subject_type: type, residency: 'UA', confirm_replace: revision > 0 }, auth);
  const cancel = (page, auth, code, revision) => http(page, `/api/suppliers/${encodeURIComponent(code)}/classification`,
    { operation: 'cancel', expected_revision: revision }, auth);

  async function select(page, type) {
    const control = page.locator('#edrMonitoringType');
    const panel = page.locator('#edrMonitoringAdvanced');
    await openEdrFilterPanel(page);
    const toggle = '[data-edr-filter-section="entity_type"] .filter-accordion-toggle';
    const sectionToggle = page.locator(toggle);
    if (await sectionToggle.count()) {
      if (await sectionToggle.getAttribute('aria-expanded') !== 'true') await sectionToggle.click();
      await page.locator(toggle + '[aria-expanded="true"]').waitFor();
    }
    await control.waitFor({ state: 'visible' });

    const applied = await control.getAttribute('data-applied-filter-value');
    let apply;
    if (applied === null) {
      const unchanged = await control.inputValue() === type;
      apply = unchanged ? () => control.dispatchEvent('change') : () => control.selectOption(type);
    } else {
      await control.selectOption(type);
      apply = applied === type ? () => page.evaluate(() => loadEdrMonitoring())
        : () => page.locator('[data-edr-filter-apply="entity_type"]').click();
    }
    const [response] = await Promise.all([
      page.waitForResponse(response => {
        const url = new URL(response.url());
        return response.request().method() === 'GET' && url.pathname === '/api/edr-monitoring'
          && url.searchParams.get('entity_type') === type && response.ok();
      }),
      apply(),
    ]);
    const data = await response.json();
    await page.locator('#edrMonitoringBody tr').first().waitFor();
    await page.waitForFunction(expected => JSON.stringify([...document.querySelectorAll('#edrMonitoringBody tr[data-edr-code]')]
      .map(row => row.dataset.edrCode).sort()) === JSON.stringify(expected), data.items.map(row => row.supplier_code).sort());
    if (await panel.evaluate(element => element.open)) {
      const close = page.locator('#edrMonitoringClose');
      await (await close.isVisible() ? close : page.locator('#edrMonitoringFilterSummary')).click();
      assert.equal(await panel.evaluate(element => element.open), false);
    }
    return data;
  }

  async function readCsv(page, label, source, selected, expectedVersion = options.version) {
    const file = path.join(evidence || temp, `${label}.csv`);
    if (source) {
      const bytes = await page.evaluate(async ({ url, body }) => {
        const result = await fetch(url, body ? {
          method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body),
        } : undefined);
        if (!result.ok) throw Error(`${result.status} ${url}`);
        return [...new Uint8Array(await result.arrayBuffer())];
      }, typeof source === 'string' ? { url: source } : source);
      fs.writeFileSync(file, Buffer.from(bytes));
    } else {
      const downloadEvent = page.waitForEvent('download');
      const exportResponse = selected && page.waitForResponse(response => new URL(response.url()).pathname === '/api/supplier-edr-export')
        .then(async response => {
          if (!response.ok()) throw Error(`CSV HTTP ${response.status()} ${await response.text()}`);
          check(`${label} POST sent exact IDs`, response.request().postDataJSON().supplier_codes.sort(), [...selected].sort());
        });
      const [download] = await Promise.all([downloadEvent, exportResponse, page.locator('#edrMonitoringExport').click()]);
      await download.saveAs(file);
    }
    const [header, ...rows] = JSON.parse(execFileSync(PYTHON, ['-B', FIXTURE, '--decode-csv', file], { encoding: 'utf8' }));
    check(`${label} headers`, header, expectedVersion === 1 ? HEADERS.slice(0, 5) : expectedVersion === 10 ? [...HEADERS,'Повна назва з ЄДР','Скорочена назва з ЄДР'] : HEADERS);
    check(`${label} widths`, [...new Set(rows.map(row => row.length))], rows.length ? [header.length] : []);
    return rows;
  }

  async function cohort(page, label, type, codes, download = true) {
    const expected = [...codes].sort();
    const data = await select(page, type);
    const dom = await page.locator('#edrMonitoringBody tr[data-edr-code]').evaluateAll(rows => rows.map(row => row.dataset.edrCode).sort());
    check(`${label} API IDs`, data.items.map(row => row.supplier_code).sort(), expected);
    check(`${label} UI IDs`, dom, expected);
    check(`${label} total`, data.total, expected.length);
    check(`${label} KPI total`, Object.values(data.kpis).reduce((sum, value) => sum + value, 0), expected.length);
    if (!download) return;
    const rows = await readCsv(page, label);
    check(`${label} downloaded IDs`, codeList(rows), expected);
    if (evidence) await page.screenshot({ path: path.join(evidence, `${label}.png`) });
    return rows;
  }

  const v2 = options.version !== 1;
  const version = async (page, sandbox) => {
    if (!sandbox) {
      const picker=page.locator('#clarityCsvColumns');
      check('fresh Production CSV format',await picker.inputValue(),'8');
      assert(v2,'Legacy five-column UI is historical; its API remains covered explicitly');
    }
  };
  const exportUrl = (parameters = {}) => '/api/supplier-edr-export?' + new URLSearchParams({ view: 'edr_monitoring',
    csv_version: v2 ? '2' : '1', mode: 'filtered', type: 'ALL', ...parameters });

  async function checkVersionDefaults(page) {
    const endpoint = '/api/supplier-edr-export';
    const supplierCodes = [LEGAL, FOP, PASSPORT, SECOND_PASSPORT];
    const scope = { view: 'edr_monitoring', entity_type: FOP_TYPE };
    const routes = [
      ['filtered-get', false, extra => endpoint + '?' + new URLSearchParams({ ...scope, ...extra })],
      ['selected-get', true, extra => endpoint + '?' + new URLSearchParams({ ...scope, mode: 'selected', codes: supplierCodes.join(','), ...extra })],
      ['selected-post', true, extra => ({ url: endpoint, body: { ...scope, supplier_codes: supplierCodes, ...extra } })],
    ];
    for (const [label, selected, route] of routes) {
      const rows = await readCsv(page, `${label}-default`, route({}), null, 2);
      const explicit = await readCsv(page, `${label}-explicit-v2`, route({ csv_version: '2' }), null, 2);
      const legacy = await readCsv(page, `${label}-explicit-v1`, route({ csv_version: '1' }), null, 1);
      check(`${label} default exact IDs`, codeList(rows), [...supplierCodes].sort());
      check(`${label} legacy exact IDs`, codeList(legacy), [...supplierCodes].sort());
      check(`${label} default and explicit v2 same values`, rows, explicit);
      check(`${label} v2 verification date`, explicit.find(row => row[0] === LEGAL)?.[4],
        selected ? '2026-11-29 12:34:56+02:00' : '2026-11-29 00:00:00');
      check(`${label} v1 verification date`, legacy.find(row => row[0] === LEGAL)?.[4], '2026-11-29 00:00:00');
    }
    check('non-monitoring selected GET still defaults to v1', codeList(await readCsv(page, 'registry-get-default',
      endpoint + '?' + new URLSearchParams({ mode: 'selected', codes: LEGAL }), null, 1)), [LEGAL]);
    check('non-monitoring selected POST still defaults to v1', codeList(await readCsv(page, 'registry-post-default',
      { url: endpoint, body: { supplier_codes: [LEGAL] } }, null, 1)), [LEGAL]);

    const picker = page.locator('#clarityCsvColumns');
    check('legacy UI picker retained hidden; legacy API checked above', await page.locator('#edrMonitoringCsvVersion').isHidden(), true);
    let eight;
    for (const columns of ['8','10']) {
      await picker.selectOption(columns);
      const href = new URL(await page.locator('#edrMonitoringExport').getAttribute('href'),page.url());
      check('UI uses canonical v2 base '+columns,href.searchParams.get('csv_version'),'2');
      check('UI requested width '+columns,href.searchParams.get('columns') || '8',columns);
      const rows=await readCsv(page,'filtered-ui-'+columns,null,null,columns==='10'?10:2);
      check('filtered UI exact IDs '+columns,codeList(rows),[...supplierCodes].sort());
      if(columns==='8')eight=rows;else check('ten columns preserve all original eight values',rows.map(r=>r.slice(0,8)),eight);
      const checkbox=page.locator(`#edrMonitoringBody [data-edr-code="${LEGAL}"] input`);
      await checkbox.check();
      check('selected UI exact ID '+columns,codeList(await readCsv(page,'selected-ui-'+columns,null,[LEGAL],columns==='10'?10:2)),[LEGAL]);
      await checkbox.uncheck();
    }
    await picker.selectOption('8');
  }

  try {
    await withFixture(browser, root, temp, 'start', async (page, auth, sandbox) => {
      await version(page, sandbox);
      for (const [code, type] of [[LEGAL, LEGAL_TYPE], [PASSPORT, LEGAL_TYPE], [SECOND_PASSPORT, FOP_TYPE], [FOP, FOP_TYPE], ...UNKNOWN.map(code => [code, 'unknown'])]) {
        check(`${code} initial effective type`, (await details(page, code)).effective.subject_type, type);
      }
      const original = await cohort(page, 'automatic-legal', LEGAL_TYPE, [LEGAL, PASSPORT]);
      const legalRow = original.find(row => row[0] === LEGAL);
      assert(legalRow, 'Leading-zero legal supplier must be in the CSV');
      check('filtered legal name and manager', [legalRow[1], legalRow[3]], ['Тест, legal', 'Іван Тест']);
      if (v2) {
        check('filtered date fields', [legalRow[4], legalRow[6], legalRow[7]],
          [sandbox ? '2026-11-29 12:34:56.000+02:00' : '2026-11-29 00:00:00', '2026-11-28', 'Тестова УО']);
      }
      await page.locator(`#edrMonitoringBody [data-edr-code="${LEGAL}"] input`).check();
      const selectedLegal = await readCsv(page, 'selected-leading-zero', null, [LEGAL]);
      check('selected leading-zero identity and dates', selectedLegal.map(row => [row[0], row[4], ...(v2 ? row.slice(6) : [])]),
        [[LEGAL, v2 ? '2026-11-29 12:34:56+02:00' : '2026-11-29 00:00:00', ...(v2 ? ['2026-11-28', 'Тестова УО'] : [])]]);
      await page.locator(`#edrMonitoringBody [data-edr-code="${LEGAL}"] input`).uncheck();
      await cohort(page, 'automatic-fop', FOP_TYPE, [FOP, SECOND_PASSPORT]);
      await cohort(page, 'untyped-includes-unknown', '', [LEGAL, PASSPORT, SECOND_PASSPORT, FOP, ...UNKNOWN]);
      const checkbox = code => page.locator(`#edrMonitoringBody [data-edr-code="${code}"] input`);
      await checkbox(PASSPORT).check();
      check('individually selected first passport', codeList(await readCsv(page, 'selected-passport-first', null, [PASSPORT])), [PASSPORT]);
      await checkbox(PASSPORT).uncheck();
      await checkbox(SECOND_PASSPORT).check();
      check('individually selected second passport', codeList(await readCsv(page, 'selected-passport-second', null, [SECOND_PASSPORT])), [SECOND_PASSPORT]);
      await checkbox(PASSPORT).check();
      const passports = await readCsv(page, 'selected-passports-both', null, [PASSPORT, SECOND_PASSPORT]);
      check('both selected passports with equal digits', codeList(passports), [PASSPORT, SECOND_PASSPORT].sort());
      check('passport names do not cross identities', passports.map(row => row.slice(0, 2)),
        [[SECOND_PASSPORT, 'Тест, second-passport'], [PASSPORT, 'Тест, passport']]);
      await checkbox(PASSPORT).uncheck();
      await checkbox(SECOND_PASSPORT).uncheck();
      await setManual(page, auth, PASSPORT, FOP_TYPE, 0);
      await setManual(page, auth, LEGAL, FOP_TYPE, 0);
      check('passport override accepted', (await details(page, PASSPORT)).effective.subject_type, FOP_TYPE);
      await cohort(page, 'manual-legal-now-empty', LEGAL_TYPE, []);
      await cohort(page, 'manual-fop', FOP_TYPE, [LEGAL, PASSPORT, SECOND_PASSPORT, FOP]);
      if (!sandbox && v2) await checkVersionDefaults(page);
      const bulk = '/api/supplier-classifications/bulk/';
      const proposal = { subject_type: LEGAL_TYPE, residency: 'UA' };
      const preview = await http(page, bulk + 'preview', { supplier_codes: [FOP, UNKNOWN[0]], ...proposal }, auth);
      const decisions = preview.items.map(({ supplier_code, expected_revision }) => ({ supplier_code, expected_revision, ...proposal }));
      check('bulk preview identities', decisions.map(row => row.supplier_code).sort(), [FOP, UNKNOWN[0]].sort());
      check('bulk applied', (await http(page, bulk + 'apply', { decisions }, auth)).changed_count, 2);
      await cohort(page, 'bulk-legal', LEGAL_TYPE, [FOP, UNKNOWN[0]]);
      await cohort(page, 'bulk-fop', FOP_TYPE, [LEGAL, PASSPORT, SECOND_PASSPORT]);
      await setManual(page, auth, LEGAL, LEGAL_TYPE, 1);
      await cohort(page, 'after-manual-change', LEGAL_TYPE, [LEGAL, FOP, UNKNOWN[0]]);
      await cancel(page, auth, LEGAL, 2);
      await cancel(page, auth, UNKNOWN[0], 1);
      check('single set/change/cancel history', (await details(page, LEGAL)).history.map(row => row.action), ['cancel', 'change', 'set']);
      check('unknown restored by cancel', (await details(page, UNKNOWN[0])).effective.subject_type, 'unknown');
      await cohort(page, 'after-change-and-cancel', LEGAL_TYPE, [LEGAL, FOP]);
      const combined = { entity_type: LEGAL_TYPE, edr_names: 'missing_any', search: LEGAL,
        application_from: '2026-11-28', application_to: '2026-11-28' };
      const filtered = await http(page, '/api/edr-monitoring?' + new URLSearchParams(combined));
      check('combined type, name, search and date filters', filtered.items.map(row => row.supplier_code), [LEGAL]);
      check('combined filtered HTTP CSV exact IDs', codeList(await readCsv(page, 'combined-filtered', exportUrl(combined))), [LEGAL]);
      if (!options.audit) {
        const paged = await http(page, '/api/edr-monitoring?entity_type=legal_entity&page=2&size=10');
        check('full scope beyond the visible page', { ids: paged.items.map(row => row.supplier_code), total: paged.total }, { ids: [], total: 2 });
        check('typed full CSV ignores pagination', codeList(await readCsv(page, 'typed-full-legal', exportUrl({ type: 'ЮО', page: '2', size: '10' }))), [LEGAL, FOP].sort());
        check('typed and explicit filters intersect', codeList(await readCsv(page, 'typed-conflicting', exportUrl({ type: 'ЮО', entity_type: FOP_TYPE }))), []);
        check('selected GET scope uses effective type and preserves identity', codeList(await readCsv(page, 'typed-selected-fop', exportUrl({
          type: 'ФОП', mode: 'selected', codes: `${LEGAL},${PASSPORT}` }))), [PASSPORT]);
        await select(page, FOP_TYPE);
        await page.locator(`#edrMonitoringBody [data-edr-code="${PASSPORT}"] input`).check();
        await select(page, LEGAL_TYPE);
        check('stale passport selection excluded from legal CSV', codeList(await readCsv(page, 'stale-selected-legal', null, [PASSPORT])), []);
        await select(page, FOP_TYPE);
        check('same passport selection present in FOP CSV', codeList(await readCsv(page, 'retained-selected-fop', null, [PASSPORT])), [PASSPORT]);
      }
    });
    await withFixture(browser, root, temp, 'restart', async (page, _auth, sandbox) => {
      await version(page, sandbox);
      check('persisted passport manual type', (await details(page, PASSPORT)).manual.subject_type, FOP_TYPE);
      check('persisted reverse manual type', (await details(page, FOP)).manual.subject_type, LEGAL_TYPE);
      await cohort(page, 'restart-legal', LEGAL_TYPE, [LEGAL, FOP]);
      await cohort(page, 'restart-fop', FOP_TYPE, [PASSPORT, SECOND_PASSPORT]);
    });
    console.log('EDR_CLASSIFICATION_RESULT=' + JSON.stringify({ mismatchCount: failures.length, failures }));
    assert.equal(failures.length, 0, 'EDR list, effective classification and actual CSV downloads must agree');
  } finally {
    if (path.dirname(temp) === path.resolve(os.tmpdir()) && path.basename(temp).startsWith('pqm-classification-edr-')) {
      fs.rmSync(temp, { recursive: true, force: true });
    }
  }
}

module.exports = runEdrClassification;
module.exports.withFixture = withFixture;

if (require.main === module) {
  const { chromium } = require('playwright');
  (async () => {
    const browser = await chromium.launch({ executablePath: process.env.PQM_CHROMIUM_EXECUTABLE });
    try {
      const [root, evidence, version] = process.argv.slice(2);
      await runEdrClassification(browser, { root, evidence, version: Number(version || 2), audit: !!root });
    } finally {
      await browser.close();
    }
  })().catch(error => { console.error(error); process.exitCode = 1; });
}
