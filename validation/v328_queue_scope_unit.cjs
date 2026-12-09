'use strict';

const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

function fragment(file, start, end) {
  const source = fs.readFileSync(file, 'utf8');
  const first = source.indexOf(start);
  const last = source.indexOf(end, first + start.length);
  assert(first >= 0 && last > first, 'Expected the work queue hooks in ' + file);
  return source.slice(first, last);
}

const calls = [];
const context = vm.createContext({
  window: {},
  renderedWorkQueue: null,
  workQueueUnavailable: false,
  openRegister: (...args) => calls.push(JSON.parse(JSON.stringify(args))),
});
vm.runInContext(fragment('app.js', 'window.queueQualificationScope=', "$('#queueQualificationCards').onclick"), context);
vm.runInContext(fragment('queue_statistics_ui.js', 'window.openQueueProtocolApplications=', "$('#queueStatisticsFilters').onsubmit"), context);

context.window.openQueueProtocolApplications('Officer', false, 'id:42');
context.openQualificationCard(false, {}, 'pending', 'Officer');
assert.deepEqual(calls, [], 'No transition may use dates before the work queue renders');

context.renderedWorkQueue = {
  protocolFrom: '2026-12-04',
  protocolTo: '2026-12-04',
  currentFrom: '2026-12-05',
  officer: 'queue officer',
  category: 'queue category',
};
context.window.openQueueProtocolApplications('Officer', false, 'id:42');
context.window.openQueueProtocolApplications('Officer', true, 'id:42');
context.openQualificationCard(false, {queue_card_category: 'FOOD'}, 'pending', 'Current');
const protocol = {
  date_from: '2026-12-04',
  date_to: '2026-12-04',
  queue_officer: 'queue officer',
  queue_category: 'queue category',
  protocol_card_officer_key: 'id:42',
};
assert.deepEqual(calls, [
  [protocol, '', false, 'Officer'],
  [protocol, '', true, 'Officer'],
  [{
    date_from: '2026-12-05',
    date_to: '',
    queue_officer: 'queue officer',
    queue_category: 'queue category',
    queue_current: '1',
    queue_card_category: 'FOOD',
  }, 'pending', false, 'Current'],
]);
context.workQueueUnavailable = true;
context.window.openQueueProtocolApplications('Officer', true, 'id:42');
context.openQualificationCard(false, {}, 'pending', 'Current');
assert.equal(calls.length, 3, 'Unavailable data must not open the Registry');
console.log('V328_QUEUE_SCOPE_UNIT=PASS');
