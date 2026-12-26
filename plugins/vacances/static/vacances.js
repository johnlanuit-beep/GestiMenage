/*
 * Option Voyages — vue intégrée au shell GestiMénage.
 * Dossier voyage : statut, financement ouvert, équilibre forcé, étapes,
 * infos pratiques et souvenirs, avec les patterns graphiques du cœur.
 */
(function () {
  'use strict';

  const PERIODS = [
    ['all', 'Tous'], ['upcoming', 'À venir'], ['current', 'En cours'],
    ['past', 'Passés'], ['undated', 'Sans date'], ['archives', 'Archives'],
  ];
  const STATUSES = [
    ['idee', 'Idée'], ['planifie', 'Planifié'], ['reserve', 'Réservé'],
    ['en_cours', 'En cours'], ['termine', 'Terminé'], ['annule', 'Annulé'],
  ];
  const FUNDING_TYPES = [
    ['compte_courant', 'Compte courant'],
    ['epargne', 'Épargne ou fonds propres'],
    ['compte_commun', 'Compte commun'],
    ['emprunt', 'Emprunt ou crédit'],
    ['gagne', 'Voyage gagné ou offert'],
    ['participation', 'Remboursement ou participation'],
    ['autre', 'Autre'],
  ];

  function register() {
    if (!window.GestiModules || typeof window.GestiModules.register !== 'function') return false;
    window.GestiModules.register('vacances', { mount });
    return true;
  }

  function mount(root, context) {
    const { api, money, escapeHtml, fmtDate, showToast, navigate, readOnly } = context;
    const view = root.querySelector('[data-vacances-root]');
    const dialog = root.querySelector('[data-vacances-dialog]');
    const form = root.querySelector('[data-vacances-form]');
    const formError = root.querySelector('[data-vacances-form-error]');
    const dialogTitle = root.querySelector('[data-vacances-dialog-title]');
    const submitButton = root.querySelector('[data-vacances-submit]');
    let trips = [];
    let archivedTrips = [];
    let summary = {};
    let archivedSummary = {};
    let detail = null;
    let activePeriod = 'all';
    let editingTripId = null;
    let disposed = false;

    const disabled = readOnly ? 'disabled title="Mode démo — lecture seule"' : '';
    const datesLabel = item => {
      const dates = [item.start_date, item.end_date].filter(Boolean)
        .map(value => fmtDate(value)).join(' → ');
      return dates || 'Dates à définir';
    };
    const statusOptions = selected => STATUSES.map(([key, label]) =>
      `<option value="${key}" ${key === selected ? 'selected' : ''}>${label}</option>`).join('');
    const fundingOptions = selected => FUNDING_TYPES.map(([key, label]) =>
      `<option value="${key}" ${key === selected ? 'selected' : ''}>${label}</option>`).join('');
    const badgeClass = trip => (
      trip.status === 'termine' || trip.period === 'past' ? 'module-badge is-past'
        : trip.status === 'en_cours' || trip.period === 'current' ? 'module-badge is-current'
          : 'module-badge'
    );
    const progressBar = trip => `
      <div class="module-progress" role="img" aria-label="Budget consommé : ${escapeHtml(String(trip.progress))} %">
        <i class="${trip.spent > trip.budget && trip.budget > 0 ? 'over' : ''}"
           style="width:${Math.max(0, Math.min(100, Number(trip.progress) || 0))}%"></i>
      </div>`;
    const amounts = trip => `
      <div class="module-amounts">
        <div><span>BUDGET</span><strong>${money(trip.budget)}</strong></div>
        <div><span>${trip.force_balance ? 'DÉPENSÉ INDICATIF' : 'DÉPENSÉ'}</span><strong>${money(trip.spent)}</strong></div>
        <div><span>RESTE</span><strong>${money(trip.remaining)}</strong></div>
      </div>`;

    function heading(extraButton) {
      return `<div class="page-heading"><div>
        <p class="eyebrow">PROJETS &amp; LOISIRS · OPTION VOYAGES</p>
        <h1>Voyages passés et à venir</h1>
        <p class="page-subtitle">Dossier complet de chaque voyage : statut, budget, dépenses réelles, sources de financement même hors base, étapes, infos pratiques et souvenirs.</p>
      </div>${extraButton || ''}</div>`;
    }

    function summaryHtml() {
      const order = ['upcoming', 'current', 'past', 'all'];
      const labels = { upcoming: 'À VENIR', current: 'EN COURS', past: 'PASSÉS', all: 'TOUS' };
      return `<div class="loan-summary module-summary" aria-label="Totaux par période">${order.map(key => {
        const item = summary[key] || { count: 0, budget: 0, spent: 0, remaining: 0 };
        return `<article class="loan-stat"><span>${labels[key]} · ${item.count}</span>
          <strong>${money(item.spent)}</strong>
          <small>dépensés sur ${money(item.budget)} · reste ${money(item.remaining)}</small></article>`;
      }).join('')}</div>`;
    }

    function filtersHtml() {
      return `<div class="rental-toolbar module-toolbar">
        <div class="tx-mode" role="group" aria-label="Filtrer les voyages par période">
          ${PERIODS.map(([key, label]) => `<button type="button" class="tx-mode-btn ${key === activePeriod ? 'active' : ''}"
            data-vacances-period="${key}" aria-pressed="${key === activePeriod}">${label}</button>`).join('')}
        </div><span class="rental-toolbar-note">${activePeriod === 'archives'
          ? `${archivedTrips.length} voyage(s) archivé(s), hors totaux courants.`
          : 'Statut éditable sur chaque carte. Archivez pour nettoyer la liste sans rien perdre.'}</span></div>`;
    }

    function tripCard(trip) {
      const tags = [
        trip.archived ? '<span class="rental-tag">Archivé</span>' : '',
        trip.force_balance ? '<span class="rental-tag">Équilibré, indicatif</span>' : '',
        trip.funding_count ? `<span class="rental-tag">Financement ${money(trip.funding_total)}</span>` : '',
        trip.history_trip && trip.history_trip.project_label
          ? `<span class="rental-tag">Projet : ${escapeHtml(trip.history_trip.project_label)}</span>` : '',
      ].join('');
      const inner = `
        <div class="rental-card-head">
          <div class="rental-card-title"><span class="rental-card-icon" aria-hidden="true">✈️</span>
            <span><strong>${escapeHtml(trip.title)}</strong>
            <small>${escapeHtml(trip.destination || 'Destination à définir')} · ${escapeHtml(datesLabel(trip))}${trip.participants ? ` · ${escapeHtml(trip.participants)}` : ''}</small></span>
          </div><span class="${badgeClass(trip)}">${escapeHtml(trip.status_label || trip.period_label)}</span>
        </div>
        ${amounts(trip)}${progressBar(trip)}
        <div class="module-card-foot">
          <span>${trip.virtual ? 'Données historiques reprises' : `${trip.expenses_count} dépense(s) rattachée(s)`}</span>
          ${trip.virtual ? '' : `<label class="module-status-field"><span>Statut</span>
            <select data-vacances-status="${trip.id}" ${disabled} aria-label="Statut de ${escapeHtml(trip.title)}">${statusOptions(trip.status)}</select></label>
            <button type="button" class="button button-quiet module-small-button" data-vacances-archive="${trip.id}" data-vacances-archive-title="${escapeHtml(trip.title)}" data-vacances-archived="${trip.archived ? '1' : '0'}" ${disabled}>${trip.archived ? 'Désarchiver' : 'Archiver'}</button>
            <span class="module-card-open">Ouvrir la fiche →</span>`}
        </div>
        ${tags ? `<div class="rental-card-tags">${tags}</div>` : ''}`;
      return trip.virtual
        ? `<article class="rental-card module-trip-card">${inner}</article>`
        : `<article class="rental-card module-trip-card is-clickable" data-vacances-open="${trip.id}" tabindex="0" role="button" aria-label="Ouvrir le voyage ${escapeHtml(trip.title)}">${inner}</article>`;
    }

    function renderList() {
      const visible = activePeriod === 'archives' ? archivedTrips
        : activePeriod === 'all' ? trips : trips.filter(t => t.period === activePeriod);
      view.innerHTML = `
        ${heading(`<button type="button" class="button button-primary" data-vacances-new ${disabled}><span class="plus">+</span>Ajouter un voyage</button>`)}
        ${summaryHtml()}${filtersHtml()}
        ${visible.length ? `<div class="module-trip-grid">${visible.map(tripCard).join('')}</div>`
          : `<section class="panel property-empty"><div class="empty-state">
              <div class="empty-illustration">✈️</div><strong>${activePeriod === 'archives' ? 'Aucun voyage archivé' : 'Aucun voyage dans cette période'}</strong>
              <span>${activePeriod === 'archives' ? 'Les voyages archivés apparaîtront ici, avec tout leur dossier.' : 'Ajoutez un voyage à venir ou passé, même ancien et sans dépenses retrouvables.'}</span>
              <button type="button" class="button button-primary" data-vacances-new ${disabled}>Ajouter un voyage</button>
            </div></section>`}
        <footer class="page-footer">GestiMénage <span>·</span> Option Voyages intégrée à l’application.</footer>`;
    }

    async function loadList(openCreate, initialPeriod) {
      const data = await api('/api/modules/vacances/trips');
      if (disposed) return;
      trips = data.trips || [];
      archivedTrips = data.archived_trips || [];
      summary = data.summary || {};
      archivedSummary = data.archived_summary || {};
      if (initialPeriod) activePeriod = initialPeriod;
      renderList();
      if (openCreate) openDialog();
    }

    function infoRows(trip) {
      const rows = [
        ['Agence de voyage', trip.agency], ['Compagnie', trip.company],
        ['Aéroport de départ', trip.departure_airport],
        ['Aéroport d’arrivée', trip.arrival_airport],
        ['N° de réservation', trip.booking_reference],
        ['Participants', trip.participants],
      ].filter(([, value]) => value);
      return rows.length
        ? `<div class="module-info-grid">${rows.map(([label, value]) =>
            `<div><span>${label}</span><strong>${escapeHtml(value)}</strong></div>`).join('')}</div>`
        : '<p class="page-subtitle">Aucune info pratique renseignée. Modifiez le voyage pour ajouter agence, compagnie, aéroports ou réservation.</p>';
    }

    function financementSection(data) {
      const trip = data.trip;
      const rows = data.financements.map(item => `<tr>
        <td><strong>${escapeHtml(item.label || item.source_label)}</strong><br><small>${escapeHtml(item.source_label)}${item.account_label ? ` · ${escapeHtml(item.account_label)}` : ''}${item.transaction_id ? ' · opération rattachée' : ''}</small></td>
        <td class="align-right amount income">${money(item.amount)}</td>
        <td class="align-right module-row-actions">
          <button type="button" class="button button-quiet module-small-button" data-vacances-edit-financement="${item.id}" ${disabled}>Modifier</button>
          <button type="button" class="button button-quiet module-small-button" data-vacances-delete-financement="${item.id}" ${disabled}>Supprimer</button>
        </td></tr>`).join('');
      return `<section class="panel">
        <div class="panel-heading"><div><div class="section-kicker">FINANCEMENT</div><h2>Sources de financement</h2></div>
        <span class="panel-badge">${money(trip.funding_total)} APPORTÉS</span></div>
        <p class="page-subtitle module-panel-subtitle">Ouvert à toutes les sources, retrouvées ou non dans la base : voyage gagné, emprunt, épargne, compte commun non renseigné… Le rattachement à une opération ou un compte reste facultatif.</p>
        ${rows ? `<div class="table-wrap"><table><thead><tr><th>SOURCE</th><th class="align-right">MONTANT APPORTÉ</th><th></th></tr></thead><tbody>${rows}</tbody></table></div>`
          : '<div class="empty-state module-empty-inline"><strong>Aucune source renseignée</strong><span>Ajoutez une ou plusieurs sources ci-dessous.</span></div>'}
        <form data-vacances-financement-form class="module-inline-form">
          <input type="hidden" name="id">
          <div class="form-grid">
            <label class="field"><span>Type de source</span><select name="source_type">${fundingOptions('autre')}</select></label>
            <label class="field"><span>Libellé</span><input name="label" maxlength="200" placeholder="Ex. Compte mariage, concours gagné…"></label>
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
          <p class="form-error" data-vacances-child-error role="alert"></p>
          <div class="panel-actions"><button type="submit" class="button button-primary" ${disabled} data-vacances-financement-submit>Ajouter la source</button></div>
        </form></section>`;
    }

    function etapesSection(data) {
      const rows = data.etapes.map(item => `<tr>
        <td><strong>${escapeHtml(item.name)}</strong><br><small>${escapeHtml([item.place, datesLabel(item)].filter(Boolean).join(' · '))}</small>${item.notes ? `<br><small>${escapeHtml(item.notes)}</small>` : ''}</td>
        <td class="align-right">${money(item.budget)}</td>
        <td class="align-right amount expense">${money(item.spent)}</td>
        <td class="align-right">${money(item.remaining)}</td>
        <td class="align-right module-row-actions">
          <button type="button" class="button button-quiet module-small-button" data-vacances-edit-etape="${item.id}" ${disabled}>Modifier</button>
          <button type="button" class="button button-quiet module-small-button" data-vacances-delete-etape="${item.id}" ${disabled}>Supprimer</button>
        </td></tr>`).join('');
      return `<section class="panel">
        <div class="panel-heading"><div><div class="section-kicker">ITINÉRAIRE</div><h2>Étapes et escales</h2></div>
        <span class="panel-badge">${data.etapes.length} ÉTAPE${data.etapes.length > 1 ? 'S' : ''}</span></div>
        <p class="page-subtitle module-panel-subtitle">Facultatif : un budget par étape, et des dépenses rattachées à l’étape ou au voyage entier. Le total du voyage reste la référence.</p>
        ${rows ? `<div class="table-wrap"><table><thead><tr><th>ÉTAPE</th><th class="align-right">BUDGET</th><th class="align-right">DÉPENSÉ</th><th class="align-right">RESTE</th><th></th></tr></thead><tbody>${rows}</tbody></table></div>`
          : '<div class="empty-state module-empty-inline"><strong>Aucune étape</strong><span>Ajoutez une escale si le voyage se découpe en étapes.</span></div>'}
        <form data-vacances-etape-form class="module-inline-form">
          <input type="hidden" name="id">
          <div class="form-grid">
            <label class="field"><span>Nom de l’étape</span><input name="name" required maxlength="160" placeholder="Ex. Safari, escale à…"></label>
            <label class="field"><span>Lieu</span><input name="place" maxlength="160"></label>
            <label class="field"><span>Début</span><input name="start_date" type="date"></label>
            <label class="field"><span>Fin</span><input name="end_date" type="date"></label>
            <label class="field"><span>Budget de l’étape (€)</span><input name="budget" type="number" step="0.01" min="0" value="0"></label>
            <label class="field"><span>Notes</span><input name="notes" maxlength="1000"></label>
          </div>
          <p class="form-error" data-vacances-child-error role="alert"></p>
          <div class="panel-actions"><button type="submit" class="button button-primary" ${disabled} data-vacances-etape-submit>Ajouter l’étape</button></div>
        </form></section>`;
    }

    function souvenirsSection(data) {
      const rows = data.souvenirs.map(item => {
        const isUrl = /^https?:\/\//i.test(item.reference || '');
        const ref = item.reference
          ? (isUrl ? `<a href="${escapeHtml(item.reference)}" target="_blank" rel="noopener noreferrer">${escapeHtml(item.reference)}</a>`
                   : escapeHtml(item.reference))
          : '';
        return `<tr><td><strong>${escapeHtml(item.label)}</strong>${ref ? `<br><small>${ref}</small>` : ''}</td>
          <td class="align-right module-row-actions">
            <button type="button" class="button button-quiet module-small-button" data-vacances-edit-souvenir="${item.id}" ${disabled}>Modifier</button>
            <button type="button" class="button button-quiet module-small-button" data-vacances-delete-souvenir="${item.id}" ${disabled}>Supprimer</button>
          </td></tr>`;
      }).join('');
      return `<section class="panel">
        <div class="panel-heading"><div><div class="section-kicker">SOUVENIRS</div><h2>Photos et souvenirs</h2></div>
        <span class="panel-badge">${data.souvenirs.length} RÉFÉRENCE${data.souvenirs.length > 1 ? 'S' : ''}</span></div>
        <p class="page-subtitle module-panel-subtitle">Liens d’albums ou références de dossiers photos, sans héberger les images dans la base.</p>
        ${rows ? `<div class="table-wrap"><table><tbody>${rows}</tbody></table></div>`
          : '<div class="empty-state module-empty-inline"><strong>Aucun souvenir référencé</strong><span>Ajoutez le lien de l’album photo du voyage.</span></div>'}
        <form data-vacances-souvenir-form class="module-inline-form">
          <input type="hidden" name="id">
          <div class="form-grid">
            <label class="field"><span>Libellé</span><input name="label" maxlength="200" placeholder="Ex. Album photos"></label>
            <label class="field"><span>Lien ou référence</span><input name="reference" maxlength="1000" placeholder="https://… ou dossier NAS / Photos"></label>
          </div>
          <p class="form-error" data-vacances-child-error role="alert"></p>
          <div class="panel-actions"><button type="submit" class="button button-primary" ${disabled} data-vacances-souvenir-submit>Ajouter le souvenir</button></div>
        </form></section>`;
    }

    function renderDetail(data) {
      detail = data;
      const trip = data.trip;
      const history = trip.history_trip;
      const etapeOptions = selected => `<option value="">Voyage entier</option>` +
        data.etapes.map(e => `<option value="${e.id}" ${String(e.id) === String(selected || '') ? 'selected' : ''}>${escapeHtml(e.name)}</option>`).join('');
      view.innerHTML = `
        <div class="page-heading"><div>
          <p class="eyebrow">PROJETS &amp; LOISIRS · OPTION VOYAGES</p>
          <h1>${escapeHtml(trip.title)}</h1>
          <p class="page-subtitle">${escapeHtml([trip.destination, datesLabel(trip), trip.participants].filter(Boolean).join(' · '))}</p>
          ${history && history.project_label ? `<p class="module-history-line">Projet lié : ${escapeHtml(history.project_label)}</p>` : ''}
        </div>
        <div class="module-heading-actions">
          <label class="module-status-field"><span>Statut</span>
            <select data-vacances-status="${trip.id}" ${disabled}>${statusOptions(trip.status)}</select></label>
          <button type="button" class="button button-quiet" data-vacances-edit ${disabled}>Modifier</button>
          <button type="button" class="button button-quiet" data-vacances-archive="${trip.id}" data-vacances-archive-title="${escapeHtml(trip.title)}" data-vacances-archived="${trip.archived ? '1' : '0'}" ${disabled}>${trip.archived ? 'Désarchiver' : 'Archiver'}</button>
          <button type="button" class="button button-danger-soft" data-vacances-delete ${disabled}>Supprimer</button>
          <button type="button" class="button button-quiet" data-vacances-back>← ${trip.archived ? 'Archives' : 'Tous les voyages'}</button>
        </div></div>

        ${trip.archived ? `<section class="panel module-archived-banner"><strong>Voyage archivé</strong><span>Il est hors de la liste principale et des totaux courants, mais tout son dossier reste consultable. Le statut « ${escapeHtml(trip.status_label)} » est conservé tel quel ; désarchivez pour le retrouver dans la liste.</span></section>` : ''}
        <div class="loan-summary module-summary module-summary-detail" aria-label="Budget du voyage">
          <article class="loan-stat"><span>BUDGET ESTIMÉ</span><strong>${money(trip.budget)}</strong><small>${escapeHtml(trip.status_label)} · ${escapeHtml(trip.period_label)}</small></article>
          <article class="loan-stat"><span>${trip.force_balance ? 'DÉPENSÉ INDICATIF' : 'DÉPENSES RÉELLES'}</span><strong>${money(trip.spent)}</strong>
            <small>${trip.force_balance ? 'Équilibré, indicatif' : trip.spent_source === 'historique' ? 'dépensé historique repris' : `${trip.expenses_count} opération(s) rattachée(s)`}</small></article>
          <article class="loan-stat"><span>FINANCEMENT APPORTÉ</span><strong>${money(trip.funding_total)}</strong><small>${trip.funding_count} source(s)</small></article>
          <article class="loan-stat"><span>ÉCART FINANCEMENT − DÉPENSES</span><strong>${money(trip.funding_gap)}</strong><small>reste budget ${money(trip.remaining)}</small></article>
        </div>
        <section class="panel module-progress-panel">${progressBar(trip)}
          <label class="module-force-field">
            <input type="checkbox" data-vacances-force ${trip.force_balance ? 'checked' : ''} ${disabled}>
            <span><strong>Forcer l’équilibre</strong> — dépensé indicatif égal au budget estimé, pour un voyage trop ancien ou non traçable. Les dépenses rattachées restent visibles.</span>
            ${trip.force_balance ? '<span class="module-badge is-current">Équilibré, indicatif</span>' : ''}
          </label>
        </section>

        <section class="panel">
          <div class="panel-heading"><div><div class="section-kicker">DOSSIER</div><h2>Infos pratiques</h2></div></div>
          ${infoRows(trip)}
          ${trip.comments ? `<p class="module-comments">${escapeHtml(trip.comments)}</p>` : ''}
        </section>

        ${financementSection(data)}
        ${etapesSection(data)}

        <section class="panel">
          <div class="panel-heading"><div><div class="section-kicker">DÉPENSES RÉELLES</div><h2>Dépenses rattachées</h2></div>
          <span class="panel-badge">${data.expenses.length} OPÉRATION${data.expenses.length > 1 ? 'S' : ''}</span></div>
          ${data.expenses.length ? `<div class="table-wrap"><table>
            <thead><tr><th>DATE</th><th>OPÉRATION</th><th>ÉTAPE</th><th class="align-right">MONTANT</th><th></th></tr></thead>
            <tbody>${data.expenses.map(item => `<tr>
              <td>${escapeHtml(fmtDate(item.date))}</td>
              <td>${escapeHtml(item.label)}${item.origin ? `<br><small>${escapeHtml(item.origin)}</small>` : ''}</td>
              <td><select data-vacances-expense-etape="${item.link_id}" ${disabled} aria-label="Étape de la dépense">${etapeOptions(item.etape_id)}</select></td>
              <td class="align-right amount expense">${money(item.amount)}</td>
              <td class="align-right"><button type="button" class="button button-quiet module-small-button" data-vacances-unlink="${item.link_id}" ${disabled}>Détacher</button></td>
            </tr>`).join('')}</tbody></table></div>`
          : `<div class="empty-state module-empty-inline"><strong>Aucune dépense rattachée</strong>
               <span>Rattachez une opération existante, ou forcez l’équilibre si le voyage est trop ancien.</span></div>`}
          <form data-vacances-link-form class="module-inline-form">
            <div class="form-grid">
              <label class="field field-wide"><span>Opération existante</span><select name="transaction_id" required>
                ${data.candidates.length
                  ? data.candidates.map(item => `<option value="${item.id}">${escapeHtml(fmtDate(item.date))} · ${escapeHtml(item.label)} · ${money(item.amount)}</option>`).join('')
                  : '<option value="">Aucune opération disponible</option>'}
              </select></label>
              <label class="field"><span>Étape (facultative)</span><select name="etape_id">${etapeOptions('')}</select></label>
            </div>
            <p class="form-error" data-vacances-child-error role="alert"></p>
            <div class="panel-actions"><button type="submit" class="button button-primary" ${data.candidates.length && !readOnly ? '' : 'disabled'}>Rattacher</button></div>
          </form>
        </section>

        ${souvenirsSection(data)}
        <footer class="page-footer">GestiMénage <span>·</span> Option Voyages intégrée à l’application.</footer>`;
    }

    async function loadDetail(tripId) {
      const data = await api(`/api/modules/vacances/trips/${tripId}`);
      if (disposed) return;
      renderDetail(data);
    }
    const currentTripId = () => {
      const match = String(context.subroute || '').match(/^trip\/(\d+)$/);
      return match ? match[1] : null;
    };

    function fillDialog(trip) {
      editingTripId = trip ? trip.id : null;
      form.reset();
      if (dialogTitle) dialogTitle.textContent = trip ? 'Modifier le voyage' : 'Nouveau voyage';
      if (submitButton) submitButton.textContent = trip ? 'Enregistrer' : 'Créer le voyage';
      if (trip) {
        for (const [name, value] of Object.entries(trip)) {
          const field = form.elements[name];
          if (!field) continue;
          if (field.type === 'checkbox') field.checked = Boolean(value);
          else field.value = value ?? '';
        }
      } else if (form.elements.status) {
        form.elements.status.value = 'planifie';
      }
    }
    function openDialog(trip) {
      if (!dialog) return;
      fillDialog(trip || null);
      if (formError) formError.textContent = '';
      if (typeof dialog.showModal === 'function' && !dialog.open) dialog.showModal();
      const title = form.querySelector('[name="title"]');
      if (title) title.focus();
    }
    function closeDialog() { if (dialog && dialog.open) dialog.close(); }

    async function onTripSubmit(event) {
      event.preventDefault();
      if (formError) formError.textContent = '';
      try {
        const payload = Object.fromEntries(new FormData(form));
        payload.force_balance = form.elements.force_balance.checked ? 1 : 0;
        if (editingTripId) {
          await api(`/api/modules/vacances/trips/${editingTripId}`, {
            method: 'PUT', headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(payload),
          });
          closeDialog();
          showToast('Voyage modifié.');
          await loadDetail(editingTripId);
        } else {
          await api('/api/modules/vacances/trips', {
            method: 'POST', headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(payload),
          });
          closeDialog();
          showToast('Voyage créé.');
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
      const tripId = currentTripId();
      const errorBox = childForm.querySelector('[data-vacances-child-error]');
      if (errorBox) errorBox.textContent = '';
      const payload = Object.fromEntries(new FormData(childForm));
      const childId = payload.id;
      delete payload.id;
      try {
        await api(`/api/modules/vacances/trips/${tripId}/${path}${childId ? `/${childId}` : ''}`, {
          method: childId ? 'PUT' : 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(payload),
        });
        showToast(label);
        await loadDetail(tripId);
      } catch (error) {
        if (errorBox) errorBox.textContent = error.message;
      }
      return true;
    }

    async function onSubmit(event) {
      if (await childSubmit(event, '[data-vacances-financement-form]', 'financements', 'Financement enregistré.')) return;
      if (await childSubmit(event, '[data-vacances-etape-form]', 'etapes', 'Étape enregistrée.')) return;
      if (await childSubmit(event, '[data-vacances-souvenir-form]', 'souvenirs', 'Souvenir enregistré.')) return;
      if (await childSubmit(event, '[data-vacances-link-form]', 'expenses', 'Dépense rattachée au voyage.')) return;
    }

    async function deleteChild(path, childId, label) {
      const tripId = currentTripId();
      try {
        await api(`/api/modules/vacances/trips/${tripId}/${path}/${childId}`, { method: 'DELETE' });
        showToast(label);
        await loadDetail(tripId);
      } catch (error) { showToast(error.message, true); }
    }

    async function onClick(event) {
      const periodButton = event.target.closest('[data-vacances-period]');
      if (periodButton) { activePeriod = periodButton.dataset.vacancesPeriod; renderList(); return; }
      if (event.target.closest('[data-vacances-new]')) { navigate('new'); return; }
      if (event.target.closest('[data-vacances-close]')) {
        closeDialog();
        if (context.subroute === 'new') navigate('');
        return;
      }
      if (event.target.closest('[data-vacances-back]')) {
        navigate(detail && detail.trip && detail.trip.archived ? 'archives' : '');
        return;
      }
      const archiveButton = event.target.closest('[data-vacances-archive]');
      if (archiveButton) {
        const wasArchived = archiveButton.dataset.vacancesArchived === '1';
        const title = archiveButton.dataset.vacancesArchiveTitle || 'ce voyage';
        if (!wasArchived && !window.confirm(`Archiver le voyage « ${title} » ? Il sortira de la liste principale et des totaux courants, sans perte : financement, étapes, souvenirs et dépenses rattachées resteront consultables dans Archives.`)) return;
        try {
          await api(`/api/modules/vacances/trips/${archiveButton.dataset.vacancesArchive}`, {
            method: 'PATCH', headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ archived: wasArchived ? 0 : 1 }),
          });
          showToast(wasArchived ? 'Voyage désarchivé, de retour dans la liste.' : 'Voyage archivé, consultable dans Archives.');
          if (currentTripId()) {
            if (wasArchived) await loadDetail(currentTripId());
            else navigate('archives');
          } else {
            await loadList(false, wasArchived ? 'archives' : activePeriod);
          }
        } catch (error) { showToast(error.message, true); }
        return;
      }
      if (event.target.closest('[data-vacances-edit]') && detail) { openDialog(detail.trip); return; }
      if (event.target.closest('[data-vacances-delete]') && detail) {
        if (!window.confirm(`Supprimer le voyage « ${detail.trip.title} » et tout son dossier (financement, étapes, souvenirs, rattachements) ? Les opérations du foyer ne sont pas supprimées.`)) return;
        try {
          await api(`/api/modules/vacances/trips/${detail.trip.id}`, { method: 'DELETE' });
          showToast('Voyage supprimé.');
          navigate('');
        } catch (error) { showToast(error.message, true); }
        return;
      }
      const editFin = event.target.closest('[data-vacances-edit-financement]');
      if (editFin && detail) {
        fillChildForm('[data-vacances-financement-form]',
          detail.financements.find(i => String(i.id) === editFin.dataset.vacancesEditFinancement),
          '[data-vacances-financement-submit]', 'Enregistrer la source');
        return;
      }
      const delFin = event.target.closest('[data-vacances-delete-financement]');
      if (delFin) { await deleteChild('financements', delFin.dataset.vacancesDeleteFinancement, 'Source supprimée.'); return; }
      const editEtape = event.target.closest('[data-vacances-edit-etape]');
      if (editEtape && detail) {
        fillChildForm('[data-vacances-etape-form]',
          detail.etapes.find(i => String(i.id) === editEtape.dataset.vacancesEditEtape),
          '[data-vacances-etape-submit]', 'Enregistrer l’étape');
        return;
      }
      const delEtape = event.target.closest('[data-vacances-delete-etape]');
      if (delEtape) { await deleteChild('etapes', delEtape.dataset.vacancesDeleteEtape, 'Étape supprimée, dépenses conservées au voyage.'); return; }
      const editSouv = event.target.closest('[data-vacances-edit-souvenir]');
      if (editSouv && detail) {
        fillChildForm('[data-vacances-souvenir-form]',
          detail.souvenirs.find(i => String(i.id) === editSouv.dataset.vacancesEditSouvenir),
          '[data-vacances-souvenir-submit]', 'Enregistrer le souvenir');
        return;
      }
      const delSouv = event.target.closest('[data-vacances-delete-souvenir]');
      if (delSouv) { await deleteChild('souvenirs', delSouv.dataset.vacancesDeleteSouvenir, 'Souvenir supprimé.'); return; }
      const unlink = event.target.closest('[data-vacances-unlink]');
      if (unlink) { await deleteChild('expenses', unlink.dataset.vacancesUnlink, 'Dépense détachée du voyage.'); return; }
      if (event.target.closest('select, button, a, input, label')) return;
      const card = event.target.closest('[data-vacances-open]');
      if (card) navigate(`trip/${card.dataset.vacancesOpen}`);
    }

    async function onChange(event) {
      const status = event.target.closest('[data-vacances-status]');
      if (status) {
        try {
          await api(`/api/modules/vacances/trips/${status.dataset.vacancesStatus}`, {
            method: 'PATCH', headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ status: status.value }),
          });
          showToast('Statut mis à jour.');
          if (currentTripId()) await loadDetail(currentTripId());
          else await loadList(false);
        } catch (error) { showToast(error.message, true); }
        return;
      }
      const force = event.target.closest('[data-vacances-force]');
      if (force && detail) {
        try {
          await api(`/api/modules/vacances/trips/${detail.trip.id}`, {
            method: 'PATCH', headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ force_balance: force.checked ? 1 : 0 }),
          });
          showToast(force.checked ? 'Équilibre forcé activé, dépensé indicatif.' : 'Équilibre forcé désactivé.');
          await loadDetail(detail.trip.id);
        } catch (error) { showToast(error.message, true); }
        return;
      }
      const etapeSelect = event.target.closest('[data-vacances-expense-etape]');
      if (etapeSelect && detail) {
        try {
          await api(`/api/modules/vacances/trips/${detail.trip.id}/expenses/${etapeSelect.dataset.vacancesExpenseEtape}`, {
            method: 'PUT', headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ etape_id: etapeSelect.value }),
          });
          showToast('Dépense affectée.');
          await loadDetail(detail.trip.id);
        } catch (error) { showToast(error.message, true); }
      }
    }

    function onKeydown(event) {
      if (event.target.closest('select, button, a, input, textarea')) return;
      const card = event.target.closest && event.target.closest('[data-vacances-open]');
      if (card && (event.key === 'Enter' || event.key === ' ')) {
        event.preventDefault();
        navigate(`trip/${card.dataset.vacancesOpen}`);
      }
    }

    root.addEventListener('click', onClick);
    root.addEventListener('change', onChange);
    root.addEventListener('keydown', onKeydown);
    root.addEventListener('submit', onSubmit);
    if (form) form.addEventListener('submit', onTripSubmit);
    if (dialog) dialog.addEventListener('click', event => {
      if (event.target === dialog) {
        closeDialog();
        if (context.subroute === 'new') navigate('');
      }
    });

    const subroute = String(context.subroute || '');
    const tripMatch = subroute.match(/^trip\/(\d+)$/);
    const ready = tripMatch ? loadDetail(tripMatch[1]) : loadList(subroute === 'new', subroute === 'archives' ? 'archives' : null);
    ready.catch(error => {
      if (disposed) return;
      view.innerHTML = `${heading('')}
        <section class="panel property-empty"><div class="empty-state">
          <div class="empty-illustration">✈️</div><strong>Voyages indisponible</strong>
          <span>${escapeHtml(error.message)}</span>
          <button type="button" class="button button-quiet" data-vacances-back>← Retour</button>
        </div></section>`;
    });

    return function unmount() {
      disposed = true;
      closeDialog();
      root.removeEventListener('click', onClick);
      root.removeEventListener('change', onChange);
      root.removeEventListener('keydown', onKeydown);
      root.removeEventListener('submit', onSubmit);
      if (form) form.removeEventListener('submit', onTripSubmit);
    };
  }

  if (!register()) {
    document.addEventListener('gestimenage:modules-ready', register, { once: true });
  }
})();
