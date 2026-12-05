/* Run actual navigation functions against an isolated in-memory registry adapter. */
const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
function navigationNodes(){
  const nodes=new Map();
  function node(id){
    if(!nodes.has(id))nodes.set(id,{
      value:'',checked:false,innerHTML:'',classList:{toggle(){}},
      addEventListener(){},setAttribute(){},querySelector:selector=>node(id+' '+selector),
    });
    return nodes.get(id);
  }
  return node;
}

function installQueueNavigation(context, appliedCards){
  const app=fs.readFileSync('app.js','utf8');
  const statistics=fs.readFileSync('queue_statistics_ui.js','utf8');
  Object.assign(context,{
    appliedQualificationCards:appliedCards,queueRegistryFilters:{},
    window:new EventTarget(),document:{addEventListener(){}},formatOfficerName:name=>name,
  });
  // Load the whole navigation section between statement boundaries, then the
  // actual statistics module that connects card scopes to the Registry.
  const start=app.indexOf('function resetApplicationsForExternalKpi(){');
  const end=app.indexOf("$('#queueProtocolApply').onclick=",start);
  assert.ok(start>=0&&end>start,'Work Queue navigation section exists');
  vm.runInContext(app.slice(start,end),context,{filename:'app.js (Work Queue navigation)'});
  vm.runInContext(statistics,context,{filename:'queue_statistics_ui.js'});
}

module.exports={installQueueNavigation,navigationNodes};

