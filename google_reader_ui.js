/* Manual sheet-local Reader cycles. Google transport remains server-side GET only. */
(() => {
  const dialog = document.getElementById('googleReaderDialog');
  const byId = id => document.getElementById(id);
  const card = document.querySelector('.google-runtime-panel');
  const labels = {D:'ПІБ для перевірки',E:'Статус ЄДР',G:'Рішення про припинення',I:'Перевірка',J:'Дата запису',K:'Номер запису',L:'УО',M:'Примітка Google',N:'Повна назва',O:'Скорочена назва'};
  const states = {update:'До оновлення',unchanged:'Без змін',conflict:'Конфлікт',unusable:'Не зіставлено'};
  const number = value => Number(value || 0).toLocaleString('uk-UA');
  const phases = {idle:'Сформуйте Preview обраного аркуша.',loading:'Читання всього аркуша Google Sheets…',ready:'Preview готовий. Перегляньте зміни перед підтвердженням.',applying:'Застосування погодженого плану…',completed:'Apply завершено.',failed:'Операція завершилася помилкою. Підтверджені результати збережено.',canceled:'Preview скасовано.'};
  let current = {phase:'idle'}, page = 1, timer, generation = 0;
  const readbackCycles=new Set();
  const sheet = () => byId('googleReaderSheet').value;
  const payload = () => ({sheet:sheet(),cycle_id:current.cycle_id,preview_revision:current.revision});
  const post = (path, body) => request(`${API}/supplier-edr-sync${path}`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
  function lastText(value) {
    if (!value) return 'Ще не синхронізовано';
    return `${formatReaderDate(value.at)} · успішно ${number(value.successful)}; оновлено ${number(value.updated)}; без змін ${number(value.unchanged)}; конфлікти ${number(value.conflicts)}; застарілі ${number(value.skipped_stale)}`;
  }
  function formatReaderDate(value,known) {
    const raw=String(value??'');if(!raw)return '∅';
    const day=raw.match(/^(\d{4})-(\d{2})-(\d{2})$/);if(day)return `${day[3]}.${day[2]}.${day[1]}`;
    const uk=raw.match(/^(\d{2})\.(\d{2})\.(\d{4})$/);if(uk)return raw;
    const serial=/^[0-9]+(?:\.[0-9]+)?$/.test(raw)&&Number(raw)>=2&&Number(raw)<=2958465;
    if(/^[+-]?[0-9]+(?:\.[0-9]+)?$/.test(raw)&&!serial)return 'Дата не визначена';
    const date=serial?new Date(Date.UTC(1899,11,30)+Math.round(Number(raw)*86400000)):new Date(raw);
    if(!Number.isFinite(date.getTime()))return 'Дата не визначена';
    const timeZone=serial?'UTC':'Europe/Kyiv',options={timeZone,day:'2-digit',month:'2-digit',year:'numeric'};
    if(known!==false&&(!serial||Number(raw)%1))Object.assign(options,{hour:'2-digit',minute:'2-digit',hourCycle:'h23'});
    return new Intl.DateTimeFormat('uk-UA',options).format(date);
  }
  function renderLast(sheets) {
    for (const [name,id] of [['ФОП','readerLastFop'],['ЮО','readerLastLegal']]) {
      const value=sheets?.[name]?.last_success;
      if(byId(id))byId(id).innerHTML=`<th>${name}</th>${value?`<td>${esc(formatReaderDate(value.at))}</td>${['successful','updated','unchanged','conflicts','skipped_stale'].map(key=>`<td>${number(value[key])}</td>`).join('')}`:'<td colspan="6">Ще не синхронізовано</td>'}`;
    }
  }
  const renderRuntime = renderGoogleRuntimeState;
  renderGoogleRuntimeState = function(feature={}) {
    renderRuntime(feature);
    if(card){const scheduler=byId('schedulerJobs')?.closest('.scheduler-status-panel');if(scheduler&&card.previousElementSibling!==scheduler)scheduler.after(card);}
    const automation=byId('sandboxAutomationControl');
    if(automation)byId('schedulerJobs')?.closest('.scheduler-status-panel')?.append(automation);
    if (feature.reader_sheets) renderLast(feature.reader_sheets);
  };
  loadSupplierEdrStatus = async function() {
    const button=byId('edrMonitoringSync');
    if (role()!=='admin') {if(button) button.hidden=true; return {};}
    try {
      const data=await request(`${API}/supplier-edr-sync-status`);
      supplierEdrOauth=data.oauth||{};
      if(button){button.hidden=false;button.textContent='Google → PQM';button.disabled=!supplierEdrOauth.enabled||!supplierEdrOauth.configured;button.title=supplierEdrOauth.message||'Ручна синхронізація обраного аркуша';}
      renderLast(data.sheets);
      return data;
    } catch(error) {if(button) button.title=error.message; return {};}
  };
  function renderRows() {
    const filter=byId('googleReaderFilter').value,query=byId('googleReaderSearch').value.trim().toLocaleLowerCase('uk-UA');
    const skipped=new Map((current.result?.skipped_stale_items||[]).map(item=>[item.code,item.reason]));
    const errors=new Map((current.result?.error_items||[]).map(item=>[item.code,item.error]));
    const planned=current.items||[];
    const outcomes=new Map(planned.map((item,index)=>[item.code,!current.result?'':item.status==='conflict'?'Конфлікт: пропущено':item.status==='unusable'?'Код не зіставлено':skipped.has(item.code)?skipped.get(item.code):errors.has(item.code)?'Помилка: '+errors.get(item.code):index>=Number(current.processed||0)?'Ще не опрацьовано':item.status==='update'?'Зміни застосовано':'Підтверджено без змін']));
    const items=planned.filter(item=>(filter==='all'||item.status===filter||filter==='stale'&&skipped.has(item.code)||filter==='error'&&errors.has(item.code))&&(!query||`${item.code} ${item.name}`.toLocaleLowerCase('uk-UA').includes(query)));
    const pages=Math.max(1,Math.ceil(items.length/20));page=Math.max(1,Math.min(page,pages));
    byId('googleReaderPage').textContent=`${page} / ${pages} · ${number(items.length)} постачальників`;
    byId('googleReaderPrev').disabled=page<=1;byId('googleReaderNext').disabled=page>=pages;
    byId('googleReaderRows').innerHTML=items.slice((page-1)*20,page*20).map(item=>{
      const valueText=(key,value,side)=>key==='I'?formatReaderDate(item.verification_dates?.[side]||value,item.verification_precision?.[side]):key==='J'?displayDateOnly(value)||'∅':value||'∅';
      const changes=Object.entries(item.changes||{}).map(([key,value])=>`<li><strong>${esc(labels[key]||key)}:</strong> <span title="${esc(item.before?.[key]||'')}">${esc(valueText(key,item.before?.[key],'pqm'))}</span> → <span title="${esc(value||'')}">${esc(valueText(key,value,'google'))}</span></li>`).join('');
      const context=item.classification_context;
      const classificationText=context?`Аркуш Google: ${context.actual_sheet||'∅'} · автоматичний тип: ${context.automatic_entity_type||'∅'} · підсумковий тип: ${context.entity_type||'∅'} · група: ${context.google_sheet_group||'∅'} · очікуваний аркуш: ${context.target_sheet||'немає'}`:'';
      const conflicts=(item.conflicts||[]).map(conflict=>`<li><strong>${esc(labels[conflict.field]||'Код / аркуш')}:</strong> ${esc(conflict.reason)}${conflict.field==='B'&&context?`<br>${esc(classificationText)}`:'<br>PQM:'} <span title="${esc(conflict.pqm||'')}">${esc(conflict.field==='B'&&context?'':valueText(conflict.field,conflict.pqm,'pqm'))}</span>${conflict.field==='B'&&context?'':' · Google:'} <span title="${esc(conflict.google||'')}">${esc(conflict.field==='B'&&context?'':valueText(conflict.field,conflict.google,'google'))}</span></li>`).join('');
      const url=String(item.url||'');
      return `<article class="google-reader-item"><header><strong>${esc(item.code)} · ${esc(item.name)}</strong><span>Preview · ${esc(states[item.status]||item.status)}</span></header><p class="google-reader-verification"><span title="${esc(item.before?.I||'')}">Перевірка PQM: ${esc(formatReaderDate(item.verification_dates?.pqm||item.before?.I,item.verification_precision?.pqm))}</span> · <span title="${esc(item.source?.I||'')}">Google: ${esc(formatReaderDate(item.verification_dates?.google||item.raw_source?.I||item.source?.I,item.verification_precision?.google))}</span></p>${outcomes.get(item.code)?`<p><strong>Apply:</strong> ${esc(outcomes.get(item.code))}</p>`:''}${changes||conflicts?`<p class="muted">${conflicts?'Виявлені розбіжності':current.result?'Погоджений Preview':'Заплановані зміни'}</p><ul>${changes}${conflicts}</ul>`:`<p>${esc(item.reason||'Бізнес-поля не потребують запису')}</p>`}${url.startsWith('https://docs.google.com/spreadsheets/')?`<a href="${esc(url)}" target="_blank" rel="noopener">Відкрити рядок Google Sheets</a>`:''}</article>`;
    }).join('')||'<p class="muted">Немає записів за цими умовами.</p>';
  }
  function render(data) {
    current=data;
    dialog.classList.toggle('v331-reader-has-items',Array.isArray(data.items));
    byId('googleReaderLastSuccess').textContent=`Остання успішна синхронізація ${sheet()}: ${lastText(data.last_success)}`;
    const busy=['loading','applying'].includes(data.phase),ready=data.phase==='ready',summary=data.summary||{},result=data.result;
    byId('googleReaderPhase').textContent=`${phases[data.phase]||data.phase}${data.total!=null?` ${number(data.processed)} / ${number(data.total)}`:''}`;
    const progress=byId('googleReaderProgress');progress.hidden=!busy;
    if(data.phase==='applying'&&data.total){progress.max=data.total;progress.value=data.processed||0;}else progress.removeAttribute('value');
    const metrics=result?{Успішно:result.successful,'Бізнес-дані оновлено':result.updated,'Без змін':result.unchanged,Конфлікти:result.conflicts,'Зміни після Preview':result.skipped_stale,'Помилки постачальників':result.errors}:{'Унікальних кодів':summary.processed,'До оновлення':summary.update,'Без змін':summary.unchanged,Конфлікти:summary.conflict,'Не зіставлено':summary.unusable,'Рядки без коректного коду':summary.invalid_rows};
    if(data.error)metrics['Помилка операції']=1;
    byId('googleReaderSummary').innerHTML=Object.entries(metrics).map(([label,value])=>`<article><span>${esc(label)}</span><strong>${number(value)}</strong></article>`).join('');
    const fieldCounts=result?.fields||summary.fields||{};
    if(Object.keys(fieldCounts).length) byId('googleReaderSummary').insertAdjacentHTML('beforeend',`<p class="google-reader-field-totals">${result?'Фактично змінено':'Заплановано за полями'}: ${Object.entries(fieldCounts).map(([key,count])=>`${esc(labels[key]||key)} — ${number(count)}`).join('; ')}</p>`);
    const error=[data.error,...(result?.error_items||[]).slice(0,20).map(item=>`${item.code}: ${item.error}`)].filter(Boolean).join('\n');
    byId('googleReaderError').hidden=!error;byId('googleReaderError').textContent=error;
    byId('googleReaderPreview').disabled=busy;
    byId('googleReaderApply').textContent=data.phase==='completed'?'Оновлення завершено':summary.update?`Оновити ${number(summary.update)} ${pqmCountWord(summary.update,['постачальника','постачальників','постачальників'])} · без змін ${number(summary.unchanged)}`:`Підтвердити ${number(summary.unchanged)} без змін`;
    byId('googleReaderApply').disabled=!ready||!(summary.update+summary.unchanged);
    byId('googleReaderCancel').disabled=!ready;
    byId('googleReaderExport').hidden=!summary.conflict||!data.revision;
    byId('googleReaderDetails').hidden=!Array.isArray(data.items);renderRows();
  }
  async function refresh() {
    const selected=sheet(),seq=++generation;
    let data=await request(`${API}/supplier-edr-sync-status?sheet=${encodeURIComponent(selected)}${Array.isArray(current?.items)?'&details=0':''}`);
    if(!Array.isArray(data.items)&&data.cycle_id!==current?.cycle_id&&!['loading','applying'].includes(data.phase)){
      data=await request(`${API}/supplier-edr-sync-status?sheet=${encodeURIComponent(selected)}&details=1`);
    }
    if(seq!==generation||selected!==sheet()) return;
    if(!data.items&&current?.items&&data.cycle_id===current.cycle_id)data.items=current.items;
    render(data);
    clearTimeout(timer);
    if(dialog.open&&['loading','applying'].includes(data.phase)) timer=setTimeout(()=>refresh().catch(showError),700);
    else if(['completed','failed'].includes(data.phase)) await loadSupplierEdrStatus();
    if(['completed','failed'].includes(data.phase)){
      if(data.result?.updated&&!readbackCycles.has(data.cycle_id)){await window.PqmReaderApplied(data);readbackCycles.add(data.cycle_id)}
      else await window.PqmNazkRefreshNotice?.refresh();
    }
  }
  function showError(error){byId('googleReaderError').textContent=error.message;byId('googleReaderError').hidden=false;}
  previewSupplierEdrSync=async function(){
    if(role()!=='admin')return;
    await loadSupplierEdrStatus();
    if(!supplierEdrOauth.authorized||supplierEdrReconnectRequired){await connectSupplierGoogle();return;}
    if(!dialog.open)dialog.showModal();
    await refresh().catch(showError);
  };
  byId('edrMonitoringSync').onclick=previewSupplierEdrSync;
  byId('googleReaderSheet').onchange=()=>{++generation;page=1;clearTimeout(timer);render({phase:'idle'});refresh().catch(showError);};
  byId('googleReaderPreview').onclick=async()=>{
    const selected=sheet();++generation;clearTimeout(timer);page=1;render({phase:'loading'});
    try{const data=await post('/preview',{sheet:selected});if(selected===sheet())render(data);await refresh();}catch(error){showError(error);byId('googleReaderPreview').disabled=false;}
  };
  byId('googleReaderApply').onclick=async()=>{
    const body={...payload(),confirmed:true};++generation;clearTimeout(timer);render({...current,phase:'applying'});
    try{await post('',body);await refresh();}catch(error){showError(error);await refresh().catch(showError);}
  };
  byId('googleReaderCancel').onclick=async()=>{try{await post('/cancel',payload());await refresh();}catch(error){showError(error);}};
  byId('googleReaderExport').onclick=async()=>{
    try {
      const response=await fetch(`${API}/supplier-edr-sync/conflicts.xlsx`,{method:'POST',credentials:'same-origin',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload())});
      if(!response.ok){const data=await response.json();throw new Error(data.error||'Не вдалося завантажити конфлікти');}
      const url=URL.createObjectURL(await response.blob()),link=document.createElement('a');link.href=url;link.download=`PQM_Google_${sheet()}_conflicts.xlsx`;link.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
    }catch(error){showError(error);}
  };
  byId('googleReaderPrev').onclick=()=>{page--;renderRows();};byId('googleReaderNext').onclick=()=>{page++;renderRows();};
  byId('googleReaderFilter').onchange=byId('googleReaderSearch').oninput=()=>{page=1;renderRows();};
  dialog.addEventListener('close',()=>{++generation;clearTimeout(timer);});
})();

