/* Option Fiscal : vue intégrée au shell, jamais de page autonome. */
(function () {
  'use strict';
  function register() {
    if (!window.GestiModules || !window.GestiModules.register) return false;
    window.GestiModules.register('fiscal', { mount });
    return true;
  }

  function mount(root, context) {
    const view = root.querySelector('[data-fiscal-root]') || root;
    const yearDialog = root.querySelector('[data-fiscal-year-dialog]');
    const childDialog = root.querySelector('[data-fiscal-child-dialog]');
    const yearForm = root.querySelector('[data-fiscal-year-form]');
    const childForm = root.querySelector('[data-fiscal-child-form]');
    const yearError = root.querySelector('[data-fiscal-year-form-error]');
    const childError = root.querySelector('[data-fiscal-child-form-error]');
    const api = context.api, money = context.money, escapeHtml = context.escapeHtml;
    const fmtDate = context.fmtDate, showToast = context.showToast;
    const navigate = context.navigate || function () {};
    const readOnly = Boolean(context.readOnly);
    const disabled = readOnly ? 'disabled title="Démo en lecture seule"' : '';
    let disposed = false, years = [], archivedYears = [], summary = {}, detail = null;
    let members = [], accounts = [], situations = [], incomeKinds = [], reductionKinds = [];
    let disclaimer = '', editingYearId = null, childKind = null, editingChildId = null;
    let filter = 'all', importProposal = null;

    const pct = value => value === null || value === undefined ? '—' : `${String(value).replace('.', ',')} %`;
    const resultLabel = y => y.result_amount > 0 ? `Remboursement ${money(y.result_amount)}`
      : y.result_amount < 0 ? `À payer ${money(Math.abs(y.result_amount))}` : 'Résultat nul / à encoder';
    function heading(actions) {
      return `<div class="page-heading"><div>
        <p class="eyebrow">FISCALITÉ · OPTION FISCAL</p><h1>Fiscal</h1>
        <p class="page-subtitle">Imposition belge du ménage : préparer la déclaration, garder l'historique, comparer et optimiser, en indicatif.</p>
      </div><div class="module-heading-actions">${actions || ''}</div></div>`;
    }
    function evolutionChart() {
      const rows = summary.evolution || [];
      if (rows.length < 2) return '';
      const max = Math.max(...rows.map(r => Math.max(r.taxable_income, r.tax_total)), 1);
      const bars = rows.map(r => `<div class="fiscal-bar" title="Revenus ${r.income_year} : imposable ${money(r.taxable_income)}, impôt ${money(r.tax_total)}, taux moyen ${pct(r.average_rate)}">
        <div class="fiscal-bar-track"><i style="height:${Math.max(4, 100 * r.taxable_income / max)}%"></i><b style="height:${Math.max(4, 100 * r.tax_total / max)}%"></b></div>
        <span>${r.income_year}</span><small>${pct(r.average_rate)}</small></div>`).join('');
      return `<section class="panel"><div class="panel-heading"><div><div class="section-kicker">COMPARAISON</div><h2>Évolution d'une année à l'autre</h2></div>
        <span class="module-badge">Revenu imposable / impôt · taux moyen</span></div>
        <div class="fiscal-chart" role="img" aria-label="Graphique d'évolution du revenu imposable, de l'impôt et du taux moyen par année">${bars}</div></section>`;
    }
    function yearCard(y) {
      const comparison = y.comparison ? `<p class="module-card-note">${escapeHtml(y.comparison.explanation)}</p>` : '';
      return `<article class="module-card" data-fiscal-open="${y.id}" tabindex="0" role="button" aria-label="Ouvrir le dossier fiscal ${y.income_year}">
        <div class="module-card-head"><span class="module-badge ${y.status === 'Clôturée' ? 'is-past' : 'is-current'}">${escapeHtml(y.status)}</span>
        ${y.balance_badge ? `<span class="module-badge is-upcoming">${escapeHtml(y.balance_badge)}</span>` : ''}
        ${y.archived ? '<span class="module-badge is-past">Archivée</span>' : ''}</div>
        <h2>Revenus ${y.income_year} <small>· exercice ${y.tax_year}</small></h2>
        <p class="module-card-meta">${escapeHtml((y.situations || []).join(' · ') || 'Situations à préciser')}${y.children_dependent ? ` · ${y.children_dependent} enfant(s) à charge` : ''}${y.joint_declaration ? ' · déclaration commune' : ''}</p>
        <div class="module-card-figures">
          <div><span>REVENU IMPOSABLE</span><strong>${money(y.taxable_income)}</strong></div>
          <div><span>IMPÔT TOTAL</span><strong>${money(y.tax_total)}</strong><small>taux moyen ${pct(y.average_rate)}</small></div>
          <div><span>RÉSULTAT</span><strong>${escapeHtml(resultLabel(y))}</strong><small>checklist ${y.checklist_done}/${y.checklist_total}</small></div>
        </div>${comparison}
        <div class="module-card-actions">
          <label class="module-status-field"><span>Statut</span><select data-fiscal-status="${y.id}" ${disabled}>
            ${['À préparer', 'Déposée', 'Avertissement reçu', 'Clôturée'].map(s => `<option ${s === y.status ? 'selected' : ''}>${s}</option>`).join('')}</select></label>
          <button type="button" class="button button-quiet module-small-button" data-fiscal-edit-year="${y.id}" ${disabled}>Modifier</button>
          <button type="button" class="button button-quiet module-small-button" data-fiscal-archive-year="${y.id}" data-archived="${y.archived ? 1 : 0}" data-title="${y.income_year}" ${disabled}>${y.archived ? 'Désarchiver' : 'Archiver'}</button>
        </div></article>`;
    }
    function renderList() {
      const rows = filter === 'archives' ? archivedYears : years;
      const tabs = [['all', 'Années'], ['archives', 'Archives']];
      view.innerHTML = `${heading(`<button type="button" class="button button-primary" data-fiscal-new-year ${disabled}><span class="plus">+</span>Nouvelle année</button>`)}
        <div class="loan-summary module-summary" aria-label="Résumé Fiscal">
          <article class="loan-stat"><span>DERNIÈRE ANNÉE</span><strong>${summary.latest_income_year || '—'}</strong><small>${escapeHtml(summary.latest_status || 'aucun dossier')}</small></article>
          <article class="loan-stat"><span>RÉSULTAT</span><strong>${money(Math.abs(summary.latest_result || 0))}</strong><small>${(summary.latest_result || 0) >= 0 ? 'remboursement' : 'à payer'}</small></article>
          <article class="loan-stat"><span>TAUX MOYEN</span><strong>${pct(summary.latest_average_rate)}</strong><small>dernière année encodée</small></article>
          <article class="loan-stat"><span>DOCUMENTS MANQUANTS</span><strong>${summary.checklist_missing || 0}</strong><small>checklists de préparation</small></article>
        </div>
        ${evolutionChart()}
        <section class="panel module-toolbar-panel"><div class="module-filter-tabs" role="tablist" aria-label="Filtrer les années fiscales">
          ${tabs.map(([id, label]) => `<button type="button" class="module-filter-tab ${filter === id ? 'is-active' : ''}" data-fiscal-filter="${id}">${label}</button>`).join('')}
        </div><p class="module-card-note">${escapeHtml(disclaimer)}</p></section>
        ${rows.length ? `<div class="module-card-grid">${rows.map(yearCard).join('')}</div>`
          : `<section class="panel property-empty"><div class="empty-state"><div class="empty-illustration">%</div>
             <strong>${filter === 'archives' ? 'Aucune année archivée' : 'Aucun dossier fiscal'}</strong>
             <span>Créez une année de revenus : situations du foyer, checklist de préparation et historique se construisent ensuite.</span></div></section>`}
        <footer class="page-footer">GestiMénage <span>·</span> Option Fiscal intégrée à l'application.</footer>`;
    }
    function childTable(title, kind, rows, columns, empty) {
      return `<section class="panel"><div class="panel-heading"><div><div class="section-kicker">DOSSIER ${detail.year.income_year}</div><h2>${title}</h2></div>
        <button type="button" class="button button-quiet" data-fiscal-new-child="${kind}" ${disabled}>+ Ajouter</button></div>
        ${rows.length ? `<div class="table-wrap"><table><thead><tr>${columns.map(c => `<th>${c[0]}</th>`).join('')}<th></th></tr></thead><tbody>
          ${rows.map(r => `<tr>${columns.map(c => `<td>${c[1](r)}</td>`).join('')}
            <td class="align-right module-row-actions">
              <button type="button" class="button button-quiet module-small-button" data-fiscal-edit-child="${kind}:${r.id}" ${disabled}>Modifier</button>
              <button type="button" class="button button-danger-soft module-small-button" data-fiscal-delete-child="${kind}:${r.id}" ${disabled}>Supprimer</button>
            </td></tr>`).join('')}</tbody></table></div>`
        : `<div class="empty-state module-empty-inline"><strong>${empty}</strong></div>`}</section>`;
    }
    function renderDetail() {
      const y = detail.year;
      const advice = (y.advice || []).map(a => `<article class="fiscal-advice"><strong>${escapeHtml(a.title)}</strong>
        <p>${escapeHtml(a.detail)}</p>${a.estimate ? `<span class="module-badge is-upcoming">Ordre de grandeur : ${money(a.estimate)}</span>` : ''}</article>`).join('');
      const deadlines = [['Échéance de dépôt', y.filing_deadline], ['Déposée le', y.filing_date],
        ['Échéance de paiement', y.payment_deadline], ['Remboursement', y.refund_date]]
        .filter(d => d[1]).map(d => `<div><span>${d[0].toUpperCase()}</span><strong>${escapeHtml(fmtDate(d[1]))}</strong></div>`).join('');
      view.innerHTML = `${heading(`<button type="button" class="button button-quiet" data-fiscal-back>← Années</button>
          <button type="button" class="button button-quiet" data-fiscal-edit-current ${disabled}>Modifier</button>
          <button type="button" class="button button-danger-soft" data-fiscal-delete-current ${disabled}>Supprimer</button>`)}
        <section class="panel"><div class="panel-heading"><div><div class="section-kicker">REVENUS ${y.income_year} · EXERCICE ${y.tax_year}</div>
          <h2>${escapeHtml(resultLabel(y))}</h2></div>
          <span class="module-badge ${y.status === 'Clôturée' ? 'is-past' : 'is-current'}">${escapeHtml(y.status)}</span></div>
          <p class="module-card-meta">${escapeHtml((y.situations || []).join(' · ') || 'Situations à préciser')}${y.joint_declaration ? ' · déclaration commune' : ' · déclaration séparée'}${y.children_dependent ? ` · ${y.children_dependent} enfant(s) à charge` : ''}${y.account_label ? ` · compte : ${escapeHtml(y.account_label)}` : ''}</p>
          <div class="module-card-figures fiscal-figures">
            <div><span>REVENU IMPOSABLE</span><strong>${money(y.taxable_income)}</strong></div>
            <div><span>IMPÔT AVANT RÉDUCTIONS</span><strong>${money(y.tax_before_reductions)}</strong></div>
            <div><span>RÉDUCTIONS</span><strong>${money(y.reductions_total)}</strong></div>
            <div><span>IMPÔT TOTAL</span><strong>${money(y.tax_total)}</strong></div>
            <div><span>PRÉCOMPTE</span><strong>${money(y.withholding)}</strong></div>
            <div><span>VERSEMENTS ANTICIPÉS</span><strong>${money(y.advance_payments)}</strong></div>
            <div><span>TAUX MOYEN</span><strong>${pct(y.average_rate)}</strong></div>
            <div><span>TAUX MARGINAL INDICATIF</span><strong>${pct(y.marginal_rate)}</strong></div>
          </div>
          ${deadlines ? `<div class="module-card-figures fiscal-figures">${deadlines}</div>` : ''}
          ${y.comparison ? `<p class="module-card-note">Par rapport à ${y.comparison.previous_income_year} : ${escapeHtml(y.comparison.explanation)}</p>` : ''}
          ${y.document_name ? `<p class="module-card-note">Document officiel : ${escapeHtml(y.document_name)}${y.import_validated ? ' · chiffres relus et validés' : ' · chiffres à valider'}${y.document_reference ? ` · ${escapeHtml(y.document_reference)}` : ''}</p>` : ''}
          ${y.notes ? `<p class="module-card-note">${escapeHtml(y.notes)}</p>` : ''}
          <div class="module-card-actions">
            <label class="module-status-field"><span>Statut</span><select data-fiscal-status="${y.id}" ${disabled}>
              ${['À préparer', 'Déposée', 'Avertissement reçu', 'Clôturée'].map(s => `<option ${s === y.status ? 'selected' : ''}>${s}</option>`).join('')}</select></label>
            <button type="button" class="button button-quiet module-small-button" data-fiscal-archive-year="${y.id}" data-archived="${y.archived ? 1 : 0}" data-title="${y.income_year}" ${disabled}>${y.archived ? 'Désarchiver' : 'Archiver'}</button>
          </div></section>
        <section class="panel"><div class="panel-heading"><div><div class="section-kicker">IMPORT</div><h2>Document officiel</h2></div></div>
          <p class="module-card-note">Déposez l'avertissement-extrait de rôle ou la déclaration (PDF ou texte) : les montants lisibles sont proposés, à relire et corriger avant validation. Un scan ou un PDF chiffré ne donne rien, c'est dit clairement, et la saisie manuelle reste possible. Le fichier n'est pas hébergé, seul son nom est gardé en référence.</p>
          <div class="form-grid">
            <label class="field"><span>Document</span><input type="file" data-fiscal-import-file accept=".pdf,.txt" ${disabled}></label>
            <label class="field"><span>Ou coller le texte</span><textarea data-fiscal-import-text rows="2" placeholder="Texte de l'avertissement…" ${disabled}></textarea></label>
          </div>
          <div class="module-card-actions"><button type="button" class="button button-quiet" data-fiscal-import ${disabled}>Analyser le document</button></div>
          <div data-fiscal-import-result>${importProposal ? importHtml() : ''}</div></section>
        ${childTable('Revenus par membre', 'incomes', detail.incomes, [
          ['MEMBRE', r => `<strong>${escapeHtml(r.member_name || '—')}</strong><br><small>${escapeHtml(r.label || '')}</small>`],
          ['TYPE', r => escapeHtml(r.kind)], ['BRUT', r => money(r.gross_amount)],
          ['IMPOSABLE', r => money(r.taxable_amount)], ['PRÉCOMPTE', r => money(r.withholding)],
        ], 'Aucun revenu encodé : salarié, indépendant, pension, locatif…')}
        ${childTable('Réductions utilisées', 'reductions', detail.reductions, [
          ['RÉDUCTION', r => `<strong>${escapeHtml(r.label)}</strong><br><small>${escapeHtml([r.kind, r.member_name].filter(Boolean).join(' · '))}</small>`],
          ['DÉPENSÉ / VERSÉ', r => money(r.amount_spent)], ['RÉDUCTION', r => money(r.reduction_amount)],
        ], 'Aucune réduction encodée.')}
        ${childTable('Checklist de préparation', 'checklist', detail.checklist, [
          ['DOCUMENT', r => `<strong>${escapeHtml(r.label)}</strong><br><small>${escapeHtml(r.category)}${r.notes ? ` · ${escapeHtml(r.notes)}` : ''}</small>`],
          ['ÉTAT', r => `<span class="module-badge ${r.status === 'Reçu' ? 'is-current' : r.status === 'Manquant' ? 'is-upcoming' : 'is-past'}">${escapeHtml(r.status)}</span>`],
          ['ÉCHÉANCE', r => r.due_date ? escapeHtml(fmtDate(r.due_date)) : '—'],
        ], 'Checklist vide.')}
        <section class="panel"><div class="panel-heading"><div><div class="section-kicker">ANALYSE</div><h2>Avis d'optimisation indicatifs</h2></div></div>
          <p class="module-card-note">${escapeHtml(disclaimer)}</p>
          ${advice || '<div class="empty-state module-empty-inline"><strong>Aucun avis pour cette année</strong></div>'}
          <div class="form-grid fiscal-estimator">
            <label class="field"><span>Estimateur : type</span><select data-fiscal-estimate-kind>
              <option>Dépense déductible</option><option>Épargne-pension</option><option>Dons</option></select></label>
            <label class="field"><span>Montant (€)</span><input type="number" step="0.01" min="0" data-fiscal-estimate-amount placeholder="Ex. 1020"></label>
            <label class="field"><span>Revenu imposable (€)</span><input type="number" step="0.01" min="0" data-fiscal-estimate-taxable value="${y.taxable_income || ''}"></label>
          </div>
          <div class="module-card-actions"><button type="button" class="button button-quiet" data-fiscal-estimate>Estimer l'effet</button></div>
          <p class="module-card-note" data-fiscal-estimate-result></p></section>
        <section class="panel"><div class="panel-heading"><div><div class="section-kicker">LIENS MÉNAGE</div><h2>Opérations rattachées</h2></div></div>
          <p class="module-card-note">Dons, épargne-pension, frais de garde, titres-services… rattachés depuis les opérations du foyer, sans double comptage avec les autres modules. Total rattaché : ${money(y.expenses_total)}.</p>
          ${detail.expenses.length ? `<div class="table-wrap"><table><thead><tr><th>OPÉRATION</th><th>DATE</th><th>MONTANT</th><th></th></tr></thead><tbody>
            ${detail.expenses.map(e => `<tr><td><strong>${escapeHtml(e.label)}</strong><br><small>${escapeHtml([e.purpose, e.member].filter(Boolean).join(' · '))}</small></td>
              <td>${escapeHtml(fmtDate(e.date))}</td><td>${money(e.amount)}</td>
              <td class="align-right"><button type="button" class="button button-quiet module-small-button" data-fiscal-unlink="${e.link_id}" ${disabled}>Détacher</button></td></tr>`).join('')}
            </tbody></table></div>` : '<div class="empty-state module-empty-inline"><strong>Aucune opération rattachée</strong></div>'}
          <div class="form-grid"><label class="field"><span>Rattacher une opération</span><select data-fiscal-candidate ${disabled}>
            <option value="">Choisir…</option>${detail.candidates.map(c => `<option value="${c.id}">${escapeHtml(c.date)} · ${escapeHtml(c.label)} · ${money(Math.abs(c.amount))}</option>`).join('')}</select></label>
            <label class="field"><span>Objet fiscal</span><input data-fiscal-purpose maxlength="160" placeholder="Ex. Don, épargne-pension…" ${disabled}></label></div>
          <div class="module-card-actions"><button type="button" class="button button-quiet" data-fiscal-link ${disabled}>Rattacher</button></div></section>
        ${childTable('Documents en référence', 'documents', detail.documents, [
          ['DOCUMENT', r => `<strong>${escapeHtml(r.label)}</strong><br><small>${escapeHtml([r.kind, r.reference].filter(Boolean).join(' · '))}</small>`],
          ['RÉSUMÉ EXTRAIT', r => escapeHtml(r.extracted_summary || '—')],
          ['VALIDÉ', r => r.validated ? 'Oui' : 'À valider'],
        ], 'Aucun document en référence.')}
        <footer class="page-footer">GestiMénage <span>·</span> Option Fiscal intégrée à l'application.</footer>`;
    }
    function importHtml() {
      const p = importProposal.proposal || {};
      const labels = { taxable_income: 'Revenu imposable', tax_before_reductions: 'Impôt avant réductions',
        reductions_total: "Réductions d'impôt", tax_total: 'Impôt total', withholding: 'Précompte professionnel',
        advance_payments: 'Versements anticipés', result_amount: 'Résultat (+ remboursement / − à payer)',
        income_year: 'Année des revenus', tax_year: "Exercice d'imposition" };
      const rows = Object.entries(p).map(([key, value]) =>
        `<tr><td>${escapeHtml(labels[key] || key)}</td><td>${typeof value === 'number' && key !== 'income_year' && key !== 'tax_year' ? money(value) : escapeHtml(value)}</td></tr>`).join('');
      return `<p class="module-card-note">${escapeHtml(importProposal.message || '')}</p>
        ${importProposal.summary ? `<p class="module-card-note">Résumé : ${escapeHtml(importProposal.summary)}</p>` : ''}
        ${rows ? `<div class="table-wrap"><table><thead><tr><th>CHAMP PROPOSÉ</th><th>VALEUR À RELIRE</th></tr></thead><tbody>${rows}</tbody></table></div>
        <div class="module-card-actions"><button type="button" class="button button-primary" data-fiscal-import-apply ${disabled}>Appliquer à l'année après relecture</button></div>` : ''}`;
    }
    async function loadList() {
      const data = await api('/api/modules/fiscal/years');
      if (disposed) return;
      years = data.years || []; archivedYears = data.archived_years || [];
      summary = data.summary || {}; members = data.members || []; accounts = data.accounts || [];
      situations = data.situations || []; incomeKinds = data.income_kinds || [];
      reductionKinds = data.reduction_kinds || []; disclaimer = data.disclaimer || '';
      detail = null; renderList();
    }
    async function loadDetail(id) {
      detail = await api(`/api/modules/fiscal/years/${id}`);
      if (disposed) return;
      members = detail.members || members; accounts = detail.accounts || accounts;
      situations = detail.situations || situations; incomeKinds = detail.income_kinds || incomeKinds;
      reductionKinds = detail.reduction_kinds || reductionKinds; disclaimer = detail.disclaimer || disclaimer;
      renderDetail();
    }
    function currentId() { return detail && detail.year ? detail.year.id : null; }
    function fillSituations(selected) {
      const box = root.querySelector('[data-fiscal-situations]');
      if (box) box.innerHTML = situations.map(s =>
        `<label class="option-toggle"><input type="checkbox" name="situations" value="${escapeHtml(s)}" ${selected.includes(s) ? 'checked' : ''}><span class="option-toggle-body"><strong>${escapeHtml(s)}</strong></span></label>`).join('');
      const list = root.querySelector('[data-fiscal-accounts]');
      if (list) list.innerHTML = accounts.map(a => `<option value="${escapeHtml(a.name || a.label || '')}">`).join('');
    }
    function openYearDialog(year) {
      editingYearId = year ? year.id : null;
      yearError.textContent = '';
      root.querySelector('[data-fiscal-year-dialog-title]').textContent =
        year ? `Revenus ${year.income_year}` : 'Nouvelle année fiscale';
      root.querySelector('[data-fiscal-year-submit]').textContent = year ? "Enregistrer l'année" : "Créer l'année";
      yearForm.reset();
      fillSituations(year ? (year.situations || []) : []);
      if (year) {
        Object.entries(year).forEach(([key, value]) => {
          const field = yearForm.elements.namedItem(key);
          if (field && field.type !== 'checkbox') field.value = value === null ? '' : value;
        });
        yearForm.elements.joint_declaration.value = year.joint_declaration ? '1' : '0';
        yearForm.elements.forced_balance.value = year.forced_balance ? '1' : '0';
        yearForm.elements.import_validated.value = year.import_validated ? '1' : '0';
      } else {
        yearForm.elements.income_year.value = new Date().getFullYear() - 1;
      }
      if (typeof yearDialog.showModal === 'function') yearDialog.showModal();
    }
    function closeYear() { if (yearDialog.open) yearDialog.close(); }
    const CHILD_FORMS = {
      incomes: ['Revenus par membre', () => `
        <label class="field"><span>Membre</span><select name="member_id"><option value="">Foyer / autre</option>
          ${members.map(m => `<option value="${m.id}">${escapeHtml(m.name)}</option>`).join('')}</select></label>
        <label class="field"><span>Type</span><select name="kind">${incomeKinds.map(k => `<option>${escapeHtml(k)}</option>`).join('')}</select></label>
        <label class="field field-wide"><span>Intitulé</span><input name="label" maxlength="160" placeholder="Ex. Employeur, activité, loyer…"></label>
        <label class="field"><span>Brut (€)</span><input name="gross_amount" type="number" step="0.01"></label>
        <label class="field"><span>Imposable (€)</span><input name="taxable_amount" type="number" step="0.01"></label>
        <label class="field"><span>Précompte (€)</span><input name="withholding" type="number" step="0.01"></label>`],
      reductions: ['Réductions utilisées', () => `
        <label class="field"><span>Type</span><select name="kind">${reductionKinds.map(k => `<option>${escapeHtml(k)}</option>`).join('')}</select></label>
        <label class="field"><span>Membre</span><input name="member_name" maxlength="120"></label>
        <label class="field field-wide"><span>Intitulé</span><input name="label" maxlength="160"></label>
        <label class="field"><span>Dépensé / versé (€)</span><input name="amount_spent" type="number" step="0.01"></label>
        <label class="field"><span>Réduction obtenue (€)</span><input name="reduction_amount" type="number" step="0.01"></label>`],
      checklist: ['Checklist de préparation', () => `
        <label class="field field-wide"><span>Document à rassembler</span><input name="label" required maxlength="200"></label>
        <label class="field"><span>Catégorie</span><input name="category" maxlength="60" value="Document"></label>
        <label class="field"><span>État</span><select name="status"><option>Manquant</option><option>Reçu</option><option>Sans objet</option></select></label>
        <label class="field"><span>Échéance</span><input name="due_date" type="date"></label>
        <label class="field field-wide"><span>Notes</span><input name="notes" maxlength="600"></label>`],
      documents: ['Documents en référence', () => `
        <label class="field field-wide"><span>Libellé</span><input name="label" maxlength="200"></label>
        <label class="field"><span>Type</span><input name="kind" maxlength="60" value="Document officiel"></label>
        <label class="field"><span>Validé</span><select name="validated"><option value="0">À valider</option><option value="1">Oui</option></select></label>
        <label class="field field-wide"><span>Référence / lien</span><input name="reference" maxlength="1000"></label>
        <label class="field field-wide"><span>Résumé extrait</span><textarea name="extracted_summary" maxlength="2000" rows="2"></textarea></label>`],
    };
    function openChildDialog(kind, item) {
      childKind = kind; editingChildId = item ? item.id : null;
      childError.textContent = '';
      root.querySelector('[data-fiscal-child-kicker]').textContent = CHILD_FORMS[kind][0].toUpperCase();
      root.querySelector('[data-fiscal-child-dialog-title]').textContent =
        item ? 'Modifier la ligne' : 'Nouvelle ligne';
      root.querySelector('[data-fiscal-child-fields]').innerHTML = CHILD_FORMS[kind][1]();
      childForm.reset();
      root.querySelector('[data-fiscal-child-fields]').innerHTML = CHILD_FORMS[kind][1]();
      if (item) Object.entries(item).forEach(([key, value]) => {
        const field = childForm.elements.namedItem(key);
        if (field) field.value = value === null ? '' : value;
      });
      if (typeof childDialog.showModal === 'function') childDialog.showModal();
    }
    function closeChild() { if (childDialog.open) childDialog.close(); }
    function formPayload(form) {
      const payload = {};
      new FormData(form).forEach((value, key) => {
        if (key === 'situations') { (payload.situations = payload.situations || []).push(value); }
        else payload[key] = value;
      });
      return payload;
    }
    async function submitYear(event) {
      event.preventDefault();
      const payload = formPayload(yearForm);
      payload.situations = payload.situations || [];
      try {
        const data = await api(editingYearId ? `/api/modules/fiscal/years/${editingYearId}` : '/api/modules/fiscal/years', {
          method: editingYearId ? 'PUT' : 'POST',
          headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload),
        });
        closeYear(); showToast(editingYearId ? 'Année fiscale modifiée.' : 'Année fiscale créée, checklist générée.');
        if (currentId()) await loadDetail(currentId()); else navigate(`year/${data.year.id}`);
      } catch (error) { yearError.textContent = error.message; }
    }
    async function submitChild(event) {
      event.preventDefault();
      const payload = formPayload(childForm);
      try {
        await api(`/api/modules/fiscal/years/${currentId()}/${childKind}${editingChildId ? `/${editingChildId}` : ''}`, {
          method: editingChildId ? 'PUT' : 'POST',
          headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload),
        });
        closeChild(); showToast('Ligne enregistrée.'); await loadDetail(currentId());
      } catch (error) { childError.textContent = error.message; }
    }
    async function patchYear(id, payload, message) {
      await api(`/api/modules/fiscal/years/${id}`, { method: 'PATCH',
        headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload) });
      showToast(message);
    }
    async function onClick(event) {
      if (event.target.closest('[data-fiscal-new-year]')) { openYearDialog(null); return; }
      if (event.target.closest('[data-fiscal-close]')) { closeYear(); return; }
      if (event.target.closest('[data-fiscal-child-close]')) { closeChild(); return; }
      if (event.target.closest('[data-fiscal-back]')) { navigate(''); return; }
      const tab = event.target.closest('[data-fiscal-filter]');
      if (tab) { filter = tab.dataset.fiscalFilter; renderList(); return; }
      const editYear = event.target.closest('[data-fiscal-edit-year]');
      if (editYear) { openYearDialog(years.concat(archivedYears).find(y => String(y.id) === editYear.dataset.fiscalEditYear)); return; }
      if (event.target.closest('[data-fiscal-edit-current]') && detail) { openYearDialog(detail.year); return; }
      const archive = event.target.closest('[data-fiscal-archive-year]');
      if (archive) {
        const was = archive.dataset.archived === '1';
        if (!was && !window.confirm(`Archiver l'année ${archive.dataset.title} ? Elle sortira de la liste et de la comparaison, sans perte.`)) return;
        try { await patchYear(archive.dataset.fiscalArchiveYear, { archived: was ? 0 : 1 }, was ? 'Année désarchivée.' : 'Année archivée.');
          if (currentId()) { if (was) await loadDetail(currentId()); else navigate('archives'); }
          else await loadList();
        } catch (error) { showToast(error.message, true); } return;
      }
      if (event.target.closest('[data-fiscal-delete-current]') && detail) {
        if (!window.confirm(`Supprimer le dossier fiscal ${detail.year.income_year} et tout son contenu ? Les opérations du foyer ne sont pas supprimées.`)) return;
        try { await api(`/api/modules/fiscal/years/${detail.year.id}`, { method: 'DELETE' });
          showToast('Dossier fiscal supprimé.'); navigate('');
        } catch (error) { showToast(error.message, true); } return;
      }
      const newChild = event.target.closest('[data-fiscal-new-child]');
      if (newChild) { openChildDialog(newChild.dataset.fiscalNewChild, null); return; }
      const editChild = event.target.closest('[data-fiscal-edit-child]');
      if (editChild && detail) {
        const [kind, id] = editChild.dataset.fiscalEditChild.split(':');
        openChildDialog(kind, (detail[kind] || []).find(r => String(r.id) === id)); return;
      }
      const deleteChild = event.target.closest('[data-fiscal-delete-child]');
      if (deleteChild) {
        const [kind, id] = deleteChild.dataset.fiscalDeleteChild.split(':');
        if (!window.confirm('Supprimer cette ligne du dossier fiscal ?')) return;
        try { await api(`/api/modules/fiscal/years/${currentId()}/${kind}/${id}`, { method: 'DELETE' });
          showToast('Ligne supprimée.'); await loadDetail(currentId());
        } catch (error) { showToast(error.message, true); } return;
      }
      if (event.target.closest('[data-fiscal-import]')) {
        const file = view.querySelector('[data-fiscal-import-file]');
        const text = view.querySelector('[data-fiscal-import-text]');
        try {
          if (file && file.files && file.files[0]) {
            const body = new FormData(); body.append('document', file.files[0]);
            importProposal = await api('/api/modules/fiscal/import', { method: 'POST', body });
          } else {
            importProposal = await api('/api/modules/fiscal/import', { method: 'POST',
              headers: { 'Content-Type': 'application/json' },
              body: JSON.stringify({ text: text ? text.value : '' }) });
          }
          renderDetail();
        } catch (error) { showToast(error.message, true); } return;
      }
      if (event.target.closest('[data-fiscal-import-apply]') && detail && importProposal) {
        const p = { ...(importProposal.proposal || {}) };
        delete p.income_year; delete p.tax_year;
        const payload = { ...detail.year, ...p, situations: detail.year.situations,
          document_name: importProposal.filename || detail.year.document_name,
          import_validated: 1 };
        try { await api(`/api/modules/fiscal/years/${currentId()}`, { method: 'PUT',
            headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload) });
          await api(`/api/modules/fiscal/years/${currentId()}/documents`, { method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ label: importProposal.filename || 'Document officiel importé',
              kind: 'Document officiel', extracted_summary: importProposal.summary || '',
              validated: 1 }) });
          importProposal = null; showToast('Chiffres importés appliqués après relecture.');
          await loadDetail(currentId());
        } catch (error) { showToast(error.message, true); } return;
      }
      if (event.target.closest('[data-fiscal-estimate]')) {
        const kind = view.querySelector('[data-fiscal-estimate-kind]').value;
        const amount = view.querySelector('[data-fiscal-estimate-amount]').value;
        const taxable = view.querySelector('[data-fiscal-estimate-taxable]').value;
        try { const data = await api('/api/modules/fiscal/estimate', { method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ kind, amount, taxable_income: taxable }) });
          view.querySelector('[data-fiscal-estimate-result]').textContent =
            `Effet estimé : ${money(data.estimated_saving)} (${data.basis}). ${data.disclaimer}`;
        } catch (error) { showToast(error.message, true); } return;
      }
      if (event.target.closest('[data-fiscal-link]')) {
        const candidate = view.querySelector('[data-fiscal-candidate]');
        const purpose = view.querySelector('[data-fiscal-purpose]');
        if (!candidate.value) { showToast('Choisissez une opération à rattacher.', true); return; }
        try { await api(`/api/modules/fiscal/years/${currentId()}/expenses`, { method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ transaction_id: candidate.value, purpose: purpose.value }) });
          showToast('Opération rattachée.'); await loadDetail(currentId());
        } catch (error) { showToast(error.message, true); } return;
      }
      const unlink = event.target.closest('[data-fiscal-unlink]');
      if (unlink) {
        try { await api(`/api/modules/fiscal/years/${currentId()}/expenses/${unlink.dataset.fiscalUnlink}`, { method: 'DELETE' });
          showToast('Opération détachée.'); await loadDetail(currentId());
        } catch (error) { showToast(error.message, true); } return;
      }
      if (event.target.closest('select, button, a, input, label, textarea')) return;
      const card = event.target.closest('[data-fiscal-open]');
      if (card) navigate(`year/${card.dataset.fiscalOpen}`);
    }
    async function onChange(event) {
      const status = event.target.closest('[data-fiscal-status]');
      if (!status) return;
      try { await patchYear(status.dataset.fiscalStatus, { status: status.value }, 'Statut mis à jour.');
        if (currentId()) await loadDetail(currentId()); else await loadList();
      } catch (error) { showToast(error.message, true); }
    }
    function onKeydown(event) {
      if (event.target.closest('select, button, a, input, textarea')) return;
      const card = event.target.closest && event.target.closest('[data-fiscal-open]');
      if (card && (event.key === 'Enter' || event.key === ' ')) { event.preventDefault(); navigate(`year/${card.dataset.fiscalOpen}`); }
    }
    root.addEventListener('click', onClick); root.addEventListener('change', onChange);
    root.addEventListener('keydown', onKeydown);
    if (yearForm) yearForm.addEventListener('submit', submitYear);
    if (childForm) childForm.addEventListener('submit', submitChild);
    if (yearDialog) yearDialog.addEventListener('click', e => { if (e.target === yearDialog) closeYear(); });
    if (childDialog) childDialog.addEventListener('click', e => { if (e.target === childDialog) closeChild(); });

    const subroute = String(context.subroute || '');
    const match = subroute.match(/^year\/(\d+)$/);
    const ready = match ? loadDetail(match[1])
      : loadList().then(() => {
          if (subroute === 'archives') { filter = 'archives'; renderList(); }
          if (subroute === 'new') openYearDialog(null);
        });
    ready.catch(error => { if (!disposed) view.innerHTML = `${heading('')}
      <section class="panel property-empty"><div class="empty-state"><div class="empty-illustration">%</div>
      <strong>Fiscal indisponible</strong><span>${escapeHtml(error.message)}</span>
      <button type="button" class="button button-quiet" data-fiscal-back>← Retour</button></div></section>`; });
    return function unmount() {
      disposed = true; closeYear(); closeChild();
      root.removeEventListener('click', onClick); root.removeEventListener('change', onChange);
      root.removeEventListener('keydown', onKeydown);
      if (yearForm) yearForm.removeEventListener('submit', submitYear);
      if (childForm) childForm.removeEventListener('submit', submitChild);
    };
  }
  if (!register()) document.addEventListener('gestimenage:modules-ready', register, { once: true });
})();
