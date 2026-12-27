/* Option Santé : vue intégrée au shell, jamais de page autonome. */
(function () {
  'use strict';
  function register() {
    if (!window.GestiModules || !window.GestiModules.register) return false;
    window.GestiModules.register('sante', { mount });
    return true;
  }

  function mount(root, context) {
    const view = root.querySelector('[data-sante-root]') || root;
    const recordDialog = root.querySelector('[data-sante-record-dialog]');
    const practitionerDialog = root.querySelector('[data-sante-practitioner-dialog]');
    const recordForm = root.querySelector('[data-sante-record-form]');
    const practitionerForm = root.querySelector('[data-sante-practitioner-form]');
    const recordError = root.querySelector('[data-sante-record-form-error]');
    const practitionerError = root.querySelector('[data-sante-practitioner-form-error]');
    const api = context.api, money = context.money, escapeHtml = context.escapeHtml;
    const fmtDate = context.fmtDate, showToast = context.showToast;
    const navigate = context.navigate || function () {};
    const readOnly = Boolean(context.readOnly);
    const disabled = readOnly ? 'disabled title="Démo en lecture seule"' : '';
    let disposed = false, records = [], archivedRecords = [], practitioners = [], archivedPractitioners = [];
    let members = [], specialties = [], kinds = [], summary = {}, detail = null;
    let editingRecordId = null, editingPractitionerId = null;
    let statusFilter = 'all', memberFilter = '', kindFilter = '', search = '';

    const statusOptions = selected => ['En cours', 'Terminé']
      .map(s => `<option ${s === selected ? 'selected' : ''}>${s}</option>`).join('');
    function heading(actions) {
      return `<div class="page-heading"><div>
        <p class="eyebrow">PROTECTION &amp; SANTÉ · OPTION SANTÉ</p><h1>Santé</h1>
        <p class="page-subtitle">Praticiens de la famille et ligne du temps médicale de chaque membre.</p>
      </div><div class="module-heading-actions">${actions || ''}</div></div>`;
    }
    function listActions() {
      return `<button type="button" class="button button-quiet" data-sante-new-practitioner ${disabled}>+ Praticien</button>
        <button type="button" class="button button-primary" data-sante-new-record ${disabled}><span class="plus">+</span>Ajouter une entrée médicale</button>`;
    }
    function visibleRecords() {
      const q = search.trim().toLowerCase();
      let rows = statusFilter === 'archives' ? archivedRecords : records;
      if (statusFilter === 'active') rows = rows.filter(r => r.status === 'En cours');
      if (statusFilter === 'done') rows = rows.filter(r => r.status === 'Terminé');
      if (memberFilter) rows = rows.filter(r => String(r.member_id || '') === memberFilter);
      if (kindFilter) rows = rows.filter(r => r.kind === kindFilter);
      if (q) rows = rows.filter(r => [r.title, r.kind, r.member_label, r.practitioner_name,
        r.practitioner_specialty, r.diagnosis, r.treatment, r.notes].join(' ').toLowerCase().includes(q));
      return rows;
    }
    function recordCard(r) {
      return `<article class="module-card" data-sante-open="${r.id}" tabindex="0" role="button" aria-label="Ouvrir l’entrée ${escapeHtml(r.title)}">
        <div class="module-card-head"><span class="module-badge ${r.status === 'En cours' ? 'is-current' : 'is-past'}">${escapeHtml(r.status)}</span>
        ${r.review_soon ? '<span class="module-badge is-upcoming">Suivi proche</span>' : ''}
        ${r.archived ? '<span class="module-badge is-past">Archivée</span>' : ''}</div>
        <h2>${escapeHtml(r.title)}</h2>
        <p class="module-card-meta">${escapeHtml([r.kind, r.member_label].filter(Boolean).join(' · '))}</p>
        <p class="module-card-meta">${escapeHtml([r.practitioner_name, r.practitioner_specialty].filter(Boolean).join(' · ') || 'Praticien à définir')}</p>
        <div class="module-card-figures">
          <div><span>DÉBUT</span><strong>${r.start_date ? escapeHtml(fmtDate(r.start_date)) : '—'}</strong></div>
          <div><span>${r.status === 'Terminé' ? 'FIN' : 'PROCHAIN SUIVI'}</span><strong>${r.status === 'Terminé' ? (r.end_date ? escapeHtml(fmtDate(r.end_date)) : '—') : (r.next_review_date ? escapeHtml(fmtDate(r.next_review_date)) : '—')}</strong></div>
          <div><span>DÉPENSES RATTACHÉES</span><strong>${money(r.expenses_total)}</strong><small>${r.expenses_count} opération(s)</small></div>
        </div>
        ${r.diagnosis ? `<p class="module-card-note">${escapeHtml(r.diagnosis)}</p>` : ''}
        <div class="module-card-actions">
          <label class="module-status-field"><span>Statut</span><select data-sante-status="${r.id}" ${disabled}>${statusOptions(r.status)}</select></label>
          <button type="button" class="button button-quiet module-small-button" data-sante-edit-record="${r.id}" ${disabled}>Modifier</button>
          <button type="button" class="button button-quiet module-small-button" data-sante-archive-record="${r.id}" data-archived="${r.archived ? 1 : 0}" data-title="${escapeHtml(r.title)}" ${disabled}>${r.archived ? 'Désarchiver' : 'Archiver'}</button>
        </div></article>`;
    }
    function practitionerRows() {
      const all = practitioners.concat(archivedPractitioners);
      if (!all.length) return `<div class="empty-state module-empty-inline"><strong>Aucun praticien</strong><span>Ajoutez le médecin traitant, le dentiste…</span></div>`;
      return `<div class="table-wrap"><table><thead><tr><th>PRATICIEN</th><th>CONTACT</th><th>ENTRÉES</th><th></th></tr></thead><tbody>
        ${all.map(p => {
          const count = records.concat(archivedRecords).filter(r => String(r.praticien_id) === String(p.id)).length;
          return `<tr><td><strong>${escapeHtml(p.name)}</strong><br><small>${escapeHtml([p.specialty, p.practice].filter(Boolean).join(' · '))}${p.archived ? ' · archivé' : ''}</small></td>
          <td>${escapeHtml([p.phone, p.email, p.address].filter(Boolean).join(' · ') || '—')}</td><td>${count}</td>
          <td class="align-right module-row-actions">
            <button type="button" class="button button-quiet module-small-button" data-sante-edit-practitioner="${p.id}" ${disabled}>Modifier</button>
            <button type="button" class="button button-quiet module-small-button" data-sante-archive-practitioner="${p.id}" data-archived="${p.archived ? 1 : 0}" data-title="${escapeHtml(p.name)}" ${disabled}>${p.archived ? 'Désarchiver' : 'Archiver'}</button>
            <button type="button" class="button button-danger-soft module-small-button" data-sante-delete-practitioner="${p.id}" data-title="${escapeHtml(p.name)}" ${disabled}>Supprimer</button>
          </td></tr>`;
        }).join('')}</tbody></table></div>`;
    }
    function renderList() {
      const rows = visibleRecords();
      const tabs = [['all', 'Toutes'], ['active', 'En cours'], ['done', 'Terminées'], ['archives', 'Archives']];
      view.innerHTML = `${heading(listActions())}
        <div class="loan-summary module-summary" aria-label="Résumé Santé">
          <article class="loan-stat"><span>ENTRÉES EN COURS</span><strong>${summary.active_records || 0}</strong><small>${summary.current_records || 0} entrées courantes</small></article>
          <article class="loan-stat"><span>MEMBRES SUIVIS</span><strong>${summary.members || 0}</strong><small>${summary.finished_records || 0} entrée(s) terminée(s)</small></article>
          <article class="loan-stat"><span>PRATICIENS</span><strong>${summary.practitioners || 0}</strong><small>praticiens courants</small></article>
          <article class="loan-stat"><span>SUIVIS ≤ 60 JOURS</span><strong>${summary.review_soon_count || 0}</strong><small>${money(summary.expenses_total || 0)} de dépenses rattachées</small></article>
        </div>
        <section class="panel module-toolbar-panel">
          <div class="module-filter-tabs" role="tablist" aria-label="Filtrer les entrées médicales">
            ${tabs.map(([id, label]) => `<button type="button" class="module-filter-tab ${statusFilter === id ? 'is-active' : ''}" data-sante-filter="${id}">${label}</button>`).join('')}
          </div>
          <div class="form-grid module-filters">
            <label class="field"><span>Recherche</span><input type="search" data-sante-search value="${escapeHtml(search)}" placeholder="Pathologie, traitement, praticien…"></label>
            <label class="field"><span>Membre</span><select data-sante-member-filter><option value="">Tous</option>
              ${members.map(m => `<option value="${m.id}" ${String(m.id) === memberFilter ? 'selected' : ''}>${escapeHtml(m.name)}</option>`).join('')}</select></label>
            <label class="field"><span>Type</span><select data-sante-kind-filter><option value="">Tous les types</option>
              ${kinds.map(k => `<option ${k === kindFilter ? 'selected' : ''}>${escapeHtml(k)}</option>`).join('')}</select></label>
          </div>
        </section>
        ${rows.length ? `<div class="module-card-grid">${rows.map(recordCard).join('')}</div>`
          : `<section class="panel property-empty"><div class="empty-state"><div class="empty-illustration">♥</div>
             <strong>${statusFilter === 'archives' ? 'Aucune entrée archivée' : 'Aucune entrée dans ce filtre'}</strong>
             <span>Les données médicales déjà en base sont reprises à l’activation ; ajoutez une entrée si besoin.</span></div></section>`}
        <section class="panel"><div class="panel-heading"><div><div class="section-kicker">ANNUAIRE</div><h2>Praticiens de la famille</h2></div>
          <button type="button" class="button button-quiet" data-sante-new-practitioner ${disabled}>+ Praticien</button></div>
          ${practitionerRows()}</section>
        <footer class="page-footer">GestiMénage <span>·</span> Option Santé intégrée à l’application.</footer>`;
    }
    async function loadList(openCreate, initialFilter, initialMember) {
      const data = await api('/api/modules/sante/records');
      if (disposed) return;
      records = data.records || []; archivedRecords = data.archived_records || [];
      practitioners = data.practitioners || []; archivedPractitioners = data.archived_practitioners || [];
      members = data.members || []; specialties = data.specialties || []; kinds = data.record_kinds || [];
      summary = data.summary || {};
      if (initialFilter) statusFilter = initialFilter;
      if (initialMember) memberFilter = String(initialMember);
      renderList();
      if (openCreate) openRecordDialog();
    }
    function infoRows(r) {
      const rows = [['Membre', r.member_label], ['Type', r.kind], ['Statut', r.status],
        ['Praticien', [r.practitioner_name, r.practitioner_specialty].filter(Boolean).join(' · ')],
        ['Début', r.start_date && fmtDate(r.start_date)], ['Fin', r.end_date && fmtDate(r.end_date)],
        ['Prochain suivi', r.next_review_date && fmtDate(r.next_review_date)]].filter(([, v]) => v);
      return `<div class="module-info-grid">${rows.map(([l, v]) => `<div><span>${l}</span><strong>${escapeHtml(v)}</strong></div>`).join('')}</div>
        ${r.diagnosis ? `<p class="module-comments"><strong>Diagnostic / constat.</strong> ${escapeHtml(r.diagnosis)}</p>` : ''}
        ${r.treatment ? `<p class="module-comments"><strong>Traitement / conduite à tenir.</strong> ${escapeHtml(r.treatment)}</p>` : ''}
        ${r.notes ? `<p class="module-comments">${escapeHtml(r.notes)}</p>` : ''}`;
    }
    function documentsSection(data) {
      const rows = data.documents.length ? `<div class="table-wrap"><table><tbody>${data.documents.map(d => {
        const url = /^https?:\/\//i.test(d.reference || '');
        return `<tr><td><strong>${escapeHtml(d.label)}</strong>${d.reference ? `<br><small>${url ? `<a href="${escapeHtml(d.reference)}" target="_blank" rel="noopener noreferrer">${escapeHtml(d.reference)}</a>` : escapeHtml(d.reference)}</small>` : ''}</td>
        <td class="align-right module-row-actions"><button type="button" class="button button-quiet module-small-button" data-sante-edit-document="${d.id}" ${disabled}>Modifier</button>
        <button type="button" class="button button-quiet module-small-button" data-sante-delete-document="${d.id}" ${disabled}>Supprimer</button></td></tr>`;
      }).join('')}</tbody></table></div>` : '<div class="empty-state module-empty-inline"><strong>Aucun document référencé</strong><span>Ordonnance, résultat, compte rendu… en lien ou référence, sans image en base.</span></div>';
      return `<section class="panel"><div class="panel-heading"><div><div class="section-kicker">DOCUMENTS</div><h2>Documents et références</h2></div>
        <span class="panel-badge">${data.documents.length} RÉFÉRENCE${data.documents.length > 1 ? 'S' : ''}</span></div>${rows}
        <form data-sante-document-form class="module-inline-form"><input type="hidden" name="id"><div class="form-grid">
        <label class="field"><span>Libellé</span><input name="label" maxlength="200" placeholder="Ex. Compte rendu"></label>
        <label class="field"><span>Lien ou référence</span><input name="reference" maxlength="1000" placeholder="https://… ou dossier NAS"></label></div>
        <p class="form-error" data-sante-child-error role="alert"></p>
        <div class="panel-actions"><button type="submit" class="button button-primary" data-sante-document-submit ${disabled}>Ajouter le document</button></div></form></section>`;
    }
    function expensesSection(data) {
      const rows = data.expenses.length ? `<div class="table-wrap"><table><thead><tr><th>DATE</th><th>OPÉRATION</th><th class="align-right">MONTANT</th><th></th></tr></thead><tbody>
        ${data.expenses.map(e => `<tr><td>${escapeHtml(fmtDate(e.date))}</td><td>${escapeHtml(e.label)}${e.origin ? `<br><small>${escapeHtml(e.origin)}</small>` : ''}</td>
        <td class="align-right amount expense">${money(e.amount)}</td>
        <td class="align-right"><button type="button" class="button button-quiet module-small-button" data-sante-unlink="${e.link_id}" ${disabled}>Détacher</button></td></tr>`).join('')}
        </tbody></table></div>` : '<div class="empty-state module-empty-inline"><strong>Aucune dépense rattachée</strong><span>Le rattachement est facultatif et sans double comptage avec les autres modules.</span></div>';
      return `<section class="panel"><div class="panel-heading"><div><div class="section-kicker">DÉPENSES RÉELLES</div><h2>Dépenses rattachées</h2></div>
        <span class="panel-badge">${data.expenses.length} OPÉRATION${data.expenses.length > 1 ? 'S' : ''}</span></div>${rows}
        <form data-sante-link-form class="module-inline-form"><div class="form-grid">
        <label class="field field-wide"><span>Opération existante</span><select name="transaction_id" required>
        ${data.candidates.length ? data.candidates.map(e => `<option value="${e.id}">${escapeHtml(fmtDate(e.date))} · ${escapeHtml(e.label)} · ${money(e.amount)}</option>`).join('') : '<option value="">Aucune opération disponible</option>'}
        </select></label></div><p class="form-error" data-sante-child-error role="alert"></p>
        <div class="panel-actions"><button type="submit" class="button button-primary" ${data.candidates.length && !readOnly ? '' : 'disabled'}>Rattacher</button></div></form></section>`;
    }
    function renderDetail(data) {
      detail = data; members = data.members || members; specialties = data.specialties || specialties;
      kinds = data.record_kinds || kinds; practitioners = data.practitioners || practitioners;
      const r = data.record;
      view.innerHTML = `<div class="page-heading"><div>
        <p class="eyebrow">PROTECTION &amp; SANTÉ · OPTION SANTÉ</p><h1>${escapeHtml(r.title)}</h1>
        <p class="page-subtitle">${escapeHtml([r.kind, r.member_label, r.practitioner_name].filter(Boolean).join(' · '))}</p></div>
        <div class="module-heading-actions">
          <label class="module-status-field"><span>Statut</span><select data-sante-status="${r.id}" ${disabled}>${statusOptions(r.status)}</select></label>
          <button type="button" class="button button-quiet" data-sante-edit-current ${disabled}>Modifier</button>
          <button type="button" class="button button-quiet" data-sante-archive-record="${r.id}" data-archived="${r.archived ? 1 : 0}" data-title="${escapeHtml(r.title)}" ${disabled}>${r.archived ? 'Désarchiver' : 'Archiver'}</button>
          <button type="button" class="button button-danger-soft" data-sante-delete-current ${disabled}>Supprimer</button>
          <button type="button" class="button button-quiet" data-sante-back>← ${r.archived ? 'Archives' : 'Toutes les entrées'}</button>
        </div></div>
        ${r.archived ? `<section class="panel module-archived-banner"><strong>Entrée archivée</strong><span>Hors liste principale et totaux courants, dossier complet consultable. Le statut « ${escapeHtml(r.status)} » est conservé.</span></section>` : ''}
        <div class="loan-summary module-summary module-summary-detail">
          <article class="loan-stat"><span>STATUT</span><strong>${escapeHtml(r.status)}</strong><small>${escapeHtml(r.kind)}</small></article>
          <article class="loan-stat"><span>MEMBRE</span><strong>${escapeHtml(r.member_label)}</strong><small>${escapeHtml(r.practitioner_name || 'Praticien à définir')}</small></article>
          <article class="loan-stat"><span>PROCHAIN SUIVI</span><strong>${r.next_review_date ? escapeHtml(fmtDate(r.next_review_date)) : '—'}</strong><small>${r.review_soon ? 'dans les 60 jours' : r.start_date ? `depuis le ${escapeHtml(fmtDate(r.start_date))}` : ''}</small></article>
          <article class="loan-stat"><span>DÉPENSES RATTACHÉES</span><strong>${money(r.expenses_total)}</strong><small>${r.expenses_count} opération(s)</small></article>
        </div>
        <section class="panel"><div class="panel-heading"><div><div class="section-kicker">DOSSIER</div><h2>Suivi médical</h2></div></div>${infoRows(r)}</section>
        ${expensesSection(data)}${documentsSection(data)}
        <footer class="page-footer">GestiMénage <span>·</span> Option Santé intégrée à l’application.</footer>`;
    }
    async function loadDetail(id) {
      const data = await api(`/api/modules/sante/records/${id}`);
      if (!disposed) renderDetail(data);
    }
    const currentId = () => {
      const m = String(context.subroute || '').match(/^record\/(-?\d+)$/);
      return m ? m[1] : null;
    };
    function fillForm(form, item) {
      form.reset();
      if (item) for (const [name, value] of Object.entries(item)) {
        const field = form.elements[name]; if (field) field.value = value ?? '';
      }
    }
    function openRecordDialog(record) {
      if (!recordDialog || !recordForm) return;
      editingRecordId = record ? record.id : null;
      fillForm(recordForm, record);
      const member = root.querySelector('[data-sante-member-select]');
      if (member) { member.innerHTML = members.map(m => `<option value="${m.id}">${escapeHtml(m.name)}</option>`).join('');
        member.value = record && record.member_id ? String(record.member_id) : (memberFilter || (members[0] ? String(members[0].id) : '')); }
      const kind = root.querySelector('[data-sante-kinds]');
      if (kind) { kind.innerHTML = kinds.map(k => `<option>${escapeHtml(k)}</option>`).join(''); if (record) kind.value = record.kind; }
      const practitioner = root.querySelector('[data-sante-practitioner-select]');
      if (practitioner) { practitioner.innerHTML = '<option value="">À définir</option>' + practitioners.concat(archivedPractitioners)
        .map(p => `<option value="${p.id}">${escapeHtml(p.name)} · ${escapeHtml(p.specialty)}</option>`).join('');
        practitioner.value = record && record.praticien_id ? String(record.praticien_id) : ''; }
      root.querySelector('[data-sante-record-dialog-title]').textContent = record ? 'Modifier l’entrée médicale' : 'Nouvelle entrée médicale';
      root.querySelector('[data-sante-record-submit]').textContent = record ? 'Enregistrer' : 'Créer l’entrée';
      if (recordError) recordError.textContent = '';
      if (!recordDialog.open) recordDialog.showModal();
      recordForm.elements.title.focus();
    }
    function openPractitionerDialog(practitioner) {
      if (!practitionerDialog || !practitionerForm) return;
      editingPractitionerId = practitioner ? practitioner.id : null;
      fillForm(practitionerForm, practitioner);
      const specialty = root.querySelector('[data-sante-specialties]');
      if (specialty) { specialty.innerHTML = specialties.map(s => `<option>${escapeHtml(s)}</option>`).join('');
        if (practitioner) specialty.value = practitioner.specialty; }
      root.querySelector('[data-sante-practitioner-dialog-title]').textContent = practitioner ? 'Modifier le praticien' : 'Nouveau praticien';
      root.querySelector('[data-sante-practitioner-submit]').textContent = practitioner ? 'Enregistrer' : 'Créer le praticien';
      if (practitionerError) practitionerError.textContent = '';
      if (!practitionerDialog.open) practitionerDialog.showModal();
      practitionerForm.elements.name.focus();
    }
    const closeRecord = () => { if (recordDialog && recordDialog.open) recordDialog.close(); };
    const closePractitioner = () => { if (practitionerDialog && practitionerDialog.open) practitionerDialog.close(); };

    async function submitDialog(event, form, errorBox, base, editingId, label, close) {
      event.preventDefault(); if (errorBox) errorBox.textContent = '';
      try {
        const payload = Object.fromEntries(new FormData(form));
        await api(editingId ? `${base}/${editingId}` : base, {
          method: editingId ? 'PUT' : 'POST', headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(payload),
        });
        close(); showToast(label);
        if (currentId() && base.endsWith('/records')) await loadDetail(currentId());
        else if (context.subroute === 'new') navigate('');
        else await loadList(false);
      } catch (error) { if (errorBox) errorBox.textContent = error.message; }
    }
    function fillChild(selector, item, submitSelector, label) {
      const form = view.querySelector(selector); if (!form || !item) return;
      fillForm(form, item);
      const submit = form.querySelector(submitSelector); if (submit) submit.textContent = label;
      form.scrollIntoView({ behavior: 'smooth', block: 'center' });
    }
    async function childSubmit(event, selector, path, label) {
      const form = event.target.closest(selector); if (!form) return false;
      event.preventDefault();
      const payload = Object.fromEntries(new FormData(form));
      const childId = payload.id; delete payload.id;
      const errorBox = form.querySelector('[data-sante-child-error]');
      if (errorBox) errorBox.textContent = '';
      try {
        await api(`/api/modules/sante/records/${currentId()}/${path}${childId ? `/${childId}` : ''}`, {
          method: childId ? 'PUT' : 'POST', headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(payload),
        });
        showToast(label); await loadDetail(currentId());
      } catch (error) { if (errorBox) errorBox.textContent = error.message; }
      return true;
    }
    async function onSubmit(event) {
      if (await childSubmit(event, '[data-sante-document-form]', 'documents', 'Document enregistré.')) return;
      if (await childSubmit(event, '[data-sante-link-form]', 'expenses', 'Dépense rattachée à l’entrée.')) return;
    }
    async function deleteChild(path, id, label) {
      try { await api(`/api/modules/sante/records/${currentId()}/${path}/${id}`, { method: 'DELETE' });
        showToast(label); await loadDetail(currentId());
      } catch (error) { showToast(error.message, true); }
    }
    async function patchRecord(id, payload, label) {
      await api(`/api/modules/sante/records/${id}`, { method: 'PATCH',
        headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload) });
      showToast(label);
    }
    async function onClick(event) {
      const filter = event.target.closest('[data-sante-filter]');
      if (filter) { statusFilter = filter.dataset.santeFilter; renderList(); return; }
      if (event.target.closest('[data-sante-new-record]')) { navigate('new'); return; }
      if (event.target.closest('[data-sante-new-practitioner]')) { openPractitionerDialog(); return; }
      if (event.target.closest('[data-sante-close]')) { closeRecord(); if (context.subroute === 'new') navigate(''); return; }
      if (event.target.closest('[data-sante-practitioner-close]')) { closePractitioner(); return; }
      if (event.target.closest('[data-sante-back]')) { navigate(detail && detail.record.archived ? 'archives' : ''); return; }
      const editRecord = event.target.closest('[data-sante-edit-record]');
      if (editRecord) { openRecordDialog(records.concat(archivedRecords).find(r => String(r.id) === editRecord.dataset.santeEditRecord)); return; }
      if (event.target.closest('[data-sante-edit-current]') && detail) { openRecordDialog(detail.record); return; }
      const editPractitioner = event.target.closest('[data-sante-edit-practitioner]');
      if (editPractitioner) { openPractitionerDialog(practitioners.concat(archivedPractitioners).find(p => String(p.id) === editPractitioner.dataset.santeEditPractitioner)); return; }
      const archiveRecord = event.target.closest('[data-sante-archive-record]');
      if (archiveRecord) {
        const was = archiveRecord.dataset.archived === '1';
        if (!was && !window.confirm(`Archiver l’entrée « ${archiveRecord.dataset.title} » ? Elle sortira de la liste principale et des totaux, sans perte.`)) return;
        try { await patchRecord(archiveRecord.dataset.santeArchiveRecord, { archived: was ? 0 : 1 }, was ? 'Entrée désarchivée.' : 'Entrée archivée.');
          if (currentId()) { if (was) await loadDetail(currentId()); else navigate('archives'); }
          else await loadList(false, was ? 'archives' : statusFilter);
        } catch (error) { showToast(error.message, true); } return;
      }
      const archivePractitioner = event.target.closest('[data-sante-archive-practitioner]');
      if (archivePractitioner) {
        const was = archivePractitioner.dataset.archived === '1';
        if (!was && !window.confirm(`Archiver le praticien « ${archivePractitioner.dataset.title} » ? Les entrées restent inchangées.`)) return;
        try { await api(`/api/modules/sante/practitioners/${archivePractitioner.dataset.santeArchivePractitioner}`, { method: 'PATCH',
          headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ archived: was ? 0 : 1 }) });
          showToast(was ? 'Praticien désarchivé.' : 'Praticien archivé.'); await loadList(false);
        } catch (error) { showToast(error.message, true); } return;
      }
      const deletePractitioner = event.target.closest('[data-sante-delete-practitioner]');
      if (deletePractitioner) {
        if (!window.confirm(`Supprimer le praticien « ${deletePractitioner.dataset.title} » ? Les entrées concernées resteront, sans praticien rattaché.`)) return;
        try { await api(`/api/modules/sante/practitioners/${deletePractitioner.dataset.santeDeletePractitioner}`, { method: 'DELETE' });
          showToast('Praticien supprimé.'); await loadList(false);
        } catch (error) { showToast(error.message, true); } return;
      }
      if (event.target.closest('[data-sante-delete-current]') && detail) {
        if (!window.confirm(`Supprimer l’entrée « ${detail.record.title} » et tout son dossier ? Les opérations du foyer ne sont pas supprimées.`)) return;
        try { await api(`/api/modules/sante/records/${detail.record.id}`, { method: 'DELETE' });
          showToast('Entrée supprimée.'); navigate('');
        } catch (error) { showToast(error.message, true); } return;
      }
      const editDoc = event.target.closest('[data-sante-edit-document]');
      if (editDoc && detail) { fillChild('[data-sante-document-form]', detail.documents.find(d => String(d.id) === editDoc.dataset.santeEditDocument), '[data-sante-document-submit]', 'Enregistrer le document'); return; }
      const delDoc = event.target.closest('[data-sante-delete-document]');
      if (delDoc) { await deleteChild('documents', delDoc.dataset.santeDeleteDocument, 'Document supprimé.'); return; }
      const unlink = event.target.closest('[data-sante-unlink]');
      if (unlink) { await deleteChild('expenses', unlink.dataset.santeUnlink, 'Dépense détachée.'); return; }
      if (event.target.closest('select, button, a, input, label')) return;
      const card = event.target.closest('[data-sante-open]');
      if (card) navigate(`record/${card.dataset.santeOpen}`);
    }
    async function onChange(event) {
      const member = event.target.closest('[data-sante-member-filter]');
      if (member) { memberFilter = member.value; renderList(); return; }
      const kind = event.target.closest('[data-sante-kind-filter]');
      if (kind) { kindFilter = kind.value; renderList(); return; }
      const status = event.target.closest('[data-sante-status]');
      if (status) {
        try { await patchRecord(status.dataset.santeStatus, { status: status.value }, 'Statut mis à jour.');
          if (currentId()) await loadDetail(currentId()); else await loadList(false);
        } catch (error) { showToast(error.message, true); }
      }
    }
    function onInput(event) {
      const input = event.target.closest('[data-sante-search]');
      if (!input) return;
      search = input.value; renderList();
      const next = view.querySelector('[data-sante-search]');
      if (next) { next.focus(); next.setSelectionRange(next.value.length, next.value.length); }
    }
    function onKeydown(event) {
      if (event.target.closest('select, button, a, input, textarea')) return;
      const card = event.target.closest && event.target.closest('[data-sante-open]');
      if (card && (event.key === 'Enter' || event.key === ' ')) { event.preventDefault(); navigate(`record/${card.dataset.santeOpen}`); }
    }
    const onRecordSubmit = e => submitDialog(e, recordForm, recordError, '/api/modules/sante/records', editingRecordId, editingRecordId ? 'Entrée modifiée.' : 'Entrée créée.', closeRecord);
    const onPractitionerSubmit = e => submitDialog(e, practitionerForm, practitionerError, '/api/modules/sante/practitioners', editingPractitionerId, editingPractitionerId ? 'Praticien modifié.' : 'Praticien créé.', closePractitioner);
    root.addEventListener('click', onClick); root.addEventListener('change', onChange);
    root.addEventListener('input', onInput); root.addEventListener('keydown', onKeydown);
    root.addEventListener('submit', onSubmit);
    if (recordForm) recordForm.addEventListener('submit', onRecordSubmit);
    if (practitionerForm) practitionerForm.addEventListener('submit', onPractitionerSubmit);
    if (recordDialog) recordDialog.addEventListener('click', e => { if (e.target === recordDialog) { closeRecord(); if (context.subroute === 'new') navigate(''); } });
    if (practitionerDialog) practitionerDialog.addEventListener('click', e => { if (e.target === practitionerDialog) closePractitioner(); });

    const subroute = String(context.subroute || '');
    const match = subroute.match(/^record\/(-?\d+)$/);
    const memberMatch = subroute.match(/^member\/(\d+)$/);
    const ready = match ? loadDetail(match[1])
      : loadList(subroute === 'new', subroute === 'archives' ? 'archives' : null, memberMatch ? memberMatch[1] : null);
    ready.catch(error => { if (!disposed) view.innerHTML = `${heading('')}
      <section class="panel property-empty"><div class="empty-state"><div class="empty-illustration">♥</div>
      <strong>Santé indisponible</strong><span>${escapeHtml(error.message)}</span>
      <button type="button" class="button button-quiet" data-sante-back>← Retour</button></div></section>`; });
    return function unmount() {
      disposed = true; closeRecord(); closePractitioner();
      root.removeEventListener('click', onClick); root.removeEventListener('change', onChange);
      root.removeEventListener('input', onInput); root.removeEventListener('keydown', onKeydown);
      root.removeEventListener('submit', onSubmit);
      if (recordForm) recordForm.removeEventListener('submit', onRecordSubmit);
      if (practitionerForm) practitionerForm.removeEventListener('submit', onPractitionerSubmit);
    };
  }
  if (!register()) document.addEventListener('gestimenage:modules-ready', register, { once: true });
})();
