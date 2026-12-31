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
  // Execution-only current-operation binding; never writes product state.
  const pendingScroll = new Map();
  let lastPointer = null, currentSync = null;
  d.currentWheelSynchronization = {version: 'V334_CURRENT_WHEEL_SYNC_1', operations: []};
  const keyFor = n => n === document ? 'document' : n === document.scrollingElement ? 'background' :
    n === currentSync?.body ? 'body' : n === currentSync?.outer ? 'outer' : currentSync?.body.contains(n) ? 'descendant' : 'other';
  function syncError(code) {
    if (currentSync && !currentSync.row.error) {
      currentSync.row.error = code;
      currentSync.row.phase = 'FAILED';
    }
  }
  d.syncIdle = () => pendingScroll.size === 0 && (!currentSync || currentSync.row.phase === 'COMPLETED');
  d.armCurrentWheel = input => {
    if (!d.support.scrollend || !d.syncIdle()) throw new Error('WHEEL_SYNC_PRIOR_NOT_COMPLETE');
    if (!/^[a-f0-9]{32}$/.test(input.nonce) || input.deltaX !== 0 || input.deltaY !== 650) throw new Error('WHEEL_SYNC_CLOSED_OPERATION');
    if (d.currentWheelSynchronization.operations.some(x => x.nonce === input.nonce)) throw new Error('WHEEL_SYNC_NONCE_REUSE');
    const dialogs = [...document.querySelectorAll('dialog.reg08-dialog[open]')];
    if (dialogs.length !== 1 || !lastPointer?.isTrusted) throw new Error('WHEEL_SYNC_EXACT_DIALOG_POINTER');
    const outer = dialogs[0], body = outer.querySelector('.reg08-scroll');
    const hit = document.elementFromPoint(lastPointer.clientX, lastPointer.clientY);
    const pre = {...stamp(), body: metric(body), outer: metric(outer), background: metric(document.scrollingElement),
      pointer: {...lastPointer}, hit: desc(hit), ancestors: chain(hit), hitInsideBody: !!body?.contains(hit),
      originalBefore: input.before, originalCenter: input.center, requestedPoint: input.point};
    if (!pre.hitInsideBody || pre.body.scrollTop !== input.before.body || pre.outer.scrollTop !== input.before.outer ||
        pre.background.scrollTop !== input.before.background) throw new Error('WHEEL_SYNC_ORIGINAL_BEFORE_DRIFT');
    if (pre.body.remainingDown <= 0) throw new Error('WHEEL_SYNC_NO_PREINPUT_RANGE');
    const row = {version: 'V334_CURRENT_WHEEL_SYNC_1', nonce: input.nonce, ordinal: input.ordinal,
      theme: input.theme, deltaX: input.deltaX, deltaY: input.deltaY, armSequence: d.sequence,
      pre, phase: 'ARMED', wheelCount: 0, nativeWheel: null, scrolls: [], completions: [], ignored: [], error: null};
    currentSync = {row, body, outer, starts: new Map()};
    d.currentWheelSynchronization.operations.push(row);
    return JSON.parse(JSON.stringify(row));
  };
  d.currentWheelStatus = nonce => {
    if (!currentSync || currentSync.row.nonce !== nonce) throw new Error('WHEEL_SYNC_FOREIGN_OPERATION');
    const r = currentSync.row;
    (r.gateSamples ||= []).push({...stamp(),phase:r.phase,wheelCount:r.wheelCount,error:r.error});
    return {nonce, phase: r.phase, error: r.error, wheelCount: r.wheelCount,
      complete: r.phase === 'COMPLETED' && !r.error && r.wheelCount === 1,
      pendingCurrentScrolls: currentSync.starts.size};
  };
  d.currentWheelSyncSnapshot = () => JSON.parse(JSON.stringify(d.currentWheelSynchronization));
  function syncWheel(row, event) {
    if (!currentSync || currentSync.row.phase === 'COMPLETED') return;
    const s = currentSync, r = s.row;
    if (!event.isTrusted) {r.ignored.push({reason: 'untrusted-wheel', seq: row.seq}); return;}
    ++r.wheelCount;
    if (r.wheelCount !== 1 || row.seq <= r.armSequence || row.deltaX !== r.deltaX || row.deltaY !== r.deltaY ||
        event.clientX !== r.pre.pointer.clientX || event.clientY !== r.pre.pointer.clientY ||
        !s.body.isConnected || !s.outer.isConnected || !event.composedPath().includes(s.body)) {
      syncError('WHEEL_SYNC_FOREIGN_OR_MULTIPLE_WHEEL'); return;
    }
    r.nativeWheel = {seq: row.seq, performanceMS: row.performanceMS, epochMS: row.epochMS,
      isTrusted: row.isTrusted, deltaX: row.deltaX, deltaY: row.deltaY, target: row.target,
      clientX: row.clientX, clientY: row.clientY};
    r.phase = 'DELIVERED';
  }
  function syncScroll(row, event) {
    const n = event.target, prior = pendingScroll.get(n);
    if (row.kind === 'scroll') {
      if (!prior) pendingScroll.set(n, {firstSeq: row.seq});
    } else pendingScroll.delete(n);
    if (!currentSync || currentSync.row.phase === 'COMPLETED') return;
    const s = currentSync, r = s.row;
    const relevant = n === s.outer || n === document || n === document.scrollingElement || s.body.contains(n);
    if (!r.nativeWheel || row.seq <= r.nativeWheel.seq || !relevant) {
      r.ignored.push({reason: 'prior-or-unrelated-scroll', seq: row.seq, kind: row.kind, target: row.target}); return;
    }
    if (row.kind === 'scroll') {
      if (prior && prior.firstSeq <= r.armSequence) {r.ignored.push({reason: 'started-before-arm', seq: row.seq}); return;}
      if (!s.starts.has(n)) s.starts.set(n, row.seq);
      r.scrolls.push({...row, operationNonce: r.nonce, targetRole: keyFor(n)});
    } else {
      const first = s.starts.get(n);
      if (!first || first <= r.nativeWheel.seq) {r.ignored.push({reason: 'no-current-scroll-start', seq: row.seq}); return;}
      s.starts.delete(n);
      r.completions.push({...row, operationNonce: r.nonce, firstScrollSeq: first, targetRole: keyFor(n)});
      if (!s.starts.size && !r.error) r.phase = 'COMPLETED';
    }
  }
  document.addEventListener('keydown', e => {if (e.isTrusted && currentSync && currentSync.row.phase !== 'COMPLETED') syncError('WHEEL_SYNC_INTERVENING_KEY');}, {capture:true,passive:true});
  document.addEventListener('mousedown', e => {if (e.isTrusted && currentSync && currentSync.row.phase !== 'COMPLETED') syncError('WHEEL_SYNC_INTERVENING_POINTER');}, {capture:true,passive:true});

  document.addEventListener('click', e => {
    if (!(e.target instanceof Element) || !e.target.closest('[data-extra]')) return;
    d.snapshot('before-extra-click-handler');
    queueMicrotask(() => d.snapshot('after-extra-click-handler'));
  }, {capture: true, passive: true});
  document.addEventListener('mousemove', e => {
    lastPointer = {...stamp(),isTrusted:e.isTrusted,clientX:e.clientX,clientY:e.clientY};
    if (currentSync && currentSync.row.phase !== 'COMPLETED' && (e.clientX !== currentSync.row.pre.pointer.clientX || e.clientY !== currentSync.row.pre.pointer.clientY)) syncError('WHEEL_SYNC_INTERVENING_POINTER_MOVE');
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
    syncWheel(row, e);
    if (d.operation && e.isTrusted) d.operation.wheel = row;
  }, {capture: true, passive: true});
  for (const kind of ['scroll', 'scrollend']) document.addEventListener(kind, e => {
    const row = {kind, seq: ++d.sequence, ...stamp(), isTrusted: e.isTrusted,
      target: desc(e.target), targetMetric: metric(e.target),
      body: document.querySelector('dialog.reg08-dialog[open] .reg08-scroll')?.scrollTop,
      outer: document.querySelector('dialog.reg08-dialog[open]')?.scrollTop, background: scrollY};
    d.events.push(row);
    syncScroll(row, e);
    if (d.operation?.wheel && row.performanceMS >= d.operation.wheel.performanceMS) {
      d.operation[kind === 'scroll' ? 'scrollEvents' : 'scrollEnds'].push(row);
    }
  }, {capture: true, passive: true});
  d.support = {scrollend: 'onscrollend' in document, userAgent: navigator.userAgent,
    platform: navigator.platform, languages: navigator.languages};
  d.finish = () => {d.snapshot('diagnostic-final'); d.recording = false; return d;};
})();
