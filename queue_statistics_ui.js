'use strict';

(() => {
  const statuses = [
    ['active', 'Допущено', 'admitted'],
    ['unsuccessful', 'Відхилено', 'rejected'],
    ['pending', 'Очікує рішення', 'pending'],
  ];
  const controls = $$('[data-statistics-filter]');
  const statusInputs = $$('#queueDecisionStatusOptions input');
  const draftStatuses = () => statusInputs.filter(input=>input.checked).map(input=>input.value);
  const statusKey = values=>[...values].sort().join(',');
  const setStatusInputs = values=>statusInputs.forEach(input=>{input.checked=values.includes(input.value);});
  let selectedStatuses = [];
  const progress = $('#queueProtocolOfficerCards');
  const dkSearch = $('#queueStatisticsDkSearch');
  const dkSummary = $('#queueStatisticsDkSummary');
  const dkOptions = $('#queueStatisticsDkOptions');
  const filterPanel = $('#queueStatisticsFilterPanel');
  const filterToggle = $('#queueStatisticsFilterToggle');
  const workspace = $('#queueStatisticsWorkspace');
  const kpis = $('#queueStatisticsKpis');
  const table = $('#queueStatisticsRows');
  const tableWrap = $('.queue-statistics-table');
  const message = $('#queueStatisticsMessage');
  const filterSummary = $('#queueStatisticsFilterSummary');
  const pending = $('#queueStatisticsPending');
  const fromField = $('#queueStatisticsFromField');
  const toField = $('#queueStatisticsToField');
  const from = $('#queueStatisticsFrom');
  const to = $('#queueStatisticsTo');
  const group = $('#queueStatisticsGroup');
  const trendSvg = $('#queueStatisticsTrendSvg');
  trendSvg.setAttribute('aria-description','Стрілки показують підказку за сусідній період.');
  const trendChart = $('#queueStatisticsTrendChart');
  const trendTooltip = $('#queueStatisticsTrendTooltip');
  const trendGranularityControls = $$('[data-trend-granularity]');
  const trendTypes = $$('[data-trend-type]');
  const trendSeries = $$('[data-trend-series]');
  const distribution = $('#queueDistributionRows');
  const distributionGroup = $('#queueDistributionGroup');
  const visibleSeries = new Set(['submitted','active','unsuccessful']);
  let trendType='area', sortBy='name', sortDirection=1;
  const unassigned = '__unassigned__';
  let actions = [];
  let statistics = [];
  let period = null, initialPeriod, appliedPeriod;
  const statisticsRequest=createWorkQueueRequest(), progressRequest=createWorkQueueRequest();
  let statisticsStale=false, failedStatistics=null, statisticsScope='';
  let progressKey='', progressSnapshot=null, progressState='', initialized=false, dataDirty=false;
  let dkSelection = new Set();
  let dkValues = [];
  let appliedSelection = {};
  let appliedDkSelection = new Set();
  let statisticsPayload = null;
  let renderedFilters = {};
  const defaultTrendGranularity = 'week';
  let trendGranularity = defaultTrendGranularity;
  let renderedTrend = [];
  let activeTrendIndex = -1;

  const statisticsCard = $('#queueStatisticsCard');
  const visibilityButton = $('#queueStatisticsVisibility');
  const displayInputs = $$('[data-queue-display]');
  const historyPanel = $('.queue-statistics-history');
  const analysisPanel = $('.queue-statistics-analysis');
  const displayPanels = {
    kpis, trend:$('.queue-statistics-trend'), table:$('.queue-statistics-officers'),
    distribution:$('.queue-statistics-distribution'),
  };
  const defaultDisplay = {statistics:true,kpis:true,trend:true,table:true,distribution:true};
  let display = {...defaultDisplay};
  let preferenceAccount;

  function applyDisplay() {
    statisticsCard.hidden=!display.statistics;
    visibilityButton.setAttribute('aria-label',display.statistics?'Приховати статистику':'Показати статистику');
    visibilityButton.setAttribute('aria-expanded',String(display.statistics));
    for(const input of displayInputs){
      const key=input.dataset.queueDisplay;
      input.checked=display[key];
      displayPanels[key].hidden=!display[key];
    }
    historyPanel.hidden=!display.trend&&!display.table;
    analysisPanel.hidden=historyPanel.hidden&&!display.distribution;
    if(!display.statistics&&!filterPanel.hidden)setFilterPanelOpen(false);
    if(display.statistics&&display.table)fitTableViewport();
  }

  const preferenceKey = account => 'pqm.workQueue.statistics.v1:'+encodeURIComponent(account);
  function savePreferences() {
    if(!preferenceAccount)return;
    const settings={display, trendType, trendGranularity, series:[...visibleSeries],
      officerGroup:group.value, distributionGroup:distributionGroup.value};
    const filters={period:appliedPeriod, selection:appliedSelection, dk:[...appliedDkSelection], decisionStatuses:selectedStatuses};
    try{localStorage.setItem(preferenceKey(preferenceAccount),JSON.stringify({settings,filters}));}catch{}
  }

  function restoreDisplay(settings={}) {
    display={...defaultDisplay};
    for(const key of Object.keys(display)){
      if(typeof settings.display?.[key]==='boolean')display[key]=settings.display[key];
    }
    trendType=settings.trendType==='line'?'line':'area';
    trendGranularity=['day','week','month','year'].includes(settings.trendGranularity)?settings.trendGranularity:defaultTrendGranularity;
    group.value=[...group.options].some(o=>o.value===settings.officerGroup)?settings.officerGroup:'review_officer';
    distributionGroup.value=[...distributionGroup.options].some(o=>o.value===settings.distributionGroup)?settings.distributionGroup:'category';
    visibleSeries.clear();
    const series=Array.isArray(settings.series)?settings.series:['submitted','active','unsuccessful'];
    for(const button of trendSeries){
      const field=button.dataset.trendSeries;
      if(series.includes(field))visibleSeries.add(field);
      button.setAttribute('aria-pressed',String(visibleSeries.has(field)));
    }
    for(const button of trendTypes)button.setAttribute('aria-pressed',String(button.dataset.trendType===trendType));
    for(const button of trendGranularityControls){
      const active=button.dataset.trendGranularity===trendGranularity;
      button.classList.toggle('is-active',active);
      button.setAttribute('aria-pressed',String(active));
    }
    applyDisplay();
  }

  function restoreAccountPreferences() {
    const account=typeof currentAuthUser==='string'?currentAuthUser:'';
    if(account===preferenceAccount)return;
    preferenceAccount=account;
    let saved;
    try{saved=account?JSON.parse(localStorage.getItem(preferenceKey(account))):null;}catch{}
    restoreDisplay(saved?.settings||{});
    statisticsRequest.invalidate();
    statisticsStale=false;failedStatistics=null;statisticsScope='';
    setStatisticsLoading(false);
    setWorkQueueNotice('queueStatisticsNotice');
    initialized=false;period=null;appliedPeriod=null;initialPeriod=null;
    statistics=[];statisticsPayload=null;actions=[];renderedTrend=[];
    kpis.replaceChildren();table.replaceChildren();tableWrap.querySelector('tfoot').replaceChildren();
    distribution.replaceChildren();trendSvg.replaceChildren();trendTooltip.hidden=true;
    const savedDates=saved?.filters?.period;
    const isDate=value=>typeof value==='string'&&/^\d{4}-\d{2}-\d{2}$/.test(value)&&Number.isFinite(Date.parse(value));
    if(isDate(savedDates?.date_from)&&isDate(savedDates?.date_to)&&savedDates.date_from<=savedDates.date_to){
      appliedPeriod={date_from:savedDates.date_from,date_to:savedDates.date_to};
    }
    from.value=appliedPeriod?.date_from||'';
    to.value=appliedPeriod?.date_to||'';
    appliedSelection={};
    for(const control of controls){
      const key=control.dataset.statisticsFilter,value=saved?.filters?.selection?.[key];
      if(typeof value==='string'&&value&&value.length<=256&&
        (key!=='supplier_type'||[...control.options].some(option=>option.value===value))){
        appliedSelection[key]=value;
        if(![...control.options].some(option=>option.value===value))control.add(new Option(value,value));
      }
      control.value=appliedSelection[key]||'';
    }
    const savedStatuses=saved?.filters?.decisionStatuses;
    selectedStatuses=Array.isArray(savedStatuses)?statuses.map(([code])=>code).filter(code=>savedStatuses.includes(code)):[];
    setStatusInputs(selectedStatuses);
    const codes=saved?.filters?.dk;
    appliedDkSelection=new Set(Array.isArray(codes)?codes.filter(code=>typeof code==='string'&&code.length>0&&code.length<=32):[]);
    dkSelection=new Set(appliedDkSelection);
    dkSearch.value='';
  }

  visibilityButton.onclick=()=>{
    display.statistics=!display.statistics;
    applyDisplay();
    savePreferences();
  };
  for(const input of displayInputs)input.onchange=()=>{
    display[input.dataset.queueDisplay]=input.checked;
    applyDisplay();
    savePreferences();
  };
  $('#queueStatisticsDisplayReset').onclick=()=>{
    restoreDisplay();
    renderStatistics();
    renderTrend();
    savePreferences();
  };

  group.value = 'review_officer';
  const periodParams = (start, end) => ({date_from:start.value, date_to:end.value});
  const officerName = name => !name||['unassigned','__unassigned__','Не визначено'].includes(name)?'Не визначено':formatOfficerName(name);
  const protocolKey = value => value==='unassigned'||/^(id|name|ambiguous):/.test(value||'');
  const protocolLabel = value => statisticsPayload?.filter_options?.protocol_officer_choices?.find(item=>item.protocol_card_officer_key===value)?.protocol_officer||officerName(value);
  const number = n => Number(n || 0).toLocaleString('uk-UA');
  const percent = (count,total) => total ? Math.round(count*100/total) : 0;

  function openRegister(filters, status, review, cardLabel='') {
    resetApplicationsForExternalKpi();
    $('#dateFromFilter').value=filters.date_from||'';
    $('#dateToFilter').value=filters.date_to||'';
    $('#protocolDecisionFilter').value=review?'__empty__':filters.reviewed_only==='1'&&!filters.review_officer?'__reviewed__':'';
    const dkCodes=Array.isArray(filters.dk_code)?filters.dk_code:filters.dk_code?[filters.dk_code]:[];
    dkCodes.forEach(value=>{filterSelections.dk.add(value);filterDrafts.dk.add(value)});
    $$('#dkFilter input[type="checkbox"]').forEach(input=>input.checked=filterDrafts.dk.has(input.value));
    categoryFilter=filters.category||'';
    const entityType=filters.entity_type||filters.supplier_type||'';
    setAppliedFilterValue('applicationEntityTypeFilter',entityType);
    for (const key of ['review_officer','protocol_officer','protocol_card_officer','protocol_card_officer_key',
                       'actual_status','queue_officer','queue_category','queue_current','queue_card_category']) {
      if (filters[key]) registryClassificationScope[key]=filters[key];
    }
    const registerStatuses=status?[status]:filters.decision_status||[];
    for(const code of registerStatuses){
      const entry=statuses.find(([value])=>value===code);
      if(entry)filterSelections.status.add(entry[1]);
    }
    if(protocolKey(filters.protocol_officer)){
      registryClassificationScope.protocol_card_officer_key=filters.protocol_officer;
      registryClassificationScope.protocol_officer='';
    }
    if(registryClassificationScope.protocol_card_officer_key){
      registryClassificationScope.queue_officer='';
    }
    if(cardLabel&&filters.protocol_card_officer_key){
      registryProtocolScopeLabel={value:filters.protocol_card_officer_key,label:cardLabel};
    }
    page=1;
    syncPrimaryFilters();
    updateMultiSummary('dkFilter','Усі коди ДК',filterSelections.dk);
    updateMultiSummary('statusFilter','Статус',filterSelections.status);
    $$('#statusFilter input[type="checkbox"]').forEach(input=>input.checked=filterSelections.status.has(input.value));
    saveFilterState();
    updateApplicationFilterStyles();
    showModule('applications');
    return loadApplicationsForExternalKpi();
  }

  function renderProtocolProgress(items) {
    const byOfficer=new Map(items.map(row=>[row.protocol_card_officer_key||String(row.protocol_officer||''),row]));
    progress.querySelectorAll('[data-protocol-officer]').forEach(card=>{
      const name=card.dataset.protocolCardKey||card.dataset.protocolOfficer||'';
      const row=byOfficer.get(name);
      const slot=card.querySelector('[data-protocol-progress]');
      if(!row||!slot)return;
      const total=Number(row.total||0), reviewed=Number(row.reviewed||0), notReviewed=Number(row.pending||0);
      const ratio=percent(reviewed,total);
      const track=slot.querySelector('.protocol-progress-track');
      const value=slot.querySelector('[data-progress-percent]');
      const pendingButton=slot.querySelector('[data-protocol-pending]');
      if(track){track.querySelector('span').style.width=`${ratio}%`;track.title=`Розглянуто: ${number(reviewed)} із ${number(total)} (${ratio}%)`;track.setAttribute('aria-label',track.title);}
      if(value)value.textContent=`${ratio}%`;
      if(pendingButton){pendingButton.textContent=number(notReviewed);pendingButton.disabled=notReviewed===0;pendingButton.title=`Не розглянуто: ${number(notReviewed)}. Відкрити в реєстрі заявок`;pendingButton.setAttribute('aria-label',pendingButton.title);}
      slot.setAttribute('aria-label',`Розглянуто ${number(reviewed)} із ${number(total)}, ${ratio} відсотків; не розглянуто ${number(notReviewed)}`);
      card.dataset.progressReady='true';
    });
  }


  function displayProgressState(state){
    progressState=state;
    const busy=state==='loading', failed=state==='error';
    const previous=progressSnapshot?.key===progressKey;
    if(previous)renderProtocolProgress(progressSnapshot.items);
    for(const slot of progress.querySelectorAll('[data-protocol-progress]')){
      const button=slot.querySelector('[data-protocol-pending]');
      if(busy||failed){
        button.setAttribute('aria-disabled','true');
        slot.setAttribute('aria-label',busy?'Завантаження прогресу розгляду':'Прогрес розгляду тимчасово недоступний');
      }else button.removeAttribute('aria-disabled');
    }
    const message=busy?'Завантаження прогресу розгляду…':failed?'Прогрес розгляду тимчасово недоступний.':'';
    setWorkQueueNotice('queueProgressNotice',{
      message,retry:failed,scope:message&&previous?'Попередні дані. '+progressSnapshot.scope:''
    });
  }

  function loadProgress({force=false}={}){
    const dates=window.queueQualificationScope?.(true);
    if(!dates?.date_from&&!dates?.date_to)return;
    const query=new URLSearchParams({summary:'review-progress',...dates,group_by:'protocol_officer'});
    const key=String(query);
    if(key===progressKey){
      displayProgressState(progressState);
      if(!force)return;
    }
    return progressRequest.run(API+'/uo-work-queue?'+key,{
      start:()=>{
        progressKey=key;
        displayProgressState('loading');
      },
      success:data=>{
        const filters=[
          dates.queue_officer&&'Актуальна УО протоколу: '+dates.queue_officer,
          dates.queue_category&&'Категорія: '+dates.queue_category
        ];
        progressSnapshot={key,items:Array.isArray(data.items)?data.items:[],
          scope:workQueueScopeLabel(dates.date_from,dates.date_to,filters)};
        displayProgressState('ready');
      },
      fail:()=>displayProgressState('error')
    });
  }

  window.refreshQueueProtocolProgress=loadProgress;
  $('#queueProgressNotice button').onclick=()=>{
    if(progressState==='error')loadProgress({force:true});
  };

  function countButton(count, filters, status, label, contents=number(count)) {
    const index=actions.push({filters,status})-1;
    return '<button type="button" class="queue-statistics-number-only" data-statistics-action="'+index+
      '" aria-label="'+esc(label)+': '+number(count)+'"'+(count?(!statisticsStale?'':' aria-disabled="true"'):' disabled')+'>'+contents+'</button>';
  }

  function dimensionSelected(key,value) {
    return key==='dk_code'?appliedDkSelection.has(value):appliedSelection[key]===value;
  }

  function nameButton(key,value,label,title='') {
    const selected=dimensionSelected(key,value);
    return '<button type="button" class="queue-statistics-name" data-statistics-dimension="'+esc(key)+
      '" data-dimension-value="'+esc(value)+'" aria-pressed="'+selected+'"'+
      (title?' title="'+esc(title)+'"':'')+'>'+esc(label)+'</button>';
  }

  function syncAnalyticsSelection(){
    for(const button of kpis.querySelectorAll('[data-decision-kpi]')){
      const code=button.dataset.decisionKpi;
      button.setAttribute('aria-pressed',String(code?selectedStatuses.includes(code):!selectedStatuses.length));
    }
    for(const button of workspace.querySelectorAll('[data-statistics-dimension]')){
      button.setAttribute('aria-pressed',String(dimensionSelected(button.dataset.statisticsDimension,button.dataset.dimensionValue)));
    }
  }

  function emptyCounts() { return {active:0,unsuccessful:0,pending:0,total:0}; }
  function addCounts(counts,row,reviewOnly=false) {
    const count=Number((reviewOnly?row.reviewed??row.total:row.total)||0);
    counts.total+=count;
    if (statuses.some(([code])=>code===row.status)) counts[row.status]+=count;
  }
  function fitTableViewport() {
    if (!tableWrap.getClientRects().length) return;
    const top=Math.max(0,tableWrap.getBoundingClientRect().top+window.scrollY);
    tableWrap.style.setProperty('--queue-table-page-top',`${Math.ceil(top)}px`);
  }

  function setStatisticsLoading(busy) {
    workspace.setAttribute('aria-busy',String(busy));
    workspace.querySelectorAll('[data-statistics-action]:not(:disabled)').forEach(button=>{
      if(statisticsStale)button.setAttribute('aria-disabled','true');
      else button.removeAttribute('aria-disabled');
    });
  }

  function renderSelectOptions(options) {
    for(const control of controls){
      const key=control.dataset.statisticsFilter;
      if(key==='supplier_type')continue;
      const previous=control.value;
      const source=Array.isArray(options[key])?options[key]:[];
      const values=[...new Set(source.map(value=>String(value??'')))];
      const optionValues=key==='protocol_officer'&&Array.isArray(options.protocol_officer_choices)
        ?options.protocol_officer_choices.map(item=>({value:item.protocol_card_officer_key,label:item.protocol_officer}))
        :values.map(value=>({value:value||(key==='category'?'__missing__':unassigned),label:key.endsWith('_officer')?officerName(value):value||'Не визначено'}));
      if(previous&&!optionValues.some(item=>item.value===previous))optionValues.push({value:previous,label:previous===unassigned||previous==='__missing__'?'Не визначено':key==='protocol_officer'?protocolLabel(previous):key.endsWith('_officer')?officerName(previous):previous});
      optionValues.sort((a,b)=>a.label.localeCompare(b.label,'uk'));
      control.replaceChildren(new Option('Усі',''),...optionValues.map(item=>new Option(item.label,item.value)));
      control.value=optionValues.some(item=>item.value===previous)?previous:'';
    }
  }

  function renderDkOptions() {
    const values=[...new Set([...dkValues,...dkSelection])].sort((a,b)=>a.localeCompare(b,'uk'));
    const codeLabel=value=>value==='__missing__'?'Не визначено':value;
    const query=dkSearch.value.trim().toLocaleLowerCase('uk');
    const matches=values.filter(value=>codeLabel(value).toLocaleLowerCase('uk').includes(query));
    const visible=[...new Set([...matches.slice(0,100),...values.filter(value=>dkSelection.has(value))])];
    const clipped=matches.length>100?`<span class="muted queue-statistics-dk-limit">Показано 100 із ${number(matches.length)}. Уточніть пошук.</span>`:'';
    dkOptions.innerHTML=(visible.map(value=>`<label><input type="checkbox" data-statistics-dk-option value="${esc(value)}" ${dkSelection.has(value)?'checked':''}> ${esc(codeLabel(value))}</label>`).join('')||'<span class="muted">Кодів ДК за цим пошуком немає</span>')+clipped;
    const draftChanged=[...dkSelection].sort().join('\0')!==[...appliedDkSelection].sort().join('\0');
    dkSummary.textContent=draftChanged?(dkSelection.size?`Не застосовано: ${dkSelection.size}`:'Усі коди'):appliedDkSelection.size?`Застосовано: ${appliedDkSelection.size}`:'Усі коди';
    dkSummary.title=dkSelection.size?`Не застосовано: ${dkSelection.size} кодів ДК`:'Усі коди ДК';
  }

  function renderFilterPresentation() {
    const activeCount=Object.values(appliedSelection).filter(Boolean).length+Number(Boolean(appliedDkSelection.size))+Number(Boolean(selectedStatuses.length));
    syncAnalyticsSelection();
    filterSummary.textContent=activeCount?`Фільтри · ${activeCount}`:'Фільтри';
    filterToggle.classList.toggle('filter-active',activeCount>0);
    const drafts={};
    controls.forEach(control=>{drafts[control.dataset.statisticsFilter]=control.value||'';});
    const statusDraftChanged=statusKey(draftStatuses())!==statusKey(selectedStatuses);
    let filtersPending=false;
    filterPanel.querySelectorAll('[data-statistics-filter-section]').forEach(section=>{
      const key=section.dataset.statisticsFilterSection;
      const active=key==='decision_status'?selectedStatuses.length>0:key==='dk_code'?appliedDkSelection.size>0:Boolean(appliedSelection[key]);
      const draftChanged=key==='decision_status'?statusDraftChanged:key==='dk_code'
        ?[...dkSelection].sort().join('\0')!==[...appliedDkSelection].sort().join('\0')
        :(drafts[key]||'')!==(appliedSelection[key]||'');
      section.classList.toggle('filter-active',active);
      section.classList.toggle('filter-pending',draftChanged);
      const state=section.querySelector('.queue-statistics-section-state');
      if(state)state.textContent='';
      const count=section.querySelector('.queue-statistics-section-count');
      if(count)count.textContent=active?String(key==='decision_status'?selectedStatuses.length:key==='dk_code'?appliedDkSelection.size:1):'';
      const clear=section.querySelector('[data-statistics-filter-reset]');
      if(clear)clear.hidden=!(active||draftChanged);
      const apply=section.querySelector('[data-statistics-filter-apply]');
      if(apply)apply.hidden=!draftChanged;
      filtersPending=filtersPending||draftChanged;
    });
    fromField.classList.toggle('filter-active',Boolean(period?.date_from)&&from.value===period.date_from);
    toField.classList.toggle('filter-active',Boolean(period?.date_to)&&to.value===period.date_to);
    const datesPending=Boolean(period)&&(from.value!==period.date_from||to.value!==period.date_to);
    pending.hidden=!datesPending&&!filtersPending;
    pending.textContent=[datesPending?'Зміни періоду ще не застосовано. Натисніть пошук, щоб оновити статистику.':'',filtersPending?'Зміни фільтрів ще не застосовано. Натисніть «Застосувати» в панелі.':''].filter(Boolean).join(' ');
  }

  function buildTrendBuckets(rows,startValue,endValue,granularity) {
    const parse=value=>{const [y,m,d]=String(value||'').slice(0,10).split('-').map(Number);return y&&m&&d?new Date(Date.UTC(y,m-1,d)):null;};
    const keyFor=date=>{
      const value=new Date(date);
      if(granularity==='week'){const day=(value.getUTCDay()+6)%7;value.setUTCDate(value.getUTCDate()-day);}
      if(granularity==='month')value.setUTCDate(1);
      if(granularity==='year')value.setUTCMonth(0,1);
      return value.toISOString().slice(0,10);
    };
    const start=parse(startValue),end=parse(endValue);
    if(!start||!end||start>end)return [];
    const startKey=keyFor(start),endKey=keyFor(end),map=new Map();
    for(const row of rows){
      const date=parse(row.date);if(!date)continue;
      const key=keyFor(date),bucket=map.get(key)||{date:key,submitted:0,active:0,unsuccessful:0,pending:0,empty_status:0,unknown_status:0};
      for(const field of ['submitted','active','unsuccessful','pending','empty_status','unknown_status'])bucket[field]+=Number(row[field]||0);
      map.set(key,bucket);
    }
    const output=[];let cursor=parse(startKey),last=parse(endKey),guard=0;
    while(cursor&&cursor<=last&&guard<4001){
      const key=cursor.toISOString().slice(0,10),bucket=map.get(key)||{date:key,submitted:0,active:0,unsuccessful:0,pending:0,empty_status:0,unknown_status:0};
      const formatOptions=granularity==='year'?{year:'numeric',timeZone:'UTC'}:granularity==='month'?{month:'short',year:'numeric',timeZone:'UTC'}:{day:'2-digit',month:'2-digit',year:'numeric',timeZone:'UTC'};
      output.push({...bucket,label:new Intl.DateTimeFormat('uk-UA',formatOptions).format(cursor)});
      if(granularity==='year')cursor.setUTCFullYear(cursor.getUTCFullYear()+1);
      else if(granularity==='month')cursor.setUTCMonth(cursor.getUTCMonth()+1);
      else cursor.setUTCDate(cursor.getUTCDate()+(granularity==='week'?7:1));
      guard++;
    }
    return guard>=4001?[]:output;
  }

  function showTrendTooltip(index) {
    if(index<0||index>=renderedTrend.length){trendTooltip.hidden=true;return;}
    const row=renderedTrend[index],x=54+(renderedTrend.length===1?.5:index/(renderedTrend.length-1))*820;
    trendTooltip.innerHTML=`<strong>${esc(row.label)}</strong><span>Надійшло: ${number(row.submitted)}</span><span>Допущено: ${number(row.active)}</span><span>Відхилено: ${number(row.unsuccessful)}</span><span>Очікує рішення: ${number(row.pending)}</span>`;
    trendTooltip.style.left=`${Math.max(1,Math.min(76,x/900*100))}%`;
    trendTooltip.hidden=false;
  }

  function renderTrend() {
    const rows=statisticsPayload?.trend||[];
    renderedTrend=buildTrendBuckets(rows,period?.date_from,period?.date_to,trendGranularity);
    const width=900,height=250,left=54,right=26,top=14,bottom=34,plotWidth=width-left-right,plotHeight=height-top-bottom;
    if(!renderedTrend.length){
      trendSvg.innerHTML='<text class="trend-empty" x="450" y="125" text-anchor="middle">Для цього періоду немає даних або обрано надто довгий денний період</text>';
      trendTooltip.hidden=true;
      return;
    }
    const max=Math.max(1,...renderedTrend.flatMap(row=>[...visibleSeries].map(field=>row[field])));
    const scale=max<=5?1:Math.pow(10,Math.floor(Math.log10(max)));
    const ceiling=Math.ceil(max/scale)*scale;
    const xAt=index=>left+(renderedTrend.length===1?plotWidth/2:index/(renderedTrend.length-1)*plotWidth);
    const yAt=value=>top+plotHeight-(value/ceiling)*plotHeight;
    const palette={submitted:'var(--statistics-submitted)',active:'var(--statistics-admitted)',unsuccessful:'var(--statistics-rejected)',pending:'var(--statistics-pending)'};
    const colors=Object.fromEntries([...visibleSeries].map(field=>[field,palette[field]]));
    const paths=Object.entries(colors).map(([field,color])=>{
      const last=renderedTrend.length-1;
      const line=renderedTrend.map((row,index)=>`${index?'L':'M'}${xAt(index).toFixed(2)},${yAt(row[field]).toFixed(2)}`).join(' ');
      const area=trendType==='area'&&last>0?`<path class="trend-area" d="${line} L${xAt(last)},${top+plotHeight} L${xAt(0)},${top+plotHeight} Z" fill="${color}" fill-opacity=".22"/>`:'';
      const dot=last===0?`<circle cx="${xAt(0)}" cy="${yAt(renderedTrend[0][field])}" r="3" fill="${color}"/>`:'';
      return `${area}<path class="trend-line trend-${field}" d="${line}" fill="none" stroke="${color}" stroke-width="2.5" vector-effect="non-scaling-stroke"/>${dot}`;
    }).join('');
    const grid=[0,0.5,1].map(ratio=>{const y=top+plotHeight*(1-ratio),value=Math.round(ceiling*ratio);return `<g class="trend-grid"><line x1="${left}" y1="${y}" x2="${width-right}" y2="${y}"/><text x="${left-8}" y="${y+4}" text-anchor="end">${number(value)}</text></g>`;}).join('');
    const tickCount=Math.min(6,renderedTrend.length),ticks=Array.from({length:tickCount},(_,index)=>Math.round(index*(renderedTrend.length-1)/Math.max(1,tickCount-1)));
    const labels=ticks.map(index=>`<text class="trend-axis-label" x="${xAt(index)}" y="${height-8}" text-anchor="middle">${esc(renderedTrend[index].label)}</text>`).join('');
    const marker=activeTrendIndex>=0&&activeTrendIndex<renderedTrend.length?Object.keys(colors).map(field=>`<circle class="trend-marker trend-${field}" data-trend-point-series="${field}" cx="${xAt(activeTrendIndex)}" cy="${yAt(renderedTrend[activeTrendIndex][field])}" r="4" fill="${colors[field]}"/>`).join(''):'';
    trendSvg.innerHTML=`<g class="trend-axis">${grid}${labels}</g>${paths}${marker}<rect class="trend-hit-area" x="${left}" y="${top}" width="${plotWidth}" height="${plotHeight}" fill="transparent"/>`;
  }

  function setFilterPanelOpen(open) {
    if(open)window.PqmFilterAccordion?.collapseAll(filterPanel);
    filterPanel.hidden=!open;
    filterToggle.setAttribute('aria-expanded',String(open));
    filterToggle.title=open?'Закрити фільтри':'Відкрити фільтри';
  }

  function applyDraftFilters(closePanel=true) {
    const nextSelection=Object.fromEntries(controls.filter(control=>control.value).map(control=>[control.dataset.statisticsFilter,control.value]));
    const changed=JSON.stringify(Object.entries(appliedSelection).sort())!==JSON.stringify(Object.entries(nextSelection).sort())||[...appliedDkSelection].sort().join('\0')!==[...dkSelection].sort().join('\0');
    const nextStatuses=draftStatuses();
    const statusesChanged=statusKey(nextStatuses)!==statusKey(selectedStatuses);
    appliedSelection=nextSelection;
    appliedDkSelection=new Set(dkSelection);
    selectedStatuses=nextStatuses;
    renderFilterPresentation();
    if(changed||statusesChanged)loadStatistics();
    if(closePanel)setFilterPanelOpen(false);
  }

  function applyDraftDimension(key) {
    if(key==='decision_status')selectedStatuses=draftStatuses();
    else if(key==='dk_code')appliedDkSelection=new Set(dkSelection);
    else{
      const control=controls.find(item=>item.dataset.statisticsFilter===key);
      if(!control)return;
      if(control.value)appliedSelection[key]=control.value;else delete appliedSelection[key];
    }
    renderFilterPresentation();
    loadStatistics();
    const section=filterPanel.querySelector(`[data-statistics-filter-section="${key}"]`);
    const toggle=section?.querySelector('.queue-statistics-section-toggle'),content=section?.querySelector('.queue-statistics-filter-section-content');
    toggle?.setAttribute('aria-expanded','false');if(content)content.hidden=true;
  }


  function loadStatistics(dates=appliedPeriod||initialPeriod,{persist=true}={}){
    if(!dates?.date_from||!dates.date_to){message.textContent='Оберіть обидві дати для статистики';return;}
    if(dates.date_from>dates.date_to){message.textContent='Дата «До» має бути не раніше дати «Від»';return;}
    appliedPeriod=dates;
    if(persist)savePreferences();
    const filters={};
    if(appliedSelection.supplier_type)filters.entity_type=appliedSelection.supplier_type;
    for(const key of ['category','review_officer','protocol_officer'])if(appliedSelection[key])filters[key]=appliedSelection[key];
    if(appliedDkSelection.size)filters.dk_code=[...appliedDkSelection].sort();
    if(selectedStatuses.length)filters.decision_status=[...selectedStatuses].sort();
    return requestStatistics(dates,filters);
  }

  function requestStatistics(dates,filters){
    const query=new URLSearchParams({summary:'application-statistics',...dates});
    for(const [key,value] of Object.entries(filters)){
      for(const option of [].concat(value))query.append(key==='protocol_officer'&&protocolKey(option)?'protocol_card_officer_key':key,option);
    }
    return statisticsRequest.run(API+'/uo-work-queue?'+query,{
      start:()=>{
        failedStatistics=null;
        statisticsStale=true;
        message.textContent='';
        message.classList.remove('queue-statistics-message--warning');
        setStatisticsLoading(true);
        setWorkQueueNotice('queueStatisticsNotice',{
          message:'Завантаження статистики…',scope:statisticsScope?'Попередні дані. '+statisticsScope:''
        });
      },
      success:data=>{
        statisticsPayload=data||{};
        statistics=Array.isArray(data.items)?data.items:[];
        period=dates;
        renderedFilters={...dates,...filters};
        statisticsStale=false;
        activeTrendIndex=-1;
        const options=data.filter_options||{};
        dkValues=(options.dk_code||[]).map(value=>String(value||'__missing__'));
        renderSelectOptions(options);
        renderDkOptions();
        renderStatistics();
        renderTrend();
        const {entity_type,category,review_officer,protocol_officer,dk_code,decision_status}=filters;
        const type=controls.find(control=>control.dataset.statisticsFilter==='supplier_type');
        statisticsScope=workQueueScopeLabel(dates.date_from,dates.date_to,[
          entity_type&&'Тип: '+([...type.options].find(option=>option.value===entity_type)?.textContent||entity_type),
          category&&'Категорія: '+category,review_officer&&'УО розгляду: '+review_officer,
          protocol_officer&&'Актуальна УО протоколу: '+protocolLabel(protocol_officer),dk_code&&'ДК: '+dk_code.join(', '),
          decision_status&&'Статус: '+decision_status.map(code=>statuses.find(([value])=>value===code)?.[1]||code).join(', ')
        ]);
        setStatisticsLoading(false);
        setWorkQueueNotice('queueStatisticsNotice');
        fitTableViewport();
      },
      fail:()=>{
        failedStatistics={dates,filters};
        statisticsStale=true;
        setStatisticsLoading(false);
        setWorkQueueNotice('queueStatisticsNotice',{
          message:'Статистика тимчасово недоступна.',retry:true,
          scope:statisticsScope?'Попередні дані. '+statisticsScope:''
        });
        fitTableViewport();
      }
    });
  }

  $('#queueStatisticsNotice button').onclick=()=>{
    if(failedStatistics)requestStatistics(failedStatistics.dates,failedStatistics.filters);
  };

  function renderStatistics() {
    if(!period)return;
    const key=group.value,totals=statisticsPayload?.totals||emptyCounts(),groups=new Map();
    const reviewOnly=key==='review_officer';
    const officerLabel=reviewOnly?officerName:protocolLabel;
    const tableTotals=reviewOnly?emptyCounts():totals;
    for(const row of statistics){
      const name=String((reviewOnly?row[key]:row.protocol_card_officer_key||row[key])||'');
      if(reviewOnly&&Number(row.reviewed??row.total)===0)continue;
      if(!groups.has(name))groups.set(name,emptyCounts());
      addCounts(groups.get(name),row,reviewOnly);
      if(reviewOnly)addCounts(tableTotals,row,true);
    }
    actions=[];
    const filters=renderedFilters;
    const totalFilters=reviewOnly&&!filters.review_officer?{...filters,reviewed_only:'1'}:filters;
    const kpiTotals=statisticsPayload?.kpi_totals||totals;
    kpis.innerHTML=[['','Надійшло','submitted'],...statuses].map(([code,label,tone])=>
      '<button type="button" class="ghost publication-kpi '+tone+'" data-decision-kpi="'+code+
      '" aria-pressed="false"><span>'+label+'</span><strong>'+number(kpiTotals[code||'total'])+'</strong></button>').join('');
    const columns=[['name','УО'],['total','Надійшло'],...statuses.filter(([code])=>code!=='pending'||totals.pending>0).map(([code,label])=>[code,code==='pending'?'Очікує':label])];
    const sorted=[...groups].sort(([a,ac],[b,bc])=>{
      const names=officerLabel(a).localeCompare(officerLabel(b),'uk');
      return sortBy==='name'?sortDirection*names:sortDirection*(ac[sortBy]-bc[sortBy])||names;
    });
    tableWrap.querySelector('thead').innerHTML='<tr>'+columns.map(([field,label])=>
      `<th scope="col" aria-sort="${sortBy===field?(sortDirection===1?'ascending':'descending'):'none'}"><button type="button" data-stat-sort="${field}">${label}</button></th>`).join('')+'</tr>';
    const cells=(counts,scope,label)=>columns.slice(1).map(([field,heading])=>
      `<td>${countButton(counts[field]||0,scope,field==='total'?'':field,`${label} · ${heading}`)}</td>`).join('');
    table.innerHTML=sorted.map(([name,counts])=>
      `<tr><th scope="row">${nameButton(key,name||unassigned,officerLabel(name))}</th>${cells(counts,{...filters,[key]:name||unassigned},officerLabel(name))}</tr>`).join('');
    tableWrap.querySelector('tfoot').innerHTML=`<tr><th scope="row">Усього</th>${cells(tableTotals,totalFilters,'Усього')}</tr>`;
    renderDistribution(totals,filters);
    syncAnalyticsSelection();
    tableWrap.dataset.rowCount=String(sorted.length);
    fitTableViewport();
    const diagnostic=statisticsPayload?.diagnostics||{};
    const statusSum=Number(totals.active||0)+Number(totals.unsuccessful||0)+Number(totals.pending||0);
    const difference=Number(totals.total||0)-statusSum;
    const warnings=[];
    if(Number(diagnostic.empty_status||0))warnings.push(`порожній статус: ${number(diagnostic.empty_status)}`);
    if(Number(diagnostic.unknown_status||0))warnings.push(`невідомий статус: ${number(diagnostic.unknown_status)}`);
    if(difference)warnings.push(`усього ${number(totals.total)}, за трьома статусами ${number(statusSum)} (різниця ${number(difference)})`);
    if(Number(diagnostic.unknown_status||0)&&Array.isArray(diagnostic.unknown_values)){
      warnings.push(`значення: ${diagnostic.unknown_values.map(item=>`${String(item.status)} (${number(item.total)})`).join(', ')}`);
    }
    message.textContent=!Number(totals.total||0)?'Заявок за цими умовами немає':warnings.length?`Перевірка статусів Prozorro: ${warnings.join('; ')}.`:'';
    message.classList.toggle('queue-statistics-message--warning',warnings.length>0);
    renderFilterPresentation();
  }

  function renderDistribution(totals,filters){
    const field=distributionGroup.value, groups=new Map();
    const entities={individual_entrepreneur:'ФОП',legal_entity:'ЮО та інші',foreign_legal_entity:'Нерезидент',unknown:'Не визначено'};
    const reviewOnly=field==='review_officer';
    for(const row of statistics){
      const key=String((field==='protocol_officer'?row.protocol_card_officer_key||row[field]:row[field])||'');
      const count=Number((reviewOnly?row.reviewed??row.total:row.total)||0);
      if(count)groups.set(key,(groups.get(key)||0)+count);
    }
    const denominator=reviewOnly?[...groups.values()].reduce((sum,value)=>sum+value,0):totals.total;
    const isOfficer=field==='review_officer'||field==='protocol_officer';
    const label=key=>field==='protocol_officer'?protocolLabel(key):isOfficer?officerName(key):field==='entity_type'?(entities[key]||'Не визначено'):key||'Не визначено';
    const ranked=[...groups].sort(([a,ac],[b,bc])=>bc-ac||label(a).localeCompare(label(b),'uk')||a.localeCompare(b,'uk'));
    distribution.innerHTML=ranked.map(([key,count])=>{
      const value=key||(isOfficer?unassigned:field==='entity_type'?'unknown':'__missing__');
      const scope={...filters,[field]:field==='dk_code'?[value]:value};
      const share=denominator?count/denominator*100:0;
      const name=label(key), title=field==='dk_code'?statisticsPayload.dk_names?.[key]:null;
      const figure=number(count)+' · '+share.toLocaleString('uk-UA',{minimumFractionDigits:2,maximumFractionDigits:2})+'%';
      return '<div class="queue-distribution-row">'+nameButton(field==='entity_type'?'supplier_type':field,value,name,title)+
        countButton(count,scope,'',name,figure)+'<span class="queue-distribution-track" aria-hidden="true"><i style="width:'+share+'%"></i></span></div>';
    }).join('')||'<p class="muted">Заявок за цими умовами немає</p>';
  }

  window.invalidateQueueApplicationStatistics=()=>{
    dataDirty=true;
    statisticsRequest.invalidate();
    progressRequest.invalidate();
    statisticsStale=true;
    setStatisticsLoading(false);
    progressKey='';
  };
  document.addEventListener('pqm:applications-synchronized',()=>{
    window.invalidateQueueApplicationStatistics();
    if(typeof activeModule!=='undefined'&&activeModule==='workQueue'){
      window.refreshQueueApplicationStatistics();
      loadProgress({force:true});
    }
  });
  window.captureQueueStatisticsNavigation=()=>({
    period:appliedPeriod, selection:appliedSelection, statuses:[...selectedStatuses], dk:[...appliedDkSelection],
    draftStatuses:draftStatuses(), draftDk:[...dkSelection],
    draftControls:controls.map(control=>({value:control.value,label:control.selectedOptions[0]?.textContent||control.value})),
  });
  window.restoreQueueStatisticsNavigation=state=>{
    if(!state?.period)return window.refreshQueueApplicationStatistics();
    initializeStatisticsPeriod();
    initialized=true;
    appliedSelection=state.selection;
    selectedStatuses=state.statuses;
    appliedDkSelection=new Set(state.dk);
    dkSelection=new Set(state.draftDk);
    setStatusInputs(state.draftStatuses);
    controls.forEach((control,index)=>{
      const {value,label}=state.draftControls[index];
      if(value&&![...control.options].some(option=>option.value===value))control.add(new Option(label,value));
      control.value=value;
    });
    renderDkOptions();
    renderFilterPresentation();
    dataDirty=false;
    return loadStatistics(state.period,{persist:false});
  };
  function initializeStatisticsPeriod(){
    restoreAccountPreferences();
    if(initialPeriod)return;
    const now=new Date(),today=`${now.getFullYear()}-${String(now.getMonth()+1).padStart(2,'0')}-${String(now.getDate()).padStart(2,'0')}`;
    initialPeriod={date_from:String(now.getFullYear())+'-01-01',date_to:today};
    if(!from.value)from.value=initialPeriod.date_from;
    if(!to.value)to.value=initialPeriod.date_to;
  }

  window.refreshQueueApplicationStatistics=()=>{
    initializeStatisticsPeriod();
    if(initialized&&!dataDirty)return;
    initialized=true;
    dataDirty=false;
    return loadStatistics();
  };
  if(typeof ResizeObserver==='function')new ResizeObserver(fitTableViewport).observe(statisticsCard);
  window.addEventListener('resize',fitTableViewport);
  window.openQueueProtocolApplications=(officer,pendingOnly,key)=>{
    const dates=window.queueQualificationScope?.(true);
    if(!dates||workQueueUnavailable)return;
    const scope=key?{protocol_card_officer_key:key}:{protocol_card_officer:officer||'Не призначено'};
    return openRegister({...dates,...scope},'',Boolean(pendingOnly),officer);
  };
  window.openQueueQualificationApplications=(filters,status='',label='')=>openRegister(filters,status,false,label);
  $('#queueStatisticsFilters').onsubmit=event=>{event.preventDefault();loadStatistics(periodParams(from,to));};
  [from,to].forEach(control=>control.addEventListener('input',renderFilterPresentation));
  $('#queueStatisticsReset').onclick=()=>{
    if (!initialPeriod) return;
    from.value=initialPeriod.date_from;
    to.value=initialPeriod.date_to;
    controls.forEach(control=>control.value='');
    dkSelection.clear();
    appliedDkSelection.clear();
    appliedSelection={};
    dkSearch.value='';
    selectedStatuses=[];
    setStatusInputs(selectedStatuses);
    group.value='review_officer';
    setFilterPanelOpen(false);
    loadStatistics(initialPeriod);
    renderFilterPresentation();
  };
  [...controls,...statusInputs].forEach(control=>control.onchange=renderFilterPresentation);
  group.onchange=distributionGroup.onchange=()=>{renderStatistics();savePreferences();};
  tableWrap.querySelector('thead').onclick=event=>{
    const button=event.target.closest('[data-stat-sort]');
    if(!button)return;
    const field=button.dataset.statSort;
    sortDirection=sortBy===field?-sortDirection:field==='name'?1:-1;
    sortBy=field;
    renderStatistics();
    tableWrap.querySelector(`[data-stat-sort="${field}"]`).focus();
  };
  for(const button of trendTypes)button.onclick=()=>{
    trendType=button.dataset.trendType;
    for(const item of trendTypes)item.setAttribute('aria-pressed',String(item===button));
    renderTrend();
    savePreferences();
  };
  for(const button of trendSeries)button.onclick=()=>{
    const field=button.dataset.trendSeries;
    if(visibleSeries.has(field))visibleSeries.delete(field);else visibleSeries.add(field);
    button.setAttribute('aria-pressed',String(visibleSeries.has(field)));
    renderTrend();
    savePreferences();
  };
  filterToggle.onclick=()=>setFilterPanelOpen(filterPanel.hidden);
  $('#queueStatisticsFilterApply').onclick=()=>applyDraftFilters(true);
  $('#queueStatisticsFilterClear').onclick=()=>{
    controls.forEach(control=>control.value='');
    dkSelection.clear();
    appliedDkSelection.clear();
    appliedSelection={};
    dkSearch.value='';
    selectedStatuses=[];
    setStatusInputs(selectedStatuses);
    renderDkOptions();
    loadStatistics();
    renderFilterPresentation();
  };
  $('#queueStatisticsDkClear').onclick=()=>{dkSelection.clear();renderDkOptions();renderFilterPresentation();};
  $('#queueStatisticsFilterClose').onclick=()=>setFilterPanelOpen(false);
  document.addEventListener('click',event=>{if(!filterPanel.hidden&&!filterPanel.contains(event.target)&&!filterToggle.contains(event.target))setFilterPanelOpen(false)});
  filterPanel.onclick=event=>{
    const apply=event.target.closest('[data-statistics-filter-apply]');
    if(apply){applyDraftDimension(apply.dataset.statisticsFilterApply);return}
    const reset=event.target.closest('[data-statistics-filter-reset]');
    if(reset){
      const key=reset.dataset.statisticsFilterReset;
      if(key==='decision_status'){selectedStatuses=[];setStatusInputs(selectedStatuses);}
      else if(key==='dk_code'){appliedDkSelection.clear();dkSelection.clear();dkSearch.value='';}
      else{delete appliedSelection[key];const control=controls.find(item=>item.dataset.statisticsFilter===key);if(control)control.value='';}
      loadStatistics();renderFilterPresentation();return;
    }
  };
  dkSearch.addEventListener('input',()=>renderDkOptions());
  dkOptions.onchange=event=>{
    const input=event.target.closest('[data-statistics-dk-option]');
    if(!input)return;
    input.checked?dkSelection.add(input.value):dkSelection.delete(input.value);
    renderDkOptions();
    renderFilterPresentation();
  };
  trendGranularityControls.forEach(button=>button.onclick=()=>{
    trendGranularity=button.dataset.trendGranularity||defaultTrendGranularity;
    trendGranularityControls.forEach(item=>{const active=item===button;item.classList.toggle('is-active',active);item.setAttribute('aria-pressed',String(active));});
    activeTrendIndex=-1;trendTooltip.hidden=true;renderTrend();
    savePreferences();
  });
  trendSvg.onpointermove=event=>{
    const rect=trendSvg.getBoundingClientRect();
    const x=(event.clientX-rect.left)/Math.max(1,rect.width)*900;
    const fraction=Math.max(0,Math.min(1,(x-54)/820));
    activeTrendIndex=Math.round(fraction*Math.max(0,renderedTrend.length-1));
    renderTrend();showTrendTooltip(activeTrendIndex);
  };
  trendSvg.onpointerleave=()=>{activeTrendIndex=-1;trendTooltip.hidden=true;renderTrend();};
  trendSvg.onkeydown=event=>{
    if(!renderedTrend.length)return;
    if(event.key!=='ArrowLeft'&&event.key!=='ArrowRight')return;
    event.preventDefault();
    activeTrendIndex=Math.max(0,Math.min(renderedTrend.length-1,(activeTrendIndex<0?0:activeTrendIndex)+(event.key==='ArrowRight'?1:-1)));
    renderTrend();showTrendTooltip(activeTrendIndex);
  };
  if(typeof document!=='undefined')document.addEventListener('keydown',event=>{if(event.key==='Escape'&&!filterPanel.hidden)setFilterPanelOpen(false);});
  kpis.onclick=event=>{
    const button=event.target.closest('[data-decision-kpi]');
    if(!button)return;
    const code=button.dataset.decisionKpi;
    selectedStatuses=!code?[]:selectedStatuses.includes(code)?selectedStatuses.filter(value=>value!==code):[...selectedStatuses,code];
    setStatusInputs(selectedStatuses);
    renderFilterPresentation();
    loadStatistics();
  };
  for(const root of [table,tableWrap.querySelector('tfoot'),distribution])root.onclick=event=>{
    const numberButton=event.target.closest('[data-statistics-action]');
    const action=numberButton&&actions[Number(numberButton.dataset.statisticsAction)];
    if(action){
      if(!statisticsStale)openRegister(action.filters,action.status,false);
      return;
    }
    const button=event.target.closest('[data-statistics-dimension]');
    if(!button)return;
    const {statisticsDimension:key,dimensionValue:value}=button.dataset;
    const wasActive=dimensionSelected(key,value);
    if(key==='dk_code'){
      if(wasActive)appliedDkSelection.delete(value);
      else appliedDkSelection.add(value);
      dkSelection=new Set(appliedDkSelection);
      renderDkOptions();
    }else{
      if(wasActive)delete appliedSelection[key];
      else appliedSelection[key]=value;
      const control=controls.find(item=>item.dataset.statisticsFilter===key);
      if(!wasActive&&![...control.options].some(option=>option.value===value)){
        control.add(new Option(button.textContent,value));
      }
      control.value=appliedSelection[key]||'';
    }
    renderFilterPresentation();
    loadStatistics();
  };
})();
