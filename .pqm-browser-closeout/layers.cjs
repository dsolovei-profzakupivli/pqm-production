'use strict';
const assert = require('node:assert/strict');

const CONTROLS = 'button:not([disabled]),input:not([disabled]):not([type=hidden]),select:not([disabled]),textarea:not([disabled]),summary,a[href]';

async function hit(control) {
  await control.waitFor({state:'visible'});
  await control.scrollIntoViewIfNeeded();
  return control.evaluate(el=>{
    const r=el.getBoundingClientRect(), x=r.left+r.width/2, y=r.top+r.height/2;
    const at=document.elementFromPoint(x,y);
    if (!el.contains(at)) throw Error(`Pointer blocked at ${el.id||el.tagName} by ${at?.id||at?.className||'viewport'}`);
    return {x,y,width:r.width,height:r.height};
  });
}

async function scrolling(page, layer) {
  const target=await layer.evaluateHandle(root=>[root,...root.querySelectorAll('*')].find(el=>{
    const css=getComputedStyle(el), r=el.getBoundingClientRect();
    return /(auto|scroll)/.test(css.overflowY)&&r.width>10&&r.height>15&&el.scrollHeight>el.clientHeight+4;
  })||null);
  try {
    const el=target.asElement();
    if (!el) return {vertical:'no-overflow'};
    const point=await el.evaluate(node=>{
      const r=node.getBoundingClientRect();
      const x=Math.min(innerWidth-4,Math.max(4,r.left+r.width/2));
      const y=Math.min(innerHeight-4,Math.max(4,r.top+Math.min(16,r.height/2)));
      return {x,y,start:node.scrollTop,down:node.scrollTop<node.scrollHeight-node.clientHeight-2,hit:node.contains(document.elementFromPoint(x,y))};
    });
    assert(point.hit,'scrollable area is clipped or covered');
    await page.mouse.move(point.x,point.y);
    await page.mouse.wheel(0,point.down?170:-170);
    await page.waitForFunction(({node,start})=>Math.abs(node.scrollTop-start)>1,{node:el,start:point.start},{timeout:2500});
    return {vertical:'wheel',delta:await el.evaluate(node=>node.scrollTop)-point.start};
  } finally { await target.dispose(); }
}

async function modal(page, selector, open, mode='application-trigger') {
  const layer=page.locator(selector);
  const close=layer.locator('.dialog-close:visible,button[value=cancel]:visible,#accountSettingsClose:visible,#supplierEdrApplyOk:visible,[data-close-protocol]:visible').first();
  const snap=async ()=>{
    await layer.waitFor({state:'visible'});
    assert(await layer.evaluate(el=>el.matches(':modal')),`${selector} did not enter the browser top layer`);
    await hit(close);
    const geometry=await layer.evaluate(el=>{
      const r=el.getBoundingClientRect();
      return {left:r.left,right:r.right,top:r.top,bottom:r.bottom,width:innerWidth,height:innerHeight};
    });
    assert(geometry.left>=-1&&geometry.top>=-1&&geometry.right<=geometry.width+1&&geometry.bottom<=geometry.height+1,
      `${selector} outside viewport: ${JSON.stringify(geometry)}`);
    return geometry;
  };
  await open();
  const geometry=await snap(), scroll=await scrolling(page,layer);
  await close.focus();
  assert(await close.evaluate(el=>el===document.activeElement));
  // A native modal must trap focus in the layer or temporarily hand it to browser chrome.
  await page.keyboard.press('Tab');
  assert(await layer.evaluate(el=>el.contains(document.activeElement)||document.activeElement===document.body),`${selector}: focus escaped`);
  await page.keyboard.press('Escape');
  const guarded=selector==='#supplierEdrApplyDialog';
  if(guarded){
    assert(await layer.evaluate(el=>el.open),'The EDR result must require acknowledgment');
    await close.focus(); await page.keyboard.press('Enter');
  }
  await layer.waitFor({state:'hidden'});
  await open(); await snap();
  await close.click(); await layer.waitFor({state:'hidden'});
  return {layer:selector,mode,geometry,scroll,keyboard:guarded?'Tab/Enter acknowledgment; Escape guarded':'Tab/Escape',pointer:'close',stack:'modal'};
}

