'use strict';

const assert = require('node:assert/strict');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const { chromium } = require('playwright');
const { withFixture } = require('./production_supplier_classification_edr_browser.cjs');

const root = path.resolve(__dirname, '..');
const filters = '#historyFilters [data-history]';
const endpoint = '/api/application-history';

function scope(label, code, dk, date, status) {
  return { search: label, code, supplier: 'Supplier ' + label, cpv: dk, framework: label,
    contract: 'Contract ' + label, manager: 'Manager ' + label, remarks: 'Remark ' + label,
    officer: 'Protocol ' + label, from: date, to: date, status };
}
const alpha = scope('alpha','РР000001','87654321-0','2026-11-28','active');
const beta = scope('beta','АА000001','11223344-5','2026-11-29','unsuccessful');

function watch(page, pathname, matches=()=>true) {
  return page.waitForResponse(response=>{
    const url=new URL(response.url());
    return url.pathname===pathname&&matches(url.searchParams);
  });
}

async function responseFor(page, pathname, command, matches) {
  const [response]=await Promise.all([watch(page,pathname,matches),command()]);
  assert(response.ok(),response.url()+' HTTP '+response.status());
  return response;
}

async function expectHistory(page, response, expected, reviewer, pageNumber, ids) {
  const query=new URL(response.url()).searchParams;
  for (const [key,value] of Object.entries(expected)) assert.equal(query.get(key),value,key);
  assert.equal(query.get('code_exact'),'1');
  assert.equal(query.get('page'),String(pageNumber));
  assert.deepEqual(query.getAll('review_officer'),[reviewer]);
  const data=await response.json();
  assert.equal(data.page,pageNumber);
  assert.deepEqual(data.items.map(item=>item.id),ids);
  await page.waitForFunction(expectedIds=>{
    const displayed=[...document.querySelectorAll('#historyRows a[href*="submission_id="]')].map(a=>new URL(a.href).searchParams.get('submission_id'));
    return JSON.stringify(displayed)===JSON.stringify(expectedIds);
  },ids);
  const visible=await page.locator(filters).evaluateAll(fields=>Object.fromEntries(fields.map(field=>[field.dataset.history,field.value])));
  assert.deepEqual(visible,expected);
  assert.equal(await page.locator('#historySupplierCard').getAttribute('data-supplier-code'),expected.code);
  assert.equal(await page.locator('#historyReviewOfficerSearch').inputValue(),reviewer);
}

async function enterHistory(page, values, reviewer) {
  await responseFor(page,endpoint,()=>page.locator('#historyNav').click());
  await responseFor(page,endpoint,()=>page.locator('#historyReset').click(),p=>!p.get('code')&&!p.has('review_officer'));
  await responseFor(page,endpoint,()=>page.locator(filters).evaluateAll((fields,next)=>{
    for(const field of fields)field.value=next[field.dataset.history];
    fields[0].dispatchEvent(new Event('input',{bubbles:true}));
  },values),p=>p.get('code')===values.code&&p.get('supplier')===values.supplier);
  await page.locator('#historyReviewOfficerSearch').fill(reviewer);
  return responseFor(page,endpoint,()=>page.locator('#historyReviewOfficerOptions input[value="'+reviewer+'"]').check(),
    p=>p.get('code')===values.code&&p.get('review_officer')===reviewer);
}

async function exercise(page, mode) {
  const first=await enterHistory(page,alpha,'Review alpha');
  const firstIds=Array.from({length:50},(_,i)=>'history-alpha-'+String(i+1).padStart(2,'0'));
  await expectHistory(page,first,alpha,'Review alpha',1,firstIds);
  const next=await responseFor(page,endpoint,()=>page.locator('#historyNext').click(),p=>p.get('page')==='2');
  const restoredIds=['history-alpha-51','passport'];
  await expectHistory(page,next,alpha,'Review alpha',2,restoredIds);

  await responseFor(page,'/api/edr-monitoring',()=>page.locator('#edrMonitoringNav').click());
  const second=await enterHistory(page,beta,'Review beta');
  await expectHistory(page,second,beta,'Review beta',1,['second-passport']);

  const back=()=>mode==='application' ? page.locator('#pqmBack').click() : page.goBack();
  await responseFor(page,'/api/edr-monitoring',back);
  await page.waitForFunction(()=>!document.querySelector('#edrMonitoringView').hidden&&!document.querySelector('#pqmBack').disabled);
  const restored=await responseFor(page,endpoint,back);
  await page.waitForFunction(()=>!document.querySelector('#historyView').hidden&&!document.querySelector('#pqmBack').disabled);
  await expectHistory(page,restored,alpha,'Review alpha',2,restoredIds);
  console.log('HISTORY_RESTORE='+JSON.stringify({mode,fields:alpha,reviewer:'Review alpha',page:2,ids:restoredIds}));
}

(async()=>{
  const dir=fs.mkdtempSync(path.join(os.tmpdir(),'pqm-v328-history-fields-'));
  const browser=await chromium.launch({executablePath:process.env.PQM_CHROMIUM_EXECUTABLE||undefined});
  try{
    for(const mode of ['application','browser']){
      const data=path.join(dir,mode);
      fs.mkdirSync(data);
      await withFixture(browser,root,data,'start-history-navigation',page=>exercise(page,mode),{startModule:true});
    }
  }finally{
    await browser.close();
    fs.rmSync(dir,{recursive:true,force:true});
  }
})().catch(error=>{console.error(error);process.exitCode=1;});
