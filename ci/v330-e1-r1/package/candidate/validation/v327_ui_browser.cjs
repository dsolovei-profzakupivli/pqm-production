const assert = require('node:assert/strict');
const path = require('node:path');

const panels={trend:'.queue-statistics-trend',table:'.queue-statistics-officers',distribution:'.queue-statistics-distribution'};
const queueWidth=page=>page.locator('.queue-statistics-results').evaluate(node=>node.getBoundingClientRect().width);
const statisticsUrl=url=>url.searchParams.get('summary')==='application-statistics';

async function assertTheme(page, theme, checkpoint) {
  assert.equal(await page.locator('html').getAttribute('data-theme'),theme,`${checkpoint}: theme`);
}

async function setWinterAppearance(page, theme, enabled) {
  await page.locator('#accountSettingsBtn').click();
  const dialog=page.locator('#accountSettingsDialog');
  await dialog.waitFor();
  const profileTheme=await dialog.locator('#accountColorScheme').inputValue();
  await dialog.locator('#pqmWinterEnabled').setChecked(enabled);
  // The application's close handler restores the profile theme before this listener runs.
  const closeState=await dialog.evaluateHandle(node=>{
    const state={fired:false};
    node.addEventListener('close',()=>{state.fired=true;},{once:true});
    return state;
  });
  try {
    await dialog.locator('#accountSettingsClose').click();
    await page.waitForFunction(state=>state.fired,closeState);
  } finally {
    await closeState.dispose();
  }
  await assertTheme(page,profileTheme,'After closing account settings');
  await page.waitForFunction(on=>document.documentElement.dataset.pqmWinter===(on?'on':'off'),enabled);
  await page.evaluate(value=>PqmThemeUI.apply(value),theme);
  await assertTheme(page,theme,`Winter ${enabled?'on':'off'}`);
}

