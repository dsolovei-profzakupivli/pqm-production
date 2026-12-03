/* Sandbox winter season and browser-local display preference. */
(()=>{
  const root=document.documentElement;
  if(root.dataset.pqmEnvironment!=='sandbox')return;
  const view=document.querySelector('#workQueueView');
  const lane=document.querySelector('#workQueueSeasonalLane');
  const cat=document.querySelector('img.halloween-cat');
  const nav=document.querySelector('#mainNav');
  const messages=document.querySelector('#messagesNav');
  if(!view||!lane||!cat||!nav||!messages)return;
  // Kyiv uses UTC+02:00 at both boundaries of this season.
  const seasonStart=Date.parse('2026-12-06T00:00:00+02:00');
  const seasonEnd=Date.parse('2027-01-15T00:00:00+02:00');
  const sandboxEarlyAccess=root.dataset.pqmSandboxWinterEarlyAccess==='on';
  const preferenceKey='pqm.winter.enabled.v1';
  let preferred=true, seasonTimer;
  function readPreference(){
    try{preferred=localStorage.getItem(preferenceKey)!=='0'}catch{/* Keep the in-memory choice. */}
  }
  readPreference();
  const catPreference=document.querySelector('#halloweenDecorationEnabled')?.closest('label');
  const preferences=document.createElement('fieldset');
  preferences.className='pqm-appearance-preferences';
  preferences.innerHTML='<legend>Оформлення PQM</legend><label class="halloween-preference"><input type="checkbox" id="pqmWinterEnabled"><span>Новорічне оформлення<small>З 6 грудня 2026 року до 14 січня 2027 року включно</small></span></label>';
  if(catPreference){
    catPreference.before(preferences);
    preferences.querySelector('legend').after(catPreference);
  }
  const winterPreference=preferences.querySelector('input#pqmWinterEnabled');
  winterPreference.addEventListener('change',()=>{
    if(winterPreference.disabled)return;
    preferred=winterPreference.checked;
    try{localStorage.setItem(preferenceKey,preferred?'1':'0')}catch{/* Keep the in-memory choice. */}
    synchronizeSeason();
  });
  const css=document.createElement('link');
  css.rel='stylesheet';css.href='pqm_winter.css';document.head.append(css);
  const sleigh=new Image();sleigh.src='assets/winter/sleigh.png';sleigh.alt='';
  const pack=Object.fromEntries(['snow-cap-icon','snow-cap-icon-outlined','snow-cap-wide','snow-cap-wide-outlined'].map(name=>[name,'assets/winter/'+name+'.png']));
  pack['frame-1-idle-with-hat']='assets/winter/snowman.png';
  const decor=(tag,id,parent)=>{const el=document.createElement(tag);el.id=id;el.setAttribute('aria-hidden','true');parent.append(el);return el};
  const flight=decor('div','winter-sleigh',lane);flight.append(sleigh);
  const particle=(parent,kind,left,top,size,delay,duration)=> {
    const p=document.createElement('i');p.className='winter-particle '+kind;
    Object.assign(p.style,{left,top,width:size,height:size,animationDelay:delay,animationDuration:duration});
    parent.append(p);
  };
  for(let i=0;i<19;i++)particle(flight,'winter-spark',168+i*4+'px',18+i%4*3+'px',(i%3===0?2:1)+'px',-i*.075+'s',(1.1+i%4*.2)+'s');
  const landscape=decor('div','winter-landscape',view);view.prepend(landscape);
  const topbar=nav.closest('.topbar');
  const serviceBanner=document.querySelector('#sandboxWarning');
  const snow=decor('div','winter-snow',landscape);
  for(let i=0;i<27;i++)particle(snow,'winter-flake',(i*29.17%100)+'%','0',(i%3===0?2:1)+'px',-i*.87+'s',(11+i%7)+'s');
  const lights=decor('div','winter-tree-light',landscape);
  const points=[[.847,.191],[.867,.237],[.837,.264],[.856,.282],[.825,.31]];
  for(let i=0;i<points.length;i++)particle(lights,'','0','0','3px',-i*.73+'s','4s');
  const snowman=document.createElement('button');
  snowman.id='winter-snowman';
  snowman.type='button';
  snowman.setAttribute('aria-label','Привітатися зі сніговиком');
  snowman.hidden=snowman.disabled=true;
  const snowmanImage=new Image();
  snowmanImage.alt='';
  snowmanImage.src=pack['frame-1-idle-with-hat'];
  snowman.append(snowmanImage);
  document.body.append(snowman);
  const snowmanReduced=matchMedia('(prefers-reduced-motion: reduce)');
  const greeting=[[2,180],[8,160],[9,160],[3,160],[4,170],[5,200],[6,570],[7,115],
    [6,290],[5,230],[4,180],[3,160],[9,160],[8,160],[2,280]];
  let snowmanFrames=null, snowmanLoading=false, greetingTimer=0;
  function showSnowmanFrame(frame){
    snowmanImage.src=snowmanFrames[frame-1].src;
    snowman.dataset.frame=frame;
  }
  function settleSnowman(){
    if(!snowman.disabled)showSnowmanFrame(snowman.matches(':hover')?10:1);
  }
  function setSnowmanInteractive(enabled){
    if(enabled===!snowman.disabled)return;
    clearTimeout(greetingTimer);greetingTimer=0;
    snowman.disabled=!enabled;
    if(enabled)settleSnowman();
    else{
      delete snowman.dataset.frame;
      snowmanImage.src=pack['frame-1-idle-with-hat'];
    }
  }
  function preloadSnowman(){
    if(snowmanLoading)return;
    snowmanLoading=true;
    const images=Array.from({length:10},(_,i)=>{
      const image=new Image();
      image.src='assets/winter/snowman/frame-'+String(i+1).padStart(2,'0')+'.png';
      return image;
    });
    Promise.all(images.map(image=>image.decode())).then(()=>{
      snowmanFrames=images;
      schedule();
    }).catch(()=>{/* The approved static image remains available. */});
  }
  snowman.addEventListener('pointerenter',()=>{if(!greetingTimer)settleSnowman();});
  snowman.addEventListener('pointerleave',()=>{if(!greetingTimer)settleSnowman();});
  snowman.addEventListener('focus',()=>{if(!greetingTimer&&!snowman.disabled&&snowman.matches(':focus-visible'))showSnowmanFrame(10);});
  snowman.addEventListener('blur',()=>{if(!greetingTimer)settleSnowman();});
  snowman.addEventListener('click',()=>{
    if(greetingTimer||snowman.disabled)return;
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
  });
  snowmanReduced.addEventListener('change',()=>{
    clearTimeout(greetingTimer);greetingTimer=0;
    settleSnowman();
  });
  const cap=decor('img','winter-nav-cap',document.body);cap.alt='';cap.hidden=true;
  const star=decor('span','winter-nav-star',document.body);star.hidden=true;
  const starImage=new Image();starImage.src='assets/winter/star.jpg';starImage.alt='';star.append(starImage);
  const headwear=decor('span','winter-cat-hat',cat.parentElement);
  headwear.className='winter-cat-hat';
  headwear.style.setProperty('--hat','url(assets/winter/hat.png)');
  headwear.append(document.createElement('span'));
  const hat = new Image();
  const cloth = document.createElement('canvas');
  const brush = cloth.getContext('2d');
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
    const animate=Boolean(brush&&hat.naturalWidth&&!reducedMotion.matches&&!document.hidden&&root.dataset.pqmWinter==='on'&&root.dataset.pqmCat!=='off');
    headwear.classList.toggle('winter-hat-moving',animate);
    if(animate)clothFrame=requestAnimationFrame(swayCloth);
  }
  hat.addEventListener('load',()=>{
    cloth.width=132;
    cloth.height=160;
    headwear.append(cloth);
    updateClothMotion();
  },{once:true});
  hat.src='assets/winter/hat.png';
  reducedMotion.addEventListener('change',updateClothMotion);
  new MutationObserver(updateClothMotion).observe(root,{attributes:true,attributeFilter:['data-pqm-cat']});
  function position(){
    landscape.style.setProperty('--winter-nav-bottom',Math.max(0,topbar?.getBoundingClientRect().bottom||0)+'px');
    landscape.style.setProperty('--winter-service-height',(serviceBanner?.getBoundingClientRect().height||0)+'px');
    const rect=landscape.getBoundingClientRect();
    const crop=parseFloat(getComputedStyle(landscape).getPropertyValue('--winter-crop-top'))||0;
    const scale=Math.max(rect.width/1376,(rect.height+crop)/768);
    const width=1376*scale,height=768*scale;
    const x=(rect.width-width)/2;
    [...lights.querySelectorAll('.winter-particle')].forEach((p,i)=>{
      p.style.left=x+points[i][0]*width+'px';p.style.top=points[i][1]*height-crop+'px';
    });
    const bell=messages.getBoundingClientRect();
    const navRect=nav.getBoundingClientRect();
    const {width:snowmanWidth,height:snowmanHeight}=getComputedStyle(snowman);
    const widthPx=parseFloat(snowmanWidth),heightPx=parseFloat(snowmanHeight);
    const preferredLeft=bell.left-131;
    // Keep the support glove at the same bottom anchor as the original.
    const snowmanBottom=bell.bottom+27.6;
    const snowmanTop=snowmanBottom-heightPx;
    let occupiedRight=preferredLeft-1;
    for(const button of nav.querySelectorAll('button')){
      const bounds=button.getBoundingClientRect();
      const left=Math.max(navRect.left,bounds.left),right=Math.min(navRect.right,bounds.right);
      if(right>left&&left<bell.left&&bounds.top<snowmanBottom&&bounds.bottom>snowmanTop){
        occupiedRight=Math.max(occupiedRight,right);
      }
    }
    const snowmanLeft=Math.max(preferredLeft,occupiedRight+1);
    snowman.hidden=!bell.width||snowmanLeft<0||snowmanLeft+widthPx+1>bell.left;
    Object.assign(snowman.style,{left:snowmanLeft+'px',top:snowmanTop+'px'});
    // Reserve the transparent frame envelope for the arm and raised hat.
    const armLeft=snowmanLeft-14;
    const armClear=armLeft>=0&&![...nav.querySelectorAll('button')].some(button=>{
      const bounds=button.getBoundingClientRect();
      return Math.min(navRect.right,bounds.right)>armLeft&&Math.max(navRect.left,bounds.left)<snowmanLeft
        &&bounds.top<snowmanBottom&&bounds.bottom>snowmanTop-2;
    });
    setSnowmanInteractive(Boolean(snowmanFrames&&armClear&&!snowman.hidden&&root.dataset.pqmWinter==='on'));
    const active=nav.querySelector('button.nav-active');
    cap.hidden=star.hidden=!active;
    if(active){
      const button=active.getBoundingClientRect(), wide=button.width>64;
      const name='snow-cap-'+(wide?'wide':'icon')+(document.documentElement.dataset.theme==='light'?'-outlined':'');
      if(cap.getAttribute('src')!==pack[name])cap.src=pack[name];
      cap.hidden=star.hidden=button.left<navRect.left||button.right>navRect.right+1;
      const zoom=parseFloat(getComputedStyle(document.body).zoom)||1;
      // Match the visible Production Halloween thread: button height + 19 - 9.
      Object.assign(star.style,{left:(button.left-5)/zoom+'px',top:(button.top+2)/zoom+'px',height:((button.height+19)/zoom-9)+'px'});
      Object.assign(cap.style,{left:button.left+2+'px',top:button.top-(wide?8:5)+'px',width:Math.max(1,button.width-4)+'px'});
    }
    for(const [id,color] of [['requestsNav','red'],['operationalTasksNav','green']]){
      const button=document.getElementById(id);
      button?.style.setProperty('--winter-bauble','url(assets/winter/'+color+'-glass-bauble.png)');
    }
    headwear.style.setProperty('--cat-x',cat.offsetLeft+'px');
    headwear.style.setProperty('--cat-y',cat.offsetTop+'px');
    headwear.style.setProperty('--cat-w',cat.getBoundingClientRect().width+'px');
  }
  let frame=0;
  const schedule=()=>{if(!frame)frame=requestAnimationFrame(()=>{frame=0;position()})};
  const observer=new ResizeObserver(schedule);
  for(const el of [view,cat,nav,messages,topbar,serviceBanner].filter(Boolean))observer.observe(el);
  new MutationObserver(schedule).observe(nav,{subtree:true,childList:true,attributes:true,attributeFilter:['class','hidden']});
  new MutationObserver(schedule).observe(root,{attributes:true,attributeFilter:['data-theme']});
  nav.addEventListener('scroll',schedule,{passive:true});
  window.addEventListener('scroll',schedule,{passive:true});
  window.addEventListener('resize',schedule,{passive:true});
  css.addEventListener('load',schedule,{once:true});
  function synchronizeSeason(){
    clearTimeout(seasonTimer);
    const now=Date.now();
    const available=(now>=seasonStart||sandboxEarlyAccess)&&now<seasonEnd;
    const enabled=available&&preferred;
    root.dataset.pqmWinter=enabled?'on':'off';
    if(enabled){view.dataset.pqmWinter='on';preloadSnowman();}
    else delete view.dataset.pqmWinter;
    winterPreference.disabled=!available;
    winterPreference.checked=enabled;
    updateClothMotion();
    schedule();
    const nextBoundary=now<seasonStart?seasonStart:seasonEnd;
    if(now<seasonEnd)seasonTimer=setTimeout(synchronizeSeason,Math.min(2_147_483_647,nextBoundary-now));
  }
  window.addEventListener('storage',event=>{
    if(event.key!==preferenceKey&&event.key!==null)return;
    readPreference();
    synchronizeSeason();
  });
  window.addEventListener('pageshow',synchronizeSeason);
  window.addEventListener('focus',synchronizeSeason);
  document.addEventListener('visibilitychange',synchronizeSeason);
  synchronizeSeason();
})();
