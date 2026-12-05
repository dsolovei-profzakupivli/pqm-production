'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const { chromium } = require('playwright');
const root = path.resolve(__dirname,'..');
const { withFixture } = require(path.join(root,'validation','production_supplier_classification_edr_browser.cjs'));
const identities = [['РР000001','passport'], ['АА000001','second-passport'], ['000001','same-digits']];
const legal = 'legal_entity', fop = 'individual_entrepreneur';
const log = (check, facts) => console.log('AUDIT '+JSON.stringify({check,...facts}));
const watch = (page, endpoint, match = () => true) => page.waitForResponse(r => {
  const url = new URL(r.url());
  return url.pathname === endpoint && match(url.searchParams);
}, { timeout: 10000 });

async function request(page, route) {
  return page.evaluate(async route => {
    const r = await fetch(route);
    return { status:r.status, body:await r.json() };
  }, route);
}

async function clickResponse(page, selector, endpoint, match) {
  const [response] = await Promise.all([watch(page, endpoint, match), page.locator(selector).click()]);
  assert.equal(response.status(),200, response.url());
  return response.json();
}

async function fromRegistry(page) {
  await page.waitForFunction(() => document.querySelectorAll('#applicationsTable tbody tr[data-id]').length===7);
  for (const [code,id] of identities) {
    const row = '#applicationsTable tbody tr[data-id="'+id+'"]';
    const details = await clickResponse(page, row+' .supplier-history-open','/api/application-history',
      p=>p.get('code')===code && p.get('code_exact')==='1');
    assert.deepEqual(details.items.map(x=>x.id),[id]);
    const profile = await clickResponse(page,'#historySupplierCard','/api/supplier-profile/'+encodeURIComponent(code));
    assert.equal(profile.code,code);
    assert.equal(profile.contacts.current.submission_id,id);
    await page.locator('#supplierAllApplications').waitFor();
    const [history] = await Promise.all([
      watch(page,'/api/application-history',p=>p.get('code')===code&&p.get('code_exact')==='1'),
      page.keyboard.press('Escape'),
    ]);
    assert.deepEqual((await history.json()).items.map(x=>x.id),[id]);
    await page.locator('#historySupplierCard').click();
    const drilldown = await clickResponse(page,'#supplierAllApplications','/api/application-history',
      p=>p.get('code')===code&&p.get('code_exact')==='1');
    assert.deepEqual(drilldown.items.map(row=>row.id),[id]);
    await page.waitForFunction(() => !document.querySelector('#pqmBack').disabled);
    log('registry-history-card-back',{code,id});
    await clickResponse(page,'#applicationsNav','/api/applications');
  }
  await clickResponse(page,'#historyNav','/api/application-history');
  const field = page.locator('#historyFilters [data-history=code]');
  for (const [code,id] of [...identities,['00000012','legal']]) {
    for (const extra of [{}, {code_exact:'1'}]) {
      const result = await request(page,'/api/application-history?'+new URLSearchParams({code,...extra}));
      assert.equal(result.status,200);
      const expected = extra.code_exact || id==='legal' ? [id] : identities.map(([,itemId])=>itemId);
      assert.deepEqual(result.body.items.map(row => row.id).sort(),expected.sort());
    }
    const [response] = await Promise.all([
      watch(page,'/api/application-history',p=>p.get('code')===code&&p.get('code_exact')==='1'),
      field.fill(code),
    ]);
    assert.deepEqual((await response.json()).items.map(row=>[row.supplier_code,row.id]),[[code,id]]);
  }
  const absent = await request(page,'/api/application-history?code=12');
  assert.deepEqual(absent.body.items,[]);
  const [general] = await Promise.all([
    watch(page,'/api/application-history',p=>p.get('search')==='000001'&&!p.get('code')),
    page.evaluate(()=>{
      document.querySelector('[data-history=code]').value='';
      const input=document.querySelector('[data-history=search]');
      input.value='000001';
      input.dispatchEvent(new Event('input',{bubbles:true}));
    }),
  ]);
  assert.deepEqual((await general.json()).items.map(row=>row.id).sort(),['legal','passport','same-digits','second-passport']);
  log('history exact identities and general search',{identities,additional:'00000012'});
}


const filter = {
  panel:'#edrMonitoringAdvanced',
  summary:'#edrMonitoringFilterSummary',
  control:'#edrMonitoringType',
  toggle:'[data-edr-filter-section="entity_type"] .filter-accordion-toggle',
  sectionApply:'[data-edr-filter-apply="entity_type"]',
  close:'#edrMonitoringClose',
};
const ids = page => page.locator('#edrMonitoringBody [data-edr-code]').evaluateAll(rows=>rows.map(r=>r.dataset.edrCode).sort());
const expectedLegal=['00000012','РР000001'];
const expectedFop=['0012345678','АА000001'];