async function verifyV327Ui(page, theme, evidenceDir) {
  const shot=async name=>{
    if(evidenceDir)await page.screenshot({path:path.join(evidenceDir,`v327-${theme}-${name}.png`)});
  };
  const winter=page.locator('#winter-landscape');
  const initialViewport=page.viewportSize();
  await setWinterAppearance(page,theme,true);

  for(const module of ['applications','history','suppliers','edrMonitoring','frameworks','procurements',
    'references','requests','operationalTasks','messages','administration','workQueue']){
    await page.locator(`#${module}Nav`).click();
    await page.locator(module==='frameworks'?'#frameworkAnalyticsView':`#${module}View`).waitFor();
    const ground=await winter.evaluate(node=>{
      const bounds=node.getBoundingClientRect();
      const top=document.querySelector('.topbar').getBoundingClientRect().bottom;
      const banner=document.querySelector('#sandboxWarning');
      const service=banner.getBoundingClientRect(),style=getComputedStyle(banner);
      const front=document.elementFromPoint(service.left+service.width/2,service.top+service.height/2);
      const canvas=document.createElement('canvas');canvas.width=canvas.height=1;
      const ctx=canvas.getContext('2d');ctx.fillStyle=style.backgroundColor;ctx.fillRect(0,0,1,1);
      return {parent:node.parentElement.id,top:bounds.top,bottom:bounds.bottom,headerBottom:top,
        serviceTop:service.top,serviceBottom:service.bottom,serviceVisible:banner.contains(front),
        serviceOpaque:ctx.getImageData(0,0,1,1).data[3]===255,
        width:bounds.width,viewport:document.documentElement.clientWidth,
        image:getComputedStyle(node,'::before').backgroundImage,pointer:getComputedStyle(node).pointerEvents};
    });
    assert.equal(ground.parent,'applicationShell');
    assert(Math.abs(ground.top-ground.headerBottom)<1);
    // V32.8 paints up to the viewport edge behind the fixed Sandbox notice.
    // The visible landscape still reaches the notice without a gap or covering it.
    assert(Math.abs(ground.bottom-ground.serviceBottom)<1,JSON.stringify(ground));
    assert(ground.serviceTop>ground.top&&ground.serviceVisible&&ground.serviceOpaque,JSON.stringify(ground));
    assert(Math.abs(ground.width-ground.viewport)<2);
    assert.equal(ground.pointer,'none');
    assert(ground.image.includes(theme==='dark'?'night.jpg':'day.jpg'));
    assert.equal(await page.locator('#workQueueSeasonalLane').isVisible(),module==='workQueue');
    if(module==='history')await shot('history');
  }

  const cap=page.locator('#winter-nav-cap');
  const capDetails=()=>cap.evaluate(node=>({source:node.getAttribute('src'),height:node.getBoundingClientRect().height,
    low:node.getBoundingClientRect().bottom,pointer:getComputedStyle(node).pointerEvents}));
  await cap.waitFor();
  const wide=await capDetails();
  await page.locator('#historyNav').click();
  await page.locator('#historyView').waitFor();
  const compact=await capDetails();
  assert.equal(wide.source,compact.source);
  assert.equal(wide.height,compact.height);
  assert.equal(compact.pointer,'none');
  await page.locator('#workQueueNav').click();
  await page.locator('#queueDistributionRows button').first().waitFor();
  const snowman=await page.locator('#winter-snowman img').evaluate(node=>getComputedStyle(node).filter);
  assert.equal(snowman.startsWith('drop-shadow('),theme==='light');

  const flight=page.locator('#winter-sleigh');
  await page.emulateMedia({reducedMotion:'no-preference'});
  const sampleFlight=time=>flight.evaluate((node,time)=>{
    const wing=node.querySelector('#winter-sleigh-wave');
    for(const item of [node,wing]){const run=item.getAnimations()[0];run.pause();run.currentTime=time;}
    const crossing=new DOMMatrix(getComputedStyle(node).transform);
    const wave=new DOMMatrix(getComputedStyle(wing).transform);
    return {x:crossing.m41,direction:crossing.a,y:wave.m42,opacity:Number(getComputedStyle(node).opacity),
      sparks:wing.querySelectorAll('.winter-spark').length};
  },time);
  for(const [offset,direction] of [[0,1],[90000,-1]]){
    const high=await sampleFlight(offset+5100),low=await sampleFlight(offset+11400);
    assert.equal(high.direction,direction);
    assert((high.x-low.x)*direction>0&&high.y< -8&&low.y>8&&low.opacity===1);
    assert(high.sparks>=19);
    await shot(`sleigh-${direction===1?'left':'right'}`);
  }
  await page.emulateMedia({reducedMotion:'reduce'});
  await flight.waitFor({state:'hidden'});
  await page.emulateMedia({reducedMotion:'no-preference'});

  for(const viewport of [initialViewport,{width:1280,height:800},{width:900,height:768}]){
    await page.setViewportSize(viewport);
    const before=await queueWidth(page);
    await page.locator('#queueStatisticsFilterToggle').click();
    await page.locator('#queueStatisticsFilterPanel').waitFor();
    assert.equal(await queueWidth(page),before);
    assert.equal(await page.locator('#queueStatisticsFilterPanel').evaluate(node=>getComputedStyle(node).position),'fixed');
    assert(await page.evaluate(()=>document.documentElement.scrollWidth<=document.documentElement.clientWidth+1));
    await shot(`filters-${viewport.width}`);
    await page.keyboard.press('Escape');
    await page.locator('#queueStatisticsFilterPanel').waitFor({state:'hidden'});
    assert.equal(await queueWidth(page),before);
  }
  await page.setViewportSize(initialViewport);

  // Eight independent visibility combinations through the existing preferences.
  const settings=page.locator('.queue-display-settings summary');
  await settings.click();
  const controls=Object.keys(panels).map(key=>page.locator(`[data-queue-display=${key}]`));
  for(let mask=0;mask<8;mask++){
    for(const [index,selector] of Object.values(panels).entries()){
      const visible=Boolean(mask&(1<<index));
      await controls[index].setChecked(visible);
      assert.equal(await page.locator(selector).isVisible(),visible);
    }
  }
  await settings.click();
  const wrap=page.locator('.queue-statistics-table');
  await shot('table-graph');
  await settings.click();await controls[0].uncheck();await settings.click();
  const heading=await page.locator('#queueStatisticsGroupField').evaluate(node=>({background:getComputedStyle(node).backgroundColor,
    shadow:getComputedStyle(node).boxShadow,header:node.previousElementSibling.className}));
  assert.equal(heading.background,'rgba(0, 0, 0, 0)');
  assert.equal(heading.shadow,'none');
  assert.equal(heading.header,await page.locator('.queue-statistics-distribution h3').getAttribute('class'));
  const tall=await wrap.evaluate(node=>({client:node.clientHeight,scroll:node.scrollHeight}));
  assert(tall.scroll<=tall.client+1);
  await shot('table-without-graph');
  await settings.click();await controls[0].check();await settings.click();

  const fakeRows=await wrap.locator('tbody').evaluate(tbody=>{
    const initial=tbody.innerHTML;
    const row=tbody.querySelector('tr');
    for(let index=0;index<32;index++)tbody.append(row.cloneNode(true));
    return initial;
  });
  const readTable=()=>wrap.evaluate(node=>{
    const bounds=node.getBoundingClientRect();
    return {scroll:node.scrollTop,client:node.clientHeight,height:node.scrollHeight,top:bounds.top,
      foot:node.querySelector('tfoot').getBoundingClientRect().bottom,
      headers:[...node.querySelectorAll('thead th')].map(th=>({top:th.getBoundingClientRect().top,
        bg:getComputedStyle(th).backgroundColor,right:getComputedStyle(th).borderRightWidth})),
      rowPosition:getComputedStyle(node.querySelector('tbody th')).position};
  });
  for(const chartVisible of [true,false]){
    await settings.click();await controls[0].setChecked(chartVisible);await settings.click();
    await wrap.scrollIntoViewIfNeeded();
    await wrap.evaluate(node=>node.scrollTop=node.scrollHeight);
    const end=await readTable();
    assert(end.height>end.client&&end.scroll>0&&end.foot<=end.top+end.client+2);
    assert.equal(end.rowPosition,'static');
    assert(end.headers.every(header=>Math.abs(header.top-end.top)<1&&header.bg.startsWith('rgb(')&&header.right==='0px'),JSON.stringify(end));
    await shot(`table-scrolled-${chartVisible?'graph':'without-graph'}`);
    await wrap.evaluate(node=>node.scrollTop=0);
    assert.equal((await readTable()).scroll,0);
  }
  await wrap.locator('tbody').evaluate((tbody,html)=>{tbody.innerHTML=html},fakeRows);
  await settings.click();await controls[0].check();await settings.click();

  const date=page.locator('#queueStatisticsFrom'),submit=page.locator('#queueStatisticsSearch');
  const initialDate=await date.inputValue();
  const kpis=page.locator('#queueStatisticsKpis');
  const counts=await kpis.innerText();
  let finish, calls=0;
  const paused=new Promise(resolve=>{finish=resolve});
  const request=url=>statisticsUrl(url)&&url.searchParams.get('date_from')==='2020-01-01';
  const postpone=async route=>{calls++;await paused;return route.fallback()};
  await page.route(request,postpone);
  try{
    await date.fill('2020-01-01');
    await submit.click();
    const loading=page.locator('#queueStatisticsLoading');
    await loading.waitFor();
    assert.equal(await loading.innerText(),'Завантаження статистики…');
    const workspace=page.locator('#queueStatisticsWorkspace');
    assert.equal(await workspace.getAttribute('aria-busy'),'true');
    const staleActions=page.locator('#queueStatisticsRows button[data-statistics-action]:not(:disabled)');
    assert(await staleActions.count()>0,'there are prior drill-down figures to protect');
    assert((await staleActions.evaluateAll(buttons=>buttons.map(button=>button.getAttribute('aria-disabled'))))
      .every(value=>value==='true'),'old drill-downs are unavailable while the new scope loads');
    // The current form accepts another submit; the request coordinator must deduplicate it.
    await page.locator('#queueStatisticsFilters').evaluate(form=>form.requestSubmit());
    await shot('statistics-loading');
    assert.equal(await kpis.innerText(),counts);
    finish();
    await loading.waitFor({state:'hidden'});
    assert.equal(calls,1);
    assert.equal(await workspace.getAttribute('aria-busy'),'false');
    assert(await submit.isEnabled());
  }finally{finish();await page.unroute(request,postpone)}
  const fail=url=>statisticsUrl(url)&&url.searchParams.get('date_from')==='2020-02-01';
  await page.route(fail,route=>route.fulfill({status:503,contentType:'application/json',body:'{"error":"V32.7 synthetic request failure"}'}));
  const saved=await kpis.innerText();
  await date.fill('2020-02-01');await submit.click();
  const notice=page.locator('#queueStatisticsNotice');
  await notice.getByText('Статистика тимчасово недоступна.',{exact:true}).waitFor();
  assert(await submit.isEnabled());
  assert.equal(await kpis.innerText(),saved);
  const retry=notice.getByRole('button');
  await retry.waitFor({state:'visible'});
  await page.unroute(fail);
  const [retried]=await Promise.all([
    page.waitForResponse(response=>fail(new URL(response.url()))&&response.ok()),retry.click()
  ]);
  assert.equal(new URL(retried.url()).searchParams.get('date_from'),'2020-02-01');
  await notice.waitFor({state:'hidden'});
  await date.fill(initialDate);await submit.click();
  await page.locator('#queueStatisticsLoading').waitFor({state:'hidden'});
  await assertTheme(page,theme,'After V32.7 winter and Work Queue checks');
  console.log(theme+' V32.7 background, winter motion, stable drawer, table and loading PASS');
}

