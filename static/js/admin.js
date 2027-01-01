/* GestiMénage — administration de l’installation (super-admin) */
const $ = (selector, root = document) => root.querySelector(selector);
const $$ = (selector, root = document) => [...root.querySelectorAll(selector)];
const CSRF_TOKEN = document.querySelector('meta[name="csrf-token"]')?.getAttribute('content') || '';
const esc = value => String(value ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const money = value => new Intl.NumberFormat('fr-BE', {style:'currency', currency:'EUR', maximumFractionDigits:2}).format(Number(value || 0));
const dateFmt = value => {
  if (!value) return '—';
  const texte = String(value);
  const brut = texte.length > 10 ? texte.replace(' ', 'T') : `${texte}T12:00:00`;
  const moment = new Date(brut);
  return Number.isNaN(moment.getTime()) ? texte : new Intl.DateTimeFormat('fr-BE', {day:'2-digit', month:'short', year:'numeric'}).format(moment);
};
const state = { tab: 'overview', ticketId: null, tickets: [], espaces: [], demandes: [], comptes: [], filtres: { tickets: 'a_traiter' }, meta: {}, facturation: {}, facturationMeta: {}, relance: {}, facturationParams: {} };

function toast(message, error = false) {
  const box = $('#adminToast');
  if (!box) return;
  box.textContent = message;
  box.className = 'admin-toast' + (error ? ' error' : '');
  box.hidden = false;
  clearTimeout(box._timer);
  box._timer = setTimeout(() => { box.hidden = true; }, 3800);
}

async function api(url, options = {}) {
  const method = String(options.method || 'GET').toUpperCase();
  const headers = { ...(options.headers || {}) };
  if (CSRF_TOKEN) headers['X-Gesti-CSRF'] = CSRF_TOKEN;
  if (options.json !== undefined) {
    headers['Content-Type'] = 'application/json';
    options = { ...options, body: JSON.stringify(options.json) };
  }
  const response = await fetch(url, { ...options, method, headers });
  const data = await response.json().catch(() => ({}));
  if (response.status === 401) { window.location.href = '/login'; throw new Error('Connexion requise.'); }
  if (!response.ok) throw new Error(data.error || 'Une erreur est survenue.');
  return data;
}

/* ---- Onglets ---- */
function showTab(name) {
  state.tab = name;
  $$('.admin-tabs button').forEach(b => b.classList.toggle('active', b.dataset.tab === name));
  $$('.admin-panel').forEach(p => p.classList.toggle('active', p.id === `tab-${name}`));
  if (name === 'overview') loadOverview();
  if (name === 'demandes') loadDemandes();
  if (name === 'espaces') loadEspaces();
  if (name === 'comptes') loadComptes();
  if (name === 'tickets') loadTickets();
  if (name === 'facturation') loadFacturation();
  if (name === 'nouveautes') loadNouveautes();
  if (name === 'sante') loadSante();
}

/* ---- Tableau de bord ---- */
async function loadOverview() {
  try {
    const data = await api('/api/admin/overview');
    const s = data.stats || {};
    $('#overviewKpis').innerHTML = `
      <div class="admin-kpi"><small>Espaces</small><strong>${s.espaces ?? 0}</strong><em>${s.espaces_actifs ?? 0} actif(s) · ${s.espaces_suspendus ?? 0} suspendu(s)</em></div>
      <div class="admin-kpi"><small>Comptes actifs</small><strong>${s.comptes ?? 0}</strong><em>${s.sessions_actives ?? 0} session(s) ouverte(s)</em></div>
      <div class="admin-kpi"><small>Demandes en attente</small><strong>${s.demandes_attente ?? 0}</strong><em>à accepter ou refuser</em></div>
      <div class="admin-kpi"><small>Tickets à traiter</small><strong>${data.tickets?.a_traiter ?? 0}</strong><em>sur ${data.tickets?.total ?? 0} ticket(s)</em></div>
      <div class="admin-kpi"><small>Revenu mensuel</small><strong>${money(s.mrr ?? 0)}</strong><em>${money(s.encaisse ?? 0)} encaissé</em></div>
      <div class="admin-kpi"><small>Version</small><strong>${esc(data.version || '—')}</strong><em>journal ${data.nouveautes_disponibles ? 'disponible' : 'absent'}</em></div>`;
    $('#countDemandes').hidden = !s.demandes_attente;
    $('#countDemandes').textContent = String(s.demandes_attente ?? 0);
    $('#countTickets').hidden = !(data.tickets?.a_traiter);
    $('#countTickets').textContent = String(data.tickets?.a_traiter ?? 0);
    const demandes = await api('/api/admin/demandes');
    const attente = (demandes.demandes || []).filter(d => d.statut === 'attente').slice(0, 4);
    $('#overviewDemandes').innerHTML = attente.length
      ? attente.map(d => `<p><strong>${esc(d.email)}</strong> — ${esc(d.foyer || d.nom || '')} <small>${dateFmt(d.cree_le)}</small></p>`).join('')
      : '<p class="admin-empty">Aucune demande en attente.</p>';
    const ticketsData = await api('/api/admin/tickets?filtre=a_traiter');
    const ticketsListe = (ticketsData.tickets || []).slice(0, 4);
    $('#overviewTickets').innerHTML = ticketsListe.length
      ? ticketsListe.map(t => `<p><strong>${esc(t.reference)}</strong> — ${esc(t.sujet)} <small>${esc(t.societe_nom || t.societe)}</small></p>`).join('')
      : '<p class="admin-empty">Aucun ticket à traiter.</p>';
  } catch (error) { toast(error.message, true); }
}

/* ---- Demandes ---- */
function renderDemandes() {
  const list = $('#demandesList');
  const demandes = state.demandes || [];
  if (!demandes.length) { list.innerHTML = '<p class="admin-empty">Aucune demande.</p>'; return; }
  list.innerHTML = demandes.map(d => {
    const tag = d.statut === 'attente' ? '<span class="admin-tag wait">En attente</span>'
      : (d.statut === 'validee' ? '<span class="admin-tag">Acceptée</span>' : '<span class="admin-tag off">Refusée</span>');
    const actions = d.statut === 'attente'
      ? `<button type="button" class="admin-btn admin-btn-primary admin-btn-small" data-demande-accepter="${d.id}">Accepter</button>
         <button type="button" class="admin-btn admin-btn-danger admin-btn-small" data-demande-refuser="${d.id}">Refuser</button>`
      : '';
    return `<article class="admin-item">
      <div class="admin-item-main"><strong>${esc(d.email)}${tag}</strong>
        <small>${esc(d.foyer || '—')}${d.nom ? ' · ' + esc(d.nom) : ''} · ${dateFmt(d.cree_le)}${d.message ? '<br>' + esc(d.message) : ''}${d.note ? '<br>Note : ' + esc(d.note) : ''}</small></div>
      <div class="admin-item-actions">${actions}</div>
    </article>`;
  }).join('');
}

async function loadDemandes() {
  try {
    const data = await api('/api/admin/demandes');
    state.demandes = data.demandes || [];
    renderDemandes();
  } catch (error) { toast(error.message, true); }
}

async function accepterDemande(identifiant) {
  const demande = (state.demandes || []).find(d => d.id === identifiant);
  if (!demande) return;
  const cle = prompt(`Clé technique de l’espace pour ${demande.email} :`, (demande.foyer || demande.nom || demande.email).toString().toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '').slice(0, 32));
  if (cle === null) return;
  const nom = prompt('Nom de l’espace :', demande.foyer || demande.nom || cle) || cle;
  try {
    const data = await api(`/api/admin/demandes/${identifiant}/decision`, { method: 'POST', json: { decision: 'accepter', cle, nom } });
    const secret = data.mot_de_passe
      ? `<p>Mot de passe provisoire pour <strong>${esc(demande.email)}</strong> — à transmettre maintenant :</p><p class="admin-secret">${esc(data.mot_de_passe)}</p>`
      : '<p>Compte créé.</p>';
    alert(`Espace « ${data.societe?.cle} » créé.\n\n${data.mot_de_passe ? 'Mot de passe provisoire : ' + data.mot_de_passe : 'Mot de passe défini par vous.'}`);
    toast('Demande acceptée : espace créé.');
    await loadDemandes();
    loadOverview();
  } catch (error) { toast(error.message, true); }
}

