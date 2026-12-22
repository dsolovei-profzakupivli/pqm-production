// Session-local screen history. Browser entries contain opaque IDs, never form data.
(()=>{
  const session=crypto.randomUUID(),entries=new Map(),nativeReplace=history.replaceState.bind(history);
  let current=null,restoring=false,serial=0,tab=document.querySelector('[data-admin-tab].active')?.dataset.adminTab||'frameworks';
  const view=()=>document.getElementById(activeModule==='frameworks'?'frameworkAnalyticsView':activeModule+'View');
  const clone=x=>structuredClone(x);
  const historyFields=()=>[...document.querySelectorAll('#historyView [data-history]')];
  const captureSets=sets=>Object.fromEntries(Object.entries(sets).map(([key,values])=>[key,[...values]]));
  function restoreSets(sets,values){
    for(const [key,selection] of Object.entries(sets)){
      selection.clear();
      for(const value of values[key]||[])selection.add(value);
    }
  }
  const button=document.createElement('button');button.type='button';button.textContent='← Назад';button.id='pqmBack';button.hidden=true;
  button.style.cssText='margin:4px 0;flex:0 0 auto';const header=document.querySelector('header.topbar');const backSlot=document.getElementById('pqmBackSlot');(backSlot||header)?.append(button);
  if(!button.isConnected)document.body.prepend(button);
  const dialog=document.getElementById('supplierProfileDialog'),dialogButton=button.cloneNode(true);dialogButton.id='pqmDialogBack';dialog.querySelector('form>header').insertBefore(dialogButton,dialog.querySelector('.detail-window-toggle')||dialog.querySelector('.dialog-close'));
  function canShowBack(entry){return Boolean(entry?.previous)&&(entry.route.module!=='applications'||Boolean(entry.route.chatApplication||entry.route.protocolCard))}
  function update(){button.hidden=!canShowBack(current);button.disabled=restoring;
    // The sibling Back button is not part of a floating form or a nested task card.
    dialogButton.hidden=!current?.previous||dialog.dataset.detailWindow==='floating'||Boolean(document.getElementById('operationalTaskDialog')?.open);
    dialogButton.disabled=restoring}
  const contextObserver=new MutationObserver(update);
  contextObserver.observe(dialog,{attributes:true,attributeFilter:['open','data-detail-window']});
  const taskDialog=document.getElementById('operationalTaskDialog');if(taskDialog)contextObserver.observe(taskDialog,{attributes:true,attributeFilter:['open']});
  function values(){const root=view();return [...(root?.querySelectorAll('input[id],select[id],textarea[id]')||[])].filter(e=>!e.closest('tbody,dialog')&&!['password','file','hidden'].includes(e.type)&&e.id!=='edrMonitoringSelectPage'&&(activeModule!=='administration'||e.closest('#adminSchemaPanel'))).map(e=>({id:e.id,value:e.value,appliedFilterValue:e.dataset.appliedFilterValue,checked:e.checked,selected:e.multiple?[...e.selectedOptions].map(o=>o.value):null}))}
  function restoreValues(items){for(const x of items||[]){const e=document.getElementById(x.id);if(!e)continue;e.value=x.value;if(x.appliedFilterValue!==undefined)e.dataset.appliedFilterValue=x.appliedFilterValue;if('checked'in e)e.checked=x.checked;if(x.selected)for(const o of e.options)o.selected=x.selected.includes(o.value)}}
  const models={
    applications:{
      get:()=>({page,sortKey,sortDirection,multiSort,officerFilter,categoryFilter,activeProfileId,activeRow,
        selected:[...selected],layout:profile().columns,kpis:profile().kpis,deepLinkSubmissionId,
        scope:registryClassificationScope,protocolScopeLabel:registryProtocolScopeLabel,protocolOfficerDraft:registryProtocolOfficerDraft,
        selections:captureSets(filterSelections),drafts:captureSets(filterDrafts)}),
      set:s=>{
        ({page,sortKey,sortDirection,multiSort,officerFilter,categoryFilter,activeProfileId,activeRow,deepLinkSubmissionId}=s);
        selected.clear();(s.selected||[]).forEach(x=>selected.add(x));
        profile().columns=s.layout;profile().kpis=s.kpis;
        registryClassificationScope=s.scope;
        registryProtocolScopeLabel=s.protocolScopeLabel??null;
        registryProtocolOfficerDraft=s.protocolOfficerDraft??null;
        restoreSets(filterSelections,s.selections);
        restoreSets(filterDrafts,s.drafts);
        syncPrimaryFilters();renderProfiles();
      },
      load:()=>initializeApplicationsRegistry()
    },
    messages:{get:()=>chatCaptureContext(),set:s=>chatRestoreContext(s),load:()=>activeChatId?openChat(activeChatId,{restore:true}):Promise.resolve()},
    history:{
      get:()=>({historyPage,historySorts,historyColumns,reviewOfficers:[...historyReviewOfficerSelection],
        fields:Object.fromEntries(historyFields().map(field=>[field.dataset.history,field.value]))}),
      set:s=>{
        ({historyPage,historySorts,historyColumns}=s);
        for(const field of historyFields()){
          const key=field.dataset.history;
          if(Object.hasOwn(s.fields,key))field.value=s.fields[key];
        }
        historyReviewOfficerSelection=new Set(s.reviewOfficers);
        historyReviewOfficerMenuOpen=false;
        drawHistorySort();renderHistoryReviewOfficers();
      },
      load:()=>loadApplicationHistory()
    },
    edrMonitoring:{
      get:()=>({page:edrMonitoringPage,sort:edrMonitoringSort,direction:edrMonitoringDirection,
        applied:captureSets(edrMonitoringStatusSelections),drafts:captureSets(edrMonitoringStatusDrafts),
        selected:[...edrMonitoringSelected]}),
      set:s=>{
        edrMonitoringPage=s.page;edrMonitoringSort=s.sort;edrMonitoringDirection=s.direction;
        restoreSets(edrMonitoringStatusSelections,s.applied);
        restoreSets(edrMonitoringStatusDrafts,s.drafts);
        document.getElementById('edrMonitoringDk').value=[...edrMonitoringStatusSelections.dk_code].join(',');
        edrMonitoringSelected.clear();
        s.selected.forEach(code=>edrMonitoringSelected.add(code));
        bindEdrMonitoringStatusMulti('edrMonitoringProzorro','prozorro_status');
        bindEdrMonitoringStatusMulti('edrMonitoringEdr','edr_status');
        renderEdrMonitoringDkOptions();
        updateEdrMonitoringFilters();
      },
      load:()=>{
        const exportLink=document.getElementById('edrMonitoringExport');
        exportLink.removeAttribute('href');
        exportLink.setAttribute('aria-disabled','true');
        return loadEdrMonitoring();
      }
    },
    suppliers:{get:()=>({module:'suppliers',supplierRegistryPage,supplierRegistryRisk}),set:s=>restoreSupplierRegistryModel(s),load:()=>loadQualifiedSuppliersFiltered()},
    frameworks:{get:()=>({frameworkPage,frameworkSort,frameworkDirection}),set:s=>{({frameworkPage,frameworkSort,frameworkDirection}=s)},load:()=>loadFrameworkAnalytics()},
    procurements:{get:()=>({supplierProcurementPage}),set:s=>{({supplierProcurementPage}=s)},load:()=>loadSupplierProcurements()},
    requests:{get:()=>({requestsPage,selectedRequestAuthority}),set:s=>{({requestsPage,selectedRequestAuthority}=s)},load:()=>loadViolationReports()},
    workQueue:{
      get:()=>({workQueuePage,appliedQualificationCards,statistics:window.captureQueueStatisticsNavigation?.()}),
      set:s=>{({workQueuePage,appliedQualificationCards}=s)},
      load:s=>Promise.all([loadWorkQueue(),window.restoreQueueStatisticsNavigation?.(s.statistics)])
    },
    references:{get:()=>({referenceTab,pages:{...referencePages}}),set:s=>{referenceTab=s.referenceTab;Object.assign(referencePages,s.pages)},load:()=>loadReferenceRegistry(referenceTab)}
  };
  function snapshot(){if(!current||restoring||current.route.module!==activeModule)return;current.controls=values();current.model=clone(models[activeModule]?.get()||{});current.scroll=[...document.querySelectorAll('[id]')].filter(e=>e.scrollTop||e.scrollLeft).map(e=>[e.id,e.scrollLeft,e.scrollTop]);current.window=[scrollX,scrollY];current.url=location.href}
  // Existing filter/module code replaces URLs. Retain the opaque navigation token.
  history.replaceState=function(state,title,url){return nativeReplace({...state,pqmNavigation:history.state?.pqmNavigation},title,url)};
  function enter(route){if(restoring)return;if(current&&JSON.stringify(current.route)===JSON.stringify(route))return;
    if(current?.fresh&&current.route.module===route.module&&!route.supplier&&!current.route.supplier){current.route=route;return}
    snapshot();const previous=current?.id||null;current={id:++serial,previous,route,fresh:true};const added=current;queueMicrotask(()=>added.fresh=false);entries.set(current.id,current);const url=new URL(location.href);url.searchParams.set('view',route.module);history.pushState({pqmNavigation:{session,id:current.id}},'',url);update()}
  window.pqmNavigateChatApplication=async function(prepare){enter({module:'applications',chatApplication:true});originalModule('applications');return prepare()};
  const requestDialog=document.getElementById('requestDetailsDialog');
  const originalModule=showModule,originalTab=setAdminTab,originalSupplier=openSupplierProfile,originalReference=setReferenceTab,originalRequestById=openViolationReportById,originalRequestByIndex=openViolationReport;
  showModule=function(name){if(!moduleNames.includes(name))name='applications';const protocolCard=name==='applications'&&activeModule==='workQueue'&&Boolean(registryClassificationScope.protocol_card_officer_key);
    enter({module:name,tab:name==='administration'?tab:null,...(name==='references'?{reference:referenceTab}:{}),...(protocolCard?{protocolCard}:{})});if(dialog.open)dialog.close();if(requestDialog?.open)requestDialog.close();return originalModule(name)};
  setAdminTab=function(name){if(activeModule==='administration')enter({module:'administration',tab:name});tab=name;return originalTab(name)};
  setReferenceTab=function(name){if(activeModule==='references')enter({module:'references',tab:null,reference:name});return originalReference(name)};
  openSupplierProfile=async function(code,context={}){enter({module:activeModule,tab:activeModule==='administration'?tab:null,supplier:String(code),context});const result=await originalSupplier(code,context);update();return result};
  openViolationReportById=async function(id){enter({module:'requests',request:String(id)});const result=await originalRequestById(id);update();return result};
  openViolationReport=async function(index){const id=violationReports[index]?.id;if(id)enter({module:'requests',request:String(id)});const result=await originalRequestByIndex(index);update();return result};
  async function restore(entry){restoring=true;update();try{
    clearTimeout(searchTimer);clearTimeout(historyTimer);clearTimeout(supplierRegistryTimer);clearTimeout(frameworkTimer);clearTimeout(workQueueTimer);clearTimeout(requestsTimer);clearTimeout(referenceTimer);clearTimeout(edrMonitoringTimer);edrMonitoringTimerPending=false;
    if(dialog.open)dialog.close();current=entry;originalModule(entry.route.module);
    if(entry.route.tab){tab=entry.route.tab;await originalTab(tab)}
    restoreValues(entry.controls);if(entry.model&&models[entry.route.module])models[entry.route.module].set(clone(entry.model));
    if(entry.route.module==='applications'){
      if(!entry.controls)restoreFilterState();
      const filters={supplier:['supplierCodeFilter','Коди ЄДРПОУ'],status:['statusFilter','Усі статуси'],marketplace:['marketplaceDecisionFilter','Дія на майданчику'],registry:['registryStatusFilter','Будь-який стан у відборі'],framework:['frameworkFilter','Усі відбори'],dk:['dkFilter','Усі коди ДК']};
      for(const [key,[id,label]]of Object.entries(filters)){const el=document.getElementById(id);if(!el)continue;const visibleSelection=filterDrafts[key]||filterSelections[key];for(const input of el.querySelectorAll('input[type=checkbox]'))input.checked=visibleSelection.has(input.value);updateMultiSummary(id,label,visibleSelection,value=>key==='marketplace'?(marketplaceFilterLabels[value]||value):value)}
    }
    if(entry.route.module==='history')syncHistorySupplierCardButton();
    if(entry.route.reference)originalReference(entry.route.reference);
    if(entry.model||entry.route.module==='applications')await models[entry.route.module]?.load(entry.model);
    if(entry.route.module==='applications'&&entry.model){models.applications.set(clone(entry.model));render()}
    if(entry.route.supplier)await originalSupplier(entry.route.supplier,entry.route.context);
    if(entry.route.request)await originalRequestById(entry.route.request);
    restoreValues(entry.controls);
    if(entry.route.module==='applications')updateApplicationFilterStyles();
    if(entry.route.module==='edrMonitoring')updateEdrMonitoringFilters();
    if(entry.route.tab==='schema')document.getElementById('schemaSearch').dispatchEvent(new Event('input',{bubbles:true}));
    await new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)));
    for(const e of document.querySelectorAll('[id]')){if(e.scrollTop)e.scrollTop=0;if(e.scrollLeft)e.scrollLeft=0}
    for(const [id,x,y]of entry.scroll||[]){const e=document.getElementById(id);if(e){e.scrollLeft=x;e.scrollTop=y}}
    window.scrollTo(...(entry.window||[0,0]));
  }finally{restoring=false;update()}}
  let restoreQueue=Promise.resolve();
  function enqueue(entry){restoreQueue=restoreQueue.then(()=>restore(entry)).catch(()=>toast('Не вдалося повністю відновити екран.','warning'))}
  window.addEventListener('popstate',event=>{snapshot();const token=event.state?.pqmNavigation,entry=token?.session===session?entries.get(token.id):null;if(entry){enqueue(entry)}else{current={id:++serial,previous:null,route:{module:new URL(location.href).searchParams.get('view')||'applications',tab:null}};entries.set(current.id,current);enqueue(current);nativeReplace({pqmNavigation:{session,id:current.id}},'',location.href)}});
  const back=()=>{if(current?.previous&&!restoring){snapshot();history.back()}};button.onclick=dialogButton.onclick=back;window.pqmNavigationBack=back;
  // Capture before legacy links close the supplier dialog or alter destination filters.
  document.addEventListener('click',snapshot,true);
  dialog.addEventListener('close',()=>{if(!restoring&&current?.route.supplier&&!dialog.open)back()});
  current={id:++serial,previous:null,route:{module:activeModule,tab:activeModule==='administration'?tab:null}};entries.set(current.id,current);
  nativeReplace({pqmNavigation:{session,id:current.id}},'',location.href);history.scrollRestoration='manual';update();
})();
