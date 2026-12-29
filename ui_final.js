/* Presentation installation and existing read-only filter entry points only. */
(()=>{
  const $=selector=>document.querySelector(selector);
  let auditTimer;
  document.querySelectorAll('[data-audit-filter]').forEach(input=>input.addEventListener('input',()=>{
    clearTimeout(auditTimer);auditController().invalidate();auditPage=1;auditTimer=setTimeout(loadAudit,400);
  }));
  $('#mainNav').addEventListener('click',event=>{const button=event.target.closest('button');if(button?.id.endsWith('Nav')&&$('#auditDialog').open)$('#auditDialog').close()},true);
  $('#auditDialog').addEventListener('close',()=>{clearTimeout(auditTimer);auditController().invalidate()});
  const frameworkToolbar=$('#frameworkAnalyticsView .frameworks-toolbar');
  if(frameworkToolbar&&!$('#frameworksReset')){
    const reset=document.createElement('button');reset.id='frameworksReset';reset.type='button';reset.textContent='×';reset.className='ghost pqm-filter-reset';reset.title='Скинути всі фільтри';reset.setAttribute('aria-label',reset.title);
    reset.onclick=()=>{for(const id of ['frameworksSearch','frameworksStatus','frameworksDk','frameworksDateFrom','frameworksDateTo'])$('#'+id).value='';frameworkPage=1;loadFrameworkAnalytics()};
    frameworkToolbar.insertBefore(reset,frameworkToolbar.querySelector('.system-width-button'));
  }
  const statusCards={pending:['status','Очікує рішення'],admitted:['status','Допущено'],rejected:['status','Відхилено'],registry_active:['registry','Активний'],registry_inactive:['registry','Неактивний'],marketplace_empty:['marketplace','__empty__'],marketplace_admit:['marketplace','admit'],marketplace_reject:['marketplace','reject']};
  const controls={status:['statusFilter','Статус'],registry:['registryStatusFilter','Будь-який стан у відборі'],marketplace:['marketplaceDecisionFilter','Дія на майданчику']};
  function paintStatusCards(){for(const [key,[axis,value]] of Object.entries(statusCards)){const card=document.querySelector(`[data-kpi-card="${key}"]`);if(card){const active=filterSelections[axis].size===1&&filterSelections[axis].has(value);card.classList.toggle('active',active);card.setAttribute('aria-pressed',String(active))}}}
  for(const [key,[axis,value]] of Object.entries(statusCards)){
    const card=document.querySelector(`[data-kpi-card="${key}"]`);if(!card)continue;
    card.setAttribute('role','button');card.tabIndex=0;
    const activate=()=>{const set=filterSelections[axis],same=set.size===1&&set.has(value);set.clear();if(!same)set.add(value);filterDrafts[axis]?.clear();for(const v of set)filterDrafts[axis]?.add(v);const [id,label]=controls[axis];document.querySelectorAll(`#${id} input[type="checkbox"]`).forEach(input=>input.checked=set.has(input.value));paintStatusCards();page=1;statsSignature='';updateMultiSummary(id,label,set,v=>axis==='marketplace'?marketplaceFilterLabels[v]||v:v);loadRows()};
    card.onclick=activate;card.onkeydown=event=>{if(event.key==='Enter'||event.key===' '){event.preventDefault();activate()}};
  }
  const watched=new WeakSet();
  function layoutCards(group){
    const cards=[...group.children].filter(node=>node.matches('button')),count=cards.length;
    if(group.classList.contains('category-summary-cards')){
      const columns=String(Math.max(4,Math.min(7,count)));
      if(group.style.getPropertyValue('--category-columns')!==columns)group.style.setProperty('--category-columns',columns);
      return;
    }
    if(!count||!group.clientWidth)return;
    const canvas=document.createElement('canvas'),context=canvas.getContext('2d');
    let minimum=150;
    for(const card of cards){const span=card.querySelector('span');if(span){context.font=getComputedStyle(span).font;minimum=Math.max(minimum,Math.ceil(context.measureText(span.textContent).width)+28)}}
    const available=(group.clientWidth-12*(count-1))/count;
    const basis=count<=5&&available>=minimum?Math.min(184,available):Math.max(184,minimum);
    const next=basis+'px';if(group.style.getPropertyValue('--card-basis')!==next)group.style.setProperty('--card-basis',next);
  }
  const resize=new ResizeObserver(entries=>entries.forEach(({target})=>layoutCards(target)));
  // Shared three-text-line disclosure. No source truncation or business requests.
  const compactObserved=new Set();
  let compactTextId=0;
  function measureCompact(text){
    const box=text.parentElement,button=box.querySelector('.pqm-expand-toggle');
    if(!text.getClientRects().length)return;
    const compact=Boolean(text.closest('#operationalTaskDialog .operational-registry-list'));
    const overflow=text.scrollHeight>parseFloat(getComputedStyle(text).lineHeight)*(compact?1:3)+1;
    if(button.hidden===overflow)button.hidden=!overflow;
    if(!overflow&&box.classList.contains('is-expanded')){box.classList.remove('is-expanded');button.setAttribute('aria-expanded','false');button.textContent='Розгорнути'}
  }
  const compactResize=new ResizeObserver(entries=>entries.forEach(({target})=>measureCompact(target)));
  // F21: reserve the actual viewport interval, including notices and service UI.
  const viewportPanels=['edrMonitoringView','suppliersView','applicationsView','operationalTasksView','frameworkAnalyticsView','referencesView'];
  const viewportObserved=new WeakSet();
  const viewportResize=new ResizeObserver(()=>queueInstall());
  function placeContextNotice(){
    const notice=$('#nazkRefreshRequiredNotice');if(!notice)return;
    const visible=id=>{const e=$('#'+id);return e&&!e.hidden?e:null};
    const view=viewportPanels.map(visible).find(Boolean)||visible('historyView');
    if(!view)return;
    const host=view.id==='operationalTasksView'?$('#operationalHeadingActions'):view.id==='edrMonitoringView'?view.querySelector('.module-heading>div:first-child'):view.querySelector('.module-heading,.page-heading');
    if(host&&notice.parentElement!==host){notice.open=false;host.prepend(notice);if(view.id!=='operationalTasksView')host.append(notice)}
  }
  function fitTableViewport(){
    placeContextNotice();
    const scale=Number(getComputedStyle(document.body).zoom)||1;
    const banner=$('#sandboxWarning');
    const bottom=banner?.getClientRects().length?Math.min(innerHeight,banner.getBoundingClientRect().top):innerHeight;
    for(const id of viewportPanels){
      const panel=$('#'+id);if(!panel||panel.hidden)continue;
      if(id==='referencesView'&&!['referenceNazk','referenceAmcu'].some(key=>!$('#'+key)?.hidden)){
        panel.removeAttribute('data-v332-viewport');panel.style.removeProperty('--pqm-table-available-height');continue;
      }
      panel.setAttribute('data-v332-viewport','');
      panel.querySelectorAll('.table-card>.table-scroll,.supplier-table-card>.supplier-table-scroll,.data-module-table>.table-scroll,.reference-records-scroll').forEach((records,index)=>{
        if(!records.id)records.id=`pqmTableRecords-${id}-${index}`;
      });
      const height=Math.max(0,(bottom-panel.getBoundingClientRect().top)/scale)+'px';
      if(panel.style.getPropertyValue('--pqm-table-available-height')!==height)panel.style.setProperty('--pqm-table-available-height',height);
      for(const node of [panel,...panel.children,banner,$('.topbar'),$('#nazkRefreshRequiredNotice')]){
        if(node&&!viewportObserved.has(node)){viewportObserved.add(node);viewportResize.observe(node)}
      }
    }
  }
  function installTableText(){
    document.querySelectorAll('#edrMonitoringView:not([hidden]) [data-edr-column="supplier_name"]').forEach(cell=>{
      const chip=cell.querySelector(':scope>.manual-classification-chip'),action=cell.querySelector(':scope>.supplier-classification-action');
      if(chip&&action){const line=document.createElement('span');line.className='pqm-edr-type-line';chip.before(line);line.append(chip,action)}
    });
    document.querySelectorAll('main[data-v332-viewport]:not([hidden]) tbody').forEach(body=>{
      if(!body.getClientRects().length)return;
      const walk=document.createTreeWalker(body,NodeFilter.SHOW_TEXT),nodes=[];
      while(walk.nextNode()){
        const node=walk.currentNode,parent=node.parentElement;
        if(node.textContent.trim().length>32&&['TD','STRONG','A','DIV','SPAN','SMALL'].includes(parent.tagName)&&!parent.closest('.pqm-expandable,button,summary')&&!parent.closest('#applicationsTable [data-column-key="participant"]')){
          const range=document.createRange();range.selectNodeContents(node);
          const line=parseFloat(getComputedStyle(parent).lineHeight)||parseFloat(getComputedStyle(parent).fontSize)*1.4;
          if(range.getBoundingClientRect().height>line*3+1)nodes.push(node);
        }
      }
      for(const text of nodes){
        const parent=text.parentElement,anchor=parent.closest('a'),unit=anchor&&anchor.textContent.trim()===text.textContent.trim()?anchor:text;
        const wrap=document.createElement('span'),content=document.createElement('span'),toggle=document.createElement('button');
        wrap.className='pqm-expandable';content.className='pqm-expandable-text';toggle.type='button';toggle.className='pqm-expand-toggle';toggle.hidden=true;toggle.textContent='Розгорнути';toggle.setAttribute('aria-expanded','false');
        unit.before(wrap);content.append(unit);wrap.append(content,toggle);
      }
    });
  }
  function installCompactText(){
    for(const text of compactObserved){if(!text.isConnected){compactResize.unobserve(text);compactObserved.delete(text)}}
    document.querySelectorAll('.pqm-expandable-text').forEach(text=>{
      if(!compactObserved.has(text)){
        compactObserved.add(text);compactResize.observe(text);
        const box=text.parentElement,button=box.querySelector('.pqm-expand-toggle');
        if(!text.id)text.id='pqm-compact-text-'+(++compactTextId);
        button.setAttribute('aria-controls',text.id);
        button.onclick=event=>{event.stopPropagation();const expanded=box.classList.toggle('is-expanded');button.setAttribute('aria-expanded',String(expanded));button.textContent=expanded?'Згорнути':'Розгорнути'};
        button.onkeydown=event=>{if(event.key==='Enter'||event.key===' ')event.stopPropagation()};
      }
      measureCompact(text);
    });
  }
  function install(){
    fitTableViewport();
    installTableText();
    installCompactText();
    paintStatusCards();
    const history=$('#historyView');if(history&&!history.hidden){const scale=Number(getComputedStyle(document.body).zoom)||1;const height=Math.max(240,(innerHeight-history.getBoundingClientRect().top-36)/scale)+'px';if(history.style.height!==height)history.style.height=height}
    document.querySelectorAll('#workQueueView .qualification-summary-cards,#workQueueView .publication-control-cards').forEach(group=>{if(!watched.has(group)){watched.add(group);resize.observe(group)}layoutCards(group)});
    document.querySelectorAll('dialog').forEach(dialog=>{
      const header=dialog.querySelector('header');if(header&&typeof installViewportDrag==='function')installViewportDrag(dialog,dialog,header);
    });
  }
  let queued=false;
  function queueInstall(){if(queued)return;queued=true;requestAnimationFrame(()=>{queued=false;install()})}
  install();
  new MutationObserver(queueInstall).observe(document.body,{childList:true,subtree:true,attributes:true,attributeFilter:['hidden','open']});
  window.addEventListener('resize',install);
  document.fonts?.ready.then(install);
})();