async function refuserDemande(identifiant) {
  const note = prompt('Motif du refus (facultatif) :', '');
  if (note === null) return;
  try {
    await api(`/api/admin/demandes/${identifiant}/decision`, { method: 'POST', json: { decision: 'refuser', note } });
    toast('Demande refusée.');
    await loadDemandes();
  } catch (error) { toast(error.message, true); }
}

/* ---- Espaces ---- */
function renderEspaces() {
  const list = $('#espacesList');
  const espaces = state.espaces || [];
  if (!espaces.length) { list.innerHTML = '<p class="admin-empty">Aucun espace pour le moment.</p>'; return; }
  list.innerHTML = espaces.map(e => {
    const actif = e.statut === 'actif';
    const abo = e.abonnement || {};
    return `<article class="admin-item">
      <div class="admin-item-main">
        <strong>${esc(e.nom)} <code>${esc(e.cle)}</code>${actif ? '<span class="admin-tag">Actif</span>' : '<span class="admin-tag off">Suspendu</span>'}</strong>
        <small>${esc(e.compte_principal || 'aucun compte')} · base ${e.base_existe ? esc(Math.round((e.taille || 0) / 1024)) + ' Ko' : 'absente'}${e.dernier_acces ? ' · dernier accès ' + dateFmt(e.dernier_acces) : ''}${abo.formule ? '<br>Abonnement : ' + esc(abo.formule) + ' · ' + money(abo.montant) + ' / ' + esc(abo.cycle) : ''}</small>
      </div>
      <div class="admin-item-actions">
        <a class="admin-btn admin-btn-small" href="/api/admin/espaces/${encodeURIComponent(e.cle)}/exporter" title="Télécharger la base avant toute intervention">Exporter</a>
        <button type="button" class="admin-btn admin-btn-small" data-espace-statut="${esc(e.cle)}" data-actif="${actif ? '0' : '1'}">${actif ? 'Suspendre' : 'Réactiver'}</button>
        <button type="button" class="admin-btn admin-btn-small" data-espace-sessions="${esc(e.cle)}">Déconnecter</button>
        <button type="button" class="admin-btn admin-btn-small" data-espace-abonnement="${esc(e.cle)}">Facturation</button>
        <button type="button" class="admin-btn admin-btn-small admin-btn-danger" data-espace-supprimer="${esc(e.cle)}">Supprimer</button>
      </div>
    </article>`;
  }).join('');
}

async function loadEspaces() {
  try {
    const data = await api('/api/admin/espaces');
    state.espaces = data.espaces || [];
    renderEspaces();
  } catch (error) { toast(error.message, true); }
}

async function basculerStatutEspace(cle, actif) {
  try {
    await api(`/api/admin/espaces/${encodeURIComponent(cle)}/statut`, { method: 'POST', json: { statut: actif ? 'actif' : 'suspendu' } });
    toast(actif ? 'Espace réactivé.' : 'Espace suspendu : ses sessions sont fermées.');
    await loadEspaces();
  } catch (error) { toast(error.message, true); }
}

async function revoquerSessionsEspace(cle) {
  if (!confirm(`Déconnecter tous les utilisateurs de l’espace « ${cle} » ?`)) return;
  try {
    await api(`/api/admin/espaces/${encodeURIComponent(cle)}/statut`, { method: 'POST', json: { statut: 'actif' } });
    const data = await api('/api/admin/comptes');
    for (const compte of (data.comptes || []).filter(c => c.societe_cle === cle)) {
      await api(`/api/admin/comptes/${compte.id}/sessions/revoquer`, { method: 'POST', json: {} });
    }
    toast('Sessions de l’espace fermées.');
  } catch (error) { toast(error.message, true); }
}

function ouvrirFacturation(cle) {
  // L’abonnement se règle dans la tuile Facturation de l’espace : on y va
  // directement plutôt que d’ouvrir une suite de fenêtres de saisie.
  showTab('facturation');
  setTimeout(() => {
    const cible = document.querySelector(`[data-tuile="${cle}"]`);
    if (cible) cible.scrollIntoView({behavior: 'smooth', block: 'start'});
  }, 350);
}

async function supprimerEspace(cle) {
  if (!confirm(`Supprimer l’espace « ${cle} » ?\n\nSa base et ses sauvegardes seront archivées (hors de portée de l’application), et ses comptes retirés. Téléchargez d’abord une copie si ce n’est pas déjà fait.`)) return;
  const confirmer = prompt(`Pour confirmer, recopiez la clé de l’espace : ${cle}`);
  if (confirmer === null) return;
  try {
    const data = await api(`/api/admin/espaces/${encodeURIComponent(cle)}/supprimer`, { method: 'POST', json: { confirmer } });
    toast('Espace supprimé ; fichiers archivés dans ' + data.archive);
    await loadEspaces();
  } catch (error) { toast(error.message, true); }
}

