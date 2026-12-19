// V32.9 successor: approved wave1 block renderer; all interaction assertions retained.
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const {extractFunction} = require('./function_test_source.cjs');

const source = fs.readFileSync('queue_statistics_ui.js', 'utf8');
const appSource = fs.readFileSync('app.js', 'utf8');
const historySource = fs.readFileSync('history_ui.js', 'utf8');
const serverSource = fs.readFileSync('server.py', 'utf8');
const officerSource = fs.readFileSync('application_officers.py', 'utf8');
const indexSource = fs.readFileSync('index.html', 'utf8');
const stylesSource = fs.readFileSync('styles.css', 'utf8') + fs.readFileSync('uo_work_page.css', 'utf8');
const themeSource = fs.readFileSync('theme.css', 'utf8') + fs.readFileSync('uo_work_page.css', 'utf8');
const formatterDefinition = appSource.match(/const titleCaseWord=[^\n]+\r?\nconst formatOfficerName=[^\n]+;\r?\nconst formatQueueOfficer=[^\n]+;/)?.[0];
assert.ok(formatterDefinition, 'app.js exposes the shared officer-name formatters');
const formatterContext = vm.createContext({esc:value=>String(value)});
vm.runInContext(`${formatterDefinition};globalThis.formatOfficerName=formatOfficerName;globalThis.formatQueueOfficer=formatQueueOfficer;`, formatterContext);
const formatOfficerName = formatterContext.formatOfficerName;
const formatQueueOfficer = formatterContext.formatQueueOfficer;
const protocolOfficerEditDefinition = appSource.match(/const protocolOfficerEditOptions=[^\n]+;/)?.[0];
assert.ok(protocolOfficerEditDefinition, 'registry editor builds options from stored and effective protocol officer values');
const protocolEditorContext = vm.createContext({
  protocolOfficers:['Активна УО'],
  formatOfficerName,
});
vm.runInContext(`${protocolOfficerEditDefinition};globalThis.protocolOfficerEditOptions=protocolOfficerEditOptions;`, protocolEditorContext);
const protocolOfficerEditOptions = protocolEditorContext.protocolOfficerEditOptions;
test('protocol officer editor preserves stored/manual values and does not persist a computed fallback implicitly', () => {
  const automatic = protocolOfficerEditOptions({protocolOfficer:'Олена ЄРЬОМІНА',protocolOfficerStored:''});
  assert.equal(automatic[0].value,'');
  assert.equal(automatic[0].label,'Автоматично: Олена ЄРЬОМІНА');
  assert.equal(automatic[0].selected,true);
  assert.equal(automatic.some(option=>option.value==='Олена ЄРЬОМІНА'),false);

  const historicalManual = protocolOfficerEditOptions({protocolOfficer:'Не визначено',protocolOfficerStored:'Колишня УО'});
  const stored = historicalManual.find(option=>option.value==='Колишня УО');
  assert.equal(stored.selected,true);
  assert.equal(historicalManual[0].selected,false);
  assert.match(appSource,/if\(key===['\"]protocolOfficer['\"]\)editor\.innerHTML=protocolOfficerEditOptions\(row\)/);
});

function makeNode(value = '') {
  const classes = new Set();
  const summary = {textContent:'',title:''};
  return {
    value, dataset:{}, options:[], innerHTML:'', textContent:'', hidden:false, disabled:false, style:{setProperty(name,value){this[name]=value;}},
    listeners:{}, attributes:{}, classes, summary,
    get selectedOptions(){return this.options.filter(option=>option.value===this.value);},
    add(option){this.options.push(option);},
    getAttribute(name){return this.attributes[name];},
    classList:{toggle(name,active){if(active)classes.add(name);else classes.delete(name);},remove(name){classes.delete(name);},contains(name){return classes.has(name);}},
    addEventListener(type,handler){this.listeners[type]=handler;},
    replaceChildren(...children){this.options=children;this.innerHTML='';},
    setAttribute(name,value){this.attributes[name]=value;}, removeAttribute(name){delete this.attributes[name];},
    querySelector(selector){return selector==='summary'?summary:selector==='thead'?{getBoundingClientRect:()=>({height:28})}:selector==='.queue-statistics-filter-section-content'?this.content:null;},
    querySelectorAll(selector){if(selector==='[data-statistics-action]')return this.actionButtons||[];return selector==='tr'?[...this.innerHTML.matchAll(/<tr>/g)].map(()=>({getBoundingClientRect:()=>({height:30})})):[];},
    closest(){return null;},
  };
}

function harness(items) {
  const ids = [
    'queueProtocolOfficerCards','queueStatisticsDkSearch','queueStatisticsDkSummary','queueStatisticsDkOptions','queueStatisticsFilterPanel','queueStatisticsFilterToggle','queueStatisticsFilterClose','queueStatisticsWorkspace','queueStatisticsFilterApply','queueStatisticsFilterClear','queueStatisticsDkClear','queueStatisticsKpis','queueStatisticsRows','queueStatisticsMessage','queueStatisticsTrendSvg','queueStatisticsTrendChart','queueStatisticsTrendTooltip',
    'queueStatisticsFrom','queueStatisticsTo','queueStatisticsGroup','queueStatisticsFilters','queueStatisticsReset','queueStatisticsLoading','queueStatisticsSearch',
    'queueStatisticsFilterSummary','queueStatisticsPending','queueStatisticsFromField','queueStatisticsToField','queueStatisticsGroupField',
    'queueProtocolFrom','queueProtocolTo','queueProtocolApply','dateFromFilter','dateToFilter','protocolDecisionFilter','queueRegistryScope',
    'clearFiltersBtn','statusFilter','dkFilter','queueStatisticsCard','queueStatisticsVisibility','queueStatisticsDisplayReset',
    'queueDistributionRows','queueDistributionGroup','applicationEntityTypeFilter','queueDecisionStatusField',
    'queueDecisionStatusOptions','queueStatisticsNotice','queueProgressNotice',
  ];
  const nodes=Object.fromEntries(ids.map(id=>[id,makeNode()]));
  for(const selector of ['queueStatisticsNotice','queueProgressNotice']){
    nodes[selector+' button']=makeNode();
    const label=makeNode(),scope=makeNode();
    nodes[selector].querySelector=key=>({'button':nodes[selector+' button'],'[role=status]':label,'.queue-request-scope':scope})[key]||null;
  }
  nodes.queueDistributionGroup.value='category';
  nodes.queueStatisticsTable=makeNode();
  nodes.queueStatisticsTable.getClientRects=()=>[{}];
  nodes.queueStatisticsTable.getBoundingClientRect=()=>({top:410});
  const tableHead=makeNode(),tableFoot=makeNode();
  tableHead.getBoundingClientRect=()=>({height:28});
  nodes.queueStatisticsTable.querySelector=selector=>({'thead':tableHead,'tfoot':tableFoot})[selector]||null;
  const panels=Object.fromEntries(['history','analysis','trend','officers','distribution']
    .map(key=>['.queue-statistics-'+key,makeNode()]));
  const displayControls=['kpis','trend','table','distribution'].map(key=>{
    const input=makeNode();input.dataset.queueDisplay=key;return input;
  });
  nodes.queueStatisticsGroup.options=['review_officer','protocol_officer'].map(value=>({value}));
  nodes.queueDistributionGroup.options=['category','dk_code','entity_type','review_officer','protocol_officer'].map(value=>({value}));
  nodes.queueStatisticsDkField=makeNode();
  nodes.queueStatisticsDkOptions.closest=selector=>selector==='.queue-statistics-dk-field'?nodes.queueStatisticsDkField:null;
  nodes.queueStatisticsTrendSvg.getBoundingClientRect=()=>({left:0,top:0,width:900,height:250});
  const sections=['supplier_type','category','dk_code','review_officer','protocol_officer'].map(key=>{
    const section=makeNode();section.dataset.statisticsFilterSection=key;
    section.state=makeNode();section.count=makeNode();section.reset=makeNode();section.apply=makeNode();section.content=makeNode();section.toggle=makeNode();
    section.toggle.attributes['aria-expanded']='false';section.content.hidden=true;
    section.reset.dataset.statisticsFilterReset=key;section.apply.dataset.statisticsFilterApply=key;
    section.querySelector=selector=>selector==='.queue-statistics-section-state'?section.state:selector==='.queue-statistics-section-count'?section.count:selector==='[data-statistics-filter-reset]'?section.reset:selector==='[data-statistics-filter-apply]'?section.apply:selector==='.queue-statistics-filter-section-content'?section.content:selector==='.queue-statistics-section-toggle'?section.toggle:null;
    return section;
  });
  nodes.queueStatisticsFilterPanel.querySelectorAll=selector=>selector==='[data-statistics-filter-section]'?sections:[];
  nodes.queueStatisticsFilterPanel.querySelector=selector=>{const match=selector.match(/data-statistics-filter-section="([^"]+)"/);return match?sections.find(section=>section.dataset.statisticsFilterSection===match[1]):null};
  nodes.queueStatisticsFilterPanel.onclick=null;
  nodes.queueStatisticsFilterPanel.hidden=true;
  nodes.queueStatisticsFrom.value='2026-01-01';
  nodes.queueStatisticsTo.value='2026-01-31';
  nodes.queueProtocolFrom.value='2026-01-01';
  nodes.queueProtocolTo.value='2026-01-31';
  nodes.queueStatisticsGroup.value='review_officer';
  nodes.queueStatisticsPending.hidden=true;
  const controls=['supplier_type','category','review_officer','protocol_officer'].map(key=>{const node=makeNode();node.dataset.statisticsFilter=key;return node;});
  controls[0].options=['','individual_entrepreneur','legal_entity','foreign_legal_entity','unknown'].map(value=>({value}));
  const labels=controls.map(()=>makeNode());
  controls.forEach((control,index)=>{control.closest=selector=>selector==='label'?labels[index]:null;});
  const calls=[];
  const accordionCalls=[], registryLoads=[];
  const statusInputs=['active','unsuccessful','pending'].map(value=>({...makeNode(value),checked:false}));
  const window={scrollY:20,addEventListener(){},PqmFilterAccordion:{collapseControl(control){const section=sections.find(item=>item.dataset.statisticsFilterSection===control.dataset.statisticsFilter);if(!section)return false;section.toggle.setAttribute('aria-expanded','false');section.content.hidden=true;accordionCalls.push(control.dataset.statisticsFilter);return true;},collapseAll(){sections.forEach(section=>{section.toggle.setAttribute('aria-expanded','false');section.content.hidden=true})}}};
  const trendButtons=['day','week','month','year'].map(value=>{const node=makeNode();node.dataset.trendGranularity=value;return node;});
  const trendTypes=['area','line'].map(value=>{const node=makeNode();node.dataset.trendType=value;return node;});
  const trendSeries=['submitted','active','unsuccessful','pending'].map(value=>{const node=makeNode();node.dataset.trendSeries=value;return node;});
  const summarize=(rows)=>{
    const totals={total:0,active:0,unsuccessful:0,pending:0},byDate=new Map(),diagnostics={empty_status:0,unknown_status:0,null_status:0,missing_qualification:0,unknown_values:[]};
    for(const row of rows){const n=Number(row.total||0);totals.total+=n;if(Object.hasOwn(totals,row.status)&&row.status!=='total')totals[row.status]+=n;else if(row.status==='')diagnostics.empty_status+=n;else if(row.status!=null){diagnostics.unknown_status+=n;diagnostics.unknown_values.push({status:row.status,total:n});}
      const date=row.date||'2026-01-01',bucket=byDate.get(date)||{date,submitted:0,active:0,unsuccessful:0,pending:0,empty_status:0,unknown_status:0,null_status:0,missing_qualification:0};bucket.submitted+=n;if(Object.hasOwn(bucket,row.status))bucket[row.status]+=n;else if(row.status==='')bucket.empty_status+=n;else if(row.status!=null)bucket.unknown_status+=n;byDate.set(date,bucket);}
    return{items:rows,totals,diagnostics,trend:[...byDate.values()],filter_options:{category:[...new Set(items.map(row=>row.category||''))],dk_code:[...new Set(items.map(row=>row.dk_code||'').filter(Boolean))],review_officer:[...new Set(items.map(row=>row.review_officer||''))],protocol_officer:[...new Set(items.map(row=>row.protocol_officer||''))]}};
  };
  let context;
  context=vm.createContext({
    API:'/api',URLSearchParams,Option:function Option(text,value){this.text=text;this.value=value;},window,document:{body:makeNode(),addEventListener(){}},
    Date:class extends Date { constructor(...args){super(...(args.length?args:['2026-01-31T12:00:00']));} },
    $(selector){return selector==='.queue-statistics-table'?nodes.queueStatisticsTable:panels[selector]||nodes[selector.replace(/^#/,'')];},
    $$(selector){return {'[data-statistics-filter]':controls,'[data-trend-granularity]':trendButtons,'[data-trend-type]':trendTypes,
      '[data-trend-series]':trendSeries,'[data-queue-display]':displayControls,'#queueDecisionStatusOptions input':statusInputs}[selector]||[];},
    request:async url=>{
      calls.push(url);
      const query=new URL(url,'https://pqm.test').searchParams;
      if(query.get('summary')==='review-progress')return {items:[]};
      const entityType=query.get('entity_type'),protocolKey=query.get('protocol_card_officer_key');
      let scope=items.filter(row=>(!entityType||row.entity_type===entityType)&&(!protocolKey||row.protocol_card_officer_key===protocolKey));
      for(const key of ['category','review_officer','protocol_officer']){
        const value=query.get(key);
        if(value)scope=scope.filter(row=>(row[key]||'')===(value==='__unassigned__'?'':value));
      }
      const codes=query.getAll('dk_code');
      if(codes.length)scope=scope.filter(row=>codes.includes(row.dk_code||''));
      const decisions=query.getAll('decision_status');
      const rows=scope.filter(row=>!decisions.length||decisions.includes(row.status));
      return {...summarize(rows),kpi_totals:summarize(scope).totals};
    },
    esc:value=>String(value),formatOfficerName,displayDateOnly:value=>value,
    filterSelections:{dk:new Set(),status:new Set()},filterDrafts:{dk:new Set(),status:new Set()},
    registryClassificationScope:{},registryProtocolScopeLabel:null,categoryFilter:'',workQueueUnavailable:false,
    resetApplicationsForExternalKpi(){
      context.registryClassificationScope={};context.filterSelections.dk.clear();
      context.filterDrafts.dk.clear();context.filterSelections.status.clear();context.categoryFilter='';
    },
    syncPrimaryFilters(){},updateMultiSummary(){},saveFilterState(){},updateApplicationFilterStyles(){},showModule(){},
    loadApplicationsForExternalKpi:async()=>{
      registryLoads.push({
        ...context.registryClassificationScope,entity_type:nodes.applicationEntityTypeFilter.dataset.appliedFilterValue,
        status:[...context.filterSelections.status],dk_code:[...context.filterSelections.dk],
        category:context.categoryFilter,date_from:nodes.dateFromFilter.value,date_to:nodes.dateToFilter.value,
        protocol_decision:nodes.protocolDecisionFilter.value
      });
    },page:1,
  });
  window.queueQualificationScope=()=>({date_from:nodes.queueProtocolFrom.value,date_to:nodes.queueProtocolTo.value});
  const functions=['createWorkQueueRequest','setWorkQueueNotice','workQueueScopeLabel','setAppliedFilterValue'];
  vm.runInContext(functions.map(name=>extractFunction(appSource,name)).join('\n'),context);
  const testSource=source.replace('  function renderTrend() {','  window.__buildTrendBuckets=buildTrendBuckets;\n\n  function renderTrend() {');
  vm.runInContext(testSource,context,{filename:'queue_statistics_ui.js'});
  return{context,nodes,calls,controls,labels,sections,trendButtons,accordionCalls,registryLoads,statusInputs};
}

const sample=[
  {review_officer:'ДМИТРО САВВА',protocol_officer:'ОЛЕНА ЄРЬОМІНА',dk_code:'02100000-6',category:'ЇЖА',entity_type:'individual_entrepreneur',status:'active',total:3,date:'2026-01-01'},
  {review_officer:'ДМИТРО САВВА',protocol_officer:'ТЕТЯНА ФЕДЧЕНКО',dk_code:'02100000-6',category:'ЇЖА',entity_type:'individual_entrepreneur',status:'unsuccessful',total:1,date:'2026-01-02'},
  {review_officer:'СВІТЛАНА НАМЯСЕНКО',protocol_officer:'ТЕТЯНА ФЕДЧЕНКО',dk_code:'03000000-1',category:'ПОСЛУГИ',entity_type:'legal_entity',status:'pending',total:2,date:'2026-01-03'},
];

function click(root,selector,dataset){
  root.onclick({target:{closest:key=>key===selector?{dataset}:null}});
}

function actionForRow(h,label,countLabel){
  const row=[...h.nodes.queueStatisticsRows.innerHTML.matchAll(/<tr>[\s\S]*?<\/tr>/g)]
    .find(([markup])=>markup.includes(label))?.[0];
  assert.ok(row,'statistics contains the expected officer row');
  const button=[...row.matchAll(/data-statistics-action="(\d+)" aria-label="([^"]+)"/g)]
    .find(([, , name])=>name.includes(countLabel));
  assert.ok(button,'the row contains the expected count button');
  return button[1];
}

test('FOP rejected number drilldown transfers every applied filter and canonical status to the registry',async()=>{
  const key='id:41';
  const h=harness(sample.map(row=>({...row,protocol_card_officer_key:row.status==='unsuccessful'?key:'id:57'})));
  h.context.registryClassificationScope={queue_officer:'Попередня УО'};
  h.context.window.refreshQueueApplicationStatistics();
  await new Promise(resolve=>setImmediate(resolve));
  h.controls.find(control=>control.dataset.statisticsFilter==='supplier_type').value='individual_entrepreneur';
  h.controls.find(control=>control.dataset.statisticsFilter==='category').value='ЇЖА';
  h.controls.find(control=>control.dataset.statisticsFilter==='review_officer').value='ДМИТРО САВВА';
  h.controls.find(control=>control.dataset.statisticsFilter==='protocol_officer').value=key;
  const dkChoice={checked:true,value:'02100000-6'};
  h.nodes.queueStatisticsDkOptions.onchange({target:{closest:selector=>selector==='[data-statistics-dk-option]'?dkChoice:null}});
  h.nodes.queueStatisticsFilterApply.onclick();
  await new Promise(resolve=>setImmediate(resolve));
  const query=new URL(h.calls.at(-1),'https://pqm.test').searchParams;
  assert.equal(query.get('protocol_card_officer_key'),key);
  assert.equal(query.has('protocol_officer'),false);
  click(h.nodes.queueStatisticsRows,'[data-statistics-action]',{
    statisticsAction:actionForRow(h,'Дмитро САВВА','Відхилено')
  });
  assert.deepEqual(h.registryLoads,[{
    protocol_card_officer_key:key,protocol_officer:'',queue_officer:'',review_officer:'ДМИТРО САВВА',
    entity_type:'individual_entrepreneur',status:['Відхилено'],dk_code:['02100000-6'],
    category:'ЇЖА',date_from:'2026-01-01',date_to:'2026-01-31',protocol_decision:''
  }]);
  assert.deepEqual([...h.context.filterDrafts.dk],['02100000-6'],'drilldown synchronizes independent DK drafts');
  assert.notEqual(h.context.filterDrafts.dk,h.context.filterSelections.dk);
  assert.equal(h.context.registryClassificationScope.actual_status,undefined,'no broad status-only guard replaces the selected status');
});

test('statistics filters stay drafts until applied, and a section check applies only that dimension',async()=>{
  const h=harness(sample);
  h.context.window.refreshQueueApplicationStatistics();
  await new Promise(resolve=>setImmediate(resolve));
  for(const [key,value] of [['supplier_type','individual_entrepreneur'],['supplier_type','legal_entity'],
    ['category','ЇЖА'],['review_officer','ДМИТРО САВВА'],['protocol_officer','ТЕТЯНА ФЕДЧЕНКО']]){
    const control=h.controls.find(item=>item.dataset.statisticsFilter===key),section=h.sections.find(item=>item.dataset.statisticsFilterSection===key);
    const count=h.calls.length;
    section.toggle.setAttribute('aria-expanded','true');section.content.hidden=false;
    control.value=value;control.onchange();
    assert.equal(h.calls.length,count,`${key} remains a draft after changing the selector`);
    assert.equal(section.toggle.attributes['aria-expanded'],'true');
    assert.equal(section.classList.contains('filter-pending'),true);
    assert.equal(section.apply.hidden,false);
    h.nodes.queueStatisticsFilterPanel.onclick({target:{closest:selector=>selector==='[data-statistics-filter-apply]'?section.apply:null}});
    await new Promise(resolve=>setImmediate(resolve));
    assert.equal(h.calls.length,count+1);
    assert.equal(section.toggle.attributes['aria-expanded'],'false');assert.equal(section.content.hidden,true);
    assert.equal(section.classList.contains('filter-active'),true);
    assert.equal(section.classList.contains('filter-pending'),false);
    assert.equal(section.apply.hidden,true);
    assert.equal(new URL(h.calls.at(-1),'https://pqm.test').searchParams.get(key==='supplier_type'?'entity_type':key),value);
  }
  const count=h.calls.filter(url=>url.includes('application-statistics')).length;
  h.nodes.queueStatisticsDkOptions.onchange({target:{closest:selector=>selector==='[data-statistics-dk-option]'?{checked:true,value:'02100000-6'}:null}});
  await new Promise(resolve=>setImmediate(resolve));
  assert.equal(h.calls.filter(url=>url.includes('application-statistics')).length,count,'DK checkbox edits do not update results before application');
  assert.equal(h.sections[2].apply.hidden,false,'a changed DK draft exposes its check action');
});

test('a statistics name toggles only its analytics dimension and a decision KPI stays in analytics',async()=>{
  const h=harness(sample);
  await h.context.window.refreshQueueApplicationStatistics();
  click(h.nodes.queueStatisticsKpis,'[data-decision-kpi]',{decisionKpi:'unsuccessful'});
  await new Promise(resolve=>setImmediate(resolve));
  assert.equal(h.registryLoads.length,0,'decision KPI must not open the registry');
  assert.equal(new URL(h.calls.at(-1),'https://pqm.test').searchParams.get('decision_status'),'unsuccessful');
  const officer={statisticsDimension:'review_officer',dimensionValue:'ДМИТРО САВВА'};
  assert.match(h.nodes.queueStatisticsRows.innerHTML,/data-dimension-value="ДМИТРО САВВА" aria-pressed="false"/);
  click(h.nodes.queueStatisticsRows,'[data-statistics-dimension]',officer);
  await new Promise(resolve=>setImmediate(resolve));
  assert.match(h.nodes.queueStatisticsRows.innerHTML,/data-dimension-value="ДМИТРО САВВА" aria-pressed="true"/);
  assert.equal(h.registryLoads.length,0,'a name filters the analytics without opening the registry');
  let query=new URL(h.calls.at(-1),'https://pqm.test').searchParams;
  assert.equal(query.get('review_officer'),officer.dimensionValue);
  assert.equal(query.get('decision_status'),'unsuccessful');
  click(h.nodes.queueStatisticsRows,'[data-statistics-dimension]',officer);
  await new Promise(resolve=>setImmediate(resolve));
  assert.match(h.nodes.queueStatisticsRows.innerHTML,/data-dimension-value="ДМИТРО САВВА" aria-pressed="false"/);
  query=new URL(h.calls.at(-1),'https://pqm.test').searchParams;
  assert.equal(query.has('review_officer'),false);
  assert.equal(query.get('decision_status'),'unsuccessful','toggling name off preserves the independently applied status');
  assert.equal(h.registryLoads.length,0);
});

test('a distribution count opens its exact registry cohort and leaves the analytics scope in place',async()=>{
  const h=harness(sample);
  await h.context.window.refreshQueueApplicationStatistics();
  const rows=h.nodes.queueDistributionRows;
  const initial=h.calls.length;
  click(rows,'[data-statistics-dimension]',{statisticsDimension:'category',dimensionValue:'ЇЖА'});
  await new Promise(resolve=>setImmediate(resolve));
  assert.equal(h.calls.length,initial+1);
  assert.equal(new URL(h.calls.at(-1),'https://pqm.test').searchParams.get('category'),'ЇЖА');
  assert.equal(h.registryLoads.length,0);
  const count=rows.innerHTML.match(/data-statistics-action="(\d+)" aria-label="ЇЖА: 4"/)?.[1];
  assert.ok(count,'the categorized distribution exposes a drilldown for all four matching rows');
  click(rows,'[data-statistics-action]',{statisticsAction:count});
  assert.deepEqual(h.registryLoads,[{
    entity_type:'',status:[],dk_code:[],category:'ЇЖА',date_from:'2026-01-01',date_to:'2026-01-31',protocol_decision:''
  }]);
  assert.equal(h.calls.length,initial+1,'the number must not alter the current analytics selection');
  click(rows,'[data-statistics-dimension]',{statisticsDimension:'category',dimensionValue:'ЇЖА'});
  await new Promise(resolve=>setImmediate(resolve));
  assert.equal(new URL(h.calls.at(-1),'https://pqm.test').searchParams.has('category'),false);
  assert.equal(h.registryLoads.length,1);
});

test('ordinary registry supplier type filter is visible, persisted, query-backed, and cleared independently of saved views',()=>{
  const select=indexSource.match(/<select id="applicationEntityTypeFilter"[^>]*>([\s\S]*?)<\/select>/)?.[0]||'';
  assert.ok(select,'the registry exposes a dedicated supplier-type selector');
  for(const [value,label] of [['','Усі типи постачальника'],['individual_entrepreneur','ФОП'],['legal_entity','ЮО та інші'],['foreign_legal_entity','Нерезидент'],['unknown','Потребує перевірки']]){
    assert.ok(select.includes(`<option value="${value}">${label}</option>`),`registry selector offers ${label}`);
  }
  assert.match(extractFunction(appSource,'currentFilterParams'),/entity_type:appliedFilterValue\('applicationEntityTypeFilter'\)/,'only applied type participates in registry requests and counts');
  assert.match(appSource,/\$\('#applicationEntityTypeFilter'\)\.onchange=updateApplicationFilterStyles/,'editing the selector presents a draft');
  assert.match(appSource,/applyTypeFilterDraft\('applicationEntityTypeFilter'\)/,'applying the registry filter commits its type');
  assert.match(appSource,/entityType:appliedFilterValue\('applicationEntityTypeFilter'\)/,'the ordinary filter survives registry reloads');
  const restore = [
    'setAppliedFilterValue', 'appliedFilterValue', 'restoreProtocolDecisionFilter', 'restoreFilterState'
  ].map(name => extractFunction(appSource, name)).join('\n');
  const cases = [
    ['', 'legal_entity', ''],
    ['?entity_type=individual_entrepreneur', 'individual_entrepreneur', ''],
    ['?entity_type=', '', ''],
    ['?protocol_decision=%20admit%20', '', 'admit'],
    ['?reviewed_only=1', '', '__reviewed__'],
    ['?protocol_decision=%20admit%20&entity_type=individual_entrepreneur', 'individual_entrepreneur', 'admit'],
    ['?reviewed_only=1&entity_type=', '', '__reviewed__']
  ];
  for (const [search, type, decision] of cases) {
    const controls = new Map();
    const context = vm.createContext({
      URLSearchParams,
      location: {search},
      filterStateKey: 'registry',
      localStorage: {
        getItem: () => JSON.stringify({entityType:'legal_entity'}),
        removeItem: () => assert.fail('restoring a valid registry filter must not clear local storage')
      },
      $: selector => {
        if (!controls.has(selector)) controls.set(selector, makeNode());
        return controls.get(selector);
      },
      $$: () => [],
      filterSelections: {status:new Set(), dk:new Set()},
      filterDrafts: {status:new Set(), dk:new Set()},
      syncPrimaryFilters() {}
    });
    vm.runInContext(restore + '\nrestoreFilterState();', context);
    assert.equal(controls.get('#applicationEntityTypeFilter').value, type, search);
    assert.equal(context.appliedFilterValue('applicationEntityTypeFilter'), type, search);
    assert.equal(controls.get('#protocolDecisionFilter').value, decision, search);
  }
  assert.match(appSource,/setAppliedFilterValue\('applicationEntityTypeFilter',''\)/,'reset returns the applied type selector to All');
  assert.match(appSource,/toggle\('#applicationEntityTypeFilter',appliedFilterValue\('applicationEntityTypeFilter'\)\)/,'the active applied type is reflected in registry filter styling');
  assert.match(appSource,/body:JSON\.stringify\(\{name,columns:applicationProfileColumns\(\),kpis:profile\(\)\.kpis,sorts:multiSort,/,'saved user views continue to store only their existing columns, KPIs, and sorts');
});

test('statistics keeps existing default grouping and supports protocol grouping without changing totals',async()=>{
  const h=harness(sample);
  await Promise.all([h.context.window.refreshQueueApplicationStatistics(),h.context.window.refreshQueueProtocolProgress()]);
  await new Promise(resolve=>setImmediate(resolve));
  const requests=h.calls.map(url=>new URL(url,'https://pqm.test'));
  const progress=requests.find(url=>url.searchParams.get('summary')==='review-progress');
  const stats=requests.find(url=>url.searchParams.get('summary')==='application-statistics');
  assert.equal(progress.searchParams.get('group_by'),'protocol_officer');
  assert.equal(progress.searchParams.get('date_from'),'2026-01-01');
  assert.equal(progress.searchParams.get('date_to'),'2026-01-31');
  assert.equal(stats.searchParams.has('group_by'),false);
  assert.match(h.nodes.queueStatisticsKpis.innerHTML,/Допущено/);
  assert.match(h.nodes.queueStatisticsKpis.innerHTML,/>3</);
  assert.match(h.nodes.queueStatisticsKpis.innerHTML,/Відхилено/);
  assert.match(h.nodes.queueStatisticsKpis.innerHTML,/Надійшло/);
  assert.match(h.nodes.queueStatisticsTrendSvg.innerHTML,/trend-submitted/);
  assert.match(h.nodes.queueStatisticsTrendSvg.innerHTML,/trend-active/);
  assert.match(h.nodes.queueStatisticsTrendSvg.innerHTML,/trend-unsuccessful/);
  assert.match(h.nodes.queueStatisticsRows.innerHTML,/Дмитро САВВА/);
  assert.match(h.nodes.queueStatisticsRows.innerHTML,/Світлана НАМЯСЕНКО/);
  assert.equal(h.nodes.queueStatisticsMessage.textContent,'');
  assert.ok(h.nodes.queueStatisticsFromField.classList.contains('filter-active'));
  assert.ok(h.nodes.queueStatisticsToField.classList.contains('filter-active'));
  assert.equal(h.nodes.queueStatisticsFilterSummary.textContent,'Фільтри');
  assert.equal(h.nodes.queueStatisticsGroup.value,'review_officer');
});

test('inverted statistics date range is rejected without issuing a request',async()=>{
  const h=harness([]);
  h.nodes.queueStatisticsFrom.value='2026-02-01';
  h.nodes.queueStatisticsTo.value='2026-01-01';
  h.nodes.queueStatisticsFilters.onsubmit({preventDefault(){}});
  await new Promise(resolve=>setImmediate(resolve));
  assert.equal(h.calls.length,0);
  assert.equal(h.nodes.queueStatisticsMessage.textContent,'Дата «До» має бути не раніше дати «Від»');
});

test('statistics table reserves viewport space based on its page position regardless of the row count',async()=>{
  for(const count of [3,5,8]){
    const items=Array.from({length:count},(_,index)=>({review_officer:`УО ${index}`,protocol_officer:`УО ${index}`,dk_code:'',category:'',status:'active',total:1}));
    const h=harness(items);
    h.context.window.refreshQueueApplicationStatistics();
    await new Promise(resolve=>setImmediate(resolve));
    assert.equal(h.nodes.queueStatisticsTable.dataset.rowCount,String(count));
    assert.equal(h.nodes.queueStatisticsTable.style['--queue-table-page-top'],'430px');
    assert.equal(h.nodes.queueStatisticsTable.style.maxHeight,undefined);
  }
});

test('filter apply refreshes the applied period; grouping does not change aggregate totals',async()=>{
  const h=harness(sample);
  h.context.window.refreshQueueApplicationStatistics();
  await new Promise(resolve=>setImmediate(resolve));
  const before=h.nodes.queueStatisticsKpis.innerHTML;
  h.nodes.queueStatisticsFrom.value='2026-01-02';
  h.nodes.queueStatisticsFrom.listeners.input();
  assert.ok(!h.nodes.queueStatisticsFromField.classList.contains('filter-active'));
  assert.equal(h.nodes.queueStatisticsPending.hidden,false);
  assert.match(h.nodes.queueStatisticsPending.textContent,/ще не застосовано/);
  h.nodes.queueStatisticsGroup.value='protocol_officer';
  h.nodes.queueStatisticsGroup.onchange();
  assert.ok(!h.nodes.queueStatisticsGroupField.classList.contains('filter-active'));
  assert.match(h.nodes.queueStatisticsRows.innerHTML,/Олена ЄРЬОМІНА/);
  assert.match(h.nodes.queueStatisticsRows.innerHTML,/Тетяна ФЕДЧЕНКО/);
  assert.equal(h.nodes.queueStatisticsKpis.innerHTML,before);
  h.controls.find(control=>control.dataset.statisticsFilter==='category').value='ЇЖА';
  h.controls.find(control=>control.dataset.statisticsFilter==='category').onchange();
  await new Promise(resolve=>setImmediate(resolve));
  assert.equal(h.nodes.queueStatisticsFilterSummary.textContent,'Фільтри');
  assert.ok(h.sections.find(section=>section.dataset.statisticsFilterSection==='category').classList.contains('filter-pending'));
  assert.equal(h.nodes.queueStatisticsKpis.innerHTML,before,'draft dates and dimensions do not change totals');
  h.nodes.queueStatisticsFilterToggle.onclick();
  assert.equal(h.nodes.queueStatisticsFilterPanel.hidden,false);
  assert.equal(h.nodes.queueStatisticsFilterToggle.attributes['aria-expanded'],'true');
  h.nodes.queueStatisticsFilterToggle.onclick();
  assert.equal(h.nodes.queueStatisticsFilterPanel.hidden,true,'closing the panel does not discard a draft');
  assert.equal(h.nodes.queueStatisticsFilterToggle.attributes['aria-expanded'],'false');
  h.nodes.queueStatisticsFilterToggle.onclick();
  h.nodes.queueStatisticsFilterApply.onclick();
  await new Promise(resolve=>setImmediate(resolve));
  assert.equal(h.nodes.queueStatisticsFilterSummary.textContent,'Фільтри · 1');
  assert.ok(h.sections.find(section=>section.dataset.statisticsFilterSection==='category').classList.contains('filter-active'));
  const applied=new URL(h.calls.at(-1),'https://pqm.test').searchParams;
  assert.equal(applied.get('category'),'ЇЖА');
  assert.equal(applied.get('date_from'),'2026-01-01','drawer Apply keeps the last submitted date range');
  assert.equal(h.nodes.queueStatisticsPending.hidden,false,'the date edit is still pending');
  assert.equal(h.nodes.queueStatisticsFilterPanel.hidden,true);
  const appliedKpis=h.nodes.queueStatisticsKpis.innerHTML;
  h.nodes.queueStatisticsFilterToggle.onclick();
  h.nodes.queueStatisticsFilterToggle.onclick();
  assert.equal(h.nodes.queueStatisticsKpis.innerHTML,appliedKpis,'closing the panel preserves applied filters');
  h.nodes.queueStatisticsReset.onclick();
  await new Promise(resolve=>setImmediate(resolve));
  assert.equal(h.nodes.queueStatisticsFilterSummary.textContent,'Фільтри');
  assert.ok(h.sections.every(section=>!section.classList.contains('filter-active')));
  assert.ok(!h.nodes.queueStatisticsGroupField.classList.contains('filter-active'));
  assert.equal(h.nodes.queueStatisticsGroup.value,'review_officer');
  assert.equal(h.nodes.queueStatisticsFrom.value,'2026-01-01');
  assert.equal(h.nodes.queueStatisticsTo.value,'2026-01-31');
});

test('closing by the panel x keeps drafts and per-filter x clears only that applied filter',async()=>{
  const h=harness(sample);
  h.context.window.refreshQueueApplicationStatistics();
  await new Promise(resolve=>setImmediate(resolve));
  const category=h.controls.find(control=>control.dataset.statisticsFilter==='category');
  category.value='ЇЖА';category.onchange();
  h.nodes.queueStatisticsFilterApply.onclick();
  await new Promise(resolve=>setImmediate(resolve));
  h.nodes.queueStatisticsDkOptions.onchange({target:{closest:selector=>selector==='[data-statistics-dk-option]'?{checked:true,value:'02100000-6'}:null}});
  h.nodes.queueStatisticsFilterToggle.onclick();
  h.nodes.queueStatisticsFilterClose.onclick();
  assert.equal(h.nodes.queueStatisticsFilterPanel.hidden,true);
  h.nodes.queueStatisticsFilterToggle.onclick();
  const categorySection=h.sections.find(section=>section.dataset.statisticsFilterSection==='category');
  assert.ok(categorySection.classList.contains('filter-active'));
  assert.ok(h.sections.find(section=>section.dataset.statisticsFilterSection==='dk_code').classList.contains('filter-pending'),'closing and reopening preserves an unapplied multiselect draft');
  h.nodes.queueStatisticsFilterPanel.onclick({target:{closest(selector){return selector==='[data-statistics-filter-reset]'?categorySection.reset:null;}}});
  await new Promise(resolve=>setImmediate(resolve));
  const latest=new URL(h.calls.at(-1),'https://pqm.test');
  assert.equal(latest.searchParams.has('category'),false,'single x removes its applied filter');
  assert.equal(latest.searchParams.has('dk_code'),false,'another draft is not applied');
  assert.equal(categorySection.toggle.attributes['aria-expanded'],'false','the filter x does not reopen or toggle its section');
  assert.equal(categorySection.content.hidden,true);
  assert.ok(h.sections.find(section=>section.dataset.statisticsFilterSection==='dk_code').classList.contains('filter-pending'),'independent x preserves another dimension draft');
});

test('per-filter check applies only its own draft dimension and collapses that section',async()=>{
  const h=harness(sample);
  h.context.window.refreshQueueApplicationStatistics();
  await new Promise(resolve=>setImmediate(resolve));
  h.controls.find(control=>control.dataset.statisticsFilter==='supplier_type').value='individual_entrepreneur';
  h.controls.find(control=>control.dataset.statisticsFilter==='category').value='ЇЖА';
  const apply=h.sections.find(section=>section.dataset.statisticsFilterSection==='supplier_type').apply;
  h.nodes.queueStatisticsFilterPanel.onclick({target:{closest:selector=>selector==='[data-statistics-filter-apply]'?apply:null}});
  await new Promise(resolve=>setImmediate(resolve));
  const query=new URL(h.calls.at(-1),'https://pqm.test').searchParams;
  assert.equal(query.get('entity_type'),'individual_entrepreneur');
  assert.equal(query.has('category'),false,'an unrelated unapplied draft is not included');
  assert.equal(h.sections[0].toggle.attributes['aria-expanded'],'false','applying collapses the row');
  assert.equal(h.sections[0].content.hidden,true);
});

test('clear all resets drawer filters but preserves the selected date range',async()=>{
  const h=harness(sample);
  h.context.window.refreshQueueApplicationStatistics();
  await new Promise(resolve=>setImmediate(resolve));
  h.controls.find(control=>control.dataset.statisticsFilter==='category').value='ЇЖА';
  h.nodes.queueStatisticsFilterApply.onclick();
  await new Promise(resolve=>setImmediate(resolve));
  h.nodes.queueStatisticsFrom.value='2026-01-02';
  h.nodes.queueStatisticsTo.value='2026-01-20';
  h.nodes.queueStatisticsFilters.onsubmit({preventDefault(){}});
  await new Promise(resolve=>setImmediate(resolve));
  h.nodes.queueStatisticsFilterClear.onclick();
  await new Promise(resolve=>setImmediate(resolve));
  const latest=new URL(h.calls.at(-1),'https://pqm.test');
  assert.equal(latest.searchParams.get('date_from'),'2026-01-02');
  assert.equal(latest.searchParams.get('date_to'),'2026-01-20');
  assert.equal(latest.searchParams.has('category'),false);
  assert.equal(h.nodes.queueStatisticsFilterSummary.textContent,'Фільтри');
});

test('submitted KPI and status values stay aligned while anomalies remain visible',async()=>{
  const rows=[
    {...sample[0],total:1},
    {...sample[1],total:1},
    {...sample[2],total:2},
    {...sample[2],status:'pending',total:1},
    {...sample[2],status:'pending',total:1},
    {...sample[2],status:'',total:1},
    {...sample[2],status:'paused',total:1},
  ];
  const h=harness(rows);h.context.window.refreshQueueApplicationStatistics();
  await new Promise(resolve=>setImmediate(resolve));
  assert.match(h.nodes.queueStatisticsKpis.innerHTML,/Надійшло/);
  assert.match(h.nodes.queueStatisticsKpis.innerHTML,/>8</);
  assert.match(h.nodes.queueStatisticsKpis.innerHTML,/>4</,'NULL/missing status normalization is represented in the pending KPI');
  assert.match(h.nodes.queueStatisticsMessage.textContent,/порожній статус: 1/);
  assert.match(h.nodes.queueStatisticsMessage.textContent,/невідомий статус: 1/);
  assert.match(h.nodes.queueStatisticsMessage.textContent,/різниця 2/);
});

test('trend switches day/week/month, fills empty periods and exposes a keyboard tooltip',async()=>{
  const h=harness(sample);
  h.context.window.refreshQueueApplicationStatistics();
  await new Promise(resolve=>setImmediate(resolve));
  const daily=h.nodes.queueStatisticsTrendSvg.innerHTML;
  assert.equal((daily.match(/trend-axis-label/g)||[]).length,5,'daily view caps axis labels while retaining the selected range');
  assert.match(daily,/trend-line trend-submitted/);
  const week=h.trendButtons.find(button=>button.dataset.trendGranularity==='week');
  week.onclick();
  const weekly=h.nodes.queueStatisticsTrendSvg.innerHTML;
  assert.ok((weekly.match(/trend-axis-label/g)||[]).length<=6);
  assert.equal(week.attributes['aria-pressed'],'true');
  const month=h.trendButtons.find(button=>button.dataset.trendGranularity==='month');
  month.onclick();
  const monthly=h.nodes.queueStatisticsTrendSvg.innerHTML;
  assert.equal((monthly.match(/trend-axis-label/g)||[]).length,1,`monthly view includes the selected calendar month: ${monthly}`);
  h.nodes.queueStatisticsTrendSvg.onkeydown({key:'ArrowRight',preventDefault(){}});
  assert.equal(h.nodes.queueStatisticsTrendTooltip.hidden,false);
  assert.match(h.nodes.queueStatisticsTrendTooltip.innerHTML,/Надійшло:/);
  assert.equal(h.nodes.queueStatisticsKpis.innerHTML.match(/<span>Надійшло<\/span>/g)?.length,1);
});

test('daily, Monday-based weekly and calendar-month buckets count intervals instead of accumulating',()=>{
  const h=harness([]);
  const rows=[
    {date:'2026-01-01',submitted:2,active:2,unsuccessful:0,pending:0},
    {date:'2026-01-03',submitted:5,active:0,unsuccessful:3,pending:2},
    {date:'2026-01-08',submitted:1,active:0,unsuccessful:0,pending:1},
    {date:'2026-01-11',submitted:3,active:1,unsuccessful:2,pending:0},
  ];
  const bucket=(granularity,start='2026-01-01',end='2026-01-11')=>JSON.parse(JSON.stringify(h.context.window.__buildTrendBuckets(rows,start,end,granularity)));
  const daily=bucket('day');
  assert.deepEqual(daily.map(row=>row.date),Array.from({length:11},(_,index)=>new Date(Date.UTC(2026,0,index+1)).toISOString().slice(0,10)));
  assert.deepEqual(daily.map(row=>row.submitted),[2,0,5,0,0,0,0,1,0,0,3],'empty calendar days are zero and daily values are not cumulative');
  assert.deepEqual(daily.map(row=>row.active),[2,0,0,0,0,0,0,0,0,0,1]);
  const weekly=bucket('week');
  assert.deepEqual(weekly.map(row=>row.date),['2025-12-29','2026-01-05'],'week keys begin on Monday');
  assert.deepEqual(weekly.map(row=>row.submitted),[7,4],'weekly values count only applications received in each Monday-based week, not cumulative totals');
  const monthly=bucket('month','2026-01-01','2026-03-31');
  assert.deepEqual(monthly.map(row=>row.date),['2026-01-01','2026-02-01','2026-03-01']);
  assert.deepEqual(monthly.map(row=>row.submitted),[11,0,0],'calendar months with no applications are zero');
});

test('DK code accepts multiple selected values as one applied filter dimension',async()=>{
  assert.doesNotMatch(source,/Чернетка/,'the visible UI does not expose an internal draft label');
  const h=harness(sample);
  h.context.window.refreshQueueApplicationStatistics();
  await new Promise(resolve=>setImmediate(resolve));
  const initial=h.nodes.queueStatisticsKpis.innerHTML;
  const first={value:'02100000-6',checked:true,closest:selector=>selector==='[data-statistics-dk-option]'?first:null};
  h.nodes.queueStatisticsDkOptions.onchange({target:first});
  assert.equal(h.nodes.queueStatisticsFilterSummary.textContent,'Фільтри');
  assert.equal(h.nodes.queueStatisticsDkSummary.textContent,'Не застосовано: 1');
  assert.equal(h.nodes.queueStatisticsKpis.innerHTML,initial,'draft DK selection does not alter statistics before Apply');
  h.nodes.queueStatisticsDkSearch.value='030';
  h.nodes.queueStatisticsDkSearch.listeners.input();
  assert.match(h.nodes.queueStatisticsDkOptions.innerHTML,/value="02100000-6" checked/,'search preserves the selected code');
  assert.match(h.nodes.queueStatisticsDkOptions.innerHTML,/value="03000000-1"/,'search finds a partial code');
  const second={value:'03000000-1',checked:true,closest:selector=>selector==='[data-statistics-dk-option]'?second:null};
  h.nodes.queueStatisticsDkOptions.onchange({target:second});
  assert.equal(h.nodes.queueStatisticsFilterSummary.textContent,'Фільтри','draft selection remains unapplied until Apply');
  h.nodes.queueStatisticsFilterApply.onclick();
  assert.equal(h.nodes.queueStatisticsFilterSummary.textContent,'Фільтри · 1');
  assert.match(h.nodes.queueStatisticsKpis.innerHTML,/>3</);
  assert.match(h.nodes.queueStatisticsKpis.innerHTML,/>2</);
  h.nodes.queueStatisticsFilterToggle.onclick();
  h.nodes.queueStatisticsDkClear.onclick();
  assert.equal(h.nodes.queueStatisticsDkSummary.textContent,'Усі коди');
  assert.ok(h.nodes.queueStatisticsPending.textContent.includes('Зміни фільтрів ще не застосовано'));
  h.nodes.queueStatisticsFilterClear.onclick();
  assert.equal(h.nodes.queueStatisticsFilterSummary.textContent,'Фільтри');
  assert.equal(h.nodes.queueStatisticsFilterPanel.hidden,false,'Clear keeps the filter panel open');
  assert.match(h.nodes.queueStatisticsKpis.innerHTML,/>3</,'clearing filters restores admitted count');
  assert.match(h.nodes.queueStatisticsKpis.innerHTML,/>1</,'clearing filters restores rejected count');
  assert.match(h.nodes.queueStatisticsKpis.innerHTML,/>2</,'clearing filters restores pending count');
});

test('supplier type is sent to the server and filters KPI and officer rows before client-side dimensions',async()=>{
  const typed=[
    {entity_type:'individual_entrepreneur',review_officer:'УО ФОП',protocol_officer:'УО П',dk_code:'02100000-6',category:'ЇЖА',status:'active',total:1,date:'2026-01-01'},
    {entity_type:'individual_entrepreneur',review_officer:'УО ФОП',protocol_officer:'УО П',dk_code:'01000000-0',category:'ЇЖА',status:'pending',total:1,date:'2026-01-02'},
    {entity_type:'legal_entity',review_officer:'УО ЮО',protocol_officer:'УО П',dk_code:'03000000-1',category:'ПОСЛУГИ',status:'unsuccessful',total:4},
    {entity_type:'foreign_legal_entity',review_officer:'УО Н',protocol_officer:'УО Q',dk_code:'02100000-6',category:'ЇЖА',status:'pending',total:3},
    {entity_type:'unknown',review_officer:'УО ?',protocol_officer:'УО Q',dk_code:'03000000-1',category:'ПОСЛУГИ',status:'pending',total:5},
  ];
  const h=harness(typed);
  h.context.window.refreshQueueApplicationStatistics();
  await new Promise(resolve=>setImmediate(resolve));
  h.controls.find(control=>control.dataset.statisticsFilter==='supplier_type').value='individual_entrepreneur';
  h.controls.find(control=>control.dataset.statisticsFilter==='category').value='ЇЖА';
  h.controls.find(control=>control.dataset.statisticsFilter==='review_officer').value='УО ФОП';
  h.controls.find(control=>control.dataset.statisticsFilter==='protocol_officer').value='УО П';
  for(const code of ['02100000-6','01000000-0']){
    h.nodes.queueStatisticsDkOptions.onchange({target:{closest:()=>({value:code,checked:true})}});
  }
  h.nodes.queueStatisticsFilterApply.onclick();
  await new Promise(resolve=>setImmediate(resolve));
  const filtered=new URL(h.calls.at(-1),'https://pqm.test');
  assert.equal(filtered.searchParams.get('entity_type'),'individual_entrepreneur');
  assert.equal(filtered.searchParams.get('category'),'ЇЖА');
  assert.equal(filtered.searchParams.get('review_officer'),'УО ФОП');
  assert.equal(filtered.searchParams.get('protocol_officer'),'УО П');
  assert.deepEqual(filtered.searchParams.getAll('dk_code').sort(),['01000000-0','02100000-6']);
  assert.equal(filtered.searchParams.get('date_from'),'2026-01-01');
  assert.equal(h.nodes.queueStatisticsFilterSummary.textContent,'Фільтри · 5');
  assert.match(h.nodes.queueStatisticsKpis.innerHTML,/>2</,'submitted KPI uses the full filtered cohort');
  assert.match(h.nodes.queueStatisticsKpis.innerHTML,/>1</,'status KPIs use that same filtered cohort');
  assert.doesNotMatch(h.nodes.queueStatisticsRows.innerHTML,/УО ЮО|УО Н|УО \?/);
  const before={kpis:h.nodes.queueStatisticsKpis.innerHTML,table:h.nodes.queueStatisticsRows.innerHTML,filters:h.nodes.queueStatisticsFilterSummary.textContent,calls:h.calls.length};
  for(const button of h.trendButtons)button.onclick();
  assert.equal(h.nodes.queueStatisticsKpis.innerHTML,before.kpis,'scale changes do not alter KPI values');
  assert.equal(h.nodes.queueStatisticsRows.innerHTML,before.table,'scale changes do not alter table contents');
  assert.equal(h.nodes.queueStatisticsFilterSummary.textContent,before.filters,'scale changes do not alter applied filters');
  assert.equal(h.calls.length,before.calls,'scale changes do not issue extra API requests');
  assert.match(h.nodes.queueStatisticsRows.innerHTML,/Уо ФОП/);
  h.nodes.queueStatisticsFilterClear.onclick();
  await new Promise(resolve=>setImmediate(resolve));
  const cleared=new URL(h.calls.at(-1),'https://pqm.test');
  assert.equal(cleared.searchParams.has('entity_type'),false);
  assert.equal(h.nodes.queueStatisticsFilterSummary.textContent,'Фільтри');
  assert.match(h.nodes.queueStatisticsKpis.innerHTML,/>4</,'clearing restores all source categories and types');
});

test('protocol officer cards use the protocol progress API and separate the two click targets',()=>{
  assert.match(appSource,/renderProtocolOfficer=item=>\{[\s\S]*?return `<article[^`]+data-protocol-officer=/);
  assert.match(appSource,/data-protocol-main/);
  assert.match(appSource,/data-protocol-pending/);
  assert.match(appSource,/window\.openQueueProtocolApplications\?\.\(card\.dataset\.protocolOfficer,\s*Boolean\(pending\),card\.dataset\.protocolCardKey\)/);
  assert.match(appSource,/const pending=e\.target\.closest\('\[data-protocol-pending\]'\)/);
  assert.match(source,/group_by:'protocol_officer'/);
  assert.match(source,/Розглянуто: \$\{number\(reviewed\)\} із \$\{number\(total\)\} \(\$\{ratio\}%\)/);
  assert.match(source,/Не розглянуто: \$\{number\(notReviewed\)\}\. Відкрити в реєстрі заявок/);
  assert.match(source,/pendingButton\.disabled=notReviewed===0/);
  assert.match(source,/window\.openQueueProtocolApplications=/);
  assert.match(serverSource,/group_by=params\.get\("group_by", \["review_officer"\]\)\[0\]/);
  assert.match(serverSource,/protocol_card_officer/);
  assert.match(officerSource,/\{PROTOCOL_OFFICER_KEY_SQL\}=PROTOCOL_CARD_LABEL_KEY\(\?\)/,'legacy officer labels still resolve via the shared identity');
  assert.match(officerSource,/name == "protocol_card_officer_key":[\s\S]*?return f"\{PROTOCOL_OFFICER_KEY_SQL\}=\?"/,'the canonical key is used directly');
});

test('protocol card drilldown uses its matching date cohort and optionally only undecided applications',async()=>{
  const h=harness(sample);
  h.context.window.openQueueProtocolApplications('ТЕТЯНА ФЕДЧЕНКО',true,'id:41');
  assert.equal(h.context.registryClassificationScope.protocol_card_officer_key,'id:41');
  assert.equal(h.context.registryClassificationScope.protocol_card_officer,undefined,'no conflicting label filter is set');
  assert.equal(h.context.registryProtocolScopeLabel.label,'ТЕТЯНА ФЕДЧЕНКО');
  assert.equal(h.nodes.dateFromFilter.value,'2026-01-01');
  assert.equal(h.nodes.dateToFilter.value,'2026-01-31');
  assert.equal(h.nodes.protocolDecisionFilter.value,'__empty__');
  h.context.window.openQueueProtocolApplications('ОЛЕНА ЄРЬОМІНА',false,'id:57');
  assert.equal(h.context.registryClassificationScope.protocol_card_officer_key,'id:57');
  assert.equal(h.nodes.protocolDecisionFilter.value,'');
});

test('approved Work UO layout order, filters, dark palette and long-table behavior are present',()=>{
  const left=indexSource.slice(indexSource.indexOf('id="queueProtocolCategoryCards"'),indexSource.indexOf('<section class="queue-publication-control">'));
  const right=indexSource.slice(indexSource.indexOf('id="queueCategoryCards"'),indexSource.indexOf('</article>',indexSource.indexOf('id="queueCategoryCards"')));
  assert.ok(left.indexOf('queueProtocolCategoryCards')<left.indexOf('queueProtocolOfficerCards'));
  assert.ok(right.indexOf('queueCategoryCards')<right.indexOf('queueQualificationCards'));
  const stats=indexSource.slice(indexSource.indexOf('queue-statistics-card'),indexSource.indexOf('class="work-queue-toolbar"'));
  assert.match(stats,/id="queueStatisticsFilterToggle"[^>]+aria-controls="queueStatisticsFilterPanel"/);
  assert.match(stats,/id="queueStatisticsSearch"[^>]+type="submit"/);
  assert.match(stats,/id="queueStatisticsReset"[^>]+title="Скинути все"/);
  assert.match(stats,/id="queueStatisticsDkSearch" type="search"[^>]*aria-label="Пошук коду ДК"/);
  assert.doesNotMatch(stats,/<label[^>]*for="queueStatisticsDkSearch">/,'the DK search no longer has a narrow visible label cell');
  for(const field of ['supplier_type','category','review_officer','protocol_officer'])assert.match(stats,new RegExp(`data-statistics-filter="${field}"`));
  const typeField=stats.match(/<select data-statistics-filter="supplier_type">([\s\S]*?)<\/select>/)?.[1]||'';
  for(const [value,label] of [['','Усі'],['individual_entrepreneur','ФОП'],['legal_entity','ЮО та інші'],['foreign_legal_entity','Нерезидент'],['unknown','Потребує перевірки']])
    assert.ok(typeField.includes(`<option value="${value}">${label}</option>`),`type option ${label} uses the registry value`);
  assert.match(serverSource,/entity_type=params\.get\("entity_type", \[""\]\)\[0\]/);
  assert.doesNotMatch(serverSource,/entity_type=\(params\.get\("entity_type", \[""\]\)\[0\][\s\S]+if summary == "application-statistics" else ""\)/);
  assert.match(stats,/id="queueStatisticsFilterApply"[^>]*aria-label="Застосувати вибрані фільтри"/);
  assert.match(stats,/id="queueStatisticsFilterClear"[^>]*aria-label="Очистити всі фільтри"/);
  assert.match(stats,/id="queueStatisticsFilterApply"[^>]*>[\s\S]*?<svg/);
  assert.match(stats,/id="queueStatisticsFilterClear"[^>]*>[\s\S]*?<svg/);
  assert.ok(stats.indexOf('queueStatisticsFromField')<stats.indexOf('queueStatisticsFilterToggle'));
  assert.ok(stats.indexOf('queueStatisticsToField')<stats.indexOf('queueStatisticsSearch'));
  assert.ok(stats.indexOf('queueStatisticsSearch')<stats.indexOf('queueStatisticsReset'));
  assert.ok(stats.indexOf('queueStatisticsReset')<stats.indexOf('queueStatisticsGroupField'));
  assert.match(stats,/<section class="queue-statistics-officers"[^>]+>[\s\S]*?<h3[^>]+>[\s\S]*?<div id="queueStatisticsGroupField"/);
  assert.ok(stats.indexOf('queueStatisticsFilterToggle')<stats.indexOf('queueStatisticsGroupField'));
  assert.ok(stats.indexOf('queueStatisticsFilterClear')<stats.indexOf('queueStatisticsFilterApply'));
  assert.ok(stats.indexOf('queueStatisticsFilterApply')<stats.indexOf('queueStatisticsFilterClose'));
  assert.match(stats,/id="queueStatisticsFilterClose"/);
  assert.match(stats,/id="queueStatisticsTrendSvg"/);
  assert.match(stats,/data-trend-granularity="day"/);
  assert.match(stats,/data-trend-granularity="week"/);
  assert.match(stats,/data-trend-granularity="month"/);
  for(const field of ['supplier_type','category','dk_code','review_officer','protocol_officer'])assert.match(stats,new RegExp(`data-statistics-filter-section="${field}"`));
  assert.doesNotMatch(stats,/data-statistics-filter="status"/);
  assert.match(stylesSource,/queue-statistics-heading\{display:flex/);
  assert.match(stylesSource,/queue-statistics-controls\{display:flex/);
  assert.match(stylesSource,/queue-statistics-table\{[^}]*max-block-size:[^}]*--queue-table-page-top/);
  assert.match(stylesSource,/queue-statistics-kpis\{display:grid;grid-template-columns:repeat\(4,minmax\(0,1fr\)\)/,'four decision KPIs stay in a row');
  assert.match(stylesSource,/queue-statistics-filter-panel\{position:fixed/);
  assert.match(stylesSource,/queue-statistics-dk-heading\{display:grid;grid-template-columns:minmax\(0,1fr\)/);
  assert.match(stylesSource,/queue-statistics-filter-fields\{display:grid;align-content:start;gap:8px;min-height:0;overflow:auto/);
  assert.match(themeSource,/--uo-kpi-rejected-bg:#482932/);
  assert.match(themeSource,/--uo-kpi-pending-bg:#443b26/);
  assert.match(stylesSource,/\.queue-statistics-number-only\s*\{[^}]+color:var\(--blue\)/,'numbers use the themed drilldown color');
  assert.match(stylesSource,/queue-statistics-table tbody tr:hover th\[scope="row"\],[^}]*queue-statistics-table tbody tr:hover td\{background:var\(--statistics-row-hover\)/,'hovering a statistics row highlights the whole row');
  assert.match(stylesSource,/\.queue-statistics-number-only\s*\{[^}]*border:1px solid transparent[^}]*background:var\(--surface\)/,'numbers keep their themed surface without idle borders');
  assert.match(stylesSource,/\.queue-statistics-number-only:hover:not\([^}]*\{\s*background:var\(--statistics-number-hover\);border-color:var\(--statistics-number-hover-border\)/,'hovering a number adds its own background and border');
  assert.match(stylesSource,/:is\([^)]*\.queue-statistics-number-only[^)]*\):focus-visible\s*\{\s*outline:2px solid var\(--focus-ring\)/,'keyboard focus has a visible outline');
  assert.match(stylesSource,/\.queue-statistics-number-only:active:not\([^}]*\{\s*background:var\(--statistics-number-selected\)/,'number press retains visible feedback');
  assert.match(stylesSource,/\.queue-statistics-name\[aria-pressed="true"\]\s*\{[^}]*background:var\(--blue2\)[^}]*border-color:var\(--blue\)/,'active analytics names retain their own selection style');
});

test('shared officer formatter uses first-name then uppercase-surname and preserves special values',()=>{
  assert.equal(formatOfficerName('ДМИТРО САВВА'),'Дмитро САВВА');
  assert.equal(formatOfficerName('ОЛЕНА ЄРЬОМІНА'),'Олена ЄРЬОМІНА');
  assert.equal(formatOfficerName('СВІТЛАНА НАМЯСЕНКО'),'Світлана НАМЯСЕНКО');
  assert.equal(formatOfficerName('ТЕТЯНА ФЕДЧЕНКО'),'Тетяна ФЕДЧЕНКО');
  assert.equal(formatOfficerName('НЕ ПРИЗНАЧЕНО'),'Не визначено');
  assert.equal(formatOfficerName('Не визначено'),'Не визначено');
  assert.equal(formatQueueOfficer(''),'Не визначено');
  assert.equal(formatOfficerName('MANAGER'),'MANAGER');
  assert.equal(formatQueueOfficer('ДМИТРО САВВА'),'<span>Дмитро</span><span>САВВА</span>');
});

test('history review-officer search preserves multiple selections and summarizes them',()=>{
  assert.match(indexSource,/<input id="historyReviewOfficerSearch"[^>]*placeholder="УО \(розгляд\)"[^>]*aria-label="Пошук УО розгляду за частиною ПІБ"/,'the visible label is compact while the accessible name explains the search');
  const search={value:'',setAttribute(){}},options={innerHTML:'',hidden:true},summary={textContent:'',hidden:true};
  const nodes={
    '#historyReviewOfficerSearch':search,
    '#historyReviewOfficerOptions':options,
    '#historyReviewOfficerSummary':summary,
  };
  const context=vm.createContext({
    $:selector=>nodes[selector],esc:value=>String(value),formatOfficerName,displayDateOnly:value=>value,
    historyReviewOfficerNames:['ДМИТРО САВВА','ОЛЕНА ЄРЬОМІНА','ТЕТЯНА ФЕДЧЕНКО'],
    historyReviewOfficerSelection:new Set(['ДМИТРО САВВА','ТЕТЯНА ФЕДЧЕНКО']),
    historyReviewOfficerMenuOpen:true,
  });
  const render=historySource.match(/function renderHistoryReviewOfficers\(\)\{[\s\S]*?\n\}/)?.[0];
  assert.ok(render,'the test exercises the actual officer-option renderer');
  vm.runInContext(`${render};renderHistoryReviewOfficers()`,context);
  assert.equal(summary.textContent,'Вибрано: 2');
  assert.equal(summary.hidden,false,'selected officers are summarized without cluttering the empty search field');
  assert.equal(options.hidden,false,'the searchable options are open while focused');
  assert.match(options.innerHTML,/value="ДМИТРО САВВА" checked/);
  assert.match(options.innerHTML,/value="ТЕТЯНА ФЕДЧЕНКО" checked/);
  assert.doesNotMatch(options.innerHTML,/value="ОЛЕНА ЄРЬОМІНА" checked/);
  search.value='Тетяна';
  vm.runInContext('renderHistoryReviewOfficers()',context);
  assert.equal(summary.textContent,'Вибрано: 2','searching does not change the current selection');
  assert.match(options.innerHTML,/value="ТЕТЯНА ФЕДЧЕНКО" checked/);
  assert.doesNotMatch(options.innerHTML,/ДМИТРО САВВА/,'nonmatching selected officers stay selected while filtered out of view');
  search.value='';
  vm.runInContext('renderHistoryReviewOfficers()',context);
  assert.match(options.innerHTML,/value="ДМИТРО САВВА" checked/,'clearing search restores the retained selection');
});

test('current scope transfers its explicit period lower bound without an upper day',()=>{
  const source=fs.readFileSync('app.js','utf8');
  const scope=source.slice(source.indexOf('window.queueQualificationScope='),source.indexOf('function openQualificationCard('));
  const context={window:{},renderedWorkQueue:{protocolFrom:'2026-12-01',protocolTo:'2026-12-08',currentFrom:'2026-12-09',asOf:'2026-12-12T12:00:00+02:00',officer:'A',category:'B'}};
  vm.runInNewContext(scope,context);const current=context.window.queueQualificationScope(false);
  assert.equal(current.date_from,'2026-12-09');assert.equal(current.date_to,'');assert.equal(current.queue_as_of,'2026-12-12T12:00:00+02:00');
  context.renderedWorkQueue.currentFrom='';assert.equal(context.window.queueQualificationScope(false),null);
});
