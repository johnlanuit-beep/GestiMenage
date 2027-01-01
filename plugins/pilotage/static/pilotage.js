// Pilotage du foyer : vue intégrée au shell (alertes, checklist,
// calendrier, trésorerie, recherche, engagements, seuils).
// Données via les routes du noyau /api/pilotage/... ; démo lecture seule.
(function () {
  'use strict';

  function register() {
    if (!window.GestiModules) return;
    window.GestiModules.register('pilotage', { mount });
  }

  function mount(host, ctx) {
    const api = ctx.api;
    const esc = ctx.escapeHtml;
    const money = ctx.money;
    const fmtDate = ctx.fmtDate;
    const readOnly = Boolean(ctx.readOnly);
    let destroyed = false;
    let forecastData = null;
    const $ = (selector) => host.querySelector(selector);
    const $$ = (selector) => [...host.querySelectorAll(selector)];
    const roAttr = readOnly ? 'disabled title="Mode démo : lecture seule"' : '';

    function goLink(view) {
      if (!view) return '#overview';
      if (view.startsWith('module/')) return `#${view}`;
      return `#${view}`;
    }

    // ---- Onglets -----------------------------------------------------
    const tabs = ['alertes', 'checklist', 'calendrier', 'tresorerie',
      'recherche', 'engagements', 'reglages'];
    function showTab(name) {
      $$('[data-pilotage-tab]').forEach((button) => {
        const active = button.dataset.pilotageTab === name;
        button.setAttribute('aria-selected', active ? 'true' : 'false');
        button.classList.toggle('button-primary', active);
      });
      $$('[data-pilotage-panel]').forEach((panel) => {
        panel.hidden = panel.dataset.pilotagePanel !== name;
      });
    }
    $$('[data-pilotage-tab]').forEach((button) => {
      button.addEventListener('click', () => showTab(button.dataset.pilotageTab));
    });
    const initial = String(ctx.subroute || '').split('/')[0];
    showTab(tabs.includes(initial) ? initial : 'alertes');

    // ---- Alertes ------------------------------------------------------
    async function alertAction(key, state, fingerprint) {
      try {
        await api('/api/alerts/memory', {
          method: 'POST', headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ alert_key: key, state, fingerprint }),
        });
        ctx.showToast('Choix mémorisé pour cette alerte.');
        loadAlerts();
        if (typeof window.loadAlerts === 'function') window.loadAlerts();
      } catch (error) {
        ctx.showToast(error.message, true);
      }
    }

    function alertHtml(item, hidden) {
      const level = ['urgent', 'attention', 'info'].includes(item.level)
        ? item.level : 'info';
      const buttons = hidden
        ? `<button type="button" class="button button-quiet" data-alert-clear
             data-key="${esc(item.id)}" ${roAttr}>Réafficher</button>`
        : `<button type="button" class="button button-quiet" data-alert-state="seen"
             data-key="${esc(item.id)}" data-fingerprint="${esc(item.fingerprint)}" ${roAttr}>Vu</button>
           <button type="button" class="button button-quiet" data-alert-state="snoozed"
             data-key="${esc(item.id)}" data-fingerprint="${esc(item.fingerprint)}" ${roAttr}>Reporter</button>
           <button type="button" class="button button-quiet" data-alert-state="dismissed"
             data-key="${esc(item.id)}" data-fingerprint="${esc(item.fingerprint)}" ${roAttr}>Écarter</button>
           <button type="button" class="button button-quiet" data-alert-state="muted"
             data-key="${esc(item.id)}" data-fingerprint="${esc(item.fingerprint)}" ${roAttr}>Ne plus signaler</button>`;
      return `<article class="pilotage-alert pilotage-level-${level}${item.seen ? ' is-seen' : ''}">
        <div class="pilotage-alert-head">
          <strong>${esc(item.title)}</strong>
          <span class="pilotage-level">${esc(item.level_label || level)}</span>
          <span class="pilotage-family">${esc(item.type_label || '')}</span>
          ${item.seen ? '<span class="pilotage-seen">Vu</span>' : ''}
          ${hidden ? `<span class="pilotage-seen">${esc(item.hidden_reason_label || 'Masquée')}</span>` : ''}
        </div>
        <p>${esc(item.message)}</p>
        <div class="pilotage-actions">
          <a class="button button-quiet" href="${esc(goLink(item.view))}">${esc(item.action || 'Ouvrir')}</a>
          ${buttons}
        </div>
      </article>`;
    }

    async function loadAlerts() {
      const box = $('[data-pilotage-alerts]');
      const hiddenBox = $('[data-pilotage-alerts-hidden]');
      try {
        const data = await api('/api/pilotage/alertes');
        if (destroyed) return;
        $('[data-pilotage-alerts-count]').textContent =
          `${data.alerts.length} visible(s) · ${data.unseen_count} non vue(s)` +
          (data.hidden.length ? ` · ${data.hidden.length} masquée(s)` : '');
        box.innerHTML = data.alerts.length
          ? data.alerts.map((item) => alertHtml(item, false)).join('')
          : `<div class="empty-state"><strong>Rien à signaler</strong>
             <span>Aucune alerte visible pour les familles adoptées.</span></div>`;
        hiddenBox.innerHTML = data.hidden.length
          ? `<details class="pilotage-hidden"><summary>Alertes masquées (${data.hidden.length}) — mémoire, niveau ou famille non adoptée</summary>
             ${data.hidden.map((item) => alertHtml(item, true)).join('')}</details>`
          : '';
        $$('[data-alert-state]').forEach((button) => {
          button.addEventListener('click', () => alertAction(
            button.dataset.key, button.dataset.alertState, button.dataset.fingerprint));
        });
        $$('[data-alert-clear]').forEach((button) => {
          button.addEventListener('click', () => alertAction(button.dataset.key, 'clear', ''));
        });
      } catch (error) {
        if (!destroyed) box.innerHTML = `<p class="pilotage-note">${esc(error.message)}</p>`;
      }
    }

    // ---- Checklist -----------------------------------------------------
    async function loadChecklist() {
      const box = $('[data-pilotage-checklist]');
      try {
        const data = await api('/api/pilotage/checklist');
        if (destroyed) return;
        $('[data-pilotage-checklist-count]').textContent =
          `${data.done}/${data.total} fait(s)`;
        $('[data-pilotage-checklist-note]').textContent =
          `Mois budgétaire ${data.period} (jour pivot ${data.pivot_day}) · ` +
          `prochaine revue le ${fmtDate(data.next_review)}. ` +
          'Les éléments automatiques suivent l’état du foyer ; les manuels restent les vôtres.';
        box.innerHTML = data.items.length ? data.items.map((item) => `
          <article class="pilotage-check pilotage-check-${esc(item.status)}">
            <div class="pilotage-check-main">
              <strong>${esc(item.title)}</strong>
              <span class="pilotage-family">${esc(item.family_label)}</span>
              ${item.manual ? '<span class="pilotage-seen">Manuel</span>' : ''}
              ${item.due_date ? `<span class="pilotage-due">${esc(fmtDate(item.due_date))}</span>` : ''}
              ${item.detail ? `<p>${esc(item.detail)}</p>` : ''}
            </div>
            <div class="pilotage-actions">
              ${item.link ? `<a class="button button-quiet" href="${esc(item.link)}">Ouvrir</a>` : ''}
              ${item.status !== 'done' ? `<button type="button" class="button button-quiet"
                data-check-status="done" data-id="${item.id}" ${roAttr}>Fait</button>` : ''}
              ${item.status === 'todo' ? `<button type="button" class="button button-quiet"
                data-check-status="skipped" data-id="${item.id}" ${roAttr}>Écarter</button>` : ''}
              ${item.status !== 'todo' ? `<button type="button" class="button button-quiet"
                data-check-status="todo" data-id="${item.id}" ${roAttr}>Rouvrir</button>` : ''}
              ${item.manual ? `<button type="button" class="button button-quiet"
                data-check-delete data-id="${item.id}" ${roAttr}>Supprimer</button>` : ''}
            </div>
          </article>`).join('')
          : `<div class="empty-state"><strong>Checklist vide</strong>
             <span>Adoptez des familles de règles dans « Seuils et familles », ou ajoutez un élément manuel.</span></div>`;
        $$('[data-check-status]').forEach((button) => {
          button.addEventListener('click', async () => {
            try {
              await api(`/api/pilotage/checklist/${button.dataset.id}`, {
                method: 'PUT', headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ status: button.dataset.checkStatus }),
              });
              loadChecklist();
            } catch (error) { ctx.showToast(error.message, true); }
          });
        });
        $$('[data-check-delete]').forEach((button) => {
          button.addEventListener('click', async () => {
            try {
              await api(`/api/pilotage/checklist/${button.dataset.id}`, { method: 'DELETE' });
              loadChecklist();
            } catch (error) { ctx.showToast(error.message, true); }
          });
        });
      } catch (error) {
        if (!destroyed) box.innerHTML = `<p class="pilotage-note">${esc(error.message)}</p>`;
      }
    }

    const manualForm = $('[data-pilotage-manual-form]');
    if (manualForm) {
      manualForm.querySelectorAll('input, button').forEach((el) => {
        if (readOnly) { el.disabled = true; el.title = 'Mode démo : lecture seule'; }
      });
      manualForm.addEventListener('submit', async (event) => {
        event.preventDefault();
        try {
          await api('/api/pilotage/checklist', {
            method: 'POST', headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
              title: manualForm.elements.title.value,
              due_date: manualForm.elements.due_date.value,
            }),
          });
          manualForm.reset();
          loadChecklist();
        } catch (error) { ctx.showToast(error.message, true); }
      });
    }

    // ---- Calendrier ------------------------------------------------------
    async function loadCalendar() {
      const box = $('[data-pilotage-calendar]');
      try {
        const data = await api('/api/pilotage/calendrier');
        if (destroyed) return;
        $('[data-pilotage-calendar-count]').textContent =
          `${data.total} échéance(s) · entrées connues ${money(data.entrees)} · sorties connues ${money(data.sorties)}`;
        $('[data-pilotage-calendar-note]').textContent = data.note;
        box.innerHTML = data.by_date.length ? data.by_date.map((bucket) => `
          <div class="pilotage-day">
            <h3>${esc(fmtDate(bucket.date))}</h3>
            ${bucket.entries.map((entry) => `
              <article class="pilotage-entry">
                <div>
                  <strong>${esc(entry.title)}</strong>
                  <span class="pilotage-family">${esc(entry.source)}</span>
                  ${entry.kind === 'checklist' ? '<span class="pilotage-seen">Checklist</span>' : ''}
                  ${entry.detail ? `<p>${esc(entry.detail)}</p>` : ''}
                </div>
                <div class="pilotage-entry-side">
                  ${entry.amount !== null && entry.amount !== undefined
                    ? `<strong class="pilotage-${esc(entry.direction)}">${entry.direction === 'sortie' ? '−' : entry.direction === 'entree' ? '+' : ''}${money(Math.abs(entry.amount))}</strong>`
                    : '<span class="pilotage-family">montant non encodé</span>'}
                  <a class="button button-quiet" href="${esc(goLink(entry.view))}">${esc(entry.action || 'Ouvrir')}</a>
                </div>
              </article>`).join('')}
          </div>`).join('')
          : `<div class="empty-state"><strong>Aucune échéance</strong>
             <span>Rien de daté dans les 60 prochains jours pour les plugins actifs.</span></div>`;
        $('[data-pilotage-providers]').innerHTML =
          `<p class="pilotage-note">Fournisseurs d’échéances interrogés : ` +
          data.providers.map((p) => `${esc(p.label)} (${p.count}${p.error ? `, erreur : ${esc(p.error)}` : ''})`).join(' · ') +
          `.</p>`;
      } catch (error) {
        if (!destroyed) box.innerHTML = `<p class="pilotage-note">${esc(error.message)}</p>`;
      }
    }

    // ---- Trésorerie --------------------------------------------------------
    function forecastDetail(account, days) {
      const horizon = account.horizons[String(days)];
      const box = $('[data-pilotage-forecast-detail]');
      box.innerHTML = `
        <article class="pilotage-explain" aria-label="Détail du chiffre">
          <div class="pilotage-alert-head">
            <strong>${esc(account.name)} — solde projeté à ${days} jours : ${money(horizon.projected_balance)}</strong>
            <button type="button" class="button button-quiet" data-forecast-close>Fermer le détail</button>
          </div>
          <p><strong>Formule.</strong> ${esc(forecastData.formula)}</p>
          <p>Solde encodé : ${money(account.current_balance)} · entrées : +${money(horizon.entrees)} ·
             sorties : −${money(horizon.sorties)} · net : ${money(horizon.net)} ·
             point bas : ${money(horizon.minimum_balance)} le ${esc(fmtDate(horizon.minimum_date))}.</p>
          <h3>Flux comptés (${horizon.flows.length})</h3>
          ${horizon.flows.length ? `<ul class="pilotage-flows">${horizon.flows.map((flow) => `
            <li><span>${esc(fmtDate(flow.date))}${flow.overdue ? ` (date réelle ${esc(fmtDate(flow.real_date))}, en retard)` : ''}</span>
            <strong>${esc(flow.label)}</strong>
            <span>${esc(flow.source_label)}</span>
            <b class="${flow.amount < 0 ? 'pilotage-sortie' : 'pilotage-entree'}">${flow.amount < 0 ? '−' : '+'}${money(Math.abs(flow.amount))}</b></li>`).join('')}</ul>`
            : '<p>Aucun flux daté sur cet horizon : la prévision reste au solde encodé.</p>'}
          <h3>Entrées du calcul</h3>
          <ul>${forecastData.inputs.map((line) => `<li>${esc(line)}</li>`).join('')}</ul>
          <h3>Limites</h3>
          <ul>${forecastData.limits.map((line) => `<li>${esc(line)}</li>`).join('')}</ul>
        </article>`;
      box.querySelector('[data-forecast-close]').addEventListener('click', () => {
        box.innerHTML = '';
      });
      box.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
    }

    async function loadForecast() {
      const box = $('[data-pilotage-forecast]');
      try {
        forecastData = await api('/api/pilotage/tresorerie');
        if (destroyed) return;
        $('[data-pilotage-forecast-note]').textContent =
          `${forecastData.formula} Cliquez un chiffre pour le détail, les entrées et les limites.`;
        box.innerHTML = forecastData.accounts.length ? `
          <div class="pilotage-forecast-grid">
          ${forecastData.accounts.map((account) => `
            <article class="pilotage-account">
              <div class="pilotage-alert-head">
                <strong>${esc(account.name)}</strong>
                <span class="pilotage-family">${esc(account.account_type)}${account.bank ? ` · ${esc(account.bank)}` : ''}</span>
              </div>
              <p>Solde encodé : <strong>${money(account.current_balance)}</strong></p>
              <div class="pilotage-horizons">
                ${[30, 60, 90].map((days) => {
                  const h = account.horizons[String(days)];
                  return `<button type="button" class="pilotage-horizon${h.projected_balance < 0 ? ' is-negative' : ''}"
                    data-forecast-account="${account.id}" data-forecast-days="${days}"
                    aria-label="Détail ${esc(account.name)} à ${days} jours">
                    <span>${days} jours · ${esc(fmtDate(h.until))}</span>
                    <strong>${money(h.projected_balance)}</strong>
                    <small>+${money(h.entrees)} / −${money(h.sorties)} · point bas ${money(h.minimum_balance)}</small>
                  </button>`;
                }).join('')}
              </div>
            </article>`).join('')}
          </div>
          ${forecastData.unassigned_flows.length
            ? `<p class="pilotage-note">${forecastData.unassigned_flows.length} flux sans compte attribué, non compté(s) par compte : ${forecastData.unassigned_flows.map((f) => esc(f.label)).join(', ')}.</p>`
            : ''}`
          : `<div class="empty-state"><strong>Aucun compte actif</strong>
             <span>Créez un compte dans Comptes pour projeter la trésorerie.</span></div>`;
        $$('[data-forecast-account]').forEach((button) => {
          button.addEventListener('click', () => {
            const account = forecastData.accounts.find(
              (item) => String(item.id) === button.dataset.forecastAccount);
            if (account) forecastDetail(account, Number(button.dataset.forecastDays));
          });
        });
      } catch (error) {
        if (!destroyed) box.innerHTML = `<p class="pilotage-note">${esc(error.message)}</p>`;
      }
    }

    // ---- Recherche ---------------------------------------------------------
    const groupLabels = {
      operations: 'Opérations', membres: 'Membres', biens: 'Biens',
      projets: 'Projets', documents: 'Documents référencés',
    };
    async function runSearch(query) {
      const box = $('[data-pilotage-search-results]');
      try {
        const data = await api(`/api/pilotage/recherche?q=${encodeURIComponent(query)}`);
        if (destroyed) return;
        $('[data-pilotage-search-count]').textContent =
          query ? `${data.total} résultat(s)` : '';
        const groups = Object.entries(data.groups).filter(([, items]) => items.length);
        box.innerHTML = (groups.length ? groups.map(([key, items]) => `
          <h3 class="pilotage-group-title">${esc(groupLabels[key] || key)}</h3>
          ${items.map((item) => `
            <article class="pilotage-entry">
              <div><strong>${esc(item.title)}</strong><p>${esc(item.detail)}</p></div>
              <a class="button button-quiet" href="${esc(item.link)}">Ouvrir</a>
            </article>`).join('')}`).join('')
          : `<div class="empty-state"><strong>Aucun résultat</strong>
             <span>${esc(data.note)}</span></div>`);
      } catch (error) {
        if (!destroyed) box.innerHTML = `<p class="pilotage-note">${esc(error.message)}</p>`;
      }
    }
    const searchForm = $('[data-pilotage-search-form]');
    if (searchForm) {
      searchForm.addEventListener('submit', (event) => {
        event.preventDefault();
        runSearch(searchForm.elements.q.value.trim());
      });
    }

    // ---- Engagements ---------------------------------------------------------
    async function loadCommitments() {
      const box = $('[data-pilotage-commitments]');
      try {
        const data = await api('/api/pilotage/engagements');
        if (destroyed) return;
        $('[data-pilotage-commitments-count]').textContent =
          `sorties ${money(data.total_annual_sorties)}/an (${money(data.total_monthly_sorties)}/mois) · entrées ${money(data.total_annual_entrees)}/an`;
        $('[data-pilotage-commitments-note]').textContent = data.note +
          (data.duplicates_excluded
            ? ` ${data.duplicates_excluded} doublon(s) probable(s) exclu(s) des totaux.` : '');
        box.innerHTML = data.items.length ? data.items.map((item) => `
          <article class="pilotage-entry${item.possible_duplicate ? ' is-duplicate' : ''}">
            <div>
              <strong>${esc(item.label)}</strong>
              <span class="pilotage-family">${esc(item.source_label)}</span>
              ${item.member ? `<span class="pilotage-family">${esc(item.member)}</span>` : ''}
              ${item.possible_duplicate ? '<span class="pilotage-seen">Doublon probable — exclu du total</span>' : ''}
              <p>${money(item.amount)} × ${item.per_year}/an = ${money(item.annual)}/an
                 (${money(item.monthly_equivalent)}/mois)${item.next_date ? ` · prochaine date ${esc(fmtDate(item.next_date))}` : ''}</p>
            </div>
            <div class="pilotage-entry-side">
              <strong class="pilotage-${esc(item.direction)}">${item.direction === 'sortie' ? '−' : '+'}${money(item.annual)}/an</strong>
              <a class="button button-quiet" href="${esc(item.link)}">Modifier à la source</a>
            </div>
          </article>`).join('')
          : `<div class="empty-state"><strong>Aucun engagement récurrent</strong>
             <span>Récurrences, emprunts, polices, activités et loyers apparaîtront ici.</span></div>`;
      } catch (error) {
        if (!destroyed) box.innerHTML = `<p class="pilotage-note">${esc(error.message)}</p>`;
      }
    }

    // ---- Seuils et familles ---------------------------------------------------
    async function loadSettings() {
      const box = $('[data-pilotage-settings]');
      try {
        const data = await api('/api/pilotage/reglages');
        if (destroyed) return;
        const t = data.settings.thresholds;
        const numberField = (key, label, step, help) => `
          <label class="field"><span>${label}</span>
            <input type="number" name="${key}" value="${esc(t[key])}" step="${step}" ${roAttr}>
            <small class="field-help">${help}</small></label>`;
        box.innerHTML = `
          <form data-pilotage-settings-form>
            <div class="form-grid">
              ${numberField('deadline_alert_days', 'Échéance signalée à J− (jours)', '1', '1 à 60 jours avant l’échéance.')}
              ${numberField('snooze_days', 'Report par défaut (jours)', '1', 'Durée du bouton « Reporter ».')}
              ${numberField('liquidity_months', 'Liquidités d’avance (mois de dépenses)', '0.1', 'Alerte si les liquidités passent sous ce repère.')}
              ${numberField('loan_grace_days', 'Grâce emprunt (jours)', '1', 'Délai avant de signaler une échéance non enregistrée.')}
              ${numberField('debt_ratio_attention', 'Endettement — attention (× recettes annuelles)', '0.5', 'Capital restant dû comparé aux recettes des 12 derniers mois.')}
              ${numberField('debt_ratio_urgent', 'Endettement — urgent (× recettes annuelles)', '0.5', 'Au moins égal au seuil d’attention.')}
              <label class="field"><span>Niveau minimal dans la cloche</span>
                <select name="min_level" ${roAttr}>
                  ${['info', 'attention', 'urgent'].map((level) =>
                    `<option value="${level}"${t.min_level === level ? ' selected' : ''}>${level}</option>`).join('')}
                </select>
                <small class="field-help">En dessous, l’alerte reste visible ici, masquée dans la cloche.</small></label>
            </div>
            <h3 class="pilotage-group-title">Familles de règles — adoption</h3>
            <p class="pilotage-note">Une famille non adoptée n’alerte pas et n’alimente pas la checklist. Adoptez au compte-gouttes : c’est l’anti-fatigue d’alerte.</p>
            <div class="pilotage-families">
              ${data.families.map((family) => `
                <article class="pilotage-family-card">
                  <strong>${esc(family.label)}</strong>
                  <p>${esc(family.description)}</p>
                  <label class="pilotage-toggle"><input type="checkbox"
                    data-family-alert="${esc(family.id)}" ${family.alert_adopted ? 'checked' : ''} ${roAttr}>
                    Alertes</label>
                  <label class="pilotage-toggle"><input type="checkbox"
                    data-family-checklist="${esc(family.id)}" ${family.checklist_adopted ? 'checked' : ''} ${roAttr}>
                    Checklist</label>
                </article>`).join('')}
            </div>
            <div class="pilotage-actions">
              <button type="submit" class="button button-primary" ${roAttr}>Enregistrer seuils et adoption</button>
            </div>
          </form>`;
        const form = box.querySelector('[data-pilotage-settings-form]');
        form.addEventListener('submit', async (event) => {
          event.preventDefault();
          const thresholds = {};
          ['deadline_alert_days', 'snooze_days', 'liquidity_months',
            'loan_grace_days', 'debt_ratio_attention', 'debt_ratio_urgent']
            .forEach((key) => { thresholds[key] = Number(form.elements[key].value); });
          thresholds.min_level = form.elements.min_level.value;
          const alertFamilies = {};
          const checklistFamilies = {};
          $$('[data-family-alert]').forEach((input) => {
            alertFamilies[input.dataset.familyAlert] = input.checked;
          });
          $$('[data-family-checklist]').forEach((input) => {
            checklistFamilies[input.dataset.familyChecklist] = input.checked;
          });
          try {
            await api('/api/pilotage/reglages', {
              method: 'PUT', headers: { 'Content-Type': 'application/json' },
              body: JSON.stringify({
                thresholds, alert_families: alertFamilies,
                checklist_families: checklistFamilies,
              }),
            });
            ctx.showToast('Seuils et adoption enregistrés.');
            loadAlerts(); loadChecklist();
          } catch (error) { ctx.showToast(error.message, true); }
        });
      } catch (error) {
        if (!destroyed) box.innerHTML = `<p class="pilotage-note">${esc(error.message)}</p>`;
      }
    }

    loadAlerts();
    loadChecklist();
    loadCalendar();
    loadForecast();
    loadCommitments();
    loadSettings();

    return () => { destroyed = true; };
  }

  if (window.GestiModules) register();
  else document.addEventListener('DOMContentLoaded', register);
})();
