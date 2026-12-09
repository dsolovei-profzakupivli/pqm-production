'use strict';

const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const boot = fs.readFileSync('ui_improvements_boot.js', 'utf8');
const app = fs.readFileSync('app.js', 'utf8');
const start = boot.indexOf('const counts=new Map();');
const click = boot.indexOf("document.getElementById('mainNav').addEventListener('click',event=>{", start);
const end = boot.indexOf('  },true);', click);
assert(start >= 0 && click > start && end > click, 'Expected the production counter controller');
const controller = boot.slice(start, end + '  },true);'.length);
const resetTask = app.split(/\r?\n/).find(line => line.startsWith('function resetOperationalKpiFilters('));
assert(resetTask, 'Expected the production operational filter reset');
const requestFields = ['requestsSearch','requestsStatus','requestsReason','requestsDateFrom','requestsDateTo'];
const taskFields = ['operationalTaskSearch','operationalTaskType','operationalTaskOfficer','operationalTaskDateFrom'];

async function setup(id, count, permitted) {
  const controls = new Map();
  const node = key => {
    if (!controls.has(key)) controls.set(key, {
      id: key,
      value: 'old',
      addEventListener() {},
      setAttribute() {},
      querySelector() { return this.badge; },
      append(badge) { this.badge = badge; },
    });
    return controls.get(key);
  };
  const context = vm.createContext({
    document: {getElementById: node, createElement: () => ({setAttribute() {}}), addEventListener() {}},
    window: {addEventListener() {}},
    MutationObserver: class { observe() {} },
    authReady: {then() {}},
    $: selector => node(selector.slice(1)),
    currentMe: {permissions: {'tasks.read': permitted, 'appeals.read': permitted}},
    API: '/api',
    request: async url => {
      assert.match(url, /\/api\/(?:operational-tasks|violation-reports)\/summary$/);
      return {count};
    },
    PqmUi: {responseExpired: false},
    requestsTimer: 1,
    operationalTaskTimer: 2,
    requestsPage: 9,
    selectedRequestAuthority: 'other',
    clearTimeout() {},
    expired: {classList: {toggle() {}}, setAttribute() {}},
    clearState() {},
  });
  node('mainNav').addEventListener = (type, fn, capture) => {
    assert.equal(type, 'click');
    assert.equal(capture, true);
    context.callback = fn;
  };
  vm.runInContext(resetTask + '\n' + controller, context);
  await vm.runInContext('refresh()', context);
  const target = node(id);
  return {
    context, node, controls,
    click(onBadge) {
      context.callback({target: {closest(selector) {
        if (selector === '#operationalTasksNav,#requestsNav') return target;
        assert.equal(selector, '.action-count-badge:not([hidden])');
        return onBadge && !target.badge?.hidden ? target.badge : null;
      }}});
    },
  };
}

async function main() {
  let checks = 0;
  for (const id of ['requestsNav','operationalTasksNav']) {
    for (const count of [undefined,null,0,3,27]) {
      for (const permitted of [false,true]) {
        const {context,node,controls,click} = await setup(id,count,permitted);
        for (let repeat = 0; repeat < 2; repeat++) {
          for (const field of [...requestFields,...taskFields,'operationalTaskStatus']) node(field);
          for (const control of controls.values()) control.value = 'old';
          context.PqmUi.responseExpired = false;
          context.requestsPage = 9;
          context.selectedRequestAuthority = 'other';
          click(true);
          if (count > 0 && permitted) {
            if (id === 'requestsNav') {
              for (const key of requestFields) assert.equal(node(key).value,'');
              assert.equal(context.requestsPage,1);
              assert.equal(context.selectedRequestAuthority,'40996564');
              assert.equal(context.PqmUi.responseExpired,true);
            } else {
              for (const key of taskFields) assert.equal(node(key).value,'');
              assert.equal(node('operationalTaskStatus').value,'needs_action');
            }
          } else {
            assert.equal(context.requestsPage,9);
            assert.equal(context.selectedRequestAuthority,'other');
            assert.equal(context.PqmUi.responseExpired,false);
            for (const control of controls.values()) assert.equal(control.value,'old');
          }
          checks++;
        }
      }
    }
  }
  assert.equal(checks, 40);
  const requests = await setup('requestsNav', 3, true);
  requests.click(false);
  assert.equal(requests.context.requestsPage, 9);
  requests.click(true);
  requests.click(false);
  assert.equal(requests.context.PqmUi.responseExpired, false);
  assert.equal(requests.context.selectedRequestAuthority, '');
  assert.equal(requests.context.requestsPage, 1);
  const tasks = await setup('operationalTasksNav', 3, true);
  tasks.click(false);
  assert.equal(tasks.node('operationalTaskStatus').value, 'old');
  tasks.click(true);
  tasks.click(false);
  assert.equal(tasks.node('operationalTaskStatus').value, 'active');

  assert.match(fs.readFileSync('ui_tz2.css','utf8'),/\.action-count-badge\{[^}]*background:#b42318;color:#fff/);
  assert.match(boot,/createElement\('div'\);wrapper.className='pqm-clear-wrap'/);
  console.log('UI_TZ3_UNIT=PASS; navigation cases='+checks+'; positive/zero/unknown/permissions/repeated/filter reset/red badge');
}

main().catch(error => { console.error(error); process.exitCode = 1; });
