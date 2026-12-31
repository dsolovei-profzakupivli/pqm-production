(() => {
  const key = '__pqmWheelAddressedDiagnostic';
  if (window[key]) throw new Error('Duplicate diagnostic observer');
  const d = {events: [], snapshots: [], frames: [], waitSamples: [], preDispatchHits: [], sequence: 0, operation: null, recording: true};
  window[key] = d;
  const stamp = () => ({performanceMS: performance.now(), epochMS: performance.timeOrigin + performance.now()});
  const desc = n => n instanceof Element ? {tag: n.tagName, id: n.id, classes: String(n.className || ''),
    field: n.getAttribute('data-field'), name: n.getAttribute('name')} : {node: String(n)};
  const rect = n => n?.getBoundingClientRect().toJSON() || null;
  function metric(n) {
    if (!(n instanceof Element)) return null;
    const c = getComputedStyle(n), max = n.scrollHeight - n.clientHeight;
    return {...desc(n), scrollTop: n.scrollTop, scrollLeft: n.scrollLeft,
      clientHeight: n.clientHeight, clientWidth: n.clientWidth, scrollHeight: n.scrollHeight,
      scrollWidth: n.scrollWidth, maxScrollTop: max, remainingDown: max - n.scrollTop,
      overflowX: c.overflowX, overflowY: c.overflowY, overscrollBehavior: c.overscrollBehavior,
      position: c.position, rect: rect(n)};
  }
  function chain(n) {
    const a = [];
    for (let p = n; p instanceof Element; p = p.parentElement) a.push(metric(p));
    return a;
  }
  function state() {
    const dialogs = [...document.querySelectorAll('dialog.reg08-dialog[open]')];
    const n = dialogs[0], body = n?.querySelector('.reg08-scroll');
    return {dialogs: dialogs.map(desc), dialogCount: dialogs.length,
      body: metric(body), outer: metric(n), header: rect(n?.querySelector('header')),
      footer: rect(n?.querySelector('footer')), background: metric(document.scrollingElement),
      window: {scrollX, scrollY, innerWidth, innerHeight, devicePixelRatio},
      activeElement: desc(document.activeElement), theme: document.documentElement.dataset.theme,
      fields: n ? [...n.querySelectorAll('[data-field]')].map(e => ({...desc(e), value: e.value,
        visible: !!(e.getClientRects().length && getComputedStyle(e.closest('[data-case]')).display !== 'none'),
        rect: rect(e), scrollTop: e.scrollTop, scrollHeight: e.scrollHeight, clientHeight: e.clientHeight})) : [],
      status: n?.querySelector('[role=status]')?.textContent || null};
  }
  d.snapshot = (label, original) => {
    const row = {label, ...stamp(), original: original || null, state: state()};
    d.snapshots.push(row);
    if (label === 'original-before') {
      d.operation = {id: 1, before: row.performanceMS, wheel: null, scrollEvents: [], scrollEnds: []};
      requestAnimationFrame(frame);
    }
    return row;
  };
  function frame(t) {
    if (!d.recording || !d.operation) return;
    const n = document.querySelector('dialog.reg08-dialog[open]'), b = n?.querySelector('.reg08-scroll');
    d.frames.push({time: t, body: b?.scrollTop, outer: n?.scrollTop, background: scrollY,
      clientHeight: b?.clientHeight, scrollHeight: b?.scrollHeight,
      header: rect(n?.querySelector('header')), footer: rect(n?.querySelector('footer'))});
    requestAnimationFrame(frame);
  }
  document.addEventListener('click', e => {
    if (!(e.target instanceof Element) || !e.target.closest('[data-extra]')) return;
    d.snapshot('before-extra-click-handler');
    queueMicrotask(() => d.snapshot('after-extra-click-handler'));
  }, {capture: true, passive: true});
  document.addEventListener('mousemove', e => {
    if (!d.operation || d.operation.wheel) return;
    const hit = document.elementFromPoint(e.clientX, e.clientY);
    d.preDispatchHits.push({...stamp(), isTrusted:e.isTrusted, clientX:e.clientX, clientY:e.clientY,
      hit:desc(hit), elementsFromPoint:document.elementsFromPoint(e.clientX,e.clientY).map(desc),
      ancestors:chain(hit), state:state()});
  }, {capture:true, passive:true});
  document.addEventListener('wheel', e => {
    const hit = document.elementFromPoint(e.clientX, e.clientY);
    const row = {kind: 'wheel', seq: ++d.sequence, ...stamp(), isTrusted: e.isTrusted,
      target: desc(e.target), hit: desc(hit), clientX: e.clientX, clientY: e.clientY,
      deltaX: e.deltaX, deltaY: e.deltaY, deltaMode: e.deltaMode,
      composedPath: e.composedPath().map(desc), elementsFromPoint: document.elementsFromPoint(e.clientX, e.clientY).map(desc),
      ancestors: chain(hit), state: state()};
    d.events.push(row);
    if (d.operation && e.isTrusted) d.operation.wheel = row;
  }, {capture: true, passive: true});
  for (const kind of ['scroll', 'scrollend']) document.addEventListener(kind, e => {
    const row = {kind, seq: ++d.sequence, ...stamp(), isTrusted: e.isTrusted,
      target: desc(e.target), targetMetric: metric(e.target),
      body: document.querySelector('dialog.reg08-dialog[open] .reg08-scroll')?.scrollTop,
      outer: document.querySelector('dialog.reg08-dialog[open]')?.scrollTop, background: scrollY};
    d.events.push(row);
    if (d.operation?.wheel && row.performanceMS >= d.operation.wheel.performanceMS) {
      d.operation[kind === 'scroll' ? 'scrollEvents' : 'scrollEnds'].push(row);
    }
  }, {capture: true, passive: true});
  d.support = {scrollend: 'onscrollend' in document, userAgent: navigator.userAgent,
    platform: navigator.platform, languages: navigator.languages};
  d.finish = () => {d.snapshot('diagnostic-final'); d.recording = false; return d;};
})();
