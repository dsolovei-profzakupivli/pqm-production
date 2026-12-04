'use strict';
const assert = require('node:assert/strict');

async function catCalendar(page, emit, winterPreference, accountTheme, assertTheme) {
  const state = () => page.evaluate(() => ({
    winter: document.documentElement.dataset.pqmWinter,
    early: document.documentElement.dataset.pqmSandboxWinterEarlyAccess ?? null,
    environment: document.documentElement.dataset.pqmEnvironment,
    cat: document.documentElement.dataset.pqmCat,
    available: !document.querySelector('#pqmWinterEnabled').disabled,
    badgeOrSnow: document.querySelector('#workQueueView').dataset.pqmWinter ?? null
  }));
  async function waitWinter(expected) {
    await page.waitForFunction(value => document.documentElement.dataset.pqmWinter === value, expected);
  }
  async function follow(label, theme) {
    const themeObserved=await assertTheme(page,theme);
    const gaze = page.locator('#pqmHalloweenCatEyes .pqm-cat-gaze');
    await gaze.waitFor();
    const school = await gaze.evaluate(e => {
      const box = e.getBoundingClientRect();
      return {x:Math.max(5, box.x + 40), y:Math.max(5, box.y + 10)};
    });
    const transform = () => gaze.evaluate(e => {
      const t = getComputedStyle(e).transform;
      return t === 'none' ? 0 : new DOMMatrix(t).m41;
    });
    await page.mouse.move(school.x+500, school.y);
    await page.waitForFunction(() => {
      const e=document.querySelector('#pqmHalloweenCatEyes .pqm-cat-gaze');
      const t=getComputedStyle(e).transform;
      return t!=='none' && new DOMMatrix(t).m41>2;
    });
    const right = await transform();
    await page.evaluate(() => document.dispatchEvent(new PointerEvent('pointerleave')));
    await page.waitForFunction(() => {
      const e=document.querySelector('#pqmHalloweenCatEyes .pqm-cat-gaze');
      const t=getComputedStyle(e).transform;
      return t!=='none' && e.getAnimations().some(a=>a.effect.getTiming().duration===360);
    });
    await page.waitForFunction(() => {
      const e=document.querySelector('#pqmHalloweenCatEyes .pqm-cat-gaze');
      return !e.getAnimations().some(a=>a.effect.getTiming().duration===360);
    });
    emit({check:'cat cursor and neutral animation',label,right,themeObserved,...await state()});
  }
  if(process.argv.includes('--early-boundaries')){
    const earlyExpected=process.env.PQM_SANDBOX_WINTER_EARLY_ACCESS==='1';
    const activate=async (time,expected,label)=>{
      await page.clock.setFixedTime(new Date(time));
      await page.evaluate(()=>window.dispatchEvent(new Event('focus')));
      await waitWinter(expected);
      const observed=await state();
      const kyiv=await page.evaluate(()=>new Intl.DateTimeFormat('en-GB',{timeZone:'Europe/Kyiv',dateStyle:'short',timeStyle:'medium',hourCycle:'h23'}).format(new Date()));
      assert.equal(observed.environment,'sandbox');
      assert.equal(observed.early,earlyExpected?'on':null);
      if(label.startsWith('first Kyiv'))assert(kyiv.endsWith('00:00:00'),kyiv);
      emit({check:label,time,kyiv,timezone:'Europe/Kyiv',...observed});
    };
    await activate('2026-12-05T21:59:59.999Z',earlyExpected?'on':'off','one millisecond before winter');
    if(earlyExpected){
      await winterPreference(page,false);
      await waitWinter('off');
      assert.equal((await state()).cat,'on');
      emit({check:'early switch respects opt-out',...await state()});
      await winterPreference(page,true);
    }
    await activate('2026-12-05T22:00:00.000Z','on','first Kyiv winter millisecond');
    await activate('2027-01-14T22:00:00.000Z','off','first Kyiv post-season millisecond');
    emit({check:'Sandbox early-access matrix',status:'PASS'});
    return;
  }
  await accountTheme(page,'light');
  await waitWinter('on');
  await follow('light winter Work Queue','light');
  await winterPreference(page,false);
  await accountTheme(page,'dark');
  await waitWinter('off');
  await follow('dark winter opted out Work Queue','dark');
  await page.reload();
  await page.locator('#applicationShell').waitFor();
  await waitWinter('off');
  await follow('dark opted out after reload','dark');
  await winterPreference(page,true);
  await waitWinter('on');
  await page.clock.setFixedTime(new Date('2027-01-14T21:59:59.999Z'));
  await page.evaluate(()=>window.dispatchEvent(new Event('focus')));
  await waitWinter('on');
  emit({check:'last Kyiv season millisecond',...await state()});
  await page.clock.setFixedTime(new Date('2027-01-14T22:00:00.000Z'));
  await page.evaluate(()=>window.dispatchEvent(new Event('focus')));
  await waitWinter('off');
  const cut=await state();
  assert.equal(cut.cat,'on');
  assert.equal(cut.available,false);
  emit({check:'first Kyiv post-season millisecond',...cut});
  await page.locator('#applicationsNav').click();
  await follow('dark post-season Registry','dark');
  await accountTheme(page,'light');
  await page.locator('#messagesNav').click();
  await follow('light post-season messages','light');
  await page.waitForFunction(()=>{
    const lids=[...document.querySelectorAll('#pqmHalloweenCatEyes .pqm-cat-lids')];
    return lids.length===2 && lids.every(e=>+getComputedStyle(e).opacity>.25);
  },undefined,{timeout:20000});
  emit({check:'natural bilateral blink in light post-season messages',...await state()});
  await page.clock.setFixedTime(new Date('2027-07-01T12:00:00Z'));
  await page.evaluate(()=>window.dispatchEvent(new Event('focus')));
  await waitWinter('off');
  assert.equal((await state()).cat,'on');
  await follow('light midsummer messages','light');
  emit({check:'cat calendar assertions',status:'PASS'});
}

module.exports = {catCalendar};
