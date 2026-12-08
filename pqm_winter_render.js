window.PqmWinterRender=()=>{
  const root=document.documentElement;
  const view=document.querySelector('#workQueueView');
  const shell=document.querySelector('#applicationShell');
  const lane=document.querySelector('#workQueueSeasonalLane');
  const cat=document.querySelector('img.halloween-cat');
  const nav=document.querySelector('#mainNav');
  const messages=document.querySelector('#messagesNav');
  if(!view||!shell||!lane||!cat||!nav||!messages||document.getElementById('winter-landscape'))return;
  const sleigh=new Image();sleigh.alt='';
  const snowmanIdle='/assets/pqm-seasonal/snowman.webp?sha256=fa37dc3008117cbd95187bd3a2fffa80429efd7c9927692b11e075d7aca5deb8';
  const decor=(tag,id,parent)=>{const el=document.createElement(tag);el.id=id;el.setAttribute('aria-hidden','true');parent.append(el);return el};
  const landscape=decor('div','winter-landscape',shell);
  shell.prepend(landscape);
  const topbar=nav.closest('.topbar');
  const points=[[.847,.191],[.867,.237],[.837,.264],[.856,.282],[.825,.31]];
  let lights,ambientReady=false,ambientRequest;
  function mountAmbient(){
    const flight=decor('div','winter-sleigh',lane);
    const sleighWave=decor('div','winter-sleigh-wave',flight);
    sleighWave.append(sleigh);
    const particle=(parent,kind,left,top,size,delay,duration)=> {
      const p=document.createElement('i');p.className='winter-particle '+kind;
      Object.assign(p.style,{left,top,width:size,height:size,animationDelay:delay,animationDuration:duration});
      parent.append(p);
      return p;
    };
    for(let i=0;i<24;i++){
      const spark=particle(sleighWave,'winter-spark',`${87+i%4*4}%`,`${52+i%3*7}%`,`${2+i%4}px`,`${-i*.103}s`,`${.8+i%6*.17}s`);
      spark.style.setProperty('--spark-x',`${24+i*3.5}px`);
      spark.style.setProperty('--spark-y',`${(i*11%39)-16}px`);
    }
    const snow=decor('div','winter-snow',landscape);
    for(let i=0;i<27;i++)particle(snow,'winter-flake',(i*29.17%100)+'%','0',(i%3===0?2:1)+'px',-i*.87+'s',(11+i%7)+'s');
    lights=decor('div','winter-tree-light',landscape);
    for(let i=0;i<points.length;i++)particle(lights,'','0','0','3px',-i*.73+'s','4s');
    sleigh.onerror=()=>{flight.hidden=true};
    ambientReady=true;
  }
  const snowman=document.createElement('button');
  snowman.id='winter-snowman';
  snowman.type='button';
  snowman.setAttribute('aria-label','Привітатися зі сніговиком');
  snowman.hidden=snowman.disabled=true;
  const snowmanImage=new Image();
  snowmanImage.alt='';
  snowman.append(snowmanImage);
  document.body.append(snowman);
  const snowmanReduced=matchMedia('(prefers-reduced-motion: reduce)');
  const greeting=[[2,180],[8,160],[9,160],[3,160],[4,170],[5,200],[6,570],[7,115],
    [6,290],[5,230],[4,180],[3,160],[9,160],[8,160],[2,280]];
  const snowmanFrameURLs=["/assets/pqm-seasonal/frame-01.webp?sha256=3667365a9d4c5a1b04daa4aadcbfc100fd222d500f440c3ff5d6b8927ac87a1a", "/assets/pqm-seasonal/frame-02.webp?sha256=d093f5d869d89835716e77a0df91947930ef9c6a12ac0fc0a9e84ef2b09e7563", "/assets/pqm-seasonal/frame-03.webp?sha256=d54919ccda8b2d13a1d9ae733a11052b1fd5ac213c7efc69fadbfbb52bcd8263", "/assets/pqm-seasonal/frame-04.webp?sha256=33c7bc6dadfd40b1e9b1f9b416bf1255e5eb142a0c87e135c6f22cb358c240c8", "/assets/pqm-seasonal/frame-05.webp?sha256=3e88c393fd152c520cf2d317b7050cf31058a538f6bbea5e2323900185a03ac9", "/assets/pqm-seasonal/frame-06.webp?sha256=f122c428a36a04a5be9e08eae45036e18809af4ae7f3fb0759083a45352e029b", "/assets/pqm-seasonal/frame-07.webp?sha256=40befa5fccaa7c0ada4f29f5b7ad20a769791f97322b8a7e202a1799f5f06617", "/assets/pqm-seasonal/frame-08.webp?sha256=7e1e5d4cb48e562e808d40ce41332d7583c30b63e0e0f19a6fe1a770b72700fd", "/assets/pqm-seasonal/frame-09.webp?sha256=dc076ada303a00aa897a618577ee53c321615588209bcc8fa603ec4abda45dcc", "/assets/pqm-seasonal/frame-10.webp?sha256=2a4eedc84a98e4f7416db1b1732b259de1ab420774a75a4a8289cc01831c784b"];

  const snowmanFrames=[];
  let framesReady=false,framesFailed=false,frameIdlePending=false;
  let loadedFrames=0,nextFrame=0,frameInFlight=0;
  let winterActive=false,wantsGreeting=false,greetingTimer=0;
  function showSnowmanFrame(frame){
    snowmanImage.src=snowmanFrames[frame-1].src;
    snowman.dataset.frame=frame;
  }
  function settleSnowman(){
    if(!snowman.disabled&&framesReady)showSnowmanFrame(snowman.matches(':hover')?10:1);
  }
  function setSnowmanInteractive(enabled){
    if(enabled===!snowman.disabled)return;
    clearTimeout(greetingTimer);greetingTimer=0;
    snowman.disabled=!enabled;
    if(enabled)settleSnowman();
    else{
      wantsGreeting=false;
      snowman.removeAttribute('aria-busy');
      delete snowman.dataset.frame;
      if(winterActive)snowmanImage.src=snowmanIdle;
    }
  }
  const onIdle=callback=>typeof requestIdleCallback==='function'
    ?requestIdleCallback(callback,{timeout:600}):requestAnimationFrame(callback);
  function preloadSnowman(immediate=false){
    if(!winterActive||framesReady||framesFailed||(!ambientReady&&!immediate))return;
    // Ambient preparation is serial. An explicit greeting can fill four slots.
    const decodeNext=()=>{
      frameIdlePending=false;
      if(!winterActive||framesReady||framesFailed||(!wantsGreeting&&document.hidden)||nextFrame===snowmanFrameURLs.length)return;
      const index=nextFrame++;
      const image=new Image();
      image.fetchPriority=wantsGreeting?'auto':'low';
      image.src=snowmanFrameURLs[index];
      frameInFlight++;
      image.decode().then(()=>{
        snowmanFrames[index]=image;
        framesReady=++loadedFrames===snowmanFrameURLs.length;
      },()=>{
        framesFailed=true;
        setSnowmanInteractive(false);
      }).finally(()=>{
        frameInFlight--;
        if(framesReady){
          settleSnowman();
          if(wantsGreeting)startGreeting();
        }else preloadSnowman(wantsGreeting);
      });
    };
    if(immediate){
      while(!framesFailed&&winterActive&&nextFrame<snowmanFrameURLs.length&&frameInFlight<4)decodeNext();
      return;
    }
    if(!frameInFlight&&!frameIdlePending){
      frameIdlePending=true;
      onIdle(()=>{
        frameIdlePending=false;
        if(!frameInFlight)decodeNext();
      });
    }
  }
  snowman.addEventListener('pointerenter',()=>{if(!greetingTimer)settleSnowman();});
  snowman.addEventListener('pointerleave',()=>{if(!greetingTimer)settleSnowman();});
  snowman.addEventListener('focus',()=>{
    if(!greetingTimer&&!snowman.disabled&&framesReady&&snowman.matches(':focus-visible'))showSnowmanFrame(10);
  });
  snowman.addEventListener('blur',()=>{if(!greetingTimer)settleSnowman();});
  function startGreeting(){
    wantsGreeting=false;
    snowman.removeAttribute('aria-busy');
    if(greetingTimer||snowman.disabled||!winterActive||!framesReady)return;
    if(snowmanReduced.matches){showSnowmanFrame(10);return;}
    let index=0;
    function advance(){
      const [frame,duration]=greeting[index++];
      showSnowmanFrame(frame);
      greetingTimer=setTimeout(()=>{
        if(index<greeting.length)advance();
        else {greetingTimer=0;settleSnowman();}
      },duration);
    }
    advance();
  }
  snowman.addEventListener('click',()=>{
    if(snowman.disabled||framesFailed)return;
    if(framesReady)startGreeting();
    else{
      wantsGreeting=true;
      snowman.setAttribute('aria-busy','true');
      preloadSnowman(true);
    }
  });
  snowmanReduced.addEventListener('change',()=>{
    clearTimeout(greetingTimer);greetingTimer=0;
    settleSnowman();
  });
  const cap=decor('img','winter-nav-cap',document.body);cap.alt='';cap.hidden=true;
  const star=decor('span','winter-nav-star',document.body);star.hidden=true;
  const starImage=new Image();starImage.alt='';star.append(starImage);
  const headwear=decor('span','winter-cat-hat',cat.parentElement);
  headwear.className='winter-cat-hat';
  const hat = new Image();hat.alt='';
  headwear.append(hat);
  let cloth,brush;
  const reducedMotion = matchMedia('(prefers-reduced-motion: reduce)');
  let clothFrame = 0;
  function swayCloth(time) {
    const {width,height} = cloth;
    const phase = time / 3400 * 2 * Math.PI;
    brush.clearRect(0,0,width,height);
    const start = Math.round(height * .49);
    const sourceStep = hat.naturalHeight / height;
    brush.drawImage(hat,0,0,hat.naturalWidth,start*sourceStep,2,0,width-4,start);
    for(let y=start;y<height;y++){
      const progress = Math.min(1,(y-start)/(height*.30));
      // Bend from the fixed brim. Keep the pompom attached at the end of the fabric.
      const shift = 1.75 * progress ** 2 * Math.sin(phase-.45*progress);
      brush.drawImage(hat,0,y*sourceStep,hat.naturalWidth,sourceStep,2+shift,y,width-4,1);
    }
    clothFrame=requestAnimationFrame(swayCloth);
  }
  function updateClothMotion() {
    cancelAnimationFrame(clothFrame);
    const animate=ambientReady&&hat.naturalWidth&&!reducedMotion.matches&&!document.hidden&&winterActive&&root.dataset.pqmCat!=='off';
    if(animate&&!cloth){
      cloth=document.createElement('canvas');
      cloth.width=132;
      cloth.height=160;
      brush=cloth.getContext('2d');
      if(brush)headwear.append(cloth);
    }
    headwear.classList.toggle('winter-hat-moving',Boolean(animate&&brush));
    if(animate&&brush)clothFrame=requestAnimationFrame(swayCloth);
  }
  hat.addEventListener('load',updateClothMotion,{once:true});
  reducedMotion.addEventListener('change',()=>{updateClothMotion();schedule()});
  new MutationObserver(()=>{updateClothMotion();schedule()}).observe(root,{attributes:true,attributeFilter:['data-pqm-cat']});
  function position(){
    landscape.style.setProperty('--winter-nav-bottom',Math.max(0,topbar?.getBoundingClientRect().bottom||0)+'px');
    if(lights){
      const rect=landscape.getBoundingClientRect();
      const crop=parseFloat(getComputedStyle(landscape).getPropertyValue('--winter-crop-top'))||0;
      const scale=Math.max(rect.width/1376,(rect.height+crop)/768);
      const width=1376*scale,height=768*scale;
      const x=(rect.width-width)/2;
      lights.querySelectorAll('.winter-particle').forEach((p,i)=>{
        p.style.left=x+points[i][0]*width+'px';p.style.top=points[i][1]*height-crop+'px';
      });
    }
    const bell=messages.getBoundingClientRect();
    const navRect=nav.getBoundingClientRect();
    const {width:snowmanWidth,height:snowmanHeight}=getComputedStyle(snowman);
    const widthPx=parseFloat(snowmanWidth),heightPx=parseFloat(snowmanHeight);
    const preferredLeft=bell.left-131;
    // Keep the support glove at the same bottom anchor as the original.
    const snowmanBottom=bell.bottom+27.6;
    const snowmanTop=snowmanBottom-heightPx;
    const armOverhang=14;
    let occupiedRight=0;
    for(const control of topbar.querySelectorAll('button,select')){
      if(control===messages)continue;
      const bounds=control.getBoundingClientRect();
      const inNav=nav.contains(control);
      const left=inNav?Math.max(navRect.left,bounds.left):bounds.left;
      const right=inNav?Math.min(navRect.right,bounds.right):bounds.right;
      if(right>left&&left<bell.left&&bounds.top<snowmanBottom&&bounds.bottom>snowmanTop-2){
        occupiedRight=Math.max(occupiedRight,right);
      }
    }
    const snowmanLeft=Math.max(preferredLeft,occupiedRight+armOverhang+1);
    snowman.hidden=!bell.width||snowmanLeft+widthPx+1>bell.left;
    Object.assign(snowman.style,{left:snowmanLeft+'px',top:snowmanTop+'px'});
    setSnowmanInteractive(Boolean(!framesFailed&&!snowman.hidden&&root.dataset.pqmWinter==='on'));
    if(!winterActive)return;
    if(root.dataset.pqmCat!=='off'&&!hat.hasAttribute('src'))hat.src='/assets/pqm-seasonal/hat.webp?sha256=b96aa877a7b0a0850e4d44f1aec8ace421564d232e41bc34fb09a48bd3077ca0';
    if(!snowman.hidden&&!snowmanImage.hasAttribute('src'))snowmanImage.src=snowmanIdle;
    const active=nav.querySelector('button.nav-active');
    cap.hidden=star.hidden=!active;
    if(active){
      const button=active.getBoundingClientRect();
      cap.hidden=star.hidden=button.left<navRect.left||button.right>navRect.right+1;
      if(!cap.hidden){
        if(!cap.hasAttribute('src'))cap.src='/assets/pqm-seasonal/snow-cap-wide.webp?sha256=f661814d569d9638aeae1fa2ec455ac6ec311c79ef934bd7abb7c8fd0d358672';
        if(!starImage.hasAttribute('src'))starImage.src='/assets/winter/star.jpg?sha256=6ef6ba3b0041c4d22343d31b48e22bfc42052ecd4895b94aba570aa1fe91d57d';
        if(cap.dataset.assetFailed)cap.hidden=true;
        if(star.dataset.assetFailed)star.hidden=true;
      }
      const zoom=parseFloat(getComputedStyle(document.body).zoom)||1;
      // Match the visible Production Halloween thread: button height + 19 - 9.
      Object.assign(star.style,{left:(button.left-5)/zoom+'px',top:(button.top+2)/zoom+'px',height:((button.height+19)/zoom-9)+'px'});
      // The opaque snow band meets the button edge 6px below the artwork's top.
      Object.assign(cap.style,{left:(button.left+1)/zoom+'px',top:button.top/zoom-6+'px',width:Math.max(1,button.width/zoom-2)+'px'});
    }
    for(const [id,src] of [['requestsNav','/assets/pqm-seasonal/red-glass-bauble.webp?sha256=a300ba437bee59a5d51a7a4cd11d78b88daa6b9fa29eb497e79a267b58776d3b'],['operationalTasksNav','/assets/pqm-seasonal/green-glass-bauble.webp?sha256=fd376a9a50f4caf3c182168539744fdae68c7f59db0a84135f9e01df2ba264f9']]){
      const button=document.getElementById(id);
      if(!button?.querySelector('.action-count-badge:not([hidden])')||button.dataset.winterBaublePending)continue;
      button.dataset.winterBaublePending='1';
      const image=new Image();
      image.src=src;
      image.decode().then(()=>{
        button.style.setProperty('--winter-bauble','url('+src+')');
        button.dataset.winterBaubleReady='1';
      },()=>{/* Keep the ordinary badge. */});
    }
    headwear.style.setProperty('--cat-x',cat.offsetLeft+'px');
    headwear.style.setProperty('--cat-y',cat.offsetTop+'px');
    headwear.style.setProperty('--cat-w',cat.getBoundingClientRect().width+'px');
  }
  let frame=0;
  const schedule=()=>{if(!frame)frame=requestAnimationFrame(()=>{frame=0;position()})};
  const observer=new ResizeObserver(schedule);
  for(const el of [cat,nav,messages,topbar].filter(Boolean))observer.observe(el);
  new MutationObserver(schedule).observe(nav,{subtree:true,childList:true,attributes:true,attributeFilter:['class','hidden']});
  new MutationObserver(schedule).observe(root,{attributes:true,attributeFilter:['data-theme']});
  nav.addEventListener('scroll',schedule,{passive:true});
  window.addEventListener('scroll',schedule,{passive:true});
  window.addEventListener('resize',schedule,{passive:true});
  cap.onerror=()=>{cap.dataset.assetFailed='1';cap.hidden=true};
  starImage.onerror=()=>{star.dataset.assetFailed='1';star.hidden=true};
  function startAmbientWhenIdle(){
    if(ambientReady||ambientRequest||!winterActive||document.hidden||reducedMotion.matches)return;
    ambientRequest=(async()=>{
      if(window.PqmBoot&&!await window.PqmBoot.afterForeground())return;
      await new Promise(resolve=>onIdle(resolve));
      if(!winterActive||document.hidden||reducedMotion.matches)return;
      mountAmbient();
      root.dataset.pqmWinterMotion='on';
      sleigh.src='/assets/pqm-seasonal/sleigh.webp?sha256=0d644a73ccab58d005a2c166779cfba8f13bf8a6b95a97283daac9f41c992ce7';
      updateClothMotion();
      if(!snowman.hidden)preloadSnowman();
      schedule();
    })().finally(()=>{ambientRequest=null});
  }
  document.addEventListener('visibilitychange',()=>{
    updateClothMotion();
    startAmbientWhenIdle();
    if(ambientReady&&!document.hidden&&!snowman.hidden)preloadSnowman();
  });
  reducedMotion.addEventListener('change',startAmbientWhenIdle);
  return enabled=>{
    winterActive=enabled;
    updateClothMotion();
    if(enabled){
      schedule();
      startAmbientWhenIdle();
      if(ambientReady&&!snowman.hidden)preloadSnowman();
    }else setSnowmanInteractive(false);
  };
};