async function runRegression(){
  const src=fs.readFileSync('app.js','utf8'),selection=require('../application_selection.js');
  const node=navigationNodes();
  const selected=new Set(),snapshots=selection.create(selected),summaries={};
  const c={URL,URLSearchParams,Set,selected,applicationSelection:snapshots,activeRow:'old',officerFilter:'old',categoryFilter:'old',deepLinkSubmissionId:'old',page:8,statsSignature:'old',loadRowsGeneration:0,
    filterSelections:Object.fromEntries(['status','marketplace','registry','supplier','framework','dk'].map(key=>[key,new Set()])),
    $:node,$$:()=>[],clearApplicationDeepLinkFilter:()=>{c.deepLinkSubmissionId=''},invalidateRegistryStats:()=>{c.invalidated=(c.invalidated||0)+1},
    syncPrimaryFilters:()=>{},saveFilterState:()=>{c.saved=true},updateApplicationFilterStyles:()=>{},marketplaceFilterLabels:{},
    updateMultiSummary:(id,label,set)=>{summaries[id]=[...set]},showModule:name=>{c.activeModule=name},
    profilesMetadataReady:true,applicationRowsCurrent:()=>true,
    initializeApplicationsRegistry:()=>{c.loaded=(c.loaded||0)+1;return true}};
  vm.createContext(c);
  // The isolated harness evaluates the real application reset function, so it
  // must provide the same independent draft sets as the browser bootstrap.
  c.filterDrafts=Object.fromEntries(Object.keys(c.filterSelections).map(key=>[key,new Set()]));
  installQueueNavigation(c,{protocolFrom:'2026-10-01',protocolTo:'2026-10-08',currentFrom:'2026-10-09'});
  const fields=['searchInput','protocolNumberFilter','protocolDecisionFilter','complianceStatusFilter','dateFromFilter','dateToFilter'];
  const profile={columns:[{width:321}],kpis:['officers','decision_yes']},unchanged=JSON.stringify(profile);
  function stale(){for(const field of fields)node('#'+field).value='old';for(const set of Object.values(c.filterSelections))set.add('old-applied');for(const set of Object.values(c.filterDrafts))set.add('old-draft');snapshots.toggle({id:'previous',protocolNumber:'old'},true);c.officerFilter='old';c.categoryFilter='old';c.queueRegistryFilters={entity_type:'old',queue_officer:'old'};c.deepLinkSubmissionId='old';node('#queueProtocolFrom').value='2026-10-01';node('#queueProtocolTo').value='2026-10-08'}
  function click(id,data){node('#'+id).onclick({target:{closest:()=>({dataset:data})}})}
  const cardOfficer=()=>c.queueRegistryFilters.protocol_card_officer_key||c.queueRegistryFilters.protocol_card_officer||'';
  const cardCategory=()=>c.queueRegistryFilters.queue_card_category||'';
  const openOfficer=(key,label)=>c.window.openQueueQualificationApplications(
    {...c.window.queueQualificationScope(false),protocol_card_officer_key:key},'pending',label);
  function clean(){assert.equal(c.officerFilter,'');assert.equal(c.categoryFilter,'');assert(!c.queueRegistryFilters.entity_type);assert(!c.queueRegistryFilters.queue_officer);for(const field of fields.slice(0,4))assert.equal(node('#'+field).value,'');for(const key of ['marketplace','registry','supplier','framework','dk'])assert.equal(c.filterSelections[key].size,0);for(const [key,set] of Object.entries(c.filterSelections))assert(!set.has('old-applied'),`external reset clears the prior applied ${key} value`);for(const [key,set] of Object.entries(c.filterDrafts)){assert.equal(set.size,0,`external reset clears every ${key} draft`);assert.notEqual(set,c.filterSelections[key],`${key} applied and draft Sets are independent`)}assert.equal(selected.size,0);assert.equal(snapshots.entries().length,0);assert.equal(c.deepLinkSubmissionId,'');assert.equal(c.page,1);assert.equal(c.activeModule,'applications');assert.equal(JSON.stringify(profile),unchanged)}
  stale();const oldRevision=snapshots.revision;click('queueQualificationCards',{qualificationOfficer:'Officer A'});clean();assert.equal(cardOfficer(),'Officer A');assert.equal(cardCategory(),'');assert.equal(node('#dateFromFilter').value,'2026-10-09');assert.equal(node('#dateToFilter').value,'');assert.deepEqual([...c.filterSelections.status],['Очікує рішення']);assert(snapshots.revision>oldRevision);
  stale();click('queueCategoryCards',{qualificationCategory:'Їжа'});clean();assert.equal(cardCategory(),'Їжа');assert.equal(cardOfficer(),'');
  stale();click('queueProtocolCategoryCards',{protocolCategory:'Газ/ЕЕ'});clean();assert.equal(cardCategory(),'Газ/ЕЕ');assert.equal(cardOfficer(),'');
  stale();click('queuePublicationControl',{publicationState:'active'});clean();assert.deepEqual([...c.filterSelections.status],['Допущено']);assert.equal(cardCategory(),'');assert.equal(cardOfficer(),'');
  // Consecutive navigation replaces the first KPI's conditions, not combines them.
  click('queueQualificationCards',{qualificationOfficer:'Не призначено',protocolCardKey:'__unassigned__'});clean();assert.equal(cardOfficer(),'__unassigned__');assert.deepEqual([...c.filterSelections.status],['Очікує рішення']);
  // Exact fixture IDs/count from the resulting scope (including the compound date/status conditions).
  const records=[{id:'yes',officer:'__unassigned__',status:'Очікує рішення',date:'2026-10-09'},{id:'old',officer:'__unassigned__',status:'Очікує рішення',date:'2026-10-08'},{id:'other',officer:'Officer A',status:'Очікує рішення',date:'2026-10-10'},{id:'rejected',officer:'__unassigned__',status:'Відхилено',date:'2026-10-10'}];
  assert.deepEqual(records.filter(r=>r.officer===cardOfficer()&&c.filterSelections.status.has(r.status)&&r.date>=node('#dateFromFilter').value).map(r=>r.id),['yes']);
  assert.deepEqual(summaries.frameworkFilter,[]);assert.equal(c.loaded,5);assert.equal(c.invalidated,5);
  // Even an empty selection invalidates a pending select-all of the same filter scope.
  snapshots.sync({status:'Очікує рішення'});const pendingScope=snapshots.scope,pendingRevision=snapshots.revision;
  await openOfficer('__unassigned__','Не призначено');
  assert.equal(snapshots.all([{id:'late-response'}],pendingScope,pendingRevision),false);assert.equal(selected.size,0);
  // The local decision handler remains additive and does not invoke the external reset.
  const local=src.slice(src.indexOf('const decisionKpiValues='),src.indexOf("$('#clearFiltersBtn').onclick="));
  assert(local.includes('protocolDecisionFilter'));assert(!local.includes('resetApplicationsForExternalKpi'));
  const locations=src+fs.readFileSync('queue_statistics_ui.js','utf8');
  assert.equal((locations.match(/resetApplicationsForExternalKpi\(\)/g)||[]).length,2);
  // A second navigation while metadata/rows are pending must load its own scope.
  let resolve;const pending=new Promise(done=>{resolve=done}),loaded=[];
  c.initializeApplicationsRegistry=()=>pending;c.applicationRowsCurrent=()=>false;
  c.loadRows=async()=>{loaded.push(cardOfficer());return true};
  const first=openOfficer('First','First'),second=openOfficer('Last','Last');
  resolve();await Promise.all([first,second]);assert.deepEqual(loaded,['Last']);assert.equal(selected.size,0);
  console.log('EXTERNAL_KPI_FILTERS=PASS (qualification/category/publication entry points, rapid pending navigation, IDs/count, selection, profile invariance)');
}

if(require.main===module)runRegression().catch(error=>{console.error(error);process.exitCode=1});
