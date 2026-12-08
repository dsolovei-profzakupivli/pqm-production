'use strict';

const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const {spawn} = require('node:child_process');
const {createInterface} = require('node:readline');
const {setTimeout: pause} = require('node:timers/promises');
const {createHash} = require('node:crypto');
const {gzipSync} = require('node:zlib');

const THEMES = ['light', 'dark'];
const VARIANTS = ['base', 'pre-bindResize', 'final'];
const ORDERS = VARIANTS.flatMap(a => VARIANTS.filter(b => b !== a).map(b => [a, b, VARIANTS.find(c => c !== a && c !== b)]));
const DATE = '2026-12-08T11:00:00+02:00';
const CORE = ['landscape', 'snowman', 'cap', 'star', 'hat', 'redBauble', 'greenBauble'];
const SEASONAL = /^\/(?:pqm_winter(?:_render)?\.(?:js|css)|pqm_(?:cat|decorations)[^/]*\.js|halloween[^/]*\.(?:js|css)|assets\/(?:winter|pqm-seasonal)\/)/;
const FRAME = /\/frame-\d+\.webp$/;
const VIEW = {
  registry: {query:'applications', api:'/api/applications', click:'#applicationFiltersSummary', opened:'#applicationFilters[open]'},
  statistics: {query:'workQueue', api:'/api/uo-work-queue:application-statistics', click:'#queueStatisticsFilterToggle', opened:'#queueStatisticsFilterToggle[aria-expanded="true"]'},
};

class Blocked extends Error {}
function write(dir, file, value) {
  fs.writeFileSync(path.join(dir, file), JSON.stringify(value, null, 2) + '\n');
}
function asStatus(error) {
  if (error instanceof assert.AssertionError || error.name === 'TimeoutError') return 'FAIL';
  return 'BLOCKED';
}
function line(reader, ms = 20000) {
  return Promise.race([reader.next(), pause(ms, null, {ref:false}).then(() => {
    throw new Blocked('Fixture control pipe timed out or tracing data is missing');
  })]).then(row => {
    if (row.done) throw new Blocked('Fixture process closed before replying');
    return JSON.parse(row.value);
  });
}
async function poll(action, reason, ms = 10000, ErrorType = assert.AssertionError) {
  const deadline = Date.now() + ms;
  while (Date.now() < deadline) {
    const value = await action();
    if (value) return value;
    await pause(40);
  }
  throw ErrorType === assert.AssertionError ? new ErrorType({message:reason}) : new ErrorType(reason);
}
function originRows(dir) {
  const file = path.join(dir, 'origin.jsonl');
  if (!fs.existsSync(file)) return [];
  const text = fs.readFileSync(file, 'utf8');
  return text.slice(0, text.lastIndexOf('\n') + 1).split('\n').filter(Boolean).map(JSON.parse);
}
function phase(dir, name) {
  const temporary = path.join(dir, 'phase.new');
  fs.writeFileSync(temporary, name);
  fs.renameSync(temporary, path.join(dir, 'phase.txt'));
}
function digest(buffer) {
  return createHash('sha256').update(buffer).digest('hex');
}

async function withFixture(source, dir, theme, mode, action) {
  phase(dir, 'cold');
  const childLog = fs.openSync(path.join(dir, 'fixture.stderr.log'), 'w');
  const child = spawn(process.env.PQM_PYTHON || 'python', ['-B', '-u', path.join(__dirname, 'fixture.py'), source, dir, theme, mode], {
    stdio:['pipe','pipe',childLog],
  });
  const done = new Promise(resolve => {
    child.on('error', error => resolve({error:String(error)}));
    child.on('exit', (code, signal) => resolve({code, signal}));
  });
  child.stdin.on('error', () => {});
  const reader = createInterface({input:child.stdout})[Symbol.asyncIterator]();
  let password;
  let error;
  let value;
  try {
    const fixture = await line(reader);
    password = fixture.password;
    assert.match(fixture.origin, /^http:\/\/127\.0\.0\.1:\d+$/);
    try {
      const response = await fetch(fixture.origin, {signal:AbortSignal.timeout(10000)});
      if (response.status !== 200) throw new Error('origin document HTTP ' + response.status);
      const body = Buffer.from(await response.arrayBuffer());
      assert.match(fixture.productionHtmlSha256, /^[a-f0-9]{64}$/);
      assert.equal(createHash('sha256').update(body).digest('hex'),fixture.productionHtmlSha256,'Actual Production HTTP HTML');
      assert(!body.includes(Buffer.from('id="pqmSandboxTheme"')), 'No Sandbox HTML decoration');
      write(dir,'production-http-proof.json',{status:'PASS',bodySha256:fixture.productionHtmlSha256});
    } catch (cause) {
      const detail = cause.cause?.code || cause.name;
      throw new Blocked('Real loopback HTTP preflight failed: ' + cause.message + ' (' + detail + ')');
    }
    // Keep the preflight separate from the navigation and cache evidence.
    phase(dir, 'prime');
    const cpu = async pids => {
      child.stdin.write('cpu' + (pids ? ' ' + JSON.stringify(pids) : '') + '\n');
      const response = await line(reader, 3000);
      if (!Number.isFinite(response.cpu)) throw new Blocked('Invalid server CPU sample');
      return pids ? response : response.cpu;
    };
    value = await action({...fixture, cpu});
  } catch (cause) {
    error = cause;
    if (password) {
      error.message = error.message.replaceAll(password, '[redacted]');
      error.stack = error.stack?.replaceAll(password, '[redacted]');
    }
  } finally {
    child.stdin.end();
    let cleanup = await Promise.race([done, pause(10000, null, {ref:false})]);
    if (!cleanup) {
      child.kill();
      cleanup = await Promise.race([done, pause(2000, {code:null, signal:'unconfirmed'}, {ref:false})]);
    }
    fs.closeSync(childLog);
    write(dir, 'cleanup.json', cleanup);
    if (!error && cleanup.code !== 0) error = new Blocked('Fixture shutdown or temporary storage cleanup failed');
  }
  if (error) throw error;
  return value;
}

function installSeasonDate(iso) {
  // Only the calendar clock is shifted. Keep native timers, performance and CDP.
  const NativeDate = Date;
  const installedAt = NativeDate.now();
  const anchor = NativeDate.parse(iso);
  if (!Number.isFinite(anchor)) throw new Error('Invalid seasonal fixture date');
  const now = () => anchor + NativeDate.now() - installedAt;
  window.Date = new Proxy(NativeDate, {
    construct(target, args, newTarget) {
      return Reflect.construct(target, args.length ? args : [now()], newTarget);
    },
    apply() { return new NativeDate(now()).toString(); },
    get(target, key, receiver) {
      return key === 'now' ? now : Reflect.get(target, key, receiver);
    },
  });
}