/* ---- Comptes ---- */
function renderComptes() {
  const list = $('#comptesList');
  const comptes = state.comptes || [];
  if (!comptes.length) { list.innerHTML = '<p class="admin-empty">Aucun compte.</p>'; return; }
  list.innerHTML = comptes.map(c => `<article class="admin-item">
      <div class="admin-item-main"><strong>${esc(c.email)}${c.actif ? '' : '<span class="admin-tag off">Désactivé</span>'}</strong>
        <small>${c.role === 'super-admin' ? 'Super-admin' : 'Gestionnaire'}${c.societe_cle ? ' · espace ' + esc(c.societe_cle) + (c.societe_nom ? ' (' + esc(c.societe_nom) + ')' : '') : ''}${c.dernier_acces_le ? ' · dernier accès ' + dateFmt(c.dernier_acces_le) : ''}</small></div>
      <div class="admin-item-actions">
        <button type="button" class="admin-btn admin-btn-small" data-compte-mdp="${c.id}">Mot de passe</button>
        <button type="button" class="admin-btn admin-btn-small" data-compte-actif="${c.id}" data-actif="${c.actif ? '0' : '1'}">${c.actif ? 'Désactiver' : 'Réactiver'}</button>
        <button type="button" class="admin-btn admin-btn-small" data-compte-sessions="${c.id}">Déconnecter</button>
        <button type="button" class="admin-btn admin-btn-small admin-btn-danger" data-compte-supprimer="${c.id}">Supprimer</button>
      </div>
    </article>`).join('');
}

async function loadComptes() {
  try {
    const data = await api('/api/admin/comptes');
    state.comptes = data.comptes || [];
    renderComptes();
    const select = $('#compteEspace');
    if (select) {
      select.innerHTML = (data.societes || []).map(s => `<option value="${esc(s.cle)}">${esc(s.nom)} (${esc(s.cle)})</option>`).join('') || '<option value="">— aucun espace —</option>';
    }
  } catch (error) { toast(error.message, true); }
}

async function reinitialiserMotDePasse(compteId) {
  if (!confirm('Générer un nouveau mot de passe provisoire pour ce compte ? Ses sessions seront fermées.')) return;
  try {
    const data = await api(`/api/admin/comptes/${compteId}/mot-de-passe`, { method: 'POST', json: {} });
    if (data.mot_de_passe) alert(`Mot de passe provisoire — à transmettre maintenant :\n\n${data.mot_de_passe}`);
    toast('Mot de passe réinitialisé.');
  } catch (error) { toast(error.message, true); }
}

/* ---- Tickets ---- */
function filtreStatuts() {
  const filtre = state.filtres.tickets;
  if (filtre === 'a_traiter') return 'a_traiter';
  return filtre || '';
}

async function loadTickets() {
  try {
    const filtre = filtreStatuts();
    const query = filtre === 'a_traiter' ? 'filtre=a_traiter' : (filtre ? `statuts=${encodeURIComponent(filtre)}` : '');
    const data = await api('/api/admin/tickets' + (query ? '?' + query : ''));
    state.tickets = data.tickets || [];
    state.meta = data.meta || {};
    state.aTraiter = data.a_traiter || 0;
    $('#countTickets').hidden = !state.aTraiter;
    $('#countTickets').textContent = String(state.aTraiter);
    renderTickets();
  } catch (error) { toast(error.message, true); }
}

function renderTickets() {
  const list = $('#ticketsList');
  const ticketsListe = state.tickets || [];
  if (!ticketsListe.length) { list.innerHTML = '<p class="admin-empty">Aucun ticket avec ce filtre.</p>'; return; }
  list.innerHTML = ticketsListe.map(t => `<article class="admin-ticket-item ${t.id === state.ticketId ? 'is-selected' : ''}" data-ticket="${t.id}">
      <strong>${esc(t.reference)} · ${esc(t.sujet)}</strong>
      <small>${esc(t.societe_nom || t.societe)} · ${esc(t.priorite)} ${esc(t.priorite_libelle)} · ${esc(t.statut_libelle)} · ${dateFmt(t.maj_le)}</small>
    </article>`).join('');
}

async function openTicket(ticketId) {
  state.ticketId = ticketId;
  try {
    const data = await api(`/api/admin/tickets/${ticketId}`);
    renderTicketDetail(data.ticket, data.meta || state.meta);
    renderTickets();
  } catch (error) { toast(error.message, true); }
}

function renderTicketDetail(ticket, meta) {
  const box = $('#ticketDetail');
  if (!ticket) { box.innerHTML = '<p class="admin-empty">Choisissez un ticket pour voir la conversation.</p>'; return; }
  const transitions = (meta.transitions_support || {})[ticket.statut]
    || (state.meta.transitions_support || {})[ticket.statut] || [];
  const statuts = (meta.statuts || state.meta.statuts || {});
  const messages = (ticket.messages || []).map(m => `<div class="admin-msg ${m.role === 'support' ? 'is-support' : ''} ${m.interne ? 'is-internal' : ''}">
      <small>${esc(m.auteur)} · ${esc(m.role === 'support' ? 'éditeur' : 'client')}${m.interne ? ' · note interne' : ''} · ${dateFmt(m.cree_le)}</small>
      <p>${esc(m.texte)}</p></div>`).join('');
  const actions = transitions.map(statut => `<button type="button" class="admin-btn admin-btn-small" data-ticket-statut="${statut}">${esc(statuts[statut] || statut)}</button>`).join('');
  box.innerHTML = `
    <h2>${esc(ticket.reference)} · ${esc(ticket.sujet)}</h2>
    <p class="admin-note">${esc(ticket.societe_nom || ticket.societe)} · ouvert par ${esc(ticket.ouvert_par)} · ${esc(ticket.nature_libelle)} · ${esc(ticket.priorite_libelle)} (${esc(ticket.priorite)}) · ${esc(ticket.statut_libelle)} · ${dateFmt(ticket.cree_le)}</p>
    <p class="admin-note">Impact : ${esc(ticket.impact_libelle)} · Urgence : ${esc(ticket.urgence_libelle)}</p>
    <div class="admin-thread">${messages}</div>
    <div class="admin-reply">
      <textarea id="ticketReply" placeholder="Réponse au client (ou note interne)…"></textarea>
      <div class="admin-reply-actions">
        <button type="button" class="admin-btn admin-btn-primary admin-btn-small" id="ticketReplySend">Répondre</button>
        <label><input type="checkbox" id="ticketReplyInterne"> Note interne (invisible du client)</label>
        ${actions}
      </div>
    </div>`;
}

/* ---- Facturation : tuile abonnement, échéances, paiements et relances ---- */
function optionsFacturation(table, valeur, vide) {
  let contenu = '';
  if (vide !== undefined && vide !== null) {
    contenu += `<option value=""${valeur ? '' : ' selected'}>${esc(vide)}</option>`;
  }
  contenu += Object.entries(table || {})
    .map(([cle, libelle]) => `<option value="${esc(cle)}"${String(valeur || '') === cle ? ' selected' : ''}>${esc(libelle)}</option>`)
    .join('');
  return contenu;
}

