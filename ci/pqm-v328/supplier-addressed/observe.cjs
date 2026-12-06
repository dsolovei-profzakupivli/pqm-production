'use strict';

const fs = require('node:fs');
const {chromium} = require('playwright');

function installBrowserProbe() {
  const trace = [];
  const snapshot = () => {
    const pane = document.querySelector('#suppliersView .supplier-table-scroll[role=region]');
    const first = document.querySelector('.supplier-table-scroll');
    const active = document.activeElement;
    const last = pane?.querySelector('tbody tr:last-child');
    const row = last?.getBoundingClientRect();
    const body = pane?.getBoundingClientRect();
    const header = pane?.querySelector('th')?.getBoundingClientRect();
    const bounds = box => box && {top:box.top, bottom:box.bottom, left:box.left, right:box.right};
    return {
      mode: document.documentElement.dataset.theme,
      focus: active && {tag:active.tagName, id:active.id, className:active.getAttribute('class')},
      focusInRegion: Boolean(pane && pane.contains(active)),
      activeIsRegion: Boolean(pane && active === pane),
      firstIsRegion: Boolean(pane && first === pane),
      firstScrollTop: first?.scrollTop,
      firstScrollHeight: first?.scrollHeight,
      firstClientHeight: first?.clientHeight,
      scrollTop: pane?.scrollTop, scrollHeight: pane?.scrollHeight, clientHeight: pane?.clientHeight,
      pageScrollY: window.scrollY, panelHidden: pane?.closest('#suppliersView')?.hidden,
      panelVisible: Boolean(pane?.checkVisibility() && body?.width && body?.height),
      lastRow: last?.dataset.supplierCode,
      lastRowFullyVisible: Boolean(row && body && header && row.height && row.bottom <= body.bottom+1 && row.top >= header.bottom-1),
      panelBounds: bounds(body), lastRowBounds: bounds(row), headerBounds: bounds(header)
    };
  };
  const record = (type, details={}) => {
    if(trace.length === 400) trace.shift();
    trace.push({type, time:performance.now(), ...snapshot(), ...details});
  };
  window.__pqmScrollProbe = {snapshot, trace, record};
  document.addEventListener('keydown', event => {
    if (!['End','Home'].includes(event.key)) return;
    const pane = document.querySelector('#suppliersView .supplier-table-scroll[role=region]');
    record('keydown', {key:event.key, trusted:event.isTrusted, targetInRegion:Boolean(pane?.contains(event.target)),
      target:{tag:event.target?.tagName,id:event.target?.id,className:event.target?.getAttribute('class')}});
  }, true);
  window.addEventListener('keydown', event => {
    if (['End','Home'].includes(event.key)) record('keydown-bubble', {key:event.key, defaultPrevented:event.defaultPrevented});
  });
  document.addEventListener('focusin', event => {
    if (event.target?.closest?.('#suppliersView')) record('focusin');
  }, true);
  document.addEventListener('scroll', event => {
    if (event.target === document || event.target?.matches?.('.supplier-table-scroll')) record('scroll');
  }, true);
}

const launch = chromium.launch.bind(chromium);
chromium.launch = async (...launchArgs) => {
  const browser = await launch(...launchArgs);
  const newContext = browser.newContext.bind(browser);
  browser.newContext = async (...contextArgs) => {
    const context = await newContext(...contextArgs);
    await context.addInitScript(installBrowserProbe);
    const newPage = context.newPage.bind(context);
    context.newPage = async (...pageArgs) => {
      const page = await newPage(...pageArgs);
      const press = page.keyboard.press.bind(page.keyboard);
      page.keyboard.press = async (key, ...args) => {
        if (['Home','End'].includes(key)) await page.evaluate(value => window.__pqmScrollProbe.record('before-key',{key:value}), key);
        return press(key, ...args);
      };
      const wait = page.waitForFunction.bind(page);
      page.waitForFunction = async (fn, ...args) => {
        const source = String(fn);
        if (!source.includes('scrollTop') || !/scrollHeight|\.supplier-table-scroll|\.scrollTop\s*<\s*2/.test(source)) return wait(fn, ...args);
        const stage = source.includes('scrollHeight') ? 'End' : 'Home';
        const log = async (outcome, error) => {
          try {
            const state = await page.evaluate(() => ({snapshot:window.__pqmScrollProbe.snapshot(),trace:window.__pqmScrollProbe.trace}));
            fs.appendFileSync(process.env.PQM_SUPPLIER_TRACE,JSON.stringify({stage,outcome,error,...state})+'\n');
          } catch (diagnostic) {
            fs.appendFileSync(process.env.PQM_SUPPLIER_TRACE,JSON.stringify({stage,outcome,error,diagnostic:String(diagnostic)})+'\n');
          }
        };
        try {
          const result = await wait(fn, ...args);
          await log('PASS');
          return result;
        } catch (error) {
          await log('FAIL', {name:error.name,message:error.message,stack:error.stack});
          await page.screenshot({path:process.env.PQM_SUPPLIER_TRACE+'.timeout.png',scale:'css',timeout:5000}).catch(()=>{});
          throw error;
        }
      };
      return page;
    };
    return context;
  };
  return browser;
};
