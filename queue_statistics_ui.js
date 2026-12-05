'use strict';

(() => {
  const statuses = [
    ['active', 'Допущено', 'admitted'],
    ['unsuccessful', 'Відхилено', 'rejected'],
    ['pending', 'Очікує рішення', 'pending'],
  ];
  const controls = $$('[data-statistics-filter]');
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
  const loading = $('#queueStatisticsLoading');
  const periodSubmit = $('#queueStatisticsSearch');
  const filterSummary = $('#queueStatisticsFilterSummary');
  const pending = $('#queueStatisticsPending');
  const fromField = $('#queueStatisticsFromField');
  const toField = $('#queueStatisticsToField');
  const from = $('#queueStatisticsFrom');
  const to = $('#queueStatisticsTo');
  const group = $('#queueStatisticsGroup');
  const trendSvg = $('#queueStatisticsTrendSvg');
  trendSvg.setAttribute('aria-description','Стрілки вибирають період. Enter відкриває заявки за вибраний період.');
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
  let statisticsRequest = 0, progressRequest = 0;
  const statisticsInFlight = new Map();
  let progressPeriod = '', progressItems = [], initialized = false, dataDirty = false;
  let dkSelection = new Set();
  let dkValues = [];
  let appliedSelection = {};
  let appliedDkSelection = new Set();
  let statisticsPayload = null;
  let renderedFilters = {};
  let trendGranularity = 'day';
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
    const filters={period:appliedPeriod, selection:appliedSelection, dk:[...appliedDkSelection]};
    try{localStorage.setItem(preferenceKey(preferenceAccount),JSON.stringify({settings,filters}));}catch{}
  }

  function restoreDisplay(settings={}) {
    display={...defaultDisplay};
    for(const key of Object.keys(display)){
      if(typeof settings.display?.[key]==='boolean')display[key]=settings.display[key];
    }
    trendType=settings.trendType==='line'?'line':'area';
    trendGranularity=['day','week','month','year'].includes(settings.trendGranularity)?settings.trendGranularity:'day';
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
    ++statisticsRequest;
    statisticsInFlight.clear();
    setStatisticsLoading(false);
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
  const summary = (name, dates, extras={}) => {
    const query=new URLSearchParams({summary:name,...dates});
    for(const [key,value] of Object.entries(extras)){
      if(Array.isArray(value))value.forEach(item=>query.append(key,item));
      else if(value!==undefined&&value!==null&&value!=='')query.set(key,value);
    }
    return request(`${API}/uo-work-queue?${query}`);
  };
  const officerName = name => name ? formatOfficerName(name) : 'Не призначено';
  const number = n => Number(n || 0).toLocaleString('uk-UA');
  const percent = (count,total) => total ? Math.round(count*100/total) : 0;

  function openRegister(filters, status, review, cardLabel='') {
    resetApplicationsForExternalKpi();
    $('#dateFromFilter').value=filters.date_from||'';
    $('#dateToFilter').value=filters.date_to||'';
    $('#protocolDecisionFilter').value=review?'__empty__':'';
    const dkCodes=Array.isArray(filters.dk_code)?filters.dk_code:filters.dk_code?[filters.dk_code]:[];
    dkCodes.forEach(value=>{filterSelections.dk.add(value);filterDrafts.dk.add(value)});
    $$('#dkFilter input[type="checkbox"]').forEach(input=>input.checked=filterDrafts.dk.has(input.value));
    categoryFilter=filters.category||'';
    const entityType=filters.entity_type||filters.supplier_type||'';
    if(entityType)queueRegistryFilters.entity_type=entityType;
    for (const key of ['review_officer','protocol_officer','protocol_card_officer','protocol_card_officer_key',
                       'actual_status','queue_officer','queue_category','queue_current','queue_card_category']) {
      if (filters[key]) queueRegistryFilters[key]=filters[key];
    }
    if (status) {
      const statusLabels={active:'Допущено',unsuccessful:'Відхилено',pending:'Очікує рішення'};
      filterSelections.status.add(statusLabels[status]||status);
    }
    page=1;
    syncPrimaryFilters();
    updateMultiSummary('dkFilter','Усі коди ДК',filterSelections.dk);
    updateMultiSummary('statusFilter','Статус',filterSelections.status);
    $$('#statusFilter input[type="checkbox"]').forEach(input=>input.checked=filterSelections.status.has(input.value));
    const scope=$('#queueRegistryScope');
    const labels={review_officer:'УО розгляду',protocol_officer:'УО протоколу',protocol_card_officer:'УО протоколу',entity_type:'Тип постачальника'};
    const typeLabels={individual_entrepreneur:'ФОП',legal_entity:'ЮО та інші',foreign_legal_entity:'Нерезидент',unknown:'Потребує перевірки'};
    const labelsShown=Object.entries(queueRegistryFilters).filter(([key])=>labels[key])
      .map(([key,value])=>`${labels[key]} · ${key==='entity_type'?typeLabels[value]||value:officerName(value===unassigned?'':value)}`);
    if(cardLabel&&filters.protocol_card_officer_key)labelsShown.push(`УО протоколу · ${cardLabel}`);
    if(filters.queue_card_category)labelsShown.push(`Категорія · ${filters.queue_card_category}`);
    scope.textContent=labelsShown.join(' · ');
    scope.hidden=!labelsShown.length;
    saveFilterState();
    updateApplicationFilterStyles();
    showModule('applications');
    return loadApplicationsForExternalKpi();
  }

  function renderProtocolProgress(items, dates) {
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

  async function loadProgress() {
    const dates=window.queueQualificationScope?.(true)||periodParams($('#queueProtocolFrom'),$('#queueProtocolTo'));
    if (!dates.date_from && !dates.date_to) return;
    const key=JSON.stringify(dates);
    if (key===progressPeriod) {renderProtocolProgress(progressItems,dates);return;}
    progressPeriod=key;
    const ticket=++progressRequest;
    progressItems=[];
    progress.querySelectorAll('[data-protocol-progress]').forEach(slot=>{slot.setAttribute('aria-label','Прогрес розгляду недоступний');});
    try {
      const data=await summary('review-progress',dates,{group_by:'protocol_officer'});
      if (ticket!==progressRequest) return;
      progressItems=Array.isArray(data.items)?data.items:[];
      renderProtocolProgress(progressItems,dates);
    } catch (error) {
      if (ticket===progressRequest) {
        progressPeriod='';
        progress.querySelectorAll('[data-protocol-progress]').forEach(slot=>{slot.setAttribute('aria-label',`Прогрес розгляду недоступний: ${error.message}`);});
      }
    }
  }

  function countButton(count, filters, status, label='', tone='', showLabel=true) {
    const index=actions.push({filters,status})-1;
    return `<button type="button" class="ghost publication-kpi ${tone}${showLabel?'':' queue-statistics-number-only'}" data-statistics-action="${index}" aria-pressed="false"${label?` aria-label="${esc(label)}: ${number(count)}"`:''}>${label&&showLabel?`<span>${esc(label)}</span>`:''}<strong>${number(count)}</strong></button>`;
  }

  function syncActionSelection() {
    const matches=window.pqmStatisticsActionMatchesCurrentFilters;
    for(const root of [kpis,table])root.querySelectorAll('[data-statistics-action]').forEach(button=>{
      const action=actions[Number(button.dataset.statisticsAction)];
      const selected=Boolean(action&&typeof matches==='function'&&matches(action));
      button.setAttribute('aria-pressed',String(selected));
      button.classList.toggle('is-selected',selected);
    });
  }
  window.refreshQueueStatisticsActionSelection=syncActionSelection;

  function emptyCounts() { return {active:0,unsuccessful:0,pending:0,total:0}; }
  function addCounts(counts,row) {
    const count=Number(row.total||0);
    counts.total+=count;
    if (statuses.some(([code])=>code===row.status)) counts[row.status]+=count;
  }
  function fitTableViewport() {
    if (!tableWrap.getClientRects().length) return;
    const top=Math.max(0,tableWrap.getBoundingClientRect().top+window.scrollY);
    tableWrap.style.setProperty('--queue-table-page-top',`${Math.ceil(top)}px`);
  }

  function setStatisticsLoading(busy) {
    loading.hidden=!busy;
    periodSubmit.disabled=busy;
    workspace.setAttribute('aria-busy',String(busy));
  }

  function renderSelectOptions(options) {
    for(const control of controls){
      const key=control.dataset.statisticsFilter;
      if(key==='supplier_type')continue;
      const previous=control.value;
      const source=Array.isArray(options[key])?options[key]:[];
      const values=[...new Set(source.map(value=>String(value??'')))].filter(value=>value||key.endsWith('_officer'));
      const optionValues=values.map(value=>({value:value||unassigned,label:key.endsWith('_officer')?officerName(value):value}));
      if(previous&&!optionValues.some(item=>item.value===previous))optionValues.push({value:previous,label:previous===unassigned?'Не призначено':key.endsWith('_officer')?officerName(previous):previous});
      optionValues.sort((a,b)=>a.label.localeCompare(b.label,'uk'));
      control.replaceChildren(new Option('Усі',''),...optionValues.map(item=>new Option(item.label,item.value)));
      control.value=optionValues.some(item=>item.value===previous)?previous:'';
    }
  }

  function renderDkOptions() {
    const values=[...new Set([...dkValues,...dkSelection])].sort((a,b)=>a.localeCompare(b,'uk'));
    const query=dkSearch.value.trim().toLocaleLowerCase('uk');
    const matches=values.filter(value=>String(value).toLocaleLowerCase('uk').includes(query));
    const visible=[...new Set([...matches.slice(0,100),...values.filter(value=>dkSelection.has(value))])];
    const clipped=matches.length>100?`<span class="muted queue-statistics-dk-limit">Показано 100 із ${number(matches.length)}. Уточніть пошук.</span>`:'';
    dkOptions.innerHTML=(visible.map(value=>`<label><input type="checkbox" data-statistics-dk-option value="${esc(value)}" ${dkSelection.has(value)?'checked':''}> ${esc(value)}</label>`).join('')||'<span class="muted">Кодів ДК за цим пошуком немає</span>')+clipped;
    const draftChanged=[...dkSelection].sort().join('\0')!==[...appliedDkSelection].sort().join('\0');
    dkSummary.textContent=draftChanged?(dkSelection.size?`Не застосовано: ${dkSelection.size}`:'Усі коди'):appliedDkSelection.size?`Застосовано: ${appliedDkSelection.size}`:'Усі коди';
    dkSummary.title=dkSelection.size?`Не застосовано: ${dkSelection.size} кодів ДК`:'Усі коди ДК';
  }

  function renderFilterPresentation() {
    const activeCount=Object.values(appliedSelection).filter(Boolean).length+(appliedDkSelection.size?1:0);
    filterSummary.textContent=activeCount?`Фільтри · ${activeCount}`:'Фільтри';
    filterToggle.classList.toggle('filter-active',activeCount>0);
    const drafts={};
    controls.forEach(control=>{drafts[control.dataset.statisticsFilter]=control.value||'';});
    const keys=new Set([...Object.keys(drafts),...Object.keys(appliedSelection),'dk_code']);
    let filtersPending=false;
    filterPanel.querySelectorAll('[data-statistics-filter-section]').forEach(section=>{
      const key=section.dataset.statisticsFilterSection;
      const active=key==='dk_code'?appliedDkSelection.size>0:Boolean(appliedSelection[key]);
      const draftChanged=key==='dk_code'
        ?[...dkSelection].sort().join('\0')!==[...appliedDkSelection].sort().join('\0')
        :(drafts[key]||'')!==(appliedSelection[key]||'');
      section.classList.toggle('filter-active',active);
      section.classList.toggle('filter-pending',draftChanged);
      const state=section.querySelector('.queue-statistics-section-state');
      if(state)state.textContent='';
      const count=section.querySelector('.queue-statistics-section-count');
      if(count)count.textContent=active?String(key==='dk_code'?appliedDkSelection.size:1):'';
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
    appliedSelection=nextSelection;
    appliedDkSelection=new Set(dkSelection);
    renderFilterPresentation();
    if(changed)loadStatistics();
    if(closePanel)setFilterPanelOpen(false);
  }

  function applyDraftDimension(key) {
    if(key==='dk_code')appliedDkSelection=new Set(dkSelection);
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

  async function loadStatistics(dates=appliedPeriod||initialPeriod) {
    if(!dates?.date_from||!dates.date_to){message.textContent='Оберіть обидві дати для статистики';return;}
    if(dates.date_from>dates.date_to){message.textContent='Дата «До» має бути не раніше дати «Від»';return;}
    appliedPeriod=dates;
    savePreferences();
    const ticket=++statisticsRequest;
    const selection={...appliedSelection},dkCodes=[...appliedDkSelection];
    message.textContent='';
    message.classList.remove('queue-statistics-message--warning');
    setStatisticsLoading(true);
    try{
      const filters={};
      const entityType=selection.supplier_type||'';
      if(entityType)filters.entity_type=entityType;
      for(const key of ['category','review_officer','protocol_officer'])if(selection[key])filters[key]=selection[key];
      if(dkCodes.length)filters.dk_code=dkCodes;
      const key=JSON.stringify([dates.date_from,dates.date_to,entityType,filters.category||'',
        filters.review_officer||'',filters.protocol_officer||'',[...dkCodes].sort()]);
      let query=statisticsInFlight.get(key);
      if(!query){
        query=summary('application-statistics',dates,filters);
        statisticsInFlight.set(key,query);
        const release=()=>{if(statisticsInFlight.get(key)===query)statisticsInFlight.delete(key)};
        query.then(release,release);
      }
      const data=await query;
      if(ticket!==statisticsRequest)return;
      statisticsPayload=data||{};
      statistics=Array.isArray(data.items)?data.items:[];
      period=dates;
      renderedFilters={...dates,...filters};
      activeTrendIndex=-1;
      const options=data.filter_options||{};
      dkValues=(options.dk_code||[]).filter(Boolean).map(String);
      renderSelectOptions(options);
      renderDkOptions();
      renderStatistics();
      renderTrend();
    }catch(error){if(ticket===statisticsRequest)message.textContent=`Не вдалося завантажити статистику: ${error.message}`;}
    finally{if(ticket===statisticsRequest){setStatisticsLoading(false);fitTableViewport();}}
  }

  function renderStatistics() {
    if(!period)return;
    const key=group.value,totals=statisticsPayload?.totals||emptyCounts(),groups=new Map();
    for(const row of statistics){
      const name=String(row[key]||'');
      if(!groups.has(name))groups.set(name,emptyCounts());
      addCounts(groups.get(name),row);
    }
    actions=[];
    const filters=renderedFilters;
    kpis.innerHTML=[
      countButton(totals.total||0,filters,'','Надійшло','submitted'),
      ...statuses.map(([code,label,tone])=>countButton(totals[code]||0,filters,code,label,tone)),
    ].join('');
    const columns=[['name','УО'],['total','Надійшло'],...statuses.filter(([code])=>code!=='pending'||totals.pending>0).map(([code,label])=>[code,code==='pending'?'Очікує':label])];
    const sorted=[...groups].sort(([a,ac],[b,bc])=>{
      const names=officerName(a).localeCompare(officerName(b),'uk');
      return sortBy==='name'?sortDirection*names:sortDirection*(ac[sortBy]-bc[sortBy])||names;
    });
    tableWrap.querySelector('thead').innerHTML='<tr>'+columns.map(([field,label])=>
      `<th scope="col" aria-sort="${sortBy===field?(sortDirection===1?'ascending':'descending'):'none'}"><button type="button" data-stat-sort="${field}">${label}</button></th>`).join('')+'</tr>';
    const cells=(counts,scope,label)=>columns.slice(1).map(([field,heading])=>
      `<td>${countButton(counts[field]||0,scope,field==='total'?'':field,`${label} · ${heading}`,'',false)}</td>`).join('');
    table.innerHTML=sorted.map(([name,counts])=>
      `<tr><th scope="row">${esc(officerName(name))}</th>${cells(counts,{...filters,[key]:name||unassigned},officerName(name))}</tr>`).join('');
    tableWrap.querySelector('tfoot').innerHTML=`<tr><th scope="row">Усього</th>${cells(totals,filters,'Усього')}</tr>`;
    renderDistribution(totals,filters);
    syncActionSelection();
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
    const entities={individual_entrepreneur:'ФОП',legal_entity:'ЮО з ЄДР',foreign_legal_entity:'Іноземна ЮО',unknown:'Не визначено'};
    for(const row of statistics){
      const key=String(row[field]||'');
      groups.set(key,(groups.get(key)||0)+Number(row.total||0));
    }
    const isOfficer=field==='review_officer'||field==='protocol_officer';
    const label=key=>isOfficer?officerName(key):field==='entity_type'?(entities[key]||'Не визначено'):key||'Не визначено';
    const ranked=[...groups].sort(([a,ac],[b,bc])=>bc-ac||label(a).localeCompare(label(b),'uk')||a.localeCompare(b,'uk'));
    distribution.innerHTML=ranked.map(([key,count])=>{
      const scope={...filters,[field]:key||(isOfficer?unassigned:field==='entity_type'?'unknown':'__missing__')};
      const index=actions.push({filters:scope,status:''})-1;
      const share=totals.total?count/totals.total*100:0;
      const name=label(key), title=field==='dk_code'?statisticsPayload.dk_names?.[key]:null;
      return `<button type="button" class="queue-distribution-row" data-statistics-action="${index}"${title?` title="${esc(title)}" aria-description="${esc(title)}"`:''}><span>${esc(name)}</span><strong>${number(count)} · ${share.toLocaleString('uk-UA',{minimumFractionDigits:2,maximumFractionDigits:2})}%</strong><span class="queue-distribution-track" aria-hidden="true"><i style="width:${share}%"></i></span>${title?`<small class="queue-distribution-detail" aria-hidden="true">${esc(title)}</small>`:''}</button>`;
    }).join('')||'<p class="muted">Заявок за цими умовами немає</p>';
  }

  document.addEventListener('pqm:applications-synchronized',()=>{
    dataDirty=true;
    ++statisticsRequest; ++progressRequest;
    statisticsInFlight.clear();
    setStatisticsLoading(false);
    progressPeriod='';
    if(typeof activeModule!=='undefined'&&activeModule==='workQueue')window.refreshQueueApplicationStatistics();
  });
  window.refreshQueueApplicationStatistics=()=>{
    restoreAccountPreferences();
    loadProgress();
    if (initialized) {
      if(dataDirty){dataDirty=false;loadStatistics();}
      return;
    }
    dataDirty=false;
    const now=new Date(),today=`${now.getFullYear()}-${String(now.getMonth()+1).padStart(2,'0')}-${String(now.getDate()).padStart(2,'0')}`;
    initialPeriod={date_from:`${now.getFullYear()}-01-01`,date_to:today};
    if(!from.value)from.value=initialPeriod.date_from;
    if(!to.value)to.value=initialPeriod.date_to;
    if (!from.value||!to.value) return;
    initialized=true;
    loadStatistics();
  };
  if(typeof ResizeObserver==='function')new ResizeObserver(fitTableViewport).observe(statisticsCard);
  window.addEventListener('resize',fitTableViewport);
  window.openQueueProtocolApplications=(officer,pendingOnly,key)=>{
    const dates=window.queueQualificationScope?.(true)||periodParams($('#queueProtocolFrom'),$('#queueProtocolTo'));
    const scope=key?{protocol_card_officer_key:key}:{protocol_card_officer:officer||'Не призначено'};
    return openRegister({...dates,...scope},'',Boolean(pendingOnly),officer);
  };
  window.openQueueQualificationApplications=(filters,status='',label='')=>openRegister(filters,status,false,label);
  $('#queueProtocolApply').addEventListener('click',()=>{progressPeriod='';},true);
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
    group.value='review_officer';
    setFilterPanelOpen(false);
    loadStatistics(initialPeriod);
    renderFilterPresentation();
  };
  controls.forEach(control=>control.onchange=renderFilterPresentation);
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
      if(key==='dk_code'){appliedDkSelection.clear();dkSelection.clear();dkSearch.value='';}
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
    trendGranularity=button.dataset.trendGranularity||'day';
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
  function openTrendBucket(index, field) {
    const row=renderedTrend[index];
    if(!row||!row[field])return;
    const start=new Date(row.date+'T00:00:00Z');
    const end=new Date(start);
    if(trendGranularity==='year')end.setUTCFullYear(end.getUTCFullYear()+1);
    else if(trendGranularity==='month')end.setUTCMonth(end.getUTCMonth()+1);
    else end.setUTCDate(end.getUTCDate()+(trendGranularity==='week'?7:1));
    end.setUTCDate(end.getUTCDate()-1);
    const last=end.toISOString().slice(0,10);
    return openRegister({...renderedFilters,date_from:row.date<period.date_from?period.date_from:row.date,
      date_to:last>period.date_to?period.date_to:last},field==='submitted'?'':field,false);
  }
  trendSvg.onclick=event=>{
    const marker=[...trendSvg.querySelectorAll('[data-trend-point-series]')].sort((a,b)=>{
      const distance=node=>{const rect=node.getBoundingClientRect();return Math.abs(event.clientY-rect.top-rect.height/2);};
      return distance(a)-distance(b);
    })[0];
    if(marker)openTrendBucket(activeTrendIndex,marker.dataset.trendPointSeries);
  };
  trendSvg.onkeydown=event=>{
    if(!renderedTrend.length)return;
    if(event.key==='Enter'||event.key===' '){
      event.preventDefault();
      openTrendBucket(Math.max(0,activeTrendIndex),visibleSeries.has('submitted')?'submitted':visibleSeries.values().next().value);
      return;
    }
    if(event.key!=='ArrowLeft'&&event.key!=='ArrowRight')return;
    event.preventDefault();
    activeTrendIndex=Math.max(0,Math.min(renderedTrend.length-1,(activeTrendIndex<0?0:activeTrendIndex)+(event.key==='ArrowRight'?1:-1)));
    renderTrend();showTrendTooltip(activeTrendIndex);
  };
  if(typeof document!=='undefined')document.addEventListener('keydown',event=>{if(event.key==='Escape'&&!filterPanel.hidden)setFilterPanelOpen(false);});
  for (const root of [kpis,table,tableWrap.querySelector('tfoot'),distribution]) root.onclick=event=>{
    const button=event.target.closest('[data-statistics-action]');
    const action=button&&actions[Number(button.dataset.statisticsAction)];
    if (action) {openRegister(action.filters,action.status,false);syncActionSelection();}
  };
  $('#clearFiltersBtn').addEventListener('click',()=>{$('#queueRegistryScope').hidden=true;},true);
})();
