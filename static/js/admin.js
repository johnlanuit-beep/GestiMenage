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
const state = { tab: 'overview', ticketId: null, tickets: [], espaces: [], demandes: [], comptes: [], filtres: { tickets: 'a_traiter' }, meta: {} };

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
        <button type="button" class="admin-btn admin-btn-small" data-espace-abonnement="${esc(e.cle)}">Abonnement</button>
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

async function editerAbonnement(cle) {
  const espace = (state.espaces || []).find(e => e.cle === cle) || {};
  const abo = espace.abonnement || {};
  const formule = prompt(`Formule d’abonnement pour « ${cle} » (vide pour effacer) :`, abo.formule || '');
  if (formule === null) return;
  const montantTexte = prompt('Montant (€) :', abo.montant ?? 0);
  if (montantTexte === null) return;
  const cycle = prompt('Cycle : mensuel ou annuel', abo.cycle || 'mensuel');
  if (cycle === null) return;
  const echeance = prompt('Prochaine échéance (AAAA-MM-JJ, facultatif) :', abo.prochaine_echeance || '');
  if (echeance === null) return;
  try {
    await api(`/api/admin/espaces/${encodeURIComponent(cle)}/abonnement`, { method: 'POST', json: { formule, montant: montantTexte, cycle, prochaine_echeance: echeance, statut: abo.statut || 'actif' } });
    toast('Abonnement enregistré.');
    await loadEspaces();
  } catch (error) { toast(error.message, true); }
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

/* ---- Facturation ---- */
async function loadFacturation() {
  try {
    const data = await api('/api/admin/espaces');
    const fact = data.facturation || {};
    $('#facturationKpis').innerHTML = `
      <div class="admin-kpi"><small>Abonnements</small><strong>${fact.abonnements ?? 0}</strong><em>espaces facturés</em></div>
      <div class="admin-kpi"><small>Revenu mensuel</small><strong>${money(fact.mrr ?? 0)}</strong><em>somme des abonnements actifs</em></div>
      <div class="admin-kpi"><small>Encaissé</small><strong>${money(fact.encaisse ?? 0)}</strong><em>versements enregistrés</em></div>`;
    const espaces = state.espaces = data.espaces || [];
    $('#facturationList').innerHTML = espaces.map(e => {
      const abo = e.abonnement || {};
      const versements = (e.versements || []).map(v => `<li>${dateFmt(v.date)} · ${money(v.montant)}${v.note ? ' · ' + esc(v.note) : ''}
        <button type="button" class="admin-btn admin-btn-small admin-btn-danger" data-versement-supprimer="${v.id}" data-versement-espace="${esc(e.cle)}">×</button></li>`).join('');
      return `<article class="admin-item">
        <div class="admin-item-main"><strong>${esc(e.nom)} <code>${esc(e.cle)}</code></strong>
          <small>${abo.formule ? esc(abo.formule) + ' · ' + money(abo.montant) + ' / ' + esc(abo.cycle) : 'Aucun abonnement défini'}${abo.prochaine_echeance ? ' · prochaine échéance ' + dateFmt(abo.prochaine_echeance) : ''}</small>
          ${versements ? `<ul class="admin-versements">${versements}</ul>` : ''}
        </div>
        <div class="admin-item-actions">
          <button type="button" class="admin-btn admin-btn-small" data-espace-abonnement="${esc(e.cle)}">Abonnement</button>
          <button type="button" class="admin-btn admin-btn-small" data-versement-ajouter="${esc(e.cle)}">Enregistrer un versement</button>
        </div>
      </article>`;
    }).join('') || '<p class="admin-empty">Aucun espace.</p>';
  } catch (error) { toast(error.message, true); }
}

async function ajouterVersement(cle) {
  const date = prompt('Date du versement (AAAA-MM-JJ) :', new Date().toISOString().slice(0, 10));
  if (date === null) return;
  const montant = prompt('Montant (€) :', '');
  if (montant === null) return;
  const note = prompt('Note (facultatif) :', '');
  if (note === null) return;
  try {
    await api(`/api/admin/espaces/${encodeURIComponent(cle)}/versements`, { method: 'POST', json: { date, montant, note } });
    toast('Versement enregistré.');
    await loadFacturation();
  } catch (error) { toast(error.message, true); }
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
    if (abo) { editerAbonnement(abo.dataset.espaceAbonnement); return; }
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
}

bindEvents();
showTab('overview');
