'use strict';
const assert = require('node:assert/strict');
const {chromium} = require('playwright');
const {spawn} = require('node:child_process');
const fs = require('node:fs');
const {once} = require('node:events');
const path = require('node:path');
const {createInterface} = require('node:readline');
const {randomUUID} = require('node:crypto');
const day = '2026-12-04';
const fixture = path.join(__dirname, 'protocol-transition-fixture.py');
const officers = ['прикладова','тестувальна','випробувальна','контрольна','перевіряльна','прикладна','не визначено'];
const endpoint = (page, pathname, condition) => page.waitForResponse(response => {
  const url = new URL(response.url());
  return url.pathname === pathname && condition(url.searchParams);
});
const queue = (page, summary, params = () => true) =>
  endpoint(page, '/api/uo-work-queue', q => (q.get('summary') || '') === summary && params(q));
async function enterQueue(page) {
  await page.locator('#workQueueNav').click();
  await page.locator('#workQueueView').waitFor();
  await page.waitForFunction(() => [...document.querySelectorAll('#queueProtocolOfficerCards [data-protocol-pending]')]
     .filter(node => !node.disabled && node.getAttribute('aria-disabled') !== 'true').length === 7);
}
async function visit(page, card, key, isPending) {
  const [response] = await Promise.all([
    endpoint(page, '/api/applications', q =>
      q.get('protocol_card_officer_key') === key && (q.get('protocol_decision') || '') === (isPending ? '__empty__' : '')),
    card.locator(isPending ? '[data-protocol-pending]' : '.protocol-officer-main').click()
  ]);
  assert.equal(response.status(), 200);
  await page.locator('#applicationsView').waitFor();
  const q = new URL(response.url()).searchParams;
  const data = await response.json();
  const filters = await page.evaluate(() => {
    const by = id => document.getElementById(id);
    const select = id => {
      const node = by(id);
      return {text:node.selectedOptions[0]?.textContent, value:node.value, active:node.classList.contains('filter-active')};
    };
    return {
      scope:by('applicationOfficerFilter').closest('section').querySelector('.filter-accordion-title').textContent,
      scopeVisible:!by('applicationOfficerFilter').closest('section').hidden,
      followsSave:!!by('queueRegistryScope'),
      officer: select('applicationOfficerFilter'), decision: select('protocolDecisionFilter'),
      dates:[by('dateFromFilter').value, by('dateToFilter').value],
      datesActive:['dateFromFilter','dateToFilter'].every(id=>by(id).classList.contains('filter-active')),
      panelSummary:by('applicationFiltersSummary').textContent.trim()
    };
  });
  return {q:Object.fromEntries([...q].filter(([,v])=>v)), ids:data.items.map(row => row.id).sort(), total:data.total, filters, url:response.url()};
}



