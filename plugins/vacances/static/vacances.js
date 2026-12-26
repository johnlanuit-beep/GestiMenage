/*
 * Option Voyages — vue intégrée au shell GestiMénage.
 *
 * Le cœur charge ce script à la demande, insère le fragment du module
 * dans sa zone de contenu (barre latérale et barre supérieure visibles),
 * puis appelle mount(root, context). Le module utilise les services et
 * les patterns graphiques du cœur (cartes, badges, jauges, formulaires,
 * boutons, modales) : aucune page autonome, aucun style propre.
 */
(function () {
  'use strict';

  const PERIODS = [
    ['all', 'Tous'],
    ['upcoming', 'À venir'],
    ['current', 'En cours'],
    ['past', 'Passés'],
    ['undated', 'Sans date'],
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
    let trips = [];
    let summary = {};
    let activePeriod = 'all';
    let disposed = false;

    const datesLabel = trip => {
      const dates = [trip.start_date, trip.end_date].filter(Boolean)
        .map(value => fmtDate(value)).join(' → ');
      return dates || 'Dates à définir';
    };

    const badgeClass = period => (
      period === 'past' ? 'module-badge is-past'
        : period === 'current' ? 'module-badge is-current'
          : 'module-badge'
    );

    const progressBar = trip => `
      <div class="module-progress" role="img"
           aria-label="Budget consommé : ${escapeHtml(String(trip.progress))} %">
        <i class="${trip.spent > trip.budget && trip.budget > 0 ? 'over' : ''}"
           style="width:${Math.max(0, Math.min(100, Number(trip.progress) || 0))}%"></i>
      </div>`;

    const amounts = trip => `
      <div class="module-amounts">
        <div><span>BUDGET</span><strong>${money(trip.budget)}</strong></div>
        <div><span>DÉPENSÉ</span><strong>${money(trip.spent)}</strong></div>
        <div><span>RESTE</span><strong>${money(trip.remaining)}</strong></div>
      </div>`;

    function heading(extraButton) {
      return `
        <div class="page-heading">
          <div>
            <p class="eyebrow">PROJETS &amp; LOISIRS · OPTION VOYAGES</p>
            <h1>Voyages passés et à venir</h1>
            <p class="page-subtitle">Contrôlez et gérez vos voyages passés, en cours et à venir : budget prévisionnel et dépenses réelles rattachées à vos opérations, sans ressaisie ni double comptage. Les voyages déjà en base sont repris ici, avec leur statut et leur projet lié.</p>
          </div>
          ${extraButton || ''}
        </div>`;
    }

    function summaryHtml() {
      const order = ['upcoming', 'current', 'past', 'all'];
      const labels = { upcoming: 'À VENIR', current: 'EN COURS', past: 'PASSÉS', all: 'TOUS' };
      return `<div class="loan-summary module-summary" aria-label="Totaux par période">${order.map(key => {
        const item = summary[key] || { count: 0, budget: 0, spent: 0, remaining: 0 };
        return `<article class="loan-stat">
          <span>${labels[key]} · ${item.count}</span>
          <strong>${money(item.spent)}</strong>
          <small>dépensés sur ${money(item.budget)} · reste ${money(item.remaining)}</small>
        </article>`;
      }).join('')}</div>`;
    }

    function filtersHtml() {
      return `<div class="rental-toolbar module-toolbar">
        <div class="tx-mode" role="group" aria-label="Filtrer les voyages par période">
          ${PERIODS.map(([key, label]) => `
            <button type="button" class="tx-mode-btn ${key === activePeriod ? 'active' : ''}"
                    data-vacances-period="${key}" aria-pressed="${key === activePeriod}">${label}</button>`).join('')}
        </div>
        <span class="rental-toolbar-note">Budget et dépenses réelles, sans double comptage.</span>
      </div>`;
    }

    function tripCard(trip) {
      const history = trip.history_trip
        ? `<div class="rental-card-tags">
             ${trip.history_trip.status ? `<span class="rental-tag">${escapeHtml(trip.history_trip.status)}</span>` : ''}
             ${trip.history_trip.project_label ? `<span class="rental-tag">Projet : ${escapeHtml(trip.history_trip.project_label)}</span>` : ''}
           </div>`
        : '';
      const inner = `
        <div class="rental-card-head">
          <div class="rental-card-title">
            <span class="rental-card-icon" aria-hidden="true">✈️</span>
            <span>
              <strong>${escapeHtml(trip.title)}</strong>
              <small>${escapeHtml(trip.destination || 'Destination à définir')} · ${escapeHtml(datesLabel(trip))}${trip.participants ? ` · ${escapeHtml(trip.participants)}` : ''}</small>
            </span>
          </div>
          <span class="${badgeClass(trip.period)}">${escapeHtml(trip.period_label)}</span>
        </div>
        ${amounts(trip)}
        ${progressBar(trip)}
        <div class="module-card-foot">
          <span>${trip.virtual ? 'Données historiques reprises' : `${trip.expenses_count} dépense(s) rattachée(s)`}</span>
          ${trip.virtual ? '' : '<span class="module-card-open">Ouvrir la fiche →</span>'}
        </div>
        ${history}`;
      return trip.virtual
        ? `<article class="rental-card module-trip-card">${inner}</article>`
        : `<article class="rental-card module-trip-card is-clickable" data-vacances-open="${trip.id}"
                    tabindex="0" role="button" aria-label="Ouvrir le voyage ${escapeHtml(trip.title)}">${inner}</article>`;
    }

    function renderList() {
      const visible = activePeriod === 'all'
        ? trips
        : trips.filter(trip => trip.period === activePeriod);
      view.innerHTML = `
        ${heading(`<button type="button" class="button button-primary" data-vacances-new ${readOnly ? 'disabled title="Mode démo — lecture seule"' : ''}>
          <span class="plus">+</span>Ajouter un voyage</button>`)}
        ${summaryHtml()}
        ${filtersHtml()}
        ${visible.length
          ? `<div class="module-trip-grid">${visible.map(tripCard).join('')}</div>`
          : `<section class="panel property-empty"><div class="empty-state">
               <div class="empty-illustration">✈️</div>
               <strong>Aucun voyage dans cette période</strong>
               <span>Ajoutez un voyage à venir, ou retrouvez ici vos voyages passés repris de l’historique.</span>
               <button type="button" class="button button-primary" data-vacances-new ${readOnly ? 'disabled title="Mode démo — lecture seule"' : ''}>Ajouter un voyage</button>
             </div></section>`}
        <footer class="page-footer">GestiMénage <span>·</span> Option Voyages intégrée à l’application.</footer>`;
    }

    async function loadList(openCreate) {
      const data = await api('/api/modules/vacances/trips');
      if (disposed) return;
      trips = data.trips || [];
      summary = data.summary || {};
      renderList();
      if (openCreate) openDialog();
    }

    function renderDetail(data) {
      const trip = data.trip;
      const history = trip.history_trip;
      view.innerHTML = `
        <div class="page-heading">
          <div>
            <p class="eyebrow">PROJETS &amp; LOISIRS · OPTION VOYAGES</p>
            <h1>${escapeHtml(trip.title)}</h1>
            <p class="page-subtitle">${escapeHtml([trip.period_label, trip.destination, datesLabel(trip), trip.participants].filter(Boolean).join(' · '))}</p>
            ${history ? `<p class="module-history-line">Fiche historique reprise${history.status ? ` : ${escapeHtml(history.status)}` : ''}${history.project_label ? ` · Projet lié : ${escapeHtml(history.project_label)}` : ''}</p>` : ''}
          </div>
          <button type="button" class="button button-quiet" data-vacances-back>← Tous les voyages</button>
        </div>

        <div class="loan-summary module-summary module-summary-detail" aria-label="Budget du voyage">
          <article class="loan-stat"><span>BUDGET PRÉVU</span><strong>${money(trip.budget)}</strong><small>budget du voyage</small></article>
          <article class="loan-stat"><span>DÉPENSÉ</span><strong>${money(trip.spent)}</strong><small>${trip.spent_source === 'historique' ? 'dépensé historique repris' : `${trip.expenses_count} opération(s) rattachée(s)`}</small></article>
          <article class="loan-stat"><span>RESTE</span><strong>${money(trip.remaining)}</strong><small>${escapeHtml(String(trip.progress))} % du budget consommé</small></article>
          <article class="loan-stat"><span>PÉRIODE</span><strong class="module-period-value">${escapeHtml(trip.period_label)}</strong><small>${escapeHtml(datesLabel(trip))}</small></article>
        </div>
        <section class="panel module-progress-panel">${progressBar(trip)}</section>

        <section class="panel">
          <div class="panel-heading">
            <div><div class="section-kicker">DÉPENSES RÉELLES</div><h2>Dépenses rattachées</h2></div>
            <span class="panel-badge">${data.expenses.length} OPÉRATION${data.expenses.length > 1 ? 'S' : ''}</span>
          </div>
          ${data.expenses.length ? `<div class="table-wrap"><table>
            <thead><tr><th>DATE</th><th>OPÉRATION</th><th>ORIGINE</th><th class="align-right">MONTANT</th><th></th></tr></thead>
            <tbody>${data.expenses.map(item => `<tr>
              <td>${escapeHtml(fmtDate(item.date))}</td>
              <td>${escapeHtml(item.label)}</td>
              <td>${escapeHtml(item.origin || '')}</td>
              <td class="align-right amount expense">${money(item.amount)}</td>
              <td class="align-right"><button type="button" class="button button-quiet module-small-button"
                    data-vacances-unlink="${item.link_id}" ${readOnly ? 'disabled title="Mode démo — lecture seule"' : ''}>Détacher</button></td>
            </tr>`).join('')}</tbody></table></div>`
          : `<div class="empty-state module-empty-inline">
               <strong>Aucune dépense rattachée pour le moment</strong>
               <span>Rattachez une opération déjà encodée ci-dessous : elle restera comptée une seule fois.</span>
             </div>`}
        </section>

        <section class="panel">
          <div class="panel-heading">
            <div><div class="section-kicker">RATTACHEMENT</div><h2>Rattacher une opération existante</h2></div>
          </div>
          <p class="page-subtitle module-panel-subtitle">Choisissez une dépense déjà encodée dans vos opérations : elle reste comptée une seule fois, dans le budget du foyer comme dans celui du voyage.</p>
          <form data-vacances-link-form>
            <div class="form-grid module-link-grid">
              <label class="field field-wide"><span>Opération</span>
                <select name="transaction_id" required>
                  ${data.candidates.length
                    ? data.candidates.map(item => `<option value="${item.id}">${escapeHtml(fmtDate(item.date))} · ${escapeHtml(item.label)} · ${money(item.amount)}</option>`).join('')
                    : '<option value="">Aucune opération disponible</option>'}
                </select>
              </label>
            </div>
            <p class="form-error" data-vacances-link-error role="alert"></p>
            <div class="panel-actions">
              <button type="submit" class="button button-primary" ${data.candidates.length && !readOnly ? '' : 'disabled'}>Rattacher</button>
            </div>
          </form>
        </section>
        <footer class="page-footer">GestiMénage <span>·</span> Option Voyages intégrée à l’application.</footer>`;
    }

    async function loadDetail(tripId) {
      const data = await api(`/api/modules/vacances/trips/${tripId}`);
      if (disposed) return;
      renderDetail(data);
    }

    function openDialog() {
      if (!dialog) return;
      if (formError) formError.textContent = '';
      if (typeof dialog.showModal === 'function' && !dialog.open) dialog.showModal();
      const title = form && form.querySelector('[name="title"]');
      if (title) title.focus();
    }

    function closeDialog() {
      if (dialog && dialog.open) dialog.close();
    }

    async function onSubmit(event) {
      event.preventDefault();
      if (formError) formError.textContent = '';
      try {
        const payload = Object.fromEntries(new FormData(form));
        await api('/api/modules/vacances/trips', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(payload),
        });
        form.reset();
        closeDialog();
        showToast('Voyage créé.');
        if (context.subroute === 'new') navigate('');
        else await loadList(false);
      } catch (error) {
        if (formError) formError.textContent = error.message;
      }
    }

    async function onClick(event) {
      const periodButton = event.target.closest('[data-vacances-period]');
      if (periodButton) {
        activePeriod = periodButton.dataset.vacancesPeriod;
        renderList();
        return;
      }
      if (event.target.closest('[data-vacances-new]')) {
        navigate('new');
        return;
      }
      if (event.target.closest('[data-vacances-close]')) {
        closeDialog();
        if (context.subroute === 'new') navigate('');
        return;
      }
      if (event.target.closest('[data-vacances-back]')) {
        navigate('');
        return;
      }
      const card = event.target.closest('[data-vacances-open]');
      if (card) {
        navigate(`trip/${card.dataset.vacancesOpen}`);
        return;
      }
      const unlink = event.target.closest('[data-vacances-unlink]');
      if (unlink) {
        const tripId = context.subroute.split('/')[1];
        try {
          await api(`/api/modules/vacances/trips/${tripId}/expenses/${unlink.dataset.vacancesUnlink}`, {
            method: 'DELETE',
          });
          showToast('Dépense détachée du voyage.');
          await loadDetail(tripId);
        } catch (error) {
          showToast(error.message, true);
        }
      }
    }

    async function onLinkSubmit(event) {
      const linkForm = event.target.closest('[data-vacances-link-form]');
      if (!linkForm) return;
      event.preventDefault();
      const tripId = context.subroute.split('/')[1];
      const errorBox = linkForm.querySelector('[data-vacances-link-error]');
      if (errorBox) errorBox.textContent = '';
      try {
        await api(`/api/modules/vacances/trips/${tripId}/expenses`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            transaction_id: linkForm.querySelector('[name="transaction_id"]').value,
          }),
        });
        showToast('Dépense rattachée au voyage.');
        await loadDetail(tripId);
      } catch (error) {
        if (errorBox) errorBox.textContent = error.message;
      }
    }

    function onKeydown(event) {
      const card = event.target.closest && event.target.closest('[data-vacances-open]');
      if (card && (event.key === 'Enter' || event.key === ' ')) {
        event.preventDefault();
        navigate(`trip/${card.dataset.vacancesOpen}`);
      }
    }

    root.addEventListener('click', onClick);
    root.addEventListener('keydown', onKeydown);
    root.addEventListener('submit', onLinkSubmit);
    if (form) form.addEventListener('submit', onSubmit);
    if (dialog) {
      dialog.addEventListener('click', event => {
        if (event.target === dialog) {
          closeDialog();
          if (context.subroute === 'new') navigate('');
        }
      });
    }

    const subroute = String(context.subroute || '');
    const tripMatch = subroute.match(/^trip\/(\d+)$/);
    const ready = tripMatch
      ? loadDetail(tripMatch[1])
      : loadList(subroute === 'new');
    ready.catch(error => {
      if (disposed) return;
      view.innerHTML = `${heading('')}
        <section class="panel property-empty"><div class="empty-state">
          <div class="empty-illustration">✈️</div>
          <strong>Voyages indisponible</strong>
          <span>${escapeHtml(error.message)}</span>
          <button type="button" class="button button-quiet" data-vacances-back>← Retour</button>
        </div></section>`;
    });

    return function unmount() {
      disposed = true;
      closeDialog();
      root.removeEventListener('click', onClick);
      root.removeEventListener('keydown', onKeydown);
      root.removeEventListener('submit', onLinkSubmit);
      if (form) form.removeEventListener('submit', onSubmit);
    };
  }

  if (!register()) {
    document.addEventListener('gestimenage:modules-ready', register, { once: true });
  }
})();
