/* Shared pointer contract; trusted native interactions are covered by browser evidence. */
const {test}=require('node:test');
const assert=require('node:assert/strict');
const vm=require('node:vm');
const fs=require('node:fs');
const path=require('node:path');

function fixture(){
  const handlers={},target={style:{},getBoundingClientRect:()=>({left:100,top:100,width:400,height:200})};
  let captured=null;
  const header={dataset:{},classList:{add(){},remove(){}},
    addEventListener:(name,fn)=>handlers[name]=fn,
    setPointerCapture:id=>captured=id,hasPointerCapture:id=>captured===id,
    releasePointerCapture:()=>captured=null};
  const dialog={addEventListener(){},open:true};
  const scope={window:{addEventListener(){}},document:{getElementById:()=>null},innerWidth:1200,innerHeight:800};
  vm.runInNewContext(fs.readFileSync(path.join(__dirname,'../working_modal_drag.js'),'utf8'),scope);
  scope.window.installViewportDrag(dialog,target,header);
  const down=ancestors=>{
    const event={button:0,isPrimary:true,pointerId:1,clientX:120,clientY:130,prevented:false,
      target:{closest:selector=>ancestors.some(tag=>selector.split(',').includes(tag))?{}:null},
      preventDefault(){this.prevented=true}};
    handlers.pointerdown(event);return event;
  };
  return {down,handlers,target,capture:()=>captured};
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
