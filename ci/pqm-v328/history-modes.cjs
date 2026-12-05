'use strict';

const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const os = require('node:os');
const {createRequire} = require('node:module');
const {chromium} = require('playwright');
const root = process.cwd();
const {withFixture} = require(path.join(root,'validation/production_supplier_classification_edr_browser.cjs'));

function historyScenario(file, nextFunction, scenario){
  const filename=path.join(root,'validation',file);
  const input=fs.readFileSync(filename,'utf8');
  const end=input.indexOf(nextFunction);
  assert(end>0);
  const compile=vm.compileFunction(input.slice(0,end)+'\nreturn '+scenario+';', ['require','__dirname','console'],{filename});
  return compile(createRequire(filename),path.dirname(filename),console);
}

async function checkModes(page){
  const cohort=['passport','same-digits','second-passport'];
  const cases=[
    [{code:'000001'},cohort],
    [{code:'РР000001'},cohort],
    [{code:'АА 000-001'},cohort],
    [{code:'000001',code_exact:'0'},cohort],
    [{code:'РР000001',code_exact:'1'},['passport']],
    [{code:'АА000001',code_exact:'1'},['second-passport']],
    [{code:'000001',code_exact:'1'},['same-digits']],
    [{code:'0001',code_exact:'1'},[]],
    [{code_exact:'1'},[]],
    [{search:'000001'},['legal',...cohort].sort()],
  ];
  for(const [query, expected] of cases){
    const result=await page.evaluate(async query=>{
      const response=await fetch('/api/application-history?'+new URLSearchParams(query));
      const data=await response.json();
      return {status:response.status,total:data.total,ids:data.items.map(row=>row.id).sort()};
    },query);
    assert.deepEqual(result,{status:200,total:expected.length,ids:expected},JSON.stringify(query));
    console.log('HISTORY_GET '+JSON.stringify({query,...result}));
  }
}

(async()=>{
  const browser=await chromium.launch({executablePath:process.env.PQM_CHROMIUM_EXECUTABLE});
  const tmp=fs.mkdtempSync(path.join(os.tmpdir(),'pqm-history-fixture-'));
  try{
    const accepted=historyScenario('v328_final_navigation_browser.cjs','const filter = {','fromRegistry');
    const unchanged=historyScenario('v328_addressed_browser.cjs','async function filters','identity');
    await withFixture(browser,root,path.join(tmp,'navigation'),'start-navigation',async page=>{
      await checkModes(page);
      await accepted(page);
    },{startModule:true});
    await withFixture(browser,root,path.join(tmp,'supplier'),'start-addressed',unchanged,{startModule:true});
    console.log('HISTORY_SUPPLIER_AND_DIRECT_GET=PASS');
  }finally{
    await browser.close();
    fs.rmSync(tmp,{recursive:true,force:true});
  }
})().catch(error=>{console.error(error);process.exitCode=1;});
