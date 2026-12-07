/* Local Halloween visual prototype. Uses the existing Kyiv/calendar preference gate. */
(()=>{
  const root=document.documentElement;
  if(root.dataset.pqmEnvironment!=='sandbox')return;
  const inSeason=()=>{try{return root.dataset.pqmSeasonalState!=='failed'&&globalThis.PqmHalloweenSeason?.state(new Date()).available===true}catch{return false}};
  if(!inSeason())return;
  if(document.getElementById('pqmHalloweenHost'))return;
  const shell=document.querySelector('#applicationShell'),views=[...document.querySelectorAll('main')];
  const host=document.createElement('div');host.id='pqmHalloweenHost';host.className='halloween-flight-lane';
  host.setAttribute('aria-hidden','true');host.hidden=true;(shell||document.body).prepend(host);
  let surface={safe:false,reason:'no-active-view',view:null};
  const reduce=matchMedia('(prefers-reduced-motion: reduce)');
  let timer=null,flight=null,variant=0,paused=false;
  const allowed=()=>inSeason()&&!paused&&!document.hidden&&!reduce.matches&&root.dataset.halloween==='on'&&!!shell&&!shell.hidden;
  let stopTrail=null;
  const clearFlight=()=>{if(flight)globalThis.PqmCatEyes?.stopGaze();stopTrail?.stop();stopTrail=null;flight?.remove();flight=null};
  const clear=()=>{clearTimeout(timer);timer=null;clearFlight()};
  // One host below working surfaces, outside all hidden tab containers.
  const controlsSelector='button,input,select,textarea,a,[role="button"],summary';
  const workingSelector='table,.card,.table-card,.module-kpis,.kpi-row,.kpi,.kpi-card,.heading-metrics,.history-total,.operational-type-kpis,.work-queue-kpis';
  const foreground=view=>{
    const heading=view.querySelector(':scope > .module-heading,:scope > .page-heading,:scope > .history-heading');
    // Isolation changes painting order without creating a new containing block
    // for existing absolute/fixed children or changing layout geometry.
    for(const element of view.querySelectorAll(controlsSelector+','+workingSelector))if(!element.classList.contains('pqm-halloween-foreground'))element.classList.add('pqm-halloween-foreground');
    for(const child of heading?.children||[])if(!child.classList.contains('pqm-halloween-foreground'))child.classList.add('pqm-halloween-foreground');
    for(const child of view.children)if(child!==heading&&!child.classList.contains('pqm-halloween-foreground'))child.classList.add('pqm-halloween-foreground');
  };
  const findSurface=()=>{
    const view=views.find(v=>!v.hidden&&v.getBoundingClientRect().width&&v.getBoundingClientRect().height);
    if(!view)return{safe:false,reason:'no-active-view',view:null};
    if(!view.classList.contains('halloween-workspace'))return{safe:false,reason:'no-halloween-landscape',view};
    foreground(view);
    if(document.querySelector('dialog[open]'))return{safe:false,reason:'dialog-open',view};
    const zoom=parseFloat(getComputedStyle(document.body).zoom)||1,r=view.getBoundingClientRect();
    const headerBottom=document.querySelector('.topbar')?.getBoundingClientRect().bottom||0;
    const queueLane=view.querySelector('#workQueueSeasonalLane');
    if(queueLane){
      const lane=queueLane.getBoundingClientRect();
      if(lane.top<Math.max(0,headerBottom)||lane.bottom>innerHeight||lane.height<86*zoom)
        return{safe:false,reason:'queue-lane-outside-viewport',view};
      return{safe:true,reason:'queue-seasonal-lane',view,top:lane.top/zoom,left:lane.left/zoom,
        zoom,width:lane.width/zoom,amplitude:Math.max(0,Math.min(20,(lane.height/zoom-86)/2))};
    }
    const top=Math.max(0,r.top,headerBottom)+2;
    const heading=view.querySelector(':scope > .module-heading,:scope > .page-heading,:scope > .history-heading');
    const skyBottom=Math.min(innerHeight,heading?.getBoundingClientRect().bottom||top+86*zoom);
    const amplitude=Math.max(0,Math.min(20,(skyBottom-top-86*zoom)/(2*zoom)));
    return{safe:true,reason:'clear-sky',view,top:top/zoom,zoom,width:innerWidth/zoom,amplitude};
  };
  const refreshSurface=()=>{
    const zoom=parseFloat(getComputedStyle(document.body).zoom)||1;
    host.style.setProperty('--flight-viewport-width',(innerWidth/zoom)+'px');
    const previous=surface,wasSafe=surface.safe;surface=findSurface();host.dataset.view=surface.view?.id||'';host.dataset.reason=surface.reason;
    host.dataset.safe=String(surface.safe);host.style.visibility=surface.safe?'visible':'hidden';
    host.style.left=(surface.left??0)+'px';
    if(surface.safe){host.style.setProperty('--maneuver-amplitude',surface.amplitude+'px');host.style.top=surface.top+'px';host.style.setProperty('--flight-viewport-width',surface.width+'px');
      if(flight){host.style.setProperty('--flight-distance',(-surface.width-125)+'px');if(previous.view!==surface.view||previous.top!==surface.top)stopTrail?.pause();stopTrail?.resize();stopTrail?.resume();if(!wasSafe){const a=flight.getAnimations().find(a=>a.animationName==='pqm-witch-cross');if(a)globalThis.PqmCatEyes?.gaze(true,a.effect.getTiming().duration,a.currentTime||0)}}
    }else{stopTrail?.pause();if(wasSafe&&flight)globalThis.PqmCatEyes?.stopGaze()}
  };
  const startTrail=(lane,svg,second)=>{
    const canvas=document.createElement('canvas');canvas.className='halloween-broom-trail';
    lane.prepend(canvas);
    const ctx=canvas.getContext('2d');if(!ctx)return{stop:()=>canvas.remove(),pause(){},resume(){},resize(){}};
    let width=lane.clientWidth,height=lane.clientHeight;
    const dpr=Math.min(devicePixelRatio||1,2);
    const particles=[],point=svg.createSVGPoint();
    // Source-sheet coordinates at the straw tip, transformed with the SVG sway.
    point.x=second?1930:1005;point.y=second?630:625;
    let frame=null,last=0,lastBirth=0,stopped=false;
    const draw=now=>{
      if(stopped)return;
      frame=null;
      if(!allowed()){clear();return}
      if(!lane.isConnected){stop();return}
      if(!surface.safe)return;
      frame=requestAnimationFrame(draw);
      if(now-last<32)return;last=now;
      const matrix=svg.getScreenCTM(),bounds=canvas.getBoundingClientRect();
      if(matrix&&bounds.width&&now-lastBirth>=80){
        lastBirth=now;const tip=point.matrixTransform(matrix);
        const x=(tip.x-bounds.left)*width/bounds.width,y=(tip.y-bounds.top)*height/bounds.height;
        // Bounded population; birth positions are frozen in scene coordinates.
        if(x>=-8&&x<=width+8)for(let i=0;i<2&&particles.length<44;i++)particles.push({
          x,y:y+(Math.random()-.5)*3,born:now,life:950+Math.random()*850,
          vx:5+Math.random()*13,vy:-7+Math.random()*17,r:.55+Math.random()*1.05,
          phase:Math.random()*Math.PI*2,white:Math.random()<.22
        });
      }
      ctx.clearRect(0,0,width,height);
      const dark=root.dataset.theme==='dark';
      for(let i=particles.length-1;i>=0;i--){
        const p=particles[i],age=(now-p.born)/1000,t=age*1000/p.life;
        if(t>=1){particles.splice(i,1);continue}
        const x=p.x+p.vx*age,y=p.y+p.vy*age+2*age*age;
        const fade=Math.min(1,t*12)*(1-t)*(1-t),twinkle=.72+.28*Math.sin(age*13+p.phase)**2;
        ctx.globalAlpha=fade*twinkle*(dark?.64:.95);
        ctx.shadowBlur=dark?2:1;ctx.shadowColor='#edbb61';
        ctx.fillStyle=p.white?'#fff7d5':dark?'#edc777':'#ffe4a0';
        ctx.strokeStyle=dark?'#cda45d':'#a96b25';ctx.lineWidth=dark?.25:.65;
        ctx.beginPath();ctx.arc(x,y,p.r*(1-t*.45),0,Math.PI*2);ctx.fill();ctx.stroke();
        if(p.white&&t<.6){ctx.fillRect(x-2,y-.35,4,.7);ctx.fillRect(x-.35,y-2,.7,4)}
      }
      ctx.globalAlpha=1;ctx.shadowBlur=0;
    };
    const pause=()=>{cancelAnimationFrame(frame);frame=null;particles.length=0;ctx.clearRect(0,0,width,height)};
    const resize=()=>{const w=lane.clientWidth,h=lane.clientHeight;if(canvas.width===Math.ceil(w*dpr)&&canvas.height===Math.ceil(h*dpr))return;width=w;height=h;particles.length=0;canvas.width=Math.ceil(width*dpr);canvas.height=Math.ceil(height*dpr);ctx.scale(dpr,dpr)};
    const resume=()=>{if(!stopped&&surface.safe&&frame===null)frame=requestAnimationFrame(draw)};
    const stop=()=>{stopped=true;pause();canvas.remove()};
    resize();resume();return{stop,pause,resume,resize};
  };
  const schedule=()=>{
    if(!allowed()||timer!==null||flight)return;
    timer=setTimeout(()=>{timer=null;if(!allowed())return;refreshSurface();if(!surface.safe){schedule();return}launchFlight();
    },20000+Math.random()*10000);
  };
  const launchFlight=()=>{
      if(!allowed())return;
      const lane=host;
      const sprite=document.createElement('span');sprite.className='halloween-flight-sprite';
      const second=variant++%2!==0,box=second?'1050 0 933 793':'0 0 1050 793';
      // viewBox + xMidYMid meet leaves side gutters inside this viewport.
      // Explicitly clip the atlas frame so adjacent artwork cannot paint there.
      const frameId=second?'pqmWitchFrame2':'pqmWitchFrame1';
      sprite.dataset.witch=second?'2':'1';
      sprite.innerHTML=`<span class="halloween-witch-maneuver"><svg viewBox="${box}" focusable="false"><defs><clipPath id="${frameId}" clipPathUnits="userSpaceOnUse"><rect x="${second?1050:0}" y="0" width="${second?933:1050}" height="793"/></clipPath></defs><image clip-path="url(#${frameId})" href="/assets/pqm-seasonal/halloween-witches-sheet.webp?sha256=5be9df05f8c7b4dd4e514632bdecadcb46ea8955fe57b5c8b20640893d616e3f" width="1983" height="793"/></svg></span>`;
      lane.append(sprite);flight=sprite;
      // Translation is confined to this clipped sky lane, below all workspace content.
      lane.style.setProperty('--flight-distance',(-lane.clientWidth-125)+'px');
      // Extend the route across the heading without increasing travel speed.
      const previousDistance=surface.view.clientWidth*.63+125;
      const duration=13*(lane.clientWidth+125)/previousDistance;
      lane.style.setProperty('--flight-duration',duration+'s');
      globalThis.PqmCatEyes?.gaze(true,duration*1000);
      stopTrail=startTrail(lane,sprite.querySelector('svg'),second);
      sprite.addEventListener('animationend',e=>{if(e.animationName!=='pqm-witch-cross')return;clearFlight();globalThis.PqmCatEyes?.reactAfterFlight();schedule()});
  };
  const sync=()=>{
    refreshSurface();host.hidden=!allowed();
    if(!allowed())clear();else schedule();
  };
  new MutationObserver(sync).observe(root,{attributes:true,attributeFilter:['data-halloween','data-pqm-cat']});
  const visibility=new MutationObserver(sync),size=new ResizeObserver(refreshSurface),content=new MutationObserver(refreshSurface);
  for(const view of views){visibility.observe(view,{attributes:true,attributeFilter:['hidden']});size.observe(view);
    const heading=view.querySelector(':scope > .module-heading,:scope > .page-heading,:scope > .history-heading');
    if(heading){size.observe(heading);content.observe(heading,{childList:true,subtree:true,characterData:true,attributes:true,attributeFilter:['hidden','class']})}
  }
  if(shell)visibility.observe(shell,{attributes:true,attributeFilter:['hidden']});
  for(const dialog of document.querySelectorAll('dialog'))visibility.observe(dialog,{attributes:true,attributeFilter:['open']});
  reduce.addEventListener('change',sync);document.addEventListener('visibilitychange',sync);
  window.addEventListener('pagehide',()=>{paused=true;clear();sync()});
  window.addEventListener('pageshow',()=>{paused=false;sync()});
  window.addEventListener('resize',refreshSurface,{passive:true});window.addEventListener('scroll',refreshSurface,{passive:true,capture:true});
  document.fonts?.ready.then(refreshSurface);
  sync();
})();
