const {chromium}=require('playwright');
const assert=require('node:assert/strict');
const fs=require('node:fs');
(async()=>{
 const browser=await chromium.launch({headless:true,executablePath:process.env.PQM_CHROMIUM});
 let checks=0;const errors=[];
 try{
  for(const [theme,width] of [['light',1280],['dark',1280],['light',390],['dark',390]]){
   const context=await browser.newContext({viewport:{width,height:900},colorScheme:theme});
   const page=await context.newPage();page.setDefaultTimeout(5000);page.on('pageerror',error=>errors.push(error.message));
   await page.route('**/*',route=>{const url=new URL(route.request().url());if(url.origin!==process.env.PQM_V312_URL||url.pathname.endsWith('.js'))return route.abort();return route.continue()});
   await page.goto(process.env.PQM_V312_URL,{waitUntil:'domcontentloaded'});
   await page.evaluate(theme=>{document.documentElement.dataset.theme=theme;document.querySelector('#loginGate').hidden=true;document.querySelector('#applicationShell').hidden=false},theme);
   await page.addScriptTag({content:fs.readFileSync(process.env.PQM_V312_COMPONENT,'utf8')});
   await page.evaluate(()=>{
    document.querySelector('#supplierEdrConflictExport').onclick=()=>downloadSupplierEdrXlsx(supplierEdrPreview.suppliers,'conflicts','conflicts.xlsx');
    document.querySelector('#supplierEdrPlannedExport').onclick=()=>downloadSupplierEdrXlsx(supplierEdrPreview.suppliers,'planned','planned.xlsx');
    document.querySelector('#supplierEdrFilteredExport').onclick=()=>downloadSupplierEdrXlsx(currentSupplierEdrReviewRows(),'filtered','filtered.xlsx');
    document.querySelector('#supplierEdrApplyExport').onclick=()=>downloadSupplierEdrXlsx(supplierEdrApplyResults,'actual','actual.xlsx');
   });
   await page.evaluate(()=>previewSupplierEdrSync());
   assert(await page.locator('#supplierEdrPreviewDialog').evaluate(e=>e.open));checks++;
   await page.screenshot({path:`${process.env.PQM_V312_OUTPUT}/preview-${theme}-${width}.png`});
   assert.equal(await page.locator('#supplierEdrPreviewApply').isDisabled(),false);checks++;
   assert.match(await page.locator('#supplierEdrPreviewBody').innerText(),/Вперше отримано дані GOOGLE → PQM/);checks++;
   assert.equal(await page.locator('#supplierEdrReviewSearch').getAttribute('placeholder'),'Пошук за ЄДРПОУ / РНОКПП або назвою');checks++;
   assert.equal(await page.locator('#supplierEdrReviewRows .edr-review-row').count(),4);checks++;
   await page.locator('[data-edr-filter="first_google_suppliers"]').click();
   assert.equal(await page.locator('[data-edr-filter="first_google_suppliers"]').getAttribute('aria-pressed'),'true');checks++;
   assert.match(await page.locator('#supplierEdrReviewFilterInfo').innerText(),/відповідних постачальників: 1 · після пошуку: 1/);checks++;
   assert.equal(await page.locator('#supplierEdrReviewRows .edr-review-row').count(),1);checks++;
   assert.match(await page.locator('#supplierEdrReviewRows').innerText(),/00000002/);checks++;
   assert.match(await page.locator('#supplierEdrReviewRows').innerText(),/Повна назва з ЄДР/);checks++;
   await page.locator('#supplierEdrReviewSearch').fill('ФОП Тестова Особа');
   assert.match(await page.locator('#supplierEdrReviewFilterInfo').innerText(),/після пошуку: 1/);checks++;
   assert.match(await page.locator('#supplierEdrReviewRows').innerText(),/00000002/);checks++;
   await page.locator('#supplierEdrReviewReset').click();
   assert.match(await page.locator('#supplierEdrReviewFilterInfo').innerText(),/відповідних постачальників: 4 · після пошуку: 4 · пошук: не задано/);checks++;
   assert.equal(await page.locator('#supplierEdrReviewRows .edr-review-row').count(),4);checks++;
   await page.locator('#supplierEdrReviewCategory').selectOption('conflicts_unique_suppliers');
   assert.match(await page.locator('#supplierEdrReviewFilterInfo').innerText(),/відповідних постачальників: 1/);checks++;
   assert.match(await page.locator('#supplierEdrReviewRows').innerText(),/Однаковий час перевірки|Фактичні дані ЄДР/);checks++;
   assert.match(await page.locator('#supplierEdrReviewRows').innerText(),/Статус Google/);checks++;
   assert.match(await page.locator('#supplierEdrReviewRows').innerText(),/Фактичний статус профілю/);checks++;
   const xlsxResponse=page.waitForResponse(response=>response.url().includes('/api/supplier-edr-sync/conflicts.xlsx'));
   await page.locator('#supplierEdrConflictExport').click();
   const xlsx=await xlsxResponse;assert.equal(xlsx.status(),200);assert.match(xlsx.headers()['content-type'],/spreadsheetml\.sheet/);checks++;
   const previewCount=await page.evaluate(()=>supplierEdrPreview.suppliers.length);assert.equal(previewCount,4);checks++;
   const result={last_result:'completed',duration_seconds:2,last_message:'ok',last_result_summary:{successful:3,inserted:1,updated:1,skipped_conflicts:1,unchanged:1,errors:0,comparison:[{label:'Вперше отримано дані GOOGLE → PQM',planned:1,actual:1},{label:'Постачальники з бізнес-змінами',planned:1,actual:1},{label:'Конфліктні постачальники',planned:1,actual:1}]},last_supplier_results:[{supplier_code:'00000002',supplier_name:'Тестова назва',actual_result:'inserted',actual_bucket:'first_google',bucket:'inserted',changes:[{field:'full_name',current_pqm_value:'',google_value:'Тестова назва',actual_value:'Тестова назва',action:'applied'}]},{supplier_code:'00000003',supplier_name:'Перевірка only',actual_result:'updated',actual_bucket:'verification_only',bucket:'updated',changes:[{field:'edr_checked_at',current_pqm_value:'2026-11-16',google_value:'2026-11-30',actual_value:'2026-11-30',action:'applied'}]},{supplier_code:'00000004',supplier_name:'Конфліктна назва',actual_result:'conflict_skipped',actual_bucket:'conflict_skipped',bucket:'conflict_skipped',conflicts:['same_timestamp_verification_conflict'],changes:[{field:'edr_status',current_pqm_value:'Неактуально',google_value:'Припинено',actual_value:'Неактуально',action:'blocked',reason:['same_timestamp_verification_conflict']}]}]};
   await page.evaluate(result=>{showSupplierEdrApplyResult(result);document.querySelector('#supplierEdrApplyDialog').showModal()},result);
   assert.match(await page.locator('#supplierEdrApplyComparison').innerText(),/Заплановано \/ фактично виконано/);checks++;
   assert.match(await page.locator('#supplierEdrApplyRows').innerText(),/Вперше отримано дані GOOGLE → PQM/);checks++;
   await page.locator('#supplierEdrApplyCategory').selectOption('conflict_skipped');
   assert.equal(await page.locator('#supplierEdrApplyRows .edr-review-row').count(),1);checks++;
   await page.locator('#supplierEdrApplySearch').fill('Припинено');
   assert.equal(await page.locator('#supplierEdrApplyRows .edr-review-row').count(),1);checks++;
   await page.keyboard.press('Escape');assert(await page.locator('#supplierEdrApplyDialog').evaluate(e=>e.open));checks++;
   await page.screenshot({path:`${process.env.PQM_V312_OUTPUT}/v312-${theme}-${width}.png`});
   await context.close();
  }
  assert.deepEqual(errors,[]);checks++;
  console.log(JSON.stringify({browser:'Chromium',checks,status:'PASS',themes:['light','dark'],widths:[1280,390],scope:'Preview filters/search/cards/XLSX + Apply comparison/results/persistence'}));
 }finally{await browser.close()}
})().catch(error=>{console.error(error);process.exitCode=1});