function installProbe({diagnostic, winter}) {
  performance.setResourceTimingBufferSize(4096);
  const marks = {};
  const count = {additions:{}, decodes:[], animations:[], verifiedFrames:[], lifecycle:[]};
  const tasks = [];
  window.startupProbe = {marks, tasks, count};
  const stamp = (key, when = performance.now()) => {
    if (marks[key] === undefined) marks[key] = when;
  };
  const navigation = performance.getEntriesByType('navigation')[0];
  marks.navigation = navigation?.startTime ?? 0;
  if (PerformanceObserver.supportedEntryTypes.includes('longtask')) {
    new PerformanceObserver(list => {
      for (const e of list.getEntries()) tasks.push({at:e.startTime, duration:e.duration});
    }).observe({type:'longtask', buffered:true});
  }
  if (!winter) localStorage.setItem('pqm.winter.enabled.v1', '0');
  function measureReady() {
    const root = document.documentElement;
    const shell = document.querySelector('#applicationShell');
    if (root?.dataset.pqmBoot === 'ready' && shell && !shell.hidden) {
      if (marks.shell === undefined) {
        stamp('shell');
        performance.mark('pqm-ci-shell');
      }
      if (document.querySelector('#applicationsTable tbody tr[data-id^="startup-"]')) stamp('registryData');
      const statistic = document.querySelector('#queueStatisticsKpis button strong');
      if (statistic?.textContent.trim() && /^\d/.test(statistic.textContent.trim()) &&
          !document.querySelector('#queueStatisticsFilterToggle')?.disabled) stamp('statisticsData');
      if (root.dataset.pqmWinterMotion === 'on') stamp('ambient');
      if (document.querySelector('.winter-cat-hat.winter-hat-moving canvas')) stamp('cloth');
      if (document.querySelector('#applicationsTable[data-resize-bound="1"]')) stamp('resizeBound');
    }
  }
  if (diagnostic) {
    const observedNodes = new WeakSet();
    const selector = '#winter-landscape,#winter-nav-cap,#winter-nav-star,#winter-snowman,#winter-sleigh,#winter-snow,#winter-tree-light,#pqmWinterEnabled';
    document.addEventListener('animationstart', event => {
      if (event.target.closest('#winter-sleigh,#winter-snow,#winter-tree-light,.winter-cat-hat') &&
          count.animations.length < 200) count.animations.push({name:event.animationName, at:performance.now()});
    }, true);
    const original = HTMLImageElement.prototype.decode;
    window.addEventListener('focus', event => count.lifecycle.push({event:'focus', trusted:event.isTrusted, at:performance.now()}));
    document.addEventListener('visibilitychange', event => count.lifecycle.push({event:document.visibilityState, trusted:event.isTrusted, at:performance.now()}));
    HTMLImageElement.prototype.decode = function (...args) {
      const frame = /\/frame-\d+\.webp(?:\?|$)/.test(this.src);
      if (frame) {
        const url = new URL(this.src).pathname;
        count.decodes.push({url, at:performance.now()});
        const decoded = Reflect.apply(original, this, args);
        decoded.then(() => count.verifiedFrames.push(url), () => {});
        return decoded;
      }
      return Reflect.apply(original, this, args);
    };
    const decorTimer = setInterval(() => {
      const root = document.documentElement;
      const loaded = sel => {
        const image = document.querySelector(sel);
        return image?.complete && image.naturalWidth > 0 && !image.hidden && !image.parentElement.hidden;
      };
      if (root?.dataset.pqmWinter !== 'on') return;
      const landscape = document.getElementById('winter-landscape');
      const background = landscape && getComputedStyle(landscape, '::before').backgroundImage;
      const selected = background?.match(/\/assets\/winter\/(?:night|day)\.jpg/)?.[0];
      if (selected && performance.getEntriesByType('resource').some(r => new URL(r.name).pathname === selected && r.responseEnd > 0)) stamp('landscape');
      if (loaded('#winter-snowman img')) stamp('snowman');
      if (loaded('#winter-nav-cap')) stamp('cap');
      if (loaded('#winter-nav-star img')) stamp('star');
      if (loaded('.winter-cat-hat img') || document.querySelector('.winter-cat-hat canvas')) stamp('hat');
      if (document.querySelector('#requestsNav')?.dataset.winterBaubleReady === '1') stamp('redBauble');
      if (document.querySelector('#operationalTasksNav')?.dataset.winterBaubleReady === '1') stamp('greenBauble');
      if (['landscape','snowman','cap','star','hat','redBauble','greenBauble'].every(key => marks[key] !== undefined)) clearInterval(decorTimer);
    }, 30);
    new MutationObserver(batch => {
      for (const item of batch) for (const element of item.addedNodes) {
        if (element.nodeType !== Node.ELEMENT_NODE) continue;
        for (const node of [...(element.matches(selector) ? [element] : []), ...element.querySelectorAll(selector)]) {
          if (observedNodes.has(node)) continue; // Moving a node is not mounting another controller.
          observedNodes.add(node);
          count.additions[node.id] = (count.additions[node.id] || 0) + 1;
        }
      }
    }).observe(document, {childList:true, subtree:true});
  }
  const observer = new MutationObserver(measureReady);
  observer.observe(document, {subtree:true, childList:true, attributes:true,
    attributeFilter:['hidden','disabled','data-pqm-boot','data-pqm-winter-motion','data-resize-bound']});
}

