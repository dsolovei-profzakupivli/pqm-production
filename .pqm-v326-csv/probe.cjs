const assert = require('node:assert/strict');
const { once } = require('node:events');
const fs = require('node:fs');
const path = require('node:path');
const { createInterface } = require('node:readline');
const { execFileSync, spawn } = require('node:child_process');
const { chromium } = require('playwright');

const [root, output] = process.argv.slice(2).map(value => path.resolve(value));
fs.mkdirSync(output, { recursive: true });
const python = process.env.PQM_PYTHON;
const tcp = process.env.PQM_CSV_TCP === '1';
const fixture = spawn(python, ['-B', '-u', path.join(__dirname, 'browser-fixture.py')],
  { cwd: root, stdio: ['pipe', 'pipe', 'inherit'] });
const fixtureExit = once(fixture, 'close');
const lines = createInterface({ input: fixture.stdout })[Symbol.asyncIterator]();
const checks = [];
const api = '/api/supplier-edr-export';
const passports = ['РР000001', 'АА000001'];
const leading = '00000012', fop = '0012345678', legal = '12345678';
const names = { 'РР000001': 'Passport, manual', 'АА000001': 'Passport, auto', '00000012': 'Leading-zero legal',
  '0012345678': 'Regular FOP', '12345678': 'Regular legal', '000001': 'Unclassified numeric suffix' };
const headers = ['Код ЄДРПОУ', 'Стара Назва', 'Старий Статус', 'Старий ПІБ Керівника',
  'Фактична дата перевірки ЄДР', 'Статус Prozorro', 'Дата останньої заявки', 'УО'];

function check(label, actual, expected) {
  let pass = true;
  try { assert.deepEqual(actual, expected); } catch { pass = false; }
  checks.push({ label, actual, expected, pass });
  console.log(JSON.stringify(checks.at(-1)));
}

function validateCsv(filename, codes) {
  const [header, ...rows] = JSON.parse(execFileSync(python, ['-B', '-c', [
    'import csv,io,json,sys', 'from pathlib import Path', 'raw=Path(sys.argv[1]).read_bytes()',
    `assert raw.startswith(b'\\xef\\xbb\\xbf') and raw.endswith(b'\\r\\n') and b'\\n' not in raw.replace(b'\\r\\n',b'')`,
    `print(json.dumps(list(csv.reader(io.StringIO(raw.decode('utf-8-sig'),newline=''),strict=True))))`,
  ].join('\n'), filename], { encoding: 'utf8' }));
  const label = path.basename(filename, '.csv');
  check(`${label} header`, header, headers);
  check(`${label} eight fields per row`, rows.every(row => row.length === 8), true);
  check(`${label} exact IDs and names`, rows.map(row => row.slice(0, 2)), [...codes].sort().map(code => [code, names[code]]));
}

