/* Run actual navigation functions against an isolated in-memory registry adapter. */
const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
function navigationNodes(){
  const nodes=new Map();
  const node=id=>{
    if(!nodes.has(id)){
      const attributes=new Map(),styles=new Map();
      nodes.set(id,Object.assign(new EventTarget(),{
        value:'',checked:false,innerHTML:'',dataset:{},classList:{toggle(){}},
        setAttribute:(key,value)=>attributes.set(key,String(value)),
        getAttribute:key=>attributes.get(key)??null,
        querySelector:selector=>node(id+' '+selector),
        querySelectorAll:()=>[],
        getClientRects:()=>[],
        style:{setProperty:(key,value)=>styles.set(key,value),getPropertyValue:key=>styles.get(key)||''},
      }));
    }
    return nodes.get(id);
  };
  return node;
}

function installQueueNavigation(context, appliedCards){
  const source=fs.readFileSync('app.js','utf8');
  const statistics=fs.readFileSync('queue_statistics_ui.js','utf8');
  Object.assign(context,{
    renderedWorkQueue:appliedCards,
    workQueueUnavailable:false,
    filterDrafts:Object.fromEntries(Object.keys(context.filterSelections).map(key=>[key,new Set()])),
    window:Object.assign(new EventTarget(),{scrollY:0}),
    document:new EventTarget(),
    formatOfficerName:name=>name,
  });
  const filterStart=source.indexOf('function appliedFilterValue(');
  const filterEnd=source.indexOf('const esc=',filterStart);
  const requestStart=source.indexOf('function createWorkQueueRequest(){');
  const requestEnd=source.indexOf('let appliedQualificationCards=',requestStart);
  const navigationStart=source.indexOf('function resetRegistryClassificationScope(){');
  const navigationEnd=source.indexOf("$('#queueProtocolApply').onclick=",navigationStart);
  assert.ok(filterStart>=0&&filterEnd>filterStart,'Registry applied-filter functions exist');
  assert.ok(requestStart>=0&&requestEnd>requestStart,'Work Queue request helpers exist');
  assert.ok(navigationStart>=0&&navigationEnd>navigationStart,'Complete registry navigation block exists');
  vm.runInContext(source.slice(filterStart,filterEnd),context,{filename:'app.js (applied filters)'});
  vm.runInContext(source.slice(requestStart,requestEnd),context,{filename:'app.js (Work Queue requests)'});
  vm.runInContext(source.slice(navigationStart,navigationEnd),context,{filename:'app.js (Work Queue navigation)'});
  vm.runInContext(statistics,context,{filename:'queue_statistics_ui.js'});
}

function clickQueueCard(node,id,dataset,{pending=false,disabled=false,ariaDisabled=disabled}={}){
  const matches=selector=>/^\[data-([a-z-]+)\]$/.exec(selector)?.[1]
    .replace(/-([a-z])/g,(_,letter)=>letter.toUpperCase());
  const card={dataset,hasAttribute:()=>false,getAttribute:()=>null};
  card.closest=selector=>Object.hasOwn(dataset,matches(selector))?card:null;
  const button={disabled,getAttribute:key=>key==='aria-disabled'&&ariaDisabled?'true':null,
    closest:selector=>selector==='[data-protocol-pending]'?button:card.closest(selector)};
  node('#'+id).onclick({target:pending?button:card});
}

module.exports={installQueueNavigation,navigationNodes,clickQueueCard};