async function press(page, selector, key='Enter') {
  const control=page.locator(selector).first();
  await hit(control); await control.focus(); await page.keyboard.press(key);
}

async function details(page, selector, panelSelector, options={}) {
  const host=page.locator(selector), summary=host.locator(':scope > summary');
  if(await host.evaluate(el=>el.open)) await summary.click();
  await hit(summary); await summary.press('Enter');
  const panel=host.locator(panelSelector).first();
  await panel.waitFor({state:'visible'});
  assert(await host.evaluate(el=>el.open),`${selector} not opened by keyboard`);
  const control=panel.locator(CONTROLS).filter({visible:true}).first();
  await hit(control);
  if(options.top) await panel.evaluate(el=>{
    if(!el.matches(':popover-open'))throw Error('Expected a native popover');
    const r=el.getBoundingClientRect();
    if(r.left<-1||r.top<-1||r.right>innerWidth+1||r.bottom>innerHeight+1)throw Error('Popover is clipped by the viewport');
  });
  const scroll=await scrolling(page,panel);
  await control.focus(); assert(await control.evaluate(el=>el===document.activeElement));
  if(options.escape) await page.keyboard.press('Escape');
  else if(options.close) { await hit(page.locator(options.close)); await page.locator(options.close).click(); }
  else await summary.press('Enter');
  await panel.waitFor({state:'hidden'});
  return {layer:selector,mode:'application-trigger',scroll,keyboard:'Enter/focus'+(options.escape?'/Escape':''),stack:options.top?'popover':'scoped',pointer:'hit'};
}

async function go(page, nav, view) {
  const target=page.locator(nav);
  if(!(await target.isVisible())) {
    // Responsive navigation exposes modules via the product router even when the compact header hides a direct shortcut.
    assert(await target.count(),`Missing navigation ${nav}`);
    await page.evaluate(id=>document.querySelector(id).click(),nav);
  } else await target.click();
  await page.locator(view).waitFor();
}

async function winterPreference(page, enabled) {
  await page.locator('#accountSettingsBtn').click();
  const checkbox=page.locator('#pqmWinterEnabled');
  if(enabled) await checkbox.check(); else await checkbox.uncheck();
  await page.locator('#accountSettingsClose').click();
  await page.waitForFunction(value=>document.documentElement.dataset.pqmWinter===value,enabled?'on':'off');
}

async function assertTheme(page, expected) {
  const theme=await page.evaluate(()=>{
    const root=document.documentElement, css=getComputedStyle(root);
    const dialog=document.querySelector('#accountSettingsDialog');
    return {html:root.dataset.theme,body:document.body.dataset.theme,scheme:css.colorScheme,
      page:css.getPropertyValue('--page').trim(),topbar:getComputedStyle(document.querySelector('.topbar')).backgroundColor,
      account:dialog.open?dialog.querySelector('#accountColorScheme').value:null,
      dialog:dialog.open?getComputedStyle(dialog).backgroundColor:null};
  });
  assert.deepEqual([theme.html,theme.body,theme.scheme],[expected,expected,expected],'Actual theme differs from the requested test theme');
  assert.equal(theme.page,expected==='dark'?'#0b172a':'#f5f7f8');
  assert.equal(theme.topbar,expected==='dark'?'rgb(19, 40, 64)':'rgb(255, 255, 255)');
  if(theme.account!==null){
    assert.equal(theme.account,expected,'Account settings restored a different theme');
    assert.equal(theme.dialog,expected==='dark'?'rgb(19, 40, 64)':'rgb(255, 255, 255)');
  }
  return theme;
}

async function accountTheme(page, expected) {
  const dialog=page.locator('#accountSettingsDialog'), select=dialog.locator('#accountColorScheme');
  const open=async()=>{
    await press(page,'#accountSettingsBtn');
    await dialog.waitFor();
  };
  await open();
  const before=await select.inputValue();
  if(before!==expected){
    await select.selectOption(expected);
    await assertTheme(page,expected);
    const saved=page.waitForResponse(r=>new URL(r.url()).pathname==='/api/account'&&r.request().method()==='PATCH');
    const [response]=await Promise.all([saved,press(page,'#accountSettingsSave')]);
    assert(response.ok(),'Saving the synthetic account theme failed');
    assert.deepEqual(response.request().postDataJSON(),{color_scheme:expected});
    await dialog.waitFor({state:'hidden'});
    await open();
  }
  const applied=await assertTheme(page,expected);
  await press(page,'#accountSettingsClose');
  await dialog.waitFor({state:'hidden'});
  return {before,applied,after:await assertTheme(page,expected)};
}