async function holdStaleReads(page, key, id) {
  const kinds=['registry','operational','progress'], captured=new Map();
  let ready,release;
  const all=new Promise(resolve=>ready=resolve), held=new Map();
  const match=url=>['/api/applications','/api/uo-work-queue'].includes(url.pathname);
  const handler=async route=>{
    const {pathname,searchParams}=new URL(route.request().url()), summary=searchParams.get('summary');
    const kind=pathname==='/api/applications'?(searchParams.get('protocol_card_officer_key')===key?'registry':null):
      summary==='review-progress'?'progress':!summary?'operational':null;
    if(route.request().method()!=='GET'||!kind||captured.has(kind))return route.fallback();
    captured.set(kind,null);
    const response=await route.fetch();
    captured.set(kind,await response.json());
    const responseGate=new Promise(resolve=>release=resolve);
    let finish;
    const complete=new Promise(resolve=>finish=resolve);
    held.set(kind,{release,complete});
    if(kinds.every(x=>captured.get(x)))ready();
    await responseGate;
    try {await route.fulfill({response})} finally{finish()}
  };
  await page.route(match,handler);
  await page.evaluate(()=>{void loadRows();void loadWorkQueue();void window.refreshQueueProtocolProgress({force:true});});
  await Promise.race([all,new Promise((_,reject)=>setTimeout(()=>reject(Error('Missing snapshots: '+[...captured.keys()])),12000).unref())]);
  assert(captured.get('registry').items.some(row=>row.id===id));
  assert.equal(captured.get('operational').qualification_summary.protocol.total,21);
  assert.equal(captured.get('progress').items.find(row=>row.protocol_card_officer_key===key).pending,1);
  return async names=>{
    const released=names.map(name=>held.get(name));
    released.forEach(item=>item.release());
    await Promise.all(released.map(item=>item.complete));
    names.forEach(name=>held.delete(name));
    if(!held.size)await page.unroute(match,handler);
    await page.evaluate(()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve))));
    return names;
  };
}
async function checkRejectedEdit(page, editable, name, id) {
  const text=await editable.textContent();
  const filters=await page.evaluate(()=>currentFilterParams());
  const urlMatch=url=>url.pathname==='/api/applications/'+id;
  const reject=route=>{
    if(route.request().method()!=='PATCH')return route.fallback();
    return route.continue({postData:JSON.stringify({...route.request().postDataJSON(),protocol_officer:'Неіснуюча ТЕСТОВА'})});
  };
  await editable.dblclick();
  const select=editable.locator('select');
  const option=await select.locator('option').evaluateAll((items,wanted)=>items.find(x=>x.value.toLocaleLowerCase('uk')===wanted.toLocaleLowerCase('uk')).value,name);
  await page.route(urlMatch,reject);
  const [response]=await Promise.all([page.waitForResponse(resp=>urlMatch(new URL(resp.url()))&&resp.request().method()==='PATCH'),select.selectOption(option)]);
  assert.equal(response.status(),400);
  assert.match((await response.json()).error,/Невідома або неоднозначна відповідальна особа/);
  await page.unroute(urlMatch,reject);
  await select.waitFor({state:'detached'});
  assert.equal(await editable.textContent(),text);
  assert.deepEqual(await page.evaluate(()=>currentFilterParams()),filters);
  console.log('SERVER_REJECTION_PRESERVES_UI');
}
async function testReassignment(page) {
  const groups=await page.locator('#queueProtocolOfficerCards [data-protocol-officer]').evaluateAll(cards=>
    cards.map(card=>({key:card.dataset.protocolCardKey,person:card.dataset.protocolOfficer})));
  const named=surname=>groups.find(item=>item.person.toLocaleLowerCase('uk').includes(surname));
  const from=named('прикладова'), to=named('тестувальна'), unassigned=groups.find(item=>item.key==='unassigned');
  const signedName = group => group.person;
  const result=[];
  const cardFor=key=>page.locator('#queueProtocolOfficerCards [data-protocol-card-key='+JSON.stringify(key)+']');
  const dom=()=>page.evaluate(()=>{
    const total=Number(document.getElementById('queueProtocolTotal').textContent.replace(/\s/g,''));
    const groups=Object.fromEntries([...document.querySelectorAll('#queueProtocolOfficerCards [data-protocol-card-key]')].map(card=>[
      card.dataset.protocolCardKey, {total:Number(card.querySelector('.protocol-officer-main strong').textContent),
        pending:Number(card.querySelector('[data-protocol-pending]').textContent),
        percent:card.querySelector('[data-progress-percent]').textContent}]));
    return {total,groups};
  });
  const direct=(left,right,id)=>page.evaluate(async ({left,right,day,id})=>{
    async function json(path,params){
      const response=await fetch(path+'?'+new URLSearchParams(params));
      if(!response.ok)throw new Error(path+' HTTP '+response.status);
      return response.json();
    }
    const dates={date_from:day,date_to:day};
    const [reg,queue,progress,...items]=await Promise.all([
      json('/api/applications',{submission_id:id}),
      json('/api/uo-work-queue',{protocol_from:day,protocol_to:day}),
      json('/api/uo-work-queue',{summary:'review-progress',group_by:'protocol_officer',...dates}),
      ...[left,right].flatMap(key=>['','__empty__'].map(decision=>json('/api/applications',{...dates,protocol_card_officer_key:key,protocol_decision:decision})))
    ]);
    return {row:reg.items[0],total:queue.qualification_summary.protocol.total,
      groups:Object.fromEntries(progress.items.map(row=>[row.protocol_card_officer_key,
          {total:row.total,pending:row.pending,percent:Math.round(row.reviewed/row.total*100)+'%'}])),
      ids:items.map(payload=>payload.items.map(row=>row.id).sort())};
  },{left:left.key,right:right.key,day,id});
  for(const [scenario,left,right,id,assign] of [
    ['між двома УО',from,to,'queue-0-pending',true],
    ['із групи «Не призначено»',unassigned,from,'queue-6-pending',true],
    ['зняття призначення',from,unassigned,'queue-6-pending',false],
  ]){
    const card=cardFor(left.key);
    const pre=await direct(left,right,id);
    await visit(page,card,left.key,true);
    await page.evaluate(()=>{
      const column=profile().columns.find(item=>item.key==='protocolOfficer');
      if(column){column.visible=true;render()}
    });
    const row=page.locator('#applicationsTable tr[data-id='+JSON.stringify(id)+']');
    const editable=row.locator('td[data-key="protocolOfficer"]');
    if(id==='queue-0-pending'){
      await checkRejectedEdit(page,editable,right.person,id);
      assert.deepEqual(await direct(left,right,id),pre);
    }
    let releaseStale;
    const unchangedQueries=await page.evaluate(()=>currentFilterParams());
    await editable.dblclick();
    const select=editable.locator('select');
    await select.waitFor();
    const native=await select.locator('option').evaluateAll((options,name)=>{
      if(!name)return '';
      return options.find(option=>option.value.toLocaleLowerCase('uk')===name.toLocaleLowerCase('uk'))?.value;
    },assign?signedName(right):'');
    assert.notEqual(native,undefined);
    const patchUrl=url=>url.pathname==='/api/applications/'+id;
    const delayWrite=async route=>{
      if(route.request().method()!=='PATCH')return route.fallback();
      releaseStale=await holdStaleReads(page,left.key,id);
      await route.continue();
    };
    if(id==='queue-0-pending')await page.route(patchUrl,delayWrite);
    const [patch]=await Promise.all([page.waitForResponse(resp=>
      new URL(resp.url()).pathname==='/api/applications/'+id&&resp.request().method()==='PATCH'),select.selectOption(native)]);
    if(id==='queue-0-pending')await page.unroute(patchUrl,delayWrite);
    assert.equal(patch.status(),200,await patch.text());
    const body=patch.request().postDataJSON();
    assert.equal(body.protocol_officer,native);
    assert.deepEqual(Object.keys(body).sort(),['protocol_officer','role','user']);
    await page.waitForFunction(()=>!document.getElementById('saveState').classList.contains('saving'));
    assert.equal(await row.isVisible(),false);
    assert.deepEqual(await page.evaluate(()=>currentFilterParams()),unchangedQueries);
    const staleIgnored=releaseStale?await releaseStale(['registry']):[];
    assert.equal(await row.count(),0);
    const oldRegistryDisplaysMovedRow=false;
    const oldRegistryScope=await page.evaluate(()=>currentFilterParams().protocol_card_officer_key);
    const after=await direct(left,right,id);
    assert.equal(after.total,21);
    assert.equal(after.total,pre.total);
    assert.equal(after.row.protocol_officer,native);
    assert.equal(after.row.effective_protocol_officer,assign?signedName(right):'Не визначено');
    assert.equal(after.row.protocol_card_officer_key,right.key);
    assert.equal(after.row.protocol_officer_source,assign?'manual':'undefined');
    assert.equal(after.row.id,id);
    assert(!after.ids[0].includes(id)&&!after.ids[1].includes(id));
    assert(after.ids[2].includes(id)&&after.ids[3].includes(id));
    for(const [key,mult] of [[left.key,-1],[right.key,1]]){
      assert.equal(after.groups[key].total,pre.groups[key].total+mult);
      assert.equal(after.groups[key].pending,pre.groups[key].pending+mult);
      const group=after.groups[key];
      assert.equal(group.percent,Math.round((group.total-group.pending)/group.total*100)+'%');
    }
    const reassignmentFields=['updated_at','updated_by','protocol_officer',
      'effective_protocol_officer','protocol_card_officer_key','protocol_officer_source'];
    assert.deepEqual(Object.keys(after.row).sort(),Object.keys(pre.row).sort());
    const intactFields=Object.keys(pre.row).filter(key=>!reassignmentFields.includes(key));
    for(const field of intactFields)assert.deepEqual(after.row[field],pre.row[field],field);
    const queueLoads=[];
    const track=response=>{
      const url=new URL(response.url());
      if(url.pathname==='/api/uo-work-queue')queueLoads.push(url.searchParams.get('summary')||'operational');
    };
    page.on('response',track);
    await Promise.all([
      queue(page,'',q=>q.get('protocol_from')===day&&q.get('protocol_to')===day),
      queue(page,'review-progress',q=>q.get('date_from')===day&&q.get('date_to')===day),
      page.locator('#pqmBack').click()
    ]);
    await page.waitForFunction(()=>document.querySelector('#workQueueView').hidden===false&&
      [...document.querySelectorAll('#queueProtocolOfficerCards [data-protocol-progress]')].every(slot=>slot.getAttribute('aria-label')?.includes('розглянуто')||slot.getAttribute('aria-label')?.includes('Розглянуто')));
    const visible=await dom();
    page.off('response',track);
    assert.deepEqual(visible,{total:after.total,groups:after.groups});
    assert.equal(await page.locator('#queueProtocolFrom').inputValue(),day);
    assert.equal(await page.locator('#queueProtocolTo').inputValue(),day);
    if(releaseStale)staleIgnored.push(...await releaseStale(['operational','progress']));
    assert.deepEqual(await dom(),visible);
    const clickIDs={};
    for(const group of [left,right]){
      for(const pending of [false,true]){
        const button=cardFor(group.key).locator(pending?'[data-protocol-pending]':'.protocol-officer-main');
        const buttonDisabled=!(await button.isEnabled())||(await button.getAttribute('aria-disabled'))==='true';
        const expected=after.ids[[left.key,right.key].indexOf(group.key)*2+Number(pending)];
        if(buttonDisabled){
          assert(pending);
          assert.deepEqual(expected,[]);
          clickIDs[group.key+':'+pending]={disabled:true,expected};
          continue;
        }
        const response=await visit(page,cardFor(group.key),group.key,pending);
        assert.deepEqual(response.ids,expected);
        clickIDs[group.key+':'+pending]={sameIDs:JSON.stringify(response.ids)===JSON.stringify(expected),actual:response.ids,expected};
        await Promise.all([queue(page,'',q=>q.get('protocol_from')===day),page.locator('#workQueueNav').click()]);
        await page.locator('#workQueueView').waitFor();
      }
    }
    result.push({scenario,id,oldKey:left.key,newKey:right.key,serverVerified:true,intactFields,oldRegistryDisplaysMovedRow,
      oldRegistryScope,queueLoads,staleIgnored,pre:{total:pre.total,groups:pre.groups},
      server:{total:after.total,groups:after.groups,ids:after.ids},visible,clickIDs});
    console.log('REASSIGN '+JSON.stringify(result.at(-1)));
  }
  const rejected=await page.evaluate(async id=>{
    const names=['Ірина КОЛІЗІЯ','Богдан НЕАКТИВНИЙ','Не визначено','НЕІСНУЮЧА ОСОБА'];
    const statuses=[];
    for(const protocol_officer of names){
      const response=await fetch('/api/applications/'+id,{method:'PATCH',headers:{'Content-Type':'application/json'},
        body:JSON.stringify({protocol_officer})});
      statuses.push(response.status);
    }
    return statuses;
  },'queue-6-pending');
  assert.deepEqual(rejected,[400,400,400,400]);
  assert.equal((await direct(from,unassigned,'queue-6-pending')).row.protocol_officer,'');
  console.log('UNKNOWN_INACTIVE_AMBIGUOUS_AND_RESERVED_REJECTED=4');
  fs.writeFileSync(path.join(__dirname,'artifacts','PQM-V32.8-Protocol-Reassignment.json'),JSON.stringify(result,null,2));
  return result;
}

