'use strict';
const assert=require('node:assert/strict');
const {chromium}=require('playwright');
const {spawn}=require('node:child_process');
const {once}=require('node:events');
const {createInterface}=require('node:readline');
const {randomUUID}=require('node:crypto');
const fs=require('node:fs');
const path=require('node:path');
const out=path.join(__dirname,'artifacts');
const row=(page,code)=>page.locator('#supplierRegistryBody tr[data-supplier-code='+JSON.stringify(code)+']');
const columns=page=>page.getByRole('button',{name:'Налаштувати колонки',exact:true}).filter({visible:true});
const read=(page,path)=>page.evaluate(async url=>{
  const r=await fetch(url);
  return {status:r.status,body:await r.json()};
},path);
function response(page,endpoint,predicate=()=>true,method='GET'){
  return page.waitForResponse(r=>{
    const u=new URL(r.url());
    return u.pathname===endpoint&&r.request().method()===method&&predicate(u.searchParams);
  });
}
async function capture(page,name){
  await page.evaluate(()=>document.fonts.ready);
  await page.screenshot({path:path.join(out,name+'.png'),scale:'css',animations:'disabled'});
}
async function inPage(browser,site,name,run){
  const context=await browser.newContext({viewport:{width:1536,height:790},deviceScaleFactor:1.25,timezoneId:'Europe/Kyiv'});
  try{
    await context.route('**/*',route=>new URL(route.request().url()).origin===site.origin?route.continue():route.abort());
    const page=await context.newPage();
    const errors=[];
    page.on('pageerror',e=>errors.push(e.message));
    await page.clock.setFixedTime(new Date('2026-06-06T12:00:00Z'));
    await page.goto(site.origin+'/?view=suppliers');
    await page.locator('#loginUsername').fill('fixture-'+name);
    await page.locator('#loginPassword').fill(site.password);
    await page.locator('#loginForm button[type=submit]').click();
    await page.locator('#applicationShell').waitFor();
    if(!await page.locator('#suppliersView').isVisible())await page.locator('#suppliersNav').click();
    await row(page,'00000012').locator('.supplier-classification-action').waitFor();
    const result=await run(page);
    assert.deepEqual(errors,[]);
    return result;
  }finally{await context.close()}
}
async function presentation(page){
  const items=page.locator('#supplierRegistryBody tr[data-supplier-code]');
  const header=page.locator('#supplierRegistrySelectPage');
  const long=row(page,'00000012');
  const passport=row(page,'РР000001'), otherPassport=row(page,'АА000001'), num=row(page,'000001');
  assert.match(await long.locator('.supplier-names strong').textContent(),/Товариство з обмеженою відповідальністю/);
  assert.equal(await long.locator('.supplier-short-name').textContent(),'ТОВ «Тестове підприємство»');
  assert.equal(await num.locator('.supplier-short-name').count(),0);
  for(const [target,code,name] of [[passport,'РР000001','Тест, passport'],[otherPassport,'АА000001','Тест, second-passport'],[num,'000001','Тест, same-digits']]){
    assert.equal(await target.locator('.supplier-code-value').textContent(),code);
    assert.equal(await target.locator('.supplier-names strong').textContent(),name);
  }
  const effectiveCodes=['00000012','00000025','0012345678','000001','РР000001','АА000001','КК000099'];
  const mapped=[];
  for(const code of effectiveCodes){
    const item=await read(page,'/api/supplier-classifications/'+encodeURIComponent(code));
    assert.equal(item.status,200);
    const effective=item.body.effective;
    const label=[effective.subject_type_label,effective.residency_label].join(' · ');
    assert.equal(await row(page,code).locator('.supplier-type-cell>span').textContent(),label);
    mapped.push([code,label]);
  }
  assert(new Set(mapped.map(([,label])=>label)).size>=4);
  const themed=[];
  for(const mode of ['light','dark']){
    await page.evaluate(theme=>window.PqmThemeUI.apply(theme),mode);
    await columns(page).waitFor();
    const color=await columns(page).evaluate(b=>[getComputedStyle(b).color,getComputedStyle(b).backgroundColor]);
    assert.notEqual(color[0],color[1]);
    await columns(page).focus();
    await page.keyboard.press('Enter');
    const dialog=page.locator('.system-width-dialog');
    await dialog.waitFor();
    assert.equal(await dialog.locator('[data-column="фактичний-тип"]').count(),1);
    await dialog.locator('.dialog-cancel').click();
    const beforeColor=await long.locator('td').first().evaluate(x=>getComputedStyle(x).backgroundColor);
    await long.locator('.supplier-registry-check').check();
    assert.equal(await header.evaluate(x=>x.indeterminate),true);
    await page.mouse.move(1,200);
    const selectedColor=await long.locator('td').first().evaluate(x=>getComputedStyle(x).backgroundColor);
    assert.notEqual(selectedColor,beforeColor);
    assert.equal(selectedColor,mode==='dark'?'rgb(32, 62, 98)':'rgb(220, 236, 255)');
    const metrics=await page.evaluate(()=>{
      const table=document.querySelector('#supplierRegistryBody'),controls=[...table.querySelectorAll('.supplier-type-cell button')];
      return {mode:document.documentElement.dataset.theme,viewport:[innerWidth,innerHeight,devicePixelRatio,visualViewport.scale],
        longRow:table.firstElementChild.getBoundingClientRect().height,
        rowHeights:[...table.children].slice(1,8).map(x=>x.getBoundingClientRect().height),
        positions:controls.map(edit=>{
          const button=edit.getBoundingClientRect(), td=edit.closest('td').getBoundingClientRect(), box=edit.previousElementSibling.getBoundingClientRect();
          return {right:td.right-button.right,center:((td.top+td.bottom)-(button.top+button.bottom))/2,gap:button.left-box.right};
        })
      };
    });
    assert.deepEqual(metrics.viewport,[1536,790,1.25,1]);
    assert.equal(metrics.mode,mode);
    assert(metrics.longRow<=87.83&&metrics.rowHeights.every(x=>x<=71),JSON.stringify(metrics.rowHeights));
    assert(metrics.positions.every(x=>Math.abs(x.right-metrics.positions[0].right)<0.5&&Math.abs(x.center)<1&&x.gap>=7.9));
    await capture(page,'PQM-V32.8-Supplier-Base-'+mode);
    await long.locator('.supplier-registry-check').uncheck();
    const pane=page.getByRole('region',{name:'Таблиця постачальників'});
    await pane.focus();
    await page.keyboard.press('End');
    await page.waitForFunction(()=>{const p=document.querySelector('.supplier-table-scroll');return p.scrollTop>0&&p.scrollHeight-p.scrollTop-p.clientHeight<2;});
    const bottom=await pane.evaluate(p=>{const r=p.querySelector('tbody tr:last-child').getBoundingClientRect(), b=p.getBoundingClientRect();
      const header=p.querySelector('th').getBoundingClientRect();return {visible:r.bottom<=b.bottom+1&&r.top>=header.bottom-1,code:p.querySelector('tbody tr:last-child').dataset.supplierCode};});
    assert(bottom.visible);
    await page.keyboard.press('Home');
    await page.waitForFunction(()=>document.querySelector('.supplier-table-scroll').scrollTop<2);
    themed.push({...metrics,selectedColor,bottom});
  }
  assert.equal(await items.count(),100);
  await header.check();
  assert.equal(await page.locator('#supplierRegistryBody .supplier-registry-check:checked').count(),100);
  const next=response(page,'/api/suppliers-registry',q=>q.get('page')==='2');
  await page.locator('#supplierRegistryNext').click();
  assert.equal((await (await next).json()).items.length,7);
  await row(page,'ТТ00990100').waitFor();
  assert.equal(await items.count(),7);
  assert.equal(await header.isChecked(),false);
  await header.check();
  assert.equal(await page.locator('#supplierRegistryBody .supplier-registry-check:checked').count(),7);
  await header.uncheck();
  const previous=response(page,'/api/suppliers-registry',q=>q.get('page')==='1');
  await page.locator('#supplierRegistryPrev').click();await previous;
  await long.waitFor();
  assert.equal(await page.locator('#supplierRegistryBody .supplier-registry-check:checked').count(),100);
  await header.uncheck();
  assert.equal(await page.locator('#supplierRegistryBody .supplier-registry-check:checked').count(),0);
  const filters={};
  for(const [id,key,value] of [['supplierRegistryType','entity_type','foreign_legal_entity'],['supplierRegistryStatus','status','not_registered']]){
    const req=response(page,'/api/suppliers-registry',q=>q.get(key)===value);
    await page.locator('#'+id).selectOption(value);
    const data=await (await req).json();
    filters[key]=data.total;
    assert(data.total>0);
    if(key==='entity_type')assert.deepEqual(data.items.map(x=>x.code),['00000025']);
    const reset=response(page,'/api/suppliers-registry',q=>!q.get(key));
    await page.locator('#'+id).selectOption('');await reset;
    await long.waitFor();
  }
  const search=response(page,'/api/suppliers-registry',q=>q.get('search')==='АА000001');
  await page.locator('#supplierRegistrySearch').fill('АА000001');
  assert.deepEqual((await (await search).json()).items.map(x=>x.code),['АА000001']);
  const resetSearch=response(page,'/api/suppliers-registry',q=>!q.get('search'));
  await page.locator('#supplierRegistrySearch').clear();
  await resetSearch;await long.waitFor();
  for(const code of ['000001','РР000001','АА000001']){
    const req=response(page,'/api/supplier-profile/'+encodeURIComponent(code));
    await row(page,code).locator('.supplier-card-action').click();
    const data=await (await req).json();
    assert.equal(data.code,code);
    await page.locator('#supplierProfileSubtitle strong').getByText(code,{exact:true}).waitFor();
    await page.locator('#supplierProfileDialog .dialog-close').click();
  }
  return {themed,types:mapped,filters,pageSizes:[100,7],profileIDs:['000001','РР000001','АА000001']};
}