function libelleNiveau(niveau) {
  const trouve = (state.facturationMeta.niveaux || []).find(n => Number(n.niveau) === Number(niveau));
  return trouve ? trouve.libelle : `Relance ${niveau}`;
}

async function loadFacturation() {
  try {
    const data = await api('/api/admin/espaces');
    const fact = data.facturation || {};
    $('#facturationKpis').innerHTML = `
      <div class="admin-kpi"><small>Abonnements</small><strong>${fact.abonnements ?? 0}</strong><em>espaces facturés</em></div>
      <div class="admin-kpi"><small>Revenu mensuel</small><strong>${money(fact.mrr ?? 0)}</strong><em>abonnements actifs, ramenés au mois</em></div>
      <div class="admin-kpi"><small>Encaissé</small><strong>${money(fact.encaisse ?? 0)}</strong><em>paiements enregistrés</em></div>
      <div class="admin-kpi"><small>En retard</small><strong>${money(fact.en_retard ?? 0)}</strong><em>échéances impayées</em></div>`;
    state.espaces = data.espaces || [];
    const params = await api('/api/admin/parametres');
    state.facturationParams = params;
    remplirFacturationParams(params);
    const details = await Promise.all(state.espaces.map(espace =>
      api(`/api/admin/espaces/${encodeURIComponent(espace.cle)}/facturation`).catch(() => null)));
    state.facturation = {};
    state.espaces.forEach((espace, index) => { if (details[index]) state.facturation[espace.cle] = details[index]; });
    const premier = details.find(Boolean);
    if (premier) state.facturationMeta = premier.meta || state.facturationMeta;
    renderFacturation();
  } catch (error) { toast(error.message, true); }
}

function renderFacturation() {
  const box = $('#facturationList');
  const espaces = state.espaces || [];
  if (!espaces.length) { box.innerHTML = '<p class="admin-empty">Aucun espace à facturer.</p>'; return; }
  box.innerHTML = espaces.map(espace => {
    const fiche = state.facturation[espace.cle];
    if (!fiche) {
      return `<article class="admin-tuile"><div class="admin-item-main"><strong>${esc(espace.nom)}</strong>
        <small>Facturation indisponible pour cet espace.</small></div></article>`;
    }
    return tuileFacturation(fiche);
  }).join('');
}

