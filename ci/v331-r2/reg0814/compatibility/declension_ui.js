/* One existing-PQM editor. Values/rule heads are never cached across operations. */
window.PQMDeclension=(()=>{
 'use strict';
 const cases=['nominative','genitive','dative','accusative','instrumental','locative','vocative'];
 const labels=['Називний','Родовий','Давальний','Знахідний','Орудний','Місцевий','Кличний'];
 const compatibilityManualOnly=true;
 const types={legal_entity:'Юридична особа',fop:'ФОП',person:'Фізична особа / ПІБ',other:'Інше'};
 const origins={legacy_saved:'Раніше збережено',manual:'Уточнено вручну',reused:'Повторно використано',automatic:'Автоматична пропозиція',automatic_rule:'Мовне правило'};
 const escape=value=>String(value??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
 const id=()=>crypto.randomUUID();
 let bridge=null,sequence=0;
 const request=(path,method='GET',data)=>bridge.request('/api/declensions/'+path,{method,...(data===undefined?{}:{headers:{'Content-Type':'application/json'},body:JSON.stringify(data)})});
 function configure(value){bridge=value;}
 function dialog(title){
  const node=document.createElement('dialog');node.className='reg08-dialog';
  node.innerHTML=`<form method="dialog"><header><div><h2>${escape(title)}</h2><p class="muted" data-hint></p></div><button class="dialog-close" value="close" aria-label="Закрити">×</button></header><div class="reg08-scroll"></div><footer><span class="reg08-status" role="status" aria-live="polite"></span><button class="ghost" value="close">Скасувати</button><button type="button" class="primary" data-save>Зберегти</button></footer></form>`;
  const locked=document.documentElement.style.overflow;document.documentElement.style.overflow='hidden';
  node.addEventListener('close',()=>{document.documentElement.style.overflow=locked;node.remove();},{once:true});
  document.body.append(node);node.showModal();return node;
 }
 const grow=e=>{e.style.height='auto';e.style.height=Math.min(180,Math.max(48,e.scrollHeight))+'px';};
 async function open(options={}){
  const token=++sequence;
  let record=options.item?.record||null;
  const source=options.source_context?{source_context:options.source_context}:options.item?.id?{record_id:options.item.id}:
   {descriptor:{entity_type:options.item?.entity_type||'legal_entity',full_original:options.item?.original||'',short_original:null}};
  const node=dialog('Відмінювання · сумісний ручний режим'),body=node.querySelector('.reg08-scroll'),status=node.querySelector('[role=status]'),save=node.querySelector('[data-save]');
  body.textContent='Завантаження…';save.disabled=true;
  let context,proofs={},receipts={},initial={},fieldEpoch={},reviewSequence=0,required=[];
  try{
   if(source.descriptor&&!source.descriptor.full_original){
    body.innerHTML=`<label>Тип<select data-new-type>${Object.entries(types).map(([k,v])=>`<option value="${k}">${v}</option>`).join('')}</select></label><label>Повне найменування<textarea data-new-full rows="2"></textarea></label><label>Скорочене найменування (за наявності)<textarea data-new-short rows="2"></textarea></label><button type="button" class="ghost" data-next>Відкрити форми</button>`;
    body.querySelector('[data-next]').onclick=()=>{const full=body.querySelector('[data-new-full]').value;if(!full.trim())return;const next={entity_type:body.querySelector('[data-new-type]').value,original:full,short_original:body.querySelector('[data-new-short]').value};node.close();open({...options,item:next});};return;
   }
   if(source.descriptor&&options.item?.short_original)source.descriptor.short_original=options.item.short_original;
   context=await request('context','POST',source);
   if(token!==sequence||!node.open)return;
   if(context.authority!=='sqlite')throw new Error('Потрібний окремо погоджений перехід словника до SQLite. Робочий CSV не змінено.');
   record=context.record;
   required=context.requirements||options.requirements||[];
   const legacy=record?.record_kind==='legacy_name_only',d=context.descriptor;
   const kinds=legacy?['legacy']:['full','short'];
   const sourceName=kind=>record?.[kind+'_original']??d?.[kind+'_original'];
   const readOnly=options.readOnly||!bridge.canManage()||Boolean(record&&record.current_name_version_id!==record.name_version_id);
   save.hidden=readOnly;
   node.querySelector('[data-hint]').textContent=legacy?'Історичний запис без встановленого full/short та коду. Походження збережено.':
    `${types[record?.entity_type||d.entity_type]}${d?.identifier_text?' · '+d.identifier_text:''} · потрібні для обраного документа форми позначено`;
   const requiredKey=(kind,caseName)=>required.some(r=>(r.name_kind||'full')===(kind==='legacy'?'full':kind)&&r.grammatical_case===caseName);
   body.innerHTML=`<div class="reg08-columns">${kinds.map(kind=>{
    const original=sourceName(kind);
    return `<section class="reg08-name" data-name-kind="${kind}"><h3>${kind==='short'?'Скорочене найменування':kind==='legacy'?'Історичне найменування':'Повне найменування'}</h3><p class="reg08-original">${escape(original||'Джерело скороченої назви відсутнє')}</p>${!original?'':cases.map((c,i)=>{
     const key=kind+'.'+c,field=record?.fields?.[key]||context.reusable_fields?.[key]||context.legacy_matches?.[kind]?.fields?.['legacy.'+c];
     const value=field?.verification_state==='cleared'?'':field?.value_text||'';initial[key]=value;
     const needed=requiredKey(kind,c),missing=needed&&!value.trim();
     return `<label class="reg08-field ${needed?'reg08-needed':''} ${missing?'reg08-missing':''}" data-case="${c}" ${i>3&&!needed?'hidden':''}><span>${labels[i]}${needed?' · потрібний для документа':''}</span><textarea data-field="${key}" rows="2" ${readOnly?'readonly':''}>${escape(value)}</textarea><small data-origin>${field?escape(origins[field.value_origin]||field.value_origin)+(field.verification_state==='cleared'?' · явно очищено':' · збережено'):'Не збережено'}</small></label>`;
    }).join('')}</section>`;
   }).join('')}</div><div class="reg08-tools"><button type="button" class="ghost" data-extra>Орудний · місцевий · кличний</button><button type="button" class="ghost" data-generate ${(readOnly||compatibilityManualOnly)?'hidden':''}>Сформувати незаповнені</button><button type="button" class="ghost" data-history ${record?'':'hidden'}>Історія</button></div><label>Примітка<textarea data-note rows="2" ${readOnly?'readonly':''}>${escape(record?.note_text||'')}</textarea></label><label class="reg08-confirm" ${readOnly?'hidden':''}><input type="checkbox" data-confirm>Нові та змінені відмінкові форми перевірено <strong data-count></strong></label><div data-conflict role="alert"></div>`;
   const fields=()=>Object.fromEntries([...body.querySelectorAll('[data-field]')].map(e=>[e.dataset.field,e.value]));
   const changed=()=>Object.fromEntries(Object.entries(fields()).filter(([k,v])=>v!==initial[k]));
   const confirmBox=body.querySelector('[data-confirm]');
   function update(){
    const diff=changed(),count=Object.values(diff).filter(v=>v.trim()).length,clear=Object.values(diff).filter(v=>!v.trim()).length;
    if(record&&count&&Object.entries(diff).filter(([,v])=>v.trim()).every(([k])=>receipts[k]))confirmBox.checked=true;
    body.querySelector('[data-count]').textContent=`${count} нових/змінених${clear?' · очищення: '+clear:''}`;
    save.disabled=readOnly;
    for(const input of body.querySelectorAll('[data-field]')){
     input.closest('label').classList.toggle('reg08-missing',requiredKey(...input.dataset.field.split('.'))&&!(input.value.trim()&&(initial[input.dataset.field]===input.value||receipts[input.dataset.field])));
    }
   }
   body.querySelectorAll('[data-field]').forEach(input=>{grow(input);input.oninput=()=>{fieldEpoch[input.dataset.field]=(fieldEpoch[input.dataset.field]||0)+1;delete receipts[input.dataset.field];delete proofs[input.dataset.field];confirmBox.checked=false;++reviewSequence;input.closest('label').querySelector('[data-origin]').textContent='Уточнено вручну · ще не збережено';grow(input);update();};});
   body.querySelector('[data-extra]').onclick=()=>{body.querySelectorAll('[data-case]').forEach(e=>e.hidden=false);body.querySelectorAll('textarea').forEach(grow);};
   body.querySelector('[data-generate]').onclick=async()=>{
    if(compatibilityManualOnly)return;
    const before=fields(),epochs={...fieldEpoch};status.textContent='Формування…';
    try{
     const response=await request('preview','POST',record?{name_version_id:record.name_version_id}:source);
     if(!node.open)return;
     for(const input of body.querySelectorAll('[data-field]')){
      const key=input.dataset.field,result=response.forms[key];
      if(!input.closest('label').hidden&&(fieldEpoch[key]||0)===(epochs[key]||0)&&!before[key]?.trim()&&!input.value.trim()&&result?.status==='resolved'&&result.value){
       input.value=result.value;proofs[key]=response.provenance[key];delete receipts[key];
       input.closest('label').querySelector('[data-origin]').textContent=origins[result.source]||'Автоматична пропозиція · перевірте';grow(input);
      }
     }
     confirmBox.checked=false;update();status.textContent='Пропозиції не замінюють збережені форми або вашу чернетку.';
    }catch(error){status.textContent=error.message;}
   };
   confirmBox.onchange=async()=>{
    const current=++reviewSequence;
    if(!confirmBox.checked){receipts={};update();return;}
    if(!record){update();return;}
    try{const result=await request('review','POST',{name_version_id:record.name_version_id,fields:fields()});if(current===reviewSequence&&node.open&&confirmBox.checked){receipts={...receipts,...result.field_receipts};update();}}
    catch(error){confirmBox.checked=false;status.textContent=error.message;}
   };
   body.querySelector('[data-history]').onclick=async()=>{try{const data=await request('records/'+encodeURIComponent(record.name_version_id)+'/history');showHistory('Історія форм',[...(data.name_versions||[]).map(v=>'Версія найменування '+v.version_no+' · '+(v.full_original||v.legacy_original)+(v.short_original?' · '+v.short_original:'')),...(data.name_history||data.forms).map(r=>`${r.version_no?'Версія '+r.version_no+' · ':''}${r.name_kind} · ${labels[cases.indexOf(r.grammatical_case)]} · ${r.value_text??'Очищено'} · ${origins[r.value_origin]||r.value_origin}${r.confirmed_by?' · '+r.confirmed_by:''}${r.confirmed_at?' · '+r.confirmed_at:''}`)]);}catch(error){status.textContent=error.message;}};
   save.onclick=async()=>{
    const diff=changed();
    if(Object.values(diff).some(v=>v.trim())&&!confirmBox.checked){status.textContent='Підтвердьте перевірку нових та змінених форм.';return;}
    const clear=Object.values(diff).some(v=>!v.trim());
    if(clear&&!window.confirm('Явно очистити зазначені форми? Для документів вони стануть недоступними; історія збережеться.'))return;
    const enabled=[...node.querySelectorAll('input,textarea,select,button')].map(e=>[e,e.disabled]);
    for(const [element]of enabled)element.disabled=true;
    try{
     if(!record){const created=await request('name-versions','POST',{...source,descriptor_digest:context.descriptor_digest,expected_identity_revision:context.identity_revision,reuse_digest:context.reuse_digest,request_id:id()});record=created.record;initial=Object.fromEntries(Object.entries(record.fields).map(([k,v])=>[k,v.value_text||'']));}
     const values=fields(),review=await request('review','POST',{name_version_id:record.name_version_id,fields:values});
     const result=await request('records/'+encodeURIComponent(record.name_version_id),'PATCH',{expected_revision:record.edit_revision,request_id:id(),fields:values,
      statement_version:confirmBox.checked?review.statement_version:null,field_receipts:confirmBox.checked?review.field_receipts:receipts,clear_ack:clear,note_text:body.querySelector('[data-note]').value,
      provenance:Object.fromEntries(Object.entries(proofs).filter(([k,v])=>v))});
     record=result.record;status.textContent='Збережено';
     if(options.onSaved)await options.onSaved(result);
     if(bridge.saved)await bridge.saved(options,result);
     node.close('saved');
    }catch(error){
     status.textContent=error.message;
     if(error.httpStatus===409){const conflict=body.querySelector('[data-conflict]');conflict.textContent='Чернетку збережено у відкритій формі. Узгодьте актуальні значення.';
      if(error.current?.fields){const button=document.createElement('button');button.type='button';button.className='ghost';button.textContent='Отримати актуальні значення, зберігши мої правки';button.onclick=()=>{for(const input of body.querySelectorAll('[data-field]')){const k=input.dataset.field,oldHead=record.fields[k]?.form_revision_id,newHead=error.current.fields[k]?.form_revision_id;if(oldHead!==newHead){delete receipts[k];delete proofs[k];fieldEpoch[k]=(fieldEpoch[k]||0)+1;}if(input.value===initial[k])input.value=error.current.fields[k]?.value_text||'';initial[k]=error.current.fields[k]?.value_text||'';}record=error.current;confirmBox.checked=false;update();button.remove();};conflict.append(button);}}
    }finally{if(node.open)for(const [element,disabled]of enabled)element.disabled=disabled;}
   };
   update();
  }catch(error){body.textContent=error.message;status.textContent='Збереження недоступне';}
  return node;
 }
 function showHistory(title,lines){const node=dialog(title);node.querySelector('[data-save]').hidden=true;node.querySelector('.reg08-scroll').innerHTML='<ol>'+lines.map(v=>'<li>'+escape(v)+'</li>').join('')+'</ol>';return node;}
 async function loadRules(){
  const panel=document.getElementById('reg08Rules');
  if(!panel)return;
  panel.innerHTML='<p>Завантаження правил…</p>';
  try{
   const data=await request('rules');
   panel.innerHTML='<div class="reg08-tools"><h2>Мовні правила</h2><button type="button" class="primary" data-new-rule>+ Додати правило</button></div><p class="muted">Зміни діють із наступної операції формування без розгортання. Збережені індивідуальні форми не змінюються.</p><table class="reference-table"><thead><tr><th>Стан</th><th>Початкова фраза</th><th>Застосовність</th><th>Ревізія</th><th>Дії</th></tr></thead><tbody>'+data.rules.map(r=>`<tr data-rule-id="${escape(r.rule_id)}"><td>${r.active?'Активне':'Неактивне'}</td><td>${escape(r.match_text)}</td><td>${r.engine_source_key?'Чинні обмеження лапок і структури':'head_phrase'}</td><td>${r.edit_revision}</td><td><button type="button" class="ghost reg08-icon" data-rule-edit title="Редагувати правило" aria-label="Редагувати правило">✎</button><button type="button" class="ghost" data-rule-toggle>${r.active?'Вимкнути':'Увімкнути'}</button></td></tr>`).join('')+'</tbody></table><p role="status"></p>';
   panel.querySelector('[data-new-rule]').onclick=()=>editRule(null,data);
   for(const row of panel.querySelectorAll('[data-rule-id]')){
    const rule=data.rules.find(r=>r.rule_id===row.dataset.ruleId);
    row.querySelector('[data-rule-edit]').onclick=()=>editRule(rule,data);
    row.querySelector('[data-rule-toggle]').onclick=async()=>{try{await request('rules/'+encodeURIComponent(rule.rule_id),'PATCH',{...rulePayload(rule),active:!rule.active,expected_revision:rule.edit_revision,request_id:id(),registry_heads_digest:data.registry_heads_digest});await loadRules();}catch(error){panel.querySelector('[role=status]').textContent=error.message;}};
   }
  }catch(error){panel.textContent=error.message;}
 }
 function rulePayload(rule){return{match_text:rule.match_text,forms:Object.fromEntries(cases.map(c=>[c,rule[c]||''])),entity_types:Object.keys(types).filter((t,i)=>rule.entity_scope_mask&(1<<i)),name_kinds:['full','short'].filter((t,i)=>rule.name_kind_scope_mask&(1<<i)),active:Boolean(rule.active),comment:rule.comment||''};}
 function editRule(rule,registry){
  const node=dialog(rule?'Редагувати мовне правило':'Нове мовне правило'),body=node.querySelector('.reg08-scroll'),status=node.querySelector('[role=status]');
  const data=rule?rulePayload(rule):{match_text:'',forms:{},entity_types:['legal_entity'],name_kinds:['full','short'],active:false,comment:''};
  node.querySelector('[data-hint]').textContent=rule?.engine_source_key?'Перенесене правило · обмеження лапок і структури зберігаються. Усі дані доступні для редагування.':'Цілі слова · найдовший початок · незмінний хвіст · один прохід';
  body.innerHTML=`<label>Початкова фраза<input data-match value="${escape(data.match_text)}"></label><div class="reg08-columns">${cases.map((c,i)=>`<label>${labels[i]}<textarea data-rule-case="${c}" rows="2">${escape(data.forms[c]||'')}</textarea></label>`).join('')}</div><fieldset><legend>Тип контрагента</legend>${Object.entries(types).map(([k,v])=>`<label><input type="checkbox" data-entity="${k}" ${data.entity_types.includes(k)?'checked':''}>${v}</label>`).join('')}</fieldset><fieldset><legend>Найменування</legend>${['full','short'].map((k,i)=>`<label><input type="checkbox" data-kind="${k}" ${data.name_kinds.includes(k)?'checked':''}>${i?'Скорочене':'Повне'}</label>`).join('')}</fieldset><label class="reg08-confirm"><input type="checkbox" data-active ${data.active?'checked':''}>Активне (потрібні всі сім форм)</label><label>Примітка<textarea data-comment>${escape(data.comment)}</textarea></label><label>Приклад найменування<textarea data-example>${escape(data.match_text+' «ПРИКЛАД»')}</textarea></label><div class="reg08-tools"><button type="button" class="ghost" data-preview>Переглянути всі сім відмінків</button><button type="button" class="ghost" data-history ${rule?'':'hidden'}>Історія / повернути версію</button></div><div data-results></div>`;
  const payload=()=>({match_text:body.querySelector('[data-match]').value,forms:Object.fromEntries([...body.querySelectorAll('[data-rule-case]')].map(e=>[e.dataset.ruleCase,e.value])),entity_types:[...body.querySelectorAll('[data-entity]:checked')].map(e=>e.dataset.entity),name_kinds:[...body.querySelectorAll('[data-kind]:checked')].map(e=>e.dataset.kind),active:body.querySelector('[data-active]').checked,comment:body.querySelector('[data-comment]').value});
  body.querySelectorAll('textarea').forEach(e=>{grow(e);e.oninput=()=>grow(e);});
  body.querySelector('[data-preview]').onclick=async()=>{try{const result=await request('rules/preview','POST',{rule:payload(),rule_id:rule?.rule_id,test_name:body.querySelector('[data-example]').value});body.querySelector('[data-results]').innerHTML=cases.map((c,i)=>`<p><strong>${labels[i]}:</strong> ${escape(result.forms[c]??'Не застосовується')}</p>`).join('');status.textContent=result.conflicts.length?'Конфлікт: збереження заблоковано':'Попередній перегляд · не збережено';}catch(error){status.textContent=error.message;}};
  body.querySelector('[data-history]').onclick=async()=>{try{const versions=await request('rules/'+encodeURIComponent(rule.rule_id)+'/history');const history=showHistory('Історія мовного правила',versions.map(v=>`Ревізія ${v.revision_no} · ${v.match_text} · ${v.actor_ref} · ${v.event_at}`));const slot=history.querySelector('.reg08-scroll');for(const v of versions){const b=document.createElement('button');b.type='button';b.className='ghost';b.textContent='Повернути ревізію '+v.revision_no;b.onclick=async()=>{try{await request('rules/'+encodeURIComponent(rule.rule_id)+'/restore','POST',{restore_revision:v.rule_revision_id,expected_revision:rule.edit_revision,request_id:id(),registry_heads_digest:registry.registry_heads_digest});history.close();node.close();await loadRules();}catch(error){history.querySelector('[role=status]').textContent=error.message;}};slot.append(b);}}catch(error){status.textContent=error.message;}};
  node.querySelector('[data-save]').onclick=async()=>{try{await request('rules'+(rule?'/'+encodeURIComponent(rule.rule_id):''),rule?'PATCH':'POST',{...payload(),expected_revision:rule?.edit_revision||0,request_id:id(),registry_heads_digest:registry.registry_heads_digest});node.close('saved');await loadRules();}catch(error){status.textContent=error.message;}};
 }
 return{configure,open,loadRules,editRule};
})();