async function run() {
  let browser;
  try {
    const { value } = await lines.next();
    const config = JSON.parse(value);
    browser = await chromium.launch({ executablePath: process.env.PQM_CHROMIUM_EXECUTABLE });
    const transport = tcp ? 'real loopback TCP' : 'isolated HTTP Handler';
    console.log(`Chrome ${browser.version()} via ${transport}`);
    const context = await browser.newContext({ viewport: { width: 1440, height: 900 } });
    let serial = Promise.resolve();
    await context.route('**/*', route => {
      const request = route.request(), url = new URL(request.url());
      if (url.origin !== config.url) return route.abort();
      if (tcp) return route.continue();
      const result = serial.then(async () => {
        fixture.stdin.write(JSON.stringify({ method: request.method(), path: url.pathname + url.search,
          headers: await request.allHeaders(), body: request.postDataBuffer()?.toString('base64') || '' }) + '\n');
        const { value } = await lines.next(), response = JSON.parse(value);
        assert(!response.error, response.error);
        return route.fulfill({ status: response.status, headers: response.headers, body: Buffer.from(response.body, 'base64') });
      });
      serial = result.catch(() => route.abort().catch(() => {}));
      return result;
    });
    const page = await context.newPage();
    await page.goto(config.url);
    await page.locator('#loginUsername').fill('sandbox.admin');
    await page.locator('#loginPassword').fill(config.password);
    await page.locator('#loginForm button[type=submit]').click();
    await page.locator('#applicationShell').waitFor();
    await page.locator('#edrMonitoringNav').click();
    await page.locator(`#edrMonitoringBody [data-edr-code="${leading}"] input`).waitFor();

    async function selectType(type, codes) {
      const panel = page.locator('#edrMonitoringAdvanced'), summary = page.locator('#edrMonitoringFilterSummary');
      if (!(await panel.evaluate(el => el.open))) await summary.click();
      const control = page.locator('#edrMonitoringType');
      if (!(await control.isVisible())) await page.locator('[data-edr-filter-section="entity_type"] .filter-accordion-toggle').click();
      const response = page.waitForResponse(res => new URL(res.url()).pathname === '/api/edr-monitoring'
        && new URL(res.url()).searchParams.get('entity_type') === type && res.ok());
      if ((await control.inputValue()) === type) await control.dispatchEvent('change');
      else await control.selectOption(type);
      const listing = await (await response).json();
      check(`list ${type || 'all'} exact IDs`, listing.items.map(row => row.supplier_code).sort(), [...codes].sort());
      await page.waitForFunction(expected => JSON.stringify([...document.querySelectorAll('#edrMonitoringBody tr[data-edr-code]')]
        .map(row => row.dataset.edrCode).sort()) === JSON.stringify(expected), [...codes].sort());
      if (await panel.evaluate(el => el.open)) await summary.click();
    }

    async function download(label, codes, selected = false) {
      const waiting = [page.waitForEvent('download')];
      if (selected) waiting.push(page.waitForResponse(res => new URL(res.url()).pathname === api && res.request().method() === 'POST')
        .then(response => {
          check(`${label} HTTP`, response.status(), 200);
          check(`${label} POST exact IDs`, response.request().postDataJSON().supplier_codes.sort(), [...codes].sort());
        }));
      waiting.push(page.locator('#edrMonitoringExport').click());
      const [file] = await Promise.all(waiting);
      const filename = path.join(output, `${label}.csv`);
      await file.saveAs(filename);
      validateCsv(filename, codes);
    }

    await selectType('legal_entity', [leading, legal]);
    await download('filtered-legal', [leading, legal]);
    await selectType('individual_entrepreneur', [fop, ...passports]);
    await download('filtered-fop', [fop, ...passports]);
    await selectType('', Object.keys(names));
    await download('filtered-all', Object.keys(names));
    const selected = [ ['passport-manual', [passports[0]]], ['passport-auto', [passports[1]]],
      ['passports-both', passports], ['leading-zero', [leading]], ['regular-fop-and-legal', [fop, legal]],
      ['mixed-selection', [...passports, leading, fop, legal]] ];
    for (const [label, codes] of selected) {
      const box = code => page.locator(`#edrMonitoringBody [data-edr-code="${code}"] input`);
      for (const code of codes) await box(code).check();
      if (label === 'passports-both') await page.screenshot({ path: path.join(output, 'selected-passports.png') });
      await download(`selected-${label}`, codes, true);
      for (const code of codes) await box(code).uncheck();
      const url = api + '?' + new URLSearchParams({ view: 'edr_monitoring', mode: 'selected', codes: codes.join(',') });
      const response = await page.evaluate(async url => {
        const res = await fetch(url);
        return { status: res.status, raw: [...new Uint8Array(await res.arrayBuffer())] };
      }, url);
      check(`get-${label} HTTP`, response.status, 200);
      const filename = path.join(output, `get-${label}.csv`);
      fs.writeFileSync(filename, Buffer.from(response.raw));
      validateCsv(filename, codes);
    }
    const fail = checks.filter(check => !check.pass).length;
    fs.writeFileSync(path.join(output, 'results.json'), JSON.stringify({ pass: checks.length - fail, fail, checks }, null, 2) + '\n');
    process.exitCode = fail ? 1 : 0;
  } finally {
    if (browser) await browser.close();
    fixture.stdin.end();
    const [code] = await fixtureExit;
    assert.equal(code, 0, 'Fixture exit');
  }
}

run().catch(error => { console.error(error); process.exitCode = 1; });