function tuileFacturation(f) {
  const cle = f.espace.cle;
  const abo = f.abonnement || {};
  const totaux = f.totaux || {};
  const meta = f.meta || state.facturationMeta || {};
  const cycles = meta.cycles || {};
  // Une date de début manquante rend l’échéancier incalculable : annoncer « à jour »
  // laisserait croire que tout est payé alors que rien n’est vérifiable.
  const incomplet = Boolean(totaux.defini) && !totaux.complet;
  const etat = incomplet
    ? '<span class="admin-chip wait">À compléter</span>'
    : totaux.a_jour
      ? '<span class="admin-chip ok">À jour</span>'
      : `<span class="admin-chip late">${totaux.nb_retard} échéance${totaux.nb_retard > 1 ? 's' : ''} en retard · ${money(totaux.retard)}</span>`;

  const echeances = (f.echeancier || []).map(ligne => `<tr class="echeance-${esc(ligne.statut)}">
      <td>${dateFmt(ligne.date)}</td>
      <td>${money(ligne.montant)}</td>
      <td>${money(ligne.paye)}</td>
      <td><span class="admin-echeance ${esc(ligne.statut)}">${esc(ligne.libelle)}</span>${ligne.jours_retard ? ` <small>${ligne.jours_retard} j</small>` : ''}</td>
    </tr>`).join('');
  const tableauEcheances = echeances
    ? `<div class="admin-table-wrap"><table class="admin-table">
        <thead><tr><th>Échéance</th><th>Montant</th><th>Payé</th><th>État</th></tr></thead>
        <tbody>${echeances}</tbody></table></div>`
    : (incomplet
      ? '<p class="admin-empty">Renseignez la <strong>date de début</strong> de l’abonnement (et son montant) pour calculer l’échéancier et savoir ce qui est dû.</p>'
      : '<p class="admin-empty">Définissez un début d’abonnement et un montant pour obtenir l’échéancier.</p>');

  const tarifs = (f.tarifs || []).length > 1
    ? `<p class="admin-note">Historique des tarifs</p><ul class="admin-tarifs">${f.tarifs.map(t =>
        `<li>${dateFmt(t.date_effet)} · ${money(t.montant)} / ${esc(cycles[t.cycle] || t.cycle)}${t.formule ? ' · ' + esc(t.formule) : ''}</li>`).join('')}</ul>`
    : '';

  const paiements = (f.versements || []).map(v => `<li>
      <span class="admin-paiement-date">${dateFmt(v.date)}</span>
      <strong>${money(v.montant)}</strong>
      ${v.moyen ? `<span class="admin-tag info">${esc((meta.moyens || {})[v.moyen] || v.moyen)}</span>` : ''}
      ${v.reference ? `<code>${esc(v.reference)}</code>` : ''}
      ${v.note ? `<small>${esc(v.note)}</small>` : ''}
      <button type="button" class="admin-btn admin-btn-small admin-btn-danger" data-versement-supprimer="${v.id}" data-versement-espace="${esc(cle)}" title="Supprimer ce paiement">×</button>
    </li>`).join('');

  const relances = (f.relances || []).map(r => `<li>${dateFmt(r.date)} · ${esc(libelleNiveau(r.niveau))} · ${r.support === 'courrier' ? 'courrier' : 'e-mail'}${r.envoye ? ' · envoyée' : ''} · ${money(r.montant_du)}
      ${r.destinataire ? `<small>${esc(r.destinataire)}</small>` : ''}</li>`).join('');

  const niveauSuggere = Number(totaux.niveau_suggere || 1);
  const boutonsRelance = (meta.niveaux || []).map(item => `<button type="button" class="admin-btn admin-btn-small${item.niveau === niveauSuggere ? ' admin-btn-primary' : ''}"
      data-relance-niveau="${item.niveau}" data-relance-espace="${esc(cle)}">${esc(item.libelle)}</button>`).join('');

  return `<article class="admin-tuile" data-tuile="${esc(cle)}">
    <header class="admin-tuile-head">
      <div class="admin-item-main">
        <strong>${esc(f.espace.nom)} <code>${esc(cle)}</code></strong>
        <small>${esc(f.espace.compte_principal || 'aucun compte')} · espace ${esc(f.espace.statut || '')} · base ${Math.round((f.espace.taille || 0) / 1024)} Ko</small>
      </div>
      <div class="admin-tuile-etat">${etat}</div>
    </header>

    <section class="admin-tuile-card">
      <h3>Abonnement</h3>
      <form class="admin-form admin-form-tight" data-form-abonnement="${esc(cle)}" autocomplete="off">
        <label><span>Formule</span><input name="formule" maxlength="120" value="${esc(abo.formule || '')}" placeholder="Famille, Pro, Gestionnaire…"></label>
        <label><span>Montant (€)</span><input name="montant" type="number" step="0.01" min="0" value="${Number(abo.montant || 0)}"></label>
        <label><span>Cycle</span><select name="cycle">${optionsFacturation(cycles, abo.cycle || 'mensuel', null)}</select></label>
        <label><span>Début</span><input name="debut" type="date" value="${esc(abo.debut || '')}"></label>
        <label><span>Prochaine échéance</span><input name="prochaine_echeance" type="date" value="${esc(abo.prochaine_echeance || '')}"></label>
        <label><span>Statut</span><select name="statut">${optionsFacturation(meta.statuts || {}, abo.statut || 'actif', null)}</select></label>
        <label><span>Mode de paiement</span><select name="mode_paiement">${optionsFacturation(meta.moyens || {}, abo.mode_paiement || '', '— non précisé —')}</select></label>
        <label><span>Communication / référence</span><input name="communication" maxlength="120" value="${esc(abo.communication || '')}" placeholder="GM-0001"></label>
        <label><span>Date d’effet d’un nouveau montant</span><input name="date_effet" type="date" value=""></label>
        <label class="admin-field-wide"><span>Notes</span><input name="notes" maxlength="400" value="${esc(abo.notes || '')}"></label>
        <div class="admin-form-actions">
          <button type="submit" class="admin-btn admin-btn-primary admin-btn-small">Enregistrer l’abonnement</button>
          <span class="admin-status" data-abonnement-status="${esc(cle)}"></span>
        </div>
      </form>
      <p class="admin-note">Changer le montant ou le cycle ouvre une nouvelle période tarifaire à partir de la date d’effet (aujourd’hui si vide) : les échéances passées gardent leur montant.</p>
      ${tarifs}
    </section>

    <div class="admin-tuile-grid">
      <section class="admin-tuile-card">
        <h3>Situation</h3>
        <div class="admin-mini-kpis">
          <div><small>Dû à ce jour</small><strong>${money(totaux.du || 0)}</strong></div>
          <div><small>Payé</small><strong>${money(totaux.paye || 0)}</strong></div>
          <div><small>En retard</small><strong>${money(totaux.retard || 0)}</strong></div>
          <div><small>${totaux.retard > 0 ? 'Première échéance impayée' : 'Prochaine échéance'}</small><strong>${totaux.prochaine ? dateFmt(totaux.prochaine) : '—'}</strong></div>
        </div>
        ${totaux.credit ? `<p class="admin-note">Avance enregistrée : ${money(totaux.credit)}.</p>` : ''}
        ${tableauEcheances}
      </section>

      <section class="admin-tuile-card">
        <h3>Paiements</h3>
        <form class="admin-form admin-form-tight" data-form-versement="${esc(cle)}" autocomplete="off">
          <label><span>Date</span><input name="date" type="date" value="${new Date().toISOString().slice(0, 10)}" required></label>
          <label><span>Montant (€)</span><input name="montant" type="number" step="0.01" min="0.01" value="${Number(abo.montant || 0)}" required></label>
          <label><span>Moyen</span><select name="moyen">${optionsFacturation(meta.moyens || {}, abo.mode_paiement || '', '— non précisé —')}</select></label>
          <label><span>Référence</span><input name="reference" maxlength="120" placeholder="Virement du 05/12"></label>
          <label class="admin-field-wide"><span>Note</span><input name="note" maxlength="300"></label>
          <div class="admin-form-actions">
            <button type="submit" class="admin-btn admin-btn-primary admin-btn-small">Enregistrer le paiement</button>
            <span class="admin-status" data-versement-status="${esc(cle)}"></span>
          </div>
        </form>
        ${paiements ? `<ul class="admin-paiements">${paiements}</ul>` : '<p class="admin-empty">Aucun paiement enregistré.</p>'}
      </section>
    </div>

    <section class="admin-tuile-card">
      <h3>Relances</h3>
      ${totaux.retard > 0 ? `
        <p class="admin-note">${totaux.nb_retard} échéance${totaux.nb_retard > 1 ? 's' : ''} impayée${totaux.nb_retard > 1 ? 's' : ''} pour ${money(totaux.retard)}.
          Niveau proposé : <strong>${esc(libelleNiveau(niveauSuggere))}</strong>. Choisissez un niveau pour rédiger la relance.</p>
        <div class="admin-relance-niveaux">${boutonsRelance}</div>
        <div id="relance-bloc-${esc(cle)}" class="admin-relance-bloc"></div>`
      : '<p class="admin-empty">Aucune échéance en retard : il n’y a pas de relance à préparer.</p>'}
      ${relances ? `<p class="admin-note">Relances déjà adressées</p><ul class="admin-relances">${relances}</ul>` : ''}
    </section>
  </article>`;
}

async function chargerRelance(cle, niveau) {
  try {
    const data = await api(`/api/admin/espaces/${encodeURIComponent(cle)}/relance?niveau=${niveau}`);
    state.relance = state.relance || {};
    state.relance[cle] = { niveau, relance: data.relance };
    renderRelanceBloc(cle);
  } catch (error) { toast(error.message, true); }
}

