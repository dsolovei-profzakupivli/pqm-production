const test=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const vm=require('node:vm');
const {extractFunction}=require('./function_test_source.cjs');

const html=fs.readFileSync('index.html','utf8');
const app=fs.readFileSync('app.js','utf8');
const css=fs.readFileSync('ui_final.css','utf8');
const accordions=fs.readFileSync('filter_panels_ui.js','utf8');

test('EDR drawer contains every current filter, per-filter reset, and top actions without a chips row',()=>{
  const keys=['dk_code','entity_type','prozorro_status','edr_status','edr_names','edr_full_name','edr_short_name','freshness','verification_from','verification_to','application_from','application_to'];
  const panel=html.match(/<aside id="edrMonitoringFilterPanel"[\s\S]*?<\/aside>/)?.[0];
  assert.ok(panel,'EDR filters use a dedicated drawer');
  assert.match(html,/<summary id="edrMonitoringFilterSummary"[^>]*>Фільтри<\/summary>/);
  assert.ok(panel.indexOf('id="edrMonitoringReset"')<panel.indexOf('id="edrMonitoringApply"')&&panel.indexOf('id="edrMonitoringApply"')<panel.indexOf('id="edrMonitoringClose"'),'clear, apply and close stay together in the drawer header');
  for(const key of keys){
    const section=panel.match(new RegExp(`<section[^>]*data-edr-filter-section="${key}"[\\s\\S]*?<\\/section>`))?.[0];
    assert.ok(section,`filter section ${key} remains available`);
    assert.match(section,/data-edr-filter-current/);
    assert.match(section,new RegExp(`data-edr-filter-clear="${key}"`));
  }
  assert.match(panel,/id="edrMonitoringDk"[^>]*placeholder="Код або частина коду"/);
  assert.match(accordions,/prepareEdrFilters\(\)/,'EDR sections use the common collapsed accordion');
  assert.match(accordions,/buildToggle\(title,'data-edr-filter-count'\)/,'each EDR section has a numeric active-value badge');
  assert.match(accordions,/data-edr-filter-apply/,'EDR multi-select sections have an independent apply check');
  assert.match(accordions,/className='filter-row-actions'/,'EDR reserves fixed positions for per-filter actions');
  assert.match(accordions,/if\(event\.target\.closest\('\.filter-row-actions'\)\)return/,'EDR check and x buttons cannot toggle their accordion row');
  assert.match(css,/\.edr-monitoring-filter-heading \.filter-accordion-toggle/,'EDR filter labels use the same row toggle layout');
  assert.match(css,/\.filter-panel-header-actions button\{[^}]*width:36px;height:36px/,'top drawer actions share identical icon button dimensions');
  assert.match(html,/<div id="edrMonitoringChips"[^>]*hidden><\/div>/,'legacy element remains hidden for compatibility');
  assert.match(css,/#edrMonitoringChips\.edr-monitoring-chips\{display:none!important\}/,'no separate active-filter chip row is displayed');
  assert.match(css,/html:has\(#edrMonitoringAdvanced\[open\]\)\{overflow:hidden\}/,'opening the panel locks page scrolling underneath it');
  assert.match(css,/\.edr-monitoring-filter-fields\{[^}]*overflow:auto[^}]*scrollbar-gutter:stable[^}]*scrollbar-width:thin[^}]*scrollbar-color:/,'filter content scrolls internally with a visible, theme-aware scrollbar');
  assert.match(css,/\.edr-monitoring-filter-fields::-webkit-scrollbar-thumb\{[^}]*background:#5d9bd8/,'light theme has a colored scrollbar thumb');
  assert.match(css,/html\[data-theme="dark"\] #edrMonitoringFilterPanel \.edr-monitoring-filter-fields::-webkit-scrollbar-thumb\{[^}]*background:#6488B5/,'dark theme has a contrasting scrollbar thumb');
  assert.match(app,/\[data-edr-filter-clear\].*onclick=\(\)=>clearEdrMonitoringFilter\(button\.dataset\.edrFilterClear\)/);
});

test('EDR active filter state counts each selected dimension once and keeps multi-select dimensions distinct',()=>{
  const definition=extractFunction(app,'edrMonitoringFilterIsActive');
  assert.ok(definition,'drawer state uses a shared active-filter predicate');
  const context=vm.createContext({edrMonitoringStatusSelections:{prozorro_status:new Set(['Активний','Неактивний']),edr_status:new Set()}});
  vm.runInContext(`${definition};globalThis.active=edrMonitoringFilterIsActive`,context);
  assert.equal(context.active('prozorro_status',{}),true,'multiple selected statuses still count as one active filter');
  assert.equal(context.active('edr_status',{}),false,'empty status selection is neutral');
  assert.equal(context.active('dk_code',{dk_code:'45'}),true);
  assert.equal(context.active('dk_code',{dk_code:''}),false);
});

test('EDR multi-select draft does not affect request until its own apply check is used',()=>{
  const {context,controls,calls,applySection}=drawer();
  context.edrMonitoringStatusDrafts.prozorro_status.add('Активний');
  context.edrMonitoringStatusDrafts.edr_status.add('registered');
  assert.equal(context.edrMonitoringParams().prozorro_status,'','draft does not leak into the API request');
  assert.equal(calls.queries.length,0);
  applySection('prozorro_status');
  assert.equal(calls.queries.length,1);
  assert.equal(calls.queries[0].get('prozorro_status'),'Активний','the per-filter check applies only that dimension');
  assert.equal(calls.queries[0].get('edr_status'),'','the other status dimension remains unapplied');
  assert.equal(context.edrMonitoringStatusDrafts.edr_status.has('registered'),true);
  assert.deepEqual(calls.collapse,['prozorro_status']);
  controls.edrMonitoringApply.onclick();
  assert.equal(calls.queries.length,2);
  assert.equal(calls.queries[1].get('prozorro_status'),'Активний');
  assert.equal(calls.queries[1].get('edr_status'),'registered');
  controls.edrMonitoringApply.onclick();
  assert.equal(calls.queries.length,2,'applying unchanged drafts does not issue another GET');
});

function drawer(){
  const start=app.indexOf('function scheduleEdrMonitoringSearch()');
  const end=app.indexOf("$('#edrMonitoringSelectPage')",start);
  assert.ok(start>=0&&end>start,'the EDR filter handlers are present');
  const ids=['edrMonitoringSearch','edrMonitoringDk','edrMonitoringType','edrMonitoringNames',
    'edrMonitoringFullName','edrMonitoringShortName','edrMonitoringFreshness',
    'edrMonitoringVerifiedFrom','edrMonitoringVerifiedTo','edrMonitoringApplicationFrom','edrMonitoringApplicationTo',
    'edrMonitoringDkFilter .multi-search','edrMonitoringProzorro','edrMonitoringEdr','edrMonitoringKpis',
    'edrMonitoringApply','edrMonitoringReset','edrMonitoringClose','edrMonitoringAdvanced',
    'edrMonitoringFilterPanel','edrMonitoringFilterSummary'];
  const controls=Object.fromEntries(ids.map(id=>[id,{
    id,value:'',dataset:{},open:true,listeners:{},
    addEventListener(event,listener){this.listeners[event]=listener;}
  }]));
  const calls={save:0,update:0,load:0,collapse:[],dkRender:0,queries:[]};
  const statusSets=()=>({prozorro_status:new Set(),edr_status:new Set(),dk_code:new Set()});
  const context=vm.createContext({
    edrMonitoringPage:1,edrMonitoringPages:1,edrMonitoringTimer:null,edrMonitoringTimerPending:false,
    edrMonitoringSort:'freshness',edrMonitoringDirection:'asc',edrMonitoringSelected:new Set(),
    edrMonitoringStatusSelections:statusSets(),edrMonitoringStatusDrafts:statusSets(),
    window:{PqmFilterAccordion:{collapseControl(control){calls.collapse.push(control.id)}}},
    document:{addEventListener(){},querySelector(selector){
      const name=selector.match(/data-edr-filter-section="([^"]+)"/)?.[1];
      return {querySelector(item){
        return item==='.filter-accordion-toggle'?{setAttribute(){calls.collapse.push(name);}}:{hidden:false};
      }};
    }},
    $(selector){return controls[selector.slice(1)]},
    saveEdrMonitoringFilters(){calls.save++},updateEdrMonitoringFilters(){calls.update++},
    loadEdrMonitoring(){calls.load++;calls.queries.push(new URLSearchParams(context.edrMonitoringParams()));},
    bindEdrMonitoringStatusMulti(){},renderEdrMonitoringDkOptions(){calls.dkRender++},
    clearTimeout(){},setTimeout(callback,delay){assert.equal(delay,250);return 1;}
  });
  const declarations=['appliedFilterValue','setAppliedFilterValue','hasTypeFilterDraft','applyTypeFilterDraft',
    'applyEdrMonitoringFilter','clearEdrMonitoringFilter'];
  const paramsStart=app.indexOf('function edrMonitoringParams()');
  const paramsEnd=app.indexOf('const edrMonitoringStorageKey=',paramsStart);
  assert.ok(paramsStart>=0&&paramsEnd>paramsStart,'the effective EDR query builder is present');
  vm.runInContext([...declarations.map(name=>extractFunction(app,name)),
    app.slice(paramsStart,paramsEnd),app.slice(start,end)].join('\n'),context);
  function applySection(key){
    const target={closest:selector=>selector==='[data-edr-filter-apply]'?{dataset:{edrFilterApply:key}}:null};
    controls.edrMonitoringFilterPanel.listeners.click({target,preventDefault(){},stopPropagation(){}});
  }
  return {context,controls,calls,applySection};
}

test('EDR mono filters apply on completion, collapse only their own section, and remain independently clearable',()=>{
  const {context,controls,calls,applySection}=drawer();
  const type=controls.edrMonitoringType;
  type.value='individual_entrepreneur';
  type.onchange.call(type);
  assert.equal(calls.load,0,'supplier type is a draft until Apply');
  assert.equal(context.edrMonitoringParams().entity_type,'');
  assert.deepEqual(calls.collapse,[]);
  assert.ok(calls.update>0,'type draft refreshes its presentation');
  controls.edrMonitoringClose.onclick();
  assert.equal(controls.edrMonitoringAdvanced.open,false);
  assert.equal(calls.load,0,'closing the drawer does not apply the draft');
  assert.equal(type.value,'individual_entrepreneur','closing preserves the draft');
  controls.edrMonitoringAdvanced.open=true;
  context.edrMonitoringStatusDrafts.prozorro_status.add('Активний');
  applySection('entity_type');
  assert.equal(calls.load,1);
  assert.equal(calls.queries[0].get('entity_type'),'individual_entrepreneur');
  assert.equal(calls.queries[0].get('prozorro_status'),'','applying type must not submit a status draft');
  assert.deepEqual(calls.collapse,['edrMonitoringType'],'only the changed section collapses');
  applySection('entity_type');
  assert.equal(calls.load,1,'applying unchanged type does not issue another GET');
  type.value='legal_entity';
  type.onchange.call(type);
  assert.equal(calls.load,1,'a replacement type remains a draft');
  controls.edrMonitoringApply.onclick();
  assert.equal(calls.load,2);
  assert.equal(calls.queries[1].get('entity_type'),'legal_entity');
  assert.equal(calls.queries[1].get('prozorro_status'),'Активний');
  assert.equal(controls.edrMonitoringAdvanced.open,false);
  for(const [id,value] of [['edrMonitoringNames','missing_any'],['edrMonitoringFullName','missing'],['edrMonitoringShortName','filled'],['edrMonitoringFreshness','gt30']]){
    const before=calls.load;controls[id].value=value;controls[id].onchange.call(controls[id]);
    assert.equal(calls.load,before+1,`${id} applies immediately`);
    assert.equal(calls.collapse.at(-1),id,`${id} collapses its own section after selection`);
  }

  const beforeVerifiedDates=calls.collapse.length;
  controls.edrMonitoringVerifiedFrom.value='2026-01-01';controls.edrMonitoringVerifiedFrom.onchange.call(controls.edrMonitoringVerifiedFrom);
  assert.equal(calls.collapse.length,beforeVerifiedDates,'the first date boundary does not collapse the accordion');
  controls.edrMonitoringVerifiedTo.value='2026-01-31';controls.edrMonitoringVerifiedTo.onchange.call(controls.edrMonitoringVerifiedTo);
  assert.equal(calls.collapse.at(-1),'edrMonitoringVerifiedTo','the date section collapses only when both boundaries are present');

  const beforeApplicationDates=calls.collapse.length;
  controls.edrMonitoringApplicationFrom.value='2026-02-01';controls.edrMonitoringApplicationFrom.onchange.call(controls.edrMonitoringApplicationFrom);
  assert.equal(calls.collapse.length,beforeApplicationDates,'the first application-date boundary leaves its section available');
  controls.edrMonitoringApplicationTo.value='2026-02-28';controls.edrMonitoringApplicationTo.onchange.call(controls.edrMonitoringApplicationTo);
  assert.equal(calls.collapse.at(-1),'edrMonitoringApplicationTo','the application-date range collapses after its second boundary');

  const beforeDk=calls.load,beforeDkCollapse=calls.collapse.length;
  const dkSearch=controls['edrMonitoringDkFilter .multi-search'];dkSearch.value='0322';dkSearch.oninput();
  assert.equal(calls.dkRender,1,'DK typing filters the options locally');
  assert.equal(calls.load,beforeDk,'typing does not submit an unselected DK substring');
  assert.equal(calls.collapse.length,beforeDkCollapse,'DK lookup never collapses the panel');
  assert.equal(controls.edrMonitoringDk.value,'','lookup does not alter applied codes');

  const collapseCount=calls.collapse.length;
  const beforeClear=calls.load;
  context.clearEdrMonitoringFilter('entity_type');
  assert.equal(calls.load,beforeClear+1);
  assert.equal(type.value,'');
  assert.equal(calls.queries.at(-1).get('entity_type'),'');
  assert.equal(calls.queries.at(-1).get('prozorro_status'),'Активний','resetting type preserves the independent status');
  assert.equal(calls.collapse.length,collapseCount,'x clears the field without opening or toggling an accordion');
  assert.ok(calls.save>0&&calls.update>0,'selection and clear refresh the active filter presentation/count');
  controls.edrMonitoringReset.onclick();
  assert.equal(calls.load,beforeClear+2);
  for(const key of ['entity_type','prozorro_status','edr_status','dk_code','edr_full_name','edr_short_name',
    'freshness','verification_from','verification_to','application_from','application_to']){
    assert.equal(calls.queries.at(-1).get(key),'',key+' is empty after reset all');
  }
});