async function browserPage(fixture, dir, options, run) {
  const {chromium} = require('playwright');
  const browser = await chromium.launch({
    executablePath:process.env.GITHUB_ACTIONS ? undefined : process.env.PQM_CHROMIUM_EXECUTABLE,
    args:['--proxy-server=http://127.0.0.1:1', '--proxy-bypass-list=127.0.0.1', '--disable-background-timer-throttling'],
  });
  let page;
  const requests = new Map();
  const observations = [];
  try {
    const context = await browser.newContext({viewport:{width:1536,height:790}, deviceScaleFactor:1.25,
      timezoneId:'Europe/Kyiv', reducedMotion:options.reduced ? 'reduce' : 'no-preference'});
    page = await context.newPage();
    page.setDefaultTimeout(15000);
    await page.addInitScript(installSeasonDate, DATE);
    await page.addInitScript(installProbe, options);
    page.on('pageerror', error => observations.push({phase:'pageerror', reason:error.message}));
    const cdp = await context.newCDPSession(page);
    let label = 'prime';
    const update = (id, data) => {
      const entry = requests.get(id);
      if (entry) Object.assign(entry, data);
    };
    if (options.network) {
      await cdp.send('Network.enable');
      cdp.on('Network.requestWillBeSent', event => {
        const url = new URL(event.request.url);
        if (url.origin !== fixture.origin) return;
        requests.set(event.requestId, {label, path:url.pathname, query:SEASONAL.test(url.pathname) ? url.search : '',
          summary:url.searchParams.get('summary'), method:event.request.method, at:event.wallTime * 1000,
          type:event.type, id:event.requestId});
      });
      cdp.on('Network.requestServedFromCache', e => update(e.requestId, {cacheEvent:true}));
      cdp.on('Network.responseReceived', e => update(e.requestId, {
        status:e.response.status, disk:e.response.fromDiskCache, worker:e.response.fromServiceWorker,
        cacheControl:Object.entries(e.response.headers).find(([key]) => key.toLowerCase() === 'cache-control')?.[1],
        atResponse:e.timestamp,
      }));
      cdp.on('Network.loadingFinished', e => update(e.requestId, {bytes:e.encodedDataLength}));
      cdp.on('Network.loadingFailed', e => update(e.requestId, {failed:e.errorText}));
    }
    const segment = name => { phase(dir, name); label = name; };
    write(dir, 'browser.json', {version:browser.version(), playwright:require('playwright/package.json').version,
      node:process.version, platform:process.platform, cpuCount:require('node:os').availableParallelism(),
      date:DATE, viewport:[1536,790], dpr:1.25, ...options});
    const value = await run({browser, page, cdp, requests, segment});
    assert.deepEqual(observations, [], 'Unhandled browser errors');
    return value;
  } finally {
    write(dir, 'network.json', [...requests.values()]);
    if (page) {
      try {
        write(dir, 'page.json', await page.evaluate(() => ({
          visibility:document.visibilityState, datasets:{...document.documentElement.dataset}, probe:window.startupProbe,
          snowman:(() => { const el=document.querySelector('#winter-snowman'); const img=el?.querySelector('img');
            return {src:img?.src,frame:el?.dataset.frame,disabled:el?.disabled,hover:el?.matches(':hover'),
              naturalWidth:img?.naturalWidth,box:el?.getBoundingClientRect().toJSON()}; })(),
          errors:performance.getEntriesByType('resource').filter(e=>e.responseStatus>=400)
            .map(e=>({path:new URL(e.name).pathname,status:e.responseStatus})),
        })));
      } catch {}
    }
    write(dir, 'browser-errors.json', observations);
    await browser.close();
  }
}

async function login(page, fixture, view) {
  await page.goto(fixture.origin + '/?view=' + view.query);
  await page.locator('#loginUsername').fill('fixture.admin');
  await page.locator('#loginPassword').fill(fixture.password);
  const response = page.waitForResponse(r => new URL(r.url()).pathname === '/api/login' && r.request().method() === 'POST');
  response.catch(() => {});
  const navigation = page.waitForNavigation({waitUntil:'domcontentloaded'});
  navigation.catch(() => {});
  await page.locator('#loginForm button[type="submit"]').click();
  assert.equal((await response).status(), 200, 'Synthetic login');
  await navigation;
  await page.waitForFunction(() => window.startupProbe?.marks.shell !== undefined);
}
function probe(page) {
  return page.evaluate(() => ({...window.startupProbe, epoch:performance.timeOrigin, now:performance.now(),
    theme:document.documentElement.dataset.theme, winter:document.documentElement.dataset.pqmWinter,
    nav:performance.getEntriesByType('navigation')[0]?.type, visibility:document.visibilityState}));
}
async function ready(page, theme, winter) {
  await page.waitForFunction(({theme,winter}) => document.documentElement.dataset.theme === theme &&
    (winter === 'off' ? document.documentElement.dataset.pqmWinter !== 'on' :
      document.documentElement.dataset.pqmWinter === 'on') && window.startupProbe?.marks.shell !== undefined,
  {theme,winter:winter ? 'on' : 'off'});
}
async function staticReady(page) {
  await page.waitForFunction(keys => keys.every(k => window.startupProbe?.marks[k] !== undefined), CORE);
  return probe(page);
}

async function nativeCache(source, dir, theme) {
  const manifest = JSON.parse(fs.readFileSync(path.join(source, 'pqm-public-assets.json'), 'utf8'));
  return withFixture(source, dir, theme, 'none', fixture => browserPage(fixture, dir,
    {diagnostic:true, winter:true, network:true}, async ({page, requests, segment}) => {
      segment('cold');
      await login(page, fixture, VIEW.registry);
      await ready(page, theme, true);
      await staticReady(page);
      await page.waitForFunction(() => new Set(window.startupProbe.count.verifiedFrames).size === 10);
      const cold = [...requests.values()].filter(r => r.label === 'cold' && SEASONAL.test(r.path) && r.status === 200);
      assert(cold.length > 0, 'Cold browser network evidence');
      const coldOrigin = originRows(dir).filter(r => r.phase === 'cold' && r.event === 'finish');
      const landscape = theme === 'dark' ? '/assets/winter/night.jpg' : '/assets/winter/day.jpg';
      const opposite = theme === 'dark' ? '/assets/winter/day.jpg' : '/assets/winter/night.jpg';
      const core = ['/pqm_winter.js','/pqm_winter_render.js','/pqm_winter.css',landscape,
        '/assets/pqm-seasonal/snowman.webp','/assets/pqm-seasonal/snow-cap-wide.webp','/assets/winter/star.jpg',
        '/assets/pqm-seasonal/hat.webp','/assets/pqm-seasonal/red-glass-bauble.webp','/assets/pqm-seasonal/green-glass-bauble.webp'];
      const header = 'public, max-age=31536000, immutable';
      for (const resource of core) {
        assert(cold.some(r => r.path === resource && r.bytes > 0 && !r.worker && !r.disk && !r.cacheEvent),
          'Cold browser transferred ' + resource);
        assert(coldOrigin.some(r => r.path === resource && r.peer === '127.0.0.1' && r.status === 200 && r.cacheControl === header),
          'Cold origin served ' + resource);
      }
      assert(![...requests.values()].some(r => r.path === opposite), 'Cold browser loaded the opposite landscape');
      assert(coldOrigin.some(r => r.path === '/' && r.cacheControl?.includes('no-store')), 'Document origin is no-store');

      segment('warm');
      await page.reload({waitUntil:'domcontentloaded'});
      await ready(page, theme, true);
      const observed = await staticReady(page);
      assert.equal(observed.nav, 'reload');
      await page.waitForFunction(() => new Set(window.startupProbe.count.verifiedFrames).size === 10);
      const warm = [...requests.values()].filter(r => r.label === 'warm' && SEASONAL.test(r.path));
      const warmOrigin = originRows(dir).filter(r => r.phase === 'warm' && r.event === 'finish');
      for (const resource of core) {
        assert(warm.some(r => r.path === resource && !r.worker && (r.cacheEvent || r.disk)), 'Native cache hit for ' + resource);
      }
      const existing = new Set(cold.map(r => r.path + r.query));
      assert.deepEqual(warmOrigin.filter(r => r.status === 200 && existing.has(r.path + '?' + r.query)), [],
        'Full origin retransmission of a warmed resource');
      assert(!warm.some(r => r.path === opposite), 'Warm browser loaded the opposite landscape');
      assert(!warm.some(r => r.worker), 'Service Worker supplied a seasonal resource');

      // This client has its own HTTP connection and cannot populate Chromium's cache.
      segment('byte-check');
      const seen = new Set();
      for (const row of [...cold, ...warm]) {
        if (seen.has(row.path + row.query)) continue;
        const expected = manifest[row.path.slice(1)];
        assert(expected && row.query === '?sha256=' + expected, 'Versioned URL: ' + row.path);
        const result = await fetch(fixture.origin + row.path + row.query, {signal:AbortSignal.timeout(10000)});
        assert.equal(result.status, 200, row.path);
        assert.equal(result.headers.get('cache-control'), header, row.path);
        assert.equal(digest(Buffer.from(await result.arrayBuffer())), expected, row.path);
        seen.add(row.path + row.query);
      }
      const unversioned = await fetch(fixture.origin + landscape, {signal:AbortSignal.timeout(10000)});
      assert.equal(unversioned.status, 200);
      assert.match(unversioned.headers.get('cache-control'), /no-store/);
      const wrong = await fetch(fixture.origin + landscape + '?sha256=' + '0'.repeat(64), {signal:AbortSignal.timeout(10000)});
      assert.equal(wrong.status, 404);
      assert.match(wrong.headers.get('cache-control'), /no-store/);
      return {validatedUrls:seen.size, cold:cold.length, warm:warm.length,
        verifiedCacheHits:warm.filter(r => r.cacheEvent || r.disk).length, landscape};
    }));
}

