/* Option Protection : vue intégrée au shell, jamais de page autonome. */
(function () {
  'use strict';
  function register() {
    if (!window.GestiModules || !window.GestiModules.register) return false;
    window.GestiModules.register('protection', { mount });
    return true;
  }

  function mount(root, context) {
    const view = root.querySelector('[data-protection-root]') || root;
    const policyDialog = root.querySelector('[data-protection-policy-dialog]');
    const companyDialog = root.querySelector('[data-protection-company-dialog]');
    const policyForm = root.querySelector('[data-protection-policy-form]');
    const companyForm = root.querySelector('[data-protection-company-form]');
    const policyError = root.querySelector('[data-protection-policy-form-error]');
    const companyError = root.querySelector('[data-protection-company-form-error]');
    const api = context.api, money = context.money, escapeHtml = context.escapeHtml;
    const fmtDate = context.fmtDate, showToast = context.showToast;
    const navigate = context.navigate || function () {};
    const readOnly = Boolean(context.readOnly);
    const disabled = readOnly ? 'disabled title="Démo en lecture seule"' : '';
    let disposed = false, policies = [], archivedPolicies = [], companies = [], archivedCompanies = [];
    let members = [], policyTypes = [], summary = {}, detail = null;
    let editingPolicyId = null, editingCompanyId = null;
    let statusFilter = 'all', memberFilter = '', typeFilter = '', search = '';

    const statusOptions = selected => ['Active', 'Suspendue', 'Résiliée', 'Échue']
      .map(s => `<option ${s === selected ? 'selected' : ''}>${s}</option>`).join('');
    const statusClass = s => s === 'Active' ? 'is-current' : s === 'Suspendue' ? 'is-upcoming' : 'is-past';
    const companyName = id => (companies.concat(archivedCompanies).find(c => String(c.id) === String(id)) || {}).name || '';

    function heading(actions) {
      return `<div class="page-heading"><div>
        <p class="eyebrow">PROTECTION &amp; SANTÉ · OPTION PROTECTION</p><h1>Protection</h1>
        <p class="page-subtitle">Compagnies, courtiers et polices d’assurance du foyer : primes, échéances, renouvellements et historique des contrats.</p>
      </div><div class="module-heading-actions">${actions || ''}</div></div>`;
    }
    function listActions() {
      return `<button type="button" class="button button-quiet" data-protection-new-company ${disabled}>+ Société</button>
        <button type="button" class="button button-primary" data-protection-new-policy ${disabled}><span class="plus">+</span>Ajouter une police</button>`;
    }
    function visiblePolicies() {
      const q = search.trim().toLowerCase();
      let rows = statusFilter === 'archives' ? archivedPolicies : policies;
      if (statusFilter === 'active') rows = rows.filter(p => p.status === 'Active');
      if (statusFilter === 'suspended') rows = rows.filter(p => p.status === 'Suspendue');
      if (statusFilter === 'ended') rows = rows.filter(p => ['Résiliée', 'Échue'].includes(p.status));
      if (memberFilter) rows = rows.filter(p => String(p.member_id || '') === memberFilter);
      if (typeFilter) rows = rows.filter(p => p.policy_type === typeFilter);
      if (q) rows = rows.filter(p => [p.label, p.policy_type, p.policy_number, p.member_label,
        p.insurer_name, p.broker_name, p.holder_name, p.coverage].join(' ').toLowerCase().includes(q));
      return rows;
    }
    function policyCard(p) {
      return `<article class="module-card" data-protection-open="${p.id}" tabindex="0" role="button" aria-label="Ouvrir la police ${escapeHtml(p.label)}">
        <div class="module-card-head"><span class="module-badge ${statusClass(p.status)}">${escapeHtml(p.status)}</span>
        ${p.renewal_soon ? '<span class="module-badge is-upcoming">Renouvellement proche</span>' : ''}
        ${p.archived ? '<span class="module-badge is-past">Archivée</span>' : ''}</div>
        <h2>${escapeHtml(p.label)}</h2>
        <p class="module-card-meta">${escapeHtml([p.policy_type, p.member_label, p.policy_number ? `N° ${p.policy_number}` : ''].filter(Boolean).join(' · '))}</p>
        <p class="module-card-meta">${escapeHtml([p.insurer_name, p.broker_name ? `courtier ${p.broker_name}` : ''].filter(Boolean).join(' · ') || 'Compagnie à définir')}</p>
        <div class="module-card-figures">
          <div><span>PRIME</span><strong>${money(p.premium)}</strong><small>${escapeHtml(p.frequency)}</small></div>
          <div><span>ÉQUIVALENT MENSUEL</span><strong>${money(p.monthly_equivalent)}</strong></div>
          <div><span>RENOUVELLEMENT</span><strong>${p.next_renewal ? escapeHtml(fmtDate(p.next_renewal)) : '—'}</strong></div>
        </div>
        ${p.coverage ? `<p class="module-card-note">${escapeHtml(p.coverage)}</p>` : ''}
        <div class="module-card-actions">
          <label class="module-status-field"><span>Statut</span><select data-protection-status="${p.id}" ${disabled}>${statusOptions(p.status)}</select></label>
          <button type="button" class="button button-quiet module-small-button" data-protection-edit-policy="${p.id}" ${disabled}>Modifier</button>
          <button type="button" class="button button-quiet module-small-button" data-protection-archive-policy="${p.id}" data-archived="${p.archived ? 1 : 0}" data-title="${escapeHtml(p.label)}" ${disabled}>${p.archived ? 'Désarchiver' : 'Archiver'}</button>
        </div></article>`;
    }
    function companyRows() {
      const all = companies.concat(archivedCompanies);
      if (!all.length) return `<div class="empty-state module-empty-inline"><strong>Aucune société</strong><span>Ajoutez une compagnie ou un courtier.</span></div>`;
      return `<div class="table-wrap"><table><thead><tr><th>SOCIÉTÉ</th><th>CONTACT</th><th>POLICES</th><th></th></tr></thead><tbody>
        ${all.map(c => {
          const count = policies.concat(archivedPolicies).filter(p => String(p.compagnie_id) === String(c.id) || String(p.courtier_id) === String(c.id)).length;
          return `<tr><td><strong>${escapeHtml(c.name)}</strong><br><small>${escapeHtml(c.company_type)}${c.archived ? ' · archivée' : ''}</small></td>
          <td>${escapeHtml([c.contact_name, c.phone, c.email].filter(Boolean).join(' · ') || '—')}</td><td>${count}</td>
          <td class="align-right module-row-actions">
            <button type="button" class="button button-quiet module-small-button" data-protection-edit-company="${c.id}" ${disabled}>Modifier</button>
            <button type="button" class="button button-quiet module-small-button" data-protection-archive-company="${c.id}" data-archived="${c.archived ? 1 : 0}" data-title="${escapeHtml(c.name)}" ${disabled}>${c.archived ? 'Désarchiver' : 'Archiver'}</button>
            <button type="button" class="button button-danger-soft module-small-button" data-protection-delete-company="${c.id}" data-title="${escapeHtml(c.name)}" ${disabled}>Supprimer</button>
          </td></tr>`;
        }).join('')}</tbody></table></div>`;
    }
    function renderList() {
      const rows = visiblePolicies();
      const tabs = [['all', 'Toutes'], ['active', 'Actives'], ['suspended', 'Suspendues'], ['ended', 'Résiliées / échues'], ['archives', 'Archives']];
      view.innerHTML = `${heading(listActions())}
        <div class="loan-summary module-summary" aria-label="Résumé Protection">
          <article class="loan-stat"><span>POLICES ACTIVES</span><strong>${summary.active_policies || 0}</strong><small>${summary.current_policies || 0} polices courantes</small></article>
          <article class="loan-stat"><span>PRIMES MENSUELLES</span><strong>${money(summary.monthly_premiums || 0)}</strong><small>équivalent mensuel des actives</small></article>
          <article class="loan-stat"><span>PRIMES ANNUELLES</span><strong>${money(summary.annual_premiums || 0)}</strong><small>équivalent annuel des actives</small></article>
          <article class="loan-stat"><span>RENOUVELLEMENTS ≤ 60 JOURS</span><strong>${summary.renewal_soon_count || 0}</strong><small>${summary.companies || 0} société(s) courante(s)</small></article>
        </div>
        <section class="panel module-toolbar-panel">
          <div class="module-filter-tabs" role="tablist" aria-label="Filtrer les polices">
            ${tabs.map(([id, label]) => `<button type="button" class="module-filter-tab ${statusFilter === id ? 'is-active' : ''}" data-protection-filter="${id}">${label}</button>`).join('')}
          </div>
          <div class="form-grid module-filters">
            <label class="field"><span>Recherche</span><input type="search" data-protection-search value="${escapeHtml(search)}" placeholder="Police, compagnie, n°, couverture…"></label>
            <label class="field"><span>Membre</span><select data-protection-member-filter><option value="">Tous</option>
              ${members.map(m => `<option value="${m.id}" ${String(m.id) === memberFilter ? 'selected' : ''}>${escapeHtml(m.name)}</option>`).join('')}</select></label>
            <label class="field"><span>Type</span><select data-protection-type-filter><option value="">Tous les types</option>
              ${policyTypes.map(t => `<option ${t === typeFilter ? 'selected' : ''}>${escapeHtml(t)}</option>`).join('')}</select></label>
          </div>
        </section>
        ${rows.length ? `<div class="module-card-grid">${rows.map(policyCard).join('')}</div>`
          : `<section class="panel property-empty"><div class="empty-state"><div class="empty-illustration">🛡</div>
             <strong>${statusFilter === 'archives' ? 'Aucune police archivée' : 'Aucune police dans ce filtre'}</strong>
             <span>Les assurances déjà en base sont reprises à l’activation ; ajoutez une police si besoin.</span></div></section>`}
        <section class="panel"><div class="panel-heading"><div><div class="section-kicker">INTERLOCUTEURS</div><h2>Compagnies et courtiers</h2></div>
          <button type="button" class="button button-quiet" data-protection-new-company ${disabled}>+ Société</button></div>
          ${companyRows()}</section>
        <footer class="page-footer">GestiMénage <span>·</span> Option Protection intégrée à l’application.</footer>`;
    }
    async function loadList(openCreate, initialFilter) {
      const data = await api('/api/modules/protection/policies');
      if (disposed) return;
      policies = data.policies || []; archivedPolicies = data.archived_policies || [];
      companies = data.companies || []; archivedCompanies = data.archived_companies || [];
      members = data.members || []; policyTypes = data.policy_types || []; summary = data.summary || {};
      if (initialFilter) statusFilter = initialFilter;
      renderList();
      if (openCreate) openPolicyDialog();
    }
    function infoRows(p) {
      const rows = [['Type', p.policy_type], ['N° de police', p.policy_number], ['Membre', p.member_label],
        ['Titulaire', p.holder_name], ['Compagnie', p.insurer_name], ['Courtier', p.broker_name],
        ['Souscription', p.start_date && fmtDate(p.start_date)], ['Fin / échéance', p.end_date && fmtDate(p.end_date)],
        ['Renouvellement', p.next_renewal && fmtDate(p.next_renewal)], ['Prime', `${money(p.premium)} · ${p.frequency}`],
        ['Jour de paiement', p.payment_day], ['Nature d’opération', p.category]].filter(([, v]) => v);
      return `<div class="module-info-grid">${rows.map(([l, v]) => `<div><span>${l}</span><strong>${escapeHtml(v)}</strong></div>`).join('')}</div>
        ${p.coverage ? `<p class="module-comments"><strong>Couverture.</strong> ${escapeHtml(p.coverage)}</p>` : ''}
        ${p.notes ? `<p class="module-comments">${escapeHtml(p.notes)}</p>` : ''}`;
    }
    function childSection(kind, title, kicker, rowsHtml, formHtml, count) {
      return `<section class="panel"><div class="panel-heading"><div><div class="section-kicker">${kicker}</div><h2>${title}</h2></div>
        <span class="panel-badge">${count}</span></div>${rowsHtml}${formHtml}</section>`;
    }
    function historySection(data) {
      const rows = data.history.length ? `<div class="table-wrap"><table><thead><tr><th>DATE</th><th>ÉVÈNEMENT</th><th class="align-right">PRIME</th><th></th></tr></thead><tbody>
        ${data.history.map(h => `<tr><td>${h.date ? escapeHtml(fmtDate(h.date)) : '—'}</td>
          <td><strong>${escapeHtml(h.event)}</strong>${h.note ? `<br><small>${escapeHtml(h.note)}</small>` : ''}</td>
          <td class="align-right">${h.premium ? money(h.premium) : '—'}</td>
          <td class="align-right module-row-actions"><button type="button" class="button button-quiet module-small-button" data-protection-edit-history="${h.id}" ${disabled}>Modifier</button>
          <button type="button" class="button button-quiet module-small-button" data-protection-delete-history="${h.id}" ${disabled}>Supprimer</button></td></tr>`).join('')}
        </tbody></table></div>` : '<div class="empty-state module-empty-inline"><strong>Aucun historique</strong><span>Souscription, avenant, renouvellement, sinistre…</span></div>';
      const form = `<form data-protection-history-form class="module-inline-form"><input type="hidden" name="id"><div class="form-grid">
        <label class="field"><span>Évènement</span><select name="event">${data.history_kinds.map(k => `<option>${escapeHtml(k)}</option>`).join('')}</select></label>
        <label class="field"><span>Date</span><input name="date" type="date"></label>
        <label class="field"><span>Prime (€)</span><input name="premium" type="number" step="0.01" min="0" value="0"></label>
        <label class="field field-wide"><span>Note</span><input name="note" maxlength="600"></label></div>
        <p class="form-error" data-protection-child-error role="alert"></p>
        <div class="panel-actions"><button type="submit" class="button button-primary" data-protection-history-submit ${disabled}>Ajouter à l’historique</button></div></form>`;
      return childSection('history', 'Historique du contrat', 'HISTORIQUE', rows, form, `${data.history.length} ÉVÈNEMENT${data.history.length > 1 ? 'S' : ''}`);
    }
    function documentsSection(data) {
      const rows = data.documents.length ? `<div class="table-wrap"><table><tbody>${data.documents.map(d => {
        const url = /^https?:\/\//i.test(d.reference || '');
        return `<tr><td><strong>${escapeHtml(d.label)}</strong>${d.reference ? `<br><small>${url ? `<a href="${escapeHtml(d.reference)}" target="_blank" rel="noopener noreferrer">${escapeHtml(d.reference)}</a>` : escapeHtml(d.reference)}</small>` : ''}</td>
        <td class="align-right module-row-actions"><button type="button" class="button button-quiet module-small-button" data-protection-edit-document="${d.id}" ${disabled}>Modifier</button>
        <button type="button" class="button button-quiet module-small-button" data-protection-delete-document="${d.id}" ${disabled}>Supprimer</button></td></tr>`;
      }).join('')}</tbody></table></div>` : '<div class="empty-state module-empty-inline"><strong>Aucun document référencé</strong><span>Conditions générales, attestation, avenant… en lien ou référence, sans image en base.</span></div>';
      const form = `<form data-protection-document-form class="module-inline-form"><input type="hidden" name="id"><div class="form-grid">
        <label class="field"><span>Libellé</span><input name="label" maxlength="200" placeholder="Ex. Conditions générales"></label>
        <label class="field"><span>Lien ou référence</span><input name="reference" maxlength="1000" placeholder="https://… ou dossier NAS"></label></div>
        <p class="form-error" data-protection-child-error role="alert"></p>
        <div class="panel-actions"><button type="submit" class="button button-primary" data-protection-document-submit ${disabled}>Ajouter le document</button></div></form>`;
      return childSection('documents', 'Documents et références', 'DOCUMENTS', rows, form, `${data.documents.length} RÉFÉRENCE${data.documents.length > 1 ? 'S' : ''}`);
    }
    function expensesSection(data) {
      const rows = data.expenses.length ? `<div class="table-wrap"><table><thead><tr><th>DATE</th><th>OPÉRATION</th><th class="align-right">MONTANT</th><th></th></tr></thead><tbody>
        ${data.expenses.map(e => `<tr><td>${escapeHtml(fmtDate(e.date))}</td><td>${escapeHtml(e.label)}${e.origin ? `<br><small>${escapeHtml(e.origin)}</small>` : ''}</td>
        <td class="align-right amount expense">${money(e.amount)}</td>
        <td class="align-right"><button type="button" class="button button-quiet module-small-button" data-protection-unlink="${e.link_id}" ${disabled}>Détacher</button></td></tr>`).join('')}
        </tbody></table></div>` : '<div class="empty-state module-empty-inline"><strong>Aucune dépense rattachée</strong><span>Le rattachement est facultatif et sans double comptage avec les autres modules.</span></div>';
      const form = `<form data-protection-link-form class="module-inline-form"><div class="form-grid">
        <label class="field field-wide"><span>Opération existante</span><select name="transaction_id" required>
        ${data.candidates.length ? data.candidates.map(e => `<option value="${e.id}">${escapeHtml(fmtDate(e.date))} · ${escapeHtml(e.label)} · ${money(e.amount)}</option>`).join('') : '<option value="">Aucune opération disponible</option>'}
        </select></label></div><p class="form-error" data-protection-child-error role="alert"></p>
        <div class="panel-actions"><button type="submit" class="button button-primary" ${data.candidates.length && !readOnly ? '' : 'disabled'}>Rattacher</button></div></form>`;
      return childSection('expenses', 'Dépenses rattachées', 'DÉPENSES RÉELLES', rows, form, `${data.expenses.length} OPÉRATION${data.expenses.length > 1 ? 'S' : ''}`);
    }
    function renderDetail(data) {
      detail = data; members = data.members || members; policyTypes = data.policy_types || policyTypes;
      companies = data.companies || companies;
      const p = data.policy;
      view.innerHTML = `<div class="page-heading"><div>
        <p class="eyebrow">PROTECTION &amp; SANTÉ · OPTION PROTECTION</p><h1>${escapeHtml(p.label)}</h1>
        <p class="page-subtitle">${escapeHtml([p.policy_type, p.member_label, p.insurer_name].filter(Boolean).join(' · '))}</p></div>
        <div class="module-heading-actions">
          <label class="module-status-field"><span>Statut</span><select data-protection-status="${p.id}" ${disabled}>${statusOptions(p.status)}</select></label>
          <button type="button" class="button button-quiet" data-protection-edit-current ${disabled}>Modifier</button>
          <button type="button" class="button button-quiet" data-protection-archive-policy="${p.id}" data-archived="${p.archived ? 1 : 0}" data-title="${escapeHtml(p.label)}" ${disabled}>${p.archived ? 'Désarchiver' : 'Archiver'}</button>
          <button type="button" class="button button-danger-soft" data-protection-delete-current ${disabled}>Supprimer</button>
          <button type="button" class="button button-quiet" data-protection-back>← ${p.archived ? 'Archives' : 'Toutes les polices'}</button>
        </div></div>
        ${p.archived ? `<section class="panel module-archived-banner"><strong>Police archivée</strong><span>Hors liste principale et totaux courants, dossier complet consultable. Le statut « ${escapeHtml(p.status)} » est conservé.</span></section>` : ''}
        <div class="loan-summary module-summary module-summary-detail">
          <article class="loan-stat"><span>PRIME</span><strong>${money(p.premium)}</strong><small>${escapeHtml(p.frequency)}</small></article>
          <article class="loan-stat"><span>ÉQUIVALENT MENSUEL</span><strong>${money(p.monthly_equivalent)}</strong><small>${money(p.annual_equivalent)} / an</small></article>
          <article class="loan-stat"><span>RENOUVELLEMENT</span><strong>${p.next_renewal ? escapeHtml(fmtDate(p.next_renewal)) : '—'}</strong><small>${p.renewal_soon ? 'dans les 60 jours' : escapeHtml(p.status)}</small></article>
          <article class="loan-stat"><span>DÉPENSES RATTACHÉES</span><strong>${money(p.expenses_total)}</strong><small>${p.expenses_count} opération(s), hors primes théoriques</small></article>
        </div>
        <section class="panel"><div class="panel-heading"><div><div class="section-kicker">DOSSIER</div><h2>Infos du contrat</h2></div></div>${infoRows(p)}</section>
        ${historySection(data)}${expensesSection(data)}${documentsSection(data)}
        <footer class="page-footer">GestiMénage <span>·</span> Option Protection intégrée à l’application.</footer>`;
    }
    async function loadDetail(id) {
      const data = await api(`/api/modules/protection/policies/${id}`);
      if (!disposed) renderDetail(data);
    }
    const currentId = () => {
      const m = String(context.subroute || '').match(/^policy\/(-?\d+)$/);
      return m ? m[1] : null;
    };
    function fillSelects(policy) {
      const type = root.querySelector('[data-protection-policy-types]');
      if (type) { type.innerHTML = policyTypes.map(t => `<option>${escapeHtml(t)}</option>`).join(''); if (policy) type.value = policy.policy_type; }
      const member = root.querySelector('[data-protection-member-select]');
      if (member) { member.innerHTML = '<option value="">Ménage entier</option>' + members.map(m => `<option value="${m.id}">${escapeHtml(m.name)}</option>`).join(''); member.value = policy && policy.member_id ? String(policy.member_id) : ''; }
      for (const selector of ['[data-protection-company-select]', '[data-protection-broker-select]']) {
        const select = root.querySelector(selector);
        if (select) select.innerHTML = '<option value="">À définir</option>' + companies.concat(archivedCompanies).map(c => `<option value="${c.id}">${escapeHtml(c.name)} · ${escapeHtml(c.company_type)}</option>`).join('');
      }
      const comp = root.querySelector('[data-protection-company-select]');
      const broker = root.querySelector('[data-protection-broker-select]');
      if (comp) comp.value = policy && policy.compagnie_id ? String(policy.compagnie_id) : '';
      if (broker) broker.value = policy && policy.courtier_id ? String(policy.courtier_id) : '';
    }
    function fillForm(form, item) {
      form.reset();
      if (item) for (const [name, value] of Object.entries(item)) {
        const field = form.elements[name]; if (field) field.value = value ?? '';
      }
    }
    function openPolicyDialog(policy) {
      if (!policyDialog || !policyForm) return;
      editingPolicyId = policy ? policy.id : null;
      fillForm(policyForm, policy); fillSelects(policy);
      root.querySelector('[data-protection-policy-dialog-title]').textContent = policy ? 'Modifier la police' : 'Nouvelle police';
      root.querySelector('[data-protection-policy-submit]').textContent = policy ? 'Enregistrer' : 'Créer la police';
      if (policyError) policyError.textContent = '';
      if (!policyDialog.open) policyDialog.showModal();
      policyForm.elements.label.focus();
    }
    function openCompanyDialog(company) {
      if (!companyDialog || !companyForm) return;
      editingCompanyId = company ? company.id : null;
      fillForm(companyForm, company);
      root.querySelector('[data-protection-company-dialog-title]').textContent = company ? 'Modifier la société' : 'Nouvelle société';
      root.querySelector('[data-protection-company-submit]').textContent = company ? 'Enregistrer' : 'Créer la société';
      if (companyError) companyError.textContent = '';
      if (!companyDialog.open) companyDialog.showModal();
      companyForm.elements.name.focus();
    }
    const closePolicy = () => { if (policyDialog && policyDialog.open) policyDialog.close(); };
    const closeCompany = () => { if (companyDialog && companyDialog.open) companyDialog.close(); };

    async function submitDialog(event, form, errorBox, base, editingId, label, close) {
      event.preventDefault(); if (errorBox) errorBox.textContent = '';
      try {
        const payload = Object.fromEntries(new FormData(form));
        const result = await api(editingId ? `${base}/${editingId}` : base, {
          method: editingId ? 'PUT' : 'POST', headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(payload),
        });
        close(); showToast(label);
        if (currentId() && base.endsWith('/policies')) await loadDetail(currentId());
        else if (context.subroute === 'new') navigate('');
        else await loadList(false);
        return result;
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
      const errorBox = form.querySelector('[data-protection-child-error]');
      if (errorBox) errorBox.textContent = '';
      try {
        await api(`/api/modules/protection/policies/${currentId()}/${path}${childId ? `/${childId}` : ''}`, {
          method: childId ? 'PUT' : 'POST', headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(payload),
        });
        showToast(label); await loadDetail(currentId());
      } catch (error) { if (errorBox) errorBox.textContent = error.message; }
      return true;
    }
    async function onSubmit(event) {
      if (await childSubmit(event, '[data-protection-history-form]', 'history', 'Historique enregistré.')) return;
      if (await childSubmit(event, '[data-protection-document-form]', 'documents', 'Document enregistré.')) return;
      if (await childSubmit(event, '[data-protection-link-form]', 'expenses', 'Dépense rattachée à la police.')) return;
    }
    async function deleteChild(path, id, label) {
      try { await api(`/api/modules/protection/policies/${currentId()}/${path}/${id}`, { method: 'DELETE' });
        showToast(label); await loadDetail(currentId());
      } catch (error) { showToast(error.message, true); }
    }
    async function patchPolicy(id, payload, label) {
      await api(`/api/modules/protection/policies/${id}`, { method: 'PATCH',
        headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload) });
      showToast(label);
    }
    async function onClick(event) {
      const filter = event.target.closest('[data-protection-filter]');
      if (filter) { statusFilter = filter.dataset.protectionFilter; renderList(); return; }
      if (event.target.closest('[data-protection-new-policy]')) { navigate('new'); return; }
      if (event.target.closest('[data-protection-new-company]')) { openCompanyDialog(); return; }
      if (event.target.closest('[data-protection-close]')) { closePolicy(); if (context.subroute === 'new') navigate(''); return; }
      if (event.target.closest('[data-protection-company-close]')) { closeCompany(); return; }
      if (event.target.closest('[data-protection-back]')) { navigate(detail && detail.policy.archived ? 'archives' : ''); return; }
      const editPolicy = event.target.closest('[data-protection-edit-policy]');
      if (editPolicy) { openPolicyDialog(policies.concat(archivedPolicies).find(p => String(p.id) === editPolicy.dataset.protectionEditPolicy)); return; }
      if (event.target.closest('[data-protection-edit-current]') && detail) { openPolicyDialog(detail.policy); return; }
      const editCompany = event.target.closest('[data-protection-edit-company]');
      if (editCompany) { openCompanyDialog(companies.concat(archivedCompanies).find(c => String(c.id) === editCompany.dataset.protectionEditCompany)); return; }
      const archivePolicy = event.target.closest('[data-protection-archive-policy]');
      if (archivePolicy) {
        const was = archivePolicy.dataset.archived === '1';
        if (!was && !window.confirm(`Archiver la police « ${archivePolicy.dataset.title} » ? Elle sortira de la liste principale et des totaux, sans perte.`)) return;
        try { await patchPolicy(archivePolicy.dataset.protectionArchivePolicy, { archived: was ? 0 : 1 }, was ? 'Police désarchivée.' : 'Police archivée.');
          if (currentId()) { if (was) await loadDetail(currentId()); else navigate('archives'); }
          else await loadList(false, was ? 'archives' : statusFilter);
        } catch (error) { showToast(error.message, true); } return;
      }
      const archiveCompany = event.target.closest('[data-protection-archive-company]');
      if (archiveCompany) {
        const was = archiveCompany.dataset.archived === '1';
        if (!was && !window.confirm(`Archiver la société « ${archiveCompany.dataset.title} » ? Les polices restent inchangées.`)) return;
        try { await api(`/api/modules/protection/companies/${archiveCompany.dataset.protectionArchiveCompany}`, { method: 'PATCH',
          headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ archived: was ? 0 : 1 }) });
          showToast(was ? 'Société désarchivée.' : 'Société archivée.'); await loadList(false);
        } catch (error) { showToast(error.message, true); } return;
      }
      const deleteCompany = event.target.closest('[data-protection-delete-company]');
      if (deleteCompany) {
        if (!window.confirm(`Supprimer la société « ${deleteCompany.dataset.title} » ? Les polices concernées resteront, sans compagnie ni courtier rattaché.`)) return;
        try { await api(`/api/modules/protection/companies/${deleteCompany.dataset.protectionDeleteCompany}`, { method: 'DELETE' });
          showToast('Société supprimée.'); await loadList(false);
        } catch (error) { showToast(error.message, true); } return;
      }
      if (event.target.closest('[data-protection-delete-current]') && detail) {
        if (!window.confirm(`Supprimer la police « ${detail.policy.label} » et tout son dossier ? Les opérations du foyer ne sont pas supprimées.`)) return;
        try { await api(`/api/modules/protection/policies/${detail.policy.id}`, { method: 'DELETE' });
          showToast('Police supprimée.'); navigate('');
        } catch (error) { showToast(error.message, true); } return;
      }
      const editHistory = event.target.closest('[data-protection-edit-history]');
      if (editHistory && detail) { fillChild('[data-protection-history-form]', detail.history.find(h => String(h.id) === editHistory.dataset.protectionEditHistory), '[data-protection-history-submit]', 'Enregistrer l’évènement'); return; }
      const delHistory = event.target.closest('[data-protection-delete-history]');
      if (delHistory) { await deleteChild('history', delHistory.dataset.protectionDeleteHistory, 'Évènement supprimé.'); return; }
      const editDoc = event.target.closest('[data-protection-edit-document]');
      if (editDoc && detail) { fillChild('[data-protection-document-form]', detail.documents.find(d => String(d.id) === editDoc.dataset.protectionEditDocument), '[data-protection-document-submit]', 'Enregistrer le document'); return; }
      const delDoc = event.target.closest('[data-protection-delete-document]');
      if (delDoc) { await deleteChild('documents', delDoc.dataset.protectionDeleteDocument, 'Document supprimé.'); return; }
      const unlink = event.target.closest('[data-protection-unlink]');
      if (unlink) { await deleteChild('expenses', unlink.dataset.protectionUnlink, 'Dépense détachée.'); return; }
      if (event.target.closest('select, button, a, input, label')) return;
      const card = event.target.closest('[data-protection-open]');
      if (card) navigate(`policy/${card.dataset.protectionOpen}`);
    }
    async function onChange(event) {
      const member = event.target.closest('[data-protection-member-filter]');
      if (member) { memberFilter = member.value; renderList(); return; }
      const type = event.target.closest('[data-protection-type-filter]');
      if (type) { typeFilter = type.value; renderList(); return; }
      const status = event.target.closest('[data-protection-status]');
      if (status) {
        try { await patchPolicy(status.dataset.protectionStatus, { status: status.value }, 'Statut mis à jour.');
          if (currentId()) await loadDetail(currentId()); else await loadList(false);
        } catch (error) { showToast(error.message, true); }
      }
    }
    function onInput(event) {
      const input = event.target.closest('[data-protection-search]');
      if (!input) return;
      search = input.value; renderList();
      const next = view.querySelector('[data-protection-search]');
      if (next) { next.focus(); next.setSelectionRange(next.value.length, next.value.length); }
    }
    function onKeydown(event) {
      if (event.target.closest('select, button, a, input, textarea')) return;
      const card = event.target.closest && event.target.closest('[data-protection-open]');
      if (card && (event.key === 'Enter' || event.key === ' ')) { event.preventDefault(); navigate(`policy/${card.dataset.protectionOpen}`); }
    }
    const onPolicySubmit = e => submitDialog(e, policyForm, policyError, '/api/modules/protection/policies', editingPolicyId, editingPolicyId ? 'Police modifiée.' : 'Police créée.', closePolicy);
    const onCompanySubmit = e => submitDialog(e, companyForm, companyError, '/api/modules/protection/companies', editingCompanyId, editingCompanyId ? 'Société modifiée.' : 'Société créée.', closeCompany);
    root.addEventListener('click', onClick); root.addEventListener('change', onChange);
    root.addEventListener('input', onInput); root.addEventListener('keydown', onKeydown);
    root.addEventListener('submit', onSubmit);
    if (policyForm) policyForm.addEventListener('submit', onPolicySubmit);
    if (companyForm) companyForm.addEventListener('submit', onCompanySubmit);
    if (policyDialog) policyDialog.addEventListener('click', e => { if (e.target === policyDialog) { closePolicy(); if (context.subroute === 'new') navigate(''); } });
    if (companyDialog) companyDialog.addEventListener('click', e => { if (e.target === companyDialog) closeCompany(); });

    const subroute = String(context.subroute || '');
    const match = subroute.match(/^policy\/(-?\d+)$/);
    const ready = match ? loadDetail(match[1]) : loadList(subroute === 'new', subroute === 'archives' ? 'archives' : null);
    ready.catch(error => { if (!disposed) view.innerHTML = `${heading('')}
      <section class="panel property-empty"><div class="empty-state"><div class="empty-illustration">🛡</div>
      <strong>Protection indisponible</strong><span>${escapeHtml(error.message)}</span>
      <button type="button" class="button button-quiet" data-protection-back>← Retour</button></div></section>`; });
    return function unmount() {
      disposed = true; closePolicy(); closeCompany();
      root.removeEventListener('click', onClick); root.removeEventListener('change', onChange);
      root.removeEventListener('input', onInput); root.removeEventListener('keydown', onKeydown);
      root.removeEventListener('submit', onSubmit);
      if (policyForm) policyForm.removeEventListener('submit', onPolicySubmit);
      if (companyForm) companyForm.removeEventListener('submit', onCompanySubmit);
    };
  }
  if (!register()) document.addEventListener('gestimenage:modules-ready', register, { once: true });
})();
