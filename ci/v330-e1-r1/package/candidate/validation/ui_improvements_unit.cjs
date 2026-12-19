const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const ui=require('../ui_improvements.js');
const buttons=new Map();let syncCalls=0;
for(const id of [...ui.resetIds,...ui.prozorroIds])buttons.set('#'+id,{textContent:ui.resetIds.includes(id)?'↺':'Оновити з Prozorro',title:'',disabled:true,closest(){return null},onclick:()=>syncCalls++,classList:{add(){}},setAttribute(key,value){this[key]=value}});
const root={querySelector:key=>buttons.get(key)};
ui.formatActionButtons(root);
for(const id of ui.resetIds){assert.equal(buttons.get('#'+id).textContent,'×');assert.equal(buttons.get('#'+id).title,'Скинути всі фільтри');assert(buttons.get('#'+id).disabled)}
for(const id of ui.prozorroIds){assert.equal(buttons.get('#'+id).textContent,'↻ Prozorro');assert.equal(buttons.get('#'+id).title,'Оновити дані з Prozorro');assert(buttons.get('#'+id).disabled)}
const busy=buttons.get('#requestsRefresh'),handler=busy.onclick;busy.textContent='Оновлення…';busy.title='Оновлення вже триває';ui.formatActionButtons(root);
assert.equal(busy.textContent,'Оновлення…');assert.equal(busy.title,'Оновлення вже триває');assert.equal(busy.onclick,handler);assert.equal(syncCalls,0);
const drawerTrash=buttons.get('#edrMonitoringReset'),svg={tagName:'svg'};
drawerTrash.closest=()=>({});drawerTrash.querySelector=selector=>selector==='svg'?svg:null;
drawerTrash.textContent='';drawerTrash.innerHTML='<svg data-existing-trash></svg>';
ui.formatActionButtons(root);ui.formatActionButtons(root);
assert.equal(drawerTrash.innerHTML,'<svg data-existing-trash></svg>','repeated formatting preserves the drawer trash SVG');
assert.equal(drawerTrash.textContent,'','drawer reset is not rewritten as x');

assert.equal(ui.compactOfficer('Дмитро САВВА'),'Дмитро САВВА');
assert.equal(ui.compactOfficer('Олена ЄРЬОМІНА'),'Олена ЄРЬОМІНА');
assert.equal(ui.compactOfficer('Не визначено'),'Не визначено');
assert.equal(ui.setOfficerRoster,undefined);
const events=[],input={value:'Назва',dispatchEvent:e=>events.push(e),focus:()=>events.push('focus')};
ui.clearInput(input);assert.equal(input.value,'');assert.equal(events[0].type,'input');assert.equal(events[0].bubbles,true);
const app=fs.readFileSync('app.js','utf8'),boot=fs.readFileSync('ui_improvements_boot.js','utf8'),css=fs.readFileSync('ui_improvements.css','utf8');
assert(app.includes('data-copy-framework-number="${esc(id)}"'));
assert(app.includes("/^UA-F-/i.test(id||'')"));
assert(boot.includes('event.stopPropagation()'));
assert(boot.includes('navigator.clipboard.writeText(button.dataset.copyFrameworkNumber)'));
assert(!/method\s*:\s*['"](?:POST|PATCH|DELETE)/.test(boot));
assert(boot.includes("['tasks.read','operationalTasksNav'"));
assert(boot.includes("['appeals.read','requestsNav'"));
assert(boot.includes('if(refreshing||document.hidden||!currentMe)return'));
assert(boot.includes('setInterval(refresh,60000)'));
assert(css.includes('#frameworkAnalyticsView .frameworks-table td{font-size:13px'));
assert(css.includes('#applicationsView #officerCards,#applicationsView #kpiCards{display:contents}'));
assert(css.includes('overflow-x:auto;overflow-y:auto'));
assert(!css.includes('>[data-kpi-card]:not('));
assert(css.includes('.pqm-clear-wrap>input{box-sizing:border-box;width:100%;min-width:0!important;max-width:100%;'));
// Execute the actual profile gating expressions without loading external data.
const profileSetup=['supportsNumericSupplierSource','numericSource','bidsReady'].map(name=>{
  const lines=app.split(/\r?\n/).map(line=>line.trim()).filter(line=>line.startsWith('const '+name+'='));
  assert.equal(lines.length,1,'exactly one profile binding for '+name);
  return lines[0];
});
const drillAttributes=['participations','wins'].map(kind=>{
  const expression=app.match(new RegExp('\\$\\{([^{}\\r\\n]+)\\}\\s+data-supplier-drill="'+kind+'"'))?.[1];
  assert.ok(expression,'profile includes the '+kind+' visibility expression');
  return expression;
});
const visibility=new vm.Script(profileSetup.join('\n')+'\n;['+drillAttributes.join(',')+']');
for(const [code,flag,expected] of [
  ['01234567',true,''],['01234567',false,'hidden'],['01234567',undefined,'hidden'],
  ['01234567','true','hidden'],['АА000001',true,'hidden'],
]){
  assert.deepEqual(Array.from(visibility.runInNewContext({code,currentMe:{ui_features:{supplier_bids_ready:flag}}})),
    [expected,expected], 'only numeric suppliers with an explicit true flag expose Bids drill-downs');
}
console.log('UI helper/contracts PASS');