async function waitRows(page, expected) {
  await page.waitForFunction(expected => {
    const rows=[...document.querySelectorAll('#edrMonitoringBody [data-edr-code]')].map(e=>e.dataset.edrCode).sort();
    return JSON.stringify(rows)===JSON.stringify(expected);
  },expected);
}

async function openEdrFilterSection(page, toggleSelector) {
  const openPanel=page.locator(filter.panel+'[open]');
  if(!await openPanel.count())await page.locator(filter.summary).click();
  await openPanel.waitFor();
  await page.locator(filter.summary+'[aria-expanded="true"]').waitFor();
  const toggle=page.locator(toggleSelector);
  if(await toggle.getAttribute('aria-expanded')!=='true')await toggle.click();
  await page.locator(toggleSelector+'[aria-expanded="true"]').waitFor();
}

async function openType(page) {
  await openEdrFilterSection(page,filter.toggle);
  await page.locator(filter.control).waitFor();
}

const cohorts = [
  [legal,'ЮО та інші',expectedLegal],
  [fop,'ФОП',expectedFop],
  ['foreign_legal_entity','Нерезидент',['PL000042']],
  ['unknown','Потребує перевірки',['000001','КК000099']],
  ['','Усі',['00000012','000001','0012345678','PL000042','АА000001','КК000099','РР000001']],
];

async function setType(page, value, expected) {
  await openType(page);
  const applied=await page.locator(filter.control).getAttribute('data-applied-filter-value');
  await page.locator(filter.control).selectOption(value);
  let data;
  if(applied===value){
    await page.locator(filter.close).click();
    data=await clickResponse(page,'#edrMonitoringNav','/api/edr-monitoring',p=>(p.get('entity_type')||'')===value);
  }else{
    data=await clickResponse(page,filter.sectionApply,'/api/edr-monitoring',p=>(p.get('entity_type')||'')===value);
    await page.locator(filter.close).click();
  }
  await waitRows(page,expected);
  return data;
}

async function downloadCodes(page, applied, scope, selected) {
  const [download,response]=await Promise.all([
    page.waitForEvent('download'),
    watch(page,'/api/supplier-edr-export'),
    page.locator('#edrMonitoringExport').click(),
  ]);
  assert(response.ok());
  const req=response.request();
  if(selected){
    assert.equal(req.method(),'POST');
    assert.deepEqual(req.postDataJSON().supplier_codes,selected);
    assert.equal(req.postDataJSON().entity_type,applied);
  }else{
    assert.equal(req.method(),'GET');
    const query=new URL(req.url()).searchParams;
    for(const [key,value] of scope)if(!['page','size'].includes(key))assert.equal(query.get(key)||'',value,key);
  }
  return fs.readFileSync(await download.path(),'utf8').trimEnd().split(/\r?\n/).slice(1)
    .map(line=>line.split(',')[0].replace(/^"|"$/g,'')).sort();
}

