'use strict';
const assert = require('node:assert/strict');
const { chromium } = require('playwright');
const launch = chromium.launch.bind(chromium);
const markers = [];

chromium.launch = async (...options) => {
  const browser = await launch(...options);
  const context = browser.newContext.bind(browser);
  browser.newContext = async (...args) => {
    const created = await context(...args);
    created.on('page', page => page.on('console', message => {
      const text = message.text();
      if (!text.startsWith('LATE_TOGGLE ')) return;
      const item = JSON.parse(text.slice('LATE_TOGGLE '.length));
      markers.push(item);
      console.log(text);
    }));
    await created.addInitScript(() => {
      const log = (phase, fields = {}) => console.log('LATE_TOGGLE ' + JSON.stringify({
        phase, at: performance.now(), ...fields,
      }));
      let armed = false, delayed = false, released = false, recordedResponse = false;
      const fetchOriginal = window.fetch.bind(window);
      window.fetch = async (request, init) => {
        const url = new URL(typeof request === 'string' ? request : request.url, location.href);
        const response = await fetchOriginal(request, init);
        if (!armed && url.pathname === '/api/supplier-edr-export' &&
            url.searchParams.get('mode') === 'selected' &&
            url.searchParams.get('type') === 'ФОП' &&
            url.searchParams.get('codes') === '00000012,РР000001' && response.ok) {
          armed = true;
          log('armed');
        }
        if (delayed && !recordedResponse && url.pathname === '/api/edr-monitoring' &&
            url.searchParams.get('entity_type') === 'individual_entrepreneur') {
          recordedResponse = true;
          log('response', {status: response.status, released});
        }
        return response;
      };
      window.addEventListener('toggle', event => {
        const panel = event.target;
        if (!armed || delayed || panel.id !== 'edrMonitoringAdvanced' || !panel.open || !event.isTrusted) return;
        delayed = true;
        event.stopImmediatePropagation();
        const field = panel.querySelector('#edrMonitoringType');
        log('held', {applied: field.dataset.appliedFilterValue});
        setTimeout(() => {
          const toggle = panel.querySelector('[data-edr-filter-section="entity_type"] .filter-accordion-toggle');
          const sectionExpandedBefore = toggle.getAttribute('aria-expanded');
          panel.dispatchEvent(new ToggleEvent('toggle', {oldState: event.oldState, newState: event.newState}));
          released = true;
          log('released', {sectionExpandedBefore, sectionExpanded: toggle.getAttribute('aria-expanded')});
        }, 400);
      }, true);
      window.addEventListener('click', event => {
        if (!delayed || recordedResponse) return;
        if (event.target.closest('[data-edr-filter-section="entity_type"] .filter-accordion-toggle')) {
          log('section-click', {released});
        }
        if (event.target.closest('[data-edr-filter-apply="entity_type"]')) {
          log('apply', {released, chosen: document.querySelector('#edrMonitoringType').value});
        }
      }, true);
    });
    return created;
  };
  return browser;
};

process.on('beforeExit', () => {
  if (process.exitCode) return;
  try {
    assert.deepEqual(markers.map(item => item.phase),
      ['armed','held','released','section-click','apply','response']);
    const [,held,released,clicked,applied,response] = markers;
    assert.equal(held.applied,'legal_entity');
    assert(released.at - held.at >= 390);
    assert.equal(released.sectionExpanded,'false');
    assert(clicked.at >= released.at && clicked.released);
    assert(applied.released && applied.chosen === 'individual_entrepreneur');
    assert(response.released && response.status === 200);
    console.log('CONTROLLED_LATE_TOGGLE=PASS delay_ms=' + Math.round(released.at - held.at));
  } catch (error) {
    console.error(error);
    process.exitCode = 1;
  }
});