async function runRegression(){
  const src=fs.readFileSync('app.js','utf8'),selection=require('../application_selection.js');
  const node=navigationNodes();
  const selected=new Set(),snapshots=selection.create(selected),summaries={};
  const c={URL,URLSearchParams,Set,selected,applicationSelection:snapshots,activeRow:'old',officerFilter:'old',categoryFilter:'old',deepLinkSubmissionId:'old',page:8,statsSignature:'old',loadRowsGeneration:0,
    filterSelections:Object.fromEntries(['status','marketplace','registry','supplier','framework','dk'].map(key=>[key,new Set()])),
    $:node,$$:()=>[],clearApplicationDeepLinkFilter:()=>{c.deepLinkSubmissionId=''},invalidateRegistryStats:()=>{c.invalidated=(c.invalidated||0)+1},
    syncPrimaryFilters:()=>{},saveFilterState:()=>{c.saved=true},updateApplicationFilterStyles:()=>{},marketplaceFilterLabels:{},
    updateMultiSummary:(id,label,set)=>{summaries[id]=[...set]},showModule:name=>{c.activeModule=name},addCalendarDays:()=> '2026-10-09',
    profilesMetadataReady:true,applicationRowsCurrent:()=>true,
    initializeApplicationsRegistry:()=>{c.loaded=(c.loaded||0)+1;return true}};
  vm.createContext(c);
  installQueueNavigation(c,{protocolFrom:'2026-10-01',protocolTo:'2026-10-08',currentFrom:'2026-10-09'});
  const table=node('.queue-statistics-table');
  table.getClientRects=()=>[{}];
  table.getBoundingClientRect=()=>({top:24});
  c.window.scrollY=6;
  c.window.dispatchEvent(new Event('resize'));
  assert.equal(table.style.getPropertyValue('--queue-table-page-top'),'30px');
  c.document.dispatchEvent(new Event('pqm:applications-synchronized'));
  assert.equal(node('#queueStatisticsWorkspace').getAttribute('aria-busy'),'false');

  const scope=()=>c.registryClassificationScope;
  const openOfficer=(key,label)=>c.window.openQueueQualificationApplications({
    ...c.window.queueQualificationScope(false),protocol_card_officer_key:key,
  },'pending',label);
  const fields=['searchInput','protocolNumberFilter','protocolDecisionFilter','complianceStatusFilter','dateFromFilter','dateToFilter'];
  const profile={columns:[{width:321}],kpis:['officers','decision_yes']},unchanged=JSON.stringify(profile);
  function stale(){c.registryClassificationScope={actual_status:'1',protocol_card_officer_key:'stale'};c.setAppliedFilterValue('applicationEntityTypeFilter','legal_entity');node('#applicationEntityTypeFilter').value='unknown';for(const field of fields)node('#'+field).value='old';for(const set of Object.values(c.filterSelections))set.add('old');for(const set of Object.values(c.filterDrafts))set.add('draft');snapshots.toggle({id:'previous',protocolNumber:'old'},true);c.officerFilter='old';c.categoryFilter='old';c.deepLinkSubmissionId='old';node('#queueProtocolFrom').value='2026-10-01';node('#queueProtocolTo').value='2026-10-08'}
  function click(id,data){clickQueueCard(node,id,data)}
  function clean(){assert.equal(node('#applicationEntityTypeFilter').value,'');assert.equal(c.appliedFilterValue('applicationEntityTypeFilter'),'');for(const key of ['review_officer','protocol_officer','actual_status','queue_officer','queue_category'])assert.equal(scope()[key],'');for(const set of Object.values(c.filterDrafts))assert.equal(set.size,0);for(const field of fields.slice(0,4))assert.equal(node('#'+field).value,'');for(const key of ['marketplace','registry','supplier','framework','dk'])assert.equal(c.filterSelections[key].size,0);assert.equal(selected.size,0);assert.equal(snapshots.entries().length,0);assert.equal(c.deepLinkSubmissionId,'');assert.equal(c.page,1);assert.equal(c.activeModule,'applications');assert.equal(JSON.stringify(profile),unchanged)}
  stale();const oldRevision=snapshots.revision;click('queueQualificationCards',{qualificationOfficer:'Officer A'});clean();assert.equal(scope().protocol_card_officer,'Officer A');assert.equal(scope().queue_card_category,'');assert.equal(scope().queue_current,'1');assert.equal(c.officerFilter,'');assert.equal(node('#dateFromFilter').value,'2026-10-09');assert.equal(node('#dateToFilter').value,'');assert.deepEqual([...c.filterSelections.status],['Очікує рішення']);assert(snapshots.revision>oldRevision);
  stale();click('queueCategoryCards',{qualificationCategory:'Їжа'});clean();assert.equal(scope().queue_card_category,'Їжа');assert.equal(scope().protocol_card_officer,'');assert.equal(scope().queue_current,'1');
  stale();click('queueProtocolOfficerCards',{protocolOfficer:'Officer B',protocolCardKey:'id:7'});clean();assert.equal(scope().protocol_card_officer_key,'id:7');assert.equal(c.officerFilter,'');assert.equal(c.filterSelections.status.size,0);assert.equal(node('#dateFromFilter').value,'2026-10-01');assert.equal(node('#dateToFilter').value,'2026-10-08');
  stale();click('queueProtocolCategoryCards',{protocolCategory:'Газ/ЕЕ'});clean();assert.equal(scope().queue_card_category,'Газ/ЕЕ');assert.equal(scope().protocol_card_officer_key,'');assert.equal(scope().queue_current,'');
  stale();click('queuePublicationControl',{publicationState:'active'});clean();assert.deepEqual([...c.filterSelections.status],['Допущено']);assert.equal(scope().queue_card_category,'');assert.equal(scope().protocol_card_officer_key,'');
  // Consecutive navigation replaces the first KPI's conditions, not combines them.
  click('queueQualificationCards',{qualificationOfficer:'Не призначено',protocolCardKey:'unassigned'});clean();assert.equal(scope().protocol_card_officer_key,'unassigned');assert.deepEqual([...c.filterSelections.status],['Очікує рішення']);
  // Exact fixture IDs/count from the resulting scope (including the compound date/status conditions).
  const records=[{id:'yes',officer:'unassigned',status:'Очікує рішення',date:'2026-10-09'},{id:'old',officer:'unassigned',status:'Очікує рішення',date:'2026-10-08'},{id:'other',officer:'Officer A',status:'Очікує рішення',date:'2026-10-10'},{id:'rejected',officer:'unassigned',status:'Відхилено',date:'2026-10-10'}];
  assert.deepEqual(records.filter(r=>r.officer===scope().protocol_card_officer_key&&c.filterSelections.status.has(r.status)&&r.date>=node('#dateFromFilter').value).map(r=>r.id),['yes']);
  assert.deepEqual(summaries.frameworkFilter,[]);assert.equal(c.loaded,6);assert.equal(c.invalidated,6);
  // Even an empty selection invalidates a pending select-all of the same filter scope.
  snapshots.sync({status:'Очікує рішення'});const pendingScope=snapshots.scope,pendingRevision=snapshots.revision;
  await openOfficer('unassigned','Не призначено');
  assert.equal(snapshots.all([{id:'late-response'}],pendingScope,pendingRevision),false);assert.equal(selected.size,0);
  // A nested pending button is distinct from the normal protocol card.
  stale();clickQueueCard(node,'queueProtocolOfficerCards',{protocolOfficer:'Officer B',protocolCardKey:'id:7'},{pending:true});
  assert.equal(node('#protocolDecisionFilter').value,'__empty__');
  assert.equal(scope().protocol_card_officer_key,'id:7');assert.equal(scope().reviewed_only,'');
  assert.equal(node('#dateFromFilter').value,'2026-10-01');assert.equal(node('#dateToFilter').value,'2026-10-08');
  assert.equal(selected.size,0);assert.equal(snapshots.entries().length,0);assert.equal(c.filterSelections.status.size,0);
  assert.equal(JSON.stringify(profile),unchanged);
  stale();const disabledBefore={scope:JSON.stringify(scope()),decision:node('#protocolDecisionFilter').value,
    selection:snapshots.revision,loaded:c.loaded,invalidated:c.invalidated};
  for(const flags of [{disabled:true,ariaDisabled:false},{disabled:false,ariaDisabled:true},{disabled:true,ariaDisabled:true}]){
    clickQueueCard(node,'queueProtocolOfficerCards',{protocolOfficer:'Officer B',protocolCardKey:'id:7'},{pending:true,...flags});
    assert.equal(JSON.stringify(scope()),disabledBefore.scope);assert.equal(node('#protocolDecisionFilter').value,disabledBefore.decision);
    assert.equal(snapshots.revision,disabledBefore.selection);assert.equal(c.loaded,disabledBefore.loaded);assert.equal(c.invalidated,disabledBefore.invalidated);
  }
  // The local decision handler remains additive and does not invoke the external reset.
  const local=src.slice(src.indexOf('const decisionKpiValues='),src.indexOf("$('#clearFiltersBtn').onclick="));
  assert(local.includes('protocolDecisionFilter'));assert(!local.includes('resetApplicationsForExternalKpi'));
  assert.equal(((src+fs.readFileSync('queue_statistics_ui.js','utf8')).match(/resetApplicationsForExternalKpi\(\)/g)||[]).length,2);
   // A second navigation while metadata/rows are pending must load its own scope.
   let resolve;const pending=new Promise(done=>{resolve=done}),loaded=[];
   c.initializeApplicationsRegistry=()=>pending;c.applicationRowsCurrent=()=>false;
   c.loadRows=async()=>{loaded.push(scope().protocol_card_officer_key);return true};
   const first=openOfficer('id:1','First'),second=openOfficer('id:2','Last');
   resolve();await Promise.all([first,second]);assert.deepEqual(loaded,['id:2']);assert.equal(selected.size,0);
   console.log('EXTERNAL_KPI_FILTERS=PASS (five entry points, rapid pending navigation, IDs/count, selection, profile invariance)');
}

if(require.main===module)runRegression().catch(error=>{console.error(error);process.exitCode=1});