async function run(browser, label) {
  const dataDir = path.join(__dirname, 'synthetic-data', randomUUID());
  const child = spawn(process.env.PQM_PYTHON, ['-B','-u',fixture,dataDir],
    {cwd:path.join(__dirname,label),stdio:['pipe','pipe','pipe']});
  child.stderr.pipe(fs.createWriteStream(path.join(__dirname,'reassignment-'+label+'-stderr.log')));
  const exit = once(child,'close');
  const context = await browser.newContext({viewport:{width:1536,height:790}, deviceScaleFactor:1.25, timezoneId:'Europe/Kyiv'});
  try {
    const config = await createInterface({input:child.stdout})[Symbol.asyncIterator]().next();
    assert(!config.done, label + ' fixture origin');
    const {origin,password} = JSON.parse(config.value);
    await context.route('**/*', route => new URL(route.request().url()).origin === origin ? route.continue() : route.abort());
    const page = await context.newPage();
    page.setDefaultTimeout(15000);
    await page.clock.setFixedTime(new Date('2026-12-05T23:00:00Z'));
    await page.goto(origin+'/?view=workQueue');
    await page.locator('#loginUsername').fill('fixture-admin');
    await page.locator('#loginPassword').fill(password);
    await page.locator('#loginForm button[type=submit]').click();
    await page.locator('#applicationShell').waitFor();
    if (!await page.locator('#workQueueView').isVisible()) await page.locator('#workQueueNav').click();
    await page.locator('#queueProtocolFrom').fill(day);
    await page.locator('#queueProtocolTo').fill(day);
    await Promise.all([
      queue(page,'',q=>q.get('protocol_from')===day),
      queue(page,'review-progress',q=>q.get('date_from')===day),
      page.locator('#queueProtocolApply').click()
    ]);
    await enterQueue(page);
    return await testReassignment(page);
  } finally {
    await context.close();
    child.stdin.end();
    const [exitCode]=await exit;
    assert.equal(exitCode,0);
  }
}
(async()=>{
  const browser = await chromium.launch({executablePath:process.env.PQM_CHROMIUM_EXECUTABLE});
  try {
    const results={};
    for (const [output, source] of [['candidate','candidate']]) {
      results[output]=await run(browser,source);
      fs.writeFileSync(path.join(__dirname,'reassignment-'+output+'.json'),JSON.stringify(results[output],null,2));
      console.log('PASS '+output+' '+results[output].length);
    }
    fs.writeFileSync(path.join(__dirname,'reassignment-diagnostic.json'),JSON.stringify(results,null,2));
    console.log('REASSIGN_DIAGNOSTIC '+results.candidate.length);
  } finally {await browser.close();}
})().catch(error=>{console.error(error);process.exitCode=1});
