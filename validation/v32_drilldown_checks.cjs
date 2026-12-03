const assert = require('node:assert/strict');

const start='2026-11-25', end='2026-11-26';
const rows=[
  {id:'legal',date:start,status:'pending',entity_type:'legal_entity',review_officer:'УО Розгляд',protocol_officer:'Олена  Тест',category:'Паритет А',dk_code:'12345678-9'},
  {id:'manual',date:start,status:'active',entity_type:'individual_entrepreneur',review_officer:'УО Розгляд',protocol_officer:'Олена  Тест',category:'Паритет А',dk_code:'12345678-9'},
  {id:'old-status',date:start,status:'withdrawn',entity_type:'legal_entity',review_officer:'__unassigned__',protocol_officer:'__unassigned__',category:'Паритет А',dk_code:'12345678-9'},
  {id:'fop',date:end,status:'unsuccessful',entity_type:'individual_entrepreneur',review_officer:'УО Розгляд',protocol_officer:'Олена Тест',category:'Паритет Б',dk_code:'98765432-1'},
  {id:'unknown',date:end,status:'pending',entity_type:'unknown',review_officer:'__unassigned__',protocol_officer:'оЛена тест',category:'Паритет Б',dk_code:'98765432-1'},
  {id:'foreign',date:end,status:'active',entity_type:'foreign_legal_entity',review_officer:'Інша УО',protocol_officer:'Віра  Архів',category:'Паритет Б',dk_code:'98765432-1'},
];
const ids = items => items.map(row=>row.id).sort();
const params = response => new URL(response.url()).searchParams;
const isRegistry = response => new URL(response.url()).pathname==='/api/applications'&&response.ok();
const isStats = response => params(response).get('summary')==='application-statistics'&&response.ok();
const dimensionValue = value => value==='Не визначено'?'__unassigned__':value;

async function get(page,path,query) {
  return page.evaluate(async url=>{
    const response=await fetch(url);
    if(!response.ok)throw new Error(`${response.status} ${url}`);
    return response.json();
  },path+'?'+query);
}

