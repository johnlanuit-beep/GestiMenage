/* Option Pension : vue intégrée au shell, jamais de page autonome. */
(function () {
  'use strict';
  function register() {
    if (!window.GestiModules || !window.GestiModules.register) return false;
    window.GestiModules.register('pension', { mount });
    return true;
  }

  function mount(root, context) {
    const view = root.querySelector('[data-pension-root]') || root;
    const dialog = root.querySelector('[data-pension-dialog]');
    const pilierDialog = root.querySelector('[data-pension-pilier-dialog]');
    const explainDialog = root.querySelector('[data-pension-explain-dialog]');
    const form = root.querySelector('[data-pension-form]');
    const pilierForm = root.querySelector('[data-pension-pilier-form]');
    const formError = root.querySelector('[data-pension-form-error]');
    const pilierError = root.querySelector('[data-pension-pilier-form-error]');
    const api = context.api, money = context.money, escapeHtml = context.escapeHtml;
    const fmtDate = context.fmtDate, showToast = context.showToast;
    const navigate = context.navigate || function () {};
    const readOnly = Boolean(context.readOnly);
    const disabled = readOnly ? 'disabled title="Démo en lecture seule"' : '';
    let disposed = false, dossiers = [], archived = [], summary = {}, detail = null;
    let members = [], loans = [], situations = [], regimes = [], pilierKinds = [];
    let guidance = [], disclaimer = '', editingId = null, editingPilierId = null;
    let filter = 'all', lastExplainTrigger = null;

    const pct = v => v === null || v === undefined ? '—' : `${String(v).replace('.', ',')} %`;
    function explainButton(attrs, content, label) {
      return `<button type="button" class="pension-explain-btn" ${attrs}
        aria-haspopup="dialog" aria-label="${escapeHtml(label)} — voir le détail du calcul"
        title="Voir comment ce chiffre est calculé">${content}<span class="pension-explain-mark" aria-hidden="true">ⓘ</span></button>`;
    }
    function openExplain(explanation, trigger) {
      if (!explanation || !explainDialog) return;
      lastExplainTrigger = trigger || null;
      root.querySelector('[data-pension-explain-title]').textContent = explanation.title || 'Détail du calcul';
      root.querySelector('[data-pension-explain-body]').innerHTML = `
        <p class="pension-explain-formula">${escapeHtml(explanation.formula || '')}</p>
        <dl class="pension-explain-rows">${(explanation.rows || []).map(r =>
          `<div><dt>${escapeHtml(r.label)}</dt><dd>${escapeHtml(r.value)}</dd></div>`).join('')}</dl>
        ${explanation.note ? `<p class="module-card-note">${escapeHtml(explanation.note)}</p>` : ''}`;
      if (typeof explainDialog.showModal === 'function' && !explainDialog.open) explainDialog.showModal();
      const closeBtn = explainDialog.querySelector('[data-pension-explain-close]');
      if (closeBtn) closeBtn.focus();
    }
    function closeExplain() {
      if (explainDialog && explainDialog.open) explainDialog.close();
      if (lastExplainTrigger && document.contains(lastExplainTrigger)) lastExplainTrigger.focus();
      lastExplainTrigger = null;
    }
    function heading(actions) {
      return `<div class="page-heading"><div>
        <p class="eyebrow">FISCALITÉ · OPTION PENSION</p><h1>Pension</h1>
        <p class="page-subtitle">Préparer la pension par membre actif : guidance MyPension, prédictif du foyer, comparaison des dates et avis préventifs.</p>
      </div><div class="module-heading-actions">${actions || ''}</div></div>`;
    }
    function guidanceHtml() {
      return `<section class="panel pension-guidance"><div class="panel-heading"><div>
        <div class="section-kicker">GUIDANCE OFFICIELLE</div><h2>Recopier depuis mypension.be, pas à pas</h2></div>
        <a class="button button-primary-soft" href="https://www.mypension.be" target="_blank" rel="noopener noreferrer">Ouvrir mypension.be ↗</a></div>
        <p class="module-card-note">Vous vous connectez vous-même avec itsme sur votre téléphone. GestiMénage ne demande jamais votre code, ne le voit pas et ne se connecte à rien. Sans confiance dans le site, l'encodage manuel complet reste possible.</p>
        <ol class="pension-steps">${guidance.map((s, i) => `<li><span class="pension-step-number">${i + 1}</span>
          <div><strong>${escapeHtml(s.title)}</strong><p>${escapeHtml(s.detail)}</p></div></li>`).join('')}</ol></section>`;
    }
    function scenarioRows(d) {
      if (!d.scenarios || !d.scenarios.length) {
        return '<div class="empty-state module-empty-inline"><strong>Prédictif en attente</strong><span>Encodez une première date ou une date d’âge légal pour comparer les départs.</span></div>';
      }
      return `<div class="table-wrap"><table><thead><tr><th>DÉPART</th><th>DATE</th><th>DANS</th>
        <th>NET ENCORE À PERCEVOIR</th><th>PENSION / MOIS</th><th>PILIERS / MOIS</th>
        <th>TOTAL / MOIS</th><th>REMPLACEMENT</th><th>FOYER APRÈS</th><th>VS TRAIN DE VIE</th></tr></thead><tbody>
        ${d.scenarios.map((s, si) => `<tr><td><strong>${escapeHtml(s.label)}</strong></td>
          <td>${escapeHtml(fmtDate(s.date))}</td><td>${s.years_to_go} an(s)</td>
          <td>${explainButton(`data-pension-explain="${si}:salary"`, money(s.salary_still_to_receive), `Net encore à percevoir, ${s.label}`)}</td>
          <td>${explainButton(`data-pension-explain="${si}:pension"`, money(s.pension_monthly), `Pension par mois, ${s.label}`)}</td>
          <td>${explainButton(`data-pension-explain="${si}:piliers"`, `<strong>${money(s.piliers_counted_monthly)}</strong> comptés`, `Piliers par mois, ${s.label}`)}<br>
            <small>rentes comptées ${money(s.annuity_monthly)} · capital étalé compté ${money(s.capital_monthly)}<br>
            informatif non compté ${money(s.piliers_informative_monthly)} · capital projeté ${money(s.capital_projected)}
            ${s.official_equivalent_monthly ? `<br>équivalent officiel ${money(s.official_equivalent_monthly)} · écart ${s.official_equivalent_gap >= 0 ? '+' : ''}${money(s.official_equivalent_gap)}` : ''}
            ${s.malus_bonus && s.malus_bonus.state ? `<br>${escapeHtml(s.malus_bonus.state)}${s.malus_bonus.pct ? ` ${s.malus_bonus.pct} %` : ''}${s.malus_bonus.monthly ? ` · ${money(s.malus_bonus.monthly)}/mois encodé` : ''}` : ''}</small></td>
          <td>${explainButton(`data-pension-explain="${si}:total"`, `<strong>${money(s.total_monthly)}</strong>`, `Total par mois, ${s.label}`)}</td>
          <td>${explainButton(`data-pension-explain="${si}:replacement"`, pct(s.replacement_rate), `Taux de remplacement, ${s.label}`)}</td>
          <td>${explainButton(`data-pension-explain="${si}:household"`, money(s.household_income_after), `Foyer après, ${s.label}`)}</td>
          <td>${explainButton(`data-pension-explain="${si}:balance"`, `${s.household_balance_vs_lifestyle >= 0 ? '+' : ''}${money(s.household_balance_vs_lifestyle)}`, `Écart vs train de vie, ${s.label}`)}
            <br><small>${s.covers_average ? 'couvre la moyenne' : 'sous la moyenne'}${s.covers_min ? ' · couvre le minima' : ''}${s.covers_max ? ' · couvre le maxima' : ''}</small></td></tr>`).join('')}
        </tbody></table></div>
        <p class="module-card-note">Chaque chiffre marqué <span aria-hidden="true">ⓘ</span> est cliquable : la tuile de détail montre la formule, les valeurs d'entrée, les hypothèses et la source.</p>
        ${d.scenarios.map(s => s.piliers_detail && s.piliers_detail.length ? `<p class="module-card-note"><strong>${escapeHtml(s.label)} — détail des piliers :</strong>
          ${s.piliers_detail.map(p => `${escapeHtml(p.label)} : ${escapeHtml(p.counting_label.toLowerCase())}, compté ${money(p.counted_monthly)}/mois, informatif ${money(p.informative_monthly)}/mois (capital projeté ${money(p.capital_projected)}, capital étalé indicatif ${money(p.capital_monthly_indicative)}/mois, rente ${money(p.annuity_monthly)}/mois${p.official_equivalent_monthly ? `, équivalent officiel ${money(p.official_equivalent_monthly)}/mois` : ''})`).join(' · ')}</p>` : '').join('')}`;
    }
    function conditionsHtml(d) {
      const c = d.conditions || {}, mb = c.malus_bonus || {};
      const progress = c.progress_pct === null || c.progress_pct === undefined ? 0 : c.progress_pct;
      const stateLabel = c.status === 'met' ? 'Condition remplie' : c.status === 'on_track' ? 'En cours, trajectoire suffisante' : c.status === 'at_risk' ? 'Condition à risque' : 'Conditions à encoder';
      const aria = `Progression carrière pension : ${c.counted_years || 0} années comptabilisées sur ${c.required_years || 0} requises, ${progress} pour cent, ${stateLabel}. Reste ${c.remaining_years || 0} années. Projection à la première date : ${c.projected_years_at_first || 0} années.`;
      const mbCell = (title, item) => `<div><span>${title}</span><strong>${escapeHtml((item && item.state) || 'Non encodé')}</strong>
        <small>${item && item.pct ? `${item.pct} % · ` : ''}${item && item.monthly ? `${money(item.monthly)}/mois encodé` : 'impact non chiffré'}</small></div>`;
      return `<section class="panel pension-conditions is-${escapeHtml(c.status || 'unknown')}">
        <div class="panel-heading"><div><div class="section-kicker">MALUS, BONUS ET CONDITIONS</div>
        <h2>Accès anticipé et compatibilité de carrière</h2></div>
        <span class="module-badge ${c.status === 'met' || c.status === 'on_track' ? 'is-current' : 'is-upcoming'}">${escapeHtml(stateLabel)}</span></div>
        <div class="pension-progress" role="progressbar" aria-label="${escapeHtml(aria)}" aria-valuemin="0" aria-valuemax="100" aria-valuenow="${progress}">
          <span style="width:${Math.max(0, Math.min(100, progress))}%"></span></div>
        <p class="module-card-note"><strong>${c.counted_years || 0} / ${c.required_years || 0} années comptabilisées</strong> (${progress} %) ·
          reste ${c.remaining_years || 0} année(s) · projection à la première date ${c.projected_years_at_first || 0} année(s) ·
          âge minimum anticipé ${c.early_min_age || '—'} ans · années compatibles ${c.compatible_years || 0} ·
          jours comptés ${c.days_counted || 0}${c.days_expected_total ? ` / ${c.days_expected_total} attendus (${c.days_expected_per_year}/an, ${c.days_progress_pct} %)` : ''}.</p>
        <div class="module-card-figures fiscal-figures">
          ${mbCell('PREMIÈRE DATE', mb.first)}${mbCell('DATE CHOISIE', mb.chosen)}${mbCell('ÂGE LÉGAL', mb.legal)}
          <div><span>PÉRIODES</span><strong>${c.assimilated_years || 0} an(s) assimilée(s)</strong>
            <small>temps partiel ${c.part_time_years || 0} · maladie ${c.sickness_years || 0} · chômage ${c.unemployment_years || 0}</small></div>
        </div>
        <p class="module-card-note">Impact malus/bonus ${mb.apply_to_forecast ? '<strong>appliqué au prédictif</strong> parce que vous l’avez coché' : 'affiché seulement, <strong>non réappliqué</strong> au prédictif pour éviter un double comptage'}.
        ${c.note ? escapeHtml(c.note) : 'Encodez les mentions officielles, par exemple « PAS DE MALUS », 63 ans et 42 ans travaillés.'}</p>
      </section>`;
    }
    function adviceHtml(d) {
      return (d.advice || []).map(a => `<article class="fiscal-advice pension-advice is-${escapeHtml(a.kind || 'info')}">
        <strong>${escapeHtml(a.title)}</strong><p>${escapeHtml(a.detail)}</p>
        ${a.estimate ? `<span class="module-badge is-upcoming">${escapeHtml(a.estimate_label || 'Ordre de grandeur')} : ${money(a.estimate)}</span>` : ''}
        ${a.monthly_saving ? `<span class="module-badge">Soit épargner ≈ ${money(a.monthly_saving)}/mois d’ici la première date</span>` : ''}
        </article>`).join('');
    }
    function card(d) {
      const first = (d.scenarios || []).find(s => s.label === 'Première date');
      return `<article class="module-card" data-pension-open="${d.id}" tabindex="0" role="button" aria-label="Ouvrir le dossier pension de ${escapeHtml(d.member_name)}">
        <div class="module-card-head"><span class="module-badge ${d.status === 'À jour' ? 'is-current' : 'is-upcoming'}">${escapeHtml(d.status)}</span>
        ${d.refresh_due ? '<span class="module-badge is-upcoming">MyPension à rafraîchir</span>' : ''}
        ${d.archived ? '<span class="module-badge is-past">Archivé</span>' : ''}</div>
        <h2>${escapeHtml(d.member_name)}</h2>
        <p class="module-card-meta">${escapeHtml([d.social_situation, d.regime, d.career_years ? `${d.career_years} ans de carrière` : '', d.source].filter(Boolean).join(' · ') || 'Situation à préciser')}</p>
        <div class="module-card-figures">
          <div><span>PREMIÈRE DATE</span><strong>${d.first_date ? escapeHtml(fmtDate(d.first_date)) : '—'}</strong>
            <small>${d.pension_monthly_first ? `${money(d.pension_monthly_first)}/mois estimé` : 'montant à encoder'}</small></div>
          <div><span>ÂGE LÉGAL</span><strong>${d.legal_date ? escapeHtml(fmtDate(d.legal_date)) : (d.legal_age ? `${d.legal_age} ans` : '—')}</strong>
            <small>${d.pension_monthly_legal ? `${money(d.pension_monthly_legal)}/mois estimé` : 'montant à encoder'}</small></div>
          <div><span>NET ACTUEL</span><strong>${money(d.current_net_monthly)}/mois</strong>
            <small>${first ? `remplacement 1re date ${pct(first.replacement_rate)}` : 'prédictif en attente'}</small></div>
        </div>
        <div class="module-card-actions">
          <label class="module-status-field"><span>Statut</span><select data-pension-status="${d.id}" ${disabled}>
            ${['À compléter', 'En suivi', 'À jour'].map(s => `<option ${s === d.status ? 'selected' : ''}>${s}</option>`).join('')}</select></label>
          <button type="button" class="button button-quiet module-small-button" data-pension-edit="${d.id}" ${disabled}>Modifier</button>
          <button type="button" class="button button-quiet module-small-button" data-pension-archive="${d.id}" data-archived="${d.archived ? 1 : 0}" data-title="${escapeHtml(d.member_name)}" ${disabled}>${d.archived ? 'Désarchiver' : 'Archiver'}</button>
        </div></article>`;
    }
    function renderList() {
      const rows = filter === 'archives' ? archived : dossiers;
      const life = summary.lifestyle || {};
      view.innerHTML = `${heading(`<button type="button" class="button button-primary" data-pension-new ${disabled}><span class="plus">+</span>Nouveau dossier</button>`)}
        <div class="loan-summary module-summary" aria-label="Résumé Pension">
          <article class="loan-stat"><span>DOSSIERS ACTIFS</span><strong>${summary.dossiers || 0}</strong><small>par membre actif du foyer</small></article>
          <article class="loan-stat"><span>PREMIÈRE DATE LA PLUS PROCHE</span><strong>${summary.next_first_date ? escapeHtml(fmtDate(summary.next_first_date)) : '—'}</strong><small>${escapeHtml(summary.next_first_member || 'aucune date encodée')}</small></article>
          <article class="loan-stat"><span>TRAIN DE VIE MOYEN</span><strong>${explainButton('data-pension-explain-lifestyle="summary"', `${money(life.average_expense_monthly || 0)}/mois`, 'Train de vie moyen du foyer')}</strong><small>minima ${money(life.min_expense_monthly || 0)} · maxima ${money(life.max_expense_monthly || 0)} · ${life.months_observed || 0} mois observés, transferts exclus</small></article>
          <article class="loan-stat"><span>À RAFRAÎCHIR</span><strong>${summary.refresh_due || 0}</strong><small>données MyPension de plus d’un an</small></article>
        </div>
        <section class="panel module-toolbar-panel"><div class="module-filter-tabs" role="tablist" aria-label="Filtrer les dossiers pension">
          ${[['all', 'Dossiers'], ['archives', 'Archives']].map(([id, label]) =>
            `<button type="button" class="module-filter-tab ${filter === id ? 'is-active' : ''}" data-pension-filter="${id}">${label}</button>`).join('')}
        </div><p class="module-card-note">${escapeHtml(disclaimer)}</p></section>
        ${rows.length ? `<div class="module-card-grid">${rows.map(card).join('')}</div>`
          : `<section class="panel property-empty"><div class="empty-state"><div class="empty-illustration">☂</div>
             <strong>${filter === 'archives' ? 'Aucun dossier archivé' : 'Aucun dossier pension'}</strong>
             <span>Créez un dossier par membre actif, suivez la guidance MyPension ou encodez manuellement.</span></div></section>`}
        ${guidanceHtml()}
        <footer class="page-footer">GestiMénage <span>·</span> Option Pension intégrée à l’application.</footer>`;
    }
    function renderDetail() {
      const d = detail.dossier, life = d.lifestyle || {};
      const loansHtml = (detail.loans || []).length
        ? `<div class="table-wrap"><table><thead><tr><th>EMPRUNT</th><th>MENSUALITÉ</th><th>RESTANT INDICATIF</th><th>FIN ESTIMÉE</th></tr></thead><tbody>
          ${detail.loans.map(l => `<tr><td><strong>${escapeHtml(l.label)}</strong><br><small>${escapeHtml(l.lender || '')}</small></td>
            <td>${money(l.monthly_payment)}/mois</td><td>${money(l.remaining || 0)}</td>
            <td>${l.end_date ? escapeHtml(fmtDate(l.end_date)) : '—'}</td></tr>`).join('')}</tbody></table></div>`
        : '<div class="empty-state module-empty-inline"><strong>Aucun emprunt en cours dans le foyer</strong></div>';
      view.innerHTML = `${heading(`<button type="button" class="button button-quiet" data-pension-back>← Dossiers</button>
          <button type="button" class="button button-quiet" data-pension-edit-current ${disabled}>Modifier</button>
          <button type="button" class="button button-danger-soft" data-pension-delete-current ${disabled}>Supprimer</button>`)}
        <section class="panel"><div class="panel-heading"><div>
          <div class="section-kicker">DOSSIER PENSION · ${escapeHtml(d.source.toUpperCase())}</div>
          <h2>${escapeHtml(d.member_name)}</h2></div>
          <span class="module-badge ${d.status === 'À jour' ? 'is-current' : 'is-upcoming'}">${escapeHtml(d.status)}</span></div>
          <p class="module-card-meta">${escapeHtml([d.social_situation, d.regime ? `régime ${d.regime}` : '',
            d.career_years ? `${d.career_years} ans de carrière` : '',
            d.official_updated_at ? `données officielles du ${fmtDate(d.official_updated_at)}` : 'données officielles non datées',
            d.refresh_due ? 'rafraîchissement annuel dû' : ''].filter(Boolean).join(' · '))}</p>
          <div class="module-card-figures fiscal-figures">
            <div><span>PREMIÈRE DATE</span><strong>${d.first_date ? escapeHtml(fmtDate(d.first_date)) : '—'}</strong><small>${money(d.pension_monthly_first)}/mois</small></div>
            <div><span>ÂGE LÉGAL</span><strong>${d.legal_date ? escapeHtml(fmtDate(d.legal_date)) : '—'}</strong><small>${d.legal_age ? `${d.legal_age} ans · ` : ''}${money(d.pension_monthly_legal)}/mois</small></div>
            <div><span>NET ACTUEL</span><strong>${money(d.current_net_monthly)}/mois</strong><small>${d.net_from_member ? 'depuis la fiche membre' : 'encodé dans le dossier'}</small></div>
            <div><span>PILIERS</span><strong>${money(d.piliers_capital)}</strong><small>versements ${money(d.piliers_contribution)}/mois</small></div>
          </div>
          ${d.career_note ? `<p class="module-card-note">Carrière : ${escapeHtml(d.career_note)}</p>` : ''}
          ${d.notes ? `<p class="module-card-note">${escapeHtml(d.notes)}</p>` : ''}
          <div class="module-card-actions">
            <label class="module-status-field"><span>Statut</span><select data-pension-status="${d.id}" ${disabled}>
              ${['À compléter', 'En suivi', 'À jour'].map(s => `<option ${s === d.status ? 'selected' : ''}>${s}</option>`).join('')}</select></label>
            <button type="button" class="button button-quiet module-small-button" data-pension-archive="${d.id}" data-archived="${d.archived ? 1 : 0}" data-title="${escapeHtml(d.member_name)}" ${disabled}>${d.archived ? 'Désarchiver' : 'Archiver'}</button>
          </div></section>
        ${conditionsHtml(d)}
        <section class="panel"><div class="panel-heading"><div>
          <div class="section-kicker">PRÉDICTIF DU FOYER</div><h2>Partir à quelle date ?</h2></div>
          <span class="module-badge">Hypothèses modifiables dans le dossier</span></div>
          <div class="module-card-figures fiscal-figures pension-lifestyle-tile">
            <div><span>TRAIN DE VIE MOYEN</span><strong>${explainButton('data-pension-explain-lifestyle="detail"', `${money(life.average_expense_monthly || 0)}/mois`, 'Train de vie moyen du foyer')}</strong>
              <small>dépenses réelles, ${life.months_observed || 0} mois observés${life.period_start ? ` (${escapeHtml(life.period_start)} → ${escapeHtml(life.period_end)})` : ''}, transferts exclus — cliquez pour le détail exact</small></div>
            <div><span>MINIMA / MAXIMA</span><strong>${money(life.min_expense_monthly || 0)} / ${money(life.max_expense_monthly || 0)}</strong>
              <small>25e et 75e centiles des mois observés</small></div>
            <div><span>CIBLE RETENUE</span><strong>${money(life.target_monthly || 0)}/mois</strong>
              <small>${life.target_is_manual ? 'cible manuelle du dossier' : 'moyenne réelle'}</small></div>
          </div>
          <p class="module-card-note">Train de vie depuis les opérations réelles (${life.months_observed || 0} mois observés) :
            entrées moyennes ${money(life.average_income_monthly || 0)}/mois (${money(life.annual_income_average || 0)}/an),
            dépenses moyennes ${money(life.average_expense_monthly || 0)}/mois (${money(life.annual_expense_average || 0)}/an),
            minima ${money(life.min_expense_monthly || 0)}, maxima ${money(life.max_expense_monthly || 0)}.
            Cible retenue : ${money(life.target_monthly || 0)}/mois${life.target_is_manual ? ' (manuelle)' : ''}.
            Autres entrées du foyer : ${money(d.other_household_income)}/mois.
            Hypothèses : salaire +${d.salary_growth_pct} %/an, pension indexée +${d.pension_index_pct} %/an,
            épargne +${d.savings_return_pct} %/an, capital étalé sur ${d.drawdown_years} ans. ${escapeHtml(disclaimer)}</p>
          ${scenarioRows(d)}</section>
        <section class="panel"><div class="panel-heading"><div>
          <div class="section-kicker">AVIS PRÉVENTIFS</div><h2>Ce que les chiffres suggèrent</h2></div></div>
          ${adviceHtml(d) || '<div class="empty-state module-empty-inline"><strong>Aucun avis pour ce dossier</strong></div>'}</section>
        <section class="panel"><div class="panel-heading"><div>
          <div class="section-kicker">PILIERS COMPLÉMENTAIRES</div><h2>Épargne pension, assurance groupe, rentes</h2></div>
          <button type="button" class="button button-quiet" data-pension-new-pilier ${disabled}>+ Ajouter</button></div>
          ${d.piliers.length ? `<div class="table-wrap"><table><thead><tr><th>PILIER</th><th>CAPITAL</th><th>VERSEMENT</th><th>RENTE / MOIS</th><th>COMPTAGE PRÉDICTIF</th><th></th></tr></thead><tbody>
            ${d.piliers.map(p => `<tr><td><strong>${escapeHtml(p.label)}</strong><br><small>${escapeHtml(p.kind)}${p.notes ? ` · ${escapeHtml(p.notes)}` : ''}</small></td>
              <td>${money(p.capital)}</td><td>${money(p.monthly_contribution)}/mois</td><td>${money(p.monthly_income)}/mois</td>
              <td><strong>${escapeHtml(p.counting_label || p.counting_mode || '')}</strong>
                ${p.official_equivalent_monthly ? `<br><small>équivalent officiel ${money(p.official_equivalent_monthly)}/mois</small>` : ''}</td>
              <td class="align-right module-row-actions">
                <button type="button" class="button button-quiet module-small-button" data-pension-edit-pilier="${p.id}" ${disabled}>Modifier</button>
                <button type="button" class="button button-danger-soft module-small-button" data-pension-delete-pilier="${p.id}" ${disabled}>Supprimer</button>
              </td></tr>`).join('')}</tbody></table></div>`
            : '<div class="empty-state module-empty-inline"><strong>Aucun pilier encodé</strong><span>Épargne pension ou assurance complémentaire : c’est le palier qui couvre la perte de revenu.</span></div>'}
          <p class="module-card-note"><strong>Un seul mode est compté par pilier</strong> : rente comptée avec capital informatif, ou capital étalé compté avec rente informative, ou informatif seulement. Les deux lectures ne sont jamais additionnées.
            ${d.official_equivalent_monthly ? `Équivalent officiel total encodé : ${money(d.official_equivalent_monthly)}/mois, rapproché du total compté dans le prédictif.` : ''}</p>
          <p class="module-card-note">Épargnes et placements du foyer (comptes) : ${money((detail.accounts || []).reduce((sum, a) => sum + Number(a.balance || 0), 0))} au total, simulés prudemment via les piliers ci-dessus, sans exagération.</p></section>
        <section class="panel"><div class="panel-heading"><div>
          <div class="section-kicker">VENTILATION</div><h2>Emprunts à payer ou solder</h2></div></div>
          ${loansHtml}</section>
        ${guidanceHtml()}
        <footer class="page-footer">GestiMénage <span>·</span> Option Pension intégrée à l’application.</footer>`;
    }
    async function loadList() {
      const data = await api('/api/modules/pension/dossiers');
      if (disposed) return;
      dossiers = data.dossiers || []; archived = data.archived_dossiers || [];
      summary = data.summary || {}; members = data.members || []; loans = data.loans || [];
      situations = data.situations || []; regimes = data.regimes || [];
      pilierKinds = data.pilier_kinds || []; guidance = data.guidance || [];
      disclaimer = data.disclaimer || ''; detail = null; renderList();
    }
    async function loadDetail(id) {
      detail = await api(`/api/modules/pension/dossiers/${id}`);
      if (disposed) return;
      members = detail.members || members; loans = detail.loans || loans;
      situations = detail.situations || situations; regimes = detail.regimes || regimes;
      pilierKinds = detail.pilier_kinds || pilierKinds;
      guidance = detail.guidance || guidance; disclaimer = detail.disclaimer || disclaimer;
      renderDetail();
    }
    function currentId() { return detail && detail.dossier ? detail.dossier.id : null; }
    function fillSelects() {
      const memberSelect = root.querySelector('[data-pension-members]');
      if (memberSelect) memberSelect.innerHTML = '<option value="">Choisir un membre…</option>'
        + members.map(m => `<option value="${m.id}">${escapeHtml(m.name)}${m.social_status ? ` · ${escapeHtml(m.social_status)}` : ''}</option>`).join('');
      const situationSelect = root.querySelector('[data-pension-situations]');
      if (situationSelect) situationSelect.innerHTML = '<option value="">Non précisée</option>'
        + situations.map(s => `<option>${escapeHtml(s)}</option>`).join('');
      const regimeSelect = root.querySelector('[data-pension-regimes]');
      if (regimeSelect) regimeSelect.innerHTML = '<option value="">Non précisé</option>'
        + regimes.map(s => `<option>${escapeHtml(s)}</option>`).join('');
      const kindSelect = root.querySelector('[data-pension-pilier-kinds]');
      if (kindSelect) kindSelect.innerHTML = pilierKinds.map(s => `<option>${escapeHtml(s)}</option>`).join('');
    }
    function openDialog(dossier) {
      editingId = dossier ? dossier.id : null;
      formError.textContent = '';
      root.querySelector('[data-pension-dialog-title]').textContent =
        dossier ? `Dossier pension de ${dossier.member_name}` : 'Nouveau dossier pension';
      root.querySelector('[data-pension-submit]').textContent =
        dossier ? 'Enregistrer le dossier' : 'Créer le dossier';
      form.reset(); fillSelects();
      if (dossier) {
        Object.entries(dossier).forEach(([key, value]) => {
          const field = form.elements.namedItem(key);
          if (field && typeof value !== 'object') field.value = value === null ? '' : value;
        });
        if (dossier.net_from_member) form.elements.current_net_monthly.value = '';
      }
      if (typeof dialog.showModal === 'function') dialog.showModal();
    }
    function closeDialog() { if (dialog.open) dialog.close(); }
    function openPilier(pilier) {
      editingPilierId = pilier ? pilier.id : null;
      pilierError.textContent = '';
      root.querySelector('[data-pension-pilier-dialog-title]').textContent =
        pilier ? 'Modifier le pilier' : 'Nouveau pilier';
      pilierForm.reset(); fillSelects();
      if (pilier) Object.entries(pilier).forEach(([key, value]) => {
        const field = pilierForm.elements.namedItem(key);
        if (field) field.value = value === null ? '' : value;
      });
      if (typeof pilierDialog.showModal === 'function') pilierDialog.showModal();
    }
    function closePilier() { if (pilierDialog.open) pilierDialog.close(); }
    function formPayload(f) {
      const payload = {};
      new FormData(f).forEach((value, key) => { payload[key] = value; });
      return payload;
    }
    async function submitDossier(event) {
      event.preventDefault();
      try {
        const data = await api(editingId ? `/api/modules/pension/dossiers/${editingId}` : '/api/modules/pension/dossiers', {
          method: editingId ? 'PUT' : 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(formPayload(form)),
        });
        closeDialog(); showToast(editingId ? 'Dossier pension modifié.' : 'Dossier pension créé.');
        if (currentId()) await loadDetail(currentId()); else navigate(`dossier/${data.dossier.id}`);
      } catch (error) { formError.textContent = error.message; }
    }
    async function submitPilier(event) {
      event.preventDefault();
      try {
        await api(`/api/modules/pension/dossiers/${currentId()}/piliers${editingPilierId ? `/${editingPilierId}` : ''}`, {
          method: editingPilierId ? 'PUT' : 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(formPayload(pilierForm)),
        });
        closePilier(); showToast('Pilier enregistré.'); await loadDetail(currentId());
      } catch (error) { pilierError.textContent = error.message; }
    }
    async function patchDossier(id, payload, message) {
      await api(`/api/modules/pension/dossiers/${id}`, { method: 'PATCH',
        headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload) });
      showToast(message);
    }
    async function onClick(event) {
      if (event.target.closest('[data-pension-explain-close]')) { closeExplain(); return; }
      const explainBtn = event.target.closest('[data-pension-explain]');
      if (explainBtn && detail) {
        const [index, key] = explainBtn.dataset.pensionExplain.split(':');
        const scenario = (detail.dossier.scenarios || [])[Number(index)];
        if (scenario && scenario.explanations) openExplain(scenario.explanations[key], explainBtn);
        return;
      }
      const lifestyleBtn = event.target.closest('[data-pension-explain-lifestyle]');
      if (lifestyleBtn) {
        const life = lifestyleBtn.dataset.pensionExplainLifestyle === 'detail' && detail
          ? detail.dossier.lifestyle : summary.lifestyle;
        if (life) openExplain(life.explanation, lifestyleBtn);
        return;
      }
      if (event.target.closest('[data-pension-new]')) { openDialog(null); return; }
      if (event.target.closest('[data-pension-close]')) { closeDialog(); return; }
      if (event.target.closest('[data-pension-pilier-close]')) { closePilier(); return; }
      if (event.target.closest('[data-pension-back]')) { navigate(''); return; }
      const tab = event.target.closest('[data-pension-filter]');
      if (tab) { filter = tab.dataset.pensionFilter; renderList(); return; }
      const edit = event.target.closest('[data-pension-edit]');
      if (edit) { openDialog(dossiers.concat(archived).find(d => String(d.id) === edit.dataset.pensionEdit)); return; }
      if (event.target.closest('[data-pension-edit-current]') && detail) { openDialog(detail.dossier); return; }
      const archive = event.target.closest('[data-pension-archive]');
      if (archive) {
        const was = archive.dataset.archived === '1';
        if (!was && !window.confirm(`Archiver le dossier pension de ${archive.dataset.title} ? Il sortira de la liste, sans perte.`)) return;
        try {
          await patchDossier(archive.dataset.pensionArchive, { archived: was ? 0 : 1 },
            was ? 'Dossier désarchivé.' : 'Dossier archivé.');
          if (currentId()) { if (was) await loadDetail(currentId()); else navigate('archives'); }
          else await loadList();
        } catch (error) { showToast(error.message, true); } return;
      }
      if (event.target.closest('[data-pension-delete-current]') && detail) {
        if (!window.confirm(`Supprimer le dossier pension de ${detail.dossier.member_name} et ses piliers ?`)) return;
        try {
          await api(`/api/modules/pension/dossiers/${detail.dossier.id}`, { method: 'DELETE' });
          showToast('Dossier pension supprimé.'); navigate('');
        } catch (error) { showToast(error.message, true); } return;
      }
      if (event.target.closest('[data-pension-new-pilier]')) { openPilier(null); return; }
      const editPilier = event.target.closest('[data-pension-edit-pilier]');
      if (editPilier && detail) {
        openPilier(detail.dossier.piliers.find(p => String(p.id) === editPilier.dataset.pensionEditPilier));
        return;
      }
      const deletePilier = event.target.closest('[data-pension-delete-pilier]');
      if (deletePilier) {
        if (!window.confirm('Supprimer ce pilier du dossier pension ?')) return;
        try {
          await api(`/api/modules/pension/dossiers/${currentId()}/piliers/${deletePilier.dataset.pensionDeletePilier}`, { method: 'DELETE' });
          showToast('Pilier supprimé.'); await loadDetail(currentId());
        } catch (error) { showToast(error.message, true); } return;
      }
      if (event.target.closest('select, button, a, input, label, textarea')) return;
      const cardEl = event.target.closest('[data-pension-open]');
      if (cardEl) navigate(`dossier/${cardEl.dataset.pensionOpen}`);
    }
    async function onChange(event) {
      const status = event.target.closest('[data-pension-status]');
      if (!status) return;
      try {
        await patchDossier(status.dataset.pensionStatus, { status: status.value }, 'Statut mis à jour.');
        if (currentId()) await loadDetail(currentId()); else await loadList();
      } catch (error) { showToast(error.message, true); }
    }
    function onKeydown(event) {
      if (event.target.closest('select, button, a, input, textarea')) return;
      const cardEl = event.target.closest && event.target.closest('[data-pension-open]');
      if (cardEl && (event.key === 'Enter' || event.key === ' ')) {
        event.preventDefault(); navigate(`dossier/${cardEl.dataset.pensionOpen}`);
      }
    }
    root.addEventListener('click', onClick); root.addEventListener('change', onChange);
    root.addEventListener('keydown', onKeydown);
    if (form) form.addEventListener('submit', submitDossier);
    if (pilierForm) pilierForm.addEventListener('submit', submitPilier);
    if (dialog) dialog.addEventListener('click', e => { if (e.target === dialog) closeDialog(); });
    if (pilierDialog) pilierDialog.addEventListener('click', e => { if (e.target === pilierDialog) closePilier(); });
    if (explainDialog) explainDialog.addEventListener('click', e => { if (e.target === explainDialog) closeExplain(); });

    const subroute = String(context.subroute || '');
    const match = subroute.match(/^dossier\/(\d+)$/);
    const ready = match ? loadDetail(match[1])
      : loadList().then(() => {
          if (subroute === 'archives') { filter = 'archives'; renderList(); }
          if (subroute === 'new') openDialog(null);
        });
    ready.catch(error => { if (!disposed) view.innerHTML = `${heading('')}
      <section class="panel property-empty"><div class="empty-state"><div class="empty-illustration">☂</div>
      <strong>Pension indisponible</strong><span>${escapeHtml(error.message)}</span>
      <button type="button" class="button button-quiet" data-pension-back>← Retour</button></div></section>`; });
    return function unmount() {
      disposed = true; closeDialog(); closePilier(); if (explainDialog && explainDialog.open) explainDialog.close();
      root.removeEventListener('click', onClick); root.removeEventListener('change', onChange);
      root.removeEventListener('keydown', onKeydown);
      if (form) form.removeEventListener('submit', submitDossier);
      if (pilierForm) pilierForm.removeEventListener('submit', submitPilier);
    };
  }
  if (!register()) document.addEventListener('gestimenage:modules-ready', register, { once: true });
})();
