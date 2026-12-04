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

async function clickStableChat(page, selector, record) {
  const button=page.locator(selector);
  await button.waitFor({state:'visible'});
  const geometry=()=>page.evaluate(selector=>{
    const target=document.querySelector(selector), header=document.querySelector('.topbar');
    const rect=target?.getBoundingClientRect(), at=rect&&document.elementFromPoint(rect.x+rect.width/2,rect.y+rect.height/2);
    return {button:rect?.toJSON()||null,topbar:header?.getBoundingClientRect().toJSON()||null,
      point:rect?{x:rect.x+rect.width/2,y:rect.y+rect.height/2}:null,scrollY,
      hit:at?{tag:at.tagName,id:at.id,className:typeof at.className==='string'?at.className:null,
        target:target.contains(at),topbar:header?.contains(at)??false}:null};
  },selector);
  record({phase:'chat-geometry',stage:'before-actionability',...await geometry()});
  try {
    // Trial uses ordinary Playwright actionability and scrolling. It performs no click.
    await button.click({trial:true,timeout:6500});
    await page.evaluate(async selector=>{
      let previous=null, box=null, stable=0;
      const deadline=performance.now()+2000;
      while(performance.now()<deadline){
        await new Promise(requestAnimationFrame);
        const el=document.querySelector(selector), r=el?.getBoundingClientRect();
        const current=r&&[r.x,r.y,r.width,r.height].join(',');
        stable=el?.isConnected&&r.width>0&&r.height>0&&el===previous&&current===box?stable+1:0;
        if(stable===3)return;
        previous=el; box=current;
      }
      throw Error('Chat button did not stabilize across animation frames');
    },selector);
    const stable=await geometry();
    record({phase:'chat-geometry',stage:'stable-before-click',...stable});
    assert(stable.hit?.target,'Stable chat button does not receive its center pointer');
    await page.evaluate(selector=>{
      window.pqmCloseoutPointer=null;
      window.pqmCloseoutPointerListener=event=>{
        const button=document.querySelector(selector), topbar=document.querySelector('.topbar');
        window.pqmCloseoutPointer={point:{x:event.clientX,y:event.clientY},
          button:button?.getBoundingClientRect().toJSON()??null,topbar:topbar?.getBoundingClientRect().toJSON()??null,
          target:button?.contains(event.target)??false,scrollY};
      };
      document.addEventListener('pointerdown',window.pqmCloseoutPointerListener,{capture:true,once:true});
    },selector);
    try {
      await button.click({timeout:6500});
      const actual=await page.evaluate(()=>window.pqmCloseoutPointer);
      record({phase:'chat-geometry',stage:'actual-pointerdown',...actual});
      assert(actual?.target,'Actual pointer did not reach the chat button');
    }finally{
      await page.evaluate(()=>{
        document.removeEventListener('pointerdown',window.pqmCloseoutPointerListener,true);
        delete window.pqmCloseoutPointerListener;
        delete window.pqmCloseoutPointer;
      });
    }
  }catch(error){
    record({phase:'chat-geometry',stage:'failed',...await geometry()});
    throw error;
  }
}

async function core(page, record, theme) {
  const step=async(name,fn)=>{
    record({phase:'started',layer:name});
    await assertTheme(page,theme);
    const result=await fn();
    record({phase:'finished',status:'PASS',...result,layer:name,actualTheme:(await assertTheme(page,theme)).html});
  };
  await go(page,'#messagesNav','#messagesView');
  await step('chat message reaction menu',async()=>{
    await clickStableChat(page,'#chatThreadList button[data-chat-id="710"]',record);
    const selector='#chatMessages .chat-message-row[data-message-id="71017"] .chat-reaction-picker';
    await page.locator(selector).waitFor({state:'visible'});
    return details(page,selector,'.chat-reaction-options');
  });
  await step('notification toast',async()=>{
    await page.evaluate(()=>toast('Browser closeout synthetic notification','warning'));
    const button=page.locator('#toast .toast').filter({hasText:'Browser closeout synthetic notification'}).locator('button');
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

module.exports={accountTheme,assertTheme,clickStableChat,core,go,modal,press,winterPreference};
