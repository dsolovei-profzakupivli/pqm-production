/* PQM winter season and browser-local display preference. */
(async()=>{
  if(window.PqmBoot&&!await window.PqmBoot.afterAuthorization())return;
  const root=document.documentElement;
  // Kyiv uses UTC+02:00 at both boundaries of this season.
  const seasonStart=Date.parse('2026-12-06T00:00:00+02:00');
  const seasonEnd=Date.parse('2027-01-15T00:00:00+02:00');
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
  let renderer, rendererRequest;
  const getRenderer=()=>rendererRequest||=(async()=>{
    const load=(url,css)=>new Promise((resolve,reject)=>{
      const node=document.createElement(css?'link':'script');
      if(css){node.rel='stylesheet';node.href=url}else node.src=url;
      node.onload=resolve;
      node.onerror=reject;
      document.head.append(node);
    });
    await Promise.all([load('/pqm_winter_render.js?sha256=92fb3ce6cbde350e6b900366cea91f8d914e8005365e66abd3675353424bf8e0',false),load('/pqm_winter.css?sha256=826df265d87c1fbd3ddb9d1beb5aa0d0679a8af4f2d43755424cddfa6afb8789',true)]);
    renderer=window.PqmWinterRender();
  })().catch(()=>{root.dataset.pqmWinter='off'});
  const view=document.querySelector('#workQueueView');
  function synchronizeSeason(){
    clearTimeout(seasonTimer);
    const now=Date.now();
    const available=(now>=seasonStart||root.dataset.pqmSandboxWinterEarlyAccess==='on')&&now<seasonEnd;
    const enabled=available&&preferred;
    winterPreference.disabled=!available;
    winterPreference.checked=enabled;
    if(enabled&&!renderer){
      if(!rendererRequest)void getRenderer().then(()=>{if(renderer)synchronizeSeason()});
    }else{
      root.dataset.pqmWinter=enabled?'on':'off';
      if(enabled)view.dataset.pqmWinter='on';
      else delete view.dataset.pqmWinter;
      renderer?.(enabled);
    }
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