function renderRelanceBloc(cle) {
  const bloc = document.getElementById(`relance-bloc-${cle}`);
  const enCours = (state.relance || {})[cle];
  if (!bloc || !enCours) return;
  const relance = enCours.relance;
  const corps = encodeURIComponent(relance.texte || '');
  const objet = encodeURIComponent(relance.objet || '');
  const lienPdf = `/api/admin/espaces/${encodeURIComponent(cle)}/relance?format=pdf&niveau=${enCours.niveau}`;
  const lienMail = `mailto:${encodeURIComponent(relance.destinataire || '')}?subject=${objet}&body=${corps}`;
  bloc.innerHTML = `
    <h4>${esc(relance.niveau_libelle)} — ${money(relance.montant_du)} · ${relance.jours_retard} jours de retard</h4>
    <label class="admin-relance-champ"><span>Destinataire</span>
      <input type="email" id="relanceDestinataire-${esc(cle)}" value="${esc(relance.destinataire || '')}" placeholder="client@exemple.be"></label>
    <label class="admin-relance-champ"><span>Objet</span>
      <input type="text" id="relanceObjet-${esc(cle)}" maxlength="200" value="${esc(relance.objet || '')}"></label>
    <label class="admin-relance-champ"><span>Texte (modifiable)</span>
      <textarea id="relanceTexte-${esc(cle)}" rows="14">${esc(relance.texte || '')}</textarea></label>
    <div class="admin-relance-actions">
      <a class="admin-btn admin-btn-small" href="${lienPdf}" target="_blank" rel="noopener">Lettre PDF</a>
      <a class="admin-btn admin-btn-small" href="${lienMail}">Ouvrir dans ma messagerie</a>
      <button type="button" class="admin-btn admin-btn-primary admin-btn-small" data-relance-envoyer="${esc(cle)}">Envoyer par e-mail</button>
      <button type="button" class="admin-btn admin-btn-small" data-relance-noter="${esc(cle)}">Noter comme envoyée</button>
      <button type="button" class="admin-btn admin-btn-small admin-btn-quiet" data-relance-fermer="${esc(cle)}">Fermer</button>
      <span class="admin-status" id="relanceStatus-${esc(cle)}"></span>
    </div>
    <p class="admin-note">L’envoi direct utilise le serveur SMTP saisi plus haut ; la lettre PDF est à joindre vous-même à un courrier.</p>`;
}

async function enregistrerRelance(cle, envoyer) {
  const enCours = (state.relance || {})[cle];
  if (!enCours) return;
  const status = document.getElementById(`relanceStatus-${cle}`);
  const destinataire = document.getElementById(`relanceDestinataire-${cle}`)?.value || '';
  const objet = document.getElementById(`relanceObjet-${cle}`)?.value || '';
  const texte = document.getElementById(`relanceTexte-${cle}`)?.value || '';
  if (envoyer && !destinataire) { toast('Indiquez l’adresse du destinataire.', true); return; }
  if (status) status.textContent = envoyer ? 'Envoi…' : 'Enregistrement…';
  try {
    const data = await api(`/api/admin/espaces/${encodeURIComponent(cle)}/relances`, {
      method: 'POST',
      json: { niveau: enCours.niveau, support: envoyer ? 'email' : 'courrier', destinataire, objet, texte, envoyer: Boolean(envoyer) },
    });
    toast(data.message || 'Relance enregistrée.');
    delete state.relance[cle];
    await loadFacturation();
  } catch (error) {
    if (status) status.textContent = '';
    toast(error.message, true);
  }
}

function remplirFacturationParams(params) {
  const form = $('#formFacturationParams');
  if (!form || !params) return;
  const emetteur = params.emetteur || {};
  const email = params.email || {};
  ['nom', 'email', 'telephone', 'iban', 'mention'].forEach(champ => {
    const input = form.querySelector(`[name="${champ}"]`);
    if (input) input.value = emetteur[champ] || '';
  });
  ['smtp_server', 'smtp_port', 'sender_name', 'username'].forEach(champ => {
    const input = form.querySelector(`[name="${champ}"]`);
    if (input) input.value = email[champ] ?? '';
  });
  const mdp = form.querySelector('[name="password"]');
  if (mdp) { mdp.value = ''; mdp.placeholder = email.password_set ? 'Mot de passe enregistré (vide = inchangé)' : 'Mot de passe d’application'; }
}

/* ---- Nouveautés ---- */
async function loadNouveautes() {
  try {
    const data = await api('/api/nouveautes');
    const box = $('#adminNouveautes');
    if (!data.disponible) { box.innerHTML = `<p class="admin-empty">${esc(data.motif || 'Journal indisponible.')}</p>`; return; }
    box.innerHTML = (data.mises_a_jour || []).map(v => `<article class="admin-version">
      <header><h3>${esc(v.version)} · ${esc(v.titre)}</h3><span class="admin-tag info">${esc(v.type_libelle)}</span></header>
      <p>${esc(v.resume)}</p>
      ${['nouveautes','ameliorations','correctifs'].filter(k => (v.sections?.[k] || []).length).map(k => `<h4>${k === 'nouveautes' ? 'Nouveautés' : (k === 'ameliorations' ? 'Améliorations' : 'Correctifs')}</h4><ul>${v.sections[k].map(i => `<li>${esc(i)}</li>`).join('')}</ul>`).join('')}
      <p class="admin-note">${esc(v.date)} · ${esc(v.anciennete || '')}</p>
    </article>`).join('');
  } catch (error) { toast(error.message, true); }
}