async function geometry(page, view) {
  return page.evaluate(selector => {
    const selectors = ['#mainNav', selector, '.topbar', '#accountSettingsBtn'];
    return Object.fromEntries(selectors.map(sel => {
      const node = document.querySelector(sel);
      if (!node) throw new Error('Geometry target missing: ' + sel);
      const r = node.getBoundingClientRect();
      return [sel,[r.x,r.y,r.width,r.height]];
    }));
  }, view.click);
}

async function prime(page, fixture, view, theme, winter) {
  await login(page, fixture, view);
  await page.goto(fixture.origin + '/?view=' + view.query, {waitUntil:'domcontentloaded'});
  await ready(page, theme, winter);
  if (view === VIEW.registry) await page.waitForFunction(() => window.startupProbe?.marks.registryData !== undefined);
  else await page.waitForFunction(() => window.startupProbe?.marks.statisticsData !== undefined);
}

async function seasonalGeometryReference(source, dir, theme, mode, reduced) {
  fs.mkdirSync(dir, {recursive:true});
  const view = VIEW[mode];
  return withFixture(source, dir, theme, mode, fixture => browserPage(fixture, dir,
    {diagnostic:false, winter:false, network:true, reduced}, async ({page, segment}) => {
      await prime(page, fixture, view, theme, false);
      segment('held');
      await page.reload({waitUntil:'commit'});
      await poll(() => originRows(dir).find(r => r.phase === 'held' && r.key === view.api && r.event === 'start'), 'Reference GET missing');
      await ready(page, theme, false);
      const pending = await geometry(page, view);
      await page.waitForFunction(key => window.startupProbe?.marks[key] !== undefined,
        mode === 'registry' ? 'registryData' : 'statisticsData');
      await page.evaluate(() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve))));
      const loaded = await geometry(page, view);
      const result = {pending, loaded, winter:false, endpoint:view.api};
      write(dir,'geometry-reference.json',result);
      return result;
    }));
}

async function seasonalDelay(source, dir, theme, mode, reduced = false) {
  const view = VIEW[mode];
  // Compare the same HTTP/data state, not loaded statistics in the previous
  // document against a pending-read banner in the new document.
  const reference = await seasonalGeometryReference(source, path.join(dir,'geometry-reference'), theme, mode, reduced);
  return withFixture(source, dir, theme, mode, fixture => browserPage(fixture, dir,
    {diagnostic:true, winter:true, network:true, reduced}, async ({page, requests, segment}) => {
      await prime(page, fixture, view, theme, true);
      await staticReady(page);
      const before = await geometry(page, view);
      segment('held');
      await page.reload({waitUntil:'commit'});
      const held = await poll(() => originRows(dir).find(r => r.phase === 'held' && r.key === view.api && r.event === 'start' && r.delay === 6),
        'The selected GET was not held at the real origin');
      await ready(page, theme, true);
      const decorated = await staticReady(page);
      const staticAt = decorated.epoch + Math.max(...CORE.map(k => decorated.marks[k]));
      const staticMs = staticAt - decorated.epoch - decorated.marks.shell;
      const during = await geometry(page, view);
      const control = page.locator(view.click);
      assert(await control.evaluate(el => {
        const rect = el.getBoundingClientRect();
        return el.contains(document.elementFromPoint(rect.x + rect.width / 2, rect.y + rect.height / 2));
      }), 'Work control receives pointer input');
      await control.click();
      assert(await page.locator(view.opened).isVisible(), 'A real click opened the panel during hold');
      await control.press('Enter');
      assert.equal(await page.locator(view.opened).count(), 0, 'Keyboard activation closed the same panel');
      const controlsAt = Date.now();
      const finished = await poll(() => originRows(dir).find(r => r.id === held.id && r.event === 'finish'),
        'Held GET origin completion missing', 10000, Blocked);
      assert(finished.at - held.at >= 5995 && finished.status === 200, 'Real HTTP GET held for six seconds and succeeded');
      assert(staticAt < finished.at && controlsAt < finished.at, 'Static artwork and pointer/keyboard action precede the working GET');
      assert(staticMs <= 2000, 'All static elements reached the existing 2 second target: ' + staticMs);
      assert.deepEqual(before, reference.loaded, 'Loaded work geometry equals the season-off control');
      assert.deepEqual(during, reference.pending, 'Pending-read work geometry equals the season-off control');
      if (reduced) {
        await page.waitForTimeout(1200);
      } else {
        await page.waitForFunction(() => {
          const p = window.startupProbe;
          return p?.marks.ambient !== undefined && p.count.animations.length > 0 && new Set(p.count.verifiedFrames).size === 10;
        });
      }
      const after = await probe(page);
      const frameRequests = [...requests.values()].filter(r => r.label === 'held' && FRAME.test(r.path));
      if (reduced) {
        assert.equal(after.count.decodes.length + after.count.animations.length + frameRequests.length, 0,
          'Reduced motion leaves static art and starts no frame sequence');
        assert.equal(after.marks.ambient, undefined);
      } else {
        assert.equal(after.count.decodes.length, 10, 'The ten animation frames decode once');
        assert.equal(new Set(frameRequests.map(r => r.path)).size, 10, 'The ten animated frame URLs were observed');
        const browserTiming = await page.evaluate(key => {
          const resources = performance.getEntriesByType('resource');
          const entry = resources.find(item => {
            const url = new URL(item.name);
            return (url.pathname === '/api/uo-work-queue' ?
              url.pathname + ':' + (url.searchParams.get('summary') || 'operational') : url.pathname) === key;
          });
          return {end:entry?.responseEnd, frames:resources.filter(r => /\/frame-\d+\.webp$/.test(new URL(r.name).pathname))
            .map(r => r.startTime)};
        }, view.api);
        if (!Number.isFinite(browserTiming.end) || browserTiming.end <= 0 || browserTiming.frames.length < 10) {
          throw new Blocked('Browser resource timings are incomplete');
        }
        const starts = [after.marks.ambient, ...after.count.animations.map(a => a.at), ...after.count.decodes.map(d => d.at)];
        assert(starts.every(t => t >= browserTiming.end), 'Decorative motion/decode starts after the held read');
        assert(browserTiming.frames.every(t => t >= browserTiming.end), 'Animated image requests follow the held read');
      }
      await page.waitForFunction(key => window.startupProbe?.marks[key] !== undefined,
        mode === 'registry' ? 'registryData' : 'statisticsData');
      await page.evaluate(() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve))));
      assert.deepEqual(await geometry(page, view), reference.loaded, 'Loaded work geometry after deferred animation equals the season-off control');
      assert(Object.values(after.count.additions).every(count => count === 1), 'Seasonal nodes mounted at most once in the document');
      for (const key of ['winter-landscape','winter-snowman','pqmWinterEnabled']) {
        assert.equal(after.count.additions[key], 1, key + ' was attached once');
      }
      const heldRows = originRows(dir).filter(r => r.phase === 'held' && r.event === 'start');
      for (const key of ['/api/applications','/api/uo-work-queue:application-statistics','/api/uo-work-queue:operational']) {
        assert(heldRows.filter(r => r.key === key).length <= 1, 'Duplicate startup GET: ' + key);
      }
      return {endpoint:view.api, originHoldMs:finished.at - held.at, staticMs, during, marks:after.marks,
        frames:frameRequests.length, reduced, geometryReference:reference};
    }));
}