// One persisted watermark, shared by all views. Reads never start a NAZK job.
(async()=>{
  if(window.PqmBoot&&!await window.PqmBoot.afterAuthorization())return;
  if(window.PqmNazkRefreshNotice)return;
  const shell=document.getElementById('applicationShell');if(!shell)return;
  const banner=document.createElement('details');banner.id='nazkRefreshRequiredNotice';banner.className='nazk-refresh-notice v332r1-context-notice';banner.hidden=true;banner.setAttribute('role','status');
  const summary=document.createElement('summary');summary.textContent='Необхідно оновити НАЗК';summary.className='v332r1-notice-summary';
  const detail=document.createElement('div');detail.className='v332r1-notice-detail';const title=document.createElement('strong');title.textContent='Необхідно оновити реєстр НАЗК';const message=document.createElement('p');detail.append(title,message);banner.append(summary,detail);
  shell.querySelector('.module-heading')?.append(banner);
  const indicator=document.createElement('button');indicator.type='button';indicator.id='nazkRefreshRequiredIndicator';indicator.className='pqm-icon-control';indicator.hidden=true;indicator.title='Необхідно оновити реєстр НАЗК';indicator.setAttribute('aria-label',indicator.title);indicator.textContent='НАЗК !';
  shell.querySelector('.service-nav')?.prepend(indicator);indicator.onclick=()=>{showModule('references');setReferenceTab('nazk')};
  // One context presentation follows the active workspace; state remains canonical.
  let sequence=0,seenRevision=-1,state=null,inflight=null;
  function paint(data){
    const text=`Під час синхронізації актуалізовано інформацію про керівників ${Number(data.suppliers)} ${pqmCountWord(data.suppliers,['постачальника','постачальників','постачальників'])}. Оновіть реєстр НАЗК для актуалізації операційних задач.`;
    message.textContent=text;banner.hidden=!data.required;banner.dataset.suppliers=String(data.suppliers);indicator.hidden=!data.required;if(!data.required)banner.open=false;
    const body=document.getElementById('supplierProfileBody'),code=body?.dataset.supplierCode;let note=body?.querySelector('[data-nazk-supplier-notice]');const needed=Boolean(code&&(data.supplier_codes||[]).includes(code));
    if(needed&&!note){note=document.createElement('p');note.dataset.nazkSupplierNotice='1';note.className='request-warning';body.prepend(note)}if(note){note.hidden=!needed;note.textContent='Необхідно оновити реєстр НАЗК. Поточний пошук у локальному реєстрі не є новим успішним оновленням.'}
  }
  function refresh(){
    if(inflight)return inflight;
    inflight=(async()=>{const requested=++sequence;try{const response=await fetch('/api/nazk-refresh-required',{credentials:'same-origin',cache:'no-store'});if(!response.ok)return;const data=await response.json();if(requested!==sequence||data.revision<seenRevision)return;seenRevision=data.revision;state=data;paint(data)}catch{/* Preserve the last confirmed warning on read failure. */}finally{inflight=null}})();return inflight;
  }
  window.PqmNazkRefreshNotice={refresh,get state(){return state}};
  await refresh();window.addEventListener('focus',refresh);setInterval(()=>{if(!document.hidden)void refresh()},10000);
})();
