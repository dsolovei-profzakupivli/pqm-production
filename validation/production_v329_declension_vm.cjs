// Current seven-case editor adapter: real DOM event registration/dispatch.
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path'),vm=require('node:vm');
async function main(){
const root=path.resolve(__dirname,'..'),app=fs.readFileSync(path.join(root,'app.js'),'utf8'),modulesCss=fs.readFileSync(path.join(root,'modules.css'),'utf8');
const section=(source,from,to)=>{assert.ok(source.includes(from)&&source.includes(to),'actual section boundaries');return source.slice(source.indexOf(from),source.indexOf(to,source.indexOf(from)))};
const caseLabels=['genitive','dative','accusative'].map(value=>({dataset:{declensionCase:value},classList:{active:false,toggle(name,state){this.active=state}}}));
// Use real event registration/dispatch, not a no-op addEventListener shim.
function editorNode(){return Object.assign(new EventTarget(),{
  value:'',textContent:'',hidden:false,disabled:false,readOnly:false,open:false,
  showModal(){this.open=true},
  close(){this.open=false;this.dispatchEvent(new Event('close'))},
  focus(){this.focused=true}
})}
const editorNodes=new Map();
for(const id of ['declensionDialogTitle','declensionType','declensionOriginal','declensionGenitive','declensionDative','declensionAccusative','declensionComment','declensionInstrumental','declensionLocative','declensionVocative','declensionOtherCases','declensionDialogHint','declensionDialog','declensionSave','declensionAutoStatus','declensionGenerate'])editorNodes.set('#'+id,editorNode());
for(const value of ['genitive','dative','accusative'])editorNodes.set(`#declensionDialog [data-declension-case="${value}"] input`,editorNode());
const previewTimers=new Map(),previewRequests=[];
let nextPreviewTimer=0;
function schedulePreview(callback,delay){
  assert.equal(typeof callback,'function');assert.equal(delay,200,'input preview keeps its debounce contract');
  const id=++nextPreviewTimer;previewTimers.set(id,callback);return id;
}
function cancelPreview(id){previewTimers.delete(id)}
async function completePermissionPreviews(){
  for(const request of previewRequests.splice(0))request.resolve({forms:{}});
  await Promise.resolve();await Promise.resolve();
}
function requestPreview(url){
  const parsed=new URL(url,'http://sandbox-fixture.invalid');
  assert.equal(parsed.pathname,'/api/declension-overrides/preview');
  assert.deepEqual([...parsed.searchParams.keys()].sort(),['entity_type','original']);
  assert.ok(parsed.searchParams.get('original'));
  return new Promise((resolve,reject)=>previewRequests.push({url:parsed,resolve,reject}));
}
assert.match(app, /\bcurrentMe=null\b/, 'the real application initializes currentMe to null before authentication');
const caseContext=vm.createContext({
  $:selector=>editorNodes.get(selector),$$:()=>caseLabels,editingDeclensionId:null,currentMe:null,Set,Array,
  URLSearchParams,API:'/api',setTimeout:schedulePreview,clearTimeout:cancelPreview,requestData:requestPreview
});
const declensionInputDeclaration=app.match(/^const declensionInputs=.*;$/m);
assert.ok(declensionInputDeclaration,'use the actual product input mapping');
vm.runInContext(declensionInputDeclaration[0],caseContext);
vm.runInContext(section(app,'function openDeclensionEditor(','function declensionLookup('),caseContext);
for(const [required,expected] of [[['dative'],[false,true,false]],[['genitive'],[true,false,false]],[['genitive','dative'],[true,true,false]],[[],[false,false,false]]]){
  caseContext.openDeclensionEditor({entity_type:'legal_entity',original:'Тест'},required);
  assert.deepEqual(caseLabels.map(label=>label.classList.active),expected);
}
assert.equal(editorNodes.get('#declensionSave').hidden,true,'unknown pre-authentication user is read-only');
assert.equal(editorNodes.get('#declensionType').disabled,true,'unknown pre-authentication user cannot change the entity type');
for(const [role,canManage] of [['admin',true],['officer',true],['viewer',false]]){
  caseContext.currentMe={role,permissions:{'declension.manage':canManage}};
  caseContext.openDeclensionEditor({entity_type:'legal_entity',original:'Тест'});
  if(canManage)assert.equal(editorNodes.get('#declensionSave').disabled,true,`${role}: preview temporarily locks save`);
  await completePermissionPreviews();
  assert.equal(editorNodes.get('#declensionSave').hidden,!canManage,`${role}: save visibility follows declension.manage`);
  assert.equal(editorNodes.get('#declensionSave').disabled,!canManage,`${role}: save state follows declension.manage`);
  assert.equal(editorNodes.get('#declensionOriginal').readOnly,!canManage,`${role}: fields follow declension.manage`);
  assert.equal(editorNodes.get('#declensionType').disabled,!canManage,`${role}: entity type follows declension.manage`);
  assert.equal(editorNodes.get('#declensionDialogTitle').textContent,canManage?'Додати відмінювання':'Перегляд відмінювання',`${role}: editor mode follows declension.manage`);
}
caseContext.currentMe={role:'admin',permissions:{'declension.manage':true}};
caseContext.openDeclensionEditor({entity_type:'legal_entity',original:'Тест'},'',{readOnly:true});
assert.equal(editorNodes.get('#declensionSave').hidden,true,'explicit read-only context overrides manager permission');
caseContext.openDeclensionEditor({entity_type:'legal_entity',original:'Тест'},['genitive','accusative'],{subject_label:'Постачальник'});
assert.deepEqual(caseLabels.map(label=>label.hidden),[false,true,false]);
assert.match(modulesCss,/\.declension-form label\[hidden\]\{display:none\}/);
caseContext.openDeclensionEditor({entity_type:'legal_entity',original:'Тест'});
assert.deepEqual(caseLabels.map(label=>label.hidden),[false,false,false]);
async function checkDeclensionEventAdapter(){
  // Complete previews started by the unchanged permission/case assertions.
  for(const request of previewRequests.splice(0))request.resolve({forms:{}});
  await Promise.resolve();await Promise.resolve();
  assert.equal(previewTimers.size,0);
  const node=id=>editorNodes.get('#'+id);
  const sequence=()=>vm.runInContext('declensionPreviewSequence',caseContext);
  function input(id){
    const before=sequence();node(id).dispatchEvent(new Event('input'));
    assert.equal(sequence(),before+1,`${id}: exactly one actual input handler runs`);
  }
  function runDebounce(){
    assert.equal(previewTimers.size,1,'one pending preview after debounce');
    const [id,callback]=previewTimers.entries().next().value;previewTimers.delete(id);callback();
  }
  async function completePreview(request){
    assert.ok(request,'actual product callback must issue a preview request');
    const original=request.url.searchParams.get('original'),type=request.url.searchParams.get('entity_type');
    request.resolve({forms:{genitive:{status:'resolved',value:`auto-gen:${type}:${original}`},dative:{status:'resolved',value:`auto-dat:${type}:${original}`}}});
    await Promise.resolve();await Promise.resolve();
  }
  // EventTarget itself supports add/remove/dispatch: no silently ignored handler.
  const probe=editorNode();let calls=0;const listener=()=>calls++;
  probe.addEventListener('input',listener);probe.dispatchEvent(new Event('input'));
  probe.removeEventListener('input',listener);probe.dispatchEvent(new Event('input'));assert.equal(calls,1);

  caseContext.currentMe={role:'admin',permissions:{'declension.manage':true}};
  caseContext.openDeclensionEditor({entity_type:'legal_entity',original:'Initial'});
  assert.equal(node('declensionDialog').open,true);
  assert.equal(previewRequests.length,1,'opening an editable dialog requests a real preview');
  await completePreview(previewRequests.shift());
  assert.equal(node('declensionGenitive').value,'auto-gen:legal_entity:Initial');
  assert.equal(node('declensionDative').value,'auto-dat:legal_entity:Initial');
  assert.equal(node('declensionSave').disabled,false);

  node('declensionOriginal').value='Updated';input('declensionOriginal');
  assert.equal(previewRequests.length,0,'input must not skip debounce');runDebounce();
  assert.equal(previewRequests.length,1);
  assert.equal(previewRequests[0].url.searchParams.get('original'),'Updated');
  node('declensionGenitive').value='Manual form while preview is pending';
  await completePreview(previewRequests.shift());
  assert.equal(node('declensionGenitive').value,'Manual form while preview is pending','a pending preview must preserve manual input');
  assert.equal(node('declensionDative').value,'auto-dat:legal_entity:Updated');

  node('declensionOriginal').value='Rapid';input('declensionOriginal');
  const canceledTimer=previewTimers.keys().next().value;
  node('declensionType').value='fop';input('declensionType');
  assert.equal(previewTimers.has(canceledTimer),false,'entity-type input cancels the older debounce');
  runDebounce();assert.equal(previewRequests.length,1);
  assert.equal(previewRequests[0].url.searchParams.get('original'),'Rapid');
  assert.equal(previewRequests[0].url.searchParams.get('entity_type'),'fop');
  await completePreview(previewRequests.shift());
  assert.equal(node('declensionDative').value,'auto-dat:fop:Rapid');
  assert.equal(node('declensionGenitive').value,'Manual form while preview is pending');

  caseContext.currentMe={role:'viewer',permissions:{'declension.manage':false}};
  caseContext.openDeclensionEditor({entity_type:'legal_entity',original:'Read only'});
  input('declensionOriginal');input('declensionType');
  assert.equal(previewTimers.size,0,'read-only input must not schedule a preview');
  assert.equal(previewRequests.length,0,'read-only input must not request data');

  caseContext.currentMe={role:'admin',permissions:{'declension.manage':true}};
  caseContext.openDeclensionEditor({entity_type:'legal_entity',original:'Closed'});
  assert.equal(previewRequests.length,1);const pending=previewRequests.shift(),beforeClose=sequence();
  node('declensionDialog').close();assert.equal(sequence(),beforeClose+1,'close dispatch invalidates pending previews');
  await completePreview(pending);
  assert.equal(node('declensionDialog').open,false);
  assert.equal(node('declensionGenitive').value,'','a closed dialog must ignore the late preview');
  assert.equal(previewTimers.size,0);assert.equal(previewRequests.length,0);
  console.log('DECLENSION_EVENT_ADAPTER=PASS real events, debounce, entity type, manual/read-only/close guards');
}
await checkDeclensionEventAdapter();
}
main().catch(error=>{console.error(error);process.exitCode=1});
