const assert = require('node:assert/strict');
const path = require('node:path');
const fs = require('node:fs');
const { spawn } = require('node:child_process');
const { createInterface } = require('node:readline');
const { chromium } = require('playwright');

const fixture = spawn(process.env.PQM_PYTHON || 'python3', ['-B', '-u',
  path.join(__dirname, 'test_production_supplier_classification.py'), '--browser-fixture'],
{ cwd: path.resolve(__dirname, '..'), stdio: ['pipe', 'pipe', 'inherit'] });
const lines = createInterface({ input: fixture.stdout })[Symbol.asyncIterator]();
let serial = Promise.resolve();
const log = console.log;
const LEGAL = '01234567';
const FOP = '0123456789';

async function jsonResult(page, method, url) {
  return page.evaluate(async ({ method, url }) => {
    const response = await fetch(url, { method });
    if (!response.ok) throw Error(`${response.status} ${url}`);
    return response.json();
  }, { method, url });
}

(async () => {
  const {value} = await lines.next();
  const config = JSON.parse(value);
  const options = process.env.PQM_CHROMIUM_EXECUTABLE ? { executablePath: process.env.PQM_CHROMIUM_EXECUTABLE } : {};
  const browser = await chromium.launch(options);
  try {
    const context = await browser.newContext({ viewport: { width: 1440, height: 900 } });
    await context.route('**/*', route => {
      const req = route.request(), url = new URL(req.url());
      if (url.origin !== config.origin) return route.abort();
      const next = serial.then(async () => {
        fixture.stdin.write(JSON.stringify({ method: req.method(), path: url.pathname + url.search,
          headers: await req.allHeaders(), body: req.postDataBuffer()?.toString('base64') || '' }) + '\n');
        const {value} = await lines.next(), response = JSON.parse(value);
        if (response.error) throw Error(response.error);
        return route.fulfill({ status: response.status, headers: response.headers, body: Buffer.from(response.body,'base64') });
      });
      serial = next.catch(error => { console.error(error); process.exitCode = 1; return route.abort(); });
      return serial;
    });
    const page = await context.newPage();
    const errors = [];
    page.on('pageerror', error => errors.push(error.message));
    await page.goto(config.origin);
    await page.locator('#loginUsername').fill('fixture-officer');
    await page.locator('#loginPassword').fill(config.password);
    await page.locator('#loginForm button[type=submit]').click();
    await page.locator('#applicationShell').waitFor();
    const dialog = page.locator('#supplierClassificationDialog');
    const selectType = async type => {
      const filter = page.locator('#applicationEntityTypeFilter');
      const section = page.locator('#applicationFilterPanel [data-application-filter-section="entity_type"]');
      const panel = page.locator('#applicationFilters');
      if (!(await panel.evaluate(element => element.open))) await page.locator('#applicationFiltersSummary').click();
      if (!(await filter.isVisible())) await section.locator('.filter-accordion-toggle').click();
      await filter.selectOption(type);
      const request = page.waitForResponse(response=>response.url().includes('/api/applications?') && response.url().includes('entity_type='+type) && response.ok());
      await section.locator('[data-application-filter-apply]').click();
      await request;
      await page.locator('#applicationFilterClose').click();
    };
    const progress = await jsonResult(page, 'GET', '/api/uo-work-queue?summary=review-progress&group_by=protocol_officer');
    const cohort = progress.items.find(row => row.protocol_card_officer_key === 'name:уо окремо');
    assert.equal(cohort.total, 1);
    const scope = new URLSearchParams({ protocol_card_officer_key: cohort.protocol_card_officer_key, actual_status: '1' });
    for (const theme of ['light', 'dark']) {
      await page.goto(config.origin + '/?' + scope);
      await page.locator('#applicationShell').waitFor();
      await page.evaluate(theme => PqmThemeUI.apply(theme), theme);
      await page.waitForFunction(() => [...document.querySelectorAll('#applicationsTable tbody tr[data-id]')]
        .map(row => row.dataset.id).join(',') === 'legal');
      const selection = await jsonResult(page, 'GET', '/api/applications/selection?' + scope);
      const kpi = await jsonResult(page, 'GET', '/api/stats?' + scope);
      assert.deepEqual(selection.items.map(row => row.id), ['legal']);
      assert.equal(kpi.applications, 1);
      await page.reload();
      await page.waitForFunction(() => [...document.querySelectorAll('#applicationsTable tbody tr[data-id]')]
        .map(row => row.dataset.id).join(',') === 'legal');
      log('PASS protocol card key and Registry exact IDs', theme);
    }
    await page.goto(config.origin + '/?protocol_card_officer_key=&actual_status=');
    await page.locator('#applicationShell').waitFor();
    await selectType('individual_entrepreneur');
    await page.waitForFunction(() => [...document.querySelectorAll('#applicationsTable tbody tr[data-id]')]
      .map(row => row.dataset.id).join(',') === 'fop');
    await page.reload();
    await page.locator('#applicationShell').waitFor();
    assert.equal(await page.locator('#applicationEntityTypeFilter').inputValue(), 'individual_entrepreneur');
    await page.evaluate(() => { document.querySelector('#suppliersNav').click(); });
    const single = page.locator(`#supplierRegistryBody [data-supplier-code="${LEGAL}"] .supplier-classification-action`);
    await single.click();
    await dialog.locator('[name="subject"]').waitFor();
    let light;
    for (const theme of ['light','dark']) {
      await page.evaluate(theme=>PqmThemeUI.apply(theme),theme);
      const snapshot = await dialog.evaluate(el=>{
        const select=el.querySelector('select'), style=getComputedStyle(select), modal=getComputedStyle(el);
        return { theme:document.documentElement.dataset.theme, field:style.backgroundColor,
          text:style.color, dialog:modal.backgroundColor, width:el.getBoundingClientRect().width };
      });
      assert.equal(snapshot.theme,theme);
      assert(snapshot.width>300);
      if (theme==='light') light=snapshot;
      else { assert.notEqual(snapshot.field,light.field);assert.notEqual(snapshot.dialog,light.dialog);assert.notEqual(snapshot.text,light.text); }
      log('THEME',snapshot);
      if(process.env.PQM_CLASSIFICATION_EVIDENCE){
        fs.mkdirSync(process.env.PQM_CLASSIFICATION_EVIDENCE,{recursive:true});
        await page.screenshot({path:path.join(process.env.PQM_CLASSIFICATION_EVIDENCE,`${theme}-single.png`)});
      }
    }
    await dialog.locator('[name="subject"]').selectOption('individual_entrepreneur');
    await Promise.all([page.waitForResponse(response=>response.url().endsWith('/classification') && response.ok()),
      dialog.locator('#supplierClassificationSave').click()]);
    await dialog.waitFor({state:'hidden'});
    const selection = await jsonResult(page,'GET','/api/applications/selection?entity_type=individual_entrepreneur');
    assert.deepEqual(selection.items.map(row=>row.id).sort(),['fop','legal']);
    await single.click();
    await dialog.getByText('Історія рішень',{exact:false}).waitFor();
    page.once('dialog', prompt=>prompt.accept());
    await Promise.all([page.waitForResponse(response=>response.url().endsWith('/classification') && response.ok()),
      dialog.locator('#supplierClassificationCancel').click()]);
    await dialog.waitFor({state:'hidden'});
    assert.equal((await jsonResult(page,'GET',`/api/supplier-classifications/${LEGAL}`)).manual,null);
    log('PASS Registry type, persist on reload, shared cohort after manual decision, history, cancel');

    const select = code => page.locator(`#supplierRegistryBody [data-supplier-code="${code}"] input.supplier-registry-check`);
    await select(LEGAL).check();
    await select(FOP).check();
    await page.locator('#supplierRegistryClassificationBulkOpen').click();
    await dialog.locator('[name="subject"]').selectOption('legal_entity');
    await dialog.locator('#supplierClassificationPreview').click();
    await dialog.locator('.supplier-classification-preview li').first().waitFor();
    assert.equal(await dialog.locator('.supplier-classification-preview li').count(),2);
    await dialog.locator('#supplierClassificationSave').click();
    await dialog.waitFor({state:'hidden'});
    assert.equal((await jsonResult(page,'GET',`/api/supplier-classifications/${FOP}`)).manual.subject_type,'legal_entity');
    await page.locator('#supplierRegistryClassificationBulkOpen').click();
    await dialog.locator('[name="operation"]').selectOption('cancel');
    await dialog.locator('#supplierClassificationPreview').click();
    await dialog.locator('[name="confirm"]').check();
    await dialog.locator('#supplierClassificationSave').click();
    await dialog.waitFor({state:'hidden'});
    assert.equal((await jsonResult(page,'GET',`/api/supplier-classifications/${FOP}`)).manual,null);
    await page.evaluate(() => { document.querySelector('#edrMonitoringNav').click(); });
    await page.locator(`#edrMonitoringBody [data-edr-code="${LEGAL}"] input.edr-monitoring-check`).check();
    await page.locator('#supplierClassificationBulkOpen').click();
    await dialog.locator('#supplierClassificationPreview').click();
    await dialog.locator('.supplier-classification-preview li').first().waitFor();
    assert.equal(await dialog.locator('.supplier-classification-preview li').count(),1);
    await dialog.getByRole('button', {name:'Закрити',exact:true}).last().click();
    assert.deepEqual(errors,[]);
    log('PASS Bulk preview, apply, confirmed cancellation and browser page errors');
    await require('./production_supplier_classification_edr_v329_browser.cjs')(browser);
  } finally { await browser.close(); }
})().catch(error=>{console.error(error);process.exitCode=1;})
  .finally(()=>{fixture.stdin.end();fixture.kill();});
