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
  const sheet = () => byId('googleReaderSheet').value;
  const payload = () => ({sheet:sheet(),cycle_id:current.cycle_id,preview_revision:current.revision});
  const post = (path, body) => request(`${API}/supplier-edr-sync${path}`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
  function lastText(value) {
    if (!value) return 'Ще не синхронізовано';
    return `${formatReaderDate(value.at)} · успішно ${number(value.successful)}; оновлено ${number(value.updated)}; без змін ${number(value.unchanged)}; конфлікти ${number(value.conflicts)}; застарілі ${number(value.skipped_stale)}`;
  }
  function formatReaderDate(value,known) {
    const raw=String(value||'');if(!raw)return '∅';
    const day=raw.match(/^(\d{4})-(\d{2})-(\d{2})$/);
    if(day)return `${day[3]}.${day[2]}.${day[1]}`;
    const date=new Date(raw);if(!Number.isFinite(date.getTime()))return raw;
    if(known===false)return new Intl.DateTimeFormat('uk-UA',{timeZone:'Europe/Kyiv',day:'2-digit',month:'2-digit',year:'numeric'}).format(date);
    const text=new Intl.DateTimeFormat('uk-UA',{timeZone:'Europe/Kyiv',day:'2-digit',month:'2-digit',year:'numeric',hour:'2-digit',minute:'2-digit',second:'2-digit',hourCycle:'h23'}).format(date);
    const millis=raw.match(/\.([0-9]+)(?:Z|[+-]\d{2}:\d{2})?$/);
    return text+(millis?` · мілісекунди .${millis[1]}`:'');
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
      const valueText=(key,value,side)=>key==='I'?formatReaderDate(value,item.verification_precision?.[side]):value||'∅';
      const changes=Object.entries(item.changes||{}).map(([key,value])=>`<li><strong>${esc(labels[key]||key)}:</strong> <span title="${esc(item.before?.[key]||'')}">${esc(valueText(key,item.before?.[key],'pqm'))}</span> → <span title="${esc(value||'')}">${esc(valueText(key,value,'google'))}</span></li>`).join('');
      const conflicts=(item.conflicts||[]).map(conflict=>`<li><strong>${esc(labels[conflict.field]||'Код / аркуш')}:</strong> ${esc(conflict.reason)}<br>PQM: <span title="${esc(conflict.pqm||'')}">${esc(valueText(conflict.field,conflict.pqm,'pqm'))}</span> · Google: <span title="${esc(conflict.google||'')}">${esc(valueText(conflict.field,conflict.google,'google'))}</span></li>`).join('');
      const url=String(item.url||'');
      return `<article class="google-reader-item"><header><strong>${esc(item.code)} · ${esc(item.name)}</strong><span>Preview · ${esc(states[item.status]||item.status)}</span></header><p class="google-reader-verification"><span title="${esc(item.before?.I||'')}">Перевірка PQM: ${esc(formatReaderDate(item.before?.I,item.verification_precision?.pqm))}</span> · <span title="${esc(item.source?.I||'')}">Google: ${esc(formatReaderDate(item.source?.I,item.verification_precision?.google))}</span></p>${outcomes.get(item.code)?`<p><strong>Apply:</strong> ${esc(outcomes.get(item.code))}</p>`:''}${changes||conflicts?`<p class="muted">${conflicts?'Виявлені розбіжності':current.result?'Погоджений Preview':'Заплановані зміни'}</p><ul>${changes}${conflicts}</ul>`:`<p>${esc(item.reason||'Бізнес-поля не потребують запису')}</p>`}${url.startsWith('https://docs.google.com/spreadsheets/')?`<a href="${esc(url)}" target="_blank" rel="noopener">Відкрити рядок Google Sheets</a>`:''}</article>`;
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
    byId('googleReaderApply').textContent=data.phase==='completed'?'Оновлення завершено':summary.update?`Оновити ${number(summary.update)} постачальників · без змін ${number(summary.unchanged)}`:`Підтвердити ${number(summary.unchanged)} без змін`;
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
    if(['completed','failed'].includes(data.phase)) await window.PqmNazkRefreshNotice?.refresh();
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

// Display-only polling. This never starts a registry update, task or scheduler.
(async()=>{
  if(window.PqmBoot&&!await window.PqmBoot.afterAuthorization())return;
  if(window.PqmNazkRefreshNotice)return;
  const shell=document.getElementById('applicationShell');
  if(!shell)return;
  const banner=document.createElement('section');banner.id='nazkRefreshRequiredNotice';
  banner.className='request-warning';banner.hidden=true;banner.style.setProperty('display','none','important');banner.setAttribute('role','status');
  const title=document.createElement('strong');title.textContent='Необхідно оновити реєстр НАЗК';
  const message=document.createElement('p');banner.append(title,message);
  const header=shell.querySelector('.topbar');if(header)header.after(banner);else shell.prepend(banner);
  let sequence=0,seenRevision=-1;
  async function refresh(){
    const requested=++sequence;
    try{
      const response=await fetch('/api/nazk-refresh-required',{credentials:'same-origin',cache:'no-store'});
      if(!response.ok)return;
      const data=await response.json();
      if(requested!==sequence||data.revision<seenRevision)return;
      seenRevision=data.revision;
      message.textContent=`Під час синхронізації актуалізовано інформацію про керівників ${Number(data.suppliers)} постачальників. Оновіть реєстр НАЗК для актуалізації операційних задач.`;
      banner.hidden=!data.required;
      if(data.required)banner.style.removeProperty('display');else banner.style.setProperty('display','none','important');
      banner.dataset.suppliers=String(data.suppliers);
    }catch{/* Retain the last displayed warning on a read/network failure. */}
  }
  window.PqmNazkRefreshNotice={refresh};
  await refresh();window.addEventListener('focus',refresh);
  setInterval(()=>{if(!document.hidden)void refresh()},10000);
})();