async function preferences(source, dir) {
  return withFixture(source, dir, 'light', 'none', fixture => browserPage(fixture, dir,
    {diagnostic:true, winter:true, network:true}, async ({page, cdp, requests, segment}) => {
      const accountEvidence = [];
      page.on('response', async response => {
        if (new URL(response.url()).pathname !== '/api/account') return;
        try {
          const data = await response.json();
          accountEvidence.push({method:response.request().method(),status:response.status(),
            theme:data.color_scheme,density:data.density,error:data.error,
            requestedDensity:response.request().method()==='PATCH' ? response.request().postDataJSON()?.density : undefined});
          write(dir,'account-evidence.json',accountEvidence);
        } catch {}
      });
      await prime(page, fixture, VIEW.registry, 'light', true);
      await staticReady(page);
      const reference = await geometry(page, VIEW.registry);
      async function settings(theme, density) {
        await page.locator('#accountSettingsBtn').click();
        await page.locator('#accountSettingsDialog').waitFor({state:'visible'});
        await page.locator('#accountColorScheme').selectOption(theme);
        await page.locator('#accountDensity').selectOption(density);
        const saved = page.waitForResponse(r => new URL(r.url()).pathname === '/api/account' && r.request().method() === 'PATCH' &&
          r.request().postDataJSON()?.density === density);
        saved.catch(() => {});
        await page.locator('#accountSettingsSave').click();
        const response = await saved;
        if (!response.ok()) write(dir, 'account-error.json', {status:response.status(), body:await response.json()});
        assert(response.ok(), 'Account appearance write');
        await page.locator('#accountSettingsDialog').waitFor({state:'hidden'});
      }
      async function setDecor(winter, cat) {
        await page.locator('#accountSettingsBtn').click();
        await page.locator('#accountSettingsDialog').waitFor({state:'visible'});
        await page.locator('#pqmWinterEnabled').setChecked(winter);
        await page.locator('#halloweenDecorationEnabled').setChecked(cat);
        await page.locator('#accountSettingsClose').click();
      }
      segment('preferences');
      await setDecor(false, false);
      assert.deepEqual(await geometry(page, VIEW.registry), reference, 'Seasonal toggle preserves work geometry');
      await settings('dark', 'compact');
      await page.reload({waitUntil:'domcontentloaded'});
      await ready(page, 'dark', false);
      await page.locator('#accountSettingsBtn').click();
      await page.locator('#accountSettingsDialog').waitFor({state:'visible'});
      assert.equal(await page.locator('#accountDensity').inputValue(), 'compact');
      assert.equal(await page.locator('#pqmWinterEnabled').isChecked(), false);
      assert.equal(await page.locator('#halloweenDecorationEnabled').isChecked(), false);
      await page.locator('#accountSettingsClose').click();

      await settings('light', 'comfortable');
      await setDecor(true, true);
      await staticReady(page);
      segment('focus');
      const lifecycleBefore = (await probe(page)).count.lifecycle.length;
      const other = await page.context().newPage();
      try {
        await other.bringToFront();
        await page.bringToFront();
      } finally { await other.close(); }
      // Headless Chromium can keep every tab focused. A real pointer click
      // into a temporary child browsing context and back generates trusted
      // Window blur/focus events without dispatchEvent or mocked visibility.
      if (!(await probe(page)).count.lifecycle.slice(lifecycleBefore).some(e => e.trusted && ['focus','visible'].includes(e.event))) {
        await page.evaluate(() => {
          const frame = document.createElement('iframe');
          frame.id = 'pqm-ci-focus-control';
          frame.srcdoc = '<button style="width:100%;height:100%">Focus control</button>';
          Object.assign(frame.style,{position:'fixed',right:'0',bottom:'0',width:'80px',height:'40px',zIndex:'2147483647'});
          document.body.append(frame);
        });
        try {
          await page.frameLocator('#pqm-ci-focus-control').locator('button').click();
          await page.mouse.click(1, 1);
        } finally { await page.locator('#pqm-ci-focus-control').evaluate(el => el.remove()); }
      }
      await page.waitForTimeout(800);
      const active = await probe(page);
      assert.equal(active.visibility, 'visible');
      if (!active.count.lifecycle.slice(lifecycleBefore).some(event => event.trusted && ['focus','visible'].includes(event.event))) {
        throw new Blocked('Chromium did not deliver a focus/visibility return event');
      }
      assert.equal(active.theme, 'light');
      assert.deepEqual(await geometry(page, VIEW.registry), reference, 'Restored preferences preserve work geometry');
      for (const key of ['winter-landscape','winter-snowman','pqmWinterEnabled']) {
        assert.equal(await page.locator('#' + key).count(), 1, 'Unique controller node ' + key);
        assert.equal(active.count.additions[key], 1, 'Controller initialized once ' + key);
      }
      assert(![...requests.values()].some(r => r.label === 'focus' &&
        (r.path === '/api/applications' || r.path === '/api/uo-work-queue')), 'Returning focus repeated a working GET');
      await page.reload({waitUntil:'domcontentloaded'});
      await ready(page, 'light', true);
      await staticReady(page);
      return {settingsRestored:true, focus:active.visibility, finalControllers:active.count.additions};
    }));
}

