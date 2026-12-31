/*
 * Option Projets — vue intégrée au shell GestiMénage.
 * Objectif concret, jalons attribués, baromètre de santé,
 * financement ouvert, équilibre forcé, ROI indicatif, souvenirs
 * et archivage, patterns graphiques du cœur.
 */
(function () {
  'use strict';

  const PERIODS = [
    ['all', 'Tous'], ['current', 'En cours'], ['upcoming', 'À venir'],
    ['past', 'Passés'], ['archives', 'Archives'],
  ];
  const STATUSES = [
    ['idee', 'Idée'], ['planifie', 'Planifié'], ['en_cours', 'En cours'],
    ['en_pause', 'En pause'], ['termine', 'Terminé'], ['annule', 'Annulé'],
  ];
  const TYPES = [
    ['maison', 'Maison'], ['jardin', 'Jardin'], ['equipement', 'Équipement'],
    ['administratif', 'Administratif'], ['famille', 'Famille'], ['autre', 'Autre'],
  ];
  const FUNDING_TYPES = [
    ['epargne', 'Épargne ou fonds propres'],
    ['compte_commun', 'Compte commun'],
    ['emprunt', 'Emprunt ou crédit'],
    ['prime', 'Prime ou aide'],
    ['revente', 'Revente'],
    ['participation', 'Participation'],
    ['autre', 'Autre'],
  ];
  const MILESTONE_STATES = [
    ['a_faire', 'À faire'], ['en_cours', 'En cours'], ['fait', 'Fait'],
  ];
  const QUOTE_STATES = [
    ['propose', 'Devis proposé'], ['valide', 'Devis validé'],
  ];
  const PAYMENT_SOURCES = [
    ['visa', 'Carte Visa'], ['mastercard', 'Carte Mastercard'],
    ['carte', 'Autre carte'], ['especes', 'Espèces'],
    ['virement', 'Virement'], ['compte', 'Compte bancaire'],
    ['autre', 'Autre source'],
  ];
  const ICONS = { maison: '🏠', jardin: '🌿', equipement: '🔧', administratif: '🗂️', famille: '👨‍👩‍👧', autre: '🎯' };

  function register() {
    if (!window.GestiModules || typeof window.GestiModules.register !== 'function') return false;
    window.GestiModules.register('projets', { mount });
    return true;
  }

  function mount(root, context) {
    const { api, money, escapeHtml, fmtDate, showToast, navigate, readOnly } = context;
    const view = root.querySelector('[data-projets-root]');
    const dialog = root.querySelector('[data-projets-dialog]');
    const form = root.querySelector('[data-projets-form]');
    const formError = root.querySelector('[data-projets-form-error]');
    const dialogTitle = root.querySelector('[data-projets-dialog-title]');
    const submitButton = root.querySelector('[data-projets-submit]');
    let items = [];
    let archivedItems = [];
    let summary = {};
    let members = [];
    let detail = null;
    let activePeriod = 'all';
    let memberFilter = '';
    let statusFilter = '';
    let editingId = null;
    let disposed = false;

    const disabled = readOnly ? 'disabled title="Mode démo — lecture seule"' : '';
    const statusOptions = selected => STATUSES.map(([key, label]) =>
      `<option value="${key}" ${key === selected ? 'selected' : ''}>${label}</option>`).join('');
    const fundingOptions = selected => FUNDING_TYPES.map(([key, label]) =>
      `<option value="${key}" ${key === selected ? 'selected' : ''}>${label}</option>`).join('');
    const milestoneStateOptions = selected => MILESTONE_STATES.map(([key, label]) =>
      `<option value="${key}" ${key === selected ? 'selected' : ''}>${label}</option>`).join('');
    const quoteStateOptions = selected => QUOTE_STATES.map(([key, label]) =>
      `<option value="${key}" ${key === selected ? 'selected' : ''}>${label}</option>`).join('');
    const sourceOptions = selected => PAYMENT_SOURCES.map(([key, label]) =>
      `<option value="${key}" ${key === selected ? 'selected' : ''}>${label}</option>`).join('');
    const fmtDateTime = value => {
      const text = String(value || '');
      if (!text) return '';
      const time = text.slice(11, 16);
      return fmtDate(text.slice(0, 10)) + (time ? ` à ${time}` : '');
    };
    const closureTrace = entry => {
      const history = entry.closure_history || [];
      const lines = history.map(h =>
        `<br><small>${escapeHtml(h.action_label || h.action)} le ${escapeHtml(fmtDateTime(h.created_at))}${h.actor ? ` par ${escapeHtml(h.actor)}` : ''}${h.note ? ` — ${escapeHtml(h.note)}` : ''}</small>`).join('');
      if (entry.closed) {
        return `<br><small><strong>🔒 Clôturé définitivement</strong> — modification, suppression et retrait du paiement bloqués. Réouverture explicite du gestionnaire uniquement.</small>${lines}`;
      }
      if (entry.reopened) {
        return `<br><small><strong>Jalon rouvert</strong>${entry.reopened_at ? ` le ${escapeHtml(fmtDateTime(entry.reopened_at))}` : ''}${entry.reopened_by ? ` par ${escapeHtml(entry.reopened_by)}` : ''}${entry.reopen_note ? ` — ${escapeHtml(entry.reopen_note)}` : ''} : à nouveau modifiable, reclôture explicite ou automatique si les conditions cessent puis redeviennent vraies.</small>${lines}`;
      }
      return lines;
    };
    const quoteBadge = entry => {
      if (entry.closed) return '<span class="module-quote-badge is-closed">🔒 Clôturé définitivement</span>';
      const cls = entry.quote_state === 'valide' ? 'is-valide'
        : String(entry.quote_state || '').startsWith('paye') ? 'is-paye' : '';
      const check = entry.validated ? '✓ ' : '';
      return `<span class="module-quote-badge ${cls}">${check}${escapeHtml(entry.quote_state_label || 'Devis proposé')}</span>`;
    };
    const quoteGapLabel = item => {
      if (!item.budget) return 'budget estimé non renseigné';
      if (!item.quote_budget) return 'aucun devis validé pour l’instant';
      if (item.quote_gap > 0) return `déviance +${money(item.quote_gap)} (${item.quote_deviation_pct} %) vs estimé`;
      if (item.quote_gap < 0) return `couvert, ${money(-item.quote_gap)} sous l’estimé`;
      return 'exactement le budget estimé';
    };
    const memberOptions = selected => '<option value="">Non attribué</option>' +
      members.map(m => `<option value="${m.id}" ${String(m.id) === String(selected || '') ? 'selected' : ''}>${escapeHtml(m.name)}</option>`).join('');
    const badgeClass = item => (
      item.status === 'termine' || item.period === 'past' ? 'module-badge is-past'
        : item.status === 'en_cours' || item.period === 'current' ? 'module-badge is-current'
          : 'module-badge'
    );
    const datesLabel = item => [item.start_date, item.target_date].filter(Boolean)
      .map(value => fmtDate(value)).join(' → ');
    const progressBar = item => `
      <div class="module-progress" role="img" aria-label="Budget consommé : ${escapeHtml(String(item.progress))} %">
        <i class="${item.spent > item.budget && item.budget > 0 ? 'over' : ''}"
           style="width:${Math.max(0, Math.min(100, Number(item.progress) || 0))}%"></i>
      </div>`;
    const amounts = item => `
      <div class="module-amounts module-amounts-4">
        <div><span>BUDGET ESTIMÉ</span><strong>${item.budget ? money(item.budget) : '—'}</strong></div>
        <div><span>BUDGET SUR BASE DES DEVIS</span><strong>${money(item.quote_budget || 0)}</strong><small>${escapeHtml(quoteGapLabel(item))}</small></div>
        <div><span>${item.force_balance ? 'DÉPENSÉ INDICATIF' : 'DÉPENSES RÉELLES'}</span><strong>${money(item.spent)}</strong></div>
        <div><span>RESTE À PAYER</span><strong>${money(item.remaining_to_pay || 0)}</strong><small>reste budget ${item.budget ? money(item.remaining) : '—'}</small></div>
      </div>`;

    // Baromètre de santé : jauge à trois zones, aiguille positionnée
    // par le score, et libellés textuels pour chaque signal, jamais
    // la couleur seule.
    function healthHtml(item, detailed) {
      const health = item.health || { level: 'orange', label: 'À surveiller', score: 50, signals: [] };
      const signals = (health.signals || []).map(signal => `
        <span class="module-health-signal is-${escapeHtml(signal.level)}">
          <i aria-hidden="true"></i><strong>${escapeHtml(signal.label)}</strong>
          <small>${escapeHtml(signal.detail)}</small>
        </span>`).join('');
      return `<div class="module-health is-${escapeHtml(health.level)}"
          role="img" aria-label="Santé du projet : ${escapeHtml(health.label)}. ${escapeHtml((health.signals || []).map(s => `${s.label} : ${s.detail}`).join('. '))}">
        <div class="module-health-head">
          <span class="module-health-title">Baromètre de santé</span>
          <span class="module-health-label">${escapeHtml(health.label)}</span>
        </div>
        <div class="module-health-gauge" aria-hidden="true">
          <span class="zone-red"></span><span class="zone-orange"></span><span class="zone-green"></span>
          <i class="module-health-needle" style="left:${Math.max(2, Math.min(98, Number(health.score) || 0))}%"></i>
        </div>
        <div class="module-health-scale" aria-hidden="true"><span>À risque</span><span>À surveiller</span><span>En bonne santé</span></div>
        ${detailed || true ? `<div class="module-health-signals">${signals}</div>` : ''}
      </div>`;
    }

    function heading(extraButton) {
      return `<div class="page-heading"><div>
        <p class="eyebrow">PROJETS &amp; LOISIRS · OPTION PROJETS</p>
        <h1>Projets</h1>
        <p class="page-subtitle">Objectifs concrets du ménage et des membres : jalons attribués à double statut tâche et devis, budget estimé et budget sur base des devis, dépenses réelles sans double comptage et baromètre de santé.</p>
      </div>${extraButton || ''}</div>`;
    }

    function summaryHtml() {
      const order = ['current', 'upcoming', 'past', 'all'];
      const labels = { current: 'EN COURS', upcoming: 'À VENIR', past: 'PASSÉS', all: 'TOUS' };
      return `<div class="loan-summary module-summary" aria-label="Totaux par période">${order.map(key => {
        const item = summary[key] || { count: 0, budget: 0, spent: 0, remaining: 0 };
        const extra = key === 'all' && summary.all
          ? `${summary.all.overdue_milestones ? ` · ${summary.all.overdue_milestones} jalon(s) en retard` : ''}${summary.all.at_risk ? ` · ${summary.all.at_risk} projet(s) à risque` : ''}` : '';
        return `<article class="loan-stat"><span>${labels[key]} · ${item.count}</span>
          <strong>${money(item.spent)}</strong>
          <small>dépensés sur ${money(item.budget)} estimé · devis validés ${money(item.quote_budget || 0)} · reste à payer ${money(item.remaining_to_pay || 0)}${extra}</small></article>`;
      }).join('')}</div>`;
    }

    function filtersHtml() {
      const memberOpts = `<option value="">Tous les responsables</option>
        <option value="foyer" ${memberFilter === 'foyer' ? 'selected' : ''}>Foyer entier</option>` +
        members.map(m => `<option value="${m.id}" ${String(m.id) === memberFilter ? 'selected' : ''}>${escapeHtml(m.name)}</option>`).join('');
      const statusOpts = `<option value="">Tous les statuts</option>` +
        STATUSES.map(([key, label]) => `<option value="${key}" ${key === statusFilter ? 'selected' : ''}>${label}</option>`).join('');
      return `<div class="rental-toolbar module-toolbar">
        <div class="tx-mode" role="group" aria-label="Filtrer les projets par période">
          ${PERIODS.map(([key, label]) => `<button type="button" class="tx-mode-btn ${key === activePeriod ? 'active' : ''}"
            data-projets-period="${key}" aria-pressed="${key === activePeriod}">${label}</button>`).join('')}
        </div>
        <label class="scope-filter"><span>RESPONSABLE</span><select data-projets-member-filter aria-label="Filtrer par responsable">${memberOpts}</select></label>
        <label class="scope-filter"><span>STATUT</span><select data-projets-status-filter aria-label="Filtrer par statut">${statusOpts}</select></label>
        <span class="rental-toolbar-note">${activePeriod === 'archives'
          ? `${archivedItems.length} projet(s) archivé(s), hors totaux courants.`
          : 'Baromètre sur chaque carte : avancement, délais, budget. Statut éditable sur la carte.'}</span></div>`;
    }

    function card(item) {
      const tags = [
        item.archived ? '<span class="rental-tag">Archivé</span>' : '',
        item.force_balance ? '<span class="rental-tag">Équilibré, indicatif</span>' : '',
        item.funding_count ? `<span class="rental-tag">Financement ${money(item.funding_total)}</span>` : '',
        item.roi_years ? `<span class="rental-tag">Retour ≈ ${item.roi_years} an(s)</span>` : '',
        item.linked_trip ? `<span class="rental-tag">Voyage lié : ${escapeHtml(item.linked_trip.label || '')}</span>` : '',
        item.milestones_overdue ? `<span class="rental-tag">${item.milestones_overdue} jalon(s) en retard</span>` : '',
      ].join('');
      const subtitle = [item.type_label, item.member_label,
        item.members_text, item.priority ? `Priorité ${item.priority.toLowerCase()}` : '']
        .filter(Boolean).join(' · ');
      const next = item.next_milestone
        ? `Prochain jalon : ${item.next_milestone.label}${item.next_milestone.due_date ? ` · ${fmtDate(item.next_milestone.due_date)}` : ''}${item.next_milestone.member_label && item.next_milestone.member_label !== 'Non attribué' ? ` · ${item.next_milestone.member_label}` : ''}`
        : (item.milestones_total ? 'Tous les jalons sont faits' : 'Aucun jalon défini');
      const inner = `
        <div class="rental-card-head">
          <div class="rental-card-title"><span class="rental-card-icon" aria-hidden="true">${ICONS[item.project_type] || '🎯'}</span>
            <span><strong>${escapeHtml(item.title)}</strong>
            <small>${escapeHtml(subtitle)}${datesLabel(item) ? ` · ${escapeHtml(datesLabel(item))}` : ''}</small></span>
          </div><span class="${badgeClass(item)}">${escapeHtml(item.status_label || item.period_label)}</span>
        </div>
        ${item.objective ? `<p class="module-objective">${escapeHtml(item.objective)}</p>` : ''}
        ${healthHtml(item, false)}
        ${amounts(item)}${progressBar(item)}
        <div class="module-card-foot">
          <span>${escapeHtml(next)} · ${item.milestones_done}/${item.milestones_total} jalon(s)</span>
          ${item.virtual ? '' : `<label class="module-status-field"><span>Statut</span>
            <select data-projets-status="${item.id}" ${disabled} aria-label="Statut de ${escapeHtml(item.title)}">${statusOptions(item.status)}</select></label>
            <button type="button" class="button button-quiet module-small-button" data-projets-archive="${item.id}" data-projets-archive-title="${escapeHtml(item.title)}" data-projets-archived="${item.archived ? '1' : '0'}" ${disabled}>${item.archived ? 'Désarchiver' : 'Archiver'}</button>
            <span class="module-card-open">Ouvrir la fiche →</span>`}
        </div>
        ${tags ? `<div class="rental-card-tags">${tags}</div>` : ''}`;
      return item.virtual
        ? `<article class="rental-card module-trip-card">${inner}</article>`
        : `<article class="rental-card module-trip-card is-clickable" data-projets-open="${item.id}" tabindex="0" role="button" aria-label="Ouvrir le projet ${escapeHtml(item.title)}">${inner}</article>`;
    }

    function visibleItems() {
      let visible = activePeriod === 'archives' ? archivedItems
        : activePeriod === 'all' ? items : items.filter(i => i.period === activePeriod);
      if (memberFilter === 'foyer') visible = visible.filter(i => !i.member_id);
      else if (memberFilter) visible = visible.filter(i => String(i.member_id || '') === memberFilter);
      if (statusFilter) visible = visible.filter(i => i.status === statusFilter);
      return visible;
    }

    function renderList() {
      const visible = visibleItems();
      view.innerHTML = `
        ${heading(`<button type="button" class="button button-primary" data-projets-new ${disabled}><span class="plus">+</span>Ajouter un projet</button>`)}
        ${summaryHtml()}${filtersHtml()}
        ${visible.length ? `<div class="module-trip-grid">${visible.map(card).join('')}</div>`
          : `<section class="panel property-empty"><div class="empty-state">
              <div class="empty-illustration">🎯</div><strong>${activePeriod === 'archives' ? 'Aucun projet archivé' : 'Aucun projet dans ce filtre'}</strong>
              <span>${activePeriod === 'archives' ? 'Les projets archivés apparaîtront ici, avec tout leur dossier.' : 'Ajoutez un objectif concret, même ancien et sans détails budgétaires : tout reste modulable.'}</span>
              <button type="button" class="button button-primary" data-projets-new ${disabled}>Ajouter un projet</button>
            </div></section>`}
        <footer class="page-footer">GestiMénage <span>·</span> Option Projets intégrée à l’application.</footer>`;
    }

    async function loadList(openCreate, initialPeriod) {
      const data = await api('/api/modules/projets/projects');
      if (disposed) return;
      items = data.projects || [];
      archivedItems = data.archived_projects || [];
      summary = data.summary || {};
      members = data.members || [];
      if (initialPeriod) activePeriod = initialPeriod;
      renderList();
      if (openCreate) openDialog();
    }

    function infoRows(item) {
      const rows = [
        ['Objectif', item.objective], ['Type', item.type_label],
        ['Catégorie historique', item.category && item.category !== item.type_label ? item.category : ''],
        ['Responsable', item.member_label],
        ['Membres concernés', item.members_text],
        ['Priorité', item.priority],
        ['Période', datesLabel(item)],
        ['Contact', item.contact], ['Référence', item.reference],
        ['Voyage lié', item.linked_trip ? item.linked_trip.label : ''],
      ].filter(([, value]) => value);
      return rows.length
        ? `<div class="module-info-grid">${rows.map(([label, value]) =>
            `<div><span>${label}</span><strong>${escapeHtml(value)}</strong></div>`).join('')}</div>`
        : '<p class="page-subtitle">Aucune info pratique renseignée.</p>';
    }

    function roiSection(item) {
      if (!item.annual_gain && !item.roi_notes) {
        return `<section class="panel">
          <div class="panel-heading"><div><div class="section-kicker">RETOUR SUR INVESTISSEMENT</div><h2>Retour estimé</h2></div>
          <span class="panel-badge">FACULTATIF</span></div>
          <p class="page-subtitle module-panel-subtitle">Renseignez un gain ou une économie estimée par an dans « Modifier » pour calculer un délai de retour indicatif, par exemple isolation, panneaux ou appareil plus économe.</p>
        </section>`;
      }
      return `<section class="panel">
        <div class="panel-heading"><div><div class="section-kicker">RETOUR SUR INVESTISSEMENT</div><h2>Retour estimé, indicatif</h2></div>
        <span class="panel-badge">${item.roi_years ? `≈ ${item.roi_years} AN(S)` : 'À COMPLÉTER'}</span></div>
        <div class="module-amounts">
          <div><span>COÛT TOTAL</span><strong>${money(item.roi_cost)}</strong></div>
          <div><span>GAIN / ÉCONOMIE PAR AN</span><strong>${money(item.annual_gain)}</strong></div>
          <div><span>DÉLAI DE RETOUR</span><strong>${item.roi_years ? `${item.roi_years} an(s) · ${item.roi_months} mois` : '—'}</strong></div>
        </div>
        ${item.roi_notes ? `<p class="module-comments">${escapeHtml(item.roi_notes)}</p>` : ''}
        <p class="page-subtitle module-panel-subtitle">Estimation purement indicative, sans garantie : elle aide à décider, elle ne promet rien.</p>
      </section>`;
    }

    function milestonesSection(data) {
      const item = data.project;
      const rows = data.milestones.map((entry, index) => {
        const rowClass = entry.closed ? 'module-row-closed'
          : entry.validated ? 'module-row-validated'
            : entry.overdue ? 'module-row-overdue' : '';
        const payForm = entry.can_pay ? `
          <form data-projets-pay-form="${entry.id}" class="module-inline-form">
            <div class="form-grid">
              <label class="field"><span>Payer (€)${entry.remaining_amount ? ` · reste ${money(entry.remaining_amount)}` : ''}</span>
                <input name="amount" type="number" step="0.01" min="0.01" ${entry.remaining_amount ? `max="${entry.remaining_amount}"` : ''} value="${entry.remaining_amount || ''}" required></label>
              <label class="field"><span>Source</span><select name="source">${sourceOptions('virement')}</select></label>
              <label class="field"><span>Date du paiement</span><input name="date" type="date"></label>
              <label class="field"><span>Note</span><input name="note" maxlength="600" placeholder="Acompte, solde…"></label>
            </div>
            <p class="form-error" data-projets-child-error role="alert"></p>
            <div class="panel-actions">
              <button type="submit" class="button button-primary module-small-button" ${disabled}>Payer</button>
              <span class="rental-toolbar-note">Acompte ou totalité : le paiement alimente les dépenses réelles ; la totalité clôture le jalon définitivement.</span>
            </div>
          </form>` : '';
        return `<tr class="${rowClass}">
        <td><span class="module-move-buttons">
            <button type="button" class="button button-quiet module-small-button" data-projets-move="${entry.id}" data-projets-move-dir="-1" ${disabled} ${index === 0 || entry.closed ? 'disabled title="Jalon clôturé définitivement"' : ''} aria-label="Monter le jalon ${escapeHtml(entry.label)}">↑</button>
            <button type="button" class="button button-quiet module-small-button" data-projets-move="${entry.id}" data-projets-move-dir="1" ${disabled} ${index === data.milestones.length - 1 || entry.closed ? 'disabled title="Jalon clôturé définitivement"' : ''} aria-label="Descendre le jalon ${escapeHtml(entry.label)}">↓</button>
          </span><strong>${entry.closed ? '🔒 ' : ''}${escapeHtml(entry.label)}</strong>
          ${entry.note ? `<br><small>${escapeHtml(entry.note)}</small>` : ''}${closureTrace(entry)}
          ${entry.overdue ? '<br><small class="module-overdue-label">En retard</small>' : ''}
</td>
        <td>${entry.due_date ? escapeHtml(fmtDate(entry.due_date)) : '—'}</td>
        <td>${escapeHtml(entry.member_label)}</td>
        <td class="align-right">${entry.amount ? money(entry.amount) : '—'}
          ${entry.paid_amount ? `<br><small>payé ${money(entry.paid_amount)} · reste ${money(entry.remaining_amount)}</small>` : ''}</td>
        <td><label class="module-status-field"><span class="visually-hidden">État de la tâche</span>
          <select data-projets-milestone-state="${entry.id}" ${disabled} ${entry.closed ? 'disabled title="Jalon clôturé définitivement"' : ''} aria-label="État de la tâche du jalon ${escapeHtml(entry.label)}">${milestoneStateOptions(entry.task_state || entry.state)}</select></label>
          <br>${quoteBadge(entry)}</td>
        <td class="align-right module-row-actions">
          ${entry.can_validate ? `<button type="button" class="button button-primary module-small-button" data-projets-validate-milestone="${entry.id}" ${disabled}>✓ Valider le devis</button>` : ''}
          ${entry.closed ? `<span class="rental-tag">🔒 Clôturé définitivement</span>
          <button type="button" class="button button-quiet module-small-button" data-projets-reopen-milestone="${entry.id}" ${disabled}>Rouvrir…</button>` : `
          <button type="button" class="button button-quiet module-small-button" data-projets-edit-milestone="${entry.id}" ${disabled}>Modifier</button>
          <button type="button" class="button button-quiet module-small-button" data-projets-delete-milestone="${entry.id}" ${disabled}>Supprimer</button>
          ${entry.can_reclose ? `<button type="button" class="button button-primary module-small-button" data-projets-reclose-milestone="${entry.id}" ${disabled}>Reclôturer définitivement</button>` : ''}`}
          ${entry.can_pay ? `<button type="button" class="button button-primary module-small-button" data-projets-pay-toggle="${entry.id}" ${disabled} aria-expanded="false">Payer</button>` : ''}
        </td></tr>${payForm ? `<tr class="module-pay-row" data-projets-pay-row="${entry.id}" hidden><td colspan="6">${payForm}</td></tr>` : ''}`;
      }).join('');
      return `<section class="panel">
        <div class="panel-heading"><div><div class="section-kicker">JALONS</div><h2>Jalons attribués</h2></div>
        <span class="panel-badge">${item.milestones_done}/${item.milestones_total} FAIT(S)${item.milestones_overdue ? ` · ${item.milestones_overdue} EN RETARD` : ''}</span></div>
        <p class="page-subtitle module-panel-subtitle">Chaque jalon a deux statuts : la tâche (à faire, en cours, fait) et le montant (devis proposé, devis validé, payé en acompte ou en totalité). Un jalon fait peut être validé : son devis entre alors dans la tuile « Budget sur base des devis ». <strong>Tâche « Fait » et devis payé en totalité = jalon « Clôturé définitivement »</strong> : modification, suppression, déplacement et retrait du paiement sont bloqués ; seule une réouverture explicite du gestionnaire, confirmée et tracée, le déverrouille. Un acompte ne verrouille rien. Déplacez les jalons avec ↑ ↓ ou triez-les par date cible.</p>
        <div class="panel-actions">
          <button type="button" class="button button-quiet module-small-button" data-projets-sort-milestones ${disabled}>Trier par date cible</button>
        </div>
        ${rows ? `<div class="table-wrap"><table><thead><tr><th>JALON</th><th>DATE CIBLE</th><th>ATTRIBUÉ À</th><th class="align-right">DEVIS · PAYÉ · RESTE</th><th>TÂCHE · MONTANT</th><th></th></tr></thead><tbody>${rows}</tbody></table></div>`
          : '<div class="empty-state module-empty-inline"><strong>Aucun jalon défini</strong><span>Découpez l’objectif en étapes datées et attribuées ci-dessous.</span></div>'}
        <form data-projets-milestone-form class="module-inline-form">
          <input type="hidden" name="id">
          <div class="form-grid">
            <label class="field"><span>Libellé du jalon</span><input name="label" required maxlength="200" placeholder="Ex. Devis signé, commande passée…"></label>
            <label class="field"><span>Date cible</span><input name="due_date" type="date"></label>
            <label class="field"><span>Attribué à</span><select name="member_id">${memberOptions('')}</select></label>
            <label class="field"><span>Statut de la tâche</span><select name="state">${milestoneStateOptions('a_faire')}</select></label>
            <label class="field"><span>Montant du devis (€, facultatif)</span><input name="amount" type="number" step="0.01" min="0" value="0"></label>
            <label class="field"><span>Statut du montant</span><select name="quote_state">${quoteStateOptions('propose')}</select></label>
            <label class="field"><span>Note</span><input name="note" maxlength="600" placeholder="Précision utile"></label>
          </div>
          <p class="form-error" data-projets-child-error role="alert"></p>
          <div class="panel-actions"><button type="submit" class="button button-primary" ${disabled} data-projets-milestone-submit>Ajouter le jalon</button></div>
        </form></section>`;
    }

    function financementSection(data) {
      const item = data.project;
      const rows = data.financements.map(entry => `<tr>
        <td><strong>${escapeHtml(entry.label || entry.source_label)}</strong><br><small>${escapeHtml(entry.source_label)}${entry.account_label ? ` · ${escapeHtml(entry.account_label)}` : ''}${entry.transaction_id ? ' · opération rattachée' : ''}</small></td>
        <td class="align-right amount income">${money(entry.amount)}</td>
        <td class="align-right module-row-actions">
          <button type="button" class="button button-quiet module-small-button" data-projets-edit-financement="${entry.id}" ${disabled}>Modifier</button>
          <button type="button" class="button button-quiet module-small-button" data-projets-delete-financement="${entry.id}" ${disabled}>Supprimer</button>
        </td></tr>`).join('');
      return `<section class="panel">
        <div class="panel-heading"><div><div class="section-kicker">FINANCEMENT</div><h2>Sources de financement</h2></div>
        <span class="panel-badge">${money(item.funding_total)} APPORTÉS</span></div>
        <p class="page-subtitle module-panel-subtitle">Ouvert à toutes les sources, retrouvées ou non dans la base : épargne, compte commun, emprunt, prime ou aide, revente, participation… Le rattachement reste facultatif.</p>
        ${rows ? `<div class="table-wrap"><table><thead><tr><th>SOURCE</th><th class="align-right">MONTANT APPORTÉ</th><th></th></tr></thead><tbody>${rows}</tbody></table></div>`
          : '<div class="empty-state module-empty-inline"><strong>Aucune source renseignée</strong><span>Ajoutez une ou plusieurs sources ci-dessous.</span></div>'}
        <form data-projets-financement-form class="module-inline-form">
          <input type="hidden" name="id">
          <div class="form-grid">
            <label class="field"><span>Type de source</span><select name="source_type">${fundingOptions('autre')}</select></label>
            <label class="field"><span>Libellé</span><input name="label" maxlength="200" placeholder="Ex. Prime énergie, épargne maison…"></label>
            <label class="field"><span>Montant apporté (€)</span><input name="amount" type="number" step="0.01" min="0" value="0"></label>
            <label class="field"><span>Compte existant (facultatif)</span><select name="account_id">
              <option value="">Aucun compte rattaché</option>
              ${data.accounts.map(a => `<option value="${a.id}">${escapeHtml([a.name, a.bank, a.account_type].filter(Boolean).join(' · '))}</option>`).join('')}
            </select></label>
            <label class="field field-wide"><span>Opération existante (facultative)</span><select name="transaction_id">
              <option value="">Aucune opération rattachée</option>
              ${data.funding_candidates.map(t => `<option value="${t.id}">${escapeHtml(fmtDate(t.date))} · ${escapeHtml(t.label)} · ${money(t.amount)}</option>`).join('')}
            </select></label>
          </div>
          <p class="form-error" data-projets-child-error role="alert"></p>
          <div class="panel-actions"><button type="submit" class="button button-primary" ${disabled} data-projets-financement-submit>Ajouter la source</button></div>
        </form></section>`;
    }

    function souvenirsSection(data) {
      const rows = data.souvenirs.map(entry => {
        const isUrl = /^https?:\/\//i.test(entry.reference || '');
        const ref = entry.reference
          ? (isUrl ? `<a href="${escapeHtml(entry.reference)}" target="_blank" rel="noopener noreferrer">${escapeHtml(entry.reference)}</a>`
                   : escapeHtml(entry.reference))
          : '';
        return `<tr><td><strong>${escapeHtml(entry.label)}</strong>${ref ? `<br><small>${ref}</small>` : ''}</td>
          <td class="align-right module-row-actions">
            <button type="button" class="button button-quiet module-small-button" data-projets-edit-souvenir="${entry.id}" ${disabled}>Modifier</button>
            <button type="button" class="button button-quiet module-small-button" data-projets-delete-souvenir="${entry.id}" ${disabled}>Supprimer</button>
          </td></tr>`;
      }).join('');
      return `<section class="panel">
        <div class="panel-heading"><div><div class="section-kicker">SOUVENIRS</div><h2>Photos et documents</h2></div>
        <span class="panel-badge">${data.souvenirs.length} RÉFÉRENCE${data.souvenirs.length > 1 ? 'S' : ''}</span></div>
        <p class="page-subtitle module-panel-subtitle">Liens d’albums, devis ou références de dossiers, sans héberger les fichiers dans la base.</p>
        ${rows ? `<div class="table-wrap"><table><tbody>${rows}</tbody></table></div>`
          : '<div class="empty-state module-empty-inline"><strong>Aucun souvenir référencé</strong><span>Ajoutez le lien de l’album ou du dossier du projet.</span></div>'}
        <form data-projets-souvenir-form class="module-inline-form">
          <input type="hidden" name="id">
          <div class="form-grid">
            <label class="field"><span>Libellé</span><input name="label" maxlength="200" placeholder="Ex. Album avant / après"></label>
            <label class="field"><span>Lien ou référence</span><input name="reference" maxlength="1000" placeholder="https://… ou dossier NAS / Photos"></label>
          </div>
          <p class="form-error" data-projets-child-error role="alert"></p>
          <div class="panel-actions"><button type="submit" class="button button-primary" ${disabled} data-projets-souvenir-submit>Ajouter le souvenir</button></div>
        </form></section>`;
    }

    function historySection(data) {
      const entries = data.history_entries || [];
      const links = (data.project.links || []).filter(link => link.kind !== 'trip_source');
      if (!entries.length && !links.length) return '';
      return `<section class="panel">
        <div class="panel-heading"><div><div class="section-kicker">HISTORIQUE REPRIS</div><h2>Suivi du projet</h2></div>
        <span class="panel-badge">${entries.length} ÉVÈNEMENT${entries.length > 1 ? 'S' : ''}</span></div>
        ${links.length ? `<div class="rental-card-tags">${links.map(link =>
          `<span class="rental-tag">${escapeHtml(link.kind_label || link.kind)} : ${escapeHtml(link.label || '')}</span>`).join('')}</div>` : ''}
        ${entries.length ? `<div class="table-wrap"><table><thead><tr><th>DATE</th><th>ÉVÈNEMENT</th><th>NOTE</th></tr></thead>
        <tbody>${entries.map(entry => `<tr><td>${escapeHtml(fmtDate(entry.date))}</td>
          <td>${escapeHtml(entry.label || entry.action)}</td>
          <td>${escapeHtml(entry.note || '')}</td></tr>`).join('')}</tbody></table></div>` : ''}
      </section>`;
    }

    function expensesSection(data) {
      const item = data.project;
      const linkedRows = data.expenses.map(entry => `<tr>
              <td>${escapeHtml(fmtDate(entry.date))}</td>
              <td>${escapeHtml(entry.label)}${entry.origin ? `<br><small>${escapeHtml(entry.origin)}</small>` : ''}<br><small>Opération existante rattachée</small></td>
              <td class="align-right amount expense">${money(entry.amount)}</td>
              <td class="align-right"><button type="button" class="button button-quiet module-small-button" data-projets-unlink="${entry.link_id}" ${disabled}>Détacher</button></td>
            </tr>`).join('');
      const extraRows = (data.extra_operations || []).map(entry => `<tr>
              <td>${escapeHtml(fmtDate(entry.date))}</td>
              <td><strong>${escapeHtml(entry.label)}</strong><br><small>Opération extra · ${escapeHtml(entry.source_label)}${entry.note ? ` · ${escapeHtml(entry.note)}` : ''}</small></td>
              <td class="align-right amount expense">${money(entry.amount)}</td>
              <td class="align-right module-row-actions">
                <button type="button" class="button button-quiet module-small-button" data-projets-edit-extra="${entry.id}" ${disabled}>Modifier</button>
                <button type="button" class="button button-quiet module-small-button" data-projets-delete-extra="${entry.id}" ${disabled}>Supprimer</button>
              </td></tr>`).join('');
      const paymentRows = (data.payments || []).map(entry => `<tr>
              <td>${escapeHtml(fmtDate(entry.date))}</td>
              <td><strong>${escapeHtml(entry.label)}</strong><br><small>Paiement du jalon « ${escapeHtml(entry.jalon_label)} » · ${escapeHtml(entry.source_label)}${entry.note ? ` · ${escapeHtml(entry.note)}` : ''}${entry.jalon_closed ? ' · jalon clôturé définitivement, retrait bloqué' : ''}</small></td>
              <td class="align-right amount expense">${money(entry.amount)}</td>
              <td class="align-right">${entry.jalon_closed
                ? '<span class="rental-tag">🔒 Clôturé définitivement</span>'
                : `<button type="button" class="button button-quiet module-small-button" data-projets-delete-payment="${entry.id}" ${disabled}>Retirer</button>`}</td>
            </tr>`).join('');
      const totalRows = data.expenses.length + (data.extra_operations || []).length
        + (data.payments || []).length;
      return `<section class="panel">
          <div class="panel-heading"><div><div class="section-kicker">DÉPENSES RÉELLES</div><h2>Dépenses du projet</h2></div>
          <span class="panel-badge">${money(item.spent_real)} · ${totalRows} ENTRÉE${totalRows > 1 ? 'S' : ''}</span></div>
          <p class="page-subtitle module-panel-subtitle">Trois entrées, chacune comptée une seule fois : opérations existantes rattachées (${money(item.linked_total || 0)}), opérations extra hors opération courante, par exemple un achat carte Visa ou Mastercard (${money(item.extra_total || 0)}), et paiements de jalons (${money(item.payments_total || 0)}). Une opération déjà rattachée à un projet, un voyage, une activité ou un paiement de jalon n’est plus proposée.</p>
          ${totalRows ? `<div class="table-wrap"><table>
            <thead><tr><th>DATE</th><th>DÉPENSE</th><th class="align-right">MONTANT</th><th></th></tr></thead>
            <tbody>${linkedRows}${extraRows}${paymentRows}</tbody></table></div>`
          : `<div class="empty-state module-empty-inline"><strong>Aucune dépense réelle</strong>
               <span>Rattachez une opération existante, ajoutez une opération extra carte, ou payez un jalon.</span></div>`}
          <form data-projets-link-form class="module-inline-form">
            <div class="form-grid">
              <label class="field"><span>Rechercher une opération</span>
                <input type="search" data-projets-candidate-search placeholder="Libellé, date, montant…" aria-label="Rechercher parmi les opérations à rattacher"></label>
              <label class="field field-wide"><span>Opération existante à rattacher</span><select name="transaction_id" required data-projets-candidate-select>
                ${data.candidates.length
                  ? data.candidates.map(entry => `<option value="${entry.id}">${escapeHtml(fmtDate(entry.date))} · ${escapeHtml(entry.label)} · ${money(entry.amount)}</option>`).join('')
                  : '<option value="">Aucune opération disponible</option>'}
              </select></label>
            </div>
            <p class="form-error" data-projets-child-error role="alert"></p>
            <div class="panel-actions"><button type="submit" class="button button-primary" ${data.candidates.length && !readOnly ? '' : 'disabled'}>Rattacher l’opération</button>
            <span class="rental-toolbar-note" data-projets-candidate-count>${data.candidates.length} opération(s) disponible(s), non encore rattachée(s).</span></div>
          </form>
          <form data-projets-extra-form class="module-inline-form">
            <input type="hidden" name="id">
            <div class="form-grid">
              <label class="field"><span>Libellé de l’opération extra</span><input name="label" required maxlength="200" placeholder="Ex. Robinetterie, achat en magasin…"></label>
              <label class="field"><span>Source</span><select name="source">${sourceOptions('visa')}</select></label>
              <label class="field"><span>Date</span><input name="date" type="date"></label>
              <label class="field"><span>Montant (€)</span><input name="amount" type="number" step="0.01" min="0.01" required></label>
              <label class="field"><span>Note</span><input name="note" maxlength="600" placeholder="Précision utile"></label>
            </div>
            <p class="page-subtitle module-panel-subtitle">Pour un versement qui n’est pas passé par une opération courante. Ne l’encodez pas aussi comme opération du foyer, sinon il serait compté deux fois.</p>
            <p class="form-error" data-projets-child-error role="alert"></p>
            <div class="panel-actions"><button type="submit" class="button button-primary" ${disabled} data-projets-extra-submit>Ajouter l’opération extra</button></div>
          </form>
        </section>`;
    }

    function renderDetail(data) {
      detail = data;
      members = data.members || members;
      const item = data.project;
      view.innerHTML = `
        <div class="page-heading"><div>
          <p class="eyebrow">PROJETS &amp; LOISIRS · OPTION PROJETS</p>
          <h1>${escapeHtml(item.title)}</h1>
          <p class="page-subtitle">${escapeHtml(item.objective || [item.type_label, item.member_label].filter(Boolean).join(' · '))}</p>
        </div>
        <div class="module-heading-actions">
          <label class="module-status-field"><span>Statut</span>
            <select data-projets-status="${item.id}" ${disabled}>${statusOptions(item.status)}</select></label>
          <button type="button" class="button button-quiet" data-projets-edit ${disabled}>Modifier</button>
          <button type="button" class="button button-quiet" data-projets-archive="${item.id}" data-projets-archive-title="${escapeHtml(item.title)}" data-projets-archived="${item.archived ? '1' : '0'}" ${disabled}>${item.archived ? 'Désarchiver' : 'Archiver'}</button>
          <button type="button" class="button button-danger-soft" data-projets-delete ${disabled}>Supprimer</button>
          <button type="button" class="button button-quiet" data-projets-back>← ${item.archived ? 'Archives' : 'Tous les projets'}</button>
        </div></div>

        ${item.archived ? `<section class="panel module-archived-banner"><strong>Projet archivé</strong><span>Hors de la liste principale et des totaux courants, dossier complet consultable. Le statut « ${escapeHtml(item.status_label)} » est conservé ; désarchivez pour le retrouver dans la liste.</span></section>` : ''}
        <section class="panel module-health-panel">${healthHtml(item, true)}</section>
        <div class="loan-summary module-summary module-summary-detail projets-summary-detail" aria-label="Budget du projet">
          <article class="loan-stat"><span>BUDGET ESTIMÉ</span><strong>${item.budget ? money(item.budget) : '—'}</strong><small>${escapeHtml(item.status_label)}${item.target_date ? ` · cible ${escapeHtml(fmtDate(item.target_date))}` : ''} · inchangé par les devis</small></article>
          <article class="loan-stat"><span>BUDGET SUR BASE DES DEVIS</span><strong>${money(item.quote_budget || 0)}</strong><small>${item.quote_count || 0} devis validé(s) ou payé(s) · ${escapeHtml(quoteGapLabel(item))}</small></article>
          <article class="loan-stat"><span>${item.force_balance ? 'DÉPENSÉ INDICATIF' : 'DÉPENSES RÉELLES'}</span><strong>${money(item.spent)}</strong>
            <small>${item.force_balance ? 'Équilibré, indicatif' : item.spent_source === 'historique' ? 'montant historique repris, indicatif' : `rattachées ${money(item.linked_total || 0)} · extra ${money(item.extra_total || 0)} · paiements jalons ${money(item.payments_total || 0)}`}</small></article>
          <article class="loan-stat"><span>RESTE À PAYER</span><strong>${money(item.remaining_to_pay || 0)}</strong><small>devis validés non encore payés · reste budget ${item.budget ? money(item.remaining) : '—'}</small></article>
          <article class="loan-stat"><span>FINANCEMENT APPORTÉ</span><strong>${money(item.funding_total)}</strong><small>${item.funding_count} source(s)</small></article>
          <article class="loan-stat"><span>ÉCART FINANCEMENT − DÉPENSES</span><strong>${money(item.funding_gap)}</strong><small>${item.quote_covered ? 'budget estimé couvre les devis validés' : 'devis validés au-delà du budget estimé ou budget absent'}</small></article>
        </div>
        <section class="panel module-progress-panel">${progressBar(item)}
          <label class="module-force-field">
            <input type="checkbox" data-projets-force ${item.force_balance ? 'checked' : ''} ${disabled}>
            <span><strong>Forcer l’équilibre</strong> — dépensé indicatif égal au budget estimé, pour un ancien projet sans détails budgétaires. Les dépenses rattachées restent visibles.</span>
            ${item.force_balance ? '<span class="module-badge is-current">Équilibré, indicatif</span>' : ''}
          </label>
        </section>

        <section class="panel">
          <div class="panel-heading"><div><div class="section-kicker">DOSSIER</div><h2>Objectif et infos pratiques</h2></div></div>
          ${infoRows(item)}
          ${item.comments ? `<p class="module-comments">${escapeHtml(item.comments)}</p>` : ''}
        </section>

        ${milestonesSection(data)}
        ${roiSection(item)}
        ${financementSection(data)}

        ${expensesSection(data)}

        ${historySection(data)}
        ${souvenirsSection(data)}
        <footer class="page-footer">GestiMénage <span>·</span> Option Projets intégrée à l’application.</footer>`;
    }

    async function loadDetail(id) {
      const data = await api(`/api/modules/projets/projects/${id}`);
      if (disposed) return;
      renderDetail(data);
    }
    const currentId = () => {
      const match = String(context.subroute || '').match(/^project\/(\d+)$/);
      return match ? match[1] : null;
    };

    function fillMemberSelect(selected) {
      const select = root.querySelector('[data-projets-member-select]');
      if (!select) return;
      select.innerHTML = '<option value="">Foyer entier</option>' +
        members.map(m => `<option value="${m.id}">${escapeHtml(m.name)}</option>`).join('');
      select.value = selected ? String(selected) : '';
    }

    function fillDialog(item) {
      editingId = item ? item.id : null;
      form.reset();
      fillMemberSelect(item ? item.member_id : '');
      if (dialogTitle) dialogTitle.textContent = item ? 'Modifier le projet' : 'Nouveau projet';
      if (submitButton) submitButton.textContent = item ? 'Enregistrer' : 'Créer le projet';
      if (item) {
        for (const [name, value] of Object.entries(item)) {
          const field = form.elements[name];
          if (!field) continue;
          if (field.type === 'checkbox') field.checked = Boolean(value);
          else field.value = value ?? '';
        }
      } else if (form.elements.status) {
        form.elements.status.value = 'planifie';
      }
    }
    function openDialog(item) {
      if (!dialog) return;
      fillDialog(item || null);
      if (formError) formError.textContent = '';
      if (typeof dialog.showModal === 'function' && !dialog.open) dialog.showModal();
      const title = form.querySelector('[name="title"]');
      if (title) title.focus();
    }
    function closeDialog() { if (dialog && dialog.open) dialog.close(); }

    async function onProjectSubmit(event) {
      event.preventDefault();
      if (formError) formError.textContent = '';
      try {
        const payload = Object.fromEntries(new FormData(form));
        payload.force_balance = form.elements.force_balance.checked ? 1 : 0;
        if (editingId) {
          await api(`/api/modules/projets/projects/${editingId}`, {
            method: 'PUT', headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(payload),
          });
          closeDialog();
          showToast('Projet modifié.');
          await loadDetail(editingId);
        } else {
          await api('/api/modules/projets/projects', {
            method: 'POST', headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(payload),
          });
          closeDialog();
          showToast('Projet créé.');
          if (context.subroute === 'new') navigate('');
          else await loadList(false);
        }
      } catch (error) {
        if (formError) formError.textContent = error.message;
      }
    }

    function fillChildForm(selector, item, submitSelector, submitLabel) {
      const childForm = view.querySelector(selector);
      if (!childForm || !item) return;
      for (const [name, value] of Object.entries(item)) {
        const field = childForm.elements[name];
        if (field) field.value = value ?? '';
      }
      const submit = childForm.querySelector(submitSelector);
      if (submit) submit.textContent = submitLabel;
      childForm.scrollIntoView({ behavior: 'smooth', block: 'center' });
    }

    async function childSubmit(event, selector, path, label) {
      const childForm = event.target.closest(selector);
      if (!childForm) return false;
      event.preventDefault();
      const id = currentId();
      const errorBox = childForm.querySelector('[data-projets-child-error]');
      if (errorBox) errorBox.textContent = '';
      const payload = Object.fromEntries(new FormData(childForm));
      const childId = payload.id;
      delete payload.id;
      try {
        const result = await api(`/api/modules/projets/projects/${id}/${path}${childId ? `/${childId}` : ''}`, {
          method: childId ? 'PUT' : 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(payload),
        });
        showToast(result && result.closed
          ? 'Jalon clôturé définitivement : tâche faite et devis payé en totalité, modification bloquée.'
          : label);
        await loadDetail(id);
      } catch (error) {
        if (errorBox) errorBox.textContent = error.message;
      }
      return true;
    }

    async function onSubmit(event) {
      const payForm = event.target.closest('[data-projets-pay-form]');
      if (payForm && detail) {
        event.preventDefault();
        const jalonId = payForm.dataset.projetsPayForm;
        const entry = detail.milestones.find(i => String(i.id) === jalonId);
        const payload = Object.fromEntries(new FormData(payForm));
        const amount = Number(payload.amount || 0);
        if (entry && entry.remaining_amount && amount >= entry.remaining_amount
            && !window.confirm(`Payer la totalité du jalon « ${entry.label} » ? Il passera à « Fait » et sera clôturé définitivement.`)) return;
        const errorBox = payForm.querySelector('[data-projets-child-error]');
        if (errorBox) errorBox.textContent = '';
        try {
          const result = await api(
            `/api/modules/projets/projects/${detail.project.id}/jalons/${jalonId}/payer`,
            { method: 'POST', headers: { 'Content-Type': 'application/json' },
              body: JSON.stringify(payload) });
          showToast(result.closed
            ? 'Jalon payé en totalité et clôturé définitivement.'
            : 'Paiement enregistré, dépenses réelles mises à jour.');
          await loadDetail(detail.project.id);
        } catch (error) {
          if (errorBox) errorBox.textContent = error.message;
          else showToast(error.message, true);
        }
        return;
      }
      if (await childSubmit(event, '[data-projets-milestone-form]', 'jalons', 'Jalon enregistré.')) return;
      if (await childSubmit(event, '[data-projets-extra-form]', 'operations-extra', 'Opération extra enregistrée.')) return;
      if (await childSubmit(event, '[data-projets-financement-form]', 'financements', 'Financement enregistré.')) return;
      if (await childSubmit(event, '[data-projets-souvenir-form]', 'souvenirs', 'Souvenir enregistré.')) return;
      if (await childSubmit(event, '[data-projets-link-form]', 'expenses', 'Dépense rattachée au projet.')) return;
    }

    async function deleteChild(path, childId, label) {
      const id = currentId();
      try {
        await api(`/api/modules/projets/projects/${id}/${path}/${childId}`, { method: 'DELETE' });
        showToast(label);
        await loadDetail(id);
      } catch (error) { showToast(error.message, true); }
    }

    async function onClick(event) {
      const periodButton = event.target.closest('[data-projets-period]');
      if (periodButton) { activePeriod = periodButton.dataset.projetsPeriod; renderList(); return; }
      if (event.target.closest('[data-projets-new]')) { navigate('new'); return; }
      if (event.target.closest('[data-projets-close]')) {
        closeDialog();
        if (context.subroute === 'new') navigate('');
        return;
      }
      if (event.target.closest('[data-projets-back]')) {
        navigate(detail && detail.project && detail.project.archived ? 'archives' : '');
        return;
      }
      const archiveButton = event.target.closest('[data-projets-archive]');
      if (archiveButton) {
        const wasArchived = archiveButton.dataset.projetsArchived === '1';
        const title = archiveButton.dataset.projetsArchiveTitle || 'ce projet';
        if (!wasArchived && !window.confirm(`Archiver le projet « ${title} » ? Il sortira de la liste principale et des totaux courants, sans perte : jalons, financement, souvenirs et dépenses rattachées resteront consultables dans Archives.`)) return;
        try {
          await api(`/api/modules/projets/projects/${archiveButton.dataset.projetsArchive}`, {
            method: 'PATCH', headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ archived: wasArchived ? 0 : 1 }),
          });
          showToast(wasArchived ? 'Projet désarchivé, de retour dans la liste.' : 'Projet archivé, consultable dans Archives.');
          if (currentId()) {
            if (wasArchived) await loadDetail(currentId());
            else navigate('archives');
          } else {
            await loadList(false, wasArchived ? 'archives' : activePeriod);
          }
        } catch (error) { showToast(error.message, true); }
        return;
      }
      if (event.target.closest('[data-projets-edit]') && detail) { openDialog(detail.project); return; }
      if (event.target.closest('[data-projets-delete]') && detail) {
        if (!window.confirm(`Supprimer le projet « ${detail.project.title} » et tout son dossier (jalons, financement, souvenirs, rattachements) ? Les opérations du foyer et le projet historique du cœur ne sont pas supprimés.`)) return;
        try {
          await api(`/api/modules/projets/projects/${detail.project.id}`, { method: 'DELETE' });
          showToast('Projet supprimé.');
          navigate('');
        } catch (error) { showToast(error.message, true); }
        return;
      }
      const editMilestone = event.target.closest('[data-projets-edit-milestone]');
      if (editMilestone && detail) {
        fillChildForm('[data-projets-milestone-form]',
          detail.milestones.find(i => String(i.id) === editMilestone.dataset.projetsEditMilestone),
          '[data-projets-milestone-submit]', 'Enregistrer le jalon');
        return;
      }
      const delMilestone = event.target.closest('[data-projets-delete-milestone]');
      if (delMilestone) { await deleteChild('jalons', delMilestone.dataset.projetsDeleteMilestone, 'Jalon supprimé.'); return; }
      const editFin = event.target.closest('[data-projets-edit-financement]');
      if (editFin && detail) {
        fillChildForm('[data-projets-financement-form]',
          detail.financements.find(i => String(i.id) === editFin.dataset.projetsEditFinancement),
          '[data-projets-financement-submit]', 'Enregistrer la source');
        return;
      }
      const delFin = event.target.closest('[data-projets-delete-financement]');
      if (delFin) { await deleteChild('financements', delFin.dataset.projetsDeleteFinancement, 'Source supprimée.'); return; }
      const editSouv = event.target.closest('[data-projets-edit-souvenir]');
      if (editSouv && detail) {
        fillChildForm('[data-projets-souvenir-form]',
          detail.souvenirs.find(i => String(i.id) === editSouv.dataset.projetsEditSouvenir),
          '[data-projets-souvenir-submit]', 'Enregistrer le souvenir');
        return;
      }
      const delSouv = event.target.closest('[data-projets-delete-souvenir]');
      if (delSouv) { await deleteChild('souvenirs', delSouv.dataset.projetsDeleteSouvenir, 'Souvenir supprimé.'); return; }
      const unlink = event.target.closest('[data-projets-unlink]');
      if (unlink) { await deleteChild('expenses', unlink.dataset.projetsUnlink, 'Dépense détachée du projet.'); return; }
      const payToggle = event.target.closest('[data-projets-pay-toggle]');
      if (payToggle) {
        const row = view.querySelector(`[data-projets-pay-row="${payToggle.dataset.projetsPayToggle}"]`);
        if (row) {
          row.hidden = !row.hidden;
          payToggle.setAttribute('aria-expanded', String(!row.hidden));
          if (!row.hidden) row.querySelector('input[name="amount"]')?.focus();
        }
        return;
      }
      const validate = event.target.closest('[data-projets-validate-milestone]');
      if (validate && detail) {
        try {
          await api(`/api/modules/projets/projects/${detail.project.id}/jalons/${validate.dataset.projetsValidateMilestone}/valider`,
            { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: '{}' });
          showToast('Jalon validé : son devis entre dans le budget sur base des devis.');
          await loadDetail(detail.project.id);
        } catch (error) { showToast(error.message, true); }
        return;
      }
      const reopen = event.target.closest('[data-projets-reopen-milestone]');
      if (reopen && detail) {
        const entry = detail.milestones.find(i => String(i.id) === reopen.dataset.projetsReopenMilestone);
        if (!window.confirm(`Rouvrir le jalon « ${entry ? entry.label : ''} », clôturé définitivement ? Il redeviendra modifiable (modification, suppression, retrait du paiement). La réouverture est réservée au gestionnaire et sera tracée (qui, quand, note).`)) return;
        const note = window.prompt('Note de réouverture (facultative) :', '');
        if (note === null) return;
        try {
          await api(`/api/modules/projets/projects/${detail.project.id}/jalons/${reopen.dataset.projetsReopenMilestone}/rouvrir`,
            { method: 'POST', headers: { 'Content-Type': 'application/json' },
              body: JSON.stringify({ confirm: true, note }) });
          showToast('Jalon rouvert par le gestionnaire : à nouveau modifiable, réouverture tracée.');
          await loadDetail(detail.project.id);
        } catch (error) { showToast(error.message, true); }
        return;
      }
      const reclose = event.target.closest('[data-projets-reclose-milestone]');
      if (reclose && detail) {
        const entry = detail.milestones.find(i => String(i.id) === reclose.dataset.projetsRecloseMilestone);
        if (!window.confirm(`Reclôturer définitivement le jalon « ${entry ? entry.label : ''} » ? Modification, suppression et retrait du paiement seront à nouveau bloqués.`)) return;
        try {
          await api(`/api/modules/projets/projects/${detail.project.id}/jalons/${reclose.dataset.projetsRecloseMilestone}/recloturer`,
            { method: 'POST', headers: { 'Content-Type': 'application/json' },
              body: JSON.stringify({ confirm: true }) });
          showToast('Jalon reclôturé définitivement.');
          await loadDetail(detail.project.id);
        } catch (error) { showToast(error.message, true); }
        return;
      }
      const move = event.target.closest('[data-projets-move]');
      if (move && detail) {
        const order = detail.milestones.map(i => i.id);
        const index = order.findIndex(id => String(id) === move.dataset.projetsMove);
        const target = index + Number(move.dataset.projetsMoveDir || 0);
        if (index < 0 || target < 0 || target >= order.length) return;
        [order[index], order[target]] = [order[target], order[index]];
        try {
          await api(`/api/modules/projets/projects/${detail.project.id}/jalons/reorder`,
            { method: 'POST', headers: { 'Content-Type': 'application/json' },
              body: JSON.stringify({ order }) });
          await loadDetail(detail.project.id);
        } catch (error) { showToast(error.message, true); }
        return;
      }
      if (event.target.closest('[data-projets-sort-milestones]') && detail) {
        try {
          await api(`/api/modules/projets/projects/${detail.project.id}/jalons/trier-date`,
            { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: '{}' });
          showToast('Jalons triés par date cible.');
          await loadDetail(detail.project.id);
        } catch (error) { showToast(error.message, true); }
        return;
      }
      const editExtra = event.target.closest('[data-projets-edit-extra]');
      if (editExtra && detail) {
        fillChildForm('[data-projets-extra-form]',
          (detail.extra_operations || []).find(i => String(i.id) === editExtra.dataset.projetsEditExtra),
          '[data-projets-extra-submit]', 'Enregistrer l’opération extra');
        return;
      }
      const delExtra = event.target.closest('[data-projets-delete-extra]');
      if (delExtra) { await deleteChild('operations-extra', delExtra.dataset.projetsDeleteExtra, 'Opération extra supprimée.'); return; }
      const delPayment = event.target.closest('[data-projets-delete-payment]');
      if (delPayment) { await deleteChild('paiements', delPayment.dataset.projetsDeletePayment, 'Paiement retiré.'); return; }
      if (event.target.closest('select, button, a, input, label')) return;
      const cardEl = event.target.closest('[data-projets-open]');
      if (cardEl) navigate(`project/${cardEl.dataset.projetsOpen}`);
    }

    async function onChange(event) {
      const memberSelect = event.target.closest('[data-projets-member-filter]');
      if (memberSelect) { memberFilter = memberSelect.value; renderList(); return; }
      const statusSelect = event.target.closest('[data-projets-status-filter]');
      if (statusSelect) { statusFilter = statusSelect.value; renderList(); return; }
      const milestoneState = event.target.closest('[data-projets-milestone-state]');
      if (milestoneState && detail) {
        try {
          const result = await api(`/api/modules/projets/projects/${detail.project.id}/jalons/${milestoneState.dataset.projetsMilestoneState}`, {
            method: 'PATCH', headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ state: milestoneState.value }),
          });
          showToast(result && result.closed
            ? 'Jalon clôturé définitivement : tâche faite et devis payé en totalité, modification bloquée.'
            : 'Jalon mis à jour.');
          await loadDetail(detail.project.id);
        } catch (error) { showToast(error.message, true); }
        return;
      }
      const status = event.target.closest('[data-projets-status]');
      if (status) {
        try {
          await api(`/api/modules/projets/projects/${status.dataset.projetsStatus}`, {
            method: 'PATCH', headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ status: status.value }),
          });
          showToast('Statut mis à jour.');
          if (currentId()) await loadDetail(currentId());
          else await loadList(false);
        } catch (error) { showToast(error.message, true); }
        return;
      }
      const force = event.target.closest('[data-projets-force]');
      if (force && detail) {
        try {
          await api(`/api/modules/projets/projects/${detail.project.id}`, {
            method: 'PATCH', headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ force_balance: force.checked ? 1 : 0 }),
          });
          showToast(force.checked ? 'Équilibre forcé activé, dépensé indicatif.' : 'Équilibre forcé désactivé.');
          await loadDetail(detail.project.id);
        } catch (error) { showToast(error.message, true); }
      }
    }

    function onKeydown(event) {
      if (event.target.closest('select, button, a, input, textarea')) return;
      const cardEl = event.target.closest && event.target.closest('[data-projets-open]');
      if (cardEl && (event.key === 'Enter' || event.key === ' ')) {
        event.preventDefault();
        navigate(`project/${cardEl.dataset.projetsOpen}`);
      }
    }

    function onInput(event) {
      const search = event.target.closest('[data-projets-candidate-search]');
      if (!search || !detail) return;
      const select = view.querySelector('[data-projets-candidate-select]');
      const count = view.querySelector('[data-projets-candidate-count]');
      if (!select) return;
      const needle = search.value.trim().toLocaleLowerCase('fr');
      const matches = (detail.candidates || []).filter(entry =>
        !needle || `${fmtDate(entry.date)} ${entry.label} ${entry.amount}`
          .toLocaleLowerCase('fr').includes(needle));
      select.innerHTML = matches.length
        ? matches.map(entry => `<option value="${entry.id}">${escapeHtml(fmtDate(entry.date))} · ${escapeHtml(entry.label)} · ${money(entry.amount)}</option>`).join('')
        : '<option value="">Aucune opération ne correspond</option>';
      if (count) count.textContent = `${matches.length} opération(s) disponible(s), non encore rattachée(s).`;
    }

    root.addEventListener('click', onClick);
    root.addEventListener('input', onInput);
    root.addEventListener('change', onChange);
    root.addEventListener('keydown', onKeydown);
    root.addEventListener('submit', onSubmit);
    if (form) form.addEventListener('submit', onProjectSubmit);
    if (dialog) dialog.addEventListener('click', event => {
      if (event.target === dialog) {
        closeDialog();
        if (context.subroute === 'new') navigate('');
      }
    });

    const subroute = String(context.subroute || '');
    const match = subroute.match(/^project\/(\d+)$/);
    const ready = match ? loadDetail(match[1])
      : loadList(subroute === 'new', subroute === 'archives' ? 'archives' : null);
    ready.catch(error => {
      if (disposed) return;
      view.innerHTML = `${heading('')}
        <section class="panel property-empty"><div class="empty-state">
          <div class="empty-illustration">🎯</div><strong>Projets indisponible</strong>
          <span>${escapeHtml(error.message)}</span>
          <button type="button" class="button button-quiet" data-projets-back>← Retour</button>
        </div></section>`;
    });

    return function unmount() {
      disposed = true;
      closeDialog();
      root.removeEventListener('click', onClick);
      root.removeEventListener('input', onInput);
      root.removeEventListener('change', onChange);
      root.removeEventListener('keydown', onKeydown);
      root.removeEventListener('submit', onSubmit);
      if (form) form.removeEventListener('submit', onProjectSubmit);
    };
  }

  if (!register()) {
    document.addEventListener('gestimenage:modules-ready', register, { once: true });
  }
})();