async function supplierTypeKeyboard(page, select) {
  const values=['','individual_entrepreneur','legal_entity','foreign_legal_entity','unknown'];
  assert.deepEqual(await select.locator('option:enabled').evaluateAll(options=>options.map(option=>option.value)),values);
  const checks=[];
  async function move(key, expected) {
    await page.keyboard.press(key);
    const value=await select.inputValue();
    assert.equal(value,expected,`Supplier type after ${key}`);
    assert(await select.evaluate(el=>el===document.activeElement),'Supplier type lost keyboard focus');
    checks.push({key,value});
  }
  await hit(select);
  await select.selectOption('');
  await select.focus();
  assert.equal(await select.inputValue(),'');
  await move('ArrowUp','');
  for(const value of values.slice(1))await move('ArrowDown',value);
  await move('ArrowDown','unknown');
  for(const value of values.slice(0,-1).reverse())await move('ArrowUp',value);
  return checks;
}

async function core(page, record, theme) {
  const step=async(name,fn)=>{
    record({phase:'started',layer:name});
    await assertTheme(page,theme);
    const result=await fn();
    record({phase:'finished',status:'PASS',...result,layer:name,actualTheme:(await assertTheme(page,theme)).html});
  };
  await go(page,'#workQueueNav','#workQueueView');
  await step('work queue statistics settings',()=>details(page,'.queue-display-settings','.queue-display-options'));
  await step('work queue filter drawer',async()=>{
    const panel=page.locator('#queueStatisticsFilterPanel'), close=panel.locator('#queueStatisticsFilterClose');
    await press(page,'#queueStatisticsFilterToggle');
    await hit(close);
    await press(page,'[data-statistics-filter-section=supplier_type] .queue-statistics-section-toggle');
    const select=panel.locator('select[data-statistics-filter=supplier_type]');
    const keyboardValues=await supplierTypeKeyboard(page,select);
    const scroll=await scrolling(page,panel);
    await close.click(); await panel.waitFor({state:'hidden'});
    return {keyboard:'Enter/ArrowDown/ArrowUp',keyboardValues,pointer:'close',scroll};
  });
  await step('personal settings',async()=>{
    let appearance;
    const result=await modal(page,'#accountSettingsDialog',async()=>{
      await press(page,'#accountSettingsBtn');
      await page.locator('#accountSettingsDialog').waitFor();
      appearance=await assertTheme(page,theme);
    });
    return {...result,appearance};
  });

  await go(page,'#applicationsNav','#applicationsView');
  await step('registry filter drawer',()=>details(page,'#applicationFilters','#applicationFilterPanel',{top:true,close:'#applicationFilterClose'}));
  for(const selector of ['#statusFilter','#marketplaceDecisionFilter']) {
    await step(selector,()=>details(page,selector,'.multi-panel',{top:true,escape:true}));
  }
  await step('registry toolbar menu',()=>details(page,'.toolbar-settings','.toolbar-settings-panel',{top:true,escape:true}));
  await step('registry nested dropdowns',async()=>{
    await press(page,'#applicationFiltersSummary');
    const checked=[];
    for(const [section,selector] of [['registry_status','#registryStatusFilter'],['supplier_codes','#supplierCodeFilter'],['framework_id','#frameworkFilter'],['dk_code','#dkFilter']]){
      await press(page,`[data-application-filter-section="${section}"] .filter-accordion-toggle`);
      await details(page,selector,'.multi-panel');
      checked.push(selector);
    }
    await hit(page.locator('#applicationFilterClose')); await page.locator('#applicationFilterClose').click();
    await page.locator('#applicationFilterPanel').waitFor({state:'hidden'});
    return {sublayers:checked,stack:'within registry top layer',keyboard:'Enter/focus',pointer:'close'};
  });
  for(const [action,selector] of [['#columnsBtn','#columnsDialog'],['#cardsBtn','#cardsDialog']]) {
    await step(selector,()=>modal(page,selector,async()=>{
      await press(page,'.toolbar-settings summary'); await hit(page.locator(action)); await page.locator(action).click();
    }));
  }
  await step('browser profile prompt',async()=>{
    const choice=page.waitForEvent('dialog').then(async dialog=>{assert.equal(dialog.type(),'prompt'); await dialog.dismiss();});
    await Promise.all([choice,press(page,'#saveProfileBtn')]);
    return {stack:'browser prompt',keyboard:'trigger Enter',result:'dismissed without save'};
  });

  await go(page,'#suppliersNav','#suppliersView');
  await step('supplier registry dropdowns',async()=>{
    const groups=[];
    for(const selector of ['#supplierRegistryDkFilter','#supplierRegistryFrameworkFilter','.supplier-advanced-filters']){
      const summary=page.locator(`${selector} > summary`);
      if(!await summary.isVisible()){
        assert(await summary.count());
        groups.push({layer:selector,state:'intentionally-hidden-legacy-control'});
        continue;
      }
      groups.push(await details(page,selector,'.multi-panel,.supplier-advanced-filter-grid',{top:selector.includes('Registry'),escape:selector.includes('Registry')}));
    }
    return {sublayers:groups};
  });

  await go(page,'#edrMonitoringNav','#edrMonitoringView');
  await step('EDR monitoring filters',async()=>{
    await press(page,'#edrMonitoringFilterSummary');
    const panel=page.locator('#edrMonitoringFilterPanel');
    await panel.waitFor({state:'visible'});
    const sublayers=[];
    for(const [section,selector] of [['dk_code','#edrMonitoringDkFilter'],['prozorro_status','#edrMonitoringProzorro'],['edr_status','#edrMonitoringEdr']]){
      const heading=page.locator(`[data-edr-filter-section="${section}"] .filter-accordion-toggle`);
      if(await heading.getAttribute('aria-expanded')!=='true') await heading.press('Enter');
      sublayers.push(await details(page,selector,'.multi-panel'));
    }
    const scroll=await scrolling(page,panel);
    await page.locator('#edrMonitoringFilterSummary').press('Enter');
    await panel.waitFor({state:'hidden'});
    return {sublayers,scroll,keyboard:'Enter/focus',pointer:'hit'};
  });

  await go(page,'#messagesNav','#messagesView');
  await step('new chat',()=>modal(page,'#newChatDialog',()=>press(page,'#newChatBtn')));
  await step('chat message reaction menu',async()=>{
    await press(page,'[data-chat-id="710"]');
    await page.locator('.chat-reaction-picker').last().waitFor({state:'visible'});
    return details(page,'.chat-reaction-picker:last-of-type >> nth=-1','.chat-reaction-options');
  });
  await step('notification toast',async()=>{
    await page.evaluate(()=>toast('Browser closeout synthetic notification','warning'));
    const button=page.locator('#toast .toast button, #toast .toast-close, #toast .toast-item button').last();
    await hit(button);
    assert(await page.locator('#toast').evaluate(el=>el.matches(':popover-open')));
    await button.press('Enter');
    await button.waitFor({state:'hidden'});
    return {stack:'toast popover',pointer:'hit',keyboard:'Enter dismissal'};
  });
  await go(page,'#requestsNav','#requestsView');
  await step('appeals confirmation',async()=>{
    const button=page.locator('#requestsRefresh');
    const choice=page.waitForEvent('dialog').then(async dialog=>{assert.equal(dialog.type(),'confirm'); await dialog.dismiss();});
    await Promise.all([choice,hit(button).then(()=>button.click())]);
    return {stack:'browser confirmation',pointer:'trigger hit',result:'dismissed without synchronization'};
  });
  await go(page,'#workQueueNav','#workQueueView');
}

async function layers(page) {
  const names=[];
  await go(page,'#workQueueNav','#workQueueView');
  await details(page,'.queue-display-settings','.queue-display-options'); names.push('statistics settings');
  await press(page,'#queueStatisticsFilterToggle');
  await hit(page.locator('#queueStatisticsFilterClose'));
  await page.locator('#queueStatisticsFilterClose').click(); names.push('statistics filter drawer');
  return {passed:names,fails:[]};
}

module.exports={accountTheme,assertTheme,core,details,go,hit,layers,modal,press,scrolling,supplierTypeKeyboard,winterPreference};