function processRss(pid) {
  try {
    const line = /^VmRSS:\s+(\d+)\s+kB$/m.exec(fs.readFileSync('/proc/' + pid + '/status', 'utf8'));
    return line ? Number(line[1]) * 1024 : null;
  } catch { return null; }
}
function longest(values) {
  return values.length ? Math.max(...values) : 0;
}
function traceMetrics(events, marks) {
  const shell = events.find(e => e.name === 'pqm-ci-shell' && e.cat?.includes('blink.user_timing'));
  if (!shell || marks.navigation === undefined || marks.shell === undefined) {
    throw new Blocked('Trace lacks the renderer/time anchor');
  }
  const start = shell.ts - (marks.shell - marks.navigation) * 1000;
  const postShellEnd = shell.ts + 5000000;
  const startupEnd = postShellEnd;
  const main = events.filter(e => e.pid === shell.pid && e.tid === shell.tid &&
    e.ts >= start && e.ts < startupEnd && e.ph === 'X' && Number.isFinite(e.dur));
  const tasks = main.filter(e => e.name === 'RunTask');
  if (!tasks.length) throw new Blocked('Trace did not capture renderer tasks');
  function stacks(value) {
    return [value?.args?.data?.stackTrace, value?.args?.beginData?.stackTrace, value?.args?.stackTrace].flatMap(stack =>
      Array.isArray(stack) ? stack : []);
  }
  const recalc = main.filter(e => ['UpdateLayoutTree','RecalculateStyles','RecalcStyle'].includes(e.name))
    .filter((e, i, all) => !all.some((outer, j) => i !== j && outer.ts <= e.ts &&
      outer.ts + outer.dur >= e.ts + e.dur && (outer.dur > e.dur || j < i)));
  const attributed = recalc.filter(e => stacks(e).some(frame =>
    frame.functionName === 'bindResize' && /(?:^|\/)table_widths_ui\.js(?:\?|$)/.test(frame.url || '')));
  const attributionFrames = main.flatMap(stacks).filter(frame =>
    frame.functionName === 'bindResize' && /(?:^|\/)table_widths_ui\.js(?:\?|$)/.test(frame.url || ''));
  return {
    startupLongestTaskMs:longest(tasks.map(e => e.dur / 1000)),
    shellLongestTaskMs:longest(tasks.filter(e => e.ts >= shell.ts).map(e => e.dur / 1000)),
    totalStyleRecalcs:recalc.length, bindResizeStyleRecalcs:attributed.length,
    bindResizeStyleMs:attributed.reduce((sum, e) => sum + (e.tdur ?? e.dur) / 1000, 0),
    stackCoverage:recalc.filter(e => stacks(e).length).length,
    bindResizeStackFrames:attributionFrames.length, bindResizeTimeBasis:'thread duration when available; otherwise elapsed',
  };
}

async function captureTrace(system, dir, action) {
  let complete;
  const traceDone = new Promise(resolve => { complete = resolve; });
  system.once('Tracing.tracingComplete', complete);
  await system.send('Tracing.start', {
    transferMode:'ReturnAsStream',
    categories:'toplevel,blink.user_timing,devtools.timeline,disabled-by-default-devtools.timeline,disabled-by-default-devtools.timeline.stack',
  });
  let sample, error;
  try { sample = await action(); } catch (cause) { error = cause; }
  await system.send('Tracing.end');
  const result = await Promise.race([traceDone, pause(18000, null, {ref:false})]);
  if (!result?.stream) throw new Blocked('Chromium did not return a trace stream');
  const chunks = [];
  try {
    for (;;) {
      const chunk = await system.send('IO.read', {handle:result.stream});
      chunks.push(Buffer.from(chunk.data, chunk.base64Encoded ? 'base64' : 'utf8'));
      if (chunk.eof) break;
    }
  } finally { await system.send('IO.close', {handle:result.stream}); }
  const raw = JSON.parse(Buffer.concat(chunks).toString('utf8'));
  // Trace categories are limited to timing; discard credential-bearing fields if Chrome added them.
  const clean = JSON.stringify(raw, (key, value) => /^(authorization|cookie|set-cookie|headers|postData|password)$/i.test(key) ? undefined : value);
  fs.writeFileSync(path.join(dir, 'trace.json.gz'), gzipSync(clean));
  if (error) throw error;
  return {...sample, ...traceMetrics(raw.traceEvents, sample.marks)};
}

function performanceWarmupState({on, variant, frameHashes}) {
  const root = document.documentElement;
  if (!on) return localStorage.getItem('pqm.winter.enabled.v1') === '0' && root.dataset.pqmWinter !== 'on'
    ? {ready:true, winter:false, variant} : false;
  const button = document.querySelector('#winter-snowman');
  const image = button?.querySelector('img');
  if (root.dataset.pqmWinter !== 'on' || !button || button.hidden || button.disabled ||
      !button.getClientRects().length || !image?.complete || image.naturalWidth <= 0 || button.dataset.frame !== '1') return false;
  const visible = new URL(image.src);
  if (visible.pathname !== '/assets/pqm-seasonal/frame-01.webp' ||
      visible.searchParams.get('sha256') !== frameHashes['assets/pqm-seasonal/frame-01.webp']) return false;
  const resources = performance.getEntriesByType('resource');
  const framesComplete = Object.entries(frameHashes).every(([name, hash]) => resources.some(entry => {
    const url = new URL(entry.name);
    return url.pathname === '/' + name && url.searchParams.get('sha256') === hash && entry.responseEnd > 0;
  }));
  const animations = ['#winter-snow','#winter-tree-light','#winter-sleigh'].flatMap(selector =>
    document.querySelector(selector)?.getAnimations({subtree:true}) || []);
  const running = animations.filter(animation => animation.playState === 'running' && Number.isFinite(animation.currentTime));
  const cloth = document.querySelector('.winter-cat-hat.winter-hat-moving canvas');
  // The historical base has no motion marker. Require its actual running
  // decorations and fully decoded idle frame instead. New versions retain
  // their marker check as well as the same native readiness evidence.
  if (!framesComplete || !running.length || !cloth?.width || !cloth.height ||
      (variant !== 'base' && root.dataset.pqmWinterMotion !== 'on')) return false;
  return {ready:true, winter:true, variant, decodedIdleFrame:true, completedFrameResources:Object.keys(frameHashes).length,
    runningAnimations:running.length, clothCanvas:true, motionMarkerRequired:variant !== 'base',
    motionMarker:root.dataset.pqmWinterMotion || null};
}

