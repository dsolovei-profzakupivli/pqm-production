/* Presentation over the existing selection Sets; export parameters never use view state. */
(()=>{
 const $=s=>document.querySelector(s);
 const values=nodes=>[...nodes].map(n=>({id:n.id,value:n.value,selected:n.multiple?[...n.selectedOptions].map(o=>o.value):null}));
 const restore=rows=>{for(const row of rows){const n=document.getElementById(row.id);if(!n)continue;n.value=row.value;if(row.selected)for(const o of n.options)o.selected=row.selected.includes(o.value)}};
 function selectionView({prefix,host,selection,total,capture,restoreState,load,resetPage,refresh,boxes}){
  const group=document.createElement('div');group.className='pqm-compact-metrics';
  group.innerHTML=`<article class="pqm-compact-kpi"><span>Знайдено</span><strong id="${prefix}Found">0</strong></article><div class="pqm-compact-kpi pqm-selection-card"><button id="${prefix}Selected" type="button" aria-pressed="false" title="Показати лише вибрані записи, також поза поточним фільтром"><span>Вибрано</span><strong>0</strong><small hidden></small></button><button id="${prefix}Clear" type="button" class="pqm-selection-clear" title="Скинути вибір" aria-label="Скинути вибір" hidden>×</button></div>`;
  host.append(group);const card=group.querySelector('.pqm-selection-card'),button=$('#'+prefix+'Selected'),clear=$('#'+prefix+'Clear'),found=$('#'+prefix+'Found');
  let only=false,snapshot=null,lastSignature='',hiddenCount=0;
  const signature=()=>[...selection].sort().join('\0');
  function update(hidden){
   if(hidden!==undefined)hiddenCount=hidden;
   const next=signature(),changed=next!==lastSignature;
   if(only&&!selection.size){only=false;if(snapshot)restoreState(snapshot);snapshot=null;queueMicrotask(load)}
   else if(only&&changed)queueMicrotask(load);
   lastSignature=next;found.textContent=Number(total()||0).toLocaleString('uk-UA');
   button.querySelector('strong').textContent=selection.size.toLocaleString('uk-UA');button.disabled=!selection.size;button.setAttribute('aria-pressed',String(only));card.classList.toggle('active',only);clear.hidden=!selection.size;
   const outside=button.querySelector('small');outside.hidden=!hiddenCount||!selection.size;outside.textContent=`Поза фільтром: ${hiddenCount.toLocaleString('uk-UA')}`;
  }
  button.onclick=()=>{if(!selection.size)return;if(only){only=false;if(snapshot)restoreState(snapshot);snapshot=null}else{snapshot=capture();only=true;resetPage()}lastSignature=signature();update();load()};
  clear.onclick=event=>{event.stopPropagation();const reload=only;selection.clear();only=false;snapshot=null;hiddenCount=0;for(const box of document.querySelectorAll(boxes))box.checked=false;update();refresh();if(reload)load()};
  update();return {only:()=>only,update};
 }
 $('#frameworksMetrics>#frameworksTotal')?.remove();
 const frameworks=selectionView({prefix:'frameworks',host:$('#frameworksMetrics'),selection:selectedRegistryFrameworks,total:()=>frameworkRegistryTotal,
  capture:()=>({fields:values(document.querySelectorAll('#frameworkAnalyticsView .frameworks-toolbar input,#frameworkAnalyticsView .frameworks-toolbar select')),page:frameworkPage,sort:frameworkSort,direction:frameworkDirection}),
  restoreState:s=>{restore(s.fields);frameworkPage=s.page;frameworkSort=s.sort;frameworkDirection=s.direction},resetPage:()=>{frameworkPage=1},load:()=>loadFrameworkAnalytics(),refresh:()=>updateFrameworkRegistryExport(),boxes:'#frameworksBody [data-registry-framework]'});
 // Keep the existing source total ID; it now belongs to the one visible Found card.
 $('#frameworksFound').id='frameworksTotal';
 const supplierHost=document.createElement('div');supplierHost.className='pqm-supplier-selection';$('#suppliersView .module-heading').append(supplierHost);
 const suppliers=selectionView({prefix:'supplierRegistry',host:supplierHost,selection:supplierRegistrySelectedCodes,total:()=>supplierRegistrySelectionTotal,
  capture:()=>({fields:values(document.querySelectorAll('#suppliersView .supplier-filter-field input,#suppliersView .supplier-filter-field select')),page:supplierRegistryPage,risk:supplierRegistryRisk}),
  restoreState:s=>{restore(s.fields);restoreSupplierRegistryModel({supplierRegistryPage:s.page,supplierRegistryRisk:s.risk});renderSupplierScopeFilters()},resetPage:()=>{supplierRegistryPage=1},load:()=>loadQualifiedSuppliersFiltered(),refresh:()=>updateSupplierRegistrySelection(),boxes:'#supplierRegistryBody .supplier-registry-check'});
 const old=$('#supplierRegistrySelectionInfo');if(old)old.classList.add('pqm-visually-hidden');
 const edrHost=document.createElement('div');edrHost.className='pqm-edr-selection';const edrHeading=$('#edrMonitoringView .module-heading');edrHeading.append(edrHost);
 const edr=selectionView({prefix:'edrRegistry',host:edrHost,selection:edrMonitoringSelected,total:()=>edrMonitoringTotal,capture:()=>({page:edrMonitoringPage}),restoreState:s=>{edrMonitoringPage=s.page},resetPage:()=>{edrMonitoringPage=1},load:()=>loadEdrMonitoring(),refresh:()=>updateEdrMonitoringSelection(),boxes:'#edrMonitoringBody .edr-monitoring-check'});
 $('#edrMonitoringCounts').classList.add('pqm-visually-hidden');
 window.PqmPracticalSelection={frameworks,suppliers,edr};
})();
