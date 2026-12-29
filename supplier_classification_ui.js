const PqmSupplierClassification = (() => {
  const subjects = {
    nonexistent: 'Неіснуючі / тестові',
    individual_entrepreneur: 'ФОП', legal_entity: 'Юридична особа',
    branch: 'Філія / відокремлений підрозділ', representative_office: 'Представництво',
    joint_activity: 'Спільна діяльність за договором', association: 'Об’єднання учасників',
    other: 'Інший суб’єкт', unknown: 'Не визначено',
  };
  const residencies = { UA: 'Україна', nonresident: 'Нерезидент', unknown: 'Не визначено' };
  const dialog = document.getElementById('supplierClassificationDialog');
  const body = dialog.querySelector('#supplierClassificationBody');
  const scope = dialog.querySelector('#supplierClassificationScope');
  const save = dialog.querySelector('#supplierClassificationSave');
  const cancel = dialog.querySelector('#supplierClassificationCancel');
  const preview = dialog.querySelector('#supplierClassificationPreview');
  const bulk = document.getElementById('supplierClassificationBulkOpen');
  const registryActions = document.getElementById('supplierRegistryClassificationActions');
  const registryBulk = document.getElementById('supplierRegistryClassificationBulkOpen');
  let state = null;

  function allowed(key) {
    return currentMe?.permissions?.[`suppliers.${key}`] === true;
  }

  function options(values, selected) {
    return Object.entries(values).map(([key, label]) =>
      `<option value="${esc(key)}" ${key === selected ? 'selected' : ''}>${esc(label)}</option>`).join('');
  }

  function fields(subject = 'unknown', residency = 'UA') {
    return `<fieldset class="supplier-classification-fields"><legend>Ручне уточнення</legend>
      <label>Тип суб’єкта<select name="subject">${options(subjects, subject)}</select></label>
      <label>Резидентство<select name="residency">${options(residencies, residency)}</select></label></fieldset>`;
  }

  function updateResidency() {
    const subject = body.querySelector('[name="subject"]');
    const residency = body.querySelector('[name="residency"]');
    if (!subject || !residency) return;
    const unused = subject.value === 'nonexistent';
    residency.closest('label').hidden = unused;
    residency.disabled = unused;
  }
  body.addEventListener('change', event => {
    if (event.target.name === 'subject') updateResidency();
  });

  function decision() {
    return { subject_type: body.querySelector('[name="subject"]').value,
      residency: body.querySelector('[name="subject"]').value === 'nonexistent' ? 'unknown' : body.querySelector('[name="residency"]').value };
  }

  function post(path, payload) {
    return request(`${API}${path}`, { method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload) });
  }

  function show(next, title) {
    state = next;
    scope.textContent = title;
    for (const button of [save, cancel, preview]) {
      button.hidden = true;
      button.disabled = false;
    }
    if (!dialog.open) dialog.showModal();
  }

  function historyLabel(value) {
    if(!value)return '—';
    if(value.supplier_type_compact)return value.supplier_type_compact;
    const labels={nonexistent:'Неіснуючі / тестові',legal_entity:'ЮО',individual_entrepreneur:'ФОП',foreign_legal_entity:'ЮО',branch:'Філія',representative_office:'Представництво',joint_activity:'Спільна діяльність',association:'Об’єднання',other:'Інше',unknown:'Не визначено'};
    if(value.subject_type==='nonexistent')return labels.nonexistent;
    const country=value.registration_country_code|| (/^[A-Z]{2}$/.test(value.residency||'')?value.residency:value.residency==='nonresident'?'нерезидент':'—');
    return [labels[value.subject_type]||value.subject_type||'Не визначено',country].join(' · ');
  }

  // Presentation only: never changes effective classification or manual priority.
  function presentationState(data) {
    const effective=data.effective;
    if(effective.subject_type==='nonexistent')return effective.source==='manual'?'manual':'unknown';
    if(effective.subject_type==='unknown'||effective.residency==='unknown')return 'unknown';
    return effective.source==='manual'?'manual':'automatic';
  }

  async function openSingle(code, supplierName = '', options = {}) {
    const current = { code, onUpdate: options.onUpdate };
    show(current, [supplierName, `Код ${code}`].filter(Boolean).join(' · '));
    body.innerHTML = '<p class="muted supplier-classification-message" role="status">Завантаження класифікації…</p>';
    try {
      const data = await request(`${API}/supplier-classifications/${encodeURIComponent(code)}`);
      if (state !== current || !dialog.open) return;
      current.data = data;
      const { automatic, effective, manual, history } = data;
      const events = history.map(event => `<li>№${event.revision} · ${esc({set:'Встановлено',change:'Змінено',cancel:'Скасовано'}[event.action])}
        · ${esc(historyLabel(event.old_value))} → ${esc(historyLabel(event.new_value))}
        · ${esc(formatOfficerName(event.changed_officer_name))} · ${esc(displayDate(event.changed_at))}</li>`).join('');
      const manualLabel = manual ? `${esc(historyLabel(manual))}<small>${esc(formatOfficerName(manual.changed_officer_name)||manual.changed_by||'—')}</small><small>${esc(displayDate(manual.changed_at))}</small>` : 'Немає';
      body.innerHTML = `<dl class="operational-facts supplier-classification-facts">
        <div class="supplier-classification-automatic"><dt>Автоматично</dt><dd>${esc(historyLabel(automatic))}</dd></div>
        <div class="supplier-classification-manual" data-manual-present="${Boolean(manual)}"><dt>Ручне рішення</dt><dd>${manualLabel}</dd></div>
        <div class="supplier-classification-effective" data-classification-tone="${presentationState(data)}"><dt>Ефективний тип</dt><dd><span title="${esc(effective.registration_country_name||'')}">${esc(historyLabel(effective))}</span></dd></div>
        <div><dt>Підсумкова група</dt><dd>${esc(effective.google_group_label)}</dd></div>
        <div><dt>Цільовий аркуш</dt><dd>${esc(effective.subject_type==='nonexistent'?'Не підлягає синхронізації з Google':(effective.target_sheet || 'Не визначено'))}</dd></div>
        <div><dt>Ревізія</dt><dd>${Number(effective.revision)}</dd></div></dl>
        <p class="supplier-classification-reason"><strong>Причина автоматичної класифікації</strong><br>${esc(automatic.reason_label || 'Потрібна перевірка типу постачальника')}</p>
        ${allowed('classification') ? fields(effective.subject_type, effective.residency) : ''}
        ${events ? `<details><summary>Історія рішень · ${history.length}</summary><ul>${events}</ul></details>` : ''}`;
      updateResidency();
      save.textContent = 'Зберегти';
      save.hidden = !allowed('classification');
      cancel.hidden = !allowed('classification') || !manual;
    } catch (error) {
      if (state === current) body.innerHTML = `<p class="request-warning supplier-classification-message supplier-classification-error" role="alert">${esc(manualClassificationErrorMessage(error))}</p>`;
    }
  }

  async function mutate(current, action, message) {
    if (current.busy) return;
    current.busy = save.disabled = cancel.disabled = preview.disabled = true;
    const operation = {};
    const notify = event => { if (current.code && typeof current.onUpdate === 'function') current.onUpdate({ ...event, code: current.code, operation }); };
    let response;
    notify({ state: 'loading', expectedRevision: current.data?.effective?.revision ?? -1 });
    try {
      response = await action();
    } catch (error) {
      notify({ state: 'error' });
      if (state !== current) return;
      toast(manualClassificationErrorMessage(error), 'error');
      if (error.httpStatus === 409) {
        if (current.codes) resetPreview();
        else if (dialog.open) await openSingle(current.code, '', { onUpdate: current.onUpdate });
      }
      return;
    } finally {
      current.busy = false;
      if (state === current) {
        save.disabled = current.codes ? !current.rows?.length : false;
        cancel.disabled = preview.disabled = false;
      }
    }
    notify({ state: 'ready', classification: response?.item?.supplier_code === current.code ? response.classification : undefined });
    if (state === current && dialog.open) dialog.close();
    toast(message, 'success');
    window.dispatchEvent(new CustomEvent('pqm:classification-applied',{detail:{code:current.code}}));
    statsSignature = '';
    invalidateRegistryStats();
    if (!$('#applicationsView').hidden) void loadRows();
    if ($('#suppliersView')?.hidden === false) void loadQualifiedSuppliersFiltered();
  }

  function changeSingle(operation) {
    const current = state;
    if (!current?.data || current.busy || !allowed('classification')) return;
    const { manual, effective } = current.data;
    if (operation === 'cancel' && !window.confirm(`Повернути автоматичну класифікацію для ${current.code}?`)) return;
    if (operation === 'set' && manual && !window.confirm(`Замінити ручне рішення для ${current.code}?`)) return;
    const payload = { operation, expected_revision: effective.revision,
      ...(operation === 'set' ? { ...decision(), confirm_replace: Boolean(manual) } : {}) };
    return mutate(current, () => post(`/suppliers/${encodeURIComponent(current.code)}/classification`, payload),
      operation === 'cancel' ? 'Ручне рішення скасовано' : 'Тип постачальника збережено');
  }

  function resetPreview() {
    state.rows = null;
    save.hidden = true;
    body.querySelector('[data-classification-preview]').replaceChildren();
  }

  function openBulk(selection) {
    const codes = [...selection].sort();
    if (!allowed('classification') || !codes.length) return;
    show({ codes }, `Вибрано постачальників ${codes.length}`);
    body.innerHTML = `<label>Дія <select name="operation"><option value="set">Встановити або змінити тип</option>
      <option value="cancel">Скасувати ручні уточнення</option></select></label>
      ${fields()}<div data-classification-preview aria-live="polite"></div>`;
    updateResidency();
    body.querySelector('[name="operation"]').onchange = event => {
      body.querySelector('fieldset').hidden = event.target.value === 'cancel';
      resetPreview();
    };
    body.querySelector('fieldset').onchange = resetPreview;
    preview.hidden = false;
  }

  async function previewBulk() {
    const current = state;
    if (!current?.codes || current.busy || !allowed('classification')) return;
    resetPreview();
    const operation = body.querySelector('[name="operation"]').value;
    const change = operation === 'set' ? decision() : {};
    const payload = { supplier_codes: current.codes, ...(operation === 'set' ? change : { operation }) };
    const result = body.querySelector('[data-classification-preview]');
    const controls = [...body.querySelectorAll('select')];
    preview.disabled = current.busy = true;
    for (const input of controls) input.disabled = true;
    result.textContent = 'Формування попереднього перегляду…';
    try {
      const response = await post('/supplier-classifications/bulk/preview', payload);
      if (state !== current || !dialog.open) return;
      current.rows = operation === 'cancel' ? response.items.filter(item => item.manual_decision_exists) : response.items;
      current.operation = operation;
      current.change = change;
      const results = current.rows.map(item => `<li><code>${esc(item.supplier_code)}</code> ·
        ${esc(item.previous_type_label)} → <strong>${esc(item.new_type_label)}</strong></li>`).join('');
      current.confirm = operation === 'cancel' || response.manual_replacements > 0;
      result.innerHTML = results ? `<ul class="supplier-classification-preview">${results}</ul>${current.confirm
        ? '<label><input name="confirm" type="checkbox"> Підтверджую зміну наведених ручних рішень</label>' : ''}`
        : '<p>Ручних рішень для скасування немає.</p>';
      save.textContent = 'Застосувати';
      save.hidden = !results;
      save.disabled = current.confirm;
      const confirmation = result.querySelector('[name="confirm"]');
      if (confirmation) confirmation.onchange = () => { save.disabled = !confirmation.checked; };
    } catch (error) {
      if (state === current) result.textContent = manualClassificationErrorMessage(error);
    } finally {
      current.busy = false;
      if (state === current) preview.disabled = false;
      for (const input of controls) input.disabled = false;
      updateResidency();
    }
  }

  function applyBulk() {
    const current = state;
    if (!current?.rows?.length || current.busy || !allowed('classification')) return;
    const confirmed = body.querySelector('[name="confirm"]')?.checked === true;
    if (current.confirm && !confirmed) return;
    const decisions = current.rows.map(item => ({ supplier_code: item.supplier_code,
      expected_revision: item.expected_revision, ...current.change }));
    return mutate(current, () => post('/supplier-classifications/bulk/apply', {
      operation: current.operation, confirm_replace: confirmed, decisions,
    }), 'Масове уточнення збережено');
  }

  function addAction(container, code, { profile = false, selectionSlot = null, compact = false, supplierName = '' } = {}) {
    if (!container || !code || !allowed('read') || container.querySelector('.supplier-classification-action')) return;
    const action = document.createElement('button');
    action.type = 'button';
    action.className = 'ghost supplier-classification-action';
    const canEdit = allowed('classification');
    const label = compact && !canEdit ? 'Переглянути класифікацію' : 'Тип постачальника';
    action.textContent = canEdit ? '✎' : 'ⓘ';
    action.classList.add('pqm-icon-control');
    action.title=label;action.setAttribute('aria-label',label);
    if (compact) {
      action.title = label;
      action.setAttribute('aria-label', label);
    }
    action.onclick = event => { event.stopPropagation(); void openSingle(code, supplierName); };
    if (selectionSlot && canEdit) {
      const checkbox = document.createElement('input');
      checkbox.type = 'checkbox';
      checkbox.className = 'supplier-registry-check';
      checkbox.checked = supplierRegistrySelectedCodes.has(code);
      checkbox.setAttribute('aria-label', `Вибрати ${code}`);
      checkbox.onchange = () => {
        if (checkbox.checked) supplierRegistrySelectedCodes.add(code);
        else supplierRegistrySelectedCodes.delete(code);
        updateSupplierRegistrySelection();
      };
      selectionSlot.prepend(checkbox);
    }
    if (profile) container.prepend(action);
    else container.append(action);
  }

  function updateBulk() {
    bulk.hidden = !allowed('classification') || !edrMonitoringSelected.size;
  }

  function updateRegistrySelection() {
    const selectable = allowed('read') && allowed('classification');
    registryActions.hidden = !selectable;
    document.getElementById('supplierRegistrySelectPage').hidden = !selectable;
    registryBulk.disabled = !supplierRegistrySelectedCodes.size;
  }

  bulk.onclick = () => openBulk(edrMonitoringSelected);
  registryBulk.onclick = () => openBulk(supplierRegistrySelectedCodes);
  preview.onclick = previewBulk;
  save.onclick = () => state?.codes ? applyBulk() : changeSingle('set');
  cancel.onclick = () => changeSingle('cancel');
  dialog.addEventListener('close', () => { if (!dialog.open) state = null; });
  return { compact:historyLabel, presentationState, openSingle, addAction, updateBulk, updateRegistrySelection };
})();
