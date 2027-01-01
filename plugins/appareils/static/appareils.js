// Entretien maison, Entretien véhicule, Jardin, Appareils : vues
// intégrées au shell, jamais de page autonome. Le même script sert
// les quatre plugins : l'écran est construit depuis le schéma
// renvoyé par l'API (entités, champs, listes fermées), la prochaine
// échéance calculée et son explication viennent du noyau
// (plans_entretien.py). Démo lecture seule : écritures désactivées.
(function () {
  'use strict';

  function register() {
    if (!window.GestiModules || !window.GestiModules.register) return false;
    ['entretien_maison', 'entretien_vehicule', 'jardin', 'appareils'].forEach(id => {
      window.GestiModules.register(id, { mount });
    });
    return true;
  }

  function mount(root, ctx) {
    const api = ctx.api, esc = ctx.escapeHtml, money = ctx.money;
    const fmtDate = ctx.fmtDate, showToast = ctx.showToast;
    const readOnly = Boolean(ctx.readOnly);
    const ro = readOnly ? 'disabled title="Mode démo : lecture seule"' : '';
    const moduleId = root.querySelector('[data-plans-module]')
      .dataset.plansModule;
    const view = root.querySelector('[data-plans-root]');
    const tabsBar = root.querySelector('[data-plans-tabs]');
    let data = null, tab = 'apercu', disposed = false;
    let editing = null; // {entity, id|null}
    const openDetails = new Set();

    const $ = (sel, base) => (base || root).querySelector(sel);
    const $$ = (sel, base) => [...(base || root).querySelectorAll(sel)];

    const computedLabels = {
      prochaine_echeance: 'Prochaine échéance',
      statut_echeance: 'État',
    };
    function fieldLabel(entity, name) {
      if (computedLabels[name]) return computedLabels[name];
      const field = entity.fields.find(f => f.name === name);
      if (field) return field.label;
      const parent = entity.fields.find(
        f => name === f.name.replace(/_id$/, '_label'));
      return parent ? parent.label : name;
    }

    function cellValue(entity, row, name) {
      const field = entity.fields.find(f => f.name === name);
      let value = row[name];
      if (field && field.type === 'select') value = row[name + '_label'];
      if (field && field.type === 'bool') value = value ? 'Oui' : 'Non';
      if (value === '' || value === null || value === undefined || value === 0) {
        // Zéro encodé = non renseigné pour les champs facultatifs.
        if (field && !field.required) return '—';
        if (value === 0 && field && field.type === 'bool') return 'Non';
        if (!value) return '—';
      }
      if (name === 'prochaine_echeance') return esc(fmtDate(value));
      if (field && field.type === 'date') return esc(fmtDate(value));
      if (field && (field.type === 'number' || field.type === 'int')) {
        const moneyField = /cost|price|fee|value/.test(name);
        return moneyField ? money(value)
          : esc(Number(value).toLocaleString('fr-BE',
              { maximumFractionDigits: 3 }));
      }
      const text = String(value);
      if (/^https?:\/\//.test(text)) {
        return `<a href="${esc(text)}" target="_blank" rel="noopener">Ouvrir</a>`;
      }
      return esc(text);
    }

    function showTab(name) {
      tab = name;
      $$('[data-plans-tab]', tabsBar).forEach(button => {
        const active = button.dataset.plansTab === name;
        button.setAttribute('aria-selected', active ? 'true' : 'false');
        button.classList.toggle('button-primary', active);
      });
      render();
    }

    function buildTabs() {
      const tabs = [{ key: 'apercu', label: 'Aperçu' }]
        .concat((data.entities_order || Object.keys(data.entities)).map(
          key => ({ key, label: data.entities[key].plural })));
      tabsBar.innerHTML = tabs.map(t =>
        `<button type="button" role="tab" class="button pilotage-tab"
          data-plans-tab="${esc(t.key)}"
          aria-selected="${tab === t.key}">${esc(t.label)}</button>`).join('');
      $$('[data-plans-tab]', tabsBar).forEach(button => {
        button.addEventListener('click',
          () => showTab(button.dataset.plansTab));
      });
    }

    function renderApercu() {
      const summary = data.summary;
      const cards = summary.cards.map(card => `
        <div class="quotidien-card">
          <span>${esc(card.label)}</span>
          <strong>${esc(card.value)}</strong>
          <small>${esc(card.sub || '')}</small>
          <button type="button" class="button button-quiet module-small-button"
            data-plans-detail="${esc(card.key)}"
            aria-expanded="${openDetails.has(card.key)}">Détail du calcul</button>
          ${openDetails.has(card.key) ? `<div class="pilotage-explain">
            ${(card.explain || []).map(line => `<p>${esc(line)}</p>`).join('')}
          </div>` : ''}
        </div>`).join('');
      const upcoming = (summary.upcoming || []).map(item => `
        <li><strong>${esc(fmtDate(item.date))}</strong> — ${esc(item.title)}
          <br><small>${esc(item.detail || '')}</small></li>`).join('');
      view.innerHTML = `
        <section class="panel pilotage-panel">
          <div class="panel-heading"><div>
            <div class="section-kicker">CHIFFRES EXPLICABLES AU CLIC</div>
            <h2>${esc(data.label)} en un coup d'œil</h2>
          </div></div>
          ${cards ? `<div class="quotidien-cards">${cards}</div>`
            : '<p class="pilotage-note">Rien d\'encodé pour l\'instant.</p>'}
          ${(summary.notes || []).map(note =>
            `<p class="pilotage-note">${esc(note)}</p>`).join('')}
          <p class="pilotage-note">Les échéances ci-dessous alimentent le
            Pilotage (centre d'alertes et calendrier 60 jours) si la famille
            « ${esc(data.label)} » y est adoptée.</p>
        </section>
        <section class="panel pilotage-panel">
          <div class="panel-heading"><div>
            <div class="section-kicker">PROCHAINES ÉCHÉANCES · 90 JOURS</div>
            <h2>À ne pas manquer</h2>
          </div></div>
          ${upcoming ? `<ul class="quotidien-deadlines">${upcoming}</ul>`
            : '<p class="pilotage-note">Aucune échéance encodée dans les 90 prochains jours.</p>'}
        </section>`;
      $$('[data-plans-detail]').forEach(button => {
        button.addEventListener('click', () => {
          const key = button.dataset.plansDetail;
          if (openDetails.has(key)) openDetails.delete(key);
          else openDetails.add(key);
          render();
        });
      });
    }

    function renderEntity(key) {
      const entity = data.entities[key];
      const head = entity.columns.map(name =>
        `<th>${esc(fieldLabel(entity, name))}</th>`).join('');
      const rows = entity.rows.map(row => `
        <tr class="${row.archived ? 'pilotage-check-skipped' : ''}">
          ${entity.columns.map((name, index) => `<td>${index === 0
            ? `<strong>${cellValue(entity, row, name)}</strong>`
            : cellValue(entity, row, name)}${index === 0 && row.archived
            ? ' <span class="module-badge">archivé</span>' : ''}</td>`).join('')}
          <td class="align-right module-row-actions">
            ${key === 'plans' ? `<button type="button"
              class="button button-quiet module-small-button"
              data-plans-detail-plan="${row.id}"
              aria-expanded="${openDetails.has('plan-' + row.id)}">Détail</button>
            <button type="button"
              class="button button-quiet module-small-button"
              data-plans-done="${row.id}" ${ro}
              title="Consigner une réalisation faite aujourd'hui">Fait</button>` : ''}
            <button type="button" class="button button-quiet module-small-button"
              data-plans-edit="${row.id}" ${ro}>Modifier</button>
            <button type="button" class="button button-quiet module-small-button"
              data-plans-archive="${row.id}" data-archived="${row.archived ? 1 : 0}"
              ${ro}>${row.archived ? 'Désarchiver' : 'Archiver'}</button>
          </td>
        </tr>${key === 'plans' && openDetails.has('plan-' + row.id)
          ? `<tr><td colspan="${entity.columns.length + 1}">
              <div class="pilotage-explain">
              ${((row.echeance_detail || {}).explain || [])
                .map(line => `<p>${esc(line)}</p>`).join('')}
              <p>${row.realisations_count || 0} réalisation(s)
                consignée(s) dans l'historique.</p>
              </div></td></tr>` : ''}`).join('');
      view.innerHTML = `
        <section class="panel pilotage-panel">
          <div class="panel-heading"><div>
            <div class="section-kicker">${esc(data.label.toUpperCase())}</div>
            <h2>${esc(entity.plural)}</h2>
          </div><div class="module-heading-actions">
            <button type="button" class="button button-primary"
              data-plans-new ${ro}><span class="plus">+</span>${esc(entity.label)}</button>
          </div></div>
          ${readOnly ? '<p class="pilotage-note">Mode démo : données fictives, lecture seule, écritures désactivées.</p>' : ''}
          <div class="table-wrap"><table><thead><tr>${head}<th></th></tr></thead>
          <tbody>${rows || `<tr><td colspan="${entity.columns.length + 1}">
            Rien d'encodé pour l'instant : ajoutez le premier élément.</td></tr>`}
          </tbody></table></div>
        </section>`;
      const newButton = $('[data-plans-new]');
      if (newButton) newButton.addEventListener('click',
        () => openForm(key, null));
      $$('[data-plans-edit]').forEach(button => {
        button.addEventListener('click',
          () => openForm(key, Number(button.dataset.plansEdit)));
      });
      $$('[data-plans-detail-plan]').forEach(button => {
        button.addEventListener('click', () => {
          const key2 = 'plan-' + button.dataset.plansDetailPlan;
          if (openDetails.has(key2)) openDetails.delete(key2);
          else openDetails.add(key2);
          render();
        });
      });
      $$('[data-plans-done]').forEach(button => {
        button.addEventListener('click', async () => {
          try {
            await api(`/api/modules/${moduleId}/plans/`
              + `${button.dataset.plansDone}/fait`, {
              method: 'POST', headers: { 'Content-Type': 'application/json' },
              body: JSON.stringify({}),
            });
            showToast('Réalisation consignée : échéance recalculée.');
            await load();
          } catch (error) { showToast(error.message, true); }
        });
      });
      $$('[data-plans-archive]').forEach(button => {
        button.addEventListener('click', async () => {
          try {
            await api(`/api/modules/${moduleId}/${key}/`
              + `${button.dataset.plansArchive}/archive`, {
              method: 'POST', headers: { 'Content-Type': 'application/json' },
              body: JSON.stringify(
                { archived: button.dataset.archived !== '1' }),
            });
            showToast('Élément mis à jour.');
            await load();
          } catch (error) { showToast(error.message, true); }
        });
      });
    }

    function formFieldHtml(field, row) {
      const value = row ? row[field.name] : (field.default ?? '');
      const wide = field.wide ? ' field-wide' : '';
      const required = field.required ? ' required' : '';
      let control = '';
      if (field.type === 'select') {
        control = `<select name="${esc(field.name)}">${Object.entries(
          field.options || {}).map(([v, label]) =>
          `<option value="${esc(v)}" ${String(v) === String(value ?? '')
            ? 'selected' : ''}>${esc(label)}</option>`).join('')}</select>`;
      } else if (field.type === 'bool') {
        control = `<select name="${esc(field.name)}">
          <option value="1" ${value ? 'selected' : ''}>Oui</option>
          <option value="0" ${value ? '' : 'selected'}>Non</option></select>`;
      } else if (field.type === 'parent') {
        const parent = data.entities[field.entity];
        const options = (parent ? parent.rows : [])
          .filter(r => !r.archived || String(r.id) === String(value));
        control = `<select name="${esc(field.name)}">
          <option value="">— aucun —</option>${options.map(r =>
          `<option value="${r.id}" ${String(r.id) === String(value ?? '')
            ? 'selected' : ''}>${esc(r.label || ('#' + r.id))}</option>`
          ).join('')}</select>`;
      } else if (field.type === 'textarea') {
        control = `<textarea name="${esc(field.name)}" rows="2"
          maxlength="1000">${esc(value || '')}</textarea>`;
      } else if (field.type === 'date') {
        control = `<input name="${esc(field.name)}" type="date"
          value="${esc(value || '')}"${required}>`;
      } else if (field.type === 'number' || field.type === 'int') {
        control = `<input name="${esc(field.name)}" type="number" min="0"
          step="${field.type === 'int' ? '1' : 'any'}"
          value="${value ? esc(value) : ''}"${required}>`;
      } else {
        control = `<input name="${esc(field.name)}" maxlength="300"
          value="${esc(value || '')}"${required}
          ${field.placeholder
            ? `placeholder="${esc(field.placeholder)}"` : ''}>`;
      }
      return `<label class="field${wide}"><span>${esc(field.label)}</span>${control}</label>`;
    }

    function openForm(entityKey, id) {
      const entity = data.entities[entityKey];
      const row = id ? entity.rows.find(r => r.id === id) : null;
      editing = { entity: entityKey, id };
      const dialog = $('[data-plans-dialog]');
      $('[data-plans-dialog-title]').textContent =
        (id ? 'Modifier — ' : 'Nouveau — ') + entity.label;
      $('[data-plans-form-fields]').innerHTML =
        entity.fields.map(field => formFieldHtml(field, row)).join('');
      $('[data-plans-form-error]').textContent = '';
      if (typeof dialog.showModal === 'function') dialog.showModal();
      else dialog.setAttribute('open', '');
    }

    function closeForm() {
      const dialog = $('[data-plans-dialog]');
      if (dialog.open) dialog.close();
      editing = null;
    }
    $$('[data-plans-close]').forEach(button => {
      button.addEventListener('click', closeForm);
    });
    $('[data-plans-form]').addEventListener('submit', async event => {
      event.preventDefault();
      if (!editing) return;
      const form = event.target;
      const payload = {};
      new FormData(form).forEach((value, name) => { payload[name] = value; });
      try {
        await api(`/api/modules/${moduleId}/${editing.entity}`
          + (editing.id ? `/${editing.id}` : ''), {
          method: editing.id ? 'PUT' : 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(payload),
        });
        closeForm();
        showToast('Enregistré.');
        await load();
      } catch (error) {
        $('[data-plans-form-error]').textContent = error.message;
      }
    });

    function render() {
      if (!data || disposed) return;
      if (tab === 'apercu') renderApercu();
      else renderEntity(tab);
    }

    async function load() {
      try {
        data = await api(`/api/modules/${moduleId}`);
        if (disposed) return;
        buildTabs();
        showTab(tab);
      } catch (error) {
        view.innerHTML = `<section class="panel pilotage-panel">
          <p class="form-error" role="alert">${esc(error.message)}</p></section>`;
      }
    }
    load();
    return () => { disposed = true; };
  }

  if (!register()) {
    document.addEventListener('gestimenage:modules-ready', register,
      { once: true });
  }
})();
