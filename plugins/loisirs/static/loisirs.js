/*
 * Option Loisirs & activités — vue intégrée au shell GestiMénage.
 * Dossier activité : statut, rythme, financement ouvert, équilibre
 * forcé, souvenirs et archivage, patterns graphiques du cœur.
 */
(function () {
  'use strict';

  const PERIODS = [
    ['all', 'Toutes'], ['current', 'En cours'], ['upcoming', 'À venir'],
    ['past', 'Passées'], ['archives', 'Archives'],
  ];
  const STATUSES = [
    ['idee', 'Idée'], ['inscrit', 'Inscrit'], ['en_cours', 'En cours'],
    ['en_pause', 'En pause'], ['termine', 'Terminé'], ['annule', 'Annulé'],
  ];
  const TYPES = [
    ['sport', 'Sport'], ['culture', 'Culture'], ['musique', 'Musique'],
    ['cours', 'Cours'], ['club', 'Club'], ['sortie', 'Sortie'], ['autre', 'Autre'],
  ];
  const FUNDING_TYPES = [
    ['compte_courant', 'Compte courant'],
    ['epargne', 'Épargne ou fonds propres'],
    ['compte_commun', 'Compte commun'],
    ['participation', 'Participation'],
    ['remboursement', 'Remboursement mutuelle ou employeur'],
    ['offerte', 'Activité offerte'],
    ['autre', 'Autre'],
  ];
  const ICONS = { sport: '⚽', culture: '🎭', musique: '🎵', cours: '🎓', club: '🏅', sortie: '🎬', autre: '🎈' };

  function register() {
    if (!window.GestiModules || typeof window.GestiModules.register !== 'function') return false;
    window.GestiModules.register('loisirs', { mount });
    return true;
  }

  function mount(root, context) {
    const { api, money, escapeHtml, fmtDate, showToast, navigate, readOnly } = context;
    const view = root.querySelector('[data-loisirs-root]');
    const dialog = root.querySelector('[data-loisirs-dialog]');
    const form = root.querySelector('[data-loisirs-form]');
    const formError = root.querySelector('[data-loisirs-form-error]');
    const dialogTitle = root.querySelector('[data-loisirs-dialog-title]');
    const submitButton = root.querySelector('[data-loisirs-submit]');
    let items = [];
    let archivedItems = [];
    let summary = {};
    let members = [];
    let detail = null;
    let activePeriod = 'all';
    let memberFilter = '';
    let typeFilter = '';
    let editingId = null;
    let disposed = false;

    const disabled = readOnly ? 'disabled title="Mode démo — lecture seule"' : '';
    const statusOptions = selected => STATUSES.map(([key, label]) =>
      `<option value="${key}" ${key === selected ? 'selected' : ''}>${label}</option>`).join('');
    const fundingOptions = selected => FUNDING_TYPES.map(([key, label]) =>
      `<option value="${key}" ${key === selected ? 'selected' : ''}>${label}</option>`).join('');
    const badgeClass = item => (
      item.status === 'termine' || item.period === 'past' ? 'module-badge is-past'
        : item.status === 'en_cours' || item.period === 'current' ? 'module-badge is-current'
          : 'module-badge'
    );
    const rhythmLabel = item => [item.rhythm_label, item.weekday, item.schedule, item.season]
      .filter(Boolean).join(' · ');
    const datesLabel = item => {
      const dates = [item.start_date, item.end_date].filter(Boolean)
        .map(value => fmtDate(value)).join(' → ');
      return dates || '';
    };
    const progressBar = item => `
      <div class="module-progress" role="img" aria-label="Budget consommé : ${escapeHtml(String(item.progress))} %">
        <i class="${item.spent > item.budget && item.budget > 0 ? 'over' : ''}"
           style="width:${Math.max(0, Math.min(100, Number(item.progress) || 0))}%"></i>
      </div>`;
    const amounts = item => `
      <div class="module-amounts">
        <div><span>BUDGET ${escapeHtml((item.budget_period_label || '').toUpperCase())}</span><strong>${money(item.budget)}</strong></div>
        <div><span>${item.force_balance ? 'DÉPENSÉ INDICATIF' : 'DÉPENSÉ'}</span><strong>${money(item.spent)}</strong></div>
        <div><span>RESTE</span><strong>${money(item.remaining)}</strong></div>
      </div>`;

    function heading(extraButton) {
      return `<div class="page-heading"><div>
        <p class="eyebrow">PROJETS &amp; LOISIRS · OPTION LOISIRS &amp; ACTIVITÉS</p>
        <h1>Loisirs &amp; activités</h1>
        <p class="page-subtitle">Dossier complet de chaque activité : membre, statut, rythme, budget par saison ou par an, dépenses réelles, financement ouvert et souvenirs. Les activités déjà en base sont reprises ici.</p>
      </div>${extraButton || ''}</div>`;
    }

    function summaryHtml() {
      const order = ['current', 'upcoming', 'past', 'all'];
      const labels = { current: 'EN COURS', upcoming: 'À VENIR', past: 'PASSÉES', all: 'TOUTES' };
      return `<div class="loan-summary module-summary" aria-label="Totaux par période">${order.map(key => {
        const item = summary[key] || { count: 0, budget: 0, spent: 0, remaining: 0 };
        const extra = key === 'all' && summary.all && summary.all.monthly
          ? ` · coût récurrent ${money(summary.all.monthly)}/mois` : '';
        return `<article class="loan-stat"><span>${labels[key]} · ${item.count}</span>
          <strong>${money(item.spent)}</strong>
          <small>dépensés sur ${money(item.budget)} · reste ${money(item.remaining)}${extra}</small></article>`;
      }).join('')}</div>`;
    }

    function filtersHtml() {
      const memberOptions = `<option value="">Tous les membres</option>
        <option value="famille" ${memberFilter === 'famille' ? 'selected' : ''}>Famille entière</option>` +
        members.map(m => `<option value="${m.id}" ${String(m.id) === memberFilter ? 'selected' : ''}>${escapeHtml(m.name)}</option>`).join('');
      const typeOptions = `<option value="">Tous les types</option>` +
        TYPES.map(([key, label]) => `<option value="${key}" ${key === typeFilter ? 'selected' : ''}>${label}</option>`).join('');
      return `<div class="rental-toolbar module-toolbar">
        <div class="tx-mode" role="group" aria-label="Filtrer les activités par période">
          ${PERIODS.map(([key, label]) => `<button type="button" class="tx-mode-btn ${key === activePeriod ? 'active' : ''}"
            data-loisirs-period="${key}" aria-pressed="${key === activePeriod}">${label}</button>`).join('')}
        </div>
        <label class="scope-filter"><span>MEMBRE</span><select data-loisirs-member-filter aria-label="Filtrer par membre">${memberOptions}</select></label>
        <label class="scope-filter"><span>TYPE</span><select data-loisirs-type-filter aria-label="Filtrer par type">${typeOptions}</select></label>
        <span class="rental-toolbar-note">${activePeriod === 'archives'
          ? `${archivedItems.length} activité(s) archivée(s), hors totaux courants.`
          : 'Statut éditable sur chaque carte. Archivez pour nettoyer la liste sans rien perdre.'}</span></div>`;
    }

    function card(item) {
      const tags = [
        item.archived ? '<span class="rental-tag">Archivée</span>' : '',
        item.force_balance ? '<span class="rental-tag">Équilibré, indicatif</span>' : '',
        item.funding_count ? `<span class="rental-tag">Financement ${money(item.funding_total)}</span>` : '',
        item.monthly_equivalent ? `<span class="rental-tag">${money(item.monthly_equivalent)}/mois</span>` : '',
      ].join('');
      const subtitle = [item.type_label, item.member_label, rhythmLabel(item), item.place]
        .filter(Boolean).join(' · ');
      const inner = `
        <div class="rental-card-head">
          <div class="rental-card-title"><span class="rental-card-icon" aria-hidden="true">${ICONS[item.activity_type] || '🎈'}</span>
            <span><strong>${escapeHtml(item.title)}</strong>
            <small>${escapeHtml(subtitle)}${datesLabel(item) ? ` · ${escapeHtml(datesLabel(item))}` : ''}</small></span>
          </div><span class="${badgeClass(item)}">${escapeHtml(item.status_label || item.period_label)}</span>
        </div>
        ${amounts(item)}${progressBar(item)}
        <div class="module-card-foot">
          <span>${item.virtual ? 'Données historiques reprises'
            : item.spent_source === 'historique' ? 'Coût historique repris, aucune dépense rattachée'
            : `${item.expenses_count} dépense(s) rattachée(s)`}</span>
          ${item.virtual ? '' : `<label class="module-status-field"><span>Statut</span>
            <select data-loisirs-status="${item.id}" ${disabled} aria-label="Statut de ${escapeHtml(item.title)}">${statusOptions(item.status)}</select></label>
            <button type="button" class="button button-quiet module-small-button" data-loisirs-archive="${item.id}" data-loisirs-archive-title="${escapeHtml(item.title)}" data-loisirs-archived="${item.archived ? '1' : '0'}" ${disabled}>${item.archived ? 'Désarchiver' : 'Archiver'}</button>
            <span class="module-card-open">Ouvrir la fiche →</span>`}
        </div>
        ${tags ? `<div class="rental-card-tags">${tags}</div>` : ''}`;
      return item.virtual
        ? `<article class="rental-card module-trip-card">${inner}</article>`
        : `<article class="rental-card module-trip-card is-clickable" data-loisirs-open="${item.id}" tabindex="0" role="button" aria-label="Ouvrir l'activité ${escapeHtml(item.title)}">${inner}</article>`;
    }

    function visibleItems() {
      let visible = activePeriod === 'archives' ? archivedItems
        : activePeriod === 'all' ? items : items.filter(i => i.period === activePeriod);
      if (memberFilter === 'famille') visible = visible.filter(i => !i.member_id);
      else if (memberFilter) visible = visible.filter(i => String(i.member_id || '') === memberFilter);
      if (typeFilter) visible = visible.filter(i => i.activity_type === typeFilter);
      return visible;
    }

    function renderList() {
      const visible = visibleItems();
      view.innerHTML = `
        ${heading(`<button type="button" class="button button-primary" data-loisirs-new ${disabled}><span class="plus">+</span>Ajouter une activité</button>`)}
        ${summaryHtml()}${filtersHtml()}
        ${visible.length ? `<div class="module-trip-grid">${visible.map(card).join('')}</div>`
          : `<section class="panel property-empty"><div class="empty-state">
              <div class="empty-illustration">⚽</div><strong>${activePeriod === 'archives' ? 'Aucune activité archivée' : 'Aucune activité dans ce filtre'}</strong>
              <span>${activePeriod === 'archives' ? 'Les activités archivées apparaîtront ici, avec tout leur dossier.' : 'Ajoutez une activité en cours, à venir ou passée, même ancienne et sans dépenses retrouvables.'}</span>
              <button type="button" class="button button-primary" data-loisirs-new ${disabled}>Ajouter une activité</button>
            </div></section>`}
        <footer class="page-footer">GestiMénage <span>·</span> Option Loisirs &amp; activités intégrée à l’application.</footer>`;
    }

    async function loadList(openCreate, initialPeriod) {
      const data = await api('/api/modules/loisirs/activities');
      if (disposed) return;
      items = data.activities || [];
      archivedItems = data.archived_activities || [];
      summary = data.summary || {};
      members = data.members || [];
      if (initialPeriod) activePeriod = initialPeriod;
      renderList();
      if (openCreate) openDialog();
    }

    function infoRows(item) {
      const rows = [
        ['Type', item.type_label], ['Membre', item.member_label],
        ['Rythme', rhythmLabel(item)], ['Lieu', item.place],
        ['Club ou organisateur', item.provider],
        ['N° de membre / inscription', item.membership_number],
        ['Contact', item.contact],
        ['Période', datesLabel(item)],
        ['Coût connu', item.cost ? `${money(item.cost)}${item.frequency ? ` · ${item.frequency}` : ''}` : ''],
      ].filter(([, value]) => value);
      return rows.length
        ? `<div class="module-info-grid">${rows.map(([label, value]) =>
            `<div><span>${label}</span><strong>${escapeHtml(value)}</strong></div>`).join('')}</div>`
        : '<p class="page-subtitle">Aucune info pratique renseignée.</p>';
    }

    function financementSection(data) {
      const item = data.activity;
      const rows = data.financements.map(entry => `<tr>
        <td><strong>${escapeHtml(entry.label || entry.source_label)}</strong><br><small>${escapeHtml(entry.source_label)}${entry.account_label ? ` · ${escapeHtml(entry.account_label)}` : ''}${entry.transaction_id ? ' · opération rattachée' : ''}</small></td>
        <td class="align-right amount income">${money(entry.amount)}</td>
        <td class="align-right module-row-actions">
          <button type="button" class="button button-quiet module-small-button" data-loisirs-edit-financement="${entry.id}" ${disabled}>Modifier</button>
          <button type="button" class="button button-quiet module-small-button" data-loisirs-delete-financement="${entry.id}" ${disabled}>Supprimer</button>
        </td></tr>`).join('');
      return `<section class="panel">
        <div class="panel-heading"><div><div class="section-kicker">FINANCEMENT</div><h2>Sources de financement</h2></div>
        <span class="panel-badge">${money(item.funding_total)} APPORTÉS</span></div>
        <p class="page-subtitle module-panel-subtitle">Ouvert à toutes les sources, retrouvées ou non dans la base : participation, remboursement mutuelle ou employeur, activité offerte, compte commun… Le rattachement reste facultatif.</p>
        ${rows ? `<div class="table-wrap"><table><thead><tr><th>SOURCE</th><th class="align-right">MONTANT APPORTÉ</th><th></th></tr></thead><tbody>${rows}</tbody></table></div>`
          : '<div class="empty-state module-empty-inline"><strong>Aucune source renseignée</strong><span>Ajoutez une ou plusieurs sources ci-dessous.</span></div>'}
        <form data-loisirs-financement-form class="module-inline-form">
          <input type="hidden" name="id">
          <div class="form-grid">
            <label class="field"><span>Type de source</span><select name="source_type">${fundingOptions('autre')}</select></label>
            <label class="field"><span>Libellé</span><input name="label" maxlength="200" placeholder="Ex. Remboursement mutuelle, compte commun…"></label>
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
          <p class="form-error" data-loisirs-child-error role="alert"></p>
          <div class="panel-actions"><button type="submit" class="button button-primary" ${disabled} data-loisirs-financement-submit>Ajouter la source</button></div>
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
            <button type="button" class="button button-quiet module-small-button" data-loisirs-edit-souvenir="${entry.id}" ${disabled}>Modifier</button>
            <button type="button" class="button button-quiet module-small-button" data-loisirs-delete-souvenir="${entry.id}" ${disabled}>Supprimer</button>
          </td></tr>`;
      }).join('');
      return `<section class="panel">
        <div class="panel-heading"><div><div class="section-kicker">SOUVENIRS</div><h2>Photos et souvenirs</h2></div>
        <span class="panel-badge">${data.souvenirs.length} RÉFÉRENCE${data.souvenirs.length > 1 ? 'S' : ''}</span></div>
        <p class="page-subtitle module-panel-subtitle">Liens d’albums ou références de dossiers photos, sans héberger les images dans la base.</p>
        ${rows ? `<div class="table-wrap"><table><tbody>${rows}</tbody></table></div>`
          : '<div class="empty-state module-empty-inline"><strong>Aucun souvenir référencé</strong><span>Ajoutez le lien de l’album photo de l’activité.</span></div>'}
        <form data-loisirs-souvenir-form class="module-inline-form">
          <input type="hidden" name="id">
          <div class="form-grid">
            <label class="field"><span>Libellé</span><input name="label" maxlength="200" placeholder="Ex. Album photos"></label>
            <label class="field"><span>Lien ou référence</span><input name="reference" maxlength="1000" placeholder="https://… ou dossier NAS / Photos"></label>
          </div>
          <p class="form-error" data-loisirs-child-error role="alert"></p>
          <div class="panel-actions"><button type="submit" class="button button-primary" ${disabled} data-loisirs-souvenir-submit>Ajouter le souvenir</button></div>
        </form></section>`;
    }

    function historySection(data) {
      const entries = data.history_entries || [];
      if (!entries.length) return '';
      return `<section class="panel">
        <div class="panel-heading"><div><div class="section-kicker">HISTORIQUE REPRIS</div><h2>Historique de l’activité</h2></div>
        <span class="panel-badge">${entries.length} ÉVÈNEMENT${entries.length > 1 ? 'S' : ''}</span></div>
        <div class="table-wrap"><table><thead><tr><th>DATE</th><th>ÉVÈNEMENT</th><th class="align-right">MONTANT</th></tr></thead>
        <tbody>${entries.map(entry => `<tr><td>${escapeHtml(fmtDate(entry.date))}</td>
          <td>${escapeHtml(entry.event)}${entry.note ? `<br><small>${escapeHtml(entry.note)}</small>` : ''}</td>
          <td class="align-right">${entry.amount ? money(entry.amount) : '—'}</td></tr>`).join('')}</tbody></table></div>
      </section>`;
    }

    function renderDetail(data) {
      detail = data;
      members = data.members || members;
      const item = data.activity;
      view.innerHTML = `
        <div class="page-heading"><div>
          <p class="eyebrow">PROJETS &amp; LOISIRS · OPTION LOISIRS &amp; ACTIVITÉS</p>
          <h1>${escapeHtml(item.title)}</h1>
          <p class="page-subtitle">${escapeHtml([item.type_label, item.member_label, rhythmLabel(item), item.place].filter(Boolean).join(' · '))}</p>
        </div>
        <div class="module-heading-actions">
          <label class="module-status-field"><span>Statut</span>
            <select data-loisirs-status="${item.id}" ${disabled}>${statusOptions(item.status)}</select></label>
          <button type="button" class="button button-quiet" data-loisirs-edit ${disabled}>Modifier</button>
          <button type="button" class="button button-quiet" data-loisirs-archive="${item.id}" data-loisirs-archive-title="${escapeHtml(item.title)}" data-loisirs-archived="${item.archived ? '1' : '0'}" ${disabled}>${item.archived ? 'Désarchiver' : 'Archiver'}</button>
          <button type="button" class="button button-danger-soft" data-loisirs-delete ${disabled}>Supprimer</button>
          <button type="button" class="button button-quiet" data-loisirs-back>← ${item.archived ? 'Archives' : 'Toutes les activités'}</button>
        </div></div>

        ${item.archived ? `<section class="panel module-archived-banner"><strong>Activité archivée</strong><span>Hors de la liste principale et des totaux courants, dossier complet consultable. Le statut « ${escapeHtml(item.status_label)} » est conservé ; désarchivez pour la retrouver dans la liste.</span></section>` : ''}
        <div class="loan-summary module-summary module-summary-detail" aria-label="Budget de l'activité">
          <article class="loan-stat"><span>BUDGET ESTIMÉ</span><strong>${money(item.budget)}</strong><small>${escapeHtml(item.budget_period_label)} · ${escapeHtml(item.status_label)}</small></article>
          <article class="loan-stat"><span>${item.force_balance ? 'DÉPENSÉ INDICATIF' : 'DÉPENSES RÉELLES'}</span><strong>${money(item.spent)}</strong>
            <small>${item.force_balance ? 'Équilibré, indicatif' : item.spent_source === 'historique' ? 'coût historique repris, indicatif' : `${item.expenses_count} opération(s) rattachée(s)`}</small></article>
          <article class="loan-stat"><span>FINANCEMENT APPORTÉ</span><strong>${money(item.funding_total)}</strong><small>${item.funding_count} source(s)</small></article>
          <article class="loan-stat"><span>ÉCART FINANCEMENT − DÉPENSES</span><strong>${money(item.funding_gap)}</strong><small>reste budget ${money(item.remaining)}</small></article>
        </div>
        <section class="panel module-progress-panel">${progressBar(item)}
          <label class="module-force-field">
            <input type="checkbox" data-loisirs-force ${item.force_balance ? 'checked' : ''} ${disabled}>
            <span><strong>Forcer l’équilibre</strong> — dépensé indicatif égal au budget estimé, pour une activité ancienne ou non traçable. Les dépenses rattachées restent visibles.</span>
            ${item.force_balance ? '<span class="module-badge is-current">Équilibré, indicatif</span>' : ''}
          </label>
        </section>

        <section class="panel">
          <div class="panel-heading"><div><div class="section-kicker">DOSSIER</div><h2>Infos pratiques</h2></div></div>
          ${infoRows(item)}
          ${item.comments ? `<p class="module-comments">${escapeHtml(item.comments)}</p>` : ''}
        </section>

        ${financementSection(data)}

        <section class="panel">
          <div class="panel-heading"><div><div class="section-kicker">DÉPENSES RÉELLES</div><h2>Dépenses rattachées</h2></div>
          <span class="panel-badge">${data.expenses.length} OPÉRATION${data.expenses.length > 1 ? 'S' : ''}</span></div>
          ${data.expenses.length ? `<div class="table-wrap"><table>
            <thead><tr><th>DATE</th><th>OPÉRATION</th><th class="align-right">MONTANT</th><th></th></tr></thead>
            <tbody>${data.expenses.map(entry => `<tr>
              <td>${escapeHtml(fmtDate(entry.date))}</td>
              <td>${escapeHtml(entry.label)}${entry.origin ? `<br><small>${escapeHtml(entry.origin)}</small>` : ''}</td>
              <td class="align-right amount expense">${money(entry.amount)}</td>
              <td class="align-right"><button type="button" class="button button-quiet module-small-button" data-loisirs-unlink="${entry.link_id}" ${disabled}>Détacher</button></td>
            </tr>`).join('')}</tbody></table></div>`
          : `<div class="empty-state module-empty-inline"><strong>Aucune dépense rattachée</strong>
               <span>Rattachez une opération existante, ou forcez l’équilibre si l’activité est trop ancienne.</span></div>`}
          <form data-loisirs-link-form class="module-inline-form">
            <div class="form-grid">
              <label class="field field-wide"><span>Opération existante</span><select name="transaction_id" required>
                ${data.candidates.length
                  ? data.candidates.map(entry => `<option value="${entry.id}">${escapeHtml(fmtDate(entry.date))} · ${escapeHtml(entry.label)} · ${money(entry.amount)}</option>`).join('')
                  : '<option value="">Aucune opération disponible</option>'}
              </select></label>
            </div>
            <p class="form-error" data-loisirs-child-error role="alert"></p>
            <div class="panel-actions"><button type="submit" class="button button-primary" ${data.candidates.length && !readOnly ? '' : 'disabled'}>Rattacher</button></div>
          </form>
        </section>

        ${historySection(data)}
        ${souvenirsSection(data)}
        <footer class="page-footer">GestiMénage <span>·</span> Option Loisirs &amp; activités intégrée à l’application.</footer>`;
    }

    async function loadDetail(id) {
      const data = await api(`/api/modules/loisirs/activities/${id}`);
      if (disposed) return;
      renderDetail(data);
    }
    const currentId = () => {
      const match = String(context.subroute || '').match(/^activity\/(\d+)$/);
      return match ? match[1] : null;
    };

    function fillMemberSelect(selected) {
      const select = root.querySelector('[data-loisirs-member-select]');
      if (!select) return;
      select.innerHTML = '<option value="">Famille entière</option>' +
        members.map(m => `<option value="${m.id}">${escapeHtml(m.name)}</option>`).join('');
      select.value = selected ? String(selected) : '';
    }

    function fillDialog(item) {
      editingId = item ? item.id : null;
      form.reset();
      fillMemberSelect(item ? item.member_id : '');
      if (dialogTitle) dialogTitle.textContent = item ? 'Modifier l’activité' : 'Nouvelle activité';
      if (submitButton) submitButton.textContent = item ? 'Enregistrer' : 'Créer l’activité';
      if (item) {
        for (const [name, value] of Object.entries(item)) {
          const field = form.elements[name];
          if (!field) continue;
          if (field.type === 'checkbox') field.checked = Boolean(value);
          else field.value = value ?? '';
        }
      } else if (form.elements.status) {
        form.elements.status.value = 'en_cours';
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

    async function onActivitySubmit(event) {
      event.preventDefault();
      if (formError) formError.textContent = '';
      try {
        const payload = Object.fromEntries(new FormData(form));
        payload.force_balance = form.elements.force_balance.checked ? 1 : 0;
        if (editingId) {
          await api(`/api/modules/loisirs/activities/${editingId}`, {
            method: 'PUT', headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(payload),
          });
          closeDialog();
          showToast('Activité modifiée.');
          await loadDetail(editingId);
        } else {
          await api('/api/modules/loisirs/activities', {
            method: 'POST', headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(payload),
          });
          closeDialog();
          showToast('Activité créée.');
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
      const errorBox = childForm.querySelector('[data-loisirs-child-error]');
      if (errorBox) errorBox.textContent = '';
      const payload = Object.fromEntries(new FormData(childForm));
      const childId = payload.id;
      delete payload.id;
      try {
        await api(`/api/modules/loisirs/activities/${id}/${path}${childId ? `/${childId}` : ''}`, {
          method: childId ? 'PUT' : 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(payload),
        });
        showToast(label);
        await loadDetail(id);
      } catch (error) {
        if (errorBox) errorBox.textContent = error.message;
      }
      return true;
    }

    async function onSubmit(event) {
      if (await childSubmit(event, '[data-loisirs-financement-form]', 'financements', 'Financement enregistré.')) return;
      if (await childSubmit(event, '[data-loisirs-souvenir-form]', 'souvenirs', 'Souvenir enregistré.')) return;
      if (await childSubmit(event, '[data-loisirs-link-form]', 'expenses', 'Dépense rattachée à l’activité.')) return;
    }

    async function deleteChild(path, childId, label) {
      const id = currentId();
      try {
        await api(`/api/modules/loisirs/activities/${id}/${path}/${childId}`, { method: 'DELETE' });
        showToast(label);
        await loadDetail(id);
      } catch (error) { showToast(error.message, true); }
    }

    async function onClick(event) {
      const periodButton = event.target.closest('[data-loisirs-period]');
      if (periodButton) { activePeriod = periodButton.dataset.loisirsPeriod; renderList(); return; }
      if (event.target.closest('[data-loisirs-new]')) { navigate('new'); return; }
      if (event.target.closest('[data-loisirs-close]')) {
        closeDialog();
        if (context.subroute === 'new') navigate('');
        return;
      }
      if (event.target.closest('[data-loisirs-back]')) {
        navigate(detail && detail.activity && detail.activity.archived ? 'archives' : '');
        return;
      }
      const archiveButton = event.target.closest('[data-loisirs-archive]');
      if (archiveButton) {
        const wasArchived = archiveButton.dataset.loisirsArchived === '1';
        const title = archiveButton.dataset.loisirsArchiveTitle || 'cette activité';
        if (!wasArchived && !window.confirm(`Archiver l’activité « ${title} » ? Elle sortira de la liste principale et des totaux courants, sans perte : financement, souvenirs et dépenses rattachées resteront consultables dans Archives.`)) return;
        try {
          await api(`/api/modules/loisirs/activities/${archiveButton.dataset.loisirsArchive}`, {
            method: 'PATCH', headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ archived: wasArchived ? 0 : 1 }),
          });
          showToast(wasArchived ? 'Activité désarchivée, de retour dans la liste.' : 'Activité archivée, consultable dans Archives.');
          if (currentId()) {
            if (wasArchived) await loadDetail(currentId());
            else navigate('archives');
          } else {
            await loadList(false, wasArchived ? 'archives' : activePeriod);
          }
        } catch (error) { showToast(error.message, true); }
        return;
      }
      if (event.target.closest('[data-loisirs-edit]') && detail) { openDialog(detail.activity); return; }
      if (event.target.closest('[data-loisirs-delete]') && detail) {
        if (!window.confirm(`Supprimer l’activité « ${detail.activity.title} » et tout son dossier (financement, souvenirs, rattachements) ? Les opérations du foyer ne sont pas supprimées.`)) return;
        try {
          await api(`/api/modules/loisirs/activities/${detail.activity.id}`, { method: 'DELETE' });
          showToast('Activité supprimée.');
          navigate('');
        } catch (error) { showToast(error.message, true); }
        return;
      }
      const editFin = event.target.closest('[data-loisirs-edit-financement]');
      if (editFin && detail) {
        fillChildForm('[data-loisirs-financement-form]',
          detail.financements.find(i => String(i.id) === editFin.dataset.loisirsEditFinancement),
          '[data-loisirs-financement-submit]', 'Enregistrer la source');
        return;
      }
      const delFin = event.target.closest('[data-loisirs-delete-financement]');
      if (delFin) { await deleteChild('financements', delFin.dataset.loisirsDeleteFinancement, 'Source supprimée.'); return; }
      const editSouv = event.target.closest('[data-loisirs-edit-souvenir]');
      if (editSouv && detail) {
        fillChildForm('[data-loisirs-souvenir-form]',
          detail.souvenirs.find(i => String(i.id) === editSouv.dataset.loisirsEditSouvenir),
          '[data-loisirs-souvenir-submit]', 'Enregistrer le souvenir');
        return;
      }
      const delSouv = event.target.closest('[data-loisirs-delete-souvenir]');
      if (delSouv) { await deleteChild('souvenirs', delSouv.dataset.loisirsDeleteSouvenir, 'Souvenir supprimé.'); return; }
      const unlink = event.target.closest('[data-loisirs-unlink]');
      if (unlink) { await deleteChild('expenses', unlink.dataset.loisirsUnlink, 'Dépense détachée de l’activité.'); return; }
      if (event.target.closest('select, button, a, input, label')) return;
      const cardEl = event.target.closest('[data-loisirs-open]');
      if (cardEl) navigate(`activity/${cardEl.dataset.loisirsOpen}`);
    }

    async function onChange(event) {
      const memberSelect = event.target.closest('[data-loisirs-member-filter]');
      if (memberSelect) { memberFilter = memberSelect.value; renderList(); return; }
      const typeSelect = event.target.closest('[data-loisirs-type-filter]');
      if (typeSelect) { typeFilter = typeSelect.value; renderList(); return; }
      const status = event.target.closest('[data-loisirs-status]');
      if (status) {
        try {
          await api(`/api/modules/loisirs/activities/${status.dataset.loisirsStatus}`, {
            method: 'PATCH', headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ status: status.value }),
          });
          showToast('Statut mis à jour.');
          if (currentId()) await loadDetail(currentId());
          else await loadList(false);
        } catch (error) { showToast(error.message, true); }
        return;
      }
      const force = event.target.closest('[data-loisirs-force]');
      if (force && detail) {
        try {
          await api(`/api/modules/loisirs/activities/${detail.activity.id}`, {
            method: 'PATCH', headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ force_balance: force.checked ? 1 : 0 }),
          });
          showToast(force.checked ? 'Équilibre forcé activé, dépensé indicatif.' : 'Équilibre forcé désactivé.');
          await loadDetail(detail.activity.id);
        } catch (error) { showToast(error.message, true); }
      }
    }

    function onKeydown(event) {
      if (event.target.closest('select, button, a, input, textarea')) return;
      const cardEl = event.target.closest && event.target.closest('[data-loisirs-open]');
      if (cardEl && (event.key === 'Enter' || event.key === ' ')) {
        event.preventDefault();
        navigate(`activity/${cardEl.dataset.loisirsOpen}`);
      }
    }

    root.addEventListener('click', onClick);
    root.addEventListener('change', onChange);
    root.addEventListener('keydown', onKeydown);
    root.addEventListener('submit', onSubmit);
    if (form) form.addEventListener('submit', onActivitySubmit);
    if (dialog) dialog.addEventListener('click', event => {
      if (event.target === dialog) {
        closeDialog();
        if (context.subroute === 'new') navigate('');
      }
    });

    const subroute = String(context.subroute || '');
    const match = subroute.match(/^activity\/(\d+)$/);
    const ready = match ? loadDetail(match[1])
      : loadList(subroute === 'new', subroute === 'archives' ? 'archives' : null);
    ready.catch(error => {
      if (disposed) return;
      view.innerHTML = `${heading('')}
        <section class="panel property-empty"><div class="empty-state">
          <div class="empty-illustration">⚽</div><strong>Loisirs &amp; activités indisponible</strong>
          <span>${escapeHtml(error.message)}</span>
          <button type="button" class="button button-quiet" data-loisirs-back>← Retour</button>
        </div></section>`;
    });

    return function unmount() {
      disposed = true;
      closeDialog();
      root.removeEventListener('click', onClick);
      root.removeEventListener('change', onChange);
      root.removeEventListener('keydown', onKeydown);
      root.removeEventListener('submit', onSubmit);
      if (form) form.removeEventListener('submit', onActivitySubmit);
    };
  }

  if (!register()) {
    document.addEventListener('gestimenage:modules-ready', register, { once: true });
  }
})();