async function verifyV327CounterNavigation(page, theme, evidenceDir) {
  const tabs=[
    {id:'requestsNav',view:'requestsView',path:'/api/violation-reports',search:'#requestsSearch',count:4,
      ordinary:{response_expired:'',authority_code:''},filtered:{response_expired:'1',authority_code:'40996564'}},
    {id:'operationalTasksNav',view:'operationalTasksView',path:'/api/operational-tasks',search:'#operationalTaskSearch',count:24,
      ordinary:{status_group:'active'},filtered:{status_group:'needs_action'}},
  ];
  const badges=new Map(tabs.map(tab=>[tab.path+'/summary',tab.count]));
  const summary=url=>badges.has(url.pathname);
  const counters=route=>route.fulfill({json:{count:badges.get(new URL(route.request().url()).pathname)}});
  const badge=tab=>page.locator(`#${tab.id} .action-count-badge`);
  const waitForBadges=()=>page.waitForFunction(expected=>{
    if(expected.every(([id,count])=>{
      const node=document.querySelector(`#${id} .action-count-badge`);
      return node&&(count?node.textContent===String(count)&&!node.hidden:node.hidden);
    }))return true;
    window.dispatchEvent(new Event('focus'));
  },tabs.map(tab=>[tab.id,badges.get(tab.path+'/summary')]),{polling:100});
  async function open(tab, target, expected) {
    const [response]=await Promise.all([
      page.waitForResponse(result=>result.request().method()==='GET'&&new URL(result.url()).pathname===tab.path),
      target.click(),
    ]);
    assert(response.ok(),`${tab.id}: HTTP ${response.status()}`);
    await page.locator(`#${tab.view}`).waitFor();
    const query=new URL(response.url()).searchParams;
    for(const [name,value] of Object.entries(expected))assert.equal(query.get(name),value,`${tab.id}: ${name}`);
    return Object.fromEntries(query);
  }

  async function verifyCards(tab, zero) {
    const isRequests=tab.id==='requestsNav';
    const reportFixture=url=>isRequests&&url.pathname===tab.path;
    const reports=route=>route.fulfill({json:{items:[],statuses:['pending','satisfied','declined'],
      reasons:['card-check'],authorities:[{authority_code:'99999999',authority_name:'Test authority',count:1}]}});
    if(isRequests)await page.route(reportFixture,reports);
    try{
      await open(tab,badge(tab),tab.filtered);
      if(isRequests)await page.locator('#requestsStatus option[value="satisfied"]').waitFor({state:'attached'});
      if(zero){
        badges.set(tab.path+'/summary',0);
        await waitForBadges();
      }
      const filters=isRequests?{requestsSearch:'card-search',requestsReason:'card-check',requestsDateFrom:'2026-11-01'}:
        {operationalTaskSearch:'card-search',operationalTaskType:'amcu_exclusion',operationalTaskDateFrom:'2026-11-01'};
      await page.evaluate(values=>{
        for(const [id,value] of Object.entries(values))document.getElementById(id).value=value;
      },filters);
      const common={search:'card-search',date_from:'2026-11-01'};
      const statuses=zero?['declined','satisfied','pending']:['satisfied','declined','pending'];
      const steps=isRequests?[
        ...statuses.map(status=>[`#requestQuickFilters [data-status="${status}"]`,{status,authority_code:''}]),
        ['#requestAuthorityCards [data-authority-code="99999999"]',{status:'pending',authority_code:'99999999'}],
      ]:[
        ['#operationalTaskKpis [data-task-kpi="awaiting_response"]',{status_group:'awaiting_response'}],
        ['#operationalTaskKpis [data-task-kpi="completed"]',{status_group:'completed'}],
        ['#operationalTaskKpis [data-task-kpi="needs_action"]',{status_group:'needs_action'}],
      ];
      for(const [selector,expected] of steps){
        const query=await open(tab,page.locator(selector),{...common,...expected,
          ...(isRequests?{response_expired:'',reason:'card-check'}:{type:'amcu_exclusion'})});
        console.log(JSON.stringify({check:'V32.7 card replaces counter filter',theme,tab:tab.id,zero,selector,query}));
      }
    }finally{
      if(isRequests)await page.unroute(reportFixture,reports);
      badges.set(tab.path+'/summary',tab.count);
      await waitForBadges();
    }
  }

  await page.route(summary,counters);
  try{
    await waitForBadges();
    for(const season of [true,false]){
      await setWinterAppearance(page,theme,season);
      for(const mode of ['icon','text','icon-text']){
        await page.evaluate(({ids,mode})=>pqmRenderNavigation(Object.fromEntries(ids.map(id=>[
          id,{displayMode:mode,iconKey:'requests'}
        ]))),{ids:tabs.map(tab=>tab.id),mode});
        await waitForBadges();
        for(const tab of tabs){
          const button=page.locator(`#${tab.id}`);
          const icon=button.locator('svg');
          const title=mode==='icon-text'?button.locator('span').first():button;
          const main=mode==='icon'?icon:title;
          await page.locator('#applicationsNav').click();
          await page.locator(tab.search).evaluate(node=>{node.value='manual-filter'});
          await open(tab,main,{...tab.ordinary,search:'manual-filter'});
          await open(tab,badge(tab),{...tab.filtered,search:''});
          await page.locator(tab.search).evaluate(node=>{node.value='after-counter'});
          await open(tab,mode==='icon-text'?icon:main,{...tab.ordinary,search:'after-counter'});
          if(evidenceDir&&mode!=='text')await page.screenshot({path:path.join(evidenceDir,
            `${theme}-${season?'winter':'plain'}-${mode}-${tab.id}.png`)});
          console.log(JSON.stringify({check:'V32.7 counter navigation',theme,season,mode,tab:tab.id,
            ordinary:tab.ordinary,counter:tab.filtered,reset:tab.ordinary,manualSearch:'preserved'}));
        }
      }
      await assertTheme(page,theme,`After counter navigation with winter ${season?'on':'off'}`);
    }
    for(const tab of tabs)for(const zero of [false,true])await verifyCards(tab,zero);
    for(const tab of tabs)await open(tab,badge(tab),tab.filtered);
    for(const tab of tabs)badges.set(tab.path+'/summary',0);
    await page.evaluate(()=>window.dispatchEvent(new Event('focus')));
    await waitForBadges();
    for(const tab of tabs)await open(tab,page.locator(`#${tab.id} svg`),tab.ordinary);
    await assertTheme(page,theme,'After counter navigation and filter resets');
    console.log(`${theme} V32.7 counter navigation PASS; reset also works after both counters become zero`);
  }finally{await page.unroute(summary,counters)}
  await verifyV327TaskTypeCards(page,theme,evidenceDir);
}