async function edrBack(page, applied, label, expected, hasDraft) {
  const opposite=applied===fop ? cohorts[0] : cohorts[1];
  const data=await setType(page,applied,expected);
  const draft=hasDraft?opposite[0]:applied;
  const selected=hasDraft&&applied===legal?['РР000001']:null;
  const rowCheck=code=>page.locator('#edrMonitoringBody [data-edr-code="'+code+'"] input[type=checkbox]');
  if(selected)await rowCheck(selected[0]).check();
  if(hasDraft){
    await openType(page);
    const sent=[];
    const observe=req=>{if(new URL(req.url()).pathname==='/api/edr-monitoring')sent.push(req.url());};
    page.on('request',observe);
    await page.locator(filter.control).selectOption(draft);
    await page.locator(filter.close).click();
    assert.deepEqual(sent,[]);
    page.off('request',observe);
  }
  await clickResponse(page,'#historyNav','/api/application-history');
  await clickResponse(page,'#edrMonitoringNav','/api/edr-monitoring');
  await setType(page,opposite[0],opposite[2]);
  if(selected)await rowCheck('АА000001').check();

  await clickResponse(page,'#pqmBack','/api/application-history');
  await page.locator('#pqmBack:not(:disabled)').waitFor();
  const [response] = await Promise.all([
    watch(page,'/api/edr-monitoring',p=>(p.get('entity_type')||'')===applied),
    hasDraft?page.locator('#pqmBack').click():page.goBack(),
  ]);
  assert(response.ok());
  const result=await response.json(),scope=new URL(response.url()).searchParams;
  assert.equal(result.total,expected.length);
  assert.deepEqual(result.kpis,data.kpis);
  assert.deepEqual(result.items.map(row=>row.supplier_code).sort(),expected);
  await waitRows(page,expected);
  await page.locator('#pqmBack:not(:disabled)').waitFor();
  const state=await page.locator('[data-edr-filter-section="entity_type"]').evaluate(node=>{
    const select=node.querySelector('select');
    return {applied:select.dataset.appliedFilterValue,draft:select.value,
      active:node.classList.contains('filter-active'),pending:node.classList.contains('filter-pending'),
      label:node.querySelector('.filter-accordion-toggle').title};
  });
  assert.deepEqual(state,{applied,draft,active:Boolean(applied),pending:hasDraft,label:applied?label:''});
  assert.match(await page.locator(filter.summary).textContent(),applied?/· 1/:/^Фільтри$/);
  assert.match(await page.locator('#edrMonitoringCounts').textContent(),new RegExp('Знайдено: '+expected.length+' · Вибрано: '+(selected?.length||0)));
  const kpis=await page.locator('#edrMonitoringKpis [data-freshness]').evaluateAll(buttons=>
    Object.fromEntries(buttons.map(button=>[button.dataset.freshness,Number(button.querySelector('strong').textContent)])));
  for(const [key,value] of Object.entries(kpis))assert.equal(value,result.kpis[key]||0);
  if(selected){
    assert.deepEqual(await downloadCodes(page,applied,scope,selected),selected);
    await rowCheck(selected[0]).uncheck();
  }
  assert.deepEqual(await downloadCodes(page,applied,scope),expected);
  log('edr back parity',{applied,draft,expected,kpis,selected});
}

async function edrBackWithDkDraft(page){
  const code='12345678-9', section='[data-edr-filter-section="dk_code"]';
  const option=page.locator('#edrMonitoringDkFilter input[value="'+code+'"]');
  const dkApply=section+' [data-edr-filter-apply="dk_code"]';
  await setType(page,legal,expectedLegal);
  async function openDk(){
    await openEdrFilterSection(page,section+' .filter-accordion-toggle');
    const summary=page.locator('#edrMonitoringDkFilter > summary');
    if(await summary.isVisible()&&!await option.isVisible())await summary.click();
    await option.waitFor();
  }
  await openDk();
  await option.check();
  await clickResponse(page,dkApply,'/api/edr-monitoring',p=>p.get('dk_code')===code);
  await openDk();
  await option.uncheck();
  await page.locator(filter.close).click();
  await clickResponse(page,'#historyNav','/api/application-history');
  await clickResponse(page,'#edrMonitoringNav','/api/edr-monitoring');
  await openDk();
  await clickResponse(page,dkApply,'/api/edr-monitoring',p=>p.get('dk_code')==='');
  await page.locator(filter.close).click();
  await clickResponse(page,'#pqmBack','/api/application-history');
  await page.locator('#pqmBack:not(:disabled)').waitFor();
  const [response]=await Promise.all([
    watch(page,'/api/edr-monitoring',p=>p.get('dk_code')===code&&p.get('entity_type')===legal),
    page.locator('#pqmBack').click(),
  ]);
  assert(response.ok());
  await waitRows(page,expectedLegal);
  assert.match(await page.locator(section).getAttribute('class'),/filter-active.*filter-pending/);
  await openDk();
  assert.equal(await option.isChecked(),false);
  await page.locator(filter.close).click();
  assert.deepEqual(await downloadCodes(page,legal,new URL(response.url()).searchParams),expectedLegal);
  log('edr back combined type and DK',{applied:legal,dk:code,dkDraft:[],codes:expectedLegal});
}

(async()=>{
  const tmp=fs.mkdtempSync(path.join(os.tmpdir(),'pqm-v328-final-probe-'));
  const browser=await chromium.launch({executablePath:process.env.PQM_CHROMIUM_EXECUTABLE || undefined});
  try {
    await withFixture(browser,root,tmp,'start-navigation',async page=>{
      await fromRegistry(page);
      await clickResponse(page,'#edrMonitoringNav','/api/edr-monitoring');
      for(const [value,label,codes] of cohorts)for(const draft of [false,true])await edrBack(page,value,label,codes,draft);
      await edrBackWithDkDraft(page);
    },{startModule:true});
  } finally {
    await browser.close();
    fs.rmSync(tmp,{recursive:true,force:true});
  }
})().catch(e=>{console.error(e);process.exitCode=1});
