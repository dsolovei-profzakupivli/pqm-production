/* Real PQM HTML/CSS plus actual Preview component, synthetic mocked API only. */
const {chromium}=require('playwright');
const fs=require('node:fs');
const path=require('node:path');
const http=require('node:http');
const assert=require('node:assert/strict');
const root=path.resolve(__dirname,'..');
const output=process.env.PQM_V313_OUTPUT;
const fixture=JSON.parse(fs.readFileSync(path.join(output,'browser-fixture.json'),'utf8'));
const html=fs.readFileSync(path.join(output,'shell.html'));
let script=fs.readFileSync(path.join(output,'component.js'),'utf8');
const app=fs.readFileSync(path.join(root,'app.js'),'utf8');
script+='\n'+app.split('\n').find(line=>line.startsWith('async function request('));
(async()=>{
 const server=http.createServer((req,res)=>{
  const url=new URL(req.url,'http://localhost');
  if(url.pathname==='/'){res.setHeader('Content-Type','text/html');return res.end(html)}
  const name=path.basename(url.pathname);
  if(name.endsWith('.css')&&fs.existsSync(path.join(root,name))){res.setHeader('Content-Type','text/css');return res.end(fs.readFileSync(path.join(root,name)))}
  const asset=path.resolve(root,'.'+url.pathname);
  if(asset.startsWith(path.join(root,'assets')+path.sep)&&/\.(svg|png|jpg|webp)$/.test(asset)&&fs.existsSync(asset)){
   res.setHeader('Content-Type',asset.endsWith('.svg')?'image/svg+xml':asset.endsWith('.png')?'image/png':'image/jpeg');return res.end(fs.readFileSync(asset));
  }
  res.statusCode=404;res.end();
 });
 await new Promise(resolve=>server.listen(0,'127.0.0.1',resolve));
 const origin=`http://127.0.0.1:${server.address().port}`;
 const browser=await chromium.launch({headless:true,executablePath:process.env.PQM_CHROMIUM});
 const requests=[],errors=[];let checks=0,previewCalls=0,exportFailure=null,previewFault=null,exportDelay=0;const previewKeys=[],exportKeys=[];
 try{
  for(const [theme,width] of [['light',1280],['dark',1280],['light',390],['dark',390]]){
   const context=await browser.newContext({viewport:{width,height:900},colorScheme:theme});
   const page=await context.newPage();page.on('pageerror',e=>errors.push(e.message));
   await page.route('**/*',async route=>{
    const req=route.request(),url=new URL(req.url());
    if(url.origin!==origin)return route.abort();
    if(url.pathname.endsWith('.js'))return route.abort();
    if(url.pathname==='/api/supplier-edr-sync/resource-status')return route.fulfill({json:{resource_epoch:'a'.repeat(32)}});
    if(url.pathname==='/api/supplier-edr-sync/preview'){
     previewCalls++;previewKeys.push(req.headers()['idempotency-key']);
     assert.match(previewKeys.at(-1),/^[a-f0-9]{32}:\d{10}:[a-f0-9]{32}$/);checks++;
     if(previewFault==='network')return route.abort('failed');
     if(previewFault==='busy')return route.fulfill({status:409,json:{error:'Триває формування результатів синхронізації. Дочекайтеся завершення поточної операції',code:'edr_resource_busy'}});
     if(previewFault==='delay')await new Promise(resolve=>setTimeout(resolve,250));
     return route.fulfill({json:fixture});
    }
    if(url.pathname==='/api/supplier-edr-sync/conflicts.xlsx'){
     const payload=req.postDataJSON();requests.push(payload);exportKeys.push(req.headers()['idempotency-key']);assert.match(exportKeys.at(-1),/^[a-f0-9]{32}:\d{10}:[a-f0-9]{32}$/);checks++;if(exportDelay)await new Promise(resolve=>setTimeout(resolve,exportDelay));
     assert(!('suppliers' in payload));assert(JSON.stringify(payload).length<4096);checks++;
     assert.equal(payload.snapshot_id,payload.mode==='actual'?'synthetic-actual-id':'synthetic-preview-id');checks++;
     if(exportFailure)return route.fulfill({status:404,json:{error:exportFailure}});
     return route.fulfill({contentType:'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',body:fs.readFileSync(path.join(output,payload.mode==='actual'?'sample-actual.xlsx':'sample.xlsx'))});
    }
    if(url.pathname.startsWith('/api/'))return route.fulfill({json:{}});
    return route.continue();
   });
   await page.goto(origin,{waitUntil:'domcontentloaded'});
   await page.evaluate(theme=>{document.documentElement.dataset.theme=theme;document.querySelector('#loginGate').hidden=true;document.querySelector('#applicationShell').hidden=false},theme);
   await page.addScriptTag({content:script});
   await page.evaluate(()=>previewSupplierEdrSync());
   assert(await page.locator('#supplierEdrPreviewDialog').evaluate(e=>e.open));checks++;
   assert.equal(await page.locator('.edr-field-facets').evaluate(e=>e.open),false);checks++;
   await page.screenshot({path:path.join(output,`kpi-${theme}-${width}.png`)});
   assert.equal(await page.locator('[data-edr-filter="full_name_change_suppliers"] strong').innerText(),'6');checks++;
   await page.locator('[data-edr-filter="full_name_change_suppliers"]').click();
   assert.equal(await page.locator('#supplierEdrReviewRows .edr-review-row').count(),6);checks++;
   await page.locator('.edr-field-facets summary').click();
   await page.locator('[data-edr-facet="full_name__blocked"]').click();
   assert.match(await page.locator('#supplierEdrReviewPageInfo').innerText(),/71 постачальників/);checks++;
   await page.locator('[data-edr-facet="full_name__all"]').click();
   assert.match(await page.locator('#supplierEdrReviewPageInfo').innerText(),/77 постачальників/);checks++;
   await page.locator('[data-edr-facet="full_name__available"]').click();
   assert.equal(await page.locator('#supplierEdrReviewRows .edr-review-row').count(),6);checks++;
   assert.equal(await page.locator('#supplierEdrPlannedExport').count(),0);checks++;
   assert.equal(await page.locator('#supplierEdrFilteredExport').count(),0);checks++;
   const beforeRemoved=requests.length;
   for(const mode of ['planned','filtered']){
    const message=await page.evaluate(mode=>supplierEdrXlsxOperation([],mode,'removed.xlsx',null).then(()=>null,e=>e.message),mode);
    assert.match(message,/Невідомий режим XLSX/);checks++;
   }
   assert.equal(requests.length,beforeRemoved);checks++;
   await page.evaluate(()=>downloadSupplierEdrXlsx(supplierEdrPreview.suppliers,'conflicts','conflicts.xlsx'));
   await page.locator('#supplierEdrReviewReset').click();
   await page.locator('#supplierEdrReviewSearch').fill('00000007');
   const text=await page.locator('#supplierEdrReviewRows').innerText();
   assert.match(text,/Буде частково оновлено/);checks++;
   assert.match(text,/запланованих полів: 1 · заблоковано: 1/);checks++;
   assert(!text.includes('Зміна даних — заблоковано'));checks++;
   assert.match(text,/Перевірки мають однакову календарну дату/);checks++;
   await page.screenshot({path:path.join(output,`partial-${theme}-${width}.png`)});
   await page.evaluate(({actual,summary})=>{
    document.querySelector('#supplierEdrPreviewDialog').close();
    document.querySelector('#supplierEdrApplyDialog').showModal();
    showSupplierEdrApplyResult({export_snapshot_id:'synthetic-actual-id',last_supplier_results:actual,last_result:'completed',last_result_summary:summary});
   },{actual:fixture.actual_cards,summary:fixture.actual_summary});
   assert.match(await page.locator('#supplierEdrApplyRows').innerText(),/Частково оновлено/);checks++;
   const partial=page.locator('#supplierEdrApplyRows .edr-review-row').filter({hasText:'51000001'});
   const skipped=page.locator('#supplierEdrApplyRows .edr-review-row').filter({hasText:'51000002'});
   const successful=page.locator('#supplierEdrApplyRows .edr-review-row').filter({hasText:'51000003'});
   assert(!((await partial.innerText()).includes('Запис пропущено')));checks++;
   assert.match(await partial.innerText(),/НОВА КОРОТКА/);checks++;
   assert.match(await partial.innerText(),/ПОТОЧНА ПОВНА/);checks++;
   assert.match(await skipped.innerText(),/Запис пропущено/);checks++;
   assert.match(await successful.innerText(),/Оновлено/);checks++;
   assert(!((await successful.innerText()).includes('Запис пропущено')));checks++;
   assert.match(await page.locator('#supplierEdrApplyRows .edr-review-row').filter({hasText:'51000004'}).innerText(),/Додано/);checks++;
   assert.match(await page.locator('#supplierEdrApplyRows .edr-review-row').filter({hasText:'51000005'}).innerText(),/Без змін/);checks++;
   assert.match(await page.locator('#supplierEdrApplyRows .edr-review-row').filter({hasText:'51000006'}).innerText(),/Не підлягає синхронізації/);checks++;
   assert.match(await page.locator('#supplierEdrApplyTitle').innerText(),/частковими змінами/);checks++;
   assert.equal(await page.locator('#supplierEdrApplyDialog').getAttribute('data-result'),'partial');checks++;
   await page.evaluate(()=>downloadSupplierEdrXlsx(supplierEdrApplyResults,'actual','actual.xlsx'));
   await page.screenshot({path:path.join(output,`actual-${theme}-${width}.png`)});
   let previewCount=previewCalls;
   exportFailure=fixture.unavailable_messages.actual;
   await page.locator('#supplierEdrApplyExport').click();
   await page.waitForFunction(()=>globalThis.__edrToasts.length===1);
   assert.match(await page.evaluate(()=>globalThis.__edrToasts.at(-1)),/Повторно Apply.*не запускайте/);checks++;
   assert.equal(previewCalls,previewCount);checks++;
   await page.evaluate(()=>{document.querySelector('#supplierEdrApplyDialog').close();document.querySelector('#supplierEdrPreviewDialog').showModal()});
   exportFailure=fixture.unavailable_messages.preview;
   await page.locator('#supplierEdrConflictExport').click();
   await page.waitForFunction(()=>globalThis.__edrToasts.length===2);
   assert.match(await page.evaluate(()=>globalThis.__edrToasts.at(-1)),/новий Preview вручну/);checks++;
   assert.equal(previewCalls,previewCount);checks++;
   exportFailure=null;
   await page.evaluate(failed=>{document.querySelector('#supplierEdrPreviewDialog').close();document.querySelector('#supplierEdrApplyDialog').showModal();showSupplierEdrApplyResult(failed)},fixture.rollback_state);
   assert.equal(await page.locator('#supplierEdrApplyRows .edr-review-row').count(),0);checks++;
   assert.equal(await page.locator('#supplierEdrApplyDialog').getAttribute('data-result'),'error');checks++;
   await page.evaluate(()=>{document.querySelector('#supplierEdrApplyDialog').close();document.querySelector('#supplierEdrPreviewDialog').close()});
   previewFault='network';
   await page.evaluate(()=>previewSupplierEdrSync());
   const retryKey=previewKeys.at(-1),beforeRetry=previewCalls;
   previewFault='busy';
   await page.evaluate(()=>previewSupplierEdrSync());
   assert.equal(previewKeys.at(-1),retryKey);checks++;
   previewFault=null;
   await page.evaluate(()=>previewSupplierEdrSync());
   assert.equal(previewKeys.at(-1),retryKey);checks++;
   assert.equal(previewCalls,beforeRetry+2);checks++;
   assert.equal(await page.evaluate(()=>supplierEdrResourceBusy),false);checks++;
   previewFault='delay';const beforeDouble=previewCalls;
   await page.evaluate(()=>Promise.all([previewSupplierEdrSync(),previewSupplierEdrSync()]));
   assert.equal(previewCalls,beforeDouble+1);checks++;
   previewFault=null;exportDelay=250;const beforeExportDouble=requests.length;
   await page.evaluate(()=>Promise.all([downloadSupplierEdrXlsx(supplierEdrPreview.suppliers,'conflicts','one.xlsx'),downloadSupplierEdrXlsx(supplierEdrPreview.suppliers,'conflicts','two.xlsx')]));
   assert.equal(requests.length,beforeExportDouble+1);checks++;
   assert.equal(await page.evaluate(()=>supplierEdrResourceBusy),false);checks++;
   assert.equal(await page.locator('#supplierEdrConflictExport').getAttribute('aria-busy'),null);checks++;
   exportDelay=0;
   previewCount=previewCalls;
   const apiCount=requests.length;
   await page.evaluate(()=>{currentMe={role:'officer'};updateSupplierEdrAdminAccess()});
   assert(await page.locator('#edrMonitoringSync').isHidden());checks++;
   assert(await page.locator('#supplierEdrPreviewApply').isDisabled());checks++;
   assert.equal(await page.locator('#supplierEdrApplyDialog').evaluate(e=>e.open),false);checks++;
   assert.equal(await page.locator('#edrMonitoringSearch').isDisabled(),false);checks++;
   await page.evaluate(()=>previewSupplierEdrSync());
   assert.equal(previewCalls,previewCount);checks++;
   await page.evaluate(()=>downloadSupplierEdrXlsx([],'actual','forbidden.xlsx').catch(()=>{}));
   assert.equal(requests.length,apiCount);checks++;

   await context.close();
  }
  assert.deepEqual(errors,[]);checks++;
  console.log(JSON.stringify({status:'PASS',checks,themes:['light','dark'],widths:[1280,390],api:'synthetic only',requests:requests.length}));
 }finally{await browser.close();await new Promise(resolve=>server.close(resolve))}
})().catch(e=>{console.error(e);process.exitCode=1});
