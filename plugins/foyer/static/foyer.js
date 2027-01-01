// Foyer réel (Lot 4) : vue intégrée au shell, jamais de page autonome.
// Membres et rôles, dépenses partagées et remboursements, enfants et
// garde, animaux, inventaire. Démo lecture seule : écritures désactivées.
(function () {
  'use strict';

  function register() {
    if (!window.GestiModules || !window.GestiModules.register) return false;
    window.GestiModules.register('foyer', { mount });
    return true;
  }

  function mount(root, ctx) {
    const api = ctx.api, esc = ctx.escapeHtml, money = ctx.money;
    const fmtDate = ctx.fmtDate, showToast = ctx.showToast;
    const readOnly = Boolean(ctx.readOnly);
    const ro = readOnly ? 'disabled title="Mode démo : lecture seule"' : '';
    const view = root.querySelector('[data-foyer-root]') || root;
    let data = null, tab = 'apercu', disposed = false;
    let editingExpense = null, editingChild = null, editingItem = null;
    let balanceDetailKey = '', inventoryDetail = false;

    const $ = (sel, base) => (base || root).querySelector(sel);
    const $$ = (sel, base) => [...(base || root).querySelectorAll(sel)];

    function options(map, selected, emptyLabel) {
      let html = emptyLabel !== undefined
        ? `<option value="">${esc(emptyLabel)}</option>` : '';
      Object.entries(map || {}).forEach(([value, label]) => {
        html += `<option value="${esc(value)}" ${String(value) === String(selected || '') ? 'selected' : ''}>${esc(label)}</option>`;
      });
      return html;
    }
    function memberOptions(selected, emptyLabel) {
      let html = `<option value="">${esc(emptyLabel)}</option>`;
      (data.members || []).forEach(m => {
        html += `<option value="${m.id}" ${String(m.id) === String(selected || '') ? 'selected' : ''}>${esc(m.name)}</option>`;
      });
      return html;
    }
    function fillSelects() {
      const set = (sel, html) => { const el = $(sel); if (el) el.innerHTML = html; };
      set('[data-foyer-role-select]', options(data.roles));
      set('[data-foyer-presence-select]', options(data.presences));
      set('[data-foyer-participation-select]', options(data.participations));
      set('[data-foyer-payer-select]', memberOptions('', '— tiers ci-contre —'));
      set('[data-foyer-split-select]', options(data.split_modes, 'egal'));
      set('[data-foyer-from-select]', memberOptions('', '— tiers ci-contre —'));
      set('[data-foyer-to-select]', memberOptions('', '— tiers ci-contre —'));
      set('[data-foyer-method-select]',
        (data.reimbursement_methods || []).map(m => `<option>${esc(m)}</option>`).join(''));
      set('[data-foyer-child-member-select]', memberOptions('', 'Pas encore membre'));
      set('[data-foyer-garde-select]', options(data.garde_modes));
      set('[data-foyer-rythme-select]', options(data.garde_rythmes));
      set('[data-foyer-pension-select]', options(data.pension_directions));
      set('[data-foyer-category-select]',
        (data.inventory_categories || []).map(c => `<option>${esc(c)}</option>`).join(''));
      set('[data-foyer-condition-select]',
        (data.inventory_conditions || []).map(c => `<option>${esc(c)}</option>`).join(''));
      set('[data-foyer-owner-select]', memberOptions('', 'Foyer (commun)'));
    }

    function showTab(name) {
      tab = name;
      $$('[data-foyer-tab]').forEach(button => {
        const active = button.dataset.foyerTab === name;
        button.setAttribute('aria-selected', active ? 'true' : 'false');
        button.classList.toggle('button-primary', active);
      });
      render();
    }
    $$('[data-foyer-tab]').forEach(button => {
      button.addEventListener('click', () => showTab(button.dataset.foyerTab));
    });

    // ---- Aperçu ------------------------------------------------------
    function balanceRows(persons) {
      if (!persons.length) {
        return '<div class="empty-state module-empty-inline"><strong>Personne ne doit rien</strong><span>Encodez une dépense partagée pour voir les soldes.</span></div>';
      }
      return `<div class="table-wrap"><table><thead><tr><th>PERSONNE</th><th class="align-right">AVANCÉ</th><th class="align-right">PARTS DUES</th><th class="align-right">SOLDE</th><th></th></tr></thead><tbody>
        ${persons.map(p => `<tr>
          <td><strong>${esc(p.name)}</strong>${p.is_tiers ? ' <span class="module-badge">tiers</span>' : ''}</td>
          <td class="align-right">${money(p.advanced)}</td>
          <td class="align-right">${money(p.owed)}</td>
          <td class="align-right"><strong class="${p.balance > 0 ? 'pilotage-entree' : (p.balance < 0 ? 'pilotage-sortie' : '')}">${money(p.balance)}</strong><br><small>${p.balance > 0 ? 'on lui doit' : (p.balance < 0 ? 'il/elle doit' : 'à jour')}</small></td>
          <td class="align-right"><button type="button" class="button button-quiet module-small-button" data-foyer-balance-detail="${esc(p.key)}" aria-expanded="${balanceDetailKey === p.key}">Détail</button></td>
        </tr>${balanceDetailKey === p.key ? `<tr><td colspan="5">${balanceDetailHtml(p)}</td></tr>` : ''}`).join('')}
      </tbody></table></div>`;
    }
    function balanceDetailHtml(p) {
      const lines = (p.lines || []).map(line => `<tr>
        <td>${line.date ? esc(fmtDate(line.date)) : '—'}</td>
        <td><strong>${esc(line.label)}</strong><br><small>${esc(line.detail)}</small></td>
        <td class="align-right">${money(line.amount)}</td></tr>`).join('');
      return `<div class="pilotage-explain"><p><strong>Comment ce solde est calculé</strong> — ${esc(p.formula)}</p>
        <p>Avancé ${money(p.advanced)} − parts dues ${money(p.owed)} + remboursements versés ${money(p.reimbursed_out)} − remboursements reçus ${money(p.reimbursed_in)} = <strong>${money(p.balance)}</strong>.</p>
        <div class="table-wrap"><table><thead><tr><th>DATE</th><th>LIGNE</th><th class="align-right">EFFET</th></tr></thead><tbody>${lines || '<tr><td colspan="3">Aucune ligne.</td></tr>'}</tbody></table></div></div>`;
    }
    function settlementsHtml(settlements) {
      if (!settlements.length) return '';
      return `<div class="pilotage-explain"><p><strong>Règlement proposé</strong> — un minimum de virements pour solder tout le monde. Proposition seulement : encodez le remboursement réel une fois fait.</p>
        <ul>${settlements.map(s => `<li><strong>${esc(s.from_name)}</strong> → <strong>${esc(s.to_name)}</strong> : ${money(s.amount)}</li>`).join('')}</ul></div>`;
    }
    function renderApercu() {
      const s = data.summary, inv = s.inventory;
      const care = (s.next_care || []).map(c =>
        `<li>${esc(c.kind)} — ${esc(c.pet)} : ${esc(fmtDate(c.date))}</li>`).join('');
      const warranties = (s.next_warranties || []).map(w =>
        `<li>${esc(w.label)} : garantie jusqu'au ${esc(fmtDate(w.date))}</li>`).join('');
      view.innerHTML = `
        <section class="panel pilotage-panel">
          <div class="panel-heading"><div>
            <div class="section-kicker">QUI DOIT QUOI · EXPLICABLE AU CLIC</div>
            <h2>Soldes entre membres et tiers</h2>
          </div><span class="pilotage-badge">${s.members_count} membre(s) · ${s.declared_roles} rôle(s) déclaré(s)</span></div>
          <p class="pilotage-note">${esc(data.balances.formula)}</p>
          ${balanceRows(data.balances.persons)}
          ${settlementsHtml(data.balances.settlements)}
        </section>
        <section class="panel pilotage-panel">
          <div class="panel-heading"><div>
            <div class="section-kicker">LE FOYER EN UN COUP D'ŒIL</div>
            <h2>Enfants, animaux, inventaire</h2>
          </div></div>
          <div class="module-card-figures">
            <div><span>ENFANTS SUIVIS</span><strong>${s.children_count}</strong></div>
            <div><span>ANIMAUX</span><strong>${s.pets_count}</strong></div>
            <div><span>OBJETS INVENTORIÉS</span><strong>${inv.count}</strong></div>
            <div><span>VALEUR ACTUELLE ESTIMÉE</span><strong>${money(inv.current_total)}</strong>
              <button type="button" class="button button-quiet module-small-button" data-foyer-inventory-detail aria-expanded="${inventoryDetail}">Détail</button></div>
          </div>
          ${inventoryDetail ? `<div class="pilotage-explain"><p>${esc(inv.formula)}</p>
            <ul>${(inv.by_category || []).map(c => `<li>${esc(c.category)} : ${c.count} objet(s), ${money(c.current_value)}</li>`).join('') || '<li>Inventaire vide.</li>'}</ul>
            <p>Prix d'achat total encodé : ${money(inv.purchase_total)} · objets assurés : ${inv.insured_count}.</p></div>` : ''}
          ${care ? `<p class="pilotage-note"><strong>Soins animaux à venir</strong></p><ul>${care}</ul>` : ''}
          ${warranties ? `<p class="pilotage-note"><strong>Garanties à échéance</strong></p><ul>${warranties}</ul>` : ''}
        </section>`;
    }

    // ---- Membres & rôles ---------------------------------------------
    function renderMembres() {
      const droitsKeys = Object.keys(data.droits_labels || {});
      const matrix = `<div class="table-wrap"><table><thead><tr><th>RÔLE</th>${droitsKeys.map(k => `<th>${esc(data.droits_labels[k])}</th>`).join('')}</tr></thead><tbody>
        ${data.rights_matrix.map(r => `<tr><td><strong>${esc(r.label)}</strong><br><small>${esc(r.description)}</small></td>
          ${droitsKeys.map(k => `<td>${r.droits[k] ? 'Oui' : '—'}</td>`).join('')}</tr>`).join('')}
      </tbody></table></div>`;
      const rows = data.members.map(m => `<tr>
        <td><strong>${esc(m.name)}</strong><br><small>${esc(m.relationship || '')}${m.dependent ? ' · à charge' : ''}</small></td>
        <td>${esc(m.role_label)}${m.declared ? '' : ' <span class="module-badge">proposé</span>'}</td>
        <td>${esc(m.presence_label)}${m.presence_start || m.presence_end ? `<br><small>${m.presence_start ? esc(fmtDate(m.presence_start)) : '…'} → ${m.presence_end ? esc(fmtDate(m.presence_end)) : '…'}</small>` : ''}</td>
        <td>${esc(m.participation_label)}${m.participation_mode === 'fixe' && m.participation_amount ? `<br><small>${money(m.participation_amount)} / mois</small>` : ''}${m.participation_mode === 'pourcentage' && m.participation_percent ? `<br><small>${m.participation_percent} %</small>` : ''}</td>
        <td class="align-right"><button type="button" class="button button-quiet module-small-button" data-foyer-edit-role="${m.id}" ${ro}>Définir</button></td>
      </tr>`).join('');
      view.innerHTML = `
        <section class="panel pilotage-panel">
          <div class="panel-heading"><div>
            <div class="section-kicker">MEMBRES, PRÉSENCE, PARTICIPATION</div>
            <h2>Qui vit comment dans le foyer</h2>
          </div></div>
          <p class="pilotage-note">Rôle, statut de présence (résident, hébergé temporaire, rattaché vivant ailleurs, garde alternée…) et convention de participation, par membre. Un rôle « proposé » n'est pas encore déclaré : rien n'est écrit tant que vous n'avez pas tranché. Les fiches membres elles-mêmes restent dans Mon ménage.</p>
          <div class="table-wrap"><table><thead><tr><th>MEMBRE</th><th>RÔLE</th><th>PRÉSENCE</th><th>PARTICIPATION</th><th></th></tr></thead>
          <tbody>${rows || '<tr><td colspan="5">Aucun membre actif : ajoutez-en dans Mon ménage.</td></tr>'}</tbody></table></div>
        </section>
        <section class="panel pilotage-panel">
          <div class="panel-heading"><div>
            <div class="section-kicker">MODÈLE DE DROITS DÉCIDÉ</div>
            <h2>Ce que chaque rôle peut faire</h2>
          </div></div>
          ${matrix}
          <p class="pilotage-note">Application actuelle, dite honnêtement : dans ce module, un membre déclaré « lecture seule », « enfant » ou « invité temporaire » et identifié par son e-mail de connexion ne peut pas écrire. L'application du modèle à tous les écrans viendra avec les droits par membre complets ; le gestionnaire du compte garde toujours la main sur les rôles.</p>
        </section>`;
    }

    // ---- Dépenses partagées ------------------------------------------
    function renderPartages() {
      const expenses = data.expenses.map(e => `<tr class="${e.archived ? 'pilotage-check-skipped' : ''}">
        <td>${e.date ? esc(fmtDate(e.date)) : '—'}</td>
        <td><strong>${esc(e.label)}</strong>${e.archived ? ' <span class="module-badge">archivée</span>' : ''}<br>
          <small>${esc(e.category || 'Sans catégorie')} · ${esc(e.split_label)} · avancé par ${esc(e.payer_name)}</small><br>
          <small>${e.shares.map(s => `${esc(s.person_name)} : ${money(s.share_amount)}`).join(' · ')}</small></td>
        <td class="align-right"><strong>${money(e.amount)}</strong></td>
        <td class="align-right module-row-actions">
          <button type="button" class="button button-quiet module-small-button" data-foyer-edit-expense="${e.id}" ${ro}>Modifier</button>
          <button type="button" class="button button-quiet module-small-button" data-foyer-archive-expense="${e.id}" data-archived="${e.archived ? 1 : 0}" ${ro}>${e.archived ? 'Désarchiver' : 'Archiver'}</button>
        </td></tr>`).join('');
      const reimbursements = data.reimbursements.map(r => `<tr class="${r.archived ? 'pilotage-check-skipped' : ''}">
        <td>${r.date ? esc(fmtDate(r.date)) : '—'}</td>
        <td><strong>${esc(r.from_name)} → ${esc(r.to_name)}</strong>${r.archived ? ' <span class="module-badge">archivé</span>' : ''}<br><small>${esc(r.method)}${r.notes ? ' · ' + esc(r.notes) : ''}</small></td>
        <td class="align-right"><strong>${money(r.amount)}</strong></td>
        <td class="align-right"><button type="button" class="button button-quiet module-small-button" data-foyer-archive-reimbursement="${r.id}" data-archived="${r.archived ? 1 : 0}" ${ro}>${r.archived ? 'Désarchiver' : 'Archiver'}</button></td>
      </tr>`).join('');
      view.innerHTML = `
        <section class="panel pilotage-panel">
          <div class="panel-heading"><div>
            <div class="section-kicker">QUI DOIT QUOI · EXPLICABLE AU CLIC</div>
            <h2>Soldes et règlement proposé</h2>
          </div><div class="module-heading-actions">
            <button type="button" class="button button-quiet" data-foyer-new-reimbursement ${ro}>+ Remboursement</button>
            <button type="button" class="button button-primary" data-foyer-new-expense ${ro}><span class="plus">+</span>Dépense partagée</button>
          </div></div>
          <p class="pilotage-note">${esc(data.balances.formula)} Les éléments archivés sortent des soldes, sans être supprimés.</p>
          ${balanceRows(data.balances.persons)}
          ${settlementsHtml(data.balances.settlements)}
        </section>
        <section class="panel pilotage-panel">
          <div class="panel-heading"><div>
            <div class="section-kicker">DÉPENSES PARTAGÉES</div><h2>Avances et parts dues</h2>
          </div></div>
          <div class="table-wrap"><table><thead><tr><th>DATE</th><th>DÉPENSE</th><th class="align-right">MONTANT</th><th></th></tr></thead>
          <tbody>${expenses || '<tr><td colspan="4">Aucune dépense partagée encodée.</td></tr>'}</tbody></table></div>
        </section>
        <section class="panel pilotage-panel">
          <div class="panel-heading"><div>
            <div class="section-kicker">REMBOURSEMENTS</div><h2>Ce qui a été réglé</h2>
          </div></div>
          <div class="table-wrap"><table><thead><tr><th>DATE</th><th>REMBOURSEMENT</th><th class="align-right">MONTANT</th><th></th></tr></thead>
          <tbody>${reimbursements || '<tr><td colspan="4">Aucun remboursement encodé.</td></tr>'}</tbody></table></div>
        </section>`;
    }

    // ---- Enfants & garde ---------------------------------------------
    function renderEnfants() {
      const cards = data.children.map(c => `<article class="module-card ${c.archived ? 'pilotage-check-skipped' : ''}">
        <div class="module-card-head"><span class="module-badge">${esc(c.garde_label)}</span>
        ${c.archived ? '<span class="module-badge">archivée</span>' : ''}</div>
        <h2>${esc(c.name)}</h2>
        <p class="module-card-meta">${esc([c.school, c.rythme_label].filter(Boolean).join(' · ') || 'Rythme non précisé')}</p>
        <div class="module-card-figures">
          <div><span>AUTRE PARENT</span><strong>${esc(c.other_parent_name || '—')}</strong></div>
          <div><span>PENSION ALIMENTAIRE</span><strong>${c.pension_direction === 'aucune' ? '—' : money(c.pension_amount)}</strong>
            <small>${c.pension_direction === 'aucune' ? 'aucune' : esc(c.pension_label) + ' · le ' + c.pension_day}</small></div>
          <div><span>PROCHAINE RÉVISION</span><strong>${c.next_review_date ? esc(fmtDate(c.next_review_date)) : '—'}</strong></div>
        </div>
        ${c.frais_partages ? `<p class="module-card-note">${esc(c.frais_partages)}</p>` : ''}
        <div class="module-card-actions">
          <button type="button" class="button button-quiet module-small-button" data-foyer-edit-child="${c.id}" ${ro}>Modifier</button>
          <button type="button" class="button button-quiet module-small-button" data-foyer-archive-child="${c.id}" data-archived="${c.archived ? 1 : 0}" ${ro}>${c.archived ? 'Désarchiver' : 'Archiver'}</button>
        </div></article>`).join('');
      view.innerHTML = `
        <section class="panel pilotage-panel">
          <div class="panel-heading"><div>
            <div class="section-kicker">ENFANTS &amp; GARDE · CONSTAT SOBRE</div>
            <h2>Rythmes, autre parent, pension alimentaire</h2>
          </div><button type="button" class="button button-primary" data-foyer-new-child ${ro}><span class="plus">+</span>Fiche enfant</button></div>
          <p class="pilotage-note">Mode et rythme de garde informatifs, pension alimentaire typée : les échéances alimentent le Pilotage si la famille « Foyer réel » y est adoptée. Aucune conclusion juridique, aucun arbitrage.</p>
          <div class="module-card-grid">${cards || '<div class="empty-state module-empty-inline"><strong>Aucune fiche enfant</strong><span>Ajoutez un enfant, son rythme de garde et la pension éventuelle.</span></div>'}</div>
        </section>`;
    }

    // ---- Animaux ------------------------------------------------------
    function renderAnimaux() {
      const cards = data.pets.map(p => `<article class="module-card">
        <div class="module-card-head"><span class="module-badge">${esc(p.species)}</span>
        ${p.care.declared ? '' : '<span class="module-badge">suivi à compléter</span>'}</div>
        <h2>${esc(p.name)}</h2>
        <p class="module-card-meta">${esc([p.breed, p.member_name].filter(Boolean).join(' · '))}</p>
        <div class="module-card-figures">
          <div><span>VÉTÉRINAIRE</span><strong>${esc(p.care.vet_name || '—')}</strong></div>
          <div><span>PROCHAIN VACCIN</span><strong>${p.care.next_vaccine_date ? esc(fmtDate(p.care.next_vaccine_date)) : '—'}</strong></div>
          <div><span>PROCHAIN RENDEZ-VOUS</span><strong>${p.care.next_vet_date ? esc(fmtDate(p.care.next_vet_date)) : '—'}</strong></div>
          <div><span>PUCE</span><strong>${esc(p.care.chip_number || '—')}</strong></div>
        </div>
        ${p.care.food_notes ? `<p class="module-card-note">${esc(p.care.food_notes)}</p>` : ''}
        <div class="module-card-actions">
          <button type="button" class="button button-quiet module-small-button" data-foyer-edit-pet="${p.id}" ${ro}>Suivi de soins</button>
        </div></article>`).join('');
      view.innerHTML = `
        <section class="panel pilotage-panel">
          <div class="panel-heading"><div>
            <div class="section-kicker">ANIMAUX · SUIVI DE SOINS</div>
            <h2>Vétérinaire, vaccins, puce, assurance</h2>
          </div></div>
          <p class="pilotage-note">Les fiches animaux vivent dans Mon ménage ; ici, le suivi de soins et ses échéances vers le Pilotage.</p>
          <div class="module-card-grid">${cards || '<div class="empty-state module-empty-inline"><strong>Aucun animal encodé</strong><span>Ajoutez vos animaux dans Mon ménage, leur suivi apparaîtra ici.</span></div>'}</div>
        </section>`;
    }

    // ---- Inventaire ---------------------------------------------------
    function renderInventaire() {
      const totals = data.inventory_totals;
      const rows = data.inventory.map(i => `<tr class="${i.archived ? 'pilotage-check-skipped' : ''}">
        <td><strong>${esc(i.label)}</strong>${i.archived ? ' <span class="module-badge">archivé</span>' : ''}<br>
          <small>${esc([i.category, i.room, i.owner_name].filter(Boolean).join(' · '))}${i.serial_number ? ' · n° ' + esc(i.serial_number) : ''}</small></td>
        <td>${esc(i.condition)}${i.insured ? '<br><small>assuré</small>' : ''}</td>
        <td>${i.warranty_until ? esc(fmtDate(i.warranty_until)) : '—'}</td>
        <td class="align-right">${money(i.purchase_value)}<br><small>achat</small></td>
        <td class="align-right"><strong>${money(i.current_value)}</strong></td>
        <td class="align-right module-row-actions">
          <button type="button" class="button button-quiet module-small-button" data-foyer-edit-item="${i.id}" ${ro}>Modifier</button>
          <button type="button" class="button button-quiet module-small-button" data-foyer-archive-item="${i.id}" data-archived="${i.archived ? 1 : 0}" ${ro}>${i.archived ? 'Désarchiver' : 'Archiver'}</button>
        </td></tr>`).join('');
      view.innerHTML = `
        <section class="panel pilotage-panel">
          <div class="panel-heading"><div>
            <div class="section-kicker">INVENTAIRE DU FOYER · EXPLICABLE AU CLIC</div>
            <h2>Objets, valeurs et garanties</h2>
          </div><button type="button" class="button button-primary" data-foyer-new-item ${ro}><span class="plus">+</span>Objet</button></div>
          <div class="module-card-figures">
            <div><span>OBJETS</span><strong>${totals.count}</strong></div>
            <div><span>PRIX D'ACHAT TOTAL</span><strong>${money(totals.purchase_total)}</strong></div>
            <div><span>VALEUR ACTUELLE ESTIMÉE</span><strong>${money(totals.current_total)}</strong>
              <button type="button" class="button button-quiet module-small-button" data-foyer-inventory-detail aria-expanded="${inventoryDetail}">Détail</button></div>
            <div><span>OBJETS ASSURÉS</span><strong>${totals.insured_count}</strong></div>
          </div>
          ${inventoryDetail ? `<div class="pilotage-explain"><p>${esc(totals.formula)}</p>
            <ul>${(totals.by_category || []).map(c => `<li>${esc(c.category)} : ${c.count} objet(s), ${money(c.current_value)}</li>`).join('') || '<li>Inventaire vide.</li>'}</ul></div>` : ''}
          <p class="pilotage-note">Utile pour l'assurance, la garantie et la transmission. Les fins de garantie alimentent le Pilotage si la famille « Foyer réel » y est adoptée.</p>
          <div class="table-wrap"><table><thead><tr><th>OBJET</th><th>ÉTAT</th><th>GARANTIE JUSQU'AU</th><th class="align-right">ACHAT</th><th class="align-right">VALEUR</th><th></th></tr></thead>
          <tbody>${rows || '<tr><td colspan="6">Inventaire vide : ajoutez les objets de valeur ou à garantie.</td></tr>'}</tbody></table></div>
        </section>`;
    }

    function render() {
      if (!data) return;
      ({ apercu: renderApercu, membres: renderMembres,
         partages: renderPartages, enfants: renderEnfants,
         animaux: renderAnimaux, inventaire: renderInventaire }[tab]
        || renderApercu)();
      bindView();
    }

    // ---- Dialogues ----------------------------------------------------
    function openDialog(sel) {
      const dialog = $(sel);
      if (dialog && typeof dialog.showModal === 'function') dialog.showModal();
    }
    function closeDialogs() {
      $$('dialog').forEach(d => { if (d.open) d.close(); });
    }
    $$('[data-foyer-close]').forEach(b =>
      b.addEventListener('click', closeDialogs));

    function formData(form) {
      const out = {};
      new FormData(form).forEach((value, key) => { out[key] = value; });
      return out;
    }
    async function submit(form, errorSel, run) {
      const error = $(errorSel);
      if (error) error.textContent = '';
      try {
        await run(formData(form));
        closeDialogs();
        await load();
      } catch (err) {
        if (error) error.textContent = err.message;
        else showToast(err.message, true);
      }
    }
    const post = (url, body, method) => api(url, {
      method: method || 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    });

    function participantsHtml(expense) {
      const shares = {};
      (expense ? expense.shares : []).forEach(s => {
        if (s.member_id) shares[s.member_id] = s;
      });
      return data.members.map(m => {
        const share = shares[m.id];
        const value = share
          ? (expense.split_mode === 'parts' ? share.weight
            : expense.split_mode === 'pourcentage' ? share.percent
            : expense.split_mode === 'montants' ? share.share_amount : '')
          : '';
        return `<label class="foyer-participant">
          <input type="checkbox" data-foyer-participant="${m.id}" ${share || !expense ? 'checked' : ''}>
          <span>${esc(m.name)}</span>
          <input type="number" min="0" step="0.01" data-foyer-participant-value="${m.id}"
                 value="${value}" placeholder="parts / % / €" aria-label="Part de ${esc(m.name)}">
        </label>`;
      }).join('');
    }

    function bindView() {
      $$('[data-foyer-balance-detail]', view).forEach(b =>
        b.addEventListener('click', () => {
          balanceDetailKey = balanceDetailKey === b.dataset.foyerBalanceDetail
            ? '' : b.dataset.foyerBalanceDetail;
          render();
        }));
      $$('[data-foyer-inventory-detail]', view).forEach(b =>
        b.addEventListener('click', () => {
          inventoryDetail = !inventoryDetail; render();
        }));
      const on = (sel, fn) => $$(sel, view).forEach(b =>
        b.addEventListener('click', () => fn(b)));
      on('[data-foyer-edit-role]', b => {
        const m = data.members.find(x => String(x.id) === b.dataset.foyerEditRole);
        const form = $('[data-foyer-role-form]');
        form.reset();
        $('[data-foyer-role-title]').textContent = `Rôle — ${m.name}`;
        form.member_id.value = m.id;
        form.role.value = m.role;
        form.presence.value = m.presence;
        form.presence_start.value = m.presence_start || '';
        form.presence_end.value = m.presence_end || '';
        form.participation_mode.value = m.participation_mode;
        form.participation_amount.value = m.participation_amount || '';
        form.participation_percent.value = m.participation_percent || '';
        form.notes.value = m.role_notes || '';
        openDialog('[data-foyer-role-dialog]');
      });
      on('[data-foyer-new-expense]', () => openExpense(null));
      on('[data-foyer-edit-expense]', b => openExpense(
        data.expenses.find(x => String(x.id) === b.dataset.foyerEditExpense)));
      on('[data-foyer-archive-expense]', b => archive(
        `/api/modules/foyer/expenses/${b.dataset.foyerArchiveExpense}/archive`,
        b.dataset.archived !== '1'));
      on('[data-foyer-new-reimbursement]', () => {
        $('[data-foyer-reimbursement-form]').reset();
        openDialog('[data-foyer-reimbursement-dialog]');
      });
      on('[data-foyer-archive-reimbursement]', b => archive(
        `/api/modules/foyer/reimbursements/${b.dataset.foyerArchiveReimbursement}/archive`,
        b.dataset.archived !== '1'));
      on('[data-foyer-new-child]', () => openChild(null));
      on('[data-foyer-edit-child]', b => openChild(
        data.children.find(x => String(x.id) === b.dataset.foyerEditChild)));
      on('[data-foyer-archive-child]', b => archive(
        `/api/modules/foyer/children/${b.dataset.foyerArchiveChild}/archive`,
        b.dataset.archived !== '1'));
      on('[data-foyer-edit-pet]', b => {
        const p = data.pets.find(x => String(x.id) === b.dataset.foyerEditPet);
        const form = $('[data-foyer-pet-form]');
        form.reset();
        $('[data-foyer-pet-title]').textContent =
          `Suivi de soins — ${p.name} (${p.species})`;
        form.pet_id.value = p.id;
        form.vet_name.value = p.care.vet_name || '';
        form.chip_number.value = p.care.chip_number || '';
        form.next_vaccine_date.value = p.care.next_vaccine_date || '';
        form.next_vet_date.value = p.care.next_vet_date || '';
        form.insurance_ref.value = p.care.insurance_ref || '';
        form.sterilized.value = p.care.sterilized ? '1' : '0';
        form.food_notes.value = p.care.food_notes || '';
        form.notes.value = p.care.notes || '';
        openDialog('[data-foyer-pet-dialog]');
      });
      on('[data-foyer-new-item]', () => openItem(null));
      on('[data-foyer-edit-item]', b => openItem(
        data.inventory.find(x => String(x.id) === b.dataset.foyerEditItem)));
      on('[data-foyer-archive-item]', b => archive(
        `/api/modules/foyer/inventory/${b.dataset.foyerArchiveItem}/archive`,
        b.dataset.archived !== '1'));
    }

    async function archive(url, archived) {
      try {
        await post(url, { archived });
        showToast(archived ? 'Archivé : sorti des soldes et totaux, '
          + 'sans suppression.' : 'Désarchivé.');
        await load();
      } catch (err) { showToast(err.message, true); }
    }

    function openExpense(expense) {
      editingExpense = expense || null;
      const form = $('[data-foyer-expense-form]');
      form.reset();
      $('[data-foyer-expense-title]').textContent = expense
        ? 'Modifier la dépense partagée' : 'Nouvelle dépense partagée';
      if (expense) {
        form.label.value = expense.label;
        form.date.value = expense.date || '';
        form.amount.value = expense.amount;
        form.payer.value = expense.payer_member_id || '';
        form.payer_name.value = expense.payer_member_id
          ? '' : expense.payer_name;
        form.category.value = expense.category || '';
        form.split_mode.value = expense.split_mode;
        form.notes.value = expense.notes || '';
        const tiers = expense.shares.find(s => !s.member_id);
        if (tiers) {
          form.tiers_name.value = tiers.person_name;
          form.tiers_value.value = expense.split_mode === 'parts'
            ? tiers.weight : expense.split_mode === 'pourcentage'
            ? tiers.percent : expense.split_mode === 'montants'
            ? tiers.share_amount : '';
        }
      }
      $('[data-foyer-participants]').innerHTML = participantsHtml(expense);
      openDialog('[data-foyer-expense-dialog]');
    }
    function openChild(child) {
      editingChild = child || null;
      const form = $('[data-foyer-child-form]');
      form.reset();
      $('[data-foyer-child-title]').textContent = child
        ? `Fiche enfant — ${child.name}` : 'Nouvelle fiche enfant';
      if (child) {
        form.member_id.value = child.member_id || '';
        form.name.value = child.name;
        form.birth_date.value = child.birth_date || '';
        form.school.value = child.school || '';
        form.garde_mode.value = child.garde_mode;
        form.garde_rythme.value = child.garde_rythme || '';
        form.other_parent_name.value = child.other_parent_name || '';
        form.next_review_date.value = child.next_review_date || '';
        form.pension_direction.value = child.pension_direction;
        form.pension_amount.value = child.pension_amount || '';
        form.pension_day.value = child.pension_day || 1;
        form.frais_partages.value = child.frais_partages || '';
        form.notes.value = child.notes || '';
      }
      openDialog('[data-foyer-child-dialog]');
    }
    function openItem(item) {
      editingItem = item || null;
      const form = $('[data-foyer-inventory-form]');
      form.reset();
      $('[data-foyer-inventory-title]').textContent = item
        ? `Objet — ${item.label}` : "Nouvel objet d'inventaire";
      if (item) {
        form.label.value = item.label;
        form.category.value = item.category;
        form.room.value = item.room || '';
        form.owner_member_id.value = item.owner_member_id || '';
        form.purchase_date.value = item.purchase_date || '';
        form.purchase_value.value = item.purchase_value || '';
        form.current_value.value = item.current_value || '';
        form.serial_number.value = item.serial_number || '';
        form.warranty_until.value = item.warranty_until || '';
        form.condition.value = item.condition;
        form.insured.value = item.insured ? '1' : '0';
        form.notes.value = item.notes || '';
      }
      openDialog('[data-foyer-inventory-dialog]');
    }

    // ---- Soumissions ---------------------------------------------------
    $('[data-foyer-role-form]').addEventListener('submit', event => {
      event.preventDefault();
      submit(event.target, '[data-foyer-role-error]', async values => {
        await post('/api/modules/foyer/roles', values);
        showToast('Rôle enregistré.');
      });
    });
    $('[data-foyer-expense-form]').addEventListener('submit', event => {
      event.preventDefault();
      const form = event.target;
      submit(form, '[data-foyer-expense-error]', async values => {
        const participants = [];
        $$('[data-foyer-participant]', form).forEach(box => {
          if (!box.checked) return;
          const value = $(`[data-foyer-participant-value="${box.dataset.foyerParticipant}"]`, form).value;
          participants.push({ member_id: Number(box.dataset.foyerParticipant),
            weight: value, percent: value, amount: value });
        });
        if (values.tiers_name) {
          participants.push({ name: values.tiers_name,
            weight: values.tiers_value, percent: values.tiers_value,
            amount: values.tiers_value });
        }
        const body = {
          label: values.label, date: values.date, amount: values.amount,
          payer_member_id: values.payer || null,
          payer_name: values.payer ? '' : values.payer_name,
          category: values.category, split_mode: values.split_mode,
          notes: values.notes, participants,
        };
        if (editingExpense) {
          await post(`/api/modules/foyer/expenses/${editingExpense.id}`,
                     body, 'PUT');
        } else {
          await post('/api/modules/foyer/expenses', body);
        }
        showToast('Dépense partagée enregistrée, soldes recalculés.');
      });
    });
    $('[data-foyer-reimbursement-form]').addEventListener('submit', event => {
      event.preventDefault();
      submit(event.target, '[data-foyer-reimbursement-error]', async values => {
        await post('/api/modules/foyer/reimbursements', {
          from_member_id: values.from_member || null,
          from_name: values.from_member ? '' : values.from_name,
          to_member_id: values.to_member || null,
          to_name: values.to_member ? '' : values.to_name,
          date: values.date, amount: values.amount,
          method: values.method, notes: values.notes,
        });
        showToast('Remboursement enregistré, soldes recalculés.');
      });
    });
    $('[data-foyer-child-form]').addEventListener('submit', event => {
      event.preventDefault();
      submit(event.target, '[data-foyer-child-error]', async values => {
        values.member_id = values.member_id || null;
        if (editingChild) {
          await post(`/api/modules/foyer/children/${editingChild.id}`,
                     values, 'PUT');
        } else {
          await post('/api/modules/foyer/children', values);
        }
        showToast('Fiche enfant enregistrée.');
      });
    });
    $('[data-foyer-pet-form]').addEventListener('submit', event => {
      event.preventDefault();
      submit(event.target, '[data-foyer-pet-error]', async values => {
        values.sterilized = values.sterilized === '1';
        await post(`/api/modules/foyer/pets/${values.pet_id}/care`,
                   values, 'PUT');
        showToast('Suivi de soins enregistré.');
      });
    });
    $('[data-foyer-inventory-form]').addEventListener('submit', event => {
      event.preventDefault();
      submit(event.target, '[data-foyer-inventory-error]', async values => {
        values.owner_member_id = values.owner_member_id || null;
        values.insured = values.insured === '1';
        if (editingItem) {
          await post(`/api/modules/foyer/inventory/${editingItem.id}`,
                     values, 'PUT');
        } else {
          await post('/api/modules/foyer/inventory', values);
        }
        showToast("Objet d'inventaire enregistré.");
      });
    });

    async function load() {
      try {
        data = await api('/api/modules/foyer');
        if (disposed) return;
        fillSelects();
        render();
      } catch (err) {
        if (!disposed) {
          view.innerHTML = `<section class="panel"><div class="empty-state">
            <strong>Foyer réel indisponible</strong><span>${esc(err.message)}</span>
          </div></section>`;
        }
      }
    }
    const initial = String(ctx.subroute || '').split('/')[0];
    tab = ['apercu', 'membres', 'partages', 'enfants', 'animaux',
           'inventaire'].includes(initial) ? initial : 'apercu';
    $$('[data-foyer-tab]').forEach(button => {
      const active = button.dataset.foyerTab === tab;
      button.setAttribute('aria-selected', active ? 'true' : 'false');
      button.classList.toggle('button-primary', active);
    });
    load();
    return () => { disposed = true; };
  }

  if (!register()) {
    document.addEventListener('gestimenage:modules-ready', register,
                              { once: true });
  }
})();
