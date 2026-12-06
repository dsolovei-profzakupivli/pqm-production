/* Account-owned appearance only. No storage, auth, API or business state. */
(()=>{
  const normalize=value=>value==='dark'?'dark':'light';
  function apply(value){
    let theme=normalize(value);
    const sheet=document.getElementById('personalThemeStyles');
    const unavailable=theme==='dark'&&sheet&&!sheet.sheet;
    if(unavailable)theme='light';
    document.documentElement.dataset.theme=theme;
    if(document.body)document.body.dataset.theme=theme;
    for(const logo of document.querySelectorAll('img.prod-brand-initials,img.sandbox-brand-initials')){
      const source=theme==='dark'?'/assets/pqm-brand-mark-prod-dark.svg?sha256=253796aa5217f902f5601409693321e39aa82e9163f4b25070c313edb23dbdfa':'/assets/pqm-brand-mark-prod.svg?sha256=6ccda68d10975de087aefdce0eb599e34c00564da1f236fa5ce99cd6a7552c3f';
      if(logo.getAttribute('src')!==source){
        const image=new Image();
        image.onload=()=>{if(document.documentElement.dataset.theme===theme)logo.setAttribute('src',source)};
        image.src=source;
      }
    }
    const status=document.getElementById('accountThemeStatus');
    if(status){status.hidden=!unavailable;status.textContent=unavailable?'Не вдалося завантажити темну тему. Залишено світле оформлення.':''}
    return theme;
  }
  function install(){
    if(document.getElementById('accountColorScheme'))return;
    const anchor=document.getElementById('accountDensity')?.closest('label');
    if(!anchor)return;
    const label=document.createElement('label');
    label.innerHTML='Тема оформлення<select id="accountColorScheme"><option value="light">Світла</option><option value="dark">Темна</option></select><small id="accountThemeStatus" role="status" hidden></small>';
    anchor.after(label);
  }
  globalThis.PqmThemeUI=Object.freeze({normalize,apply,install});
})();
