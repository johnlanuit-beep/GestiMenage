// Documents : registre transversal + fichiers chiffrés au repos,
// vue intégrée au shell, jamais de page autonome. Démo fictive en
// lecture seule : écritures, dépôt et téléchargement désactivés.
(function () {
  'use strict';

  function register() {
    if (!window.GestiModules || !window.GestiModules.register) return false;
    window.GestiModules.register('documents', { mount });
    return true;
  }

  function mount(root, ctx) {
    const api = ctx.api, esc = ctx.escapeHtml, fmtDate = ctx.fmtDate;
    const showToast = ctx.showToast;
    const readOnly = Boolean(ctx.readOnly);
    const ro = readOnly ? 'disabled title="Mode démo : lecture seule"' : '';
    const view = root.querySelector('[data-documents-root]');
    const dialog = root.querySelector('[data-documents-dialog]');
    const form = root.querySelector('[data-documents-form]');
    const fieldsBox = root.querySelector('[data-documents-form-fields]');
    const errorBox = root.querySelector('[data-documents-form-error]');
    let data = null, editing = null, disposed = false;
    let filter = { q: '', type: '', archived: false };
    const openExplain = new Set();

    const $ = (sel, base) => (base || root).querySelector(sel);
    const $$ = (sel, base) => [...(base || root).querySelectorAll(sel)];
    const fmtBytes = n => {
      n = Number(n || 0);
      if (n >= 1024 * 1024) return (n / 1048576).toFixed(1).replace('.', ',') + ' Mo';
      if (n >= 1024) return Math.round(n / 1024) + ' Ko';
      return n + ' o';
    };
    const dateOr = v => (v ? esc(fmtDate(v)) : '—');

    async function load() {
      data = await api('/api/modules/documents');
      if (!disposed) render();
    }

    function expiryBadge(item) {
      if (!item.expiry_date) return '';
      const today = new Date().toISOString().slice(0, 10);
      const horizon = new Date(Date.now() + 90 * 864e5).toISOString().slice(0, 10);
      if (item.expiry_date < today) return ' <span class="badge badge-danger">expiré</span>';
      if (item.expiry_date <= horizon) return ' <span class="badge badge-warning">expire sous 90 j</span>';
      return '';
    }

    function render() {
      const s = data.summary, key = data.key_status || {};
      const cards = [
        ['Documents au registre', s.total,
         `${s.with_file} avec fichier chiffré · ${s.register_only} registre seul`],
        ['Expirations', s.expiring_90d + ' sous 90 jours',
         s.expired ? `${s.expired} déjà expiré(s)` : 'aucun expiré'],
        ['Espace chiffré', fmtBytes(s.used_bytes),
         `quota ${fmtBytes(s.quota_bytes)} · ${fmtBytes(s.max_file_bytes)} max par fichier`],
        ['Chiffrement', s.crypto_available || data.demo_mode ? 'AES-256-GCM' : 'indisponible',
         data.demo_mode ? 'démo fictive : aucun fichier'
           : key.available ? `clé du foyer (${esc(key.source)}, empreinte ${esc(key.fingerprint)})`
           : 'clé indisponible : dépôt refusé'],
      ].map(([label, value, sub]) => `
        <div class="quotidien-card"><span>${esc(label)}</span>
          <strong>${esc(value)}</strong><small>${sub}</small></div>`).join('');

      const items = data.documents.filter(item => {
        if (!filter.archived && item.archived_at) return false;
        if (filter.type && item.doc_type !== filter.type) return false;
        if (filter.q) {
          const hay = [item.title, item.reference, item.location,
            item.summary, item.doc_type,
            ...item.links.map(l => l.entity_label)].join(' ').toLowerCase();
          if (!hay.includes(filter.q.toLowerCase())) return false;
        }
        return true;
      });

      const rows = items.map(item => `
        <tr>
          <td><strong>${esc(item.title)}</strong>${item.demo_fictif ? ' <span class="badge">fictif</span>' : ''}${expiryBadge(item)}
            <br><small>${esc(item.doc_type)}${item.reference ? ' · ' + esc(item.reference) : ''}</small>
            ${item.summary ? `<br><small>${esc(item.summary)}</small>` : ''}</td>
          <td>${item.links.length ? item.links.map(l =>
              `${esc(l.entity_type_label)} : ${esc(l.entity_label)}${l.entity_missing ? ' (fiche supprimée)' : ''}`
            ).join('<br>') : '—'}</td>
          <td>${dateOr(item.doc_date)}<br><small>expire : ${dateOr(item.expiry_date)}</small></td>
          <td>${item.file
              ? `🔒 ${esc(item.file.filename)}<br><small>${fmtBytes(item.file.size_bytes)} · v${item.file.version} · chiffré</small>`
              : `Registre seul${item.location ? `<br><small>${esc(item.location)}</small>` : ''}`}</td>
          <td>${item.visibility === 'gestionnaire' ? 'Gestionnaire' : 'Foyer'}${item.informed_person ? `<br><small>sait : ${esc(item.informed_person)}</small>` : ''}</td>
          <td class="module-actions">
            ${item.file && !readOnly ? `<a class="button button-quiet module-small-button" href="/api/modules/documents/${item.id}/file">Télécharger</a>` : ''}
            <button type="button" class="button button-quiet module-small-button" data-doc-edit="${item.id}" ${ro}>Modifier</button>
            <button type="button" class="button button-quiet module-small-button" data-doc-archive="${item.id}" ${ro}>${item.archived_at ? 'Désarchiver' : 'Archiver'}</button>
            <button type="button" class="button button-quiet module-small-button" data-doc-delete="${item.id}" ${ro}>Effacer</button>
          </td>
        </tr>`).join('');

      view.innerHTML = `
        ${data.demo_mode ? `<section class="panel pilotage-panel"><p><strong>Démo fictive, lecture seule.</strong>
          Ces documents sont inventés : aucun fichier n'est hébergé ni téléchargeable ici.</p></section>` : ''}
        ${!data.demo_mode && key.error ? `<section class="panel pilotage-panel"><p role="alert"><strong>Clé documents :</strong> ${esc(key.error)}</p></section>` : ''}
        <section class="panel pilotage-panel">
          <div class="panel-heading"><div>
            <div class="section-kicker">REGISTRE &amp; COFFRE</div>
            <h2>Documents en un coup d'œil</h2></div>
            <div>
              <button type="button" class="button button-quiet" data-doc-explain="cle" aria-expanded="${openExplain.has('cle')}">La clé, en clair</button>
              <button type="button" class="button button-quiet" data-doc-export ${ro}>Exporter (ZIP déchiffré)</button>
              <button type="button" class="button button-primary" data-doc-new ${ro}>Nouveau document</button>
            </div></div>
          <div class="quotidien-cards">${cards}</div>
          ${openExplain.has('cle') ? `<div class="pilotage-explain">
            <p><strong>Comment c'est chiffré.</strong> Chaque fichier reçoit sa propre clé aléatoire,
            chiffrée par la clé du foyer (AES-256-GCM). Le fichier chiffré vit dans la base
            (vos sauvegardes l'emportent) ; la clé du foyer vit <em>hors</em> de la base
            (variable d'environnement ou fichier protégé à côté de la base), jamais dans
            l'export ni le journal. Une copie de la seule base ne livre donc aucun contenu.</p>
            <p><strong>Limite à connaître.</strong> Clé et base sur le même NAS ne protègent pas
            d'un vol du NAS entier. L'alternative « phrase de passe du foyer » protégerait
            davantage, au prix d'un déverrouillage et d'un risque de perte définitive si elle
            est oubliée : le modèle en enveloppe permet cette migration sans rechiffrer les
            fichiers. Décision et options : <code>docs/DOCUMENTS-CHIFFRES.md</code>.</p>
            <p><strong>Sauvegarde de la clé.</strong> Sans la clé d'origine, les fichiers sont
            illisibles — c'est le but. Conservez-en une copie hors du NAS (gestionnaire de
            mots de passe), séparée des sauvegardes de la base.</p>
            <p><strong>Limites v1.</strong> ${fmtBytes(s.max_file_bytes)} par fichier, types fermés
            vérifiés par signature (PDF, JPEG, PNG, WebP, texte, DOCX, XLSX, ODT), pas
            d'antivirus, pas d'aperçu en ligne (téléchargement en pièce jointe), un fichier
            par document (remplacement versionné, ancien effacé), droits par membre pas
            encore fins (foyer / gestionnaire). L'effacement est définitif dans l'application ;
            les sauvegardes antérieures gardent leur copie jusqu'à rotation.</p>
          </div>` : ''}
        </section>
        <section class="panel pilotage-panel">
          <div class="panel-heading"><div>
            <div class="section-kicker">REGISTRE</div><h2>Documents</h2></div></div>
          <div class="form-grid">
            <label>Rechercher<input type="search" data-doc-filter-q value="${esc(filter.q)}" placeholder="Intitulé, référence, lieu, fiche rattachée…"></label>
            <label>Type<select data-doc-filter-type>
              <option value="">Tous les types</option>
              ${data.doc_types.map(t => `<option ${t === filter.type ? 'selected' : ''}>${esc(t)}</option>`).join('')}
            </select></label>
            <label class="pilotage-toggle"><input type="checkbox" data-doc-filter-archived ${filter.archived ? 'checked' : ''}> Inclure les archivés</label>
          </div>
          ${items.length ? `<div class="module-table-wrap"><table class="module-table">
            <thead><tr><th>Document</th><th>Rattaché à</th><th>Dates</th><th>Fichier / lieu</th><th>Visibilité</th><th>Actions</th></tr></thead>
            <tbody>${rows}</tbody></table></div>`
          : `<div class="empty-state"><strong>Aucun document</strong>
             <span>Consignez un acte, un bail, une garantie… avec ou sans fichier.</span></div>`}
        </section>`;

      $('[data-doc-filter-q]').addEventListener('input', e => {
        filter.q = e.target.value; render();
        const input = $('[data-doc-filter-q]');
        input.focus(); input.setSelectionRange(input.value.length, input.value.length);
      });
      $('[data-doc-filter-type]').addEventListener('change', e => {
        filter.type = e.target.value; render();
      });
      $('[data-doc-filter-archived]').addEventListener('change', e => {
        filter.archived = e.target.checked; render();
      });
      const explain = $('[data-doc-explain]');
      if (explain) explain.addEventListener('click', () => {
        openExplain.has('cle') ? openExplain.delete('cle') : openExplain.add('cle');
        render();
      });
      const nouveau = $('[data-doc-new]');
      if (nouveau) nouveau.addEventListener('click', () => openForm(null));
      const exporter = $('[data-doc-export]');
      if (exporter) exporter.addEventListener('click', exportZip);
      $$('[data-doc-edit]').forEach(b => b.addEventListener('click', () =>
        openForm(data.documents.find(d => d.id === Number(b.dataset.docEdit)))));
      $$('[data-doc-archive]').forEach(b => b.addEventListener('click', async () => {
        const item = data.documents.find(d => d.id === Number(b.dataset.docArchive));
        try {
          await api(`/api/modules/documents/${item.id}/archive`, {
            method: 'POST', headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ archived: !item.archived_at }) });
          showToast(item.archived_at ? 'Document désarchivé.' : 'Document archivé.');
          await load();
        } catch (e) { showToast(e.message, true); }
      }));
      $$('[data-doc-delete]').forEach(b => b.addEventListener('click', async () => {
        const item = data.documents.find(d => d.id === Number(b.dataset.docDelete));
        if (!window.confirm(`Effacer définitivement « ${item.title} »${item.file ? ' et son fichier chiffré' : ''} ?\nLes sauvegardes antérieures garderont leur copie jusqu'à rotation.`)) return;
        try {
          await api(`/api/modules/documents/${item.id}`, { method: 'DELETE' });
          showToast('Document effacé (trace au journal d\'audit).');
          await load();
        } catch (e) { showToast(e.message, true); }
      }));
    }

    async function exportZip() {
      const typed = window.prompt(
        'Export DÉCHIFFRÉ de tous les documents du foyer.\n' +
        'À conserver comme les originaux. Tapez EXPORTER pour confirmer :');
      if (typed !== 'EXPORTER') return;
      try {
        const response = await fetch('/api/modules/documents/export', {
          method: 'POST', credentials: 'same-origin',
          headers: { 'Content-Type': 'application/json',
                     'X-Gesti-CSRF': ctx.csrfToken || '' },
          body: JSON.stringify({ confirm: 'EXPORTER' }) });
        if (!response.ok) {
          const payload = await response.json().catch(() => ({}));
          throw new Error(payload.error || 'Export refusé.');
        }
        const blob = await response.blob();
        const link = document.createElement('a');
        link.href = URL.createObjectURL(blob);
        link.download = 'gestimenage-documents.zip';
        link.click();
        URL.revokeObjectURL(link.href);
        showToast('Export déchiffré téléchargé (journalisé).');
      } catch (e) { showToast(e.message, true); }
    }

    function openForm(item) {
      editing = item;
      errorBox.textContent = '';
      root.querySelector('[data-documents-dialog-title]').textContent =
        item ? 'Modifier le document' : 'Nouveau document';
      const v = (name, fallback = '') => esc(item ? (item[name] ?? fallback) : fallback);
      const linkGroups = Object.entries(data.link_options)
        .filter(([, group]) => group.items.length)
        .map(([type, group]) => `
          <fieldset><legend>${esc(group.label)}</legend>
          ${group.items.map(opt => {
            const checked = item && item.links.some(l =>
              l.entity_type === type && l.entity_id === opt.id);
            return `<label><input type="checkbox" data-doc-link
              value="${esc(type)}:${opt.id}" ${checked ? 'checked' : ''}>
              ${esc(opt.label)}</label>`;
          }).join('')}</fieldset>`).join('');
      fieldsBox.innerHTML = `
        <label>Intitulé *<input name="title" required value="${v('title')}"
          placeholder="Ex. Acte d'achat maison, garantie chaudière…"></label>
        <label>Type<select name="doc_type">${data.doc_types.map(t =>
          `<option ${item && item.doc_type === t ? 'selected' : ''}>${esc(t)}</option>`).join('')}</select></label>
        <label>Référence<input name="reference" value="${v('reference')}"
          placeholder="N° de police, référence notaire…"></label>
        <label>Lieu de conservation (papier)<input name="location" value="${v('location')}"
          placeholder="Classeur, chez le notaire, coffre…"></label>
        <label>Date du document<input type="date" name="doc_date" value="${v('doc_date')}"></label>
        <label>Expiration<input type="date" name="expiry_date" value="${v('expiry_date')}"></label>
        <label>Personne informée<input name="informed_person" value="${v('informed_person')}"
          placeholder="Qui sait où il est ?"></label>
        <label>Visibilité<select name="visibility">${Object.entries(data.visibilities)
          .map(([key, label]) => `<option value="${esc(key)}"
            ${item && item.visibility === key ? 'selected' : ''}>${esc(label)}</option>`).join('')}</select></label>
        <label>Résumé en une ligne<input name="summary" value="${v('summary')}"></label>
        <label>Fichier chiffré (optionnel, ${fmtBytes(data.limits.max_file_bytes)} max)
          <input type="file" name="file"
            accept=".pdf,.jpg,.jpeg,.png,.webp,.txt,.docx,.xlsx,.odt">
          <small>${item && item.file
            ? `Actuel : ${esc(item.file.filename)} (v${item.file.version}) — choisir un fichier le remplace, l'ancien est effacé.`
            : 'Sans fichier : entrée de registre seule. PDF, JPEG, PNG, WebP, texte, DOCX, XLSX, ODT.'}</small></label>
        <div data-doc-links>${linkGroups ||
          '<p><small>Aucune fiche rattachable pour l\'instant (biens, véhicules, équipements, contrats…).</small></p>'}</div>`;
      dialog.showModal();
    }

    form.addEventListener('submit', async event => {
      event.preventDefault();
      const fd = new FormData(form);
      const payload = Object.fromEntries(
        ['title', 'doc_type', 'reference', 'location', 'doc_date',
         'expiry_date', 'informed_person', 'visibility', 'summary']
          .map(name => [name, String(fd.get(name) || '').trim()]));
      payload.links = $$('[data-doc-link]:checked', fieldsBox).map(box => {
        const [entity_type, entity_id] = box.value.split(':');
        return { entity_type, entity_id: Number(entity_id) };
      });
      try {
        let item;
        if (editing) {
          item = (await api(`/api/modules/documents/${editing.id}`, {
            method: 'PUT', headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(payload) })).document;
        } else {
          item = (await api('/api/modules/documents', {
            method: 'POST', headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(payload) })).document;
        }
        const file = fd.get('file');
        if (file && file.size) {
          const upload = new FormData();
          upload.append('file', file);
          await api(`/api/modules/documents/${item.id}/file`,
                    { method: 'POST', body: upload });
          showToast('Document enregistré, fichier chiffré au repos.');
        } else {
          showToast('Document enregistré au registre.');
        }
        dialog.close();
        await load();
      } catch (e) { errorBox.textContent = e.message; }
    });
    $$('[data-documents-close]').forEach(b =>
      b.addEventListener('click', () => dialog.close()));

    load().catch(e => {
      view.innerHTML = `<section class="panel"><p role="alert">${esc(e.message)}</p></section>`;
    });
    return () => { disposed = true; };
  }

  if (!register()) {
    document.addEventListener('gestimenage:modules-ready', register);
  }
})();
