'use strict';
const assert = require('node:assert/strict');
async function cycle(page, zoom, emit, layers) {
  const target=page.locator('#winter-sleigh');
  const origin=await target.evaluate(el=>el.getAnimations()[0].currentTime);
  const marks=[6500,30000,96500,123000,170000,187000];
  let firstX, secondX;
  for(const mark of marks){
    await page.waitForFunction(t=>document.querySelector('#winter-sleigh').getAnimations()[0].currentTime>=t,mark,{timeout:180000});
    const observation=await target.evaluate(el=>{
      const animation=el.getAnimations()[0], css=getComputedStyle(el), m=new DOMMatrix(css.transform);
      return {elapsed:animation.currentTime,iteration:animation.effect.getComputedTiming().currentIteration,
        duration:animation.effect.getComputedTiming().duration,opacity:Number(css.opacity),direction:m.a,x:m.e};
    });
    emit({check:'sleigh natural cycle',zoom,initialTime:origin,mark,...observation});
    assert.equal(observation.duration,180000);
    if ([6500,96500,187000].includes(mark)) assert(observation.opacity>.9);
    else assert.equal(observation.opacity,0);
    if (mark===6500) firstX=observation.direction;
    if (mark===96500) secondX=observation.direction;
    if ([6500,96500].includes(mark)) emit({check:'layers during Santa',mark,...await layers(page)});
    if (mark===187000) assert.equal(observation.iteration,1);
  }
  assert.equal(firstX,1);assert.equal(secondX,-1);
}

async function decorations(page, emit, layers) {
  const snowman=page.locator('#winter-snowman');
  const star=page.locator('#winter-nav-star');
  await snowman.waitFor();await star.waitFor();
  await page.waitForFunction(()=>{
    const canvas=document.querySelector('.winter-hat-moving canvas');
    return canvas&&canvas.getContext('2d').getImageData(0,0,canvas.width,12).data.some(value=>value!==0);
  });
  const visual=await page.evaluate(async()=>{
    const star=document.querySelector('#winter-nav-star');
    const animation=star.getAnimations()[0];
    const initialCanvas=document.querySelector('.winter-hat-moving canvas');
    const initialContext=initialCanvas.getContext('2d');
    // Warm up canvas readback before comparing stable pixels across subsequent frames.
    for(let i=0;i<4;i++) {
      initialContext.getImageData(0,0,initialCanvas.width,12);
      await new Promise(resolve=>requestAnimationFrame(resolve));
    }
    const start=Number(animation.currentTime);
    const states=[];
    const deadline=performance.now()+12000;
    do {
      const canvas=document.querySelector('.winter-hat-moving canvas'),ctx=canvas.getContext('2d');
      const theta=new DOMMatrix(getComputedStyle(star).transform).b;
      const flake=document.querySelector('.winter-flake'),lights=[...document.querySelectorAll('#winter-tree-light .winter-particle')].slice(0,3);
      states.push({starTime:Number(animation.currentTime),theta,flake:getComputedStyle(flake).transform,
        sparkle:lights.map(light=>getComputedStyle(light).opacity),hatLower:crc(ctx.getImageData(0,canvas.height-14,canvas.width,14).data),
        hatUpper:crc(ctx.getImageData(0,0,canvas.width,12).data)});
      await new Promise(resolve=>setTimeout(resolve,250));
    } while(performance.now()<deadline);
    function crc(bytes){return bytes.reduce((value,byte)=>Math.imul(value^byte,16777619),2166136261)>>>0;}
    return {start,duration:animation.effect.getComputedTiming().duration,states};
  });
  const states=visual.states;
  emit({check:'star, cloth, snow and tree lights natural motion',...visual});
  assert.equal(visual.duration,4500);
  assert(states.some(x=>x.theta>.045)&&states.some(x=>x.theta<-.045));
  assert(new Set(states.map(x=>x.hatUpper)).size===1 && new Set(states.map(x=>x.hatLower)).size>3);
  assert(new Set(states.map(x=>x.flake)).size>8);
  assert(states.some(x=>new Set(x.sparkle).size>1));

  const nav=()=>page.locator('.topbar').boundingBox();
  const before=await nav();
  await snowman.hover();
  await page.waitForFunction(()=>document.querySelector('#winter-snowman').dataset.frame==='10');
  await snowman.click();
  await page.waitForFunction(()=>document.querySelector('#winter-snowman').dataset.frame==='6');
  assert.deepEqual(await nav(),before);
  const layersDuringGreeting=await layers(page);
  emit({check:'layers during greeting',...layersDuringGreeting});
  assert.deepEqual(layersDuringGreeting.fails,[]);
  await page.waitForFunction(()=>document.querySelector('#winter-snowman').dataset.frame==='1');
  await page.emulateMedia({reducedMotion:'reduce'});
  await page.waitForFunction(()=>document.querySelector('#winter-nav-star').getAnimations().length===0&&
    !document.querySelector('.winter-hat-moving'));
  emit({check:'motion and reduced-motion assertions',status:'PASS'});
}
module.exports = {cycle, decorations};
