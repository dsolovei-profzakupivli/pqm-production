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

// Native V31.2 Apply lifecycle, duplicate-submit guard and persistence.
{
/* Browser checks for the dedicated Google → PQM Apply progress/result dialog. */
const fs = require('node:fs');
const path = require('node:path');
const assert = require('node:assert/strict');
const {chromium} = globalThis.PQM_PLAYWRIGHT_TEST_MODULE || require('playwright');
const screenshotDir = process.env.PQM_APPLY_SCREENSHOT_DIR;
if (screenshotDir) fs.mkdirSync(screenshotDir,{recursive:true});

const root = path.resolve(__dirname, '../..');
const read = name => fs.readFileSync(path.join(root, name), 'utf8').replace(/\r\n/g, '\n');
const html = read('index.html');
const previewDialog = html.match(/<dialog id="supplierEdrPreviewDialog"[\s\S]*?<\/dialog>/)?.[0];
assert(previewDialog, 'supplier EDR Preview dialog is present');
const dialog = html.match(/<dialog id="supplierEdrApplyDialog"[\s\S]*?<\/dialog>/)?.[0];
assert(dialog, 'dedicated EDR Apply dialog is present');
const app = read('app.js');
const componentStart = app.indexOf('let supplierEdrTimer=null');
const componentEnd = app.indexOf('function edrMonitoringParams()');
assert(componentStart >= 0 && componentEnd > componentStart, 'actual V31.2 EDR component is present');
const component = app.slice(componentStart, componentEnd);
const styles = `${read('styles.css')}\n${read('theme.css')}`;

(async()=>{
  const browser = await chromium.launch({headless:true,executablePath:process.env.PQM_CHROMIUM_EXECUTABLE_PATH||process.env.PQM_CHROMIUM||undefined});
  try {
    for (const theme of ['light','dark']) {
      for (const viewport of [{width:1920,height:1080},{width:1366,height:900},{width:900,height:850},{width:430,height:740}]) {
        const page = await browser.newPage({viewport});
        await page.setContent(`<!doctype html><html data-theme="${theme}"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><style>${styles}</style></head><body>
          <button id="supplierEdrSync" type="button"></button><button id="edrMonitoringSync" type="button"></button><button id="googleWriterApply" aria-busy="true" type="button"></button>${previewDialog}${dialog}<script>
          const $=selector=>document.querySelector(selector);let requestCount=0,resolveApplyRequest,previewRequestCount=0;
          const API='/api';window.confirm=()=>true;
          const request=url=>{if(url.endsWith('/supplier-edr-sync/preview')){previewRequestCount++;return Promise.resolve({source_fingerprint:'c'.repeat(64),state_digest:'d'.repeat(64),conflicts_total:0,suppliers:[],details:[],details_complete:true,summary:{ready_to_apply:1}})}requestCount++;return new Promise(resolve=>resolveApplyRequest=resolve)};
          const esc=value=>String(value??'');const displayDateOnly=value=>String(value??'');
          const toast=message=>{throw new Error(message)};const loadQualifiedSuppliersFiltered=async()=>{};const loadEdrMonitoring=async()=>{};let activeModule='suppliers';
          ${component}
          loadSupplierEdrStatus=async()=>{$('#supplierEdrSync').removeAttribute('aria-busy');$('#supplierEdrSync').disabled=false;return{running:true,stage:'queued',progress_processed:0,progress_total:10}};
          supplierEdrPreview={source_fingerprint:'a'.repeat(64),state_digest:'b'.repeat(64)};
          $('#supplierEdrApplyOk').onclick=()=>$('#supplierEdrApplyDialog').close();
          $('#supplierEdrApplyDialog').addEventListener('cancel',event=>event.preventDefault());
          window.openApply=()=>$('#supplierEdrApplyDialog').showModal();
          $('#supplierEdrPreviewApply').onclick=startSupplierEdrSync;
          $('#supplierEdrPreviewApply').disabled=false;$('#supplierEdrPreviewDialog').showModal();
        </script></body></html>`);
        await page.locator('#supplierEdrPreviewApply').click();
        assert.equal(await page.locator('#supplierEdrPreviewApply').isDisabled(),true,`${theme} ${viewport.width}: Apply is locked while request is pending`);
        assert.equal(await page.locator('#supplierEdrPreviewApply').getAttribute('aria-busy'),'true');
        await page.locator('#supplierEdrPreviewApply').evaluate(node=>node.click());
        await page.waitForTimeout(20);
        assert.equal(await page.evaluate(()=>requestCount),1,`${theme} ${viewport.width}: duplicate Apply is not sent`);
        await page.evaluate(()=>resolveApplyRequest({started:true}));
        await page.waitForTimeout(20);
        await page.evaluate(()=>{window.openApply();renderSupplierEdrApplyProgress({stage:'applying',elapsed_seconds:4,progress_processed:4,progress_total:10})});
        assert.equal(await page.locator('#supplierEdrApplyDialog').evaluate(node=>node.open),true,`${theme}: modal opens`);
        assert.equal(await page.locator('#supplierEdrApplyProgress').getAttribute('role'),'status');
        assert.equal(await page.locator('#supplierEdrApplyBar').isVisible(),true,`${theme}: actual progress is visible`);
        assert.equal(await page.locator('#supplierEdrApplyBar').evaluate(node=>[node.value,node.max]).then(JSON.stringify),'[4,10]');
        assert.match(await page.locator('#supplierEdrApplyStage').innerText(),/Застосування змін/);
        if(screenshotDir)await page.screenshot({path:path.join(screenshotDir,`${theme}-${viewport.width}-progress.png`)});
        const modalBounds=await page.locator('#supplierEdrApplyDialog').boundingBox();
        assert(modalBounds.x>=0&&modalBounds.y>=0&&modalBounds.x+modalBounds.width<=viewport.width+1&&modalBounds.y+modalBounds.height<=viewport.height+1,
          `${theme}: modal fits viewport ${JSON.stringify(modalBounds)}`);
        await page.keyboard.press('Escape');
        assert.equal(await page.locator('#supplierEdrApplyDialog').evaluate(node=>node.open),true,`${theme}: Escape cannot discard progress`);
        await page.evaluate(()=>{clearInterval(supplierEdrTimer);supplierEdrTimer=null;showSupplierEdrApplyResult({last_result:'completed',duration_seconds:23,
          last_result_summary:{inserted:2,updated:7,successful:9,skipped_conflicts:0,unchanged:4,errors:0}})});
        for (const selector of ['#edrMonitoringSync','#supplierEdrPreviewApply']) {
          assert.equal(await page.locator(selector).getAttribute('aria-busy'),null,`${theme} ${viewport.width}: ${selector} leaves busy state when Apply completes`);
        }
        assert.equal(await page.locator('#googleWriterApply').getAttribute('aria-busy'),'true',`${theme}: Apply completion does not alter Google Writer busy state`);
        assert.equal(await page.evaluate(()=>supplierEdrApplySubmitting),false,`${theme}: submission lock resets on completion`);
        assert.equal(await page.locator('#supplierEdrApplyInserted').innerText(),'2');
        assert.equal(await page.locator('#supplierEdrApplyUpdated').innerText(),'7');
        assert.equal(await page.locator('#supplierEdrApplyConflicts').innerText(),'0');
        assert.equal(await page.locator('#supplierEdrApplyUnchanged').innerText(),'4');
        assert.equal(await page.locator('#supplierEdrApplyErrors').innerText(),'0');
        assert.equal(await page.locator('#supplierEdrApplyDialog').getAttribute('data-result'),'success');
        const expectedColumns=viewport.width<=520?2:3;
        assert.equal(await page.locator('.supplier-edr-apply-metrics').evaluate(node=>{
          const firstRowTop=node.children[0].getBoundingClientRect().top;
          return [...node.children].filter(item=>Math.abs(item.getBoundingClientRect().top-firstRowTop)<1).length;
        }),expectedColumns,`${theme}: responsive result metrics`);
        if(screenshotDir)await page.screenshot({path:path.join(screenshotDir,`${theme}-${viewport.width}-success.png`)});
        const successColor=await page.locator('#supplierEdrApplyResultMessage').evaluate(node=>getComputedStyle(node).color);
        await page.waitForTimeout(250);
        assert.equal(await page.locator('#supplierEdrApplyDialog').evaluate(node=>node.open),true,`${theme}: result stays until acknowledged`);
        await page.locator('#supplierEdrApplyOk').click();
        assert.equal(await page.locator('#supplierEdrApplyDialog').evaluate(node=>node.open),false,`${theme}: OK closes result`);
        await page.evaluate(()=>previewSupplierEdrSync());
        assert.equal(await page.locator('#supplierEdrPreviewDialog').evaluate(node=>node.open),true,`${theme}: fresh Preview opens without reloading the page`);
        assert.equal(await page.evaluate(()=>previewRequestCount),1,`${theme}: a new Preview is requested`);
        assert.equal(await page.locator('#supplierEdrPreviewApply').getAttribute('aria-busy'),null,`${theme}: fresh Preview starts without a stale busy marker`);
        assert.equal(await page.locator('#supplierEdrPreviewApply').isDisabled(),false,`${theme}: fresh Preview is ready for Apply`);
        await page.locator('#supplierEdrPreviewApply').click();
        assert.equal(await page.locator('#supplierEdrPreviewApply').isDisabled(),true,`${theme}: second Apply is locked while pending`);
        assert.equal(await page.evaluate(()=>requestCount),2,`${theme}: second Preview → Apply cycle sends a fresh request`);
        await page.evaluate(()=>resolveApplyRequest({started:true}));
        await page.waitForTimeout(20);
        await page.evaluate(()=>{clearInterval(supplierEdrTimer);supplierEdrTimer=null;showSupplierEdrApplyResult({last_result:'completed',duration_seconds:8,
          last_result_summary:{successful:6,inserted:1,updated:5,skipped_conflicts:3,unchanged:2,errors:0}})});
        for (const selector of ['#edrMonitoringSync','#supplierEdrPreviewApply']) {
          assert.equal(await page.locator(selector).getAttribute('aria-busy'),null,`${theme} ${viewport.width}: ${selector} clears for partial completion`);
        }
        assert.equal(await page.locator('#supplierEdrApplyDialog').getAttribute('data-result'),'partial');
        if(screenshotDir)await page.screenshot({path:path.join(screenshotDir,`${theme}-${viewport.width}-partial.png`)});
        assert.notEqual(await page.locator('#supplierEdrApplyResultMessage').evaluate(node=>getComputedStyle(node).color),successColor,
          `${theme}: partial completion has a distinct status color`);
        await page.locator('#supplierEdrApplyOk').click();
        await page.evaluate(()=>{['#edrMonitoringSync','#supplierEdrPreviewApply'].forEach(selector=>$(selector).setAttribute('aria-busy','true'));window.openApply();showSupplierEdrApplyResult({last_result:'failed',error:"can't compare offset-naive and offset-aware datetimes",duration_seconds:2,
          last_result_summary:{successful:0,inserted:0,updated:0,skipped_conflicts:0,unchanged:0,errors:1}})});
        for (const selector of ['#edrMonitoringSync','#supplierEdrPreviewApply']) {
          assert.equal(await page.locator(selector).getAttribute('aria-busy'),null,`${theme} ${viewport.width}: ${selector} clears for failed completion`);
        }
        assert.match(await page.locator('#supplierEdrApplyError').innerText(),/Не вдалося узгодити часові пояси/);
        assert.equal(await page.locator('#supplierEdrApplyDialog').getAttribute('data-result'),'error');
        if(screenshotDir)await page.screenshot({path:path.join(screenshotDir,`${theme}-${viewport.width}-error.png`)});
        await page.locator('#supplierEdrApplyOk').click();
        await page.close();
      }
      console.log(`PASS ${theme} theme: 1920/1366/900/430 px, duplicate-submit guard, progress, success, partial, error and persistent result`);
    }
  } finally { await browser.close(); }
})().catch(error=>{console.error(error);process.exitCode=1});

}