/* ---- Évènements ---- */
function bindEvents() {
  $('#adminTabs')?.addEventListener('click', event => {
    const bouton = event.target.closest('[data-tab]');
    if (bouton) showTab(bouton.dataset.tab);
  });
  $('#entrerEspace')?.addEventListener('click', async () => {
    try {
      const data = await api('/api/admin/entrer-espace', { method: 'POST', json: {} });
      window.location.href = data.redirection || '/';
    } catch (error) { toast(error.message, true); }
  });
  $('#logoutAdmin')?.addEventListener('click', async () => {
    try {
      await fetch('/auth/logout', { method: 'POST', headers: { 'X-Gesti-CSRF': CSRF_TOKEN } });
    } finally { window.location.href = '/login'; }
  });
  document.addEventListener('click', event => {
    const demandes = event.target.closest('[data-demande-accepter]');
    if (demandes) { accepterDemande(Number(demandes.dataset.demandeAccepter)); return; }
    const refus = event.target.closest('[data-demande-refuser]');
    if (refus) { refuserDemande(Number(refus.dataset.demandeRefuser)); return; }
    const statut = event.target.closest('[data-espace-statut]');
    if (statut) { basculerStatutEspace(statut.dataset.espaceStatut, statut.dataset.actif === '1'); return; }
    const sessions = event.target.closest('[data-espace-sessions]');
    if (sessions) { revoquerSessionsEspace(sessions.dataset.espaceSessions); return; }
    const abo = event.target.closest('[data-espace-abonnement]');
    if (abo) { ouvrirFacturation(abo.dataset.espaceAbonnement); return; }
    const supprimer = event.target.closest('[data-espace-supprimer]');
    if (supprimer) { supprimerEspace(supprimer.dataset.espaceSupprimer); return; }
    const mdp = event.target.closest('[data-compte-mdp]');
    if (mdp) { reinitialiserMotDePasse(Number(mdp.dataset.compteMdp)); return; }
    const actif = event.target.closest('[data-compte-actif]');
    if (actif) {
      api(`/api/admin/comptes/${actif.dataset.compteActif}/actif`, { method: 'POST', json: { actif: actif.dataset.actif === '1' } })
        .then(() => { toast('Compte mis à jour.'); loadComptes(); })
        .catch(error => toast(error.message, true));
      return;
    }
    const sessionsCompte = event.target.closest('[data-compte-sessions]');
    if (sessionsCompte) {
      api(`/api/admin/comptes/${sessionsCompte.dataset.compteSessions}/sessions/revoquer`, { method: 'POST', json: {} })
        .then(() => toast('Sessions fermées.')).catch(error => toast(error.message, true));
      return;
    }
    const supprCompte = event.target.closest('[data-compte-supprimer]');
    if (supprCompte) {
      if (!confirm('Supprimer ce compte ?')) return;
      api(`/api/admin/comptes/${supprCompte.dataset.compteSupprimer}`, { method: 'DELETE' })
        .then(() => { toast('Compte supprimé.'); loadComptes(); }).catch(error => toast(error.message, true));
      return;
    }
    const ticket = event.target.closest('[data-ticket]');
    if (ticket) { openTicket(Number(ticket.dataset.ticket)); return; }
    const ticketStatut = event.target.closest('[data-ticket-statut]');
    if (ticketStatut && state.ticketId) {
      api(`/api/admin/tickets/${state.ticketId}/statut`, { method: 'POST', json: { statut: ticketStatut.dataset.ticketStatut } })
        .then(data => { renderTicketDetail(data.ticket, state.meta); toast('Statut mis à jour.'); loadTickets(); })
        .catch(error => toast(error.message, true));
      return;
    }
    const versement = event.target.closest('[data-versement-ajouter]');
    if (versement) { ajouterVersement(versement.dataset.versementAjouter); return; }
    const supprVersement = event.target.closest('[data-versement-supprimer]');
    if (supprVersement) {
      api(`/api/admin/espaces/${encodeURIComponent(supprVersement.dataset.versementEspace)}/versements/${supprVersement.dataset.versementSupprimer}`, { method: 'DELETE' })
        .then(() => { toast('Versement supprimé.'); loadFacturation(); }).catch(error => toast(error.message, true));
    }
  });
  document.addEventListener('click', event => {
    if (event.target.id === 'ticketReplySend' && state.ticketId) {
      const texte = $('#ticketReply')?.value || '';
      const interne = Boolean($('#ticketReplyInterne')?.checked);
      api(`/api/admin/tickets/${state.ticketId}/messages`, { method: 'POST', json: { texte, interne } })
        .then(data => { renderTicketDetail(data.ticket, state.meta); toast(interne ? 'Note interne ajoutée.' : 'Réponse envoyée.'); loadTickets(); })
        .catch(error => toast(error.message, true));
    }
  });
  $('#ticketsFiltre')?.addEventListener('change', event => { state.filtres.tickets = event.target.value; loadTickets(); });
  $('#ticketsRefresh')?.addEventListener('click', loadTickets);
  $('#formEspace')?.addEventListener('submit', async event => {
    event.preventDefault();
    const form = event.target;
    const status = $('#formEspaceStatus');
    if (status) status.textContent = 'Création…';
    try {
      const data = await api('/api/admin/espaces', { method: 'POST', json: Object.fromEntries(new FormData(form)) });
      form.reset();
      if (status) status.textContent = '';
      toast('Espace créé.');
      if (data.mot_de_passe) alert(`Espace « ${data.societe.cle} » créé.\n\nMot de passe provisoire pour ${data.compte.email} :\n\n${data.mot_de_passe}`);
      await loadEspaces();
    } catch (error) { if (status) status.textContent = ''; toast(error.message, true); }
  });
  $('#formCompte')?.addEventListener('submit', async event => {
    event.preventDefault();
    const form = event.target;
    const status = $('#formCompteStatus');
    if (status) status.textContent = 'Création…';
    try {
      const data = await api('/api/admin/comptes', { method: 'POST', json: Object.fromEntries(new FormData(form)) });
      form.reset();
      if (status) status.textContent = '';
      toast('Compte créé.');
      if (data.mot_de_passe) alert(`Compte créé pour ${data.compte.email}.\n\nMot de passe provisoire :\n\n${data.mot_de_passe}`);
      await loadComptes();
    } catch (error) { if (status) status.textContent = ''; toast(error.message, true); }
  });

  /* ---- Facturation : abonnement, paiements, relances ---- */
  document.addEventListener('submit', async event => {
    const form = event.target;
    if (!(form instanceof HTMLFormElement)) return;
    if (form.id === 'formFacturationParams') {
      event.preventDefault();
      const status = $('#formFacturationParamsStatus');
      if (status) status.textContent = 'Enregistrement…';
      const brut = Object.fromEntries(new FormData(form));
      const payload = {
        emetteur: { nom: brut.nom, email: brut.email, telephone: brut.telephone, iban: brut.iban, mention: brut.mention },
        email: { smtp_server: brut.smtp_server, smtp_port: brut.smtp_port, sender_name: brut.sender_name, username: brut.username, password: brut.password },
      };
      try {
        const data = await api('/api/admin/parametres', { method: 'PUT', json: payload });
        state.facturationParams = data;
        remplirFacturationParams(data);
        if (status) status.textContent = 'Enregistré.';
        toast('Réglages des relances enregistrés.');
      } catch (error) { if (status) status.textContent = ''; toast(error.message, true); }
      return;
    }
    const abonnement = form.dataset.formAbonnement;
    if (abonnement) {
      event.preventDefault();
      const status = form.querySelector('[data-abonnement-status]');
      if (status) status.textContent = 'Enregistrement…';
      const brut = Object.fromEntries(new FormData(form));
      try {
        const data = await api(`/api/admin/espaces/${encodeURIComponent(abonnement)}/abonnement`, {
          method: 'POST',
          json: {
            formule: brut.formule, montant: brut.montant, cycle: brut.cycle, debut: brut.debut,
            prochaine_echeance: brut.prochaine_echeance, statut: brut.statut,
            mode_paiement: brut.mode_paiement, communication: brut.communication,
            notes: brut.notes, date_effet: brut.date_effet,
          },
        });
        state.facturation[abonnement] = data;
        state.facturationMeta = data.meta || state.facturationMeta;
        renderFacturation();
        toast('Abonnement enregistré.');
      } catch (error) {
        if (status) status.textContent = '';
        toast(error.message, true);
      }
      return;
    }
    const versement = form.dataset.formVersement;
    if (versement) {
      event.preventDefault();
      const status = form.querySelector('[data-versement-status]');
      if (status) status.textContent = 'Enregistrement…';
      const brut = Object.fromEntries(new FormData(form));
      try {
        const data = await api(`/api/admin/espaces/${encodeURIComponent(versement)}/versements`, {
          method: 'POST',
          json: { date: brut.date, montant: brut.montant, moyen: brut.moyen, reference: brut.reference, note: brut.note },
        });
        state.facturation[versement] = data;
        renderFacturation();
        toast('Paiement enregistré.');
      } catch (error) {
        if (status) status.textContent = '';
        toast(error.message, true);
      }
    }
  });

  document.addEventListener('click', event => {
    const niveau = event.target.closest('[data-relance-niveau]');
    if (niveau) { chargerRelance(niveau.dataset.relanceEspace, Number(niveau.dataset.relanceNiveau)); return; }
    const envoyer = event.target.closest('[data-relance-envoyer]');
    if (envoyer) { enregistrerRelance(envoyer.dataset.relanceEnvoyer, true); return; }
    const noter = event.target.closest('[data-relance-noter]');
    if (noter) { enregistrerRelance(noter.dataset.relanceNoter, false); return; }
    const fermer = event.target.closest('[data-relance-fermer]');
    if (fermer) {
      delete (state.relance || {})[fermer.dataset.relanceFermer];
      const bloc = document.getElementById(`relance-bloc-${fermer.dataset.relanceFermer}`);
      if (bloc) bloc.innerHTML = '';
      return;
    }
    if (event.target.id === 'testFacturationEmail') {
      const cible = state.facturationParams?.email?.username || '';
      api('/api/admin/parametres/email/test', { method: 'POST', json: { recipient: cible } })
        .then(data => toast(data.message || 'E-mail de test envoyé.'))
        .catch(error => toast(error.message, true));
    }
  });
  document.addEventListener('change', event => {
    const champ = event.target.closest('[data-parametre]');
    if (champ) { /* réservé : aucun réglage n’est enregistré au fil de la frappe */ }
  });
}

