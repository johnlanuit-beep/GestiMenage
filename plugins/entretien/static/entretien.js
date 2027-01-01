// Entretien du foyer : vue intégrée au shell (qualité, journal, export).
// Données via les routes du noyau /api/entretien/... ; démo lecture seule.
(function () {
  'use strict';

  function register() {
    if (!window.GestiModules) return;
    window.GestiModules.register('entretien', { mount });
  }

  function mount(host, ctx) {
    const api = ctx.api;
    const esc = ctx.escapeHtml;
    const readOnly = Boolean(ctx.readOnly);
    let destroyed = false;
    const $ = (selector) => host.querySelector(selector);
    const $$ = (selector) => [...host.querySelectorAll(selector)];

    function summaryText(value) {
      if (value === null || value === undefined || value === '') return '—';
      if (typeof value === 'object') {
        const parts = Object.entries(value).map(([key, item]) =>
          `${key} : ${typeof item === 'object' ? JSON.stringify(item) : item}`);
        return parts.length ? parts.join(' · ') : '—';
      }
      return String(value);
    }

    // ---- Onglets -----------------------------------------------------
    function showTab(name) {
      $$('[data-entretien-tab]').forEach((button) => {
        const active = button.dataset.entretienTab === name;
        button.setAttribute('aria-selected', active ? 'true' : 'false');
        button.classList.toggle('button-primary', active);
      });
      $$('[data-entretien-panel]').forEach((panel) => {
        panel.hidden = panel.dataset.entretienPanel !== name;
      });
    }
    $$('[data-entretien-tab]').forEach((button) => {
      button.addEventListener('click', () => showTab(button.dataset.entretienTab));
    });
    const initial = String(ctx.subroute || '').split('/')[0];
    showTab(['qualite', 'journal', 'export'].includes(initial) ? initial : 'qualite');

    // ---- Qualité des données -----------------------------------------
    async function loadQuality() {
      const box = $('[data-entretien-findings]');
      try {
        const data = await api('/api/entretien/qualite');
        if (destroyed) return;
        $('[data-entretien-quality-count]').textContent =
          `${data.total} constat${data.total > 1 ? 's' : ''}` +
          (data.ignored_count ? ` · ${data.ignored_count} ignoré(s)` : '');
        $('[data-entretien-quality-note]').textContent =
          `${data.note} Contrôles du ${data.checked_at} : ` +
          `${data.counts.haute || 0} haute(s), ${data.counts.moyenne || 0} moyenne(s), ` +
          `${data.counts.basse || 0} basse(s).`;
        if (!data.findings.length) {
          box.innerHTML = `<div class="empty-state"><strong>Aucun constat</strong>
            <span>Les contrôles ne signalent rien à corriger pour ce foyer.</span></div>`;
          return;
        }
        box.innerHTML = data.findings.map((finding) => `
          <article class="entretien-finding entretien-sev-${esc(finding.severity)}">
            <div class="entretien-finding-head">
              <strong>${esc(finding.title)}</strong>
              <span class="entretien-severity">Sévérité ${esc(finding.severity_label)}</span>
            </div>
            <p class="entretien-object">${esc(finding.object_label)}</p>
            <p>${esc(finding.explanation)}</p>
            <div class="entretien-actions">
              <a class="button button-quiet" href="${esc(finding.link)}">${esc(finding.link_label)}</a>
              <button type="button" class="button button-quiet" data-entretien-ignore
                data-key="${esc(finding.key)}" data-fingerprint="${esc(finding.fingerprint)}"
                ${readOnly ? 'disabled title="Mode démo : lecture seule"' : ''}>Ignorer ce constat</button>
            </div>
          </article>`).join('');
        $$('[data-entretien-ignore]').forEach((button) => {
          button.addEventListener('click', async () => {
            button.disabled = true;
            try {
              await api('/api/entretien/qualite/ignorer', {
                method: 'POST', headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ key: button.dataset.key,
                                       fingerprint: button.dataset.fingerprint }),
              });
              ctx.showToast('Constat ignoré : il ne réapparaîtra que si les données changent.');
              loadQuality();
            } catch (error) {
              button.disabled = false;
              ctx.showToast(error.message, true);
            }
          });
        });
      } catch (error) {
        if (!destroyed) box.innerHTML =
          `<p class="entretien-note">${esc(error.message)}</p>`;
      }
    }

    // ---- Journal d'audit ----------------------------------------------
    function auditQuery() {
      const form = $('[data-entretien-audit-filters]');
      const params = new URLSearchParams();
      ['from', 'to', 'domain', 'actor', 'q'].forEach((name) => {
        const value = form.elements[name].value.trim();
        if (value) params.set(name, value);
      });
      return params.toString();
    }

    async function loadAudit() {
      const box = $('[data-entretien-audit-list]');
      try {
        const query = auditQuery();
        const data = await api(`/api/entretien/journal${query ? `?${query}` : ''}`);
        if (destroyed) return;
        $('[data-entretien-audit-count]').textContent =
          `${data.total} entrée${data.total > 1 ? 's' : ''}`;
        const form = $('[data-entretien-audit-filters]');
        const domainSelect = form.elements.domain;
        if (domainSelect.options.length <= 1) {
          data.domains.forEach((domain) => {
            const option = document.createElement('option');
            option.value = domain.id; option.textContent = domain.label;
            domainSelect.appendChild(option);
          });
        }
        const actorSelect = form.elements.actor;
        const currentActor = actorSelect.value;
        actorSelect.innerHTML = '<option value="">Tous</option>' +
          data.actors.map((actor) =>
            `<option value="${esc(actor)}">${esc(actor)}</option>`).join('');
        actorSelect.value = currentActor;
        if (!data.entries.length) {
          box.innerHTML = `<div class="empty-state"><strong>Aucune entrée</strong>
            <span>Aucun changement journalisé ne correspond aux filtres.</span></div>`;
          return;
        }
        box.innerHTML = `<div class="entretien-table-wrap"><table class="entretien-table">
          <thead><tr><th>Quand (UTC)</th><th>Qui</th><th>Domaine</th><th>Action</th>
          <th>Objet</th><th>Avant → après</th></tr></thead><tbody>
          ${data.entries.map((entry) => `<tr>
            <td>${esc(String(entry.created_at).replace('T', ' ').replace('Z', ''))}</td>
            <td>${esc(entry.actor)}</td>
            <td>${esc(entry.domain_label)}</td>
            <td>${esc(entry.action_label)}</td>
            <td><strong>${esc(entry.object_label || entry.object_type)}</strong>
                <small>${esc(entry.object_type)}${entry.object_id ? ` #${esc(entry.object_id)}` : ''}</small></td>
            <td><small>${esc(summaryText(entry.before))}</small> →
                <small>${esc(summaryText(entry.after))}</small></td>
          </tr>`).join('')}
          </tbody></table></div>`;
      } catch (error) {
        if (!destroyed) box.innerHTML =
          `<p class="entretien-note">${esc(error.message)}</p>`;
      }
    }
    $('[data-entretien-audit-filters]').addEventListener('submit', (event) => {
      event.preventDefault();
      loadAudit();
    });
    $('[data-entretien-audit-export]').addEventListener('click', () => {
      const query = auditQuery();
      window.location.href =
        `/api/entretien/journal/export.csv${query ? `?${query}` : ''}`;
    });

    // ---- Export et restauration de test --------------------------------
    async function loadManifest() {
      const box = $('[data-entretien-manifest]');
      try {
        const data = await api('/api/entretien/export/manifeste');
        if (destroyed) return;
        const manifest = data.manifest;
        $('[data-entretien-export-count]').textContent =
          `${manifest.total_rows} lignes`;
        const rows = Object.entries(manifest.counters).sort().map(([domain, tables]) => {
          const total = Object.values(tables).reduce((sum, n) => sum + n, 0);
          const detail = Object.entries(tables).sort()
            .map(([table, n]) => `${table} : ${n}`).join(' · ');
          return `<tr><td><strong>${esc(domain)}</strong></td><td>${total}</td>
                  <td><small>${esc(detail)}</small></td></tr>`;
        }).join('');
        box.innerHTML = `
          <p class="entretien-note">Manifeste du ${esc(manifest.generated_at)} —
            GestiMénage ${esc(manifest.app.version)}, cœur ${esc(manifest.app.core_version)},
            schéma v${esc(manifest.app.schema_version)}, format ${esc(manifest.format)}
            v${esc(manifest.format_version)}.
            Plugins : ${manifest.plugins.map((p) => `${esc(p.id)} ${esc(p.version)}`).join(', ')}.
            Exclus : ${manifest.excluded.map(esc).join(' ; ')}.</p>
          <div class="entretien-table-wrap"><table class="entretien-table">
            <thead><tr><th>Domaine</th><th>Lignes</th><th>Tables</th></tr></thead>
            <tbody>${rows}</tbody></table></div>`;
        const download = $('[data-entretien-download]');
        if (readOnly || data.demo) {
          download.disabled = true;
          download.title = 'Mode démo : export non téléchargeable, données fictives.';
          download.textContent = 'Télécharger l\'export (indisponible en démo)';
        }
      } catch (error) {
        if (!destroyed) box.innerHTML =
          `<p class="entretien-note">${esc(error.message)}</p>`;
      }
    }

    function renderRestoreReport(report) {
      const box = $('[data-entretien-restore-report]');
      const rows = report.tables.map((row) => `<tr>
        <td>${esc(row.table)}</td><td>${row.expected}</td>
        <td>${row.restored}</td><td>${row.gap === 0 ? '0' : esc(row.gap)}</td></tr>`).join('');
      box.innerHTML = `
        <article class="entretien-finding ${report.ok ? 'entretien-sev-ok' : 'entretien-sev-haute'}">
          <div class="entretien-finding-head">
            <strong>${report.ok ? 'Restauration de test réussie' : 'Restauration de test avec écarts'}</strong>
            <span class="entretien-severity">Intégrité : ${esc(report.integrity)}</span>
          </div>
          <p>${esc(report.note)} Archive du ${esc(report.manifest.generated_at || '—')},
             ${esc(report.manifest.total_rows)} lignes annoncées,
             ${report.foreign_key_violations} violation(s) de clé étrangère.
             ${report.gaps.length ? `Écarts : ${report.gaps.map(esc).join(', ')}.` : 'Compteurs identiques au manifeste.'}
             ${report.errors.length ? `Erreurs : ${report.errors.map(esc).join(' ; ')}` : ''}</p>
          <div class="entretien-table-wrap"><table class="entretien-table">
            <thead><tr><th>Table</th><th>Manifeste</th><th>Restauré (test)</th><th>Écart</th></tr></thead>
            <tbody>${rows}</tbody></table></div>
        </article>`;
    }

    $('[data-entretien-download]').addEventListener('click', () => {
      window.location.href = '/api/entretien/export';
    });
    $('[data-entretien-restore-current]').addEventListener('click', async (event) => {
      const button = event.currentTarget;
      button.disabled = true;
      try {
        const report = await api('/api/entretien/restauration-test', {
          method: 'POST', headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ source: 'actuel' }),
        });
        if (!destroyed) renderRestoreReport(report);
      } catch (error) {
        ctx.showToast(error.message, true);
      } finally {
        button.disabled = false;
      }
    });
    $('[data-entretien-restore-file]').addEventListener('change', async (event) => {
      const file = event.target.files[0];
      if (!file) return;
      const form = new FormData();
      form.append('archive', file);
      try {
        const report = await api('/api/entretien/restauration-test', {
          method: 'POST', body: form,
        });
        if (!destroyed) renderRestoreReport(report);
      } catch (error) {
        ctx.showToast(error.message, true);
      } finally {
        event.target.value = '';
      }
    });

    loadQuality();
    loadAudit();
    loadManifest();
    return () => { destroyed = true; };
  }

  if (window.GestiModules) register();
  else document.addEventListener('gestimenage:modules-ready', register, { once: true });
})();