async function waitForPerformanceWarmup(page, source, dir, winter, variant) {
  assert(VARIANTS.includes(variant) && path.basename(source) === variant, 'Known warmup source version');
  const manifest = JSON.parse(fs.readFileSync(path.join(source,'pqm-public-assets.json'),'utf8'));
  const frameHashes = Object.fromEntries(Array.from({length:10}, (_,i) => {
    const name = 'assets/pqm-seasonal/frame-' + String(i+1).padStart(2,'0') + '.webp';
    assert.match(manifest[name], /^[a-f0-9]{64}$/);
    return [name,manifest[name]];
  }));
  const handle = await page.waitForFunction(performanceWarmupState, {on:winter,variant,frameHashes});
  try { write(dir,'warmup.json',await handle.jsonValue()); } finally { await handle.dispose(); }
}

async function performanceSample(source, dir, theme, winter, variant) {
  return withFixture(source, dir, theme, 'none', fixture => browserPage(fixture, dir,
    {diagnostic:false, winter, network:false}, async ({browser, page, cdp, segment}) => {
      await prime(page, fixture, VIEW.registry, theme, winter);
      // Login leaves the pointer at its former button coordinates. A hovered
      // snowman intentionally displays frame 10, not the idle frame 01.
      await page.mouse.move(0, 0);
      await waitForPerformanceWarmup(page, source, dir, winter, variant);
      await cdp.send('Performance.enable', {timeDomain:'threadTicks'});
      const system = await browser.newBrowserCDPSession();
      const snapshot = async () => {
        const at = Date.now();
        if (process.platform === 'win32') {
          const r = await system.send('SystemInfo.getProcessInfo');
          const [sample, metrics] = await Promise.all([fixture.cpu(r.processInfo.map(p => p.id)),
            cdp.send('Performance.getMetrics')]);
          const processes = r.processInfo.map(p => ({...p, rss:sample.rss[String(p.id)] ?? null}));
          return {at, python:sample.cpu, processes, memorySource:'Windows GetProcessMemoryInfo.WorkingSetSize',
            metrics:Object.fromEntries(metrics.metrics.map(x => [x.name,x.value]))};
        }
        const [r, python, metrics] = await Promise.all([system.send('SystemInfo.getProcessInfo'), fixture.cpu(),
          cdp.send('Performance.getMetrics')]);
        const processes = r.processInfo.map(p => ({...p, rss:processRss(p.id)}));
        return {at, python, processes, metrics:Object.fromEntries(metrics.metrics.map(x => [x.name,x.value]))};
      };
      const samples = [];
      let observed;
      const result = await captureTrace(system, dir, async () => {
        segment('measure');
        const preNavigation = await snapshot();
        await page.reload({waitUntil:'commit'});
        await page.waitForFunction(() => window.startupProbe?.marks.shell !== undefined);
        observed = await probe(page);
        const absolute = observed.epoch + observed.marks.shell;
        for (let offset = 0; offset <= 30; offset++) {
          await pause(Math.max(0, absolute + offset * 1000 - Date.now()));
          const sample = await snapshot();
          samples.push({...sample, offset, sinceShellMs:sample.at - absolute});
          if (offset % 5 === 0) write(dir, 'samples.json', {preNavigation, samples});
        }
        observed = await probe(page);
        assert.equal(observed.nav,'reload');
        assert.equal(observed.theme, theme);
        if (winter) assert.equal(observed.winter, 'on');
        else assert.notEqual(observed.winter, 'on');
        assert(Number.isFinite(observed.marks.registryData), 'Registry displayed a synthetic row');
        assert(Number.isFinite(observed.marks.resizeBound), 'The registry width controller attached during startup');
        const first = samples[0];
        const last = samples.at(-1);
        if (samples.some(s => Math.abs(s.sinceShellMs - s.offset * 1000) > 300)) {
          throw new Blocked('Wall-clock sampling window drifted by more than 300 ms');
        }
        if (samples.some(s => !s.processes.length || s.processes.some(p => p.rss === null))) {
          throw new Blocked('A Chromium process RSS sample was unavailable');
        }
        function combinedCpu() {
          const known = new Map(first.processes.map(p => [p.id,p.cpuTime]));
          let total = 0;
          let current = known;
          for (const sample of samples.slice(1)) {
            const next = new Map();
            for (const p of sample.processes) {
              if (known.has(p.id) && !current.has(p.id)) throw new Blocked('Chromium PID reused within a sample');
              if (current.has(p.id) && current.get(p.id) > p.cpuTime) throw new Blocked('Chromium CPU counter went backwards');
              total += p.cpuTime - (current.get(p.id) || 0);
              next.set(p.id,p.cpuTime);
              known.set(p.id,p.cpuTime);
            }
            if ([...current.keys()].some(pid => !next.has(pid))) {
              throw new Blocked('Chromium exited a process inside the measured CPU window');
            }
            current = next;
          }
          return total * 1000;
        }
        const browserCpuMs = combinedCpu();
        await cdp.send('HeapProfiler.collectGarbage');
        const heap = await cdp.send('Runtime.getHeapUsage');
        return {
          variant, theme, winter, marks:observed.marks,
          shellMs:observed.marks.shell, dataMs:observed.marks.registryData,
          longestObservedTaskMs:longest(observed.tasks.map(e => e.duration)),
          longestObservedShellTaskMs:longest(observed.tasks.filter(e => e.at >= observed.marks.shell &&
            e.at < observed.marks.shell + 5000).map(e => e.duration)),
          browserCpuMs, pythonCpuMs:(last.python - first.python) * 1000,
          rendererThreadMs:1000 * (last.metrics.ThreadTime - first.metrics.ThreadTime),
          peakSampledRssBytes:Math.max(...samples.map(s => s.processes.reduce((sum,p) => sum+p.rss,0))),
          finalRssBytes:last.processes.reduce((sum,p) => sum+p.rss,0), retainedJsHeapBytes:heap.usedSize,
        };
      });
      return result;
    }));
}