async function verifyV327TaskTypeCards(page, theme, evidenceDir) {
  const types=['nazk_check','amcu_exclusion','warning_block','termination_exclusion'];
  const view=page.locator('#operationalTasksView');
  const badge=page.locator('#operationalTasksNav .action-count-badge');
  const status=page.locator('#operationalTaskStatus');
  const typeCard=type=>view.locator(`#operationalTaskTypes button[data-task-type="${type}"]`);
  const statusCard=group=>view.locator(`#operationalTaskKpis [data-task-kpi="${group}"]`);
  const list=url=>url.pathname==='/api/operational-tasks';
  const summary=url=>url.pathname==='/api/operational-tasks/summary';
  const independent={search:'task-type-search',officer:'task-type-officer',date_from:'2026-11-01',
    sort:'latest_basis_date',direction:'desc'};
  let count=24;
  const counts=route=>route.fulfill({json:{count}});
  const tasks=route=>route.fulfill({json:{items:[],status_group:new URL(route.request().url()).searchParams.get('status_group'),
    type_counts:Object.fromEntries(types.map(type=>[type,1]))}});

  async function get(action,expected,label) {
    const [response]=await Promise.all([
      page.waitForResponse(result=>result.request().method()==='GET'&&list(new URL(result.url()))),action(),
    ]);
    assert(response.ok(),`${label}: HTTP ${response.status()}`);
    const query=Object.fromEntries(new URL(response.url()).searchParams);
    for(const [name,value] of Object.entries(expected))assert.equal(query[name],value,`${label}: ${name}`);
    return query;
  }
  async function waitForBadge() {
    await page.waitForFunction(expected=>{
      const node=document.querySelector('#operationalTasksNav .action-count-badge');
      if(node&&node.hidden===(expected===0)&&node.textContent===(expected?String(expected):''))return true;
      window.dispatchEvent(new Event('focus'));
    },count,{polling:100});
  }
  const cases=[
    ['counter','active'],['manual-needs-action','needs_action'],['manual-completed','completed'],
    ['status-card-needs-action','needs_action'],['status-card-awaiting-response','awaiting_response'],
  ];
  await page.route(list,tasks);
  await page.route(summary,counts);
  try{
    await assertTheme(page,theme,'Before task type cards');
    await waitForBadge();
    await get(()=>badge.click(),{status_group:'needs_action'},'initial badge');
    await get(()=>view.locator('#operationalBasisSort').click(),{direction:'desc'},'independent sort');
    for(const zero of [false,true])for(const [source,group] of cases)for(const type of types){
      count=24;
      await waitForBadge();
      await get(()=>badge.click(),{status_group:'needs_action',type:''},'badge applies needs_action');
      if(zero){count=0;await waitForBadge()}
      if(source.startsWith('manual')){
        await get(()=>status.selectOption('completed'),{status_group:'completed'},'manual status');
        if(group==='needs_action')await get(()=>status.selectOption(group),{status_group:group},'manual needs_action');
      }else if(source.startsWith('status-card')){
        await get(()=>statusCard(group).click(),{status_group:group},'status card');
      }
      await view.locator('#operationalTaskOfficer').evaluate((select,value)=>{
        if(![...select.options].some(option=>option.value===value))select.add(new Option('Fixture officer',value));
      },independent.officer);
      await get(()=>view.locator('#operationalTaskOfficer').selectOption(independent.officer),{officer:independent.officer},'manual officer');
      await get(()=>view.locator('#operationalTaskDateFrom').fill(independent.date_from),{date_from:independent.date_from},'manual date');
      await get(()=>view.locator('#operationalTaskSearch').fill(independent.search),{search:independent.search},'manual search');
      const label=`${theme}/${zero?'hidden':'visible'}/${source}/${type}`;
      const query=await get(()=>typeCard(type).click(),{...independent,type,status_group:group},label);
      await page.waitForFunction(value=>document.querySelector(`#operationalTaskTypes button[data-task-type="${value}"]`)?.getAttribute('aria-pressed')==='true',type);
      assert.equal(await status.inputValue(),group,label);
      const toggle=await get(()=>typeCard(type).click(),{...independent,type:'',status_group:group},`${label}/toggle`);
      await page.waitForFunction(value=>document.querySelector(`#operationalTaskTypes button[data-task-type="${value}"]`)?.getAttribute('aria-pressed')==='false',type);
      console.log(JSON.stringify({check:'V32.7 task type card',theme,zero,source,type,query,toggle}));
      if(evidenceDir&&type==='nazk_check'&&source==='counter')await page.screenshot({path:path.join(evidenceDir,`${theme}-type-card-${zero?'hidden':'visible'}.png`)});
    }
    await assertTheme(page,theme,'After task type cards');
  }finally{
    await page.unroute(list,tasks);
    await page.unroute(summary,counts);
  }
}

module.exports={verifyV327Ui,verifyV327CounterNavigation,verifyV327TaskTypeCards};
