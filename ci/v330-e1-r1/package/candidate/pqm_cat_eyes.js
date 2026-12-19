/* Production cat eye mechanism, available independently of seasonal decoration. */
(()=>{
  const root=document.documentElement;
  const shell=document.querySelector('#applicationShell');
  const cat=document.querySelector('.halloween-cat');
  if(!shell||!cat||globalThis.PqmCatEyes)return;
  const reduce=matchMedia('(prefers-reduced-motion: reduce)');
  let paused=false,trackingFlight=false,blinkTimer=null,lookTimer=null;
  const eyeAnimations=[];
  let nextBlinkAt=0,nextWinkAt=0,lastWinkAt=-Infinity,lidsBusy=false,lidGeneration=0,reactionPending=false;
  const track=a=>{eyeAnimations.push(a);a.oncancel=a.onfinish=()=>{const i=eyeAnimations.indexOf(a);if(i>=0)eyeAnimations.splice(i,1)};return a};
  let eyes=null;
  const criticalStylesReady=()=>{
    const declarations=new Map();
    const visit=rules=>{for(const rule of rules||[]){
      if(rule.selectorText&&rule.style){
        for(const selector of rule.selectorText.split(',').map(value=>value.trim())){
          if(!declarations.has(selector))declarations.set(selector,[]);
          declarations.get(selector).push(rule.style);
        }
      }
      if(rule.cssRules)try{visit(rule.cssRules)}catch{}
    }};
    for(const sheet of document.styleSheets)try{visit(sheet.cssRules)}catch{}
    const has=(selector,property,value)=>declarations.get(selector)?.some(style=>style.getPropertyValue(property).trim()===value)||false;
    return has('.halloween-cat','position','absolute')&&
      has('.halloween-cat-eyes svg','display','block')&&
      has('.pqm-cat-lids','opacity','0');
  };
  const ensureEyes=()=>{
    if(!cat||!criticalStylesReady())return false;
    if(eyes?.isConnected)return true;
    eyes=document.getElementById('pqmHalloweenCatEyes');
    if(eyes){cat.after(eyes);return true}
    // The resting cat remains original. Only the clipped iris/pupil overlay moves.
    eyes=document.createElement('span');eyes.id='pqmHalloweenCatEyes';eyes.className='halloween-cat halloween-cat-eyes';
    eyes.setAttribute('aria-hidden','true');
    eyes.innerHTML='<svg viewBox="0 0 720 389" focusable="false"><defs><clipPath id="pqmCatEyeMask"><path d="M487 190C493 169 522 173 527 198C530 215 520 226 505 222C490 219 483 207 487 190ZM565 230C575 212 600 213 611 227C620 245 603 261 584 258C571 256 560 246 565 230Z"/></clipPath></defs><g clip-path="url(#pqmCatEyeMask)"><g class="pqm-cat-eye-art" opacity="0"><defs><linearGradient id="pqmCatIris" x1="0" y1="0" x2="1" y2="1"><stop stop-color="#d4e65c"/><stop offset=".6" stop-color="#e5ef7e"/><stop offset="1" stop-color="#bacc4d"/></linearGradient></defs><path fill="url(#pqmCatIris)" d="M479 168H535V228H479ZM556 208H620V265H556Z"/><g class="pqm-cat-gaze" fill="#090d0b"><ellipse cx="510" cy="201" rx="9" ry="14" transform="rotate(25 510 201)"/><ellipse cx="581" cy="235" rx="9" ry="14" transform="rotate(25 581 235)"/><g fill="#ffffe9"><ellipse cx="508" cy="192" rx="3.5" ry="4"/><circle cx="513" cy="197" r="1.5"/><ellipse cx="578" cy="226" rx="3.5" ry="4"/><circle cx="583" cy="231" r="1.5"/></g></g></g></g><defs><clipPath id="pqmCatLidMask"><path transform="translate(507 199) scale(1.2) translate(-507 -199)" d="M487 190C493 169 522 173 527 198C530 215 520 226 505 222C490 219 483 207 487 190Z"/><path transform="translate(590 236) scale(1.2) translate(-590 -236)" d="M565 230C575 212 600 213 611 227C620 245 603 261 584 258C571 256 560 246 565 230Z"/></clipPath></defs><g clip-path="url(#pqmCatLidMask)"><g class="pqm-cat-lids" opacity="0"><path fill="#0b0c10" d="M479 168H535V228H479Z"/><path d="M486 194Q504 208 529 203" fill="none" stroke="#25232b" stroke-width="1.8" stroke-linecap="round"/></g><g class="pqm-cat-lids" opacity="0"><path fill="#0b0c10" d="M556 208H620V265H556Z"/><path d="M564 233Q586 246 614 238" fill="none" stroke="#25232b" stroke-width="1.8" stroke-linecap="round"/></g></g></svg>';
    cat.after(eyes);return true;
  };
  ensureEyes();
  const catAllowed=()=>!paused&&!document.hidden&&!reduce.matches&&root.dataset.pqmCat==='on'&&!!shell&&!shell.hidden;
  // Cursor and automatic gaze share the existing clipped pupil group. The
  // original iris is fully covered while pupils move, avoiding ghost pupils.
  let cursorOwns=false,cursorEngaged=false,cursorJob=null,cursorIdle=null,cursorPoint=null,cursorEpoch=0;
  const cursorGaze=eyes?.querySelector('.pqm-cat-gaze'),cursorArt=eyes?.querySelector('.pqm-cat-eye-art');
  const stopCursor=()=>{
    clearTimeout(cursorJob);clearTimeout(cursorIdle);cursorJob=cursorIdle=null;cursorPoint=null;cursorOwns=cursorEngaged=false;cursorEpoch++;
    if(cursorGaze)for(const a of cursorGaze.getAnimations())a.cancel();
    if(cursorArt){for(const a of cursorArt.getAnimations())a.cancel();cursorArt.style.removeProperty('opacity')}
  };
  const moveCursorGaze=(x,y,centering=false)=>{
    if(!cursorGaze||!catAllowed())return;
    const from=getComputedStyle(cursorGaze).transform;
    const epoch=++cursorEpoch;cursorOwns=true;
    for(const a of cursorGaze.getAnimations())a.cancel();
    for(const a of cursorArt.getAnimations())a.cancel();
    cursorArt.style.opacity='1';
    const a=track(cursorGaze.animate([{transform:from==='none'?'translate(0px,0px)':from},{transform:`translate(${x}px,${y}px)`}],
      {duration:centering?360:180,easing:'ease-out',fill:'forwards'}));
    if(centering)a.addEventListener('finish',()=>{
      if(epoch!==cursorEpoch)return;a.cancel();cursorArt.style.removeProperty('opacity');cursorOwns=false;
    },{once:true});
  };
  const centerCursor=()=>{
    clearTimeout(cursorIdle);cursorIdle=null;
    if((cursorOwns||cursorGaze?.getAnimations().length)&&catAllowed())moveCursorGaze(0,0,true);
  };
  const applyCursor=()=>{
    cursorJob=null;if(!catAllowed()||!cursorPoint||!cursorGaze)return;
    const svg=eyes.querySelector('svg'),matrix=svg.getScreenCTM();if(!matrix)return;
    const point=svg.createSVGPoint();point.x=550;point.y=219;
    const origin=point.matrixTransform(matrix),dx=cursorPoint.x-origin.x,dy=cursorPoint.y-origin.y;
    const distance=Math.hypot(dx,dy),scale=Math.hypot(matrix.a,matrix.b);
    if(!scale)return;
    const radius=Math.max(220,Math.min(360,cat.getBoundingClientRect().width*2));
    const near=1-Math.min(1,distance/radius),strength=.78+.22*near;
    const maxX=Math.min(10,2.7/scale),maxY=Math.min(7,1.7/scale),denominator=Math.max(36,distance);
    moveCursorGaze(dx/denominator*maxX*strength,dy/denominator*maxY*strength);
    clearTimeout(cursorIdle);cursorIdle=setTimeout(centerCursor,4000);
  };
  document.addEventListener('pointermove',event=>{
    if(!catAllowed()||!eyes||event.pointerType==='touch')return;
    cursorEngaged=true;cursorPoint={x:event.clientX,y:event.clientY};
    if(cursorJob===null)cursorJob=setTimeout(applyCursor,32);
  },{passive:true});
  const leaveCursor=()=>{clearTimeout(cursorJob);cursorJob=null;cursorPoint=null;cursorEngaged=false;centerCursor()};
  document.addEventListener('pointerleave',leaveCursor,{passive:true});
  window.addEventListener('blur',leaveCursor,{passive:true});
  const stopGaze=()=>{trackingFlight=false;if(eyes&&!cursorOwns)for(const e of eyes.querySelectorAll('.pqm-cat-gaze,.pqm-cat-eye-art'))for(const a of e.getAnimations())a.cancel()};
  const stopEyes=()=>{stopCursor();clearTimeout(blinkTimer);clearTimeout(lookTimer);blinkTimer=lookTimer=null;lidGeneration++;lidsBusy=false;nextBlinkAt=nextWinkAt=0;reactionPending=false;for(const a of [...eyeAnimations])a.cancel();eyeAnimations.length=0;};
  const animateLids=indices=>{
    if(!eyes||!catAllowed()||lidsBusy)return;
    lidsBusy=true;const generation=lidGeneration;
    const lids=[...eyes.querySelectorAll('.pqm-cat-lids')];
    const animations=indices.map(i=>track(lids[i].animate([
      {opacity:0,transform:'scaleY(0)'},{opacity:1,transform:'scaleY(1)',offset:.45},
      {opacity:1,transform:'scaleY(1)',offset:.55},{opacity:0,transform:'scaleY(0)'}
    ],{duration:420,easing:'ease-in-out'})));
    Promise.all(animations.map(a=>a.finished.catch(()=>{}))).then(()=>{
      if(generation!==lidGeneration)return;lidsBusy=false;reactionPending=false;blink();
    });
  };
  const blink=()=>{
    if(!eyes||!catAllowed()||blinkTimer!==null||lidsBusy)return;
    const now=performance.now();
    if(!nextBlinkAt)nextBlinkAt=now+7000+Math.random()*9000;
    if(!nextWinkAt)nextWinkAt=now+40000+Math.random()*20000;
    // A single eyelid clock coordinates bilateral blinks and one-eye winks.
    blinkTimer=setTimeout(()=>{blinkTimer=null;if(!catAllowed())return;
      const now=performance.now();
      if(now>=nextWinkAt){lastWinkAt=now;nextWinkAt=now+40000+Math.random()*20000;
        nextBlinkAt=Math.max(nextBlinkAt,now+1800);animateLids([Math.random()<.5?0:1]);
      }else{nextBlinkAt=now+7000+Math.random()*9000;animateLids([0,1])}
    },Math.max(0,Math.min(nextBlinkAt,nextWinkAt)-now));
  };
  const reactAfterFlight=()=>{
    trackingFlight=false;
    if(!eyes||!catAllowed()||lidsBusy||performance.now()-lastWinkAt<40000||Math.random()>=.35)return;
    // Tracking gaze finishes in the centre; then optionally wink. Reuse the
    // existing eyelid clock rather than creating a per-flight reaction timer.
    reactionPending=true;nextWinkAt=performance.now()+250;nextBlinkAt=Math.max(nextBlinkAt,nextWinkAt+1800);clearTimeout(blinkTimer);blinkTimer=null;blink();
  };
  const gaze=(tracking=false,flightDuration=13000,elapsed=0)=>{
    if(tracking)trackingFlight=true;
    if(!eyes||!catAllowed()||cursorOwns||cursorEngaged)return;
    // SVG source units are scaled 4:1 in the 180px cat: the old 3-unit
    // movement was only 0.75 screen pixels and was practically invisible.
    const amplitude=10,x=tracking?amplitude:(Math.random()<.5?-amplitude:amplitude);
    for(const a of eyes.querySelector('.pqm-cat-gaze').getAnimations())a.cancel();
    for(const a of eyes.querySelector('.pqm-cat-eye-art').getAnimations())a.cancel();
    const art=track(eyes.querySelector('.pqm-cat-eye-art').animate([
      {opacity:0},{opacity:1,offset:.08},{opacity:1,offset:.92},{opacity:0}
    ],{duration:tracking?flightDuration:3200,easing:'linear'}));
    const a=eyes.querySelector('.pqm-cat-gaze').animate([
      {transform:'translateX(0)',easing:'ease-in-out'},{transform:`translateX(${x}px)`,offset:.2},
      {transform:`translateX(${tracking?-amplitude:x}px)`,offset:.85,easing:'ease-in-out'},{transform:'translateX(0)'}
    ],{duration:tracking?flightDuration:3200,easing:'linear'});
    track(a);
    if(tracking&&elapsed){art.currentTime=elapsed;a.currentTime=elapsed}
  };
  const look=()=>{if(!eyes||!catAllowed()||lookTimer!==null)return;lookTimer=setTimeout(()=>{
    lookTimer=null;if(!catAllowed())return;if(!trackingFlight&&!lidsBusy&&!reactionPending)gaze();look();
  },16000+Math.random()*12000)};
  const sync=()=>{
    if(!catAllowed())stopEyes();else{blink();look()}
  };
  globalThis.PqmCatEyes={gaze,stopGaze,reactAfterFlight};
  new MutationObserver(sync).observe(root,{attributes:true,attributeFilter:['data-pqm-cat']});
  new MutationObserver(sync).observe(shell,{attributes:true,attributeFilter:['hidden']});
  reduce.addEventListener('change',sync);
  document.addEventListener('visibilitychange',sync);
  window.addEventListener('pagehide',()=>{paused=true;sync()});
  window.addEventListener('pageshow',()=>{paused=false;sync()});
  sync();
})();