const median = values => {
  const sorted = [...values].sort((a,b) => a-b);
  const mid = Math.floor(sorted.length/2);
  return sorted.length % 2 ? sorted[mid] : (sorted[mid-1]+sorted[mid])/2;
};
function interval(values) {
  // Deterministic paired bootstrap for description, independent of run ordering.
  let seed = 85881;
  const choose = () => {
    seed = (1664525 * seed + 1013904223) >>> 0;
    return values[Math.floor(seed / 4294967296 * values.length)];
  };
  const draws = Array.from({length:2000}, () => median(values.map(choose))).sort((a,b) => a-b);
  return [draws[50],draws[1949]];
}
const METRICS = ['shellMs','dataMs','startupLongestTaskMs','shellLongestTaskMs','longestObservedTaskMs','longestObservedShellTaskMs',
  'totalStyleRecalcs','bindResizeStyleRecalcs','bindResizeStyleMs','browserCpuMs','pythonCpuMs','rendererThreadMs',
  'peakSampledRssBytes','finalRssBytes','retainedJsHeapBytes'];

function evaluatePerformance(samples) {
  if (samples.length !== 18 || samples.some(s => !s.result)) {
    return {status:samples.some(s => s.status === 'FAIL') ? 'FAIL' : 'BLOCKED', reason:'Incomplete paired matrix', observed:samples.length};
  }
  if (samples.some(s => METRICS.some(field => !Number.isFinite(s.result[field])))) {
    return {status:'BLOCKED', reason:'Missing startup metric in an otherwise completed sample'};
  }
  const pairs = Object.fromEntries(['base','pre-bindResize'].map(reference => [reference,Object.fromEntries(METRICS.map(metric => {
    const values = ORDERS.map((_, i) => {
      const block = samples.filter(s => s.block === i+1);
      return block.find(s => s.variant === 'final').result[metric] - block.find(s => s.variant === reference).result[metric];
    });
    return [metric,{values, median:median(values), descriptive95Interval:interval(values)}];
  }))]));
  const byVariant = Object.fromEntries(VARIANTS.map(v => [v,Object.fromEntries(METRICS.map(m => [m,
    median(samples.filter(s=>s.variant===v).map(s=>s.result[m]))]))]));
  const baseline = samples.filter(s => s.variant === 'pre-bindResize');
  const evidence = {pairs, byVariant};
  if (baseline.some(s => s.result.bindResizeStyleRecalcs === 0) ||
      samples.filter(s => s.variant === 'final').some(s => !s.result.stackCoverage)) {
    return {...evidence, status:'BLOCKED', reason:'Trace cannot attribute the resize comparison in every pair'};
  }
  const before = pairs['pre-bindResize'];
  const required = ['startupLongestTaskMs','shellLongestTaskMs','bindResizeStyleRecalcs'];
  if (required.some(m => before[m].descriptive95Interval[0] >= 0)) {
    return {...evidence,status:'FAIL',reason:'Paired trace evidences lack of the required shortening'};
  }
  const resources = ['browserCpuMs','peakSampledRssBytes','finalRssBytes','retainedJsHeapBytes'];
  if (required.some(m => before[m].descriptive95Interval[1] >= 0) ||
      before.longestObservedTaskMs.descriptive95Interval[1] > 0 ||
      Object.values(pairs).some(p => resources.some(m => p[m].descriptive95Interval[1] > 0))) {
    return {...evidence,status:'BLOCKED',
      reason:'Paired evidence does not establish stable shortening/non-increase; review traces under the agreed criterion. No materiality margin is encoded.'};
  }
  return {...evidence,status:'PASS',reason:'Paired shortening and resource non-increase supported without an added materiality margin'};
}

async function one(dir, scenario, run) {
  fs.mkdirSync(dir, {recursive:true});
  let verdict;
  try {
    verdict = {scenario,status:'PASS',result:await run()};
  } catch (error) {
    verdict = {scenario,status:asStatus(error),reason:error.message,stack:error.stack};
  }
  write(dir,'verdict.json',verdict);
  console.log(scenario + ': ' + verdict.status + (verdict.reason ? ' | ' + verdict.reason : ''));
  return verdict;
}

async function main() {
  const [mode, sourceArg, reportArg, selectedTheme, season] = process.argv.slice(2);
  assert(['cache','season','performance'].includes(mode), 'Invalid scenario');
  const source = path.resolve(sourceArg);
  const report = path.resolve(reportArg);
  fs.mkdirSync(report,{recursive:true});
  const matrix = [];
  if (mode === 'cache') {
    for (const theme of THEMES) {
      const dir = path.join(report,theme);
      matrix.push(await one(dir,'cache-' + theme,() => nativeCache(path.join(source,'final'),dir,theme)));
    }
  } else if (mode === 'season') {
    for (const theme of THEMES) for (const view of Object.keys(VIEW)) {
      const label = theme + '-' + view;
      const dir = path.join(report,label);
      matrix.push(await one(dir,label,() => seasonalDelay(path.join(source,'final'),dir,theme,view)));
    }
    const reduced = path.join(report,'reduced-motion');
    matrix.push(await one(reduced,'reduced-motion',() => seasonalDelay(path.join(source,'final'),reduced,'dark','registry',true)));
    const personal = path.join(report,'preferences');
    matrix.push(await one(personal,'preferences',() => preferences(path.join(source,'final'),personal)));
  } else {
    assert(THEMES.includes(selectedTheme) && ['on','off'].includes(season));
    for (const [index, order] of ORDERS.entries()) for (const variant of order) {
      const label = 'block-' + (index+1) + '-' + variant;
      const dir = path.join(report,label);
      const row = await one(dir,label,() => performanceSample(path.join(source,variant),dir,selectedTheme,season==='on',variant));
      matrix.push({...row,block:index+1,variant});
      write(report,'matrix.json',matrix);
    }
  }
  const status = matrix.some(x => x.status==='FAIL') ? 'FAIL' :
    matrix.some(x => x.status==='BLOCKED') ? 'BLOCKED' : 'PASS';
  const comparison = mode==='performance' ? evaluatePerformance(matrix) : {status};
  write(report,'verdict.json',{...comparison,mode,matrix});
  process.exitCode = comparison.status==='PASS' ? 0 : comparison.status==='FAIL' ? 1 : 2;
}
if (require.main === module) main().catch(error => { console.error(error); process.exitCode=2; });
module.exports = {ORDERS,asStatus,Blocked,evaluatePerformance,traceMetrics};