async function mutations(page){
  const legal='00000012', passport='РР000001', other='АА000001', dialog=page.locator('#supplierClassificationDialog');
  const save=dialog.locator('#supplierClassificationSave');
  const show=async code=>{
    const wait=response(page,'/api/supplier-classifications/'+encodeURIComponent(code));
    await row(page,code).locator('.supplier-classification-action').click();
    const item=(await (await wait).json());
    await dialog.locator('[name="subject"]').waitFor();
    return item;
  };
  const initial=await show(legal);
  const label=()=>row(page,legal).locator('.supplier-type-cell>span').textContent();
  await dialog.locator('[name="subject"]').selectOption('individual_entrepreneur');
  await dialog.locator('[name="residency"]').selectOption('UA');
  const applied=response(page,'/api/suppliers/'+legal+'/classification',()=>true,'POST');
  await save.click();
  assert.equal((await applied).status(),200);
  await dialog.waitFor({state:'hidden'});
  await page.waitForFunction(()=>document.querySelector('#supplierRegistryBody [data-supplier-code="00000012"] .supplier-type-cell>span')?.textContent==='ФОП · Україна');
  assert.equal(await label(),'ФОП · Україна');
  const updated=await show(legal);
  assert.equal(updated.effective.revision,initial.effective.revision+1);
  assert.equal(updated.manual.subject_type,'individual_entrepreneur');
  assert(updated.history.some(event=>event.action==='set'));
  await dialog.getByText('Історія рішень',{exact:false}).click();
  assert.match(await dialog.locator('details li').textContent(),/Встановлено/);
  page.once('dialog',prompt=>prompt.accept());
  const cancelled=response(page,'/api/suppliers/'+legal+'/classification',()=>true,'POST');
  await dialog.locator('#supplierClassificationCancel').click();
  assert.equal((await cancelled).status(),200);
  await page.waitForFunction(()=>document.querySelector('#supplierRegistryBody [data-supplier-code="00000012"] .supplier-type-cell>span')?.textContent==='Юридична особа · Україна');
  await dialog.waitFor({state:'hidden'});

  for(const code of [passport,other])await row(page,code).locator('.supplier-registry-check').check();
  await page.locator('#supplierRegistryClassificationBulkOpen').click();
  await dialog.locator('[name="subject"]').selectOption('branch');
  await dialog.locator('[name="residency"]').selectOption('UA');
  const preview=response(page,'/api/supplier-classifications/bulk/preview',()=>true,'POST');
  await dialog.locator('#supplierClassificationPreview').click();
  const proposed=await preview;
  assert.equal(proposed.status(),200);
  assert.deepEqual(proposed.request().postDataJSON().supplier_codes,[other,passport]);
  assert.deepEqual((await proposed.json()).items.map(x=>x.supplier_code).sort(),[other,passport]);
  const apply=response(page,'/api/supplier-classifications/bulk/apply',()=>true,'POST');
  await save.click();
  assert.equal((await apply).status(),200);
  for(const code of [passport,other]){
    const type=row(page,code).locator('.supplier-type-cell>span');
    await type.getByText('Філія / відокремлений підрозділ · Україна',{exact:true}).waitFor();
    assert.equal(await row(page,code).locator('.supplier-registry-check').isChecked(),true);
  }
  await page.locator('#supplierRegistryClassificationBulkOpen').click();
  await dialog.locator('[name="operation"]').selectOption('cancel');
  await dialog.locator('#supplierClassificationPreview').click();
  await dialog.locator('[name="confirm"]').check();
  const cancel=response(page,'/api/supplier-classifications/bulk/apply',()=>true,'POST');
  await save.click();
  assert.equal((await cancel).status(),200);
  await dialog.waitFor({state:'hidden'});
  for(const code of [passport,other]){
    const after=(await read(page,'/api/supplier-classifications/'+encodeURIComponent(code))).body;
    assert.equal(after.manual,null);
    assert.deepEqual(after.history.map(event=>event.action).sort(),['cancel','set']);
  }
  return {individual:['set','history','cancel','refresh'],bulk:[other,passport],manualRevisions:true};
}
async function viewer(page){
  await page.evaluate(()=>window.PqmThemeUI.apply('dark'));
  assert.equal(await page.locator('#supplierRegistryBody .supplier-registry-check').count(),0);
  assert.equal(await page.locator('#supplierRegistrySelectPage').isVisible(),false);
  assert.equal(await page.locator('#supplierRegistryClassificationActions').isVisible(),false);
  assert.equal(await columns(page).count(),0);
  const item=row(page,'00000012');
  await item.getByRole('button',{name:'Переглянути класифікацію'}).click();
  const dialog=page.locator('#supplierClassificationDialog');
  await dialog.getByText('Ефективний тип',{exact:true}).waitFor();
  assert.equal(await dialog.locator('#supplierClassificationSave').isVisible(),false);
  assert.equal(await dialog.locator('[name="subject"]').count(),0);
  await dialog.getByRole('button',{name:'Закрити',exact:true}).last().click();
  const mutation=await page.evaluate(async()=> (await fetch('/api/supplier-classifications/bulk/preview',{
    method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({
      supplier_codes:['00000012'],subject_type:'branch',residency:'UA'
    })
  })).status);
  assert.equal(mutation,403);
  return {readOnly:true,mutation,columnsButton:false};
}
async function legacyPreferences(page){
  const old=['постачальник','єдрпоу-рнокпп','статус','заявок','кваліфікацій','активні','неактивні','коди-дк','остання-подія'];
  await page.evaluate(async previous=>{
    const response=await fetch('/api/admin/table-widths',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({
      table_key:'suppliersView:supplierRegistryBody',widths:{'постачальник':440},
      order:previous, columns:previous,visible:previous.filter(x=>x!=='активні')})});
    if(!response.ok)throw Error('Synthetic preference '+response.status);
  },old);
  await page.reload();
  await page.waitForFunction(()=>{
    const table=document.querySelector('#suppliersView .supplier-table'),cells=[...table.tHead.rows[0].cells];
    return table.dataset.personalWidthApplied==='1'&&cells[2].dataset.columnKey==='фактичний-тип'&&cells.find(x=>x.dataset.columnKey==='активні').hidden;
  });
  const key=row(page,'00000012');
  assert.match(await key.locator('td').nth(2).textContent(),/Юридична особа/);
  await columns(page).click();
  await page.locator('.system-width-reset').click();
  await page.locator('.system-width-dialog').waitFor({state:'hidden'});
  return {restored:true,typeColumnAdded:true};
}
(async()=>{
  const data=path.join(__dirname,'synthetic-data',randomUUID());
  const child=spawn(process.env.PQM_PYTHON,['-B','-u',path.join(__dirname,'supplier-fixture.py'),data],
    {cwd:path.join(__dirname,'candidate'),stdio:['pipe','pipe','pipe']});
  child.stderr.pipe(fs.createWriteStream(path.join(__dirname,'supplier-http.log')));
  const finish=once(child,'close');
  const browser=await chromium.launch({executablePath:process.env.PQM_CHROMIUM_EXECUTABLE});
  try{
    const line=await createInterface({input:child.stdout})[Symbol.asyncIterator]().next();
    assert(!line.done,'Synthetic supplier origin');
    const site=JSON.parse(line.value);
    const admin=await inPage(browser,site,'admin',async page=>({presentation:await presentation(page),legacy:await legacyPreferences(page)}));
    const officer=await inPage(browser,site,'officer',async page=>{
      assert.equal(await columns(page).count(),0);
      return mutations(page);
    });
    const reader=await inPage(browser,site,'viewer',viewer);
    fs.writeFileSync(path.join(out,'PQM-V32.8-Supplier-Browser-Results.json'),JSON.stringify({admin,officer,reader},null,2));
    console.log('SUPPLIER_BROWSER=PASS (admin, officer, viewer; both themes; 107 rows)');
  }finally{
    await browser.close();
    child.stdin.end();
    const [code]=await finish;assert.equal(code,0);
  }
})().catch(error=>{console.error(error);process.exitCode=1});