/* ---- Santé / monitoring (super-admin) ---- */
const ko = bytes => `${new Intl.NumberFormat('fr-BE', {maximumFractionDigits: 1}).format((Number(bytes || 0)) / 1024)} Ko`;
async function loadSante() {
  try {
    const d = await api('/api/admin/sante');
    const t = d.timings || {};
    $('#santeKpis').innerHTML = `
      <div class="admin-kpi"><small>Version</small><strong>${esc(d.app_version || '—')}</strong><em>cœur ${esc(d.core_version || '—')} · ${(d.plugins || []).length} plugins</em></div>
      <div class="admin-kpi"><small>Lignes de code</small><strong>${d.code?.total_lines ?? 0}</strong><em>${d.code?.total_files ?? 0} fichiers, hors tests</em></div>
      <div class="admin-kpi"><small>Routes / API</small><strong>${d.routes?.total ?? 0}</strong><em>tous domaines</em></div>
      <div class="admin-kpi"><small>Temps de réponse app</small><strong>${t.median_ms ?? 0} ms</strong><em>médiane · p95 ${t.p95_ms ?? 0} ms · ${t.requests_total ?? 0} requêtes</em></div>
      <div class="admin-kpi"><small>Processus démarré</small><strong>${esc(String(d.process_started_at || '').slice(0, 16).replace('T', ' '))}</strong><em>dernier déploiement ou redémarrage connu</em></div>
      <div class="admin-kpi"><small>Code mort candidat</small><strong>${d.dead_code?.candidates_total ?? 0}</strong><em>à décider, rien supprimé automatiquement</em></div>`;
    const lignes = (obj, fmt) => Object.entries(obj || {}).map(([k, v]) => `<tr><td>${esc(k)}</td><td>${fmt(v)}</td></tr>`).join('');
    $('#santeDetail').innerHTML = `
      <div class="admin-two">
        <div class="admin-card"><h2>Routes les plus lentes (p95, fenêtre récente)</h2>
          <table class="admin-table"><thead><tr><th>Route</th><th>Médiane</th><th>p95</th><th>Max</th><th>Requêtes</th></tr></thead>
          <tbody>${(t.slowest_routes || []).map(r => `<tr><td><code>${esc(r.route)}</code></td><td>${r.median_ms} ms</td><td>${r.p95_ms} ms</td><td>${r.max_ms} ms</td><td>${r.count}</td></tr>`).join('') || '<tr><td colspan="5">Aucune mesure pour le moment.</td></tr>'}</tbody></table>
          <p class="admin-note">${esc(t.note || '')}</p></div>
        <div class="admin-card"><h2>Erreurs récentes (5xx)</h2>
          ${(t.recent_errors || []).length ? (t.recent_errors || []).map(e => `<p><strong>${esc(e.status)}</strong> <code>${esc(e.route)}</code> <small>${esc(e.at)}</small></p>`).join('') : '<p class="admin-empty">Aucune erreur 5xx depuis le démarrage du processus.</p>'}
          <h2>Plugins</h2><p>${(d.plugins || []).map(pl => `${esc(pl.id)} ${esc(pl.version)}`).join(' · ')}</p></div>
      </div>
      <div class="admin-two">
        <div class="admin-card"><h2>Code par type</h2><table class="admin-table"><tbody>${lignes(d.code?.lines_by_type, v => `${v} lignes`)}</tbody></table>
          <h2>Plus gros fichiers</h2><table class="admin-table"><tbody>${(d.code?.largest_files || []).slice(0, 10).map(f => `<tr><td><code>${esc(f.path)}</code></td><td>${f.lines} lignes · ${ko(f.bytes)}</td></tr>`).join('')}</tbody></table></div>
        <div class="admin-card"><h2>Routes par domaine</h2><table class="admin-table"><tbody>${lignes(d.routes?.by_domain, v => v)}</tbody></table></div>
      </div>
      <div class="admin-card"><h2>Espaces, bases et sauvegardes</h2>
        <table class="admin-table"><thead><tr><th>Espace</th><th>Base</th><th>Lignes / tables</th><th>Sauvegardes</th><th>Dernier export</th></tr></thead>
        <tbody>${(d.espaces || []).map(e => `<tr><td>${esc(e.cle)}</td><td>${ko(e.database?.bytes)}</td><td>${e.database?.rows_total ?? 0} / ${e.database?.tables_total ?? 0}</td><td>${e.backups?.count ?? 0} · ${esc(e.backups?.latest_at || 'aucune')}</td><td>${esc(e.database?.last_export_at || 'aucun')}</td></tr>`).join('')}</tbody></table></div>
      <div class="admin-card"><h2>Code mort candidat (inventaire, à décider)</h2>
        <p class="admin-note">${esc(d.dead_code?.note || '')}</p>
        ${(d.dead_code?.candidates || []).length ? `<table class="admin-table"><tbody>${(d.dead_code.candidates || []).map(c => `<tr><td><code>${esc(c.name)}</code></td><td>${esc(c.file)}:${c.line}</td></tr>`).join('')}</tbody></table>` : '<p class="admin-empty">Aucun candidat détecté par recherche d’usages.</p>'}</div>`;
  } catch (error) { toast(error.message, true); }
}


bindEvents();
showTab('overview');