async function verifyDrilldowns(page, theme, roster) {
  const visits=[];
  async function open(action, expected, label, check=()=>{}) {
    const [response]=await Promise.all([page.waitForResponse(isRegistry),action()]);
    const query=params(response);
    if(typeof expected==='function')expected=expected(query);
    expected=[...expected].sort();
    assert.deepEqual(ids((await response.json()).items),expected,label+' Registry data');
    await page.waitForFunction(expected=>{
      const ids=[...document.querySelectorAll('#applicationsTable tbody tr[data-id]')].map(row=>row.dataset.id).sort();
      return JSON.stringify(ids)===JSON.stringify(expected);
    },expected);
    const [selection,kpi]=await Promise.all([get(page,'/api/applications/selection',query),get(page,'/api/stats',query)]);
    assert.deepEqual(ids(selection.items),expected,label+' full selection');
    assert.equal(kpi.applications,expected.length,label+' Registry KPI');
    check(query);
    visits.push({label,ids:expected,query:Object.fromEntries([...query].filter(([,v])=>v))});
    await page.locator('#workQueueNav').click();
    await page.locator('#queueStatisticsKpis').waitFor();
  }

  await page.locator('#queueProtocolFrom').fill(start);
  await page.locator('#queueProtocolTo').fill(end);
  await Promise.all([page.waitForResponse(response=>response.url().includes('/api/uo-work-queue?')&&!params(response).has('summary')&&response.ok()),
    page.locator('#queueProtocolApply').click()]);
  const firstKey='id:'+roster['Олена  Тест'], secondKey='id:'+roster['Олена Тест'];
  const protocol = key => page.locator(`#queueProtocolOfficerCards [data-protocol-card-key="${key}"]`);
  await protocol(firstKey).locator('[data-progress-percent]').getByText('50%',{exact:true}).waitFor();
  await page.locator('#queueProtocolTo').fill('2026-11-28');
  await open(()=>protocol(firstKey).locator('[data-protocol-main]').click(),['legal','manual'],'protocol card, applied period',
    query=>assert.equal(query.get('date_to'),end));
  await open(()=>protocol(firstKey).locator('[data-protocol-pending]').click(),['legal'],'protocol card, unreviewed',
    query=>assert.equal(query.get('protocol_decision'),'__empty__'));
  await open(()=>protocol(secondKey).locator('[data-protocol-main]').click(),['fop'],'protocol card, inactive roster entry');
  await open(()=>protocol('ambiguous:оЛена тест').locator('[data-protocol-main]').click(),['unknown'],'protocol card, unresolved ambiguity');
  await open(()=>page.locator(`#queueQualificationCards [data-protocol-card-key="${firstKey}"]`).click(),['current'],
    'current officer card',query=>assert.equal(query.get('queue_current'),'1'));
  await open(()=>page.locator('#queueCategoryCards [data-qualification-category="Паритет А"]').click(),['current'],'current category card');

  await page.locator('#queueStatisticsFrom').fill(start);
  await page.locator('#queueStatisticsTo').fill(end);
  await Promise.all([page.waitForResponse(response=>isStats(response)&&params(response).get('date_from')===start),
    page.locator('#queueStatisticsSearch').click()]);
  const kpis=page.locator('#queueStatisticsKpis button[data-statistics-action]');
  const statuses=['','active','unsuccessful','pending'];
  for(const [index,status] of statuses.entries()){
    await open(()=>kpis.nth(index).click(),ids(status?rows.filter(row=>row.status===status):rows),'KPI '+(status||'all'));
  }

  const group=page.locator('#queueStatisticsGroup');
  for(const field of ['review_officer','protocol_officer']){
    await group.selectOption(field);
    const table=page.locator('#queueStatisticsRows tr');
    const count=await table.count();
    assert.equal(count,new Set(rows.map(row=>row[field])).size);
    for(let index=0;index<count;index++){
      await open(()=>table.nth(index).locator('td').first().getByRole('button').click(),query=>{
        const key=dimensionValue(query.get(field));
        assert(key);
        return ids(rows.filter(row=>row[field]===key));
      },'officer table '+field+' '+index);
    }
  }
  for(const field of ['category','dk_code','entity_type','review_officer','protocol_officer']){
    await page.locator('#queueDistributionGroup').selectOption(field);
    const buttons=page.locator('#queueDistributionRows button');
    const count=await buttons.count();
    assert.equal(count,new Set(rows.map(row=>row[field])).size);
    for(let index=0;index<count;index++){
      await open(()=>buttons.nth(index).click(),query=>{
        const key=dimensionValue(query.get(field));
        assert(key);
        return ids(rows.filter(row=>row[field]===key));
      },'distribution '+field+' '+index);
    }
  }

  const chart=page.locator('#queueStatisticsTrendSvg');
  for(const granularity of ['day','week','month','year']){
    await page.locator(`[data-trend-granularity="${granularity}"]`).click();
    await open(()=>chart.press('Enter'),ids(granularity==='day'?rows.filter(row=>row.date===start):rows),
      'chart '+granularity,query=>{
        assert.equal(query.get('date_from'),start);
        assert.equal(query.get('date_to'),granularity==='day'?start:end);
      });
  }
  await page.locator('[data-trend-granularity="day"]').click();
  for(const field of ['submitted','unsuccessful']){
    const toggle=page.locator(`button[data-trend-series="${field}"]`);
    if(await toggle.getAttribute('aria-pressed')==='true')await toggle.click();
  }
  await chart.scrollIntoViewIfNeeded();
  const box=await chart.boundingBox();
  await page.mouse.move(box.x+box.width*874/900,box.y+box.height/2);
  const point=await chart.locator('[data-trend-point-series="active"]').boundingBox();
  await open(()=>page.mouse.click(point.x+point.width/2,point.y+point.height/2),['foreign'],'chart active series',
    query=>assert.equal(query.get('status'),'Допущено'));

  const panel=page.locator('#queueStatisticsFilterPanel');
  await page.locator('#queueStatisticsFilterToggle').click();
  const typeSection=panel.locator('[data-statistics-filter-section="supplier_type"]');
  await typeSection.locator('.queue-statistics-section-toggle').click();
  await typeSection.locator('select').selectOption('individual_entrepreneur');
  await page.locator('#queueStatisticsFilterClose').click();
  await open(()=>kpis.first().click(),ids(rows),'draft type excluded from drill-down',query=>assert(!query.get('entity_type')));
  await page.locator('#queueStatisticsFilterToggle').click();
  const catSection=panel.locator('[data-statistics-filter-section="category"]');
  await catSection.locator('.queue-statistics-section-toggle').click();
  await catSection.locator('select').selectOption('Паритет А');
  await Promise.all([page.waitForResponse(response=>isStats(response)&&params(response).get('entity_type')==='individual_entrepreneur'
    &&params(response).get('category')==='Паритет А'),page.locator('#queueStatisticsFilterApply').click()]);
  await open(()=>kpis.nth(1).click(),['manual'],'combined applied category, effective type and active status',query=>{
    assert.equal(query.get('category'),'Паритет А');
    assert.equal(query.get('entity_type'),'individual_entrepreneur');
    assert.equal(query.get('status'),'Допущено');
  });

  const statusScopes=[
    [{},rows],
    [{actual_status:'1'},rows.filter(row=>row.status!=='withdrawn')],
    [{actual_status:'1',entity_type:'legal_entity'},rows.filter(row=>row.id==='legal')],
    [{actual_status:'1',entity_type:'individual_entrepreneur',status:'active'},rows.filter(row=>row.id==='manual')],
    [{actual_status:'1',entity_type:'unknown',status:'pending'},rows.filter(row=>row.id==='unknown')],
    [{actual_status:'1',entity_type:'foreign_legal_entity',status:'active'},rows.filter(row=>row.id==='foreign')],
  ];
  for(const [scope,expected] of statusScopes){
    const query=new URLSearchParams({date_from:start,date_to:end,...scope});
    assert.deepEqual(ids((await get(page,'/api/applications',query)).items),ids(expected));
    assert.deepEqual(ids((await get(page,'/api/applications/selection',query)).items),ids(expected));
    assert.equal((await get(page,'/api/stats',query)).applications,expected.length);
    const report=await get(page,'/api/uo-work-queue',new URLSearchParams([...query,['summary','application-statistics']]));
    assert.equal(report.totals.total,expected.length);
    assert.equal(report.diagnostics.unknown_status,expected.some(row=>row.status==='withdrawn')?1:0);
  }
  console.log(JSON.stringify({theme,drilldowns:visits,statusScopes:statusScopes.map(([scope,expected])=>({scope,ids:ids(expected)}))}));
}

module.exports = { verifyDrilldowns };
