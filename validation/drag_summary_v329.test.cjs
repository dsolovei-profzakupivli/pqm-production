/* Shared pointer contract; trusted native interactions are covered by browser evidence. */
const {test}=require('node:test');
const assert=require('node:assert/strict');
const vm=require('node:vm');
const fs=require('node:fs');
const path=require('node:path');

// Required DOM subset: real nodes, selector-aware lookup and node movement.
// Unsupported APIs fail explicitly instead of silently returning empty results.
class FixtureNode{
  constructor(tag){this.tagName=tag.toUpperCase();this.children=[];this.parentElement=null;this.dataset={};this.id='';const classes=new Set();this.classList={add:(...names)=>names.forEach(n=>classes.add(n)),remove:n=>classes.delete(n),contains:n=>classes.has(n)};}
  detach(node){if(node.parentElement){const siblings=node.parentElement.children;siblings.splice(siblings.indexOf(node),1);node.parentElement=null;}}
  append(node){this.detach(node);this.children.push(node);node.parentElement=this;}
  insertBefore(node,before){assert.equal(before.parentElement,this);this.detach(node);this.children.splice(this.children.indexOf(before),0,node);node.parentElement=this;}
  querySelector(selector){
    assert.match(selector,/^:scope>(?:form|header|footer|\.pqm-modal-content)$/,'unsupported fixture child selector');
    const name=selector.slice(7);return this.children.find(n=>name.startsWith('.')?n.classList.contains(name.slice(1)):n.tagName===name.toUpperCase())||null;
  }
}
class FixtureDialog extends FixtureNode{constructor(){super('dialog');}}
function modalDocument(){
  const modal=new FixtureDialog(),head=new FixtureNode('header'),body=new FixtureNode('main'),extra=new FixtureNode('section'),foot=new FixtureNode('footer');
  modal.id='fixture-modal';for(const n of [head,body,extra,foot])modal.append(n);
  const listeners=new Map(),document={
    getElementById(id){return modal.id===id?modal:null;},
    querySelectorAll(selector){assert.equal(selector,'dialog','unsupported fixture document selector');return [modal];},
    createElement(tag){return new FixtureNode(tag);},
    addEventListener(type,callback,options){assert(['DOMContentLoaded','beforetoggle'].includes(type));const rows=listeners.get(type)||[];if(!rows.some(x=>x.callback===callback))rows.push({callback,once:Boolean(options&&typeof options==='object'&&options.once)});listeners.set(type,rows);},
    dispatch(type,event={}){for(const row of [...listeners.get(type)||[]]){row.callback(event);if(row.once)listeners.set(type,listeners.get(type).filter(x=>x!==row));}},
    listenerCount(type){return (listeners.get(type)||[]).length;}
  };
  return {document,modal,head,body,extra,foot};
}

function fixture(){
  const handlers={},target={style:{},getBoundingClientRect:()=>({left:100,top:100,width:400,height:200})};
  let captured=null;
  const header={dataset:{},classList:{add(){},remove(){}},
    addEventListener:(name,fn)=>handlers[name]=fn,
    setPointerCapture:id=>captured=id,hasPointerCapture:id=>captured===id,
    releasePointerCapture:()=>captured=null};
  const dialog={addEventListener(){},open:true};
  const dom=modalDocument(),scope={document:dom.document,HTMLDialogElement:FixtureDialog,addEventListener(type,callback){assert.equal(type,'resize');this.resizeHandler=callback;},innerWidth:1200,innerHeight:800};
  scope.window=scope; // Browser window properties are also global bindings.
  vm.runInNewContext(fs.readFileSync(path.join(__dirname,'../working_modal_drag.js'),'utf8'),scope);
  scope.window.installViewportDrag(dialog,target,header);
  const down=ancestors=>{
    const event={button:0,isPrimary:true,pointerId:1,clientX:120,clientY:130,prevented:false,
      target:{closest:selector=>ancestors.some(tag=>selector.split(',').includes(tag))?{}:null},
      preventDefault(){this.prevented=true}};
    handlers.pointerdown(event);return event;
  };
  return {down,handlers,target,capture:()=>captured,dom,scope};
}

test('summary and its descendants preserve native pointer/click behavior',()=>{
  for(const ancestors of [['summary'],['span','summary']]){
    const f=fixture(),e=f.down(ancestors);
    assert.equal(e.prevented,false);assert.equal(f.capture(),null);
    assert.equal(f.target.style.left,undefined);
  }
});
test('existing header controls remain excluded',()=>{
  for(const tag of ['button','input','select','textarea','a','label','[contenteditable]','[role="button"]']){
    const f=fixture();assert.equal(f.down(['span',tag]).prevented,false,tag);assert.equal(f.capture(),null,tag);
  }
});
test('ordinary title still captures, moves and releases pointer',()=>{
  const f=fixture();assert.equal(f.down(['h2']).prevented,true);assert.equal(f.capture(),1);
  f.handlers.pointermove({pointerId:1,clientX:170,clientY:160});
  assert.equal(f.target.style.left,'150px');assert.equal(f.target.style.top,'130px');
  f.handlers.pointerup({pointerId:1});assert.equal(f.capture(),null);
});

test('shared modal startup and lifecycle operate on real fixture node relationships',()=>{
  const f=fixture(),{document,modal,head,body,extra,foot}=f.dom;
  assert.equal(modal.classList.contains('pqm-modal-shell'),true);
  assert.equal(modal.classList.contains('pqm-modal-frame'),true);
  assert.equal(modal.dataset.keepViewport,'true');
  assert.equal(head.classList.contains('pqm-modal-header'),true);
  assert.equal(foot.classList.contains('pqm-modal-footer'),true);
  const content=modal.querySelector(':scope>.pqm-modal-content');assert.ok(content);
  assert.deepEqual(modal.children,[head,content,foot]);assert.deepEqual(content.children,[body,extra]);
  assert.equal(body.parentElement,content);assert.equal(extra.parentElement,content);
  assert.equal(document.listenerCount('DOMContentLoaded'),1);
  document.dispatch('DOMContentLoaded');document.dispatch('DOMContentLoaded');
  assert.equal(document.listenerCount('DOMContentLoaded'),0);assert.equal(modal.children.length,3);
  modal.classList.remove('pqm-modal-shell');document.dispatch('beforetoggle',{target:modal,newState:'open'});
  assert.equal(modal.classList.contains('pqm-modal-shell'),true);assert.deepEqual(content.children,[body,extra]);
  assert.throws(()=>document.querySelectorAll('unsupported'),/unsupported fixture document selector/);
  assert.throws(()=>modal.querySelector('unsupported'),/unsupported fixture child selector/);
});
