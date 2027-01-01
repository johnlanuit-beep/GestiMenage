const $ = (selector, root = document) => root.querySelector(selector);
const $$ = (selector, root = document) => [...root.querySelectorAll(selector)];
const state = { year: new Date().getFullYear(), overviewPeriod: 'month', aide: null, aideSearch: '', aideSection: null, nouveautes: null, support: null, supportMeta: null, supportTicket: null, supportTicketId: null, supportNew: false, overviewMonth: new Date().getMonth() + 1, overviewQuarter: Math.floor(new Date().getMonth() / 3) + 1, overviewSemester: new Date().getMonth() < 6 ? 1 : 2, categories: {}, years: [], members: [], savingsAccounts: [], savingsOwner: 'common', savingsType: 'all', editingMemberId: null, editingSavingsId: null, properties: [], propertyMember: 'all', editingPropertyId: null, propertyMarket: null, propertyMarketStale: false, months: [], dashboard: null, monthSummary: null, summaryMonth: new Date().getMonth() + 1, summaryRequest: 0, transactions: [], txView: 'list', txGroupOpen: new Set(), txSelection: new Set(), reconciliationAccountId: null, reconciliationDetail: null, reconciliationSummaries: [], bankImportBatches: [], categorizationRules: [], bankImportPreviewData: null, bankImportMapping: null, bankImportDelimiter: '', recurring: [], editingRecurring: null, importFile: null, importSheets: [], selectedSheet: '', autoRunKey: null, monthKey: null, preparedPeriod: null, editingTransaction: null, openingPromptedFor: null, openingContext: null, rentalPropertyId: null, rental: null, rentalTab: 'current', rentalCreating: false, settings: null, settingsLoaded: false, pivotDay: 1, rentals: [], rentalSearch: '', rentalPayment: null, rentalLetter: null, rentalArchive: null, letterTemplateKey: 'relance', letterTemplateDrafts: {}, letterTemplateDefaults: {}, letterTemplateMeta: [], letterTemplatePlaceholders: [], loans: [], loanMember: 'all', loanSearch: '', editingLoanId: null, loanPayment: null, projects: [], projectMember: 'all', projectSearch: '', editingProjectId: null, projectStep: null, projectStopId: null, projectAutomateId: null, trips: [], tripScope: 'all', tripSearch: '', editingTripId: null, readOnly: false, pets: [], editingPetId: null, petPhoto: '', memberPhoto: '', healthPractitioners: [], healthRecords: [], healthMember: 'all', healthKind: '', healthSearch: '', editingPractitionerId: null, editingHealthRecordId: null, familyTreeOpen: false, householdEvents: [], editingHouseholdEventId: null, departureMemberId: null, insuranceCompanies: [], insurancePolicies: [], insuranceOverview: null, insuranceSearch: '', insuranceScope: 'all', insuranceType: '', editingCompanyId: null, editingPolicyId: null, historyPolicyId: null, editingHistoryId: null, leisures: [], leisureOverview: null, leisureSearch: '', leisureScope: 'all', leisureCategory: '', editingLeisureId: null, historyLeisureId: null, editingLeisureHistoryId: null, alerts: [], alertsCounts: {}, modules: [], settingsTheme: 'visuel', settingsSearch: '' };
const HOME_PROPERTY_TYPES = ['Maison', 'Villa', 'Appartement', 'Immeuble'];
const HOUSEHOLD_LINKS = ['Conjoint(e)', 'Cohabitant(e)', 'Fils', 'Fille', 'Autre enfant', 'Parent', 'Autre'];
const ESTIMATE_FIELDS = new Set(['property_type', 'state', 'surface_m2', 'facades', 'floor_number', 'land_status', 'land_length', 'land_width', 'land_depth', 'land_area_m2', 'occupancy', 'lease_type', 'rent_amount', 'purchase_value', 'purchase_year', 'current_value', 'standing', 'peb', 'equipped_kitchen', 'garage', 'garage_area_m2', 'cellar', 'cellar_area_m2', 'parking_area_m2', 'pool', 'pool_type', 'solar_panels', 'annexes', 'address', 'commune_name', 'nis_code', 'latitude', 'longitude']);
const CURRENT_ACCOUNT_TYPE = 'Compte courant';
const ACCOUNT_TYPES = [CURRENT_ACCOUNT_TYPE, 'Épargne', 'Compte titre', 'Gestion discrétionnaire', 'Compte crypto', 'Compte spécial'];
const ACCOUNT_TYPE_META = {
  'Compte courant': { icon: '⇄', className: 'courant' },
  'Épargne': { icon: '€', className: 'savings' },
  'Compte titre': { icon: '↗', className: 'titres' },
  'Gestion discrétionnaire': { icon: '◈', className: 'gestion' },
  'Compte crypto': { icon: '₿', className: 'crypto' },
  'Compte spécial': { icon: '✦', className: 'special' },
};
const ACCOUNT_TYPE_HINTS = {
  'Compte courant': 'Compte courant : argent disponible au quotidien. Aucun objectif ni montant investi n’est demandé. Vous pouvez le désigner comme compte des opérations du ménage.',
  'Épargne': 'Épargne : suivez le solde et, si vous le souhaitez, un objectif d’épargne.',
  'Compte titre': 'Placement : indiquez la valeur actuelle et, si utile, le montant investi pour suivre la plus-value.',
  'Gestion discrétionnaire': 'Gestion déléguée : indiquez la valeur actuelle et le capital confié pour suivre la performance.',
  'Compte crypto': 'Crypto : indiquez la valeur actuelle et le montant investi pour suivre la plus-value.',
  'Compte spécial': 'Compte dédié à un projet : valeur actuelle, objectif et montant investi facultatifs.',
};
const ACCOUNT_STATUS_META = {
  'Actif': { className: 'active' },
  'Inactif': { className: 'inactive' },
  'Gelé': { className: 'frozen' },
  'Bloqué': { className: 'blocked' },
};
const palette = ['#258c69','#e27b62','#527bc5','#c59645','#69a4a2','#9b7860','#75934f','#9a746f','#5b879a','#b97845'];
const money = value => new Intl.NumberFormat('fr-BE',{style:'currency',currency:'EUR',maximumFractionDigits:2}).format(Number(value||0));
const moneyRound = value => new Intl.NumberFormat('fr-BE',{style:'currency',currency:'EUR',maximumFractionDigits:0}).format(Number(value||0));
const numberFmt = (value, digits = 0) => new Intl.NumberFormat('fr-BE',{maximumFractionDigits:digits}).format(Number(value||0));
const signedMoney = value => `${Number(value) > 0 ? '+' : ''}${money(value)}`;
const shortMoney = value => new Intl.NumberFormat('fr-BE',{notation:'compact',maximumFractionDigits:1}).format(Number(value||0))+' €';
const fmtDate = value => new Intl.DateTimeFormat('fr-BE',{day:'2-digit',month:'short',year:'numeric'}).format(new Date(`${value}T12:00:00`));
const escapeHtml = value => String(value ?? '').replace(/[&<>"']/g, char => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[char]));

const CSRF_TOKEN = document.querySelector('meta[name="csrf-token"]')?.getAttribute('content') || '';

// Mode démo : la base est fictive et strictement en lecture seule. Le serveur refuse déjà
// toute écriture (403) et SQLite est ouvert en lecture seule ; on arrête l’appel ici pour
// expliquer pourquoi plutôt que de laisser une erreur technique brute.
const READONLY_MESSAGE = 'Mode démo — lecture seule : aucune modification n’est possible.';

async function api(url, options = {}) {
  let response;
  const method = String(options.method || 'GET').toUpperCase();
  const milowReadOnlyPost = method === 'POST' && ['/api/modules/milow/ask', '/api/modules/milow/export-pdf', '/api/bank-import/preview', '/api/entretien/restauration-test'].includes(url);
  if (state.readOnly && !milowReadOnlyPost && !['GET', 'HEAD', 'OPTIONS'].includes(method)) {
    const error = new Error(READONLY_MESSAGE);
    error.readOnly = true;
    showToast(error.message, true);
    throw error;
  }
  // Chaque requête porte le jeton CSRF de la session (vérifié sur les modifications).
  const requestOptions = { ...options };
  if (CSRF_TOKEN) requestOptions.headers = { ...(options.headers || {}), 'X-Gesti-CSRF': CSRF_TOKEN };
  try {
    response = await fetch(url, requestOptions);
  } catch (networkError) {
    // « Failed to fetch » ne dit rien à l’utilisateur : le serveur local ne répond pas
    // (application arrêtée, page ouverte sur un ancien port…). On l’explique.
    const error = new Error('Le serveur de l’application ne répond pas. Vérifiez que GestiMénage est lancé sur http://127.0.0.1:5055 puis rechargez la page.');
    error.network = true;
    throw error;
  }
  const data = await response.json().catch(() => ({}));
  if (response.ok && !['GET', 'HEAD', 'OPTIONS', 'DELETE'].includes(method)
      && !url.startsWith('/api/geo')) {
    // Composant adresse : la localisation choisie dans le formulaire en
    // cours d'enregistrement est stockée pour l'entité créée/modifiée
    // (le bien la porte dans sa fiche, entity_type "property" exclu).
    const form = document.querySelector('form[data-geo-pending][data-geo-submitting]');
    if (form) {
      const pendingRaw = form.dataset.geoPending;
      delete form.dataset.geoPending;
      delete form.dataset.geoSubmitting;
      try {
        const pending = JSON.parse(pendingRaw);
        const idFromUrl = (url.match(/(\d+)(?:\/|$)/g) || [])
          .map(part => part.replace(/\D/g, '')).filter(Boolean).pop();
        const entityId = data.id || idFromUrl;
        if (pending.entity_type && pending.entity_type !== 'property' && entityId) {
          fetch('/api/geo-locations', {
            method: 'PUT',
            headers: { 'Content-Type': 'application/json', 'X-Gesti-CSRF': CSRF_TOKEN },
            body: JSON.stringify({ ...pending, entity_id: Number(entityId) }),
          }).catch(() => {});
        }
      } catch (e) { /* localisation facultative : jamais bloquante */ }
    }
  }
  if (!response.ok) {
    if (response.status === 401 && data.auth_required) {
      // Session expirée ou déconnectée : retour à l’écran de connexion.
      const nextPath = window.location.pathname + window.location.search;
      window.location.href = `/login?next=${encodeURIComponent(nextPath)}`;
    }
    const error = new Error(data.error || 'Une erreur est survenue.');
    error.status = response.status;
    error.data = data;
    throw error;
  }
  return data;
}

// Options des sections latérales restantes : Emprunts. Projets, Voyages,
// Loisirs, Protection et Santé sont pilotés par leurs plugins ; les anciennes
// clés assurances/sante ne servent plus qu'à l'activation initiale.
const SIDEBAR_OPTIONS_DEFAULT = { emprunts: true, assurances: true, projets: true, voyages: false, loisirs: true, sante: true };

// Panneau latéral allégé : une famille se replie d’un clic sur sa légende, et
// l’état est mémorisé par navigateur. Au premier passage, seule la famille de
// l’écran en cours est ouverte : le menu tient alors en cinq lignes.
const NAV_FAMILLES_CLE = 'gestimenage_nav_familles';

function navFamillesStockees() {
  try {
    const brut = JSON.parse(localStorage.getItem(NAV_FAMILLES_CLE) || '{}');
    return brut && typeof brut === 'object' && !Array.isArray(brut) ? brut : {};
  } catch (error) {
    // Navigation privée ou stockage refusé : on garde l’état en mémoire seulement.
    return {};
  }
}

function navFamillesEnregistrer(etat) {
  try { localStorage.setItem(NAV_FAMILLES_CLE, JSON.stringify(etat)); } catch (error) { /* sans stockage */ }
}

function familleDeLaVue(nom) {
  const item = nom === 'module'
    ? $(`.nav-item[data-module-nav="${state.moduleActive || ''}"]`)
    : $(`.nav-item[data-view="${nom}"]`);
  const famille = item ? item.closest('.nav-group') : null;
  return famille ? (famille.dataset.navGroup || '') : '';
}

// Une famille du menu sans aucune entrée visible disparaît : c'est le
// cas de Projets & Loisirs quand aucun de ses trois plugins n'est
// activé, et de Protection & Santé quand ni Protection ni Santé ne
// l'est. Dès qu'au moins un module de la famille est activé, la
// branche revient avec uniquement les entrées des modules activés.
function appliquerVisibiliteFamillesNav() {
  $$('.nav-group').forEach(famille => {
    const visible = famille.querySelector('.nav-item:not([hidden])');
    famille.hidden = !visible;
  });
}

function appliquerFamillesNav(forcees) {
  const stockees = { ...navFamillesStockees(), ...(forcees || {}) };
  const active = familleDeLaVue(state.vueActive || 'overview');
  $$('.nav-group').forEach(famille => {
    const cle = famille.dataset.navGroup || '';
    const ouverte = typeof stockees[cle] === 'boolean' ? stockees[cle] : cle === active;
    famille.classList.toggle('is-collapsed', !ouverte);
    famille.classList.toggle('has-active', cle === active);
    const bouton = famille.querySelector('.nav-caption');
    if (bouton) bouton.setAttribute('aria-expanded', ouverte ? 'true' : 'false');
  });
  const global = $('#navToggleAll');
  if (global) {
    const toutesOuvertes = $$('.nav-group:not([hidden])').every(famille => !famille.classList.contains('is-collapsed'));
    global.textContent = toutesOuvertes ? 'Tout replier' : 'Tout déplier';
    global.setAttribute('aria-pressed', toutesOuvertes ? 'true' : 'false');
  }
}

function basculerFamilleNav(cle) {
  const famille = $(`.nav-group[data-nav-group="${cle}"]`);
  if (!famille) return;
  const etat = navFamillesStockees();
  etat[cle] = famille.classList.contains('is-collapsed');
  navFamillesEnregistrer(etat);
  appliquerFamillesNav(etat);
}

function basculerToutesFamilles() {
  const toutesOuvertes = $$('.nav-group').every(famille => !famille.classList.contains('is-collapsed'));
  const etat = {};
  $$('.nav-group').forEach(famille => { etat[famille.dataset.navGroup || ''] = !toutesOuvertes; });
  navFamillesEnregistrer(etat);
  appliquerFamillesNav(etat);
}

function ouvrirFamilleDeLaVue(nom) {
  const cle = familleDeLaVue(nom);
  if (!cle) return;
  const famille = $(`.nav-group[data-nav-group="${cle}"]`);
  if (!famille || !famille.classList.contains('is-collapsed')) return;
  const etat = navFamillesStockees();
  etat[cle] = true;
  navFamillesEnregistrer(etat);
}

function applySidebarOptions(options) {
  const merged = { ...SIDEBAR_OPTIONS_DEFAULT, ...(options || {}) };
  let hideActive = false;
  $$('.nav-item[data-option]').forEach(button => {
    const key = button.dataset.option;
    // Projets, Voyages, Loisirs, Protection (anciennes Assurances) et
    // Santé sont pilotés par leurs plugins, pas par les options des
    // sections : les anciens écrans ne s'affichent plus.
    const enabled = ['projets', 'voyages', 'loisirs', 'assurances', 'sante'].includes(key) ? false : merged[key] !== false;
    button.hidden = !enabled;
    if (!enabled && button.classList.contains('active')) hideActive = true;
  });
  // Si la vue en cours est masquée, l’application revient à la Vue d’ensemble.
  if (hideActive) setView('overview');
  appliquerVisibiliteFamillesNav();
  const separator = $('.nav-separator');
  if (separator) separator.hidden = false;
}

function renderSidebarOptions(options, meta) {
  const list = $('#sidebarOptionsList');
  if (!list) return;
  const merged = { ...SIDEBAR_OPTIONS_DEFAULT, ...(options || {}) };
  const entries = Array.isArray(meta) && meta.length ? meta : [
    { key: 'emprunts', label: 'Emprunts', hint: 'Gestion des crédits et des rentings financiers du foyer et des membres.' },
  ];
  const pluginKeys = ['projets', 'voyages', 'loisirs', 'assurances', 'sante'];
  list.innerHTML = entries.filter(entry => !pluginKeys.includes(entry.key)).map(entry => `<label class="option-toggle">
    <input type="checkbox" data-sidebar-option="${escapeHtml(entry.key)}" ${merged[entry.key] !== false ? 'checked' : ''}>
    <span class="option-toggle-body"><strong>${escapeHtml(entry.label)}</strong><small>${escapeHtml(entry.hint || '')}</small></span>
    <span class="switch" aria-hidden="true"></span>
  </label>`).join('');
  const badge = $('#optionsBadge');
  if (badge) {
    const visibleEntries = entries.filter(entry => !pluginKeys.includes(entry.key));
    const enabled = visibleEntries.filter(entry => merged[entry.key] !== false).length;
    badge.textContent = `${enabled} / ${visibleEntries.length} ACTIVES`;
  }
}

async function saveSidebarOptions() {
  const status = $('#sidebarOptionsStatus');
  const checkboxes = $$('#sidebarOptionsList [data-sidebar-option]');
  if (!checkboxes.length) return;
  const payload = {};
  checkboxes.forEach(box => { payload[box.dataset.sidebarOption] = box.checked; });
  if (state.readOnly) {
    // Démo : l’option est appliquée pour la visite, sans être enregistrée.
    applySidebarOptions(payload);
    if (status) status.textContent = 'Mode démo : option appliquée pour la visite (non enregistrée).';
    showToast('Mode démo — le menu latéral suit votre choix, sans être enregistré.');
    return;
  }
  if (status) status.textContent = 'Enregistrement…';
  try {
    const data = await api('/api/settings', {
      method: 'PUT', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ sidebar_options: payload }),
    });
    state.settings = data;
    applySidebarOptions(data.sidebar_options || payload);
    renderSidebarOptions(data.sidebar_options || payload, data.sidebar_options_meta);
    if (status) status.textContent = 'Options enregistrées : le menu latéral est mis à jour.';
    showToast('Options des sections enregistrées.');
  } catch (error) {
    if (status) status.textContent = '';
    showToast(error.message, true);
  }
}


// Modules internes intégrés au shell : activation par foyer, menu construit
// depuis les manifestes, vue montée dans la zone de contenu de l'application.
// Un module ne rend jamais sa propre page : le cœur lui fournit l'hôte
// #moduleViewHost, la barre latérale, l'en-tête, le thème et les patterns
// graphiques ; le module fournit un fragment HTML et un script qui
// s'enregistre via window.GestiModules.register(id, { mount }).
const moduleRenderers = {};
const moduleScriptPromises = {};
let moduleUnmount = null;
let moduleMountToken = 0;

window.GestiModules = {
  register(id, renderer) {
    if (id && renderer && typeof renderer.mount === 'function') {
      moduleRenderers[id] = renderer;
    }
  },
};
document.dispatchEvent(new CustomEvent('gestimenage:modules-ready'));

function moduleById(id) {
  return (state.modules || []).find(item => item.id === id) || null;
}

function moduleIconSvg(icon) {
  if (icon === 'checklist') {
    return '<svg viewBox="0 0 24 24"><path d="M9 6h11M9 12h11M9 18h11"/><path d="m3.5 6 1.4 1.4 2.6-2.6M3.5 12l1.4 1.4 2.6-2.6M3.5 18l1.4 1.4 2.6-2.6"/></svg>';
  }
  if (icon === 'play') {
    return '<svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="9"/><path d="m10 8 6 4-6 4z"/></svg>';
  }
  if (icon === 'globe') {
    return '<svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3c2.5 2.6 3.8 5.7 3.8 9S14.5 18.4 12 21c-2.5-2.6-3.8-5.7-3.8-9S9.5 5.6 12 3z"/></svg>';
  }
  if (icon === 'shield') {
    return '<svg viewBox="0 0 24 24"><path d="M12 3 5 6v6c0 4.4 3 8 7 9 4-1 7-4.6 7-9V6z"/><path d="m9 12 2 2 4-4"/></svg>';
  }
  if (icon === 'percent') {
    return '<svg viewBox="0 0 24 24"><path d="M19 5 5 19"/><circle cx="7" cy="7" r="2.5"/><circle cx="17" cy="17" r="2.5"/></svg>';
  }
  if (icon === 'umbrella') {
    return '<svg viewBox="0 0 24 24"><path d="M12 3a9 9 0 0 1 9 9H3a9 9 0 0 1 9-9z"/><path d="M12 12v6a3 3 0 0 0 6 0"/></svg>';
  }
  if (icon === 'heart') {
    return '<svg viewBox="0 0 24 24"><path d="M12 21s-7-4.6-7-10a4 4 0 0 1 7-2.6A4 4 0 0 1 19 11c0 5.4-7 10-7 10z"/><path d="M12 11v4M10 13h4"/></svg>';
  }
  if (icon === 'wrench') {
    return '<svg viewBox="0 0 24 24"><path d="M14.7 6.3a4.5 4.5 0 0 0-6 6L3 18l3 3 5.7-5.7a4.5 4.5 0 0 0 6-6L14 13l-3-3 3.7-3.7z"/></svg>';
  }
  if (icon === 'compass') {
    return '<svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="9"/><path d="m15.5 8.5-2 5-5 2 2-5z"/></svg>';
  }
  if (icon === 'home') {
    return '<svg viewBox="0 0 24 24"><path d="m4 11 8-7 8 7"/><path d="M6 9.5V20h12V9.5"/><path d="M10 20v-5h4v5"/></svg>';
  }
  if (icon === 'car') {
    return '<svg viewBox="0 0 24 24"><path d="M4 16v3a1 1 0 0 0 1 1h1a1 1 0 0 0 1-1v-1h10v1a1 1 0 0 0 1 1h1a1 1 0 0 0 1-1v-3"/><path d="M3 16l1.7-5.1A2 2 0 0 1 6.6 9.5h10.8a2 2 0 0 1 1.9 1.4L21 16"/><path d="M3 16h18"/><circle cx="7" cy="13.5" r=".6"/><circle cx="17" cy="13.5" r=".6"/></svg>';
  }
  if (icon === 'bolt') {
    return '<svg viewBox="0 0 24 24"><path d="M13 2 4.5 13.5H11L9.5 22 19 10h-6.5z"/></svg>';
  }
  if (icon === 'leaf') {
    return '<svg viewBox="0 0 24 24"><path d="M5 19C5 10 11 4 20 4c0 9-6 15-15 15z"/><path d="M5 19c3-6 7-10 12-12"/></svg>';
  }
  if (icon === 'plug') {
    return '<svg viewBox="0 0 24 24"><path d="M9 3v5M15 3v5"/><path d="M6 8h12v3a6 6 0 0 1-12 0z"/><path d="M12 17v4"/></svg>';
  }
  if (icon === 'folder') {
    return '<svg viewBox="0 0 24 24"><path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/><path d="M12 11v5M9.5 13.5h5"/></svg>';
  }
  if (icon === 'sparkle') {
    return '<svg viewBox="0 0 24 24"><path d="M12 3l1.8 5.2L19 10l-5.2 1.8L12 17l-1.8-5.2L5 10l5.2-1.8z"/><path d="M19 15l.9 2.1L22 18l-2.1.9L19 21l-.9-2.1L16 18l2.1-.9z"/></svg>';
  }
  return '<svg viewBox="0 0 24 24"><rect x="3" y="3" width="18" height="18" rx="3"/><path d="M8 12h8M12 8v8"/></svg>';
}

function renderModuleNav(modules) {
  $$('[data-module-nav]').forEach(item => item.remove());
  (modules || []).forEach(entry => {
    const integration = entry.integration || {};
    if (!entry.enabled || !entry.loaded || integration.mode !== 'integrated') return;
    const group = $(`.nav-group[data-nav-group="${integration.group || entry.menu?.group || ''}"]`);
    if (!group) return;
    const button = document.createElement('button');
    button.type = 'button';
    button.className = 'nav-item';
    button.dataset.view = 'module';
    button.dataset.moduleNav = entry.id;
    button.innerHTML = `<span class="nav-icon">${moduleIconSvg(integration.icon)}</span>${escapeHtml(integration.label || entry.label)}`;
    if (state.vueActive === 'module' && state.moduleActive === entry.id) {
      button.classList.add('active');
    }
    // Dans chaque famille, les modules suivent l'ordre de la liste
    // blanche : Projets, Voyages, Loisirs, puis Protection, Santé.
    group.appendChild(button);
  });
  appliquerVisibiliteFamillesNav();
}

function applyModules(modules) {
  state.modules = Array.isArray(modules) ? modules : [];
  renderModuleNav(state.modules);
  const vacances = moduleById('vacances');
  const panel = $('#moduleVacancesPanel');
  if (vacances && vacances.enabled) loadModuleVacancesTile();
  else if (panel) panel.hidden = true;
  const loisirs = moduleById('loisirs');
  const loisirsPanel = $('#moduleLoisirsPanel');
  if (loisirs && loisirs.enabled) loadModuleLoisirsTile();
  else if (loisirsPanel) loisirsPanel.hidden = true;
  const projets = moduleById('projets');
  const projetsPanel = $('#moduleProjetsPanel');
  if (projets && projets.enabled) loadModuleProjetsTile();
  else if (projetsPanel) projetsPanel.hidden = true;
  const protection = moduleById('protection');
  const protectionPanel = $('#moduleProtectionPanel');
  if (protection && protection.enabled) loadModuleProtectionTile();
  else if (protectionPanel) protectionPanel.hidden = true;
  const sante = moduleById('sante');
  const santePanel = $('#moduleSantePanel');
  if (sante && sante.enabled) loadModuleSanteTile();
  else if (santePanel) santePanel.hidden = true;
  const fiscal = moduleById('fiscal');
  const fiscalPanel = $('#moduleFiscalPanel');
  if (fiscal && fiscal.enabled) loadModuleFiscalTile();
  else if (fiscalPanel) fiscalPanel.hidden = true;
  const pension = moduleById('pension');
  const pensionPanel = $('#modulePensionPanel');
  if (pension && pension.enabled) loadModulePensionTile();
  else if (pensionPanel) pensionPanel.hidden = true;
  const milow = moduleById('milow');
  if (milow && milow.enabled && milow.loaded) {
    loadModuleScript(milow)
      .then(renderer => { if (renderer.mountFloating) renderer.mountFloating(); })
      .catch(() => {});
  } else if (window.MilowAssistant) {
    window.MilowAssistant.unmountFloating();
  }
  if (state.vueActive === 'module') {
    const active = moduleById(state.moduleActive);
    if (!active || !active.enabled) setView('overview');
    else renderModuleNav(state.modules);
  }
}

function unmountModuleView() {
  moduleMountToken += 1;
  if (typeof moduleUnmount === 'function') {
    try { moduleUnmount(); } catch (error) { /* démontage best effort */ }
  }
  moduleUnmount = null;
  state.moduleActive = null;
  state.moduleSubroute = '';
}

function loadModuleScript(entry) {
  const src = entry.integration && entry.integration.script;
  if (!src) return Promise.reject(new Error('Script du module introuvable.'));
  if (moduleRenderers[entry.id]) return Promise.resolve(moduleRenderers[entry.id]);
  if (!moduleScriptPromises[entry.id]) {
    moduleScriptPromises[entry.id] = new Promise((resolve, reject) => {
      const script = document.createElement('script');
      script.src = src;
      script.async = true;
      script.onload = () => {
        if (moduleRenderers[entry.id]) resolve(moduleRenderers[entry.id]);
        else reject(new Error('Le module ne s’est pas enregistré dans l’application.'));
      };
      script.onerror = () => reject(new Error('Le script du module n’a pas pu être chargé.'));
      document.head.appendChild(script);
    });
  }
  return moduleScriptPromises[entry.id];
}

async function fetchModuleFragment(entry) {
  const response = await fetch(entry.integration.fragment, {
    headers: CSRF_TOKEN ? { 'X-Gesti-CSRF': CSRF_TOKEN } : {},
    credentials: 'same-origin',
  });
  const text = await response.text();
  if (!response.ok) {
    let message = 'La vue du module n’a pas pu être chargée.';
    try { message = JSON.parse(text).error || message; } catch (error) { /* fragment non JSON */ }
    const failure = new Error(message);
    failure.status = response.status;
    throw failure;
  }
  return text;
}

function activateShellView(name, breadcrumb) {
  $$('.view').forEach(view => view.classList.toggle('active', view.id === `view-${name}`));
  $$('.nav-item').forEach(button => {
    const isModule = button.dataset.moduleNav;
    button.classList.toggle(
      'active',
      name === 'module' ? isModule === state.moduleActive : (!isModule && button.dataset.view === name),
    );
  });
  $$('.top-nav-icon').forEach(button => {
    const actif = name !== 'module' && button.dataset.view === name;
    button.classList.toggle('active', actif);
    if (actif) button.setAttribute('aria-current', 'page'); else button.removeAttribute('aria-current');
  });
  state.vueActive = name;
  ouvrirFamilleDeLaVue(name);
  appliquerFamillesNav();
  $('#breadcrumbTitle').textContent = breadcrumb;
  $('#sidebar').classList.remove('open');
}

async function showModuleView(moduleId, subroute = '', options = {}) {
  const entry = moduleById(moduleId);
  if (!entry || !entry.enabled || !entry.loaded || !entry.integration) {
    showToast('Cette option n’est pas activée pour ce foyer. Activez-la dans Paramètres > Plugins.', true);
    setView('parametres', { ...options, settingsTheme: 'plugins' });
    return;
  }
  const route = `module/${moduleId}${subroute ? `/${subroute}` : ''}`;
  if (options.push) history.pushState(null, '', `#${route}`);
  unmountModuleView();
  const token = moduleMountToken;
  state.moduleActive = moduleId;
  state.moduleSubroute = subroute;
  activateShellView('module', entry.integration.label || entry.label);
  const host = $('#moduleViewHost');
  if (!host) return;
  host.innerHTML = `<section class="panel property-empty"><div class="empty-state">
    <div class="empty-illustration">✈️</div>
    <strong>Chargement de ${escapeHtml(entry.label)}…</strong>
    <span>La vue se charge dans GestiMénage.</span>
  </div></section>`;
  try {
    const [fragment, renderer] = await Promise.all([
      fetchModuleFragment(entry),
      loadModuleScript(entry),
    ]);
    if (token !== moduleMountToken || state.moduleActive !== moduleId) return;
    host.innerHTML = fragment;
    const cleanup = renderer.mount(host, {
      api,
      money,
      escapeHtml,
      fmtDate,
      showToast,
      readOnly: state.readOnly,
      csrfToken: CSRF_TOKEN,
      module: entry,
      subroute,
      navigate: nextSubroute => showModuleView(moduleId, nextSubroute || '', { push: true }),
    });
    moduleUnmount = typeof cleanup === 'function' ? cleanup : null;
  } catch (error) {
    if (token !== moduleMountToken) return;
    host.innerHTML = `<div class="page-heading"><div>
      <p class="eyebrow">MODULE INTÉGRÉ</p><h1>${escapeHtml(entry.label)}</h1>
      <p class="page-subtitle">${escapeHtml(error.message)}</p></div></div>
      <section class="panel property-empty"><div class="empty-state">
        <strong>Vue indisponible</strong>
        <span>Le module reste activé ; réessayez ou revenez à la Vue d’ensemble.</span>
        <button type="button" class="button button-quiet" data-go="overview">Vue d’ensemble</button>
      </div></section>`;
    const back = host.querySelector('[data-go="overview"]');
    if (back) back.addEventListener('click', () => setView('overview', { push: true }));
  }
}

function routeFromHash() {
  const hash = String(window.location.hash || '').replace(/^#/, '');
  if (!hash || hash === 'overview') { setView('overview'); return; }
  const moduleMatch = hash.match(/^module\/([a-z0-9_-]+)(?:\/(.*))?$/i);
  if (moduleMatch) {
    showModuleView(moduleMatch[1], moduleMatch[2] || '');
    return;
  }
  if (hash === 'projets') { showModuleView('projets', ''); return; }
  if (hash === 'loisirs') { showModuleView('loisirs', ''); return; }
  if (hash === 'assurances' || hash === 'protection') { showModuleView('protection', ''); return; }
  if (hash === 'sante') { showModuleView('sante', ''); return; }
  const settingsMatch = hash.match(/^parametres(?:\/(.+))?$/);
  if (settingsMatch) {
    const target = settingsMatch[1] || '';
    const themeMatch = target.match(/^theme-(visuel|produit|plugins|connexion|donnees)$/);
    if (themeMatch) { setView('parametres', { settingsTheme: themeMatch[1] }); return; }
    if (/^settings[A-Za-z]+Panel$/.test(target)) { setView('parametres', { settingsPanel: target }); return; }
    setView('parametres'); return;
  }
  const knownViews = ['transactions', 'recurring', 'household', 'comptes', 'patrimoine', 'locations', 'emprunts', 'aide', 'nouveautes', 'support', 'parametres'];
  setView(knownViews.includes(hash) ? hash : 'overview');
}

function renderModules(modules) {
  const list = $('#modulesList');
  if (!list) return;
  const entries = Array.isArray(modules) ? modules : [];
  list.innerHTML = entries.map(entry => `<label class="option-toggle">
    <input type="checkbox" data-module-option="${escapeHtml(entry.id)}" ${entry.enabled ? 'checked' : ''} ${entry.loaded ? '' : 'disabled'}>
    <span class="option-toggle-body"><strong>${escapeHtml(entry.label)}${entry.version ? ` <small>v${escapeHtml(entry.version)}</small>` : ''}</strong><small>${escapeHtml(entry.error || entry.description || '')}</small></span>
    <span class="switch" aria-hidden="true"></span>
  </label>`).join('');
  const badge = $('#modulesBadge');
  if (badge) {
    const enabled = entries.filter(entry => entry.enabled).length;
    badge.textContent = `${enabled} / ${entries.length} ACTIF${enabled > 1 ? 'S' : ''}`;
  }
}

async function saveModules() {
  const status = $('#modulesStatus');
  const checkboxes = $$('#modulesList [data-module-option]');
  if (!checkboxes.length) return;
  const payload = {};
  checkboxes.forEach(box => { payload[box.dataset.moduleOption] = box.checked; });
  if (state.readOnly) {
    if (status) status.textContent = 'Mode démo : les plugins sont consultables, sans être enregistrés.';
    showToast('Mode démo — activation des plugins non enregistrée.');
    return;
  }
  if (status) status.textContent = 'Enregistrement…';
  try {
    const data = await api('/api/settings', {
      method: 'PUT', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ modules_enabled: payload }),
    });
    state.settings = data;
    applyModules(data.modules);
    renderModules(data.modules);
    if (status) status.textContent = 'Plugins enregistrés : le menu est mis à jour.';
    showToast('Plugins du foyer enregistrés.');
  } catch (error) {
    if (status) status.textContent = '';
    showToast(error.message, true);
  }
}

// Paramètres par thèmes : Visuel, Produit et budget, Plugins,
// Connexion et mail, Données et base. Un thème ouvert à la fois, les
// cartes du haut servent de vue d'ensemble, la recherche retrouve une
// tuile dans n'importe quel thème. Liens directs :
// #parametres/theme-plugins, ou l'identifiant d'une tuile.
const SETTINGS_THEMES = ['visuel', 'produit', 'plugins', 'connexion', 'donnees'];

function normalizeSettingsText(value) {
  return String(value || '').toLocaleLowerCase('fr')
    .normalize('NFD').replace(/[\u0300-\u036f]/g, '');
}

function openSettingsTheme(theme, options = {}) {
  const next = SETTINGS_THEMES.includes(theme) ? theme : 'visuel';
  state.settingsTheme = next;
  if (!options.keepSearch) {
    state.settingsSearch = '';
    const search = $('#settingsSearch');
    if (search) search.value = '';
    const status = $('#settingsSearchStatus');
    if (status) status.textContent = '';
    const noResults = $('#settingsNoResults');
    if (noResults) noResults.hidden = true;
    $$('#view-parametres .settings-panel').forEach(panel => { panel.hidden = false; });
  }
  $$('[data-settings-theme-open]').forEach(card => {
    const active = card.dataset.settingsThemeOpen === next && !state.settingsSearch;
    card.classList.toggle('active', active);
    card.setAttribute('aria-pressed', active ? 'true' : 'false');
  });
  $$('[data-settings-theme-section]').forEach(section => {
    section.hidden = state.settingsSearch
      ? !section.querySelector('.settings-panel:not([hidden])')
      : section.dataset.settingsThemeSection !== next;
  });
  if (options.push) history.pushState(null, '', `#parametres/theme-${next}`);
}

function openSettingsPanel(panelId) {
  const panel = document.getElementById(panelId);
  if (!panel || !panel.dataset.settingsTheme) { openSettingsTheme(state.settingsTheme || 'visuel'); return; }
  openSettingsTheme(panel.dataset.settingsTheme);
  window.setTimeout(() => panel.scrollIntoView({ behavior: 'smooth', block: 'start' }), 60);
}

function applySettingsSearch(query) {
  state.settingsSearch = String(query || '').trim();
  const status = $('#settingsSearchStatus');
  const noResults = $('#settingsNoResults');
  if (!state.settingsSearch) {
    openSettingsTheme(state.settingsTheme || 'visuel');
    return;
  }
  const needle = normalizeSettingsText(state.settingsSearch);
  let matches = 0;
  $$('#view-parametres .settings-panel').forEach(panel => {
    const haystack = normalizeSettingsText(
      `${panel.dataset.settingsKeywords || ''} ${panel.textContent || ''}`);
    const visible = haystack.includes(needle);
    panel.hidden = !visible;
    if (visible) matches += 1;
  });
  $$('[data-settings-theme-open]').forEach(card => {
    card.classList.remove('active');
    card.setAttribute('aria-pressed', 'false');
  });
  $$('[data-settings-theme-section]').forEach(section => {
    section.hidden = !section.querySelector('.settings-panel:not([hidden])');
  });
  if (status) {
    status.textContent = matches
      ? `${matches} tuile${matches > 1 ? 's' : ''} trouvée${matches > 1 ? 's' : ''} pour « ${state.settingsSearch} ».`
      : '';
  }
  if (noResults) noResults.hidden = matches > 0;
}

function initSettingsThemes() {
  $$('[data-settings-theme-open]').forEach(card => {
    if (card.dataset.settingsBound) return;
    card.dataset.settingsBound = '1';
    card.addEventListener('click', () => openSettingsTheme(card.dataset.settingsThemeOpen, { push: true }));
  });
  const search = $('#settingsSearch');
  if (search && !search.dataset.settingsBound) {
    search.dataset.settingsBound = '1';
    search.addEventListener('input', () => applySettingsSearch(search.value));
  }
  openSettingsTheme(state.settingsTheme || 'visuel', { keepSearch: Boolean(state.settingsSearch) });
  if (state.settingsSearch) applySettingsSearch(state.settingsSearch);
}

async function loadModuleVacancesTile() {
  const panel = $('#moduleVacancesPanel');
  const text = $('#moduleVacancesText');
  if (!panel || !text) return;
  try {
    const data = await api('/api/modules/vacances/summary');
    if (!data.enabled) { panel.hidden = true; return; }
    const trip = data.next_trip;
    text.textContent = trip
      ? `${trip.title}${trip.destination ? ` · ${trip.destination}` : ''}${trip.start_date ? ` · départ ${fmtDate(trip.start_date)}` : ''} — budget ${money(trip.budget)}, dépensé ${money(trip.spent)}, reste ${money(trip.remaining)}.`
      : 'Aucun voyage à venir. Ouvrez Voyages pour préparer le prochain.';
    panel.hidden = false;
  } catch (error) {
    panel.hidden = true;
  }
}

async function loadModuleLoisirsTile() {
  const panel = $('#moduleLoisirsPanel');
  const text = $('#moduleLoisirsText');
  if (!panel || !text) return;
  try {
    const data = await api('/api/modules/loisirs/summary');
    if (!data.enabled) { panel.hidden = true; return; }
    const names = (data.current || []).map(item =>
      `${item.title}${item.weekday ? ` (${item.weekday}${item.schedule ? ` ${item.schedule}` : ''})` : ''}`).join(', ');
    text.textContent = data.current_count
      ? `${data.current_count} activité(s) en cours${data.monthly ? ` · coût récurrent ${money(data.monthly)}/mois` : ''}${names ? ` — ${names}` : ''}.`
      : (data.upcoming_count
        ? `${data.upcoming_count} activité(s) à venir. Ouvrez Loisirs & activités pour les préparer.`
        : 'Aucune activité en cours. Ouvrez Loisirs & activités pour en ajouter une.');
    panel.hidden = false;
  } catch (error) {
    panel.hidden = true;
  }
}

async function loadModuleProjetsTile() {
  const panel = $('#moduleProjetsPanel');
  const text = $('#moduleProjetsText');
  if (!panel || !text) return;
  try {
    const data = await api('/api/modules/projets/summary');
    if (!data.enabled) { panel.hidden = true; return; }
    const next = (data.next_milestones || []).map(item =>
      `${item.label} (${item.project_title}${item.due_date ? `, ${fmtDate(item.due_date)}` : ''}${item.member_label && item.member_label !== 'Non attribué' ? `, ${item.member_label}` : ''})`).join(' · ');
    const parts = [];
    if (data.current_count) parts.push(`${data.current_count} projet(s) en cours`);
    if (data.upcoming_count) parts.push(`${data.upcoming_count} à venir`);
    if (data.overdue_count) parts.push(`${data.overdue_count} jalon(s) en retard`);
    if (data.at_risk_count) parts.push(`${data.at_risk_count} projet(s) à risque`);
    text.textContent = parts.length
      ? `${parts.join(' · ')}${next ? ` — prochains jalons : ${next}` : ''}.`
      : 'Aucun projet en cours. Ouvrez Projets pour définir un objectif concret.';
    panel.hidden = false;
  } catch (error) {
    panel.hidden = true;
  }
}

async function loadModuleProtectionTile() {
  const panel = $('#moduleProtectionPanel');
  const text = $('#moduleProtectionText');
  if (!panel || !text) return;
  try {
    const data = await api('/api/modules/protection/summary');
    if (!data.enabled) { panel.hidden = true; return; }
    const summary = data.summary || {};
    const next = (data.next_renewals || []).map(item =>
      `${item.label}${item.next_renewal ? ` (${fmtDate(item.next_renewal)})` : ''}`).join(' · ');
    text.textContent = summary.active_policies
      ? `${summary.active_policies} police(s) active(s) · primes ${money(summary.monthly_premiums || 0)}/mois${summary.renewal_soon_count ? ` · ${summary.renewal_soon_count} renouvellement(s) dans les 60 jours` : ''}${next ? ` — prochains : ${next}` : ''}.`
      : 'Aucune police active. Ouvrez Protection pour suivre vos assurances.';
    panel.hidden = false;
  } catch (error) {
    panel.hidden = true;
  }
}

async function loadModuleSanteTile() {
  const panel = $('#moduleSantePanel');
  const text = $('#moduleSanteText');
  if (!panel || !text) return;
  try {
    const data = await api('/api/modules/sante/summary');
    if (!data.enabled) { panel.hidden = true; return; }
    const summary = data.summary || {};
    const next = (data.next_reviews || []).map(item =>
      `${item.title}${item.member_label ? ` (${item.member_label}` : ''}${item.next_review_date ? `${item.member_label ? ', ' : ' ('}${fmtDate(item.next_review_date)}` : ''}${item.member_label || item.next_review_date ? ')' : ''}`).join(' · ');
    text.textContent = summary.active_records
      ? `${summary.active_records} suivi(s) en cours${summary.review_soon_count ? ` · ${summary.review_soon_count} prochain(s) suivi(s) dans les 60 jours` : ''}${next ? ` — prochains : ${next}` : ''}.`
      : 'Aucun suivi médical en cours. Ouvrez Santé pour la ligne du temps de la famille.';
    panel.hidden = false;
  } catch (error) {
    panel.hidden = true;
  }
}

async function loadModuleFiscalTile() {
  const panel = $('#moduleFiscalPanel');
  const text = $('#moduleFiscalText');
  if (!panel || !text) return;
  try {
    const data = await api('/api/modules/fiscal/summary');
    if (!data.enabled) { panel.hidden = true; return; }
    const summary = data.summary || {};
    const next = (summary.next_deadlines || []).map(item =>
      `${item.label} ${item.income_year} le ${fmtDate(item.date)}`).join(' · ');
    text.textContent = summary.latest_income_year
      ? `Revenus ${summary.latest_income_year} : ${summary.latest_status || ''}${summary.checklist_missing ? ` · ${summary.checklist_missing} document(s) manquant(s)` : ''}${next ? ` — ${next}` : ''}.`
      : 'Aucun dossier fiscal. Ouvrez Fiscal pour préparer la déclaration du ménage.';
    panel.hidden = false;
  } catch (error) {
    panel.hidden = true;
  }
}

async function loadModulePensionTile() {
  const panel = $('#modulePensionPanel');
  const text = $('#modulePensionText');
  if (!panel || !text) return;
  try {
    const data = await api('/api/modules/pension/summary');
    if (!data.enabled) { panel.hidden = true; return; }
    const summary = data.summary || {};
    text.textContent = summary.dossiers
      ? `${summary.dossiers} dossier(s) pension${summary.next_first_date ? ` · première date la plus proche : ${fmtDate(summary.next_first_date)}${summary.next_first_member ? ` (${summary.next_first_member})` : ''}` : ''}${summary.refresh_due ? ` · ${summary.refresh_due} donnée(s) MyPension à rafraîchir` : ''}.`
      : 'Aucun dossier pension. Ouvrez Pension pour préparer le départ par membre actif.';
    panel.hidden = false;
  } catch (error) {
    panel.hidden = true;
  }
}

function renderAuthAccount(auth) {
  // Mode démo : le compte « Ghest » est en lecture seule (aucune écriture possible).
  state.readOnly = Boolean(auth && auth.read_only);
  window.__GM_READONLY = state.readOnly;
  applyReadOnlyMode();
  const block = $('#sidebarAccount');
  if (!block) return;
  if (!auth || !auth.required) {
    block.hidden = true;
    return;
  }
  block.hidden = false;
  const name = $('#sidebarAccountName');
  const method = $('#sidebarAccountMethod');
  if (state.readOnly) {
    if (name) name.textContent = 'Ghest (démo)';
    if (method) method.textContent = 'Consultation seule';
    return;
  }
  if (name) name.textContent = auth.email && auth.email !== 'Gestionnaire' ? auth.email : 'Gestionnaire';
  if (method) method.textContent = auth.method === 'google' ? 'Connexion Google' : 'Mot de passe';
  // Multi-clients : le super-administrateur de l’installation retrouve ici l’accès
  // à la console d’administration ; un gestionnaire ne voit jamais ce lien.
  const estAdmin = Boolean(auth.multi && auth.role === 'super-admin');
  const lienAdmin = $('#sidebarAdmin');
  if (lienAdmin) lienAdmin.hidden = !estAdmin;
  if (estAdmin && method) method.textContent = 'Administrateur de l’installation';
  if (estAdmin && name) name.textContent = auth.email || 'Administrateur';
}

// Verrou d’interface du mode démo : bandeau permanent + désactivation des boutons de
// création de la coquille (les boutons rendus dans les listes sont arrêtés par api()).
const READONLY_LOCK_SELECTOR = [
  '#openImport', '#openTransaction', '#emptyAdd', '#openRecurring', '#openMember', '#openSavings', '#openSavingsTop',
  '#openProperty', '#openLoan', '#openProject', '#openTrip', '[data-add]', '[data-new-recurring]',
  '[data-new-member]', '[data-new-savings]', '[data-new-property]', '[data-new-loan]',
  '[data-new-project]', '[data-new-trip]', '[data-prepare-next-month]', '#generateRecurring',
  '#openInsurancePolicy', '#openInsuranceCompany', '#openLeisure', '#openHouseholdEvent',
  '[data-new-insurance-policy]', '[data-new-insurance-company]', '[data-new-leisure]', '[data-new-household-event]',
].join(',');

function applyReadOnlyMode() {
  const active = Boolean(state.readOnly);
  document.body.classList.toggle('demo-readonly', active);
  const banner = $('#demoBanner');
  if (banner) banner.hidden = !active;
  if (!active) return;
  $$(READONLY_LOCK_SELECTOR).forEach(button => {
    button.disabled = true;
    button.title = READONLY_MESSAGE;
  });
}

async function logoutApp() {
  try {
    await fetch('/auth/logout', { method: 'POST', headers: CSRF_TOKEN ? { 'X-Gesti-CSRF': CSRF_TOKEN } : {} });
  } finally {
    window.location.href = '/login';
  }
}

function showToast(message, error = false) {
  const toast = $('#toast');
  toast.textContent = message;
  toast.classList.toggle('error', error);
  toast.classList.add('show');
  clearTimeout(showToast.timer);
  showToast.timer = setTimeout(() => toast.classList.remove('show'), 3300);
}

function selectedMonth() { return Number($('#recurringMonth')?.value || new Date().getMonth() + 1); }

function pivotDayValue() {
  const raw = Number(state.pivotDay ?? state.settings?.pivot_day ?? 1);
  return Math.max(1, Math.min(31, Number.isFinite(raw) ? raw : 1));
}

// Mois en cours, tenant compte du jour pivot défini dans Paramètres :
// jour pivot = 1 → mois calendaire ; avec un pivot au 25, du 1er au 24 le mois
// en cours reste le mois calendaire, à partir du 25 c’est le mois suivant
// (avec passage à l’année suivante en décembre).
function currentPeriod() {
  const now = new Date();
  const year = now.getFullYear();
  const month = now.getMonth() + 1;
  const pivot = pivotDayValue();
  if (pivot > 1 && now.getDate() >= pivot) {
    return month === 12 ? { year: year + 1, month: 1 } : { year, month: month + 1 };
  }
  return { year, month };
}

function maxMonthForYear(year) {
  // Les opérations pouvant être datées dans le futur, tous les mois d’une année
  // restent sélectionnables (bilan, liste des opérations et vue d’ensemble).
  return 12;
}

function maxControlMonthForYear(year) {
  // Génération des récurrences : bornée au mois en cours (ou au mois préparé),
  // pour ne pas créer automatiquement des occurrences trop tôt.
  const today = currentPeriod();
  if (year < today.year) return 12;
  let max = year === today.year ? today.month : 12;
  const prepared = state.preparedPeriod;
  if (prepared && Number(prepared.year) === year) max = Math.max(max, Number(prepared.month));
  return max;
}

// Le sélecteur d’année de la barre supérieure et celui de l’écran Opérations
// partagent la même liste d’années et restent synchronisés.
function renderYearSelectors() {
  const options = state.years.map(year => `<option value="${year}">${year}</option>`).join('');
  ['#yearSelect', '#summaryYear'].forEach(selector => {
    const select = $(selector);
    if (!select) return;
    select.innerHTML = options;
    select.value = String(state.year);
  });
}

function ensureYearOption(year) {
  const value = Number(year);
  if (!Number.isFinite(value)) return;
  if (!state.years.includes(value)) {
    state.years.push(value);
    state.years.sort((a, b) => b - a);
  }
  renderYearSelectors();
}

async function selectYear(year) {
  const value = Number(year);
  if (!Number.isFinite(value) || value === state.year) {
    renderYearSelectors();
    return;
  }
  state.year = value;
  renderYearSelectors();
  populateMonthSelectors();
  if ($('#view-transactions').classList.contains('active')) loadTransactions();
  await refreshDashboard();
  if ($('#view-recurring').classList.contains('active')) loadRecurring();
}

function populateMonthSelectors() {
  const maxMonth = maxMonthForYear(state.year);
  const options = state.months.map((month, index) => `<option value="${index + 1}" ${index + 1 > maxMonth ? 'disabled' : ''}>${month}</option>`).join('');
  const summarySelect = $('#summaryMonth');
  if (summarySelect) {
    summarySelect.innerHTML = options;
    if (state.summaryMonth > maxMonth || state.summaryMonth < 1) state.summaryMonth = maxMonth > 0 ? maxMonth : 1;
    summarySelect.value = String(state.summaryMonth);
  }
  const monthFilter = $('#monthFilter');
  if (monthFilter) {
    const selected = monthFilter.value;
    monthFilter.innerHTML = '<option value="">Tous les mois</option>' + options;
    if (selected === '') {
      // « Tous les mois » est un choix explicite : on le conserve.
      monthFilter.value = '';
    } else if (selected && Number(selected) <= maxMonth) {
      monthFilter.value = selected;
    } else {
      // Mois devenu inaccessible (changement d’année) : on s’aligne sur le bilan du mois
      // au lieu de retomber silencieusement sur toute l’année.
      monthFilter.value = String(state.summaryMonth);
    }
  }
  const controlMax = maxControlMonthForYear(state.year);
  const controlOptions = state.months.map((month, index) => `<option value="${index + 1}" ${index + 1 > controlMax ? 'disabled' : ''}>${month}</option>`).join('');
  const recurringMonth = $('#recurringMonth');
  if (recurringMonth) {
    const today = currentPeriod();
    const desired = Number(recurringMonth.value) || today.month;
    recurringMonth.innerHTML = controlOptions;
    recurringMonth.value = String(Math.max(1, Math.min(controlMax || 1, desired)));
  }
  const recurringQuarter = $('#recurringQuarter');
  if (recurringQuarter) {
    const maxQuarter = controlMax > 0 ? Math.ceil(controlMax / 3) : 0;
    [...recurringQuarter.options].forEach(option => { option.disabled = Number(option.value) > maxQuarter; });
    const selectedQuarter = Number(recurringQuarter.value);
    if (selectedQuarter > maxQuarter || selectedQuarter < 1) recurringQuarter.value = String(Math.max(1, maxQuarter));
  }
  // Sélecteurs de période de la vue d’ensemble.
  const overviewMonth = $('#overviewMonth');
  if (overviewMonth) {
    overviewMonth.innerHTML = options;
    if (state.overviewMonth > maxMonth || state.overviewMonth < 1) state.overviewMonth = maxMonth > 0 ? maxMonth : 1;
    overviewMonth.value = String(state.overviewMonth);
  }
  const overviewQuarter = $('#overviewQuarter');
  if (overviewQuarter) {
    const maxQuarter = maxMonth > 0 ? Math.ceil(maxMonth / 3) : 0;
    [...overviewQuarter.options].forEach(option => { option.disabled = Number(option.value) > maxQuarter; });
    if (state.overviewQuarter > maxQuarter || state.overviewQuarter < 1) state.overviewQuarter = Math.max(1, maxQuarter);
    overviewQuarter.value = String(state.overviewQuarter);
  }
  const overviewSemester = $('#overviewSemester');
  if (overviewSemester) {
    const maxSemester = maxMonth > 0 ? Math.ceil(maxMonth / 6) : 0;
    [...overviewSemester.options].forEach(option => { option.disabled = Number(option.value) > maxSemester; });
    if (state.overviewSemester > maxSemester || state.overviewSemester < 1) state.overviewSemester = Math.max(1, maxSemester);
    overviewSemester.value = String(state.overviewSemester);
  }
}

function setView(name, options = {}) {
  if (name === 'voyages') {
    // Ancien nom de vue : l'option Voyages est la vue intégrée du module.
    showModuleView('vacances', '', options);
    return;
  }
  if (name === 'assurances' || name === 'protection') {
    showModuleView('protection', '', options);
    return;
  }
  if (name === 'sante') {
    showModuleView('sante', '', options);
    return;
  }
  if (name === 'projets' || name === 'loisirs') {
    showModuleView(name, '', options);
    return;
  }
  if (name === 'module') return;
  unmountModuleView();
  if (options.push) history.pushState(null, '', `#${name}`);
  // Une section facultative masquée dans les paramètres renvoie à la Vue d’ensemble.
  const target = name === 'overview' ? null : $(`.nav-item[data-view="${name}"]`);
  if (target && target.hidden) name = 'overview';
  $$('.view').forEach(view => view.classList.toggle('active', view.id === `view-${name}`));
  $$('.nav-item').forEach(button => button.classList.toggle('active', !button.dataset.moduleNav && button.dataset.view === name));
  $$('.top-nav-icon').forEach(button => {
    const actif = button.dataset.view === name;
    button.classList.toggle('active', actif);
    if (actif) button.setAttribute('aria-current', 'page'); else button.removeAttribute('aria-current');
  });
  state.vueActive = name;
  ouvrirFamilleDeLaVue(name);
  appliquerFamillesNav();
  const labels = { overview:'Vue d’ensemble', transactions:'Opérations', recurring:'Récurrences', household:'Mon ménage', comptes:'Comptes', patrimoine:'Patrimoine', locations:'Locations & rentes', emprunts:'Emprunts', assurances:'Protection', protection:'Protection', projets:'Projets', voyages:'Voyages', loisirs:'Loisirs & activités', sante:'Santé', aide:'Aide', nouveautes:'Nouveautés', support:'Support', parametres:'Paramètres' };
  $('#breadcrumbTitle').textContent = labels[name];
  $('#sidebar').classList.remove('open');
  if (name === 'transactions') loadTransactions();
  if (name === 'recurring') loadRecurring();
  if (name === 'household') loadMembers();
  if (name === 'comptes') loadAccountsView();
  if (name === 'patrimoine') loadProperties();
  if (name === 'locations') loadRentals();
  if (name === 'emprunts') loadLoans();
  if (name === 'aide') loadAide();
  if (name === 'nouveautes') loadNouveautes();
  if (name === 'support') loadSupport();
  if (name === 'parametres') {
    if (options.settingsTheme) openSettingsTheme(options.settingsTheme);
    if (options.settingsPanel) openSettingsPanel(options.settingsPanel);
    loadSettings();
  }
}

function categoryOptions(kind, selected = '') {
  return (state.categories[kind] || ['À classer']).map(name => `<option value="${escapeHtml(name)}" ${name===selected?'selected':''}>${escapeHtml(name)}</option>`).join('');
}

function memberOptions(selected = '') {
  return `<option value="">Non attribué</option>${state.members.filter(member => member.active).map(member => `<option value="${escapeHtml(member.name)}" ${member.name===selected?'selected':''}>${escapeHtml(member.name)}</option>`).join('')}`;
}

async function init() {
  const [data, settings] = await Promise.all([api('/api/bootstrap'), api('/api/settings').catch(() => null)]);
  if (settings) { state.settings = settings; state.settingsLoaded = true; applyTheme(settings.theme, false); applyPalette(settings.palette || 'emeraude', false, settings.palette_custom); applySidebarOptions(settings.sidebar_options); applyModules(data.modules || settings.modules); }
  state.pivotDay = Number(data.pivot_day ?? settings?.pivot_day ?? 1) || 1;
  renderAuthAccount(data.auth);
  updateLocationsBadge(data.rental_alerts || 0);
  state.categories = data.categories;
  state.members = data.members;
  state.savingsAccounts = data.savings_accounts || [];
  state.months = data.months;
  const today = currentPeriod();
  const prepared = data.prepared_period || null;
  state.preparedPeriod = prepared ? { year: Number(prepared.year), month: Number(prepared.month) } : null;
  const years = [...(data.years || [])];
  if (!years.includes(today.year)) years.push(today.year);
  if (!years.includes(today.year + 1)) years.push(today.year + 1);
  years.sort((a, b) => b - a);
  state.years = years;
  state.year = years.includes(today.year) ? today.year : years[0];
  renderYearSelectors();
  state.summaryMonth = today.month;
  state.overviewMonth = today.month;
  state.overviewQuarter = Math.floor((today.month - 1) / 3) + 1;
  state.overviewSemester = today.month <= 6 ? 1 : 2;
  populateMonthSelectors();
  // Cohérence d’affichage : la liste d’opérations démarre sur le même mois que le bilan du mois.
  const defaultMonthFilter = $('#monthFilter');
  const defaultSummaryMonth = $('#summaryMonth')?.value;
  if (defaultMonthFilter && defaultSummaryMonth) defaultMonthFilter.value = defaultSummaryMonth;
  const recurringQuarter = $('#recurringQuarter');
  if (recurringQuarter) recurringQuarter.value = String(Math.floor((today.month - 1) / 3) + 1);
  updateRecurringPeriodUI();
  $('#recurringForm [name="category"]').innerHTML = categoryOptions('expense');
  $('#transactionForm [name="member"]').innerHTML = memberOptions();
  $('#recurringForm [name="member"]').innerHTML = memberOptions();
  bindEvents();
  appliquerFamillesNav();
  state.monthKey = `${today.year}-${today.month}`;
  await runAutoRecurring(true);
  await refreshDashboard();
  await checkMonthOpening();
  routeFromHash();
}

function bindEvents() {
  $$('.nav-item:not([data-module-nav]), .top-nav-icon').forEach(button => button.addEventListener('click', () => setView(button.dataset.view, { push: true })));
  $('#sidebar').addEventListener('click', event => {
    const item = event.target.closest('[data-module-nav]');
    if (item) showModuleView(item.dataset.moduleNav, '', { push: true });
  });
  window.addEventListener('hashchange', routeFromHash);
  $$('.nav-caption[data-nav-toggle]').forEach(bouton => bouton.addEventListener('click', () => basculerFamilleNav(bouton.dataset.navToggle)));
  const navGlobal = $('#navToggleAll');
  if (navGlobal) navGlobal.addEventListener('click', basculerToutesFamilles);
  $$('[data-go]').forEach(button => button.addEventListener('click', () => setView(button.dataset.go, { push: true })));
  $('#yearSelect').addEventListener('change', event => selectYear(event.target.value));
  const summaryYearSelect = $('#summaryYear');
  if (summaryYearSelect) summaryYearSelect.addEventListener('change', event => selectYear(event.target.value));
  $('#overviewPeriod').addEventListener('click', handleOverviewPeriodClick);
  ['overviewMonth', 'overviewQuarter', 'overviewSemester'].forEach(id => {
    const select = document.getElementById(id);
    if (select) select.addEventListener('change', handleOverviewPeriodSelect);
  });
  $('#openTransaction').addEventListener('click', () => openTransaction());
  $('#emptyAdd').addEventListener('click', () => openTransaction());
  $$('[data-add]').forEach(button => button.addEventListener('click', () => openTransaction()));
  $('#openRecurring').addEventListener('click', () => openRecurring());
  $$('[data-new-recurring]').forEach(button => button.addEventListener('click', () => openRecurring()));
  $('#openImport').addEventListener('click', () => { clearImport(); $('#importModal').showModal(); });
  $('#mobileMenu').addEventListener('click', () => $('#sidebar').classList.toggle('open'));
  $$('[data-close]').forEach(button => button.addEventListener('click', () => button.closest('dialog').close()));
  $$('.modal').forEach(dialog => dialog.addEventListener('click', event => { if (event.target === dialog) dialog.close(); }));
  $$('[data-kind]').forEach(button => button.addEventListener('click', () => chooseKind(button.dataset.kind)));
  $$('[data-recurring-kind]').forEach(button => button.addEventListener('click', () => chooseRecurringKind(button.dataset.recurringKind)));
  $$('[data-recurring-cadence]').forEach(button => button.addEventListener('click', () => chooseRecurringCadence(button.dataset.recurringCadence)));
  $('#transactionForm').addEventListener('submit', saveTransaction);
  $('#transactionForm [name="amount"]').addEventListener('input', updateAllocationTotal);
  $('#transactionForm [name="account_id"]').addEventListener('change', handleTransactionSourceChange);
  $('#recurringForm').addEventListener('submit', saveRecurring);
  $('#addAllocation').addEventListener('click', () => addAllocationRow());
  $('#allocationsList').addEventListener('input', updateAllocationTotal);
  $('#allocationsList').addEventListener('change', updateAllocationTotal);
  $('#allocationsList').addEventListener('click', event => { if (event.target.closest('.allocation-remove')) { event.target.closest('.allocation-row').remove(); updateAllocationTotal(); } });
  $('#monthFilter').addEventListener('change', handleMonthFilterChange);
  $('#summaryMonth').addEventListener('change', event => selectSummaryMonth(Number(event.target.value), true));
  $('#prevMonth').addEventListener('click', () => selectSummaryMonth(state.summaryMonth - 1, true));
  $('#nextMonth').addEventListener('click', () => selectSummaryMonth(state.summaryMonth + 1, true));
  $('#kindFilter').addEventListener('change', loadTransactions);
  $('#categoryFilter').addEventListener('change', loadTransactions);
  $('#originFilter').addEventListener('change', loadTransactions);
  $('#clearFilters').addEventListener('click', clearTransactionFilters);
  $('#searchTransactions').addEventListener('input', filterTransactionRows);
  $('#transactionRows').addEventListener('click', deleteTransaction);
  $('#transactionRows').addEventListener('click', editTransaction);
  $('#transactionRows').addEventListener('click', validateTransaction);
  $('#transactionRows').addEventListener('click', togglePointage);
  $('#transactionRows').addEventListener('change', handlePointageSelect);
  $$('[data-pointage-batch]').forEach(button => button.addEventListener('click', () => pointageBatch(button.dataset.pointageBatch)));
  $('#pointageBatchClear')?.addEventListener('click', () => { state.txSelection.clear(); updatePointageBatchBar(); renderTransactions(); });
  $('#transactionPointage')?.addEventListener('click', togglePointage);
  $('#reconciliationPanel')?.addEventListener('click', handleMilestoneActions);
  $('#accountControls')?.addEventListener('click', handleMilestoneActions);
  $('#milestoneForm')?.addEventListener('submit', saveMilestone);
  $('#milestoneCancelEdit')?.addEventListener('click', resetMilestoneForm);
  $('#reconciliationClose')?.addEventListener('click', () => { $('#reconciliationPanel').hidden = true; });
  $('#bankImportPreviewButton')?.addEventListener('click', bankImportPreview);
  $('#bankImportFile')?.addEventListener('change', () => { state.bankImportMapping = null; state.bankImportDelimiter = ''; });
  $('#bankImportAccount')?.addEventListener('change', () => { state.bankImportMapping = null; state.bankImportDelimiter = ''; });
  $('#bankImportJournal')?.addEventListener('click', handleBankImportJournalClick);
  $('#ruleForm')?.addEventListener('submit', saveCategorizationRule);
  $('#ruleKind')?.addEventListener('change', renderRuleCategoryOptions);
  $('#ruleCancelEdit')?.addEventListener('click', resetRuleForm);
  $('#rulesList')?.addEventListener('click', handleRuleActions);
  $('#transactionRows').addEventListener('click', convertTransactionToRecurring);
  $('#transactionRows').addEventListener('change', handleTransactionAccountChange);
  $$('[data-prepare-next-month]').forEach(button => button.addEventListener('click', prepareNextMonth));
  $$('[data-tx-view]').forEach(button => button.addEventListener('click', () => setTransactionView(button.dataset.txView)));
  $('#transactionRows').addEventListener('click', handleTransactionGroupClick);
  $('#transactionRows').addEventListener('keydown', event => {
    if (event.key !== 'Enter' && event.key !== ' ') return;
    const row = event.target.closest('[data-group-toggle]');
    if (row) { event.preventDefault(); row.click(); }
  });
  $('#txExpandAll').addEventListener('click', toggleExpandAllGroups);
  $('#recurringList').addEventListener('click', handleRecurringActions);
  $('#generateRecurring').addEventListener('click', () => generateRecurring());
  $('#recurringPeriod').addEventListener('change', updateRecurringPeriodUI);
  $('#openingForm').addEventListener('submit', event => {
    event.preventDefault();
    saveMonthOpening(event.currentTarget.elements.opening.value);
  });
  $('#openingZero').addEventListener('click', () => saveMonthOpening(0));
  $('#openingUseClosing').addEventListener('click', event => {
    const value = Number(event.currentTarget.dataset.value);
    if (Number.isFinite(value)) $('#openingForm').elements.opening.value = String(Math.round(value * 100) / 100);
  });
  $('#editOpening').addEventListener('click', startOpeningInlineEdit);
  $('#monthOpening').addEventListener('click', startOpeningInlineEdit);
  $('#monthOpeningSave').addEventListener('click', saveOpeningInlineEdit);
  $('#monthOpeningCancel').addEventListener('click', cancelOpeningInlineEdit);
  $('#monthOpeningInput').addEventListener('keydown', event => {
    if (event.key === 'Enter') { event.preventDefault(); saveOpeningInlineEdit(); }
    if (event.key === 'Escape') { event.preventDefault(); cancelOpeningInlineEdit(); }
  });
  document.addEventListener('visibilitychange', () => { if (!document.hidden) handleMonthRollover(); });
  window.addEventListener('focus', () => handleMonthRollover());
  $('#openMember').addEventListener('click', () => openMember());
  $$('[data-new-member]').forEach(button => button.addEventListener('click', () => openMember()));
  $('#memberForm').addEventListener('submit', saveMember);
  $('#memberList').addEventListener('click', handleMemberActions);
  $('#householdSocialSummary').addEventListener('click', event => {
    if (event.target.closest('[data-social-refresh]')) refreshSocialReference();
  });
  $$('#memberForm [data-member-tab]').forEach(button => button.addEventListener('click', () => {
    switchMemberTab(button.dataset.memberTab);
    if (button.dataset.memberTab === 'cv') generateMemberCv();
  }));
  $('#memberSocialStatus').addEventListener('change', event => applyMemberSocialMode(event.target.value));
  $('#memberPayrollMode').addEventListener('click', event => {
    const button = event.target.closest('[data-payroll-mode]');
    if (button) updateMemberPayrollMode(button.dataset.payrollMode);
  });
  $('#memberPayrollCompute').addEventListener('click', computeMemberPayroll);
  $('#memberPayrollApply').addEventListener('click', applyMemberPayroll);
  $('#memberCareerCancel').addEventListener('click', closeMemberCareerForm);
  $('#memberCareerSave').addEventListener('click', saveMemberCareer);
  $('#memberEventTrack').addEventListener('click', event => {
    const button = event.target.closest('[data-event-track]');
    if (button) applyMemberEventTrack(button.dataset.eventTrack);
  });
  ['#memberSchoolList', '#memberCareerEvents', '#memberProjectList', '#memberSchoolAdd', '#memberCareerAdd', '#memberProjectAdd']
    .forEach(selector => $(selector)?.addEventListener('click', handleMemberCareerActions));
  $('#memberLanguageList').addEventListener('click', handleMemberLanguageActions);
  $('#memberLanguageAdd').addEventListener('click', () => openMemberLanguageForm());
  $('#memberLanguageCancel').addEventListener('click', closeMemberLanguageForm);
  $('#memberLanguageSave').addEventListener('click', saveMemberLanguage);
  $('#memberCvGenerate').addEventListener('click', generateMemberCv);
  $('#memberCvPrint').addEventListener('click', printMemberCv);
  $('#memberCvCopy').addEventListener('click', copyMemberCv);
  $('#memberCvDownload').addEventListener('click', downloadMemberCv);
  setupDragSort($('#memberList'), {
    itemSelector: '.member-card', handleAttr: 'data-drag-member',
    onReorder: ids => { applyMemberOrder(ids); persistMemberOrder(ids); },
  });
  $('#openSavings').addEventListener('click', () => openSavings());
  $('#openSavingsTop').addEventListener('click', () => openSavings());
  $$('[data-new-savings]').forEach(button => button.addEventListener('click', () => openSavings()));
  $('#savingsForm').addEventListener('submit', saveSavings);
  $('#savingsForm [name="account_type"]').addEventListener('change', updateSavingsTypeFields);
  $('#propertyOwnersPicker').addEventListener('change', updatePropertyOwnersSelection);
  $('#savingsTabs').addEventListener('click', handleSavingsTab);
  $('#savingsTypeFilters').addEventListener('click', handleSavingsType);
  $('#savingsList').addEventListener('click', handleSavingsActions);
  $('#operationsAccountsList').addEventListener('click', event => {
    const defaultButton = event.target.closest('[data-operations-default]');
    if (defaultButton) { setDefaultOperationsAccount(defaultButton.dataset.operationsDefault); return; }
    const button = event.target.closest('[data-operations-toggle]');
    if (button) toggleOperationsAccount(button.dataset.operationsToggle);
  });
  setupDragSort($('#savingsList'), {
    itemSelector: '.savings-item', handleAttr: 'data-drag-savings',
    onReorder: visibleIds => {
      const allIds = savingsFullOrder(visibleIds);
      applySavingsOrder(allIds);
      persistSavingsOrder(allIds);
    },
  });
  $('#openProperty').addEventListener('click', () => openProperty());
  $$('[data-new-property]').forEach(button => button.addEventListener('click', () => openProperty()));
  $('#propertyForm').addEventListener('submit', saveProperty);
  $('#propertyForm [name="has_loan"]').addEventListener('change', updatePropertyLoanFields);
  $('#propertyForm [name="property_type"]').addEventListener('change', updatePropertyTypeFields);
  $('#propertyForm [name="occupancy"]').addEventListener('change', updatePropertyOccupancyFields);
  $('#propertyForm [name="pool"]').addEventListener('change', updatePropertyPoolField);
  $('#propertyEnergyPicker').addEventListener('change', updatePropertyEnergySelection);
  $$('#propertyEquipmentPicker input').forEach(input => input.addEventListener('change', () => {
    input.closest('.equip-option')?.classList.toggle('selected', input.checked);
  }));
  $('#geocodeProperty').addEventListener('click', handleGeocodeProperty);
  $('#netWorthSnapshot')?.addEventListener('click', () => snapshotNetWorth(false));
  $('#addPropertyDocument')?.addEventListener('click', addPropertyDocument);
  $('#estimateProperty').addEventListener('click', handleEstimateProperty);
  ['input', 'change'].forEach(type => $('#propertyForm').addEventListener(type, event => {
    if (ESTIMATE_FIELDS.has(event.target.name)) markPropertyMarketStale();
  }));
  $('#propertyMemberFilters').addEventListener('click', handlePropertyMemberFilter);
  // La résidence du ménage est rendue hors de #propertyGroups : on écoute sur tout
  // l’écran Patrimoine pour couvrir la résidence comme les groupes de biens.
  $('#view-patrimoine').addEventListener('click', handlePropertyActions);
  $('#rentalTabs').addEventListener('click', handleRentalTab);
  $('#addHouseholdMember').addEventListener('click', () => addHouseholdRow());
  $('#householdList').addEventListener('click', event => {
    const remove = event.target.closest('[data-household-remove]');
    if (remove) remove.closest('.household-row')?.remove();
  });
  $('#tenancyForm').addEventListener('submit', saveTenancy);
  ['input', 'change'].forEach(type => $('#tenancyForm').addEventListener(type, event => {
    if (event.target.name === 'rent_payable') {
      // Montant saisi par l’utilisateur : il prime sur le calcul jusqu’à réinitialisation.
      event.target.dataset.adjusted = '1';
      updateRentalIndexPreview({ refreshPayable: false });
      return;
    }
    if (['rent_base', 'index_base', 'index_current', 'index_month', 'start_date', 'auto_index'].includes(event.target.name)) updateRentalIndexPreview();
  }));
  $('#resetRentPayable').addEventListener('click', () => {
    const payable = $('#tenancyForm').elements.rent_payable;
    payable.dataset.adjusted = '0';
    updateRentalIndexPreview();
  });
  $('#rentalAddTenant').addEventListener('click', startRentalCreate);
  $('#rentalStartExit').addEventListener('click', startRentalExit);
  $('#rentalCancelExit').addEventListener('click', cancelRentalExit);
  $('#rentalExitForm').addEventListener('submit', submitRentalExit);
  $('#tenancyManagerType').addEventListener('change', updateTenancyManagerFields);
  $('#fetchHealthIndex').addEventListener('click', fetchHealthIndexHelper);
  $('#view-locations').addEventListener('click', handleRentalCardActions);
  $('#rentalSearch').addEventListener('input', event => { state.rentalSearch = event.target.value; renderRentals(); });
  $('#rentPaymentForm').addEventListener('submit', saveRentPayment);
  $('#rentArchiveForm').addEventListener('submit', saveRentArchive);
  $('#rentArchiveYear').addEventListener('change', renderRentArchiveRecap);
  $('#copyRentalLetter').addEventListener('click', copyRentalLetter);
  $('#downloadRentalLetter').addEventListener('click', downloadRentalLetter);
  $('#printRentalLetter').addEventListener('click', printRentalLetter);
  $('#sendRentalLetter').addEventListener('click', sendRentalLetter);
  $('#regenerateRentalLetter').addEventListener('click', regenerateRentalLetter);
  $('#renonReason').addEventListener('change', regenerateRentalLetter);
  $('#renonNoticeEnd').addEventListener('change', () => { frNormalizeField($('#renonNoticeEnd')); regenerateRentalLetter(); });
  $('#restoreRentalLetter').addEventListener('click', restoreRentalLetter);
  ['input', 'change'].forEach(type => {
    $('#rentalLetterSubject').addEventListener(type, syncRentalLetterFields);
    $('#rentalLetterText').addEventListener(type, syncRentalLetterFields);
  });
  $('#letterTemplateKey').addEventListener('change', handleLetterTemplateSelection);
  ['input', 'change'].forEach(type => {
    $('#letterTemplateSubject').addEventListener(type, syncLetterTemplateDraft);
    $('#letterTemplateBody').addEventListener(type, syncLetterTemplateDraft);
  });
  $('#saveLetterTemplates').addEventListener('click', saveLetterTemplates);
  $('#resetLetterTemplate').addEventListener('click', resetLetterTemplate);
  bindLoanEvents();
  bindProjectEvents();
  bindTripEvents();
  bindHouseholdFunEvents();
  bindHouseholdLifeEvents();
  bindInsuranceEvents();
  bindLeisureEvents();
  bindTopToolsEvents();
  bindSupportEvents();
  $('#saveSidebarOptions')?.addEventListener('click', saveSidebarOptions);
  $('#saveModules')?.addEventListener('click', saveModules);
  initSettingsThemes();
  $('#projectStopForm')?.addEventListener('submit', saveProjectStop);
  $('#projectAutomateForm')?.addEventListener('submit', runProjectAutomate);
  bindFrenchCalendar();
  $$('[data-theme-choice]').forEach(button => button.addEventListener('click', () => chooseTheme(button.dataset.themeChoice)));
  $$('[data-palette-choice]').forEach(button => button.addEventListener('click', () => choosePalette(button.dataset.paletteChoice)));
  ['paletteCustomAccent', 'paletteCustomSoft', 'paletteCustomInk',
    'paletteCustomAccentHex', 'paletteCustomSoftHex', 'paletteCustomInkHex'].forEach(id => {
    const field = document.getElementById(id);
    if (!field) return;
    field.addEventListener('input', () => handlePaletteCustomInput(id, false));
    field.addEventListener('change', () => handlePaletteCustomInput(id, true));
  });
  ['paletteCustomAccentHex', 'paletteCustomSoftHex', 'paletteCustomInkHex'].forEach(id => {
    const field = document.getElementById(id);
    if (!field) return;
    field.addEventListener('blur', () => {
      const colorField = document.getElementById(id.replace(/Hex$/, ''));
      if (colorField) field.value = colorField.value;
    });
  });
  document.getElementById('resetPaletteCustom')?.addEventListener('click', resetPaletteCustom);
  $('#emailProvider').addEventListener('change', applyEmailProvider);
  $('#emailPort').addEventListener('input', updateEmailModeBadge);
  $('#saveSettingsEmail').addEventListener('click', saveSettingsEmail);
  $('#pivotDay')?.addEventListener('change', updatePivotPreview);
  $('#savePivotDay')?.addEventListener('click', savePivotDay);
  $('#saveBackupSettings')?.addEventListener('click', saveBackupSettings);
  $('#createBackup')?.addEventListener('click', createBackupOnServer);
  $('#downloadBackup')?.addEventListener('click', () => downloadBackupNow());
  $('#restoreBackupUpload')?.addEventListener('click', restoreBackupFromFile);
  $('#backupList')?.addEventListener('click', event => {
    const download = event.target.closest('[data-backup-download]');
    if (download) { downloadBackupNow(download.dataset.backupDownload); return; }
    const restore = event.target.closest('[data-backup-restore]');
    if (restore) { restoreBackupFromServer(restore.dataset.backupRestore); return; }
    const remove = event.target.closest('[data-backup-delete]');
    if (remove) deleteBackupFile(remove.dataset.backupDelete);
  });
  $('#addCategory')?.addEventListener('click', addOperationCategory);
  $('#newCategoryName')?.addEventListener('keydown', event => {
    if (event.key === 'Enter') { event.preventDefault(); addOperationCategory(); }
  });
  $('#categoriesManager')?.addEventListener('click', event => {
    const button = event.target.closest('[data-remove-category]');
    if (button) removeOperationCategory(button.dataset.categoryKind, button.dataset.removeCategory);
  });
  $('#testSettingsEmail').addEventListener('click', testSettingsEmail);
  $('#logoutButton')?.addEventListener('click', logoutApp);
  $('#saveAuthGoogle')?.addEventListener('click', saveAuthGoogle);
  $('#saveAuthPassword')?.addEventListener('click', saveAuthPassword);
  $('#browseImport').addEventListener('click', () => $('#importFile').click());
  $('#importFile').addEventListener('change', event => { if (event.target.files[0]) previewImport(event.target.files[0]); });
  $('#importDrop').addEventListener('dragover', event => { event.preventDefault(); $('#importDrop').classList.add('drag'); });
  $('#importDrop').addEventListener('dragleave', () => $('#importDrop').classList.remove('drag'));
  $('#importDrop').addEventListener('drop', event => { event.preventDefault(); $('#importDrop').classList.remove('drag'); if (event.dataTransfer.files[0]) previewImport(event.dataTransfer.files[0]); });
  $('#importResults').addEventListener('change', event => { if (event.target.name === 'sheet') { state.selectedSheet=event.target.value; $('#confirmImport').disabled=false; } });
  $('#confirmImport').addEventListener('click', commitImport);
}

function dashboardQuery() {
  const params = new URLSearchParams({year: String(state.year), period: state.overviewPeriod});
  if (state.overviewPeriod === 'month') params.set('month', String(state.overviewMonth));
  if (state.overviewPeriod === 'quarter') params.set('quarter', String(state.overviewQuarter));
  if (state.overviewPeriod === 'semester') params.set('semester', String(state.overviewSemester));
  return params.toString();
}

async function refreshDashboard() {
  state.dashboard = await api(`/api/dashboard?${dashboardQuery()}`);
  renderDashboard();
  await loadMonthSummary();
  loadAlerts();
}

function handleOverviewPeriodClick(event) {
  const button = event.target.closest('[data-overview-period]');
  if (!button || button.dataset.overviewPeriod === state.overviewPeriod) return;
  state.overviewPeriod = button.dataset.overviewPeriod;
  refreshDashboard().catch(error => showToast(error.message, true));
}

function handleOverviewPeriodSelect(event) {
  const id = event.target.id;
  if (id === 'overviewMonth') state.overviewMonth = Number(event.target.value);
  if (id === 'overviewQuarter') state.overviewQuarter = Number(event.target.value);
  if (id === 'overviewSemester') state.overviewSemester = Number(event.target.value);
  refreshDashboard().catch(error => showToast(error.message, true));
}

function updateOverviewPeriodUI(data) {
  $$('#overviewPeriod [data-overview-period]').forEach(button => {
    button.classList.toggle('active', button.dataset.overviewPeriod === state.overviewPeriod);
  });
  const isMonth = state.overviewPeriod === 'month';
  const isQuarter = state.overviewPeriod === 'quarter';
  const isSemester = state.overviewPeriod === 'semester';
  $('#overviewMonthPicker').hidden = !isMonth;
  $('#overviewQuarterPicker').hidden = !isQuarter;
  $('#overviewSemesterPicker').hidden = !isSemester;
  if (isMonth) $('#overviewMonth').value = String(state.overviewMonth);
  if (isQuarter) $('#overviewQuarter').value = String(state.overviewQuarter);
  if (isSemester) $('#overviewSemester').value = String(state.overviewSemester);
  const hint = $('#overviewPeriodHint');
  if (hint && data) {
    hint.textContent = data.period === 'month'
      ? 'Chaque barre représente une semaine du mois.'
      : data.period === 'year' ? 'Chaque barre représente un mois de l’année.' : 'Chaque barre représente un mois de la période.';
  }
}

function operationsAccountsLabel(accounts) {
  const list = Array.isArray(accounts) ? accounts : [];
  return list.map(account => account.name).join(' + ');
}

function operationsAccountsPhrase(accounts) {
  const list = Array.isArray(accounts) ? accounts : [];
  if (!list.length) return '';
  if (list.length === 1) return `le compte ${list[0].name}`;
  return `les comptes ${list.map(account => account.name).join(' et ')}`;
}

function isTransferTransaction(transaction) {
  return transaction?.kind === 'transfer' || Boolean(transaction?.transfer_account_id);
}

function transactionPending(transaction) {
  return Number(transaction?.validated) === 0;
}

const TRANSFER_INCOME_CATEGORY = 'Transfert entrant (autre compte)';
const TRANSFER_EXPENSE_CATEGORY = 'Transfert sortant (autre compte)';

// Effet d’un transfert vu des comptes des opérations du ménage : « income » quand il
// alimente un compte courant depuis un autre compte (épargne, placements…), « expense »
// quand il quitte un compte courant vers un autre compte, '' quand il reste neutre.
function transferEffect(transaction) {
  const effect = transaction?.transfer_effect;
  return effect === 'income' || effect === 'expense' ? effect : '';
}

function transferNoteHtml(effect) {
  if (effect === 'income') return 'Compté en recette';
  if (effect === 'expense') return 'Compté en dépense';
  return 'Hors recettes &amp; dépenses';
}

function transferBreakdownParts(data) {
  const parts = [];
  const incomeCount = Number(data.transfer_income_count || 0);
  const incomeTotal = Number(data.transfer_income_total || 0);
  const expenseCount = Number(data.transfer_expense_count || 0);
  const expenseTotal = Number(data.transfer_expense_total || 0);
  const neutralCount = Number(data.transfer_neutral_count || 0);
  const neutralTotal = Number(data.transfer_neutral_total || 0);
  if (incomeCount > 0) parts.push(`${incomeCount} transfert${incomeCount === 1 ? '' : 's'} reçu${incomeCount === 1 ? '' : 's'} sur un compte courant (${money(incomeTotal)}) compté${incomeCount === 1 ? '' : 's'} en recette`);
  if (expenseCount > 0) parts.push(`${expenseCount} transfert${expenseCount === 1 ? '' : 's'} sorti${expenseCount === 1 ? '' : 's'} vers un autre compte (${money(expenseTotal)}) compté${expenseCount === 1 ? '' : 's'} en dépense`);
  if (neutralCount > 0) parts.push(`${neutralCount} transfert${neutralCount === 1 ? '' : 's'} entre comptes courants (${money(neutralTotal)}) hors totaux`);
  return parts;
}

function operationAccountList() {
  const accounts = Array.isArray(state.savingsAccounts) ? state.savingsAccounts : [];
  const currents = accounts.filter(account => (account.account_type || 'Épargne') === CURRENT_ACCOUNT_TYPE);
  const designated = currents.filter(account => Number(account.operations_account) === 1);
  return designated.length ? designated : currents;
}

function defaultOperationAccountId() {
  const accounts = operationAccountList();
  if (!accounts.length) return '';
  const flagged = accounts.find(account => Number(account.default_operations_account) === 1);
  return String(flagged ? flagged.id : accounts[0].id);
}

function transferAccountList() {
  const ops = operationAccountList();
  const ids = new Set(ops.map(account => account.id));
  const rest = (Array.isArray(state.savingsAccounts) ? state.savingsAccounts : []).filter(account => !ids.has(account.id));
  return [...ops, ...rest];
}

function accountOwnerLabel(account) {
  if (account.member_id === null || account.member_id === undefined) return 'comptes communs';
  const member = (state.members || []).find(entry => entry.id === Number(account.member_id));
  return member?.name || account.member_name || 'membre';
}

function accountOptionLabel(account, includeType = false) {
  const type = includeType && account.account_type && account.account_type !== CURRENT_ACCOUNT_TYPE ? ` · ${account.account_type}` : '';
  return `${account.name} · ${accountOwnerLabel(account)}${type}`;
}

function renderDashboard() {
  const data = state.dashboard;
  const openingBalance = Number(data.opening_balance || 0);
  const accountBalance = Number(data.account_balance ?? data.balance ?? 0);
  const startMonthName = (state.months[(data.start_month || 1) - 1] || '').toLocaleLowerCase('fr');
  const netIncome = Number(data.net_income ?? data.income ?? 0);
  const netExpense = Number(data.net_expense ?? data.expense ?? 0);
  const opsLabel = operationsAccountsLabel(data.operations_accounts);
  const opsAccounts = Array.isArray(data.operations_accounts) ? data.operations_accounts : [];
  const scopeText = $('#overviewScopeText');
  if (scopeText) {
    if (opsAccounts.length) {
      const details = opsAccounts.map(account => {
        const owner = account.member_id === null || account.member_id === undefined
          ? 'comptes communs'
          : (account.member_name || 'membre');
        return `${account.name} (${owner})`;
      }).join(' · ');
      scopeText.textContent = `Vue d’ensemble : mouvements des seuls comptes courants du ménage (privés ou communs), utilisés pour la gestion du foyer — ${details}.`;
    } else {
      scopeText.textContent = 'Vue d’ensemble : mouvements des seuls comptes courants du ménage (privés ou communs), utilisés pour la gestion du foyer. Aucun compte courant n’est encore désigné.';
    }
    const scope = $('#overviewScope');
    if (scope) scope.classList.toggle('empty', opsAccounts.length === 0);
  }
  const transferNote = $('#overviewTransfers');
  if (transferNote) {
    const transferCount = Number(data.transfer_count || 0);
    if (transferCount > 0) {
      transferNote.hidden = false;
      const parts = transferBreakdownParts(data);
      transferNote.innerHTML = `<span class="overview-transfers-tag">⇄ TRANSFERTS INTERNES</span><span>${transferCount} transfert${transferCount === 1 ? '' : 's'} entre comptes du ménage pour ${money(data.transfer_total || 0)} — ${parts.length ? parts.join(' · ') : 'exclus des recettes, des dépenses et du solde'}.</span>`;
    } else {
      transferNote.hidden = true;
      transferNote.innerHTML = '';
    }
  }
  $('#incomeTotal').textContent = money(data.income);
  $('#expenseTotal').textContent = money(data.expense);
  $('#balanceTotal').textContent = money(accountBalance);
  $('#balanceTotal').classList.toggle('negative', accountBalance < 0);
  $('#balanceTotal').title = `${money(data.income)} − ${money(data.expense)} = ${money(accountBalance)}`;
  // Le montant sur compte de départ est compté comme une entrée s'il est positif,
  // comme une dette (sortie) s'il est négatif : on le signale dans la légende.
  // Un transfert reçu sur le compte courant (depuis l'épargne, les placements…) est
  // compté en recette ; un transfert qui le quitte vers un autre compte, en dépense.
  const incomeFoot = $('#incomeKpiFoot');
  if (incomeFoot) {
    const transferIncome = Number(data.transfer_income_total || 0);
    const extras = [];
    if (transferIncome > 0) extras.push(`${money(transferIncome)} de transfert reçu`);
    if (openingBalance > 0) extras.push(`${money(openingBalance)} de montant sur compte`);
    incomeFoot.textContent = extras.length ? `Entrées enregistrées · dont ${extras.join(' et ')}` : 'Entrées enregistrées';
    if (extras.length) {
      const details = [];
      if (transferIncome > 0) details.push(`${money(transferIncome)} de transfert reçu sur un compte courant`);
      if (openingBalance > 0) details.push(`${money(openingBalance)} de montant sur compte au 1er ${startMonthName}`);
      incomeFoot.title = `${money(netIncome)} d’entrées enregistrées, dont ${details.join(' et ')}`;
    } else {
      incomeFoot.removeAttribute('title');
    }
  }
  const expenseFoot = $('#expenseKpiFoot');
  if (expenseFoot) {
    const transferExpense = Number(data.transfer_expense_total || 0);
    const extras = [];
    if (transferExpense > 0) extras.push(`${money(transferExpense)} de transfert sortant`);
    if (openingBalance < 0) extras.push(`${money(Math.abs(openingBalance))} de dette`);
    expenseFoot.textContent = extras.length ? `Sorties enregistrées · dont ${extras.join(' et ')}` : 'Sorties enregistrées';
    if (extras.length) {
      const details = [];
      if (transferExpense > 0) details.push(`${money(transferExpense)} de transfert sortant vers un autre compte`);
      if (openingBalance < 0) details.push(`${money(Math.abs(openingBalance))} de dette (montant sur compte négatif au 1er ${startMonthName})`);
      expenseFoot.title = `${money(netExpense)} de sorties enregistrées, dont ${details.join(' et ')}`;
    } else {
      expenseFoot.removeAttribute('title');
    }
  }
  const balanceCaption = $('#balanceCaption');
  if (balanceCaption) {
    const suffix = opsLabel ? ` · ${opsLabel}` : '';
    if (openingBalance > 0) balanceCaption.textContent = `Recettes − dépenses · montant sur compte au 1er ${startMonthName} inclus${suffix}`;
    else if (openingBalance < 0) balanceCaption.textContent = `Recettes − dépenses · dette au 1er ${startMonthName} incluse${suffix}`;
    else balanceCaption.textContent = `Recettes moins dépenses${suffix}`;
  }
  $('#operationCount').textContent = `${data.transaction_count} ${data.transaction_count===1?'opération':'opérations'} · ${data.period_name}`;
  $('#welcomeLine').textContent = `VOTRE BUDGET FAMILIAL · ${data.period_short}`;
  $('#incomeKpiLabel').textContent = `RECETTES ${data.period_kpi}`;
  $('#expenseKpiLabel').textContent = `DÉPENSES ${data.period_kpi}`;
  $('#trendKicker').textContent = data.period_rythme.toUpperCase();
  $('#incomeBadge').textContent = data.period_badge;
  $('#expenseBadge').textContent = data.period_badge;
  updateOverviewPeriodUI(data);
  renderTrend(data.series);
  renderDonut('#incomeBreakdown', data.categories.income, data.income, `TOTAL ${data.period_badge}`);
  renderDonut('#expenseBreakdown', data.categories.expense, data.expense, `TOTAL ${data.period_badge}`);
  renderRecent(data.recent);
  renderAdvice(data.advice || null);
}

function renderTrend(series) {
  const items = series || [];
  const chart = $('#trendChart');
  chart.style.gridTemplateColumns = `repeat(${Math.max(1, items.length)}, minmax(0, 1fr))`;
  const max = Math.max(1, ...items.flatMap(item => [Math.abs(item.income), Math.abs(item.expense)]));
  chart.innerHTML = items.map(item => {
    const label = item.full_label || state.months[(item.month || 1) - 1] || '';
    return `<div class="month-bars" title="${escapeHtml(label)} · Recettes ${money(item.income)} · Dépenses ${money(item.expense)}"><span class="bar income ${item.income?'':'bar-zero'}" style="height:${Math.max(item.income?3:1,Math.abs(item.income)/max*100)}%"></span><span class="bar expense ${item.expense?'':'bar-zero'}" style="height:${Math.max(item.expense?3:1,Math.abs(item.expense)/max*100)}%"></span></div>`;
  }).join('');
  $('#monthLabels').innerHTML = items.map(item => `<span>${escapeHtml(item.label || '')}</span>`).join('');
}

function renderDonut(target, items, total, totalLabel = 'TOTAL ANNUEL') {
  const container = $(target);
  const positive = items.filter(item => item.amount > 0).slice(0, 6);
  const sum = positive.reduce((acc,item) => acc+item.amount,0);
  if (!positive.length || sum <= 0) { container.innerHTML='<div class="donut-empty">Les catégories apparaîtront ici après vos premières saisies.</div>'; return; }
  const circumference=2*Math.PI*42;
  let offset=0;
  const segments=positive.map((item,index)=>{ const length=item.amount/sum*circumference; const color=palette[index%palette.length]; const circle=`<circle cx="50" cy="50" r="42" fill="none" stroke="${color}" stroke-width="10" stroke-dasharray="${length} ${circumference-length}" stroke-dashoffset="-${offset}"/>`; offset+=length; return {circle,color,...item}; });
  container.innerHTML=`<svg class="donut" viewBox="0 0 100 100" aria-hidden="true"><g transform="rotate(-90 50 50)"><circle cx="50" cy="50" r="42" fill="none" stroke="#eff3f0" stroke-width="10"/>${segments.map(item=>item.circle).join('')}</g><text class="donut-center" x="50" y="49" text-anchor="middle">${shortMoney(total)}</text><text class="donut-sub" x="50" y="59" text-anchor="middle">${escapeHtml(totalLabel)}</text></svg><div class="donut-legend">${segments.map(item=>`<div class="donut-row"><i style="background:${item.color}"></i><span>${escapeHtml(item.category)}</span><b>${Math.round(item.amount/sum*100)}%</b></div>`).join('')}</div>`;
}

function categoriesOf(transaction) {
  if (isTransferTransaction(transaction)) {
    const effect = transferEffect(transaction);
    if (effect === 'income') return TRANSFER_INCOME_CATEGORY;
    if (effect === 'expense') return TRANSFER_EXPENSE_CATEGORY;
    return 'Transfert entre comptes';
  }
  return transaction.allocations?.map(item=>item.category).filter(Boolean).join(' · ') || 'À classer';
}
function recentRow(transaction) {
  if (isTransferTransaction(transaction)) {
    const effect = transferEffect(transaction);
    const amountClass = effect || 'transfer';
    const sign = effect === 'income' ? '+' : effect === 'expense' ? '−' : '';
    const note = effect === 'income' ? ' · compté en recette' : effect === 'expense' ? ' · compté en dépense' : '';
    return `<tr class="tx-transfer-row"><td><span class="transaction-label"><i class="transaction-type-icon transfer">⇄</i>${escapeHtml(transaction.label)}<span class="tx-transfer-badge">Transfert interne${note}</span></span></td><td><span class="tx-transfer-route">${escapeHtml(transaction.account_name || '—')} → ${escapeHtml(transaction.transfer_account_name || '—')}</span></td><td>${fmtDate(transaction.date)}</td><td>${pointageCellHtml(transaction)}</td><td class="align-right"><span class="amount ${amountClass}">${sign}${money(Math.abs(transaction.amount))}</span></td></tr>`;
  }
  const kind=transaction.kind;
  const pendingBadge = transactionPending(transaction) ? '<span class="recurring-pending-badge">À valider</span>' : '';
  return `<tr><td><span class="transaction-label"><i class="transaction-type-icon ${kind}">${kind==='income'?'↗':'↘'}</i>${escapeHtml(transaction.label)}${pendingBadge}</span></td><td><span class="category-tag">${escapeHtml(categoriesOf(transaction))}</span></td><td>${fmtDate(transaction.date)}</td><td class="align-right"><span class="amount ${kind}">${kind==='income'?'+':'−'}${money(Math.abs(transaction.amount))}</span></td></tr>`;
}

function renderRecent(items) {
  $('#recentRows').innerHTML=items.map(recentRow).join('');
  $('#recentEmpty').hidden=items.length>0;
}

function selectSummaryMonth(month, syncList = true) {
  if (!Number.isInteger(month) || month < 1 || month > maxMonthForYear(state.year)) return;
  state.summaryMonth = month;
  $('#summaryMonth').value = String(month);
  $('#monthFilter').value = String(month);
  loadMonthSummary();
  if (syncList && $('#view-transactions').classList.contains('active')) loadTransactions();
}

function handleMonthFilterChange() {
  const value = $('#monthFilter').value;
  if (value) {
    state.summaryMonth = Number(value);
    $('#summaryMonth').value = value;
    loadMonthSummary();
  }
  loadTransactions();
}

async function loadMonthSummary() {
  const requestId = ++state.summaryRequest;
  try {
    const data = await api(`/api/month-summary?year=${state.year}&month=${state.summaryMonth}`);
    if (requestId !== state.summaryRequest) return;
    state.monthSummary = data;
    renderMonthSummary();
  } catch (error) {
    if (requestId === state.summaryRequest) showToast(error.message, true);
  }
}

function renderMonthSummary() {
  const data = state.monthSummary;
  if (!data) return;
  cancelOpeningInlineEdit();
  const monthName = state.months[data.month - 1] || '';
  const previousName = state.months[data.previous.month - 1] || '';
  $('#monthSummaryTitle').textContent = `${monthName} ${data.year}`;
  $('#summaryMonth').value = String(data.month);
  if ($('#summaryYear')) $('#summaryYear').value = String(data.year);
  $('#monthIncome').textContent = money(data.income);
  $('#monthExpense').textContent = money(data.expense);
  const closing = Number(data.closing_balance || 0);
  $('#monthBalance').textContent = signedMoney(closing);
  $('#monthOpening').textContent = signedMoney(data.opening_balance);
  const openingLabel = operationsAccountsLabel(data.operations_accounts);
  const openingSub = data.opening_recorded ? 'au 1er du mois' : 'au 1er du mois · non confirmé';
  $('#monthOpeningSub').textContent = `${openingSub} · ${openingLabel ? `compte : ${openingLabel}` : 'aucun compte désigné'}`;
  $('#monthOpeningMetric').title = openingLabel
    ? `Montant disponible au 1er du mois sur ${openingLabel} (compte des opérations du ménage)`
    : 'Aucun compte courant n’est désigné pour les opérations du ménage : précisez-le dans Mon ménage.';
  const formula = $('#monthBalanceFormula');
  if (formula) formula.textContent = `${money(data.opening_balance)} + ${money(data.income)} − ${money(data.expense)}`;
  const forecast = Number(data.forecast_balance ?? closing);
  const pendingIncome = Number(data.pending_income || 0);
  const pendingExpense = Number(data.pending_expense || 0);
  const forecastMetric = $('#monthForecastMetric');
  if (forecastMetric) {
    $('#monthForecast').textContent = signedMoney(forecast);
    const detail = $('#monthForecastDetail');
    if (pendingIncome === 0 && pendingExpense === 0) {
      detail.textContent = 'Aucune opération à valider ce mois-ci';
    } else {
      detail.textContent = `Solde ${signedMoney(closing)} + ${money(pendingIncome)} à valider − ${money(pendingExpense)} à valider`;
    }
    forecastMetric.classList.remove('positive', 'negative', 'watch', 'neutral');
    let forecastState = 'neutral';
    let forecastNote = 'stable par rapport au solde actuel';
    if (forecast < 0) { forecastState = 'negative'; forecastNote = 'négatif : apport à prévoir avant la fin du mois'; }
    else if (closing > 0 && forecast < closing * 0.5) { forecastState = 'watch'; forecastNote = 'en baisse marquée par rapport au solde actuel'; }
    else if (forecast > closing) { forecastState = 'positive'; forecastNote = 'en hausse par rapport au solde actuel'; }
    forecastMetric.classList.add(forecastState);
    forecastMetric.setAttribute('aria-label', `Prévisionnel fin de mois ${signedMoney(forecast)}, ${forecastNote}. Calcul : solde actuel ${signedMoney(closing)} plus entrées non validées ${money(pendingIncome)} moins dépenses non validées ${money(pendingExpense)}.`);
    forecastMetric.title = forecastMetric.getAttribute('aria-label');
  }
  const transferNote = $('#monthTransferNote');
  if (transferNote) {
    const transferCount = Number(data.transfer_count || 0);
    if (transferCount > 0) {
      transferNote.hidden = false;
      const parts = transferBreakdownParts(data);
      transferNote.innerHTML = `<span class="month-transfer-icon">⇄</span><span>${transferCount} transfert${transferCount === 1 ? '' : 's'} entre comptes du ménage (${money(data.transfer_total || 0)}) : ${parts.length ? parts.join(' · ') : `exclu${transferCount === 1 ? '' : 's'} des entrées, des dépenses et du solde`}.</span>`;
    } else {
      transferNote.hidden = true;
      transferNote.textContent = '';
    }
  }

  const hasData = data.income !== 0 || data.expense !== 0;
  const status = $('#monthStatus');
  const balanceMetric = $('#monthBalanceMetric');
  status.classList.remove('positive', 'negative', 'neutral');
  balanceMetric.classList.remove('positive', 'negative', 'neutral');
  balanceMetric.classList.add(closing > 0 ? 'positive' : closing < 0 ? 'negative' : 'neutral');
  if (!hasData) {
    status.textContent = 'En attente';
    status.classList.add('neutral');
  } else if (data.balance > 0) {
    status.textContent = 'Excédent';
    status.classList.add('positive');
  } else if (data.balance < 0) {
    status.textContent = 'Déficit';
    status.classList.add('negative');
  } else {
    status.textContent = 'Équilibre';
    status.classList.add('neutral');
  }

  const max = Math.max(data.income, data.expense, 1);
  const incomeWidth = data.income > 0 ? Math.max(2, data.income / max * 100) : 0;
  const expenseWidth = data.expense > 0 ? Math.max(2, data.expense / max * 100) : 0;
  $('#monthIncomeBar').style.width = `${incomeWidth}%`;
  $('#monthExpenseBar').style.width = `${expenseWidth}%`;
  $('#monthIncomeBarValue').textContent = money(data.income);
  $('#monthExpenseBarValue').textContent = money(data.expense);
  $('#prevMonth').disabled = data.month <= 1;
  $('#nextMonth').disabled = data.month >= maxMonthForYear(data.year);

  let trendTitle;
  let trendDetail;
  if (!hasData) {
    trendTitle = 'Aucune opération ce mois-ci';
    trendDetail = 'Ajoutez une entrée ou une dépense pour voir la tendance.';
  } else {
    if (data.balance > 0) trendTitle = `Vous gardez ${money(data.balance)} ce mois-ci`;
    else if (data.balance < 0) trendTitle = `Déficit de ${money(-data.balance)} ce mois-ci`;
    else trendTitle = 'Recettes et dépenses s’équilibrent';
    const details = [];
    if (data.income > 0 && data.balance < 0) {
      details.push(`Dépenses = ${Math.round(data.expense / data.income * 100)} % des recettes`);
    } else if (data.savings_rate !== null && data.income > 0) {
      details.push(`Taux d’épargne : ${Math.round(data.savings_rate)} %`);
    }
    if (data.previous.expense > 0 && data.expense_change_pct !== null) {
      if (Math.abs(data.expense_change_pct) < 1) details.push(`Dépenses stables vs ${previousName.toLowerCase()}`);
      else details.push(`Dépenses ${data.expense_change_pct > 0 ? 'en hausse' : 'en baisse'} de ${Math.abs(data.expense_change_pct).toFixed(0)} % vs ${previousName.toLowerCase()}`);
    } else if (data.previous.income > 0 && data.income_change_pct !== null) {
      if (Math.abs(data.income_change_pct) < 1) details.push(`Recettes stables vs ${previousName.toLowerCase()}`);
      else details.push(`Recettes ${data.income_change_pct > 0 ? 'en hausse' : 'en baisse'} de ${Math.abs(data.income_change_pct).toFixed(0)} % vs ${previousName.toLowerCase()}`);
    } else if (data.expense > 0) {
      details.push(`Pas de dépense enregistrée en ${previousName.toLowerCase()}`);
    }
    details.push(`Solde du compte : ${signedMoney(closing)}`);
    trendDetail = details.join(' · ') || 'Ajoutez d’autres opérations pour affiner la tendance.';
  }
  $('#monthTrendTitle').textContent = trendTitle;
  $('#monthTrendDetail').textContent = trendDetail;
  renderMonthSparkline(data);
}

function renderMonthSparkline(data) {
  const svg = $('#monthSparkline');
  const series = data.series || [];
  if (!series.length) {
    svg.innerHTML = '';
    return;
  }
  const width = 240, height = 62, padX = 10, padY = 9;
  const innerWidth = width - padX * 2, innerHeight = height - padY * 2;
  const values = series.map(item => item.balance);
  const minValue = Math.min(0, ...values);
  const maxValue = Math.max(0, ...values);
  const span = maxValue - minValue || 1;
  const xFor = index => padX + (index / (series.length - 1)) * innerWidth;
  const yFor = value => padY + (1 - (value - minValue) / span) * innerHeight;
  const points = series.map((item, index) => `${xFor(index).toFixed(1)},${yFor(item.balance).toFixed(1)}`).join(' ');
  const zeroY = yFor(0).toFixed(1);
  const areaPoints = `${padX},${zeroY} ${points} ${width - padX},${zeroY}`;
  const currentIndex = series.findIndex(item => item.month === data.month);
  const current = currentIndex >= 0 ? series[currentIndex] : null;
  const currentX = current ? xFor(currentIndex).toFixed(1) : 0;
  const currentY = current ? yFor(current.balance).toFixed(1) : 0;
  const currentFill = current && current.balance < 0 ? '#df725f' : '#258c69';
  svg.innerHTML = `
    <line class="spark-zero" x1="${padX}" x2="${width - padX}" y1="${zeroY}" y2="${zeroY}"/>
    <polygon class="spark-area" points="${areaPoints}"/>
    <polyline class="spark-line" points="${points}"/>
    <line class="spark-current" x1="${currentX}" x2="${currentX}" y1="${padY}" y2="${height - padY}"/>
    <circle class="spark-dot" cx="${currentX}" cy="${currentY}" r="4" fill="${currentFill}"/>
  `;
}

async function refreshTransactionOptions() {
  const optionParams = new URLSearchParams({ year: String(state.year) });
  const optionMonth = $('#monthFilter')?.value || '';
  if (optionMonth) optionParams.set('month', optionMonth);
  const data = await api(`/api/transaction-options?${optionParams}`);
  if (Array.isArray(data.accounts)) state.savingsAccounts = data.accounts;
  const categorySelect = $('#categoryFilter');
  const originSelect = $('#originFilter');
  const selectedCategory = categorySelect.value;
  const selectedOrigin = originSelect.value;
  categorySelect.innerHTML = '<option value="">Toutes les natures</option>' + data.categories.map(name => `<option value="${escapeHtml(name)}">${escapeHtml(name)}</option>`).join('');
  originSelect.innerHTML = '<option value="">Toutes les origines</option>' + data.origins.map(name => `<option value="${escapeHtml(name)}">${escapeHtml(name)}</option>`).join('');
  categorySelect.value = data.categories.includes(selectedCategory) ? selectedCategory : '';
  originSelect.value = data.origins.includes(selectedOrigin) ? selectedOrigin : '';
}

let transactionsRequest = 0;

function transactionFilterParams() {
  const params = new URLSearchParams({ year: String(state.year) });
  if ($('#monthFilter').value) params.set('month', $('#monthFilter').value);
  if ($('#kindFilter').value) params.set('kind', $('#kindFilter').value);
  if ($('#categoryFilter').value) params.set('category', $('#categoryFilter').value);
  if ($('#originFilter').value) params.set('origin', $('#originFilter').value);
  return params;
}

async function loadTransactions() {
  // Chaque demande porte un numéro : seule la plus récente peut modifier l’affichage.
  // Une réponse plus lente (ex. toute l’année) ne peut donc plus écraser le mois choisi.
  const requestId = ++transactionsRequest;
  const countNode = $('#transactionCount');
  if (countNode) countNode.textContent = 'Chargement des opérations…';
  try {
    await refreshTransactionOptions();
    if (requestId !== transactionsRequest) return; // une sélection plus récente a pris le relais
    const rows = await api(`/api/transactions?${transactionFilterParams()}`);
    if (requestId !== transactionsRequest) return; // réponse obsolète : jamais affichée
    state.transactions = rows;
    renderTransactions();
  } catch (error) {
    if (requestId !== transactionsRequest) return;
    if (countNode) countNode.textContent = '';
    showToast(error.message, true);
  }
}

function accountCellHtml(item) {
  if (isTransferTransaction(item)) {
    return `<span class="account-route"><b>${escapeHtml(item.account_name || '—')}</b><i>→</i><b>${escapeHtml(item.transfer_account_name || '—')}</b></span>`;
  }
  const accounts = operationAccountList();
  const currentId = item.account_id === null || item.account_id === undefined ? '' : String(item.account_id);
  if (accounts.length > 1) {
    const known = accounts.some(account => String(account.id) === currentId);
    const extra = currentId && !known
      ? `<option value="${escapeHtml(item.account_id)}" selected>${escapeHtml(item.account_name || `Compte ${item.account_id}`)}</option>`
      : '';
    const placeholder = currentId ? '' : '<option value="">— Choisir —</option>';
    const options = accounts.map(account => `<option value="${account.id}" ${String(account.id) === currentId ? 'selected' : ''} title="${escapeHtml(accountOptionLabel(account))}">${escapeHtml(account.name)}</option>`).join('');
    return `<select class="tx-account-select" data-account-set="${item.id}" aria-label="Compte de ${escapeHtml(item.label)}" title="Compte qui reçoit la recette ou supporte la dépense">${placeholder}${extra}${options}</select>`;
  }
  if (accounts.length === 1) {
    const account = accounts[0];
    return `<span class="tx-account-pill" title="${escapeHtml(accountOptionLabel(account))}">${escapeHtml(item.account_name || account.name)}</span>`;
  }
  return item.account_name ? `<span class="tx-account-pill">${escapeHtml(item.account_name)}</span>` : '<span class="muted-cell">—</span>';
}

function transactionRowHtml(item) {
  const pending = transactionPending(item);
  const pendingBadge = pending ? '<span class="recurring-pending-badge" title="Non validée : exclue des totaux tant qu’elle n’est pas validée (✓)">À valider</span>' : '';
  const validateButton = pending ? `<button class="row-validate" data-transaction-validate="${item.id}" aria-label="Valider ${escapeHtml(item.label)}" title="Valider l’opération (la compter dans les totaux)">✓</button>` : '';
  const editButton = `<button class="row-edit" data-transaction-edit="${item.id}" aria-label="Modifier ${escapeHtml(item.label)}" title="Modifier l’opération">✎</button>`;
  if (isTransferTransaction(item)) {
    const effect = transferEffect(item);
    const amountClass = effect || 'transfer';
    const sign = effect === 'income' ? '+' : effect === 'expense' ? '−' : '';
    const transferNextMonthBadge = Number(item.next_month) === 1 ? '<span class="next-month-badge" title="À imputer au mois suivant">→ mois suivant</span>' : '';
    return `<tr class="${pending ? 'tx-transfer-row tx-pending-row' : 'tx-transfer-row'}"><td><span class="transaction-label">${pointageSelectHtml(item)}<i class="transaction-type-icon transfer">⇄</i>${escapeHtml(item.label)}${item.member ? `<small class="muted-cell"> · ${escapeHtml(item.member)}</small>` : ''}<span class="tx-transfer-badge">Transfert interne</span>${transferNextMonthBadge}${pendingBadge}</span></td><td><span class="tx-transfer-note ${effect}">${transferNoteHtml(effect)}</span></td><td>${accountCellHtml(item)}</td><td>${fmtDate(item.date)}</td><td>${pointageCellHtml(item)}</td><td class="align-right"><span class="amount ${amountClass}">${sign}${money(Math.abs(item.amount))}</span></td><td><span class="row-actions">${validateButton}${editButton}<button class="row-delete" data-delete="${item.id}" aria-label="Supprimer ${escapeHtml(item.label)}" title="Supprimer">×</button></span></td></tr>`;
  }
  const nextMonthBadge = Number(item.next_month) === 1 ? '<span class="next-month-badge" title="À imputer au mois suivant">→ mois suivant</span>' : '';
  return `<tr${pending ? ' class="tx-pending-row"' : ''}><td><span class="transaction-label">${pointageSelectHtml(item)}<i class="transaction-type-icon ${item.kind}">${item.kind==='income'?'↗':'↘'}</i>${escapeHtml(item.label)}${item.member?`<small class="muted-cell"> · ${escapeHtml(item.member)}</small>`:''}${item.recurring_id ? '<span class="recurring-auto-badge" title="Opération issue d’une récurrence">↻ Récurrence</span>' : ''}${pendingBadge}${nextMonthBadge}</span></td><td><span class="category-tag">${escapeHtml(categoriesOf(item))}</span>${item.origin?`<span class="muted-cell"> · ${escapeHtml(item.origin)}</span>`:''}</td><td>${accountCellHtml(item)}</td><td>${fmtDate(item.date)}</td><td>${pointageCellHtml(item)}</td><td class="align-right"><span class="amount ${item.kind}">${item.kind==='income'?'+':'−'}${money(Math.abs(item.amount))}</span></td><td><span class="row-actions">${validateButton}${editButton}<button class="row-edit row-recurring" data-transaction-recurring="${item.id}" aria-label="Transformer en récurrence : ${escapeHtml(item.label)}" title="Transformer en récurrence mensuelle automatique">↻</button><button class="row-delete" data-delete="${item.id}" aria-label="Supprimer ${escapeHtml(item.label)}" title="Supprimer">×</button></span></td></tr>`;
}

function groupedTransactions(rows) {
  const groups = new Map();
  rows.forEach(item => {
    const effect = isTransferTransaction(item) ? transferEffect(item) : '';
    // Transfert neutre (entre comptes courants ou hors opérations) : hors totaux.
    if (isTransferTransaction(item) && !effect) return;
    const kind = effect || item.kind;
    const allocations = (isTransferTransaction(item) || !item.allocations?.length)
      ? [{ category: categoriesOf(item), amount: item.amount }]
      : item.allocations;
    const byCategory = new Map();
    allocations.forEach(allocation => {
      const category = allocation.category || 'À classer';
      byCategory.set(category, (byCategory.get(category) || 0) + Number(allocation.amount || 0));
    });
    byCategory.forEach((amount, category) => {
      const key = `${kind}::${category}`;
      if (!groups.has(key)) groups.set(key, { key, kind, category, total: 0, items: [] });
      const group = groups.get(key);
      group.total += amount;
      group.items.push({ transaction: item, amount });
    });
  });
  return groups;
}

function renderGroupedTransactions(rows) {
  const pendingRows = rows.filter(transactionPending);
  const activeRows = rows.filter(item => !transactionPending(item));
  const groups = groupedTransactions(activeRows);
  const kindLabels = { expense: 'DÉPENSES', income: 'RECETTES' };
  const html = [];
  ['expense', 'income'].forEach(kind => {
    const kindGroups = [...groups.values()]
      .filter(group => group.kind === kind)
      .sort((a, b) => Math.abs(b.total) - Math.abs(a.total));
    if (!kindGroups.length) return;
    const kindTotal = kindGroups.reduce((sum, group) => sum + group.total, 0);
    const kindCount = new Set(kindGroups.flatMap(group => group.items.map(entry => entry.transaction.id))).size;
    html.push(`<tr class="tx-group-section ${kind}"><td colspan="7"><div class="tx-group-section-inner"><span class="tx-group-section-label">${kindLabels[kind]}</span><span class="tx-group-section-count">${kindCount} opération${kindCount === 1 ? '' : 's'} · ${kindGroups.length} nature${kindGroups.length === 1 ? '' : 's'}</span><strong class="amount ${kind}">${kind === 'income' ? '+' : '−'}${money(Math.abs(kindTotal))}</strong></div></td></tr>`);
    kindGroups.forEach(group => {
      const open = state.txGroupOpen.has(group.key);
      const share = kindTotal ? Math.round(Math.abs(group.total) / Math.abs(kindTotal) * 100) : 0;
      html.push(`<tr class="tx-group-row ${open ? 'open' : ''}" data-group-toggle="${escapeHtml(group.key)}" tabindex="0" role="button" aria-expanded="${open}"><td colspan="2"><span class="tx-group-chevron">${open ? '▾' : '▸'}</span><strong>${escapeHtml(group.category)}</strong><span class="tx-group-count">${group.items.length} opération${group.items.length === 1 ? '' : 's'}</span></td><td><span class="muted-cell">${share} % des ${kind === 'income' ? 'recettes' : 'dépenses'}</span></td><td></td><td></td><td class="align-right"><span class="amount ${kind}">${kind === 'income' ? '+' : '−'}${money(Math.abs(group.total))}</span></td><td></td></tr>`);
      if (open) {
        group.items.forEach(({ transaction, amount }) => {
          const split = transaction.allocations?.length > 1;
          const transferRow = isTransferTransaction(transaction);
          const rowIcon = transferRow ? '<i class="transaction-type-icon transfer">⇄</i>' : `<i class="transaction-type-icon ${kind}">${kind === 'income' ? '↗' : '↘'}</i>`;
          const transferTag = transferRow ? '<span class="tx-transfer-badge">Transfert interne</span>' : '';
          const recurringButton = transferRow ? '' : `<button class="row-edit row-recurring" data-transaction-recurring="${transaction.id}" aria-label="Transformer en récurrence : ${escapeHtml(transaction.label)}" title="Transformer en récurrence mensuelle automatique">↻</button>`;
          const editButton = `<button class="row-edit" data-transaction-edit="${transaction.id}" aria-label="Modifier ${escapeHtml(transaction.label)}" title="Modifier l’opération">✎</button>`;
          const nextMonthBadge = Number(transaction.next_month) === 1 ? '<span class="next-month-badge" title="À imputer au mois suivant">→ mois suivant</span>' : '';
          html.push(`<tr class="tx-group-detail"><td><span class="transaction-label">${rowIcon}${escapeHtml(transaction.label)}${transferTag}${nextMonthBadge}${transaction.member ? `<small class="muted-cell"> · ${escapeHtml(transaction.member)}</small>` : ''}</span></td><td><span class="category-tag">${escapeHtml(group.category)}</span>${transaction.origin ? `<span class="muted-cell"> · ${escapeHtml(transaction.origin)}</span>` : ''}${split ? '<span class="tx-split-note">part de l’opération</span>' : ''}</td><td>${accountCellHtml(transaction)}</td><td>${fmtDate(transaction.date)}</td><td class="align-right"><span class="amount ${kind}">${kind === 'income' ? '+' : '−'}${money(Math.abs(amount))}</span></td><td><span class="row-actions">${editButton}${recurringButton}<button class="row-delete" data-delete="${transaction.id}" aria-label="Supprimer ${escapeHtml(transaction.label)}" title="Supprimer">×</button></span></td></tr>`);
        });
      }
    });
  });
  // Seuls les transferts neutres (entre comptes courants ou hors opérations) restent hors totaux.
  const transfers = activeRows.filter(item => isTransferTransaction(item) && !transferEffect(item));
  if (transfers.length) {
    const transferTotal = transfers.reduce((sum, item) => sum + Number(item.amount || 0), 0);
    html.push(`<tr class="tx-group-section transfer"><td colspan="7"><div class="tx-group-section-inner"><span class="tx-group-section-label">TRANSFERTS INTERNES</span><span class="tx-group-section-count">${transfers.length} transfert${transfers.length === 1 ? '' : 's'} entre comptes courants · exclus des totaux</span><strong class="amount transfer">${money(transferTotal)}</strong></div></td></tr>`);
    transfers.forEach(item => {
      html.push(`<tr class="tx-group-detail tx-transfer-row"><td><span class="transaction-label"><i class="transaction-type-icon transfer">⇄</i>${escapeHtml(item.label)}${item.member ? `<small class="muted-cell"> · ${escapeHtml(item.member)}</small>` : ''}</span></td><td><span class="tx-transfer-note">Hors recettes &amp; dépenses</span></td><td>${accountCellHtml(item)}</td><td>${fmtDate(item.date)}</td><td>${pointageCellHtml(item)}</td><td class="align-right"><span class="amount transfer">${money(Math.abs(item.amount))}</span></td><td><span class="row-actions"><button class="row-edit" data-transaction-edit="${item.id}" aria-label="Modifier ${escapeHtml(item.label)}" title="Modifier l’opération">✎</button><button class="row-delete" data-delete="${item.id}" aria-label="Supprimer ${escapeHtml(item.label)}" title="Supprimer">×</button></span></td></tr>`);
    });
  }
  // Opérations en attente : occurrences récurrentes non validées ou opérations imputées
  // à un mois à venir — affichées à part, jamais comptées dans les totaux.
  if (pendingRows.length) {
    const pendingTotal = pendingRows.reduce((sum, item) => sum + Math.abs(Number(item.amount || 0)), 0);
    html.push(`<tr class="tx-group-section pending"><td colspan="7"><div class="tx-group-section-inner"><span class="tx-group-section-label">À VALIDER</span><span class="tx-group-section-count">${pendingRows.length} opération${pendingRows.length === 1 ? '' : 's'} non comptée${pendingRows.length === 1 ? '' : 's'} dans les totaux</span><strong class="amount">${money(pendingTotal)}</strong></div></td></tr>`);
    pendingRows.forEach(item => {
      const transferRow = isTransferTransaction(item);
      const effect = transferRow ? transferEffect(item) : '';
      const kind = transferRow ? (effect || 'expense') : (item.kind === 'income' ? 'income' : 'expense');
      const rowIcon = transferRow ? '<i class="transaction-type-icon transfer">⇄</i>' : `<i class="transaction-type-icon ${kind}">${kind === 'income' ? '↗' : '↘'}</i>`;
      const sign = transferRow ? (effect === 'income' ? '+' : effect === 'expense' ? '−' : '') : (kind === 'income' ? '+' : '−');
      const nextMonthBadge = Number(item.next_month) === 1 ? '<span class="next-month-badge" title="À imputer au mois suivant">→ mois suivant</span>' : '';
      html.push(`<tr class="tx-group-detail tx-pending-row"><td><span class="transaction-label">${rowIcon}${escapeHtml(item.label)}${item.member ? `<small class="muted-cell"> · ${escapeHtml(item.member)}</small>` : ''}${transferRow ? '<span class="tx-transfer-badge">Transfert interne</span>' : ''}${nextMonthBadge}<span class="recurring-pending-badge" title="Non validée : exclue des totaux">À valider</span></span></td><td><span class="category-tag">${escapeHtml(categoriesOf(item))}</span>${item.origin ? `<span class="muted-cell"> · ${escapeHtml(item.origin)}</span>` : ''}</td><td>${accountCellHtml(item)}</td><td>${fmtDate(item.date)}</td><td>${pointageCellHtml(item)}</td><td class="align-right"><span class="amount ${kind}">${sign}${money(Math.abs(item.amount))}</span></td><td><span class="row-actions"><button class="row-validate" data-transaction-validate="${item.id}" aria-label="Valider ${escapeHtml(item.label)}" title="Valider l’opération (la compter dans les totaux)">✓</button><button class="row-edit" data-transaction-edit="${item.id}" aria-label="Modifier ${escapeHtml(item.label)}" title="Modifier l’opération">✎</button><button class="row-delete" data-delete="${item.id}" aria-label="Supprimer ${escapeHtml(item.label)}" title="Supprimer">×</button></span></td></tr>`);
    });
  }
  $('#transactionRows').innerHTML = html.join('');
}

// ---------------------------------------------------------------------------
// Pointage des opérations et rapprochement des comptes (Lot 1)
// État distinct de la validation budgétaire : saisie → pointée → rapprochée.
// ---------------------------------------------------------------------------
const POINTAGE_LABELS = { saisie: 'Saisie', pointee: 'Pointée', rapprochee: 'Rapprochée' };

function pointageStatus(item) {
  return POINTAGE_LABELS[item?.pointage_status] ? item.pointage_status : 'saisie';
}

function pointageSelectHtml(item) {
  const checked = state.txSelection.has(Number(item.id)) ? 'checked' : '';
  return `<label class="tx-select" title="Sélectionner pour pointer en lot"><input type="checkbox" data-pointage-select="${item.id}" ${checked} aria-label="Sélectionner ${escapeHtml(item.label)} pour le pointage en lot"></label>`;
}

function pointageCellHtml(item) {
  const status = pointageStatus(item);
  const label = POINTAGE_LABELS[status];
  if (status === 'rapprochee') {
    return `<span class="pointage-badge rapprochee" title="Incluse dans un jalon de solde bancaire confirmé. Rouvrez ce jalon (Comptes → Rapprochement) pour la dépointer.">🔒 ${label}</span>`;
  }
  const action = status === 'pointee' ? 'depointer' : 'pointer';
  const actionLabel = status === 'pointee' ? 'Dépointer' : 'Pointer';
  const title = status === 'pointee'
    ? 'Vue sur extrait bancaire. Cliquez pour dépointer.'
    : 'Pas encore vue sur extrait. Cliquez pour pointer.';
  return `<span class="pointage-cell"><span class="pointage-badge ${status}" title="${title}">${label}</span><button type="button" class="pointage-toggle" data-pointage-toggle="${item.id}" data-pointage-action="${action}" aria-label="${actionLabel} ${escapeHtml(item.label)}" title="${actionLabel} (vue sur extrait bancaire)">${status === 'pointee' ? '↩' : '◎'}</button></span>`;
}

function updatePointageBatchBar() {
  const bar = $('#pointageBatch');
  if (!bar) return;
  const count = state.txSelection.size;
  bar.hidden = count === 0;
  const label = $('#pointageBatchCount');
  if (label) label.textContent = `${count} opération${count === 1 ? '' : 's'} sélectionnée${count === 1 ? '' : 's'}`;
}

async function togglePointage(event) {
  const button = event.target.closest('[data-pointage-toggle]');
  if (!button) return;
  const transactionId = Number(button.dataset.pointageToggle);
  const action = button.dataset.pointageAction;
  button.disabled = true;
  try {
    const updated = await api(`/api/transactions/${transactionId}/pointage`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ action }),
    });
    state.transactions = state.transactions.map(item => item.id === transactionId ? updated : item);
    showToast(action === 'pointer'
      ? `« ${updated.label} » pointée (vue sur extrait). Totaux et prévisionnel inchangés.`
      : `« ${updated.label} » dépointée : retour en saisie.`);
    renderTransactions();
    renderTransactionPointageBox(updated);
  } catch (error) {
    button.disabled = false;
    showToast(error.message, true);
  }
}

function handlePointageSelect(event) {
  const checkbox = event.target.closest('[data-pointage-select]');
  if (!checkbox) return;
  const id = Number(checkbox.dataset.pointageSelect);
  if (checkbox.checked) state.txSelection.add(id);
  else state.txSelection.delete(id);
  updatePointageBatchBar();
}

async function pointageBatch(action) {
  const ids = [...state.txSelection];
  if (!ids.length) return;
  try {
    const result = await api('/api/transactions/pointage/batch', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ ids, action }),
    });
    const byId = new Map((result.updated || []).map(item => [Number(item.id), item]));
    state.transactions = state.transactions.map(item => byId.get(Number(item.id)) || item);
    state.txSelection.clear();
    updatePointageBatchBar();
    renderTransactions();
    const skipped = (result.skipped || []).length;
    showToast(`${result.updated_count} opération(s) ${action === 'pointer' ? 'pointée(s)' : 'dépointée(s)'}`
      + (skipped ? ` · ${skipped} ignorée(s) (rapprochée ou sans compte)` : '')
      + '. Totaux et prévisionnel inchangés.', skipped > 0);
  } catch (error) {
    showToast(error.message, true);
  }
}

function renderTransactionPointageBox(item) {
  const box = $('#transactionPointage');
  if (!box) return;
  if (!item || !item.id) { box.hidden = true; box.innerHTML = ''; return; }
  const status = pointageStatus(item);
  box.hidden = false;
  box.innerHTML = `<strong>Pointage bancaire : ${POINTAGE_LABELS[status]}</strong>`
    + `<span>${status === 'rapprochee'
      ? 'Incluse dans un jalon de solde confirmé : rouvrez ce jalon (Comptes → Rapprochement) pour la dépointer ou la modifier.'
      : status === 'pointee'
        ? 'Vue sur extrait bancaire. Distinct de la validation budgétaire.'
        : 'Pas encore vue sur extrait bancaire. Distinct de la validation budgétaire.'}</span>`
    + (status === 'rapprochee' ? '' : `<button type="button" class="button button-quiet" data-pointage-toggle="${item.id}" data-pointage-action="${status === 'pointee' ? 'depointer' : 'pointer'}">${status === 'pointee' ? 'Dépointer' : 'Pointer (vue sur extrait)'}</button>`);
}

// ---- Rapprochement par compte + contrôles v1 ------------------------------
async function loadAccountControls() {
  const box = $('#accountControls');
  if (!box) return;
  try {
    const data = await api('/api/accounts/reconciliation');
    state.reconciliationSummaries = data.accounts || [];
    const controls = data.controls || [];
    box.hidden = controls.length === 0;
    box.innerHTML = controls.length
      ? `<strong>Contrôles des comptes</strong><ul>${controls.map(control =>
          `<li>${control.account_name ? `<button type="button" class="text-action" data-reconciliation-open="${control.account_id}">${escapeHtml(control.account_name)}</button> — ` : ''}${escapeHtml(control.message)}</li>`).join('')}</ul>`
      : '';
  } catch (error) {
    box.hidden = true;
  }
}

function reconciliationSummaryFor(accountId) {
  return (state.reconciliationSummaries || []).find(
    summary => Number(summary.account_id) === Number(accountId)) || null;
}

async function openReconciliation(accountId) {
  const panel = $('#reconciliationPanel');
  if (!panel) return;
  state.reconciliationAccountId = Number(accountId);
  panel.hidden = false;
  $('#reconciliationBody').innerHTML = '<p class="savings-hint">Chargement du rapprochement…</p>';
  try {
    const data = await api(`/api/savings/${accountId}/reconciliation`);
    state.reconciliationDetail = data;
    renderReconciliation(data);
    panel.scrollIntoView({ behavior: 'smooth', block: 'start' });
  } catch (error) {
    $('#reconciliationBody').innerHTML = `<p class="form-error">${escapeHtml(error.message)}</p>`;
  }
}

function renderReconciliation(data) {
  $('#reconciliationTitle').textContent = `Rapprochement — ${data.account_name}`;
  const reference = data.reference_milestone;
  const gap = data.gap;
  const gapClass = gap === null || gap === undefined ? 'neutral' : (Math.abs(gap) < 0.005 ? 'positive' : 'negative');
  const inputs = (data.explanation?.inputs || []).map(input =>
    `<tr><td>${escapeHtml(input.label)}</td><td>${input.value === null || input.value === undefined ? '—' : money(input.value)}</td><td>${escapeHtml(input.date || '—')}</td><td>${escapeHtml(input.source || '—')}</td></tr>`).join('');
  const milestones = (data.milestones || []).map(milestone => `
    <li class="milestone-item">
      <span><strong>${fmtDate(milestone.date)}</strong> · ${money(milestone.bank_balance)}
      <small>${escapeHtml(milestone.source_label)}${milestone.note ? ` · ${escapeHtml(milestone.note)}` : ''}</small></span>
      <span class="pointage-badge ${milestone.confirmed ? 'rapprochee' : 'saisie'}">${milestone.confirmed ? '🔒 Confirmé' : 'Non confirmé'}</span>
      <span class="milestone-actions">
        ${milestone.confirmed
          ? `<button type="button" class="button button-quiet" data-milestone-reopen="${milestone.id}">Rouvrir…</button>`
          : `<button type="button" class="button button-quiet" data-milestone-confirm="${milestone.id}">Confirmer</button>
             <button type="button" class="button button-quiet" data-milestone-edit="${milestone.id}">Modifier</button>
             <button type="button" class="button button-quiet" data-milestone-delete="${milestone.id}">Supprimer</button>`}
      </span>
    </li>`).join('');
  const pointed = (data.pointed_since || []).map(item =>
    `<li><span>${fmtDate(item.date)} · ${escapeHtml(item.label)}</span><strong>${signedMoney(item.signed_amount)}</strong></li>`).join('');
  const oldUnpointed = (data.old_unpointed || []).map(item =>
    `<li><span>⚠ ${fmtDate(item.date)} · ${escapeHtml(item.label)} — non pointée depuis plus de 30 jours</span><strong>${signedMoney(item.signed_amount)}</strong></li>`).join('');
  $('#reconciliationBody').innerHTML = `
    <div class="reconciliation-tiles">
      <div class="reconciliation-tile"><span>SOLDE BANCAIRE AU DERNIER JALON CONFIRMÉ</span><strong>${reference ? money(reference.bank_balance) : 'Aucun jalon'}</strong><small>${reference ? `${fmtDate(reference.date)} · ${escapeHtml(reference.source_label)}` : 'Ajoutez un jalon ci-dessous'}</small></div>
      <div class="reconciliation-tile"><span>OPÉRATIONS POINTÉES DEPUIS</span><strong>${signedMoney(data.pointed_since_total)}</strong><small>${data.pointed_since_count} opération(s) · ${data.counts.rapprochee} rapprochée(s), ${data.counts.pointee} pointée(s), ${data.counts.saisie} en saisie</small></div>
      <div class="reconciliation-tile"><span>SOLDE BANCAIRE THÉORIQUE</span><strong>${data.theoretical_balance === null ? '—' : money(data.theoretical_balance)}</strong><small>Jalon confirmé + pointées signées</small></div>
      <button type="button" class="reconciliation-tile gap ${gapClass}" id="reconciliationGap" aria-expanded="false" title="Cliquer pour le détail du calcul">
        <span>ÉCART RESTANT — CLIQUER POUR EXPLIQUER</span><strong>${gap === null || gap === undefined ? 'Non calculable' : signedMoney(gap)}</strong>
        <small>${data.gap_target ? `${escapeHtml(data.gap_target.label)} : ${money(data.gap_target.balance)}` : 'Sans jalon confirmé, pas d’écart calculable'}</small>
      </button>
    </div>
    <div class="reconciliation-explain" id="reconciliationExplain" hidden>
      <p><strong>Formule :</strong> ${escapeHtml(data.explanation?.formula || '')}</p>
      <table class="reconciliation-inputs"><thead><tr><th>Entrée</th><th>Valeur</th><th>Date</th><th>Source</th></tr></thead><tbody>${inputs}</tbody></table>
      <p class="savings-hint">${escapeHtml(data.explanation?.note || '')}</p>
    </div>
    ${data.warnings?.length ? `<div class="account-controls"><strong>À regarder</strong><ul>${data.warnings.map(w => `<li>${escapeHtml(w.message)}</li>`).join('')}</ul></div>` : ''}
    <h3>Jalons de solde</h3>
    <ul class="milestone-list">${milestones || '<li class="savings-hint">Aucun jalon pour ce compte.</li>'}</ul>
    <h3>Opérations pointées depuis le dernier jalon confirmé</h3>
    <ul class="reconciliation-ops">${pointed || '<li class="savings-hint">Aucune opération pointée depuis le jalon.</li>'}</ul>
    ${oldUnpointed ? `<h3>Opérations anciennes non pointées</h3><ul class="reconciliation-ops old">${oldUnpointed}</ul>` : ''}`;
  const gapButton = $('#reconciliationGap');
  if (gapButton) gapButton.addEventListener('click', () => {
    const explain = $('#reconciliationExplain');
    explain.hidden = !explain.hidden;
    gapButton.setAttribute('aria-expanded', explain.hidden ? 'false' : 'true');
  });
  resetMilestoneForm();
}

function resetMilestoneForm() {
  const form = $('#milestoneForm');
  if (!form) return;
  form.reset();
  form.elements.milestone_id.value = '';
  form.elements.date.value = new Date().toISOString().slice(0, 10);
  $('#milestoneFormTitle').textContent = 'Ajouter un jalon de solde';
  $('#milestoneSubmit').textContent = 'Ajouter le jalon';
  $('#milestoneCancelEdit').hidden = true;
  $('#milestoneError').textContent = '';
}

async function saveMilestone(event) {
  event.preventDefault();
  const form = event.currentTarget;
  const accountId = state.reconciliationAccountId;
  if (!accountId) return;
  const milestoneId = form.elements.milestone_id.value;
  const payload = {
    date: form.elements.date.value,
    bank_balance: Number(form.elements.bank_balance.value),
    source: form.elements.source.value,
    note: form.elements.note.value,
    confirmed: Boolean(form.elements.confirmed.checked),
  };
  try {
    if (milestoneId) {
      await api(`/api/milestones/${milestoneId}`, {
        method: 'PUT', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      });
      if (payload.confirmed) {
        const confirmed = await api(`/api/milestones/${milestoneId}/confirm`, { method: 'POST' });
        showToast(`Jalon confirmé : ${confirmed.reconciled_count} opération(s) rapprochée(s).`);
      } else {
        showToast('Jalon de solde modifié.');
      }
    } else {
      const created = await api(`/api/savings/${accountId}/milestones`, {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      });
      showToast(created.confirmed
        ? `Jalon confirmé : ${created.reconciled_count} opération(s) rapprochée(s).`
        : 'Jalon de solde ajouté (non confirmé).');
    }
    await loadAccountControls();
    renderSavings();
    await openReconciliation(accountId);
    await loadTransactions().catch(() => {});
  } catch (error) {
    $('#milestoneError').textContent = error.message;
  }
}

async function handleMilestoneActions(event) {
  const openButton = event.target.closest('[data-reconciliation-open]');
  if (openButton) { openReconciliation(openButton.dataset.reconciliationOpen); return; }
  const confirmButton = event.target.closest('[data-milestone-confirm]');
  const reopenButton = event.target.closest('[data-milestone-reopen]');
  const editButton = event.target.closest('[data-milestone-edit]');
  const deleteButton = event.target.closest('[data-milestone-delete]');
  const accountId = state.reconciliationAccountId;
  try {
    if (confirmButton) {
      const result = await api(`/api/milestones/${confirmButton.dataset.milestoneConfirm}/confirm`, { method: 'POST' });
      showToast(`Jalon confirmé : ${result.reconciled_count} opération(s) pointée(s) devenue(s) rapprochée(s).`);
    } else if (reopenButton) {
      if (!confirm('Rouvrir ce jalon confirmé ? Les opérations rapprochées par ce jalon repasseront « pointées » et redeviendront modifiables.')) return;
      const result = await api(`/api/milestones/${reopenButton.dataset.milestoneReopen}/reopen`, {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ confirm: true }),
      });
      showToast(`Jalon rouvert : ${result.released_count} opération(s) repassée(s) pointée(s).`);
    } else if (editButton) {
      const milestone = (state.reconciliationDetail?.milestones || [])
        .find(item => Number(item.id) === Number(editButton.dataset.milestoneEdit));
      if (!milestone) return;
      const form = $('#milestoneForm');
      form.elements.milestone_id.value = milestone.id;
      form.elements.date.value = milestone.date;
      form.elements.bank_balance.value = milestone.bank_balance;
      form.elements.source.value = milestone.source;
      form.elements.note.value = milestone.note || '';
      form.elements.confirmed.checked = false;
      $('#milestoneFormTitle').textContent = 'Modifier le jalon de solde';
      $('#milestoneSubmit').textContent = 'Enregistrer le jalon';
      $('#milestoneCancelEdit').hidden = false;
      form.scrollIntoView({ behavior: 'smooth', block: 'center' });
      return;
    } else if (deleteButton) {
      if (!confirm('Supprimer ce jalon de solde non confirmé ?')) return;
      await api(`/api/milestones/${deleteButton.dataset.milestoneDelete}`, { method: 'DELETE' });
      showToast('Jalon de solde supprimé.');
    } else {
      return;
    }
    await loadAccountControls();
    renderSavings();
    if (accountId) await openReconciliation(accountId);
    await loadTransactions().catch(() => {});
  } catch (error) {
    showToast(error.message, true);
  }
}


// ---- Import bancaire CSV + file d'imports + règles (Lot 1) ---------------
const BANK_IMPORT_ACTION_LABELS = {
  create: 'Nouvelle opération', ignore: 'Ignorer', merge: 'Fusionner (doublon)',
  transfer: 'Transfert interne', recurrence: 'Valider la récurrence en attente',
};

function bankImportAccounts() {
  return (state.savingsAccounts || []).filter(account => account.active !== 0);
}

function renderBankImportAccounts() {
  const select = $('#bankImportAccount');
  if (!select) return;
  const current = select.value;
  select.innerHTML = bankImportAccounts().map(account =>
    `<option value="${account.id}">${escapeHtml(account.name)}${account.bank ? ` — ${escapeHtml(account.bank)}` : ''}</option>`).join('');
  if (current && bankImportAccounts().some(account => String(account.id) === current)) {
    select.value = current;
  }
}

async function loadBankImportJournal() {
  const box = $('#bankImportJournal');
  if (!box) return;
  renderBankImportAccounts();
  try {
    const data = await api('/api/bank-import/batches');
    state.bankImportBatches = data.batches || [];
    state.categorizationRules = data.rules || [];
    renderBankImportJournal();
    renderCategorizationRules();
  } catch (error) {
    box.innerHTML = `<p class="form-error">${escapeHtml(error.message)}</p>`;
  }
}

function renderBankImportJournal() {
  const box = $('#bankImportJournal');
  if (!box) return;
  const batches = state.bankImportBatches || [];
  if (!batches.length) {
    box.innerHTML = '<p class="savings-hint">Aucun import pour le moment. Le premier lot validé apparaîtra ici, annulable en bloc.</p>';
    return;
  }
  box.innerHTML = `<ul class="milestone-list">${batches.map(batch => `
    <li class="milestone-item">
      <span><strong>${escapeHtml(batch.filename || 'extrait.csv')}</strong> · ${escapeHtml(batch.account_name || '')}
      <small>${escapeHtml(String(batch.created_at || '').slice(0, 16).replace('T', ' '))} · ${batch.lines_total} ligne(s) · ${batch.created_count} créée(s), ${batch.merged_count} fusionnée(s), ${batch.transfer_count} transfert(s), ${batch.recurrence_count} récurrence(s) validée(s), ${batch.ignored_count} ignorée(s)${batch.milestone_id ? ' · jalon proposé créé' : ''}</small></span>
      <span class="pointage-badge ${batch.status === 'cancelled' ? 'saisie' : 'pointee'}">${batch.status === 'cancelled' ? 'Annulé' : 'Appliqué'}</span>
      <span class="milestone-actions">${batch.status === 'cancelled' || state.readOnly ? '' :
        `<button type="button" class="button button-quiet" data-bank-import-cancel="${batch.id}">Annuler le lot…</button>`}</span>
    </li>`).join('')}</ul>`;
}

async function bankImportPreview() {
  const fileInput = $('#bankImportFile');
  const accountId = $('#bankImportAccount')?.value;
  const errorBox = $('#bankImportError');
  errorBox.textContent = '';
  if (!accountId) { errorBox.textContent = 'Choisissez le compte de cet extrait.'; return; }
  if (!fileInput.files?.length) { errorBox.textContent = 'Choisissez le fichier CSV exporté par votre banque.'; return; }
  const form = new FormData();
  form.append('file', fileInput.files[0]);
  form.append('account_id', accountId);
  if (state.bankImportMapping) form.append('mapping', JSON.stringify(state.bankImportMapping));
  if (state.bankImportDelimiter) form.append('delimiter', state.bankImportDelimiter);
  try {
    $('#bankImportStatus').textContent = 'Lecture du fichier…';
    const data = await api('/api/bank-import/preview', { method: 'POST', body: form });
    state.bankImportPreviewData = data;
    state.bankImportMapping = data.mapping;
    state.bankImportDelimiter = data.delimiter;
    $('#bankImportStatus').textContent = '';
    renderBankImportPreview(data);
  } catch (error) {
    $('#bankImportStatus').textContent = '';
    errorBox.textContent = error.message;
  }
}

function bankImportMappingHtml(data) {
  const fields = Object.entries(data.mapping_fields || {});
  const options = selected => `<option value="">— non utilisée —</option>` +
    data.headers.map((header, index) =>
      `<option value="${index}" ${selected !== null && selected !== undefined && Number(selected) === index ? 'selected' : ''}>${escapeHtml(header || `Colonne ${index + 1}`)}</option>`).join('');
  return `<details class="bank-import-mapping" ${data.mapping_remembered ? '' : 'open'}>
    <summary>Mapping des colonnes ${data.mapping_remembered ? '(mémorisé pour ce compte)' : '(détecté, à vérifier)'} · séparateur « ${escapeHtml(data.delimiter === '\t' ? 'tabulation' : data.delimiter)} » · dates ${escapeHtml(data.date_format || 'auto')}</summary>
    <div class="form-grid">${fields.map(([field, label]) =>
      `<label class="field"><span>${escapeHtml(label)}</span><select data-bank-import-mapping="${field}">${options(data.mapping[field])}</select></label>`).join('')}
    </div>
    <button type="button" class="button button-quiet" id="bankImportRemap">Relire avec ce mapping</button>
    <small class="savings-hint">Le mapping validé à l'import est mémorisé pour ce compte : le prochain export de la même banque sera lu directement.</small>
  </details>`;
}

function renderBankImportPreview(data) {
  const box = $('#bankImportPreview');
  if (!box) return;
  box.hidden = false;
  const counts = data.counts || {};
  const summary = Object.entries(BANK_IMPORT_ACTION_LABELS)
    .filter(([action]) => counts[action])
    .map(([action, label]) => `${counts[action]} × ${label.toLocaleLowerCase('fr')}`)
    .join(' · ');
  const rows = (data.proposals || []).map(item => `
    <tr data-bank-import-row="${item.row}">
      <td><label class="tx-select"><input type="checkbox" data-bank-import-check="${item.row}" ${item.action !== 'ignore' ? 'checked' : ''} aria-label="Valider la ligne ${item.row}"></label></td>
      <td>${fmtDate(item.date)}<br><small class="muted-cell">ligne ${item.row}</small></td>
      <td><input class="bank-import-label" data-bank-import-label="${item.row}" value="${escapeHtml(item.label)}" maxlength="160" aria-label="Libellé ligne ${item.row}">
        <br><small class="muted-cell">${escapeHtml(item.bank_label || '')}${item.communication ? ` · ${escapeHtml(item.communication)}` : ''}</small>
        <br><small class="bank-import-explain">${escapeHtml(item.explanation)}${item.rule ? ` Règle « ${escapeHtml(item.rule.pattern)} » appliquée (${item.rule.hits} fois).` : ''}</small>
        ${item.duplicate ? `<br><small class="muted-cell">Existant : ${fmtDate(item.duplicate.date)} · ${escapeHtml(item.duplicate.label)} · ${money(Math.abs(item.duplicate.amount))}</small>` : ''}
        ${item.recurrence ? `<br><small class="muted-cell">En attente : ${fmtDate(item.recurrence.date)} · ${escapeHtml(item.recurrence.label)}</small>` : ''}
      </td>
      <td><select data-bank-import-category="${item.row}" aria-label="Nature ligne ${item.row}">
        ${(item.categories || ['À classer']).map(name =>
          `<option value="${escapeHtml(name)}" ${name === item.category ? 'selected' : ''}>${escapeHtml(name)}</option>`).join('')}
        </select>
        ${item.counterparty && !item.rule ? `<button type="button" class="button button-quiet bank-import-rule" data-bank-import-rule="${item.row}" title="Créer une règle : toujours classer ${escapeHtml(item.counterparty)} ainsi">Toujours classer ainsi</button>` : ''}
      </td>
      <td><select data-bank-import-action="${item.row}" aria-label="Proposition ligne ${item.row}">
        ${Object.entries(BANK_IMPORT_ACTION_LABELS).map(([action, label]) =>
          `<option value="${action}" ${action === item.action ? 'selected' : ''}>${label}</option>`).join('')}
        </select></td>
      <td class="align-right"><span class="amount ${item.kind}">${item.amount > 0 ? '+' : '−'}${money(Math.abs(item.amount))}</span>
        ${item.balance !== null && item.balance !== undefined ? `<br><small class="muted-cell">solde ${money(item.balance)}</small>` : ''}</td>
    </tr>`).join('');
  const milestone = data.proposed_milestone ? `
    <label class="field checkbox-field bank-import-milestone"><span>Jalon de solde proposé</span>
      <span class="switch-row"><input type="checkbox" id="bankImportMilestone">
      <span class="switch" aria-hidden="true"></span>
      <em>Créer le jalon non confirmé de ${money(data.proposed_milestone.bank_balance)} au ${fmtDate(data.proposed_milestone.date)} (solde final du fichier), à confirmer ensuite dans Rapprochement</em></span>
      <small class="savings-hint">${escapeHtml(data.proposed_milestone.explanation)}</small>
    </label>` : '';
  box.innerHTML = `
    <h3>Aperçu — ${escapeHtml(data.filename)} · ${escapeHtml(data.account.name)}</h3>
    <p class="savings-hint">${escapeHtml(summary || 'Aucune ligne')} · ${data.safe_count} proposition(s) sûre(s) (nouvelle opération déjà classée). Aucune écriture avant validation.${data.demo_readonly ? ' Mode démo : aperçu seulement, écriture refusée.' : ''}</p>
    ${bankImportMappingHtml(data)}
    ${data.errors?.length ? `<p class="form-error">${data.errors.length} ligne(s) illisible(s) ignorée(s) : ${data.errors.map(error => `ligne ${error.row}`).join(', ')}.</p>` : ''}
    <div class="settings-actions">
      <button type="button" class="button button-quiet" id="bankImportCheckSafe">Cocher les propositions sûres</button>
      <button type="button" class="button button-quiet" id="bankImportCheckAll">Tout cocher</button>
      <button type="button" class="button button-quiet" id="bankImportCheckNone">Tout décocher</button>
    </div>
    <div class="bank-import-table-wrap"><table class="bank-import-table">
      <thead><tr><th></th><th>Date</th><th>Opération et proposition expliquée</th><th>Nature</th><th>Action</th><th class="align-right">Montant</th></tr></thead>
      <tbody>${rows}</tbody></table></div>
    ${milestone}
    <div class="settings-actions">
      <button type="button" class="button button-primary" id="bankImportCommit" ${state.readOnly ? 'disabled title="Mode démo : aperçu seulement"' : ''}>Valider les lignes cochées</button>
      <span class="settings-status" id="bankImportCommitStatus" role="status"></span>
    </div>`;
  $('#bankImportRemap')?.addEventListener('click', () => {
    const mapping = {};
    $$('[data-bank-import-mapping]').forEach(select => {
      mapping[select.dataset.bankImportMapping] = select.value === '' ? null : Number(select.value);
    });
    state.bankImportMapping = mapping;
    bankImportPreview();
  });
  const setChecks = predicate => {
    (data.proposals || []).forEach(item => {
      const checkbox = document.querySelector(`[data-bank-import-check="${item.row}"]`);
      if (checkbox) checkbox.checked = predicate(item);
    });
  };
  $('#bankImportCheckSafe')?.addEventListener('click', () => setChecks(item => item.safe));
  $('#bankImportCheckAll')?.addEventListener('click', () => setChecks(() => true));
  $('#bankImportCheckNone')?.addEventListener('click', () => setChecks(() => false));
  $('#bankImportCommit')?.addEventListener('click', bankImportCommit);
  box.querySelectorAll('[data-bank-import-rule]').forEach(button =>
    button.addEventListener('click', () => bankImportCreateRule(button, data)));
}

async function bankImportCreateRule(button, data) {
  const row = Number(button.dataset.bankImportRule);
  const item = (data.proposals || []).find(proposal => proposal.row === row);
  if (!item) return;
  const category = document.querySelector(`[data-bank-import-category="${row}"]`)?.value;
  try {
    await api('/api/categorization-rules', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        pattern: item.counterparty, field: 'counterparty', kind: item.kind,
        category, origin: item.counterparty,
      }),
    });
    showToast(`Règle créée : « ${item.counterparty} » sera classé « ${category} » aux prochains imports.`);
    button.remove();
    await loadBankImportJournal();
  } catch (error) {
    showToast(error.message, true);
  }
}

async function bankImportCommit() {
  const data = state.bankImportPreviewData;
  const fileInput = $('#bankImportFile');
  if (!data || !fileInput.files?.length) return;
  const decisions = (data.proposals || []).map(item => {
    const checked = document.querySelector(`[data-bank-import-check="${item.row}"]`)?.checked;
    const action = checked
      ? (document.querySelector(`[data-bank-import-action="${item.row}"]`)?.value || item.action)
      : 'ignore';
    return {
      row: item.row, action,
      label: document.querySelector(`[data-bank-import-label="${item.row}"]`)?.value || item.label,
      category: document.querySelector(`[data-bank-import-category="${item.row}"]`)?.value || item.category,
      member: item.member, origin: item.origin,
      transaction_id: item.duplicate?.id || item.recurrence?.id || null,
      transfer_account_id: item.transfer_account?.id || null,
    };
  });
  const form = new FormData();
  form.append('file', fileInput.files[0]);
  form.append('account_id', String(data.account.id));
  form.append('mapping', JSON.stringify(state.bankImportMapping || data.mapping));
  form.append('delimiter', state.bankImportDelimiter || data.delimiter);
  form.append('decisions', JSON.stringify(decisions));
  if ($('#bankImportMilestone')?.checked) form.append('create_milestone', '1');
  try {
    $('#bankImportCommitStatus').textContent = 'Écriture du lot…';
    const result = await api('/api/bank-import/commit', { method: 'POST', body: form });
    const counts = result.counts || {};
    showToast(`Import appliqué : ${counts.create || 0} créée(s), ${counts.merge || 0} fusionnée(s), ${counts.transfer || 0} transfert(s), ${counts.recurrence || 0} récurrence(s) validée(s), ${counts.ignore || 0} ignorée(s). Lot annulable dans le journal.`);
    state.bankImportPreviewData = null;
    $('#bankImportPreview').hidden = true;
    fileInput.value = '';
    await loadBankImportJournal();
    await loadAccountControls();
    renderSavings();
    await loadTransactions().catch(() => {});
    await refreshDashboard().catch(() => {});
  } catch (error) {
    $('#bankImportCommitStatus').textContent = '';
    $('#bankImportError').textContent = error.message;
  }
}

async function handleBankImportJournalClick(event) {
  const button = event.target.closest('[data-bank-import-cancel]');
  if (!button) return;
  if (!confirm('Annuler ce lot d’import en bloc ? Les opérations créées seront supprimées et les opérations fusionnées restaurées.')) return;
  try {
    const result = await api(`/api/bank-import/batches/${button.dataset.bankImportCancel}/cancel`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ confirm: true }),
    });
    showToast(`Lot annulé : ${result.removed} opération(s) supprimée(s), ${result.restored} restaurée(s).`);
    await loadBankImportJournal();
    await loadAccountControls();
    renderSavings();
    await loadTransactions().catch(() => {});
  } catch (error) {
    showToast(error.message, true);
  }
}

// ---- Règles de catégorisation (Paramètres) --------------------------------
function renderRuleCategoryOptions() {
  const kind = $('#ruleKind')?.value || 'expense';
  const select = $('#ruleCategory');
  if (!select) return;
  const names = kind === 'any'
    ? [...new Set([...(state.categories.expense || []), ...(state.categories.income || [])])]
    : (state.categories[kind] || ['À classer']);
  const current = select.value;
  select.innerHTML = '<option value="">— aucune —</option>' + names.map(name =>
    `<option value="${escapeHtml(name)}" ${name === current ? 'selected' : ''}>${escapeHtml(name)}</option>`).join('');
}

function renderCategorizationRules() {
  const box = $('#rulesList');
  if (!box) return;
  renderRuleCategoryOptions();
  const rules = state.categorizationRules || [];
  $('#rulesBadge').textContent = `${rules.length} RÈGLE${rules.length === 1 ? '' : 'S'}`;
  if (!rules.length) {
    box.innerHTML = '<p class="savings-hint">Aucune règle pour le moment. Créez-en une ci-dessus, ou depuis l’aperçu d’import avec « Toujours classer ainsi ».</p>';
    return;
  }
  const fieldLabels = { any: 'partout', counterparty: 'contrepartie', label: 'libellé', communication: 'communication' };
  const kindLabels = { any: 'recettes et dépenses', income: 'recettes', expense: 'dépenses' };
  box.innerHTML = `<ul class="milestone-list">${rules.map(rule => `
    <li class="milestone-item">
      <span><strong>« ${escapeHtml(rule.pattern)} »</strong> dans ${fieldLabels[rule.field] || rule.field} · ${kindLabels[rule.kind] || rule.kind}
      <small>→ ${[rule.category && `nature ${rule.category}`, rule.member && `membre ${rule.member}`, rule.origin && `origine ${rule.origin}`].filter(Boolean).map(escapeHtml).join(' · ') || '—'}${rule.amount_min !== null && rule.amount_min !== undefined ? ` · dès ${money(rule.amount_min)}` : ''}${rule.amount_max !== null && rule.amount_max !== undefined ? ` · jusqu’à ${money(rule.amount_max)}` : ''} · appliquée ${rule.hits} fois</small></span>
      <span class="pointage-badge ${rule.active ? 'pointee' : 'saisie'}">${rule.active ? 'Active' : 'Inactive'}</span>
      <span class="milestone-actions">
        <button type="button" class="button button-quiet" data-rule-edit="${rule.id}">Modifier</button>
        <button type="button" class="button button-quiet" data-rule-toggle="${rule.id}">${rule.active ? 'Désactiver' : 'Réactiver'}</button>
        <button type="button" class="button button-quiet" data-rule-delete="${rule.id}">Supprimer</button>
      </span>
    </li>`).join('')}</ul>`;
}

function resetRuleForm() {
  const form = $('#ruleForm');
  if (!form) return;
  form.reset();
  form.elements.rule_id.value = '';
  form.elements.active.checked = true;
  $('#ruleSubmit').textContent = 'Ajouter la règle';
  $('#ruleCancelEdit').hidden = true;
  renderRuleCategoryOptions();
}

async function saveCategorizationRule(event) {
  event.preventDefault();
  const form = event.currentTarget;
  const payload = {
    pattern: form.elements.pattern.value, field: form.elements.field.value,
    kind: form.elements.kind.value, category: form.elements.category.value,
    member: form.elements.member.value, origin: form.elements.origin.value,
    amount_min: form.elements.amount_min.value || null,
    amount_max: form.elements.amount_max.value || null,
    active: form.elements.active.checked ? 1 : 0,
  };
  try {
    const ruleId = form.elements.rule_id.value;
    await api(ruleId ? `/api/categorization-rules/${ruleId}` : '/api/categorization-rules', {
      method: ruleId ? 'PUT' : 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
    $('#ruleStatus').textContent = ruleId ? 'Règle modifiée.' : 'Règle ajoutée.';
    resetRuleForm();
    await loadBankImportJournal();
  } catch (error) {
    $('#ruleStatus').textContent = error.message;
  }
}

async function handleRuleActions(event) {
  const edit = event.target.closest('[data-rule-edit]');
  const toggle = event.target.closest('[data-rule-toggle]');
  const remove = event.target.closest('[data-rule-delete]');
  if (!edit && !toggle && !remove) return;
  const id = Number((edit || toggle || remove).dataset.ruleEdit
    || (edit || toggle || remove).dataset.ruleToggle
    || (edit || toggle || remove).dataset.ruleDelete);
  const rule = (state.categorizationRules || []).find(item => Number(item.id) === id);
  try {
    if (edit && rule) {
      const form = $('#ruleForm');
      form.elements.rule_id.value = rule.id;
      form.elements.pattern.value = rule.pattern;
      form.elements.field.value = rule.field;
      form.elements.kind.value = rule.kind;
      renderRuleCategoryOptions();
      form.elements.category.value = rule.category || '';
      form.elements.member.value = rule.member || '';
      form.elements.origin.value = rule.origin || '';
      form.elements.amount_min.value = rule.amount_min ?? '';
      form.elements.amount_max.value = rule.amount_max ?? '';
      form.elements.active.checked = Boolean(rule.active);
      $('#ruleSubmit').textContent = 'Enregistrer la règle';
      $('#ruleCancelEdit').hidden = false;
      form.scrollIntoView({ behavior: 'smooth', block: 'center' });
      return;
    }
    if (toggle && rule) {
      await api(`/api/categorization-rules/${id}`, {
        method: 'PUT', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ ...rule, active: rule.active ? 0 : 1 }),
      });
      showToast(rule.active ? 'Règle désactivée.' : 'Règle réactivée.');
    }
    if (remove) {
      if (!confirm('Supprimer cette règle de catégorisation ?')) return;
      await api(`/api/categorization-rules/${id}`, { method: 'DELETE' });
      showToast('Règle supprimée.');
    }
    await loadBankImportJournal();
  } catch (error) {
    showToast(error.message, true);
  }
}


function renderTransactions() {
  const search=$('#searchTransactions').value.trim().toLocaleLowerCase('fr');
  const rows=state.transactions.filter(item=>`${item.label} ${categoriesOf(item)} ${item.origin} ${item.member} ${item.account_name || ''} ${item.transfer_account_name || ''}`.toLocaleLowerCase('fr').includes(search));
  if (state.txView === 'grouped') renderGroupedTransactions(rows);
  else $('#transactionRows').innerHTML=rows.map(transactionRowHtml).join('');
  $('#transactionsEmpty').hidden=rows.length>0;
  const countLabel = `${rows.length} opération${rows.length===1?'':'s'} affichée${rows.length===1?'':'s'}`;
  const pendingCount = rows.filter(transactionPending).length;
  const transferRows = rows.filter(isTransferTransaction);
  const countedTransfers = transferRows.filter(item => transferEffect(item)).length;
  const neutralTransfers = transferRows.filter(item => !transferEffect(item)).length;
  const summaryBits = [];
  if (pendingCount) summaryBits.push(`${pendingCount} à valider hors totaux`);
  if (countedTransfers) summaryBits.push(`${countedTransfers} transfert${countedTransfers === 1 ? '' : 's'} compté${countedTransfers === 1 ? '' : 's'} dans les totaux`);
  if (neutralTransfers) summaryBits.push(`${neutralTransfers} transfert${neutralTransfers === 1 ? '' : 's'} entre comptes courants hors totaux`);
  const transferLabel = summaryBits.length ? ` · ${summaryBits.join(' · ')}` : '';
  const scopeMonth = $('#monthFilter').value;
  const scopeName = scopeMonth ? (state.months[Number(scopeMonth) - 1] || '') : '';
  const scopeLabel = scopeMonth
    ? `${String(scopeName).toLocaleLowerCase('fr')} ${state.year}`
    : `toute l’année ${state.year}`;
  $('#transactionCount').textContent = state.txView === 'grouped'
    ? `${countLabel}${transferLabel} · ${scopeLabel} · regroupées par nature`
    : `${countLabel}${transferLabel} · ${scopeLabel}`;
  $('#txModeHint').textContent = state.txView === 'grouped'
    ? 'Cliquez sur une nature pour afficher ses opérations.'
    : 'Chaque opération sur une ligne.';
  $('#txExpandAll').hidden = state.txView !== 'grouped' || !rows.length;
  $('#txExpandAll').textContent = state.txGroupOpen.size ? 'Tout replier' : 'Tout déplier';
  $$('[data-tx-view]').forEach(button => button.classList.toggle('active', button.dataset.txView === state.txView));
  updateFilterResetVisibility();
  updatePointageBatchBar();
}

function setTransactionView(view) {
  if (view !== 'list' && view !== 'grouped') return;
  state.txView = view;
  if (view !== 'grouped') state.txGroupOpen.clear();
  renderTransactions();
}

function handleTransactionGroupClick(event) {
  const row = event.target.closest('[data-group-toggle]');
  if (!row) return;
  if (event.target.closest('[data-delete]')) return;
  const key = row.dataset.groupToggle;
  if (state.txGroupOpen.has(key)) state.txGroupOpen.delete(key);
  else state.txGroupOpen.add(key);
  renderTransactions();
}

function toggleExpandAllGroups() {
  const search=$('#searchTransactions').value.trim().toLocaleLowerCase('fr');
  const rows=state.transactions.filter(item=>`${item.label} ${categoriesOf(item)} ${item.origin} ${item.member} ${item.account_name || ''} ${item.transfer_account_name || ''}`.toLocaleLowerCase('fr').includes(search));
  const keys = [...groupedTransactions(rows).keys()];
  if (state.txGroupOpen.size) state.txGroupOpen.clear();
  else keys.forEach(key => state.txGroupOpen.add(key));
  renderTransactions();
}

function updateFilterResetVisibility() {
  const active = Boolean($('#searchTransactions').value.trim() || $('#monthFilter').value || $('#kindFilter').value || $('#categoryFilter').value || $('#originFilter').value);
  $('#clearFilters').hidden = !active;
}

function clearTransactionFilters() {
  $('#searchTransactions').value='';
  $('#kindFilter').value='';
  $('#categoryFilter').value='';
  $('#originFilter').value='';
  // Retour au mois par défaut : le mois en cours (ou le dernier mois accessible de l’année),
  // pour que le bilan du mois et la liste restent alignés.
  const today = currentPeriod();
  const maxMonth = maxMonthForYear(state.year);
  const month = Math.max(1, Math.min(today.month, maxMonth || 1));
  state.summaryMonth = month;
  $('#summaryMonth').value = String(month);
  $('#monthFilter').value = String(month);
  loadMonthSummary();
  loadTransactions();
}

function filterTransactionRows() { renderTransactions(); }

async function deleteTransaction(event) {
  const button=event.target.closest('[data-delete]');
  if(!button)return;
  if(!confirm('Supprimer cette opération ? Cette action est définitive.'))return;
  try {
    const deletedId = Number(button.dataset.delete);
    const deleted = state.transactions.find(entry => Number(entry.id) === deletedId);
    const wasTransfer = Boolean(deleted && deleted.kind === 'transfer');
    await api(`/api/transactions/${button.dataset.delete}`,{method:'DELETE'});
    showToast(wasTransfer ? 'Transfert supprimé : le montant est rendu au compte source et retiré au compte destinataire.' : 'Opération supprimée.');
    if (wasTransfer) await refreshSavingsAccounts();
    await refreshDashboard();
    loadTransactions();
  }
  catch(error) { showToast(error.message,true); }
}

async function requestTransactionToRecurring(button, force = false) {
  const transactionId = Number(button.dataset.transactionRecurring);
  if (!transactionId) return;
  button.disabled = true;
  try {
    const result = await api(`/api/transactions/${transactionId}/to-recurring`, {
      method: 'POST', headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({ force: Boolean(force) }),
    });
    const day = Number(result.day || 1);
    const next = result.next_occurrence
      ? ` Prochaine occurrence : ${fmtDate(result.next_occurrence)}.`
      : ` Elle sera générée automatiquement le mois suivant (le ${day} du mois).`;
    showToast(`Récurrence « ${result.label} » créée.${next}`);
    await loadTransactions();
    if ($('#view-recurring').classList.contains('active')) loadRecurring();
  } catch (error) {
    const conflicts = Array.isArray(error.data?.conflicts) ? error.data.conflicts : [];
    if (error.status === 409 && error.data?.requires_confirmation && conflicts.length) {
      const preview = conflicts.slice(0, 5).map(conflict => {
        const reason = conflict.reason === 'already_linked'
          ? 'déjà liée à cette opération'
          : conflict.reason === 'identical' ? 'récurrence identique' : 'récurrence proche';
        const auto = Number(conflict.auto) === 1 ? ', auto' : '';
        return `• « ${conflict.label} » — ${money(conflict.amount)}, le ${conflict.day} du mois (${reason}${auto})`;
      }).join('\n');
      const more = conflicts.length > 5 ? `\n… et ${conflicts.length - 5} autre(s).` : '';
      const confirmed = confirm(`${error.data.error || error.message}\n\n${preview}${more}\n\nVérifiez cette récurrence dans l’écran « Récurrences », ou créez quand même une nouvelle récurrence.`);
      if (confirmed) {
        await requestTransactionToRecurring(button, true);
        return;
      }
      return;
    }
    showToast(error.message, true);
  } finally {
    button.disabled = false;
  }
}

function convertTransactionToRecurring(event) {
  const button = event.target.closest('[data-transaction-recurring]');
  if (!button) return;
  requestTransactionToRecurring(button);
}

function editTransaction(event) {
  const button = event.target.closest('[data-transaction-edit]');
  if (!button) return;
  const transactionId = Number(button.dataset.transactionEdit);
  const item = state.transactions.find(entry => entry.id === transactionId);
  if (item) openTransaction(item);
}

async function validateTransaction(event) {
  const button = event.target.closest('[data-transaction-validate]');
  if (!button) return;
  const transactionId = Number(button.dataset.transactionValidate);
  if (!transactionId) return;
  button.disabled = true;
  try {
    const updated = await api(`/api/transactions/${transactionId}/validate`, { method: 'POST' });
    state.transactions = state.transactions.map(item => item.id === transactionId ? updated : item);
    showToast(`Opération « ${updated.label} » validée : elle est maintenant comptée dans les totaux.`);
    // Un transfert validé débite le compte source et crédite le destinataire à ce moment.
    if (updated && updated.kind === 'transfer') await refreshSavingsAccounts();
    await refreshDashboard();
    renderTransactions();
  } catch (error) {
    button.disabled = false;
    showToast(error.message, true);
  }
}

async function handleTransactionAccountChange(event) {
  const select = event.target.closest('[data-account-set]');
  if (!select) return;
  const transactionId = Number(select.dataset.accountSet);
  const accountId = Number(select.value);
  if (!transactionId || !accountId) return;
  select.disabled = true;
  try {
    const updated = await api(`/api/transactions/${transactionId}/account`, {
      method: 'PUT', headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({account_id: accountId}),
    });
    state.transactions = state.transactions.map(item => item.id === transactionId ? updated : item);
    showToast('Compte de l’opération mis à jour.');
    renderTransactions();
  } catch (error) {
    showToast(error.message, true);
    loadTransactions();
  }
}

function chooseKind(kind) {
  if (!['expense', 'income', 'transfer'].includes(kind)) kind = 'expense';
  $('#transactionForm [name="kind"]').value=kind;
  $$('[data-kind]').forEach(button=>button.classList.toggle('selected',button.dataset.kind===kind));
  const isTransfer = kind === 'transfer';
  const allocationSection = $('#transactionAllocationSection');
  if (allocationSection) allocationSection.hidden = isTransfer;
  const originField = $('#transactionOriginField');
  if (originField) originField.hidden = isTransfer;
  const transferInfo = $('#transferInfo');
  if (transferInfo) transferInfo.hidden = !isTransfer;
  const transferField = $('#transactionTransferField');
  if (transferField) transferField.hidden = !isTransfer;
  const amountLabel = $('#transactionAmountLabel');
  if (amountLabel) amountLabel.textContent = isTransfer ? 'Montant transféré' : 'Montant total';
  const accountLabel = $('#transactionAccountLabel');
  if (accountLabel) accountLabel.textContent = isTransfer ? 'Compte source (débité)' : 'Compte';
  if (!isTransfer) $$('#allocationsList .allocation-row select').forEach(select=>select.innerHTML=categoryOptions(kind,select.value));
  renderTransactionAccountOptions(kind);
}

function renderTransactionAccountOptions(kind) {
  const form = $('#transactionForm');
  if (!form) return;
  const isTransfer = kind === 'transfer';
  const accountSelect = form.elements.account_id;
  const transferSelect = form.elements.transfer_account_id;
  const help = $('#transactionAccountHelp');
  if (!accountSelect) return;
  const previous = accountSelect.value;
  if (isTransfer) {
    const accounts = transferAccountList();
    accountSelect.innerHTML = accounts.length
      ? accounts.map(account => `<option value="${account.id}">${escapeHtml(accountOptionLabel(account, true))}</option>`).join('')
      : '<option value="">Aucun compte disponible</option>';
    const preferred = previous && accounts.some(account => String(account.id) === String(previous))
      ? String(previous)
      : defaultOperationAccountId();
    accountSelect.value = accounts.some(account => String(account.id) === String(preferred))
      ? String(preferred)
      : (accounts[0] ? String(accounts[0].id) : '');
    if (transferSelect) {
      const others = accounts.filter(account => String(account.id) !== String(accountSelect.value));
      transferSelect.innerHTML = others.length
        ? others.map(account => `<option value="${account.id}">${escapeHtml(accountOptionLabel(account, true))}</option>`).join('')
        : '<option value="">Aucun autre compte disponible</option>';
      const common = others.find(account => account.member_id === null || account.member_id === undefined);
      const preferredTo = common || others[0];
      transferSelect.value = preferredTo ? String(preferredTo.id) : '';
    }
    if (help) help.textContent = accounts.length > 1
      ? 'Choisissez le compte débité (ci-dessus) et le compte crédité (ci-dessous).'
      : 'Il faut au moins deux comptes actifs pour enregistrer un transfert.';
  } else {
    const accounts = operationAccountList();
    accountSelect.innerHTML = (accounts.length ? '' : '<option value="">Aucun compte courant désigné</option>')
      + accounts.map(account => `<option value="${account.id}">${escapeHtml(accountOptionLabel(account))}</option>`).join('');
    const fallback = defaultOperationAccountId();
    const chosen = previous && accounts.some(account => String(account.id) === String(previous)) ? String(previous) : fallback;
    accountSelect.value = accounts.some(account => String(account.id) === String(chosen))
      ? String(chosen)
      : (accounts[0] ? String(accounts[0].id) : '');
    if (transferSelect) transferSelect.innerHTML = '';
    if (help) {
      if (!accounts.length) help.textContent = 'Aucun compte courant désigné : précisez les comptes des opérations dans Mon ménage.';
      else if (accounts.length === 1) help.textContent = 'Seul compte des opérations du ménage : proposé par défaut.';
      else {
        const defaultAccount = accounts.find(account => String(account.id) === fallback);
        help.textContent = `Compte qui reçoit la recette ou supporte la dépense${defaultAccount ? ` · proposé par défaut : ${defaultAccount.name}` : ''}.`;
      }
    }
  }
}

function handleTransactionSourceChange() {
  const form = $('#transactionForm');
  if (!form || form.elements.kind.value !== 'transfer') return;
  const sourceId = String(form.elements.account_id.value);
  const transferSelect = form.elements.transfer_account_id;
  if (!transferSelect) return;
  const previousTo = transferSelect.value;
  const others = transferAccountList().filter(account => String(account.id) !== sourceId);
  transferSelect.innerHTML = others.length
    ? others.map(account => `<option value="${account.id}">${escapeHtml(accountOptionLabel(account, true))}</option>`).join('')
    : '<option value="">Aucun autre compte disponible</option>';
  transferSelect.value = others.some(account => String(account.id) === String(previousTo))
    ? String(previousTo)
    : (others[0] ? String(others[0].id) : '');
}

function ensureSelectOption(select, value, label) {
  if (!select || value === null || value === undefined || value === '') return;
  const text = String(value);
  if (![...select.options].some(option => option.value === text)) {
    select.insertAdjacentHTML('beforeend', `<option value="${escapeHtml(text)}">${escapeHtml(label || text)}</option>`);
  }
  select.value = text;
}

function addAllocationRow(category='', amount='') {
  const kind=$('#transactionForm [name="kind"]').value;
  const row=document.createElement('div'); row.className='allocation-row';
  const known = (state.categories[kind] || ['À classer']);
  let options = categoryOptions(kind, category);
  if (category && !known.includes(category)) options += `<option value="${escapeHtml(category)}" selected>${escapeHtml(category)}</option>`;
  row.innerHTML=`<select aria-label="Catégorie">${options}</select><input aria-label="Montant affecté" type="number" step="0.01" placeholder="0,00" value="${escapeHtml(amount)}"><button type="button" class="allocation-remove" aria-label="Retirer ce poste">×</button>`;
  $('#allocationsList').append(row);
  row.querySelector('input').addEventListener('input',updateAllocationTotal);
  updateAllocationTotal();
}

function updateAllocationTotal() {
  const total=$$('#allocationsList input').reduce((sum,input)=>sum+(Number(input.value)||0),0);
  const amount=Number($('#transactionForm [name="amount"]').value)||0;
  const output=$('#allocationTotal');
  output.textContent=`Réparti : ${money(total)}${amount?` · ${Math.abs(total-amount)<.011?'total équilibré':`écart ${money(amount-total)}`}`:''}`;
  output.classList.toggle('mismatch',Boolean(amount)&&Math.abs(total-amount)>.011);
}

function openTransaction(item = null) {
  const form=$('#transactionForm'); form.reset();
  const editing = Boolean(item && item.id);
  state.editingTransaction = editing ? Number(item.id) : null;
  if (form.elements.account_id) form.elements.account_id.innerHTML='';
  if (form.elements.transfer_account_id) form.elements.transfer_account_id.innerHTML='';
  $('#transactionError').textContent=''; $('#allocationsList').innerHTML='';
  $('#transactionModal .section-kicker').textContent = editing ? 'MODIFICATION' : 'NOUVELLE SAISIE';
  $('#transactionModalTitle').textContent = editing ? 'Modifier l’opération' : 'Ajouter une opération';
  form.elements.member.innerHTML = memberOptions(editing ? item.member : '');
  if (editing && form.elements.member) ensureSelectOption(form.elements.member, item.member, item.member);
  const kind = editing ? (isTransferTransaction(item) ? 'transfer' : (item.kind === 'income' ? 'income' : 'expense')) : 'expense';
  chooseKind(kind);
  form.elements.date.value = editing ? String(item.date || '').slice(0, 10) : new Date().toISOString().slice(0,10);
  if (form.elements.next_month) form.elements.next_month.checked = editing ? Number(item.next_month) === 1 : false;
  if (editing) {
    form.elements.label.value = item.label || '';
    form.elements.amount.value = item.amount ?? '';
    form.elements.origin.value = item.origin || '';
    form.elements.notes.value = item.notes || '';
    if (form.elements.account_id) {
      ensureSelectOption(form.elements.account_id, item.account_id, item.account_name);
      if (kind === 'transfer') handleTransactionSourceChange();
    }
    if (kind === 'transfer' && form.elements.transfer_account_id) {
      ensureSelectOption(form.elements.transfer_account_id, item.transfer_account_id, item.transfer_account_name);
    }
    if (kind !== 'transfer') {
      const allocations = Array.isArray(item.allocations) && item.allocations.length
        ? item.allocations
        : [{ category: categoriesOf(item), amount: item.amount }];
      allocations.forEach(allocation => addAllocationRow(allocation.category || 'À classer', allocation.amount));
    }
  } else {
    addAllocationRow();
  }
  renderTransactionPointageBox(editing ? item : null);
  $('#transactionModal').showModal();
}

async function saveTransaction(event) {
  event.preventDefault();
  const form=event.currentTarget;
  const editingId = state.editingTransaction;
  const editing = Boolean(editingId);
  const kind=form.elements.kind.value;
  const isTransfer=kind==='transfer';
  const accountValue=form.elements.account_id ? form.elements.account_id.value : '';
  const data={kind,label:form.elements.label.value,date:form.elements.date.value,amount:Number(form.elements.amount.value),origin:isTransfer?'':form.elements.origin.value,member:form.elements.member.value,notes:form.elements.notes.value,account_id:accountValue?Number(accountValue):null,next_month:Boolean(form.elements.next_month && form.elements.next_month.checked)};
  if (isTransfer) {
    const transferValue=form.elements.transfer_account_id ? form.elements.transfer_account_id.value : '';
    data.transfer_account_id=transferValue?Number(transferValue):null;
  } else {
    data.allocations=$$('#allocationsList .allocation-row').map(row=>({category:row.querySelector('select').value,amount:Number(row.querySelector('input').value)}));
  }
  try {
    const saved = await api(editing ? `/api/transactions/${editingId}` : '/api/transactions',{method:editing?'PUT':'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(data)});
    $('#transactionModal').close();
    state.editingTransaction = null;
    const savedReference = saved && saved.imputation_month ? String(saved.imputation_month) : String(data.date).slice(0, 7);
    const nextMonthNote = Boolean(data.next_month) ? ' (imputée au mois suivant)' : '';
    const pending = Number(saved?.validated) === 0;
    // Un transfert imputé à un mois à venir reste à valider : ses soldes ne bougent qu’à la validation.
    const transferNote = isTransfer && !pending ? ' : compte source débité, compte destinataire crédité' : '';
    const pendingNote = pending ? ' — à valider (✓) pour la compter dans les totaux' : '';
    showToast((editing ? (isTransfer ? 'Transfert modifié' : 'Opération modifiée') : (isTransfer ? 'Transfert enregistré' : 'Opération enregistrée')) + transferNote + '.' + nextMonthNote + pendingNote);
    if ($('#view-transactions').classList.contains('active')) {
      const savedYear = Number(savedReference.slice(0, 4));
      const savedMonth = Number(savedReference.slice(5, 7));
      if (Number.isFinite(savedYear) && savedYear && savedYear !== state.year) {
        state.year = savedYear;
        ensureYearOption(savedYear);
        renderYearSelectors();
      }
      if (savedMonth >= 1 && savedMonth <= 12) {
        state.summaryMonth = savedMonth;
        // Si la liste est filtrée sur un mois, elle suit le mois de l’opération enregistrée.
        if ($('#monthFilter').value) $('#monthFilter').value = String(savedMonth);
      }
      populateMonthSelectors();
      $('#summaryMonth').value = String(state.summaryMonth);
    }
    // Un transfert déplace de l’argent entre deux comptes ; une modification peut aussi
    // avoir converti une opération en transfert (ou l’inverse). On rafraîchit les soldes.
    if (isTransfer || editing) await refreshSavingsAccounts();
    await refreshDashboard();
    if ($('#view-transactions').classList.contains('active')) loadTransactions();
  }
  catch(error) { $('#transactionError').textContent=error.message; }
}

function chooseRecurringKind(kind) {
  $('#recurringForm [name="kind"]').value=kind;
  $$('[data-recurring-kind]').forEach(button=>button.classList.toggle('selected',button.dataset.recurringKind===kind));
  $('#recurringForm [name="category"]').innerHTML=categoryOptions(kind);
}

function chooseRecurringCadence(cadence) {
  const value = cadence === 'once' ? 'once' : 'monthly';
  const form = $('#recurringForm');
  if (!form) return;
  if (form.elements.cadence) form.elements.cadence.value = value;
  $$('[data-recurring-cadence]').forEach(button => button.classList.toggle('selected', button.dataset.recurringCadence === value));
  const dayField = $('#recurringDayField');
  const dateField = $('#recurringDateField');
  if (dayField) dayField.hidden = value === 'once';
  if (dateField) dateField.hidden = value !== 'once';
  if (form.elements.day) {
    form.elements.day.disabled = value === 'once';
    form.elements.day.required = value !== 'once';
  }
  if (form.elements.once_date) {
    form.elements.once_date.disabled = value !== 'once';
    form.elements.once_date.required = value === 'once';
    if (value === 'once' && !form.elements.once_date.value) {
      form.elements.once_date.value = new Date().toISOString().slice(0, 10);
    }
  }
}

function openRecurring(item = null) {
  item = item && typeof item.id === 'number' ? item : null;
  state.editingRecurring=item?.id||null;
  const form=$('#recurringForm');
  form.reset(); $('#recurringError').textContent='';
  form.elements.member.innerHTML=memberOptions(item?.member||''); chooseRecurringKind(item?.kind||'expense');
  chooseRecurringCadence(item?.cadence === 'once' ? 'once' : 'monthly');
  const accounts = operationAccountList();
  if (form.elements.account_id) {
    form.elements.account_id.innerHTML = accounts.length
      ? accounts.map(account => `<option value="${account.id}">${escapeHtml(accountOptionLabel(account))}</option>`).join('')
      : '<option value="">Aucun compte courant désigné</option>';
    const wanted = item?.account_id !== null && item?.account_id !== undefined ? String(item.account_id) : defaultOperationAccountId();
    form.elements.account_id.value = accounts.some(account => String(account.id) === String(wanted))
      ? String(wanted)
      : (accounts[0] ? String(accounts[0].id) : '');
  }
  const recurringHelp = $('#recurringAccountHelp');
  if (recurringHelp) recurringHelp.textContent = accounts.length
    ? 'Compte utilisé pour les opérations générées.'
    : 'Aucun compte courant désigné : précisez-le dans Mon ménage.';
  if(item) {
    form.elements.label.value=item.label; form.elements.amount.value=item.amount; form.elements.day.value=item.day;
    form.elements.category.value=item.category; form.elements.origin.value=item.origin; form.elements.member.value=item.member;
    form.elements.auto.checked=Boolean(item.auto);
    if (form.elements.notes) form.elements.notes.value=item.notes||'';
    if (form.elements.once_date) form.elements.once_date.value = item.once_date || '';
  }
  $('#recurringModal h2').textContent=item?'Modifier la récurrence':'Nouvelle récurrence';
  $('#recurringForm [type="submit"]').textContent=item?'Enregistrer les modifications':'Enregistrer le modèle';
  $('#recurringModal').showModal();
}

async function saveRecurring(event) {
  event.preventDefault(); const form=event.currentTarget;
  const accountValue=form.elements.account_id ? form.elements.account_id.value : '';
  const cadence = form.elements.cadence ? form.elements.cadence.value : 'monthly';
  const data={kind:form.elements.kind.value,label:form.elements.label.value,amount:Number(form.elements.amount.value),day:Number(form.elements.day.value || 1),cadence,once_date:form.elements.once_date ? form.elements.once_date.value : '',category:form.elements.category.value,origin:form.elements.origin.value,member:form.elements.member.value,notes:form.elements.notes?form.elements.notes.value:'',auto:form.elements.auto.checked,account_id:accountValue?Number(accountValue):null};
  try { await api(state.editingRecurring?`/api/recurring/${state.editingRecurring}`:'/api/recurring',{method:state.editingRecurring?'PUT':'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(data)}); $('#recurringModal').close(); showToast(state.editingRecurring?'Modèle récurrent modifié. Les opérations existantes ne changent pas.':'Modèle récurrent enregistré.'); state.editingRecurring=null; loadRecurring(); }
  catch(error) { $('#recurringError').textContent=error.message; }
}

async function loadRecurring() {
  const items=await api('/api/recurring');
  state.recurring=items;
  $('#recurringCount').textContent=`${items.length} MODÈLE${items.length===1?'':'S'}`;
  $('#recurringEmpty').hidden=items.length>0;
  $('#recurringList').innerHTML=items.map(item=>{ const once=item.cadence==='once'; const when=once ? `Ponctuelle · ${item.once_date ? fmtDate(item.once_date) : 'date à préciser'}` : `Le ${item.day} de chaque mois`; return `<div class="recurring-item"><div class="recurring-item-name"><i class="transaction-type-icon ${item.kind}">${item.kind==='income'?'↗':'↘'}</i><span${item.notes ? ` title="${escapeHtml(item.notes)}"` : ''}>${escapeHtml(item.label)}</span>${once ? '<span class="recurring-auto-badge manual" title="Modèle ponctuel : une seule occurrence à la date indiquée">Unique</span>' : ''}${item.auto ? '<span class="recurring-auto-badge" title="Auto : création automatique au passage d’un nouveau mois">Auto</span>' : ''}${item.source_transaction_id ? '<span class="recurring-auto-badge" title="Créée depuis une opération enregistrée : l’opération d’origine en est la première occurrence">Depuis opération</span>' : ''}</div><span class="recurring-meta"><span class="category-tag">${escapeHtml(item.category)}</span>${item.account_name ? `<span class="tx-account-pill small" title="Compte des opérations générées">${escapeHtml(item.account_name)}</span>` : ''}</span><span class="recurring-meta">${when}</span><span class="recurring-amount">${money(item.amount)}</span><span class="recurring-actions"><button class="row-edit" data-recurring-edit="${item.id}" aria-label="Modifier ${escapeHtml(item.label)}" title="Modifier">✎</button><button class="row-delete" data-recurring-delete="${item.id}" aria-label="Supprimer ${escapeHtml(item.label)}" title="Supprimer">×</button></span></div>`; }).join('');
}

async function handleRecurringActions(event) {
  const editButton=event.target.closest('[data-recurring-edit]');
  if(editButton) { const item=state.recurring.find(entry=>entry.id===Number(editButton.dataset.recurringEdit)); if(item)openRecurring(item); return; }
  const button=event.target.closest('[data-recurring-delete]'); if(!button)return;
  if(!confirm('Supprimer ce modèle récurrent ? Les opérations déjà créées restent dans le journal.'))return;
  try { await api(`/api/recurring/${button.dataset.recurringDelete}`,{method:'DELETE'}); showToast('Modèle supprimé.'); loadRecurring(); } catch(error) { showToast(error.message,true); }
}

function updateRecurringPeriodUI() {
  const period = $('#recurringPeriod').value;
  $('#recurringMonthPicker').hidden = period !== 'month';
  $('#recurringQuarterPicker').hidden = period !== 'quarter';
  const label = $('#generateRecurringLabel');
  if (label) label.textContent = period === 'year' ? 'Générer pour l’année' : period === 'quarter' ? 'Générer pour le trimestre' : 'Générer pour le mois';
}

async function prepareNextMonth(event) {
  const buttons = $$('[data-prepare-next-month]');
  buttons.forEach(button => { button.disabled = true; });
  try {
    const result = await api('/api/recurring/prepare-next-month', { method: 'POST', headers: {'Content-Type': 'application/json'}, body: '{}' });
    const monthName = state.months[(result.month || 1) - 1] || '';
    if (result.created || result.skipped) {
      state.preparedPeriod = { year: Number(result.year), month: Number(result.month) };
      state.year = Number(result.year);
      ensureYearOption(result.year);
      renderYearSelectors();
      state.summaryMonth = Number(result.month);
      populateMonthSelectors();
      $('#summaryMonth').value = String(result.month);
      $('#monthFilter').value = String(result.month);
      if (result.created) {
        showToast(`${monthName} ${result.year} préparé : ${result.created} occurrence${result.created === 1 ? '' : 's'} à valider.`);
      } else {
        showToast(`${monthName} ${result.year} déjà préparé : ${result.skipped} occurrence${result.skipped === 1 ? '' : 's'} en attente de validation.`);
      }
      setView('transactions');
      await refreshDashboard();
      await loadTransactions();
    } else {
      showToast('Aucune récurrence « Auto » à préparer pour le mois suivant.', true);
    }
  } catch (error) {
    showToast(error.message, true);
  } finally {
    buttons.forEach(button => { button.disabled = false; });
  }
}

async function generateRecurring(force = false) {
  const period = $('#recurringPeriod').value;
  const payload = { year: state.year, period };
  if (period === 'month') payload.month = selectedMonth();
  if (period === 'quarter') payload.quarter = Number($('#recurringQuarter').value);
  if (force) payload.force = true;
  try {
    const result = await api('/api/recurring/generate', {method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload)});
    const parts = [];
    if (result.created) parts.push(`${result.created} créée${result.created===1?'':'s'}`);
    if (result.updated) parts.push(`${result.updated} mise${result.updated===1?'':'s'} à jour`);
    if (result.skipped) parts.push(`${result.skipped} déjà à jour`);
    if (result.clamped_future) parts.push('mois à venir ignorés');
    showToast(parts.length ? `Récurrences : ${parts.join(', ')}.` : 'Aucune récurrence à générer.');
    await refreshDashboard();
  } catch (error) {
    const conflicts = error.data?.conflicts || [];
    if (error.status === 409 && error.data?.requires_confirmation && conflicts.length) {
      const preview = conflicts.slice(0, 6).map(conflict => {
        const monthName = state.months[conflict.month - 1] || `mois ${conflict.month}`;
        const detail = conflict.reason === 'amount_diff'
          ? `montant existant ${money(conflict.existing_amount)} ≠ modèle ${money(conflict.template_amount)}`
          : 'déjà générée';
        return `• ${conflict.label} — ${monthName} : ${detail}`;
      }).join('\n');
      const more = conflicts.length > 6 ? `\n… et ${conflicts.length - 6} autre(s).` : '';
      showToast(error.message, true);
      const confirmed = confirm(`${error.message}\n\n${preview}${more}\n\nVoulez-vous forcer la génération et mettre à jour ces occurrences avec le modèle actuel ?`);
      if (confirmed) return generateRecurring(true);
      return;
    }
    showToast(error.message, true);
  }
}

async function runAutoRecurring(force = false) {
  // Mode démo : aucune génération d’opérations n’est possible (ni souhaitée) à l’ouverture.
  if (state.readOnly) return { created: 0, skipped: true };
  const { year, month } = currentPeriod();
  const key = `${year}-${month}`;
  if (!force && state.autoRunKey === key) return { created: 0, skipped: true };
  state.autoRunKey = key;
  try {
    const result = await api('/api/recurring/auto-run', {
      method: 'POST', headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({year, month}),
    });
    if (result.created > 0) {
      const labels = (result.details || []).filter(detail => detail.reason === 'created').map(detail => detail.label);
      const preview = labels.slice(0, 4).join(', ') + (labels.length > 4 ? '…' : '');
      const pendingCount = Number(result.pending_created || 0);
      const pendingNote = pendingCount > 0 ? ` — ${pendingCount} à valider dans les opérations` : '';
      showToast(`Récurrences Auto : ${result.created} opération${result.created === 1 ? '' : 's'} créée${result.created === 1 ? '' : 's'} (${preview})${pendingNote}.`);
    }
    return result;
  } catch (error) {
    showToast(error.message, true);
    return { created: 0, error: error.message };
  }
}

async function handleMonthRollover() {
  if (!state.monthKey) return;
  const today = currentPeriod();
  const key = `${today.year}-${today.month}`;
  if (state.monthKey === key) return;
  const previousYear = Number(String(state.monthKey).slice(0, 4));
  state.monthKey = key;
  await runAutoRecurring(true);
  if (state.year > today.year) state.year = today.year;
  // Passage d'année (31 déc. → 1er janv.) : si l'on consultait l'année
  // courante, on bascule sur la nouvelle année.
  if (previousYear !== today.year && state.year === previousYear) {
    state.year = today.year;
    state.summaryMonth = today.month;
  }
  ensureYearOption(today.year);
  renderYearSelectors();
  if (state.year === today.year) {
    state.summaryMonth = today.month;
  }
  populateMonthSelectors();
  await refreshDashboard();
  if ($('#view-transactions').classList.contains('active')) loadTransactions();
  if ($('#view-recurring').classList.contains('active')) loadRecurring();
  if ($('#view-household').classList.contains('active')) loadMembers();
  await checkMonthOpening(true);
}

async function checkMonthOpening(force = false) {
  const today = currentPeriod();
  const key = `${today.year}-${today.month}`;
  if (!force && state.openingPromptedFor === key) return;
  try {
    const summary = await api(`/api/month-summary?year=${today.year}&month=${today.month}`);
    if (summary.opening_recorded) return;
    state.openingPromptedFor = key;
    openOpeningModal({
      year: today.year, month: today.month, opening: 0, mode: 'prompt',
      previous: summary.previous, previousClosing: summary.previous_closing,
      operationsAccounts: summary.operations_accounts,
    });
  } catch (error) {
    /* Le mois en cours reste toujours accessible. */
  }
}

function openOpeningModal(options = {}) {
  const { year, month, opening = 0, mode = 'prompt', previous = null, previousClosing = null, operationsAccounts = [] } = options;
  const monthName = state.months[month - 1] || '';
  const previousMonth = previous?.month || (month === 1 ? 12 : month - 1);
  const previousYear = previous?.year || (month === 1 ? year - 1 : year);
  const previousName = state.months[previousMonth - 1] || '';
  const isPrompt = mode === 'prompt';
  state.openingContext = { year, month };
  const form = $('#openingForm');
  form.reset();
  $('#openingError').textContent = '';
  form.elements.opening.value = String(opening ?? 0);
  const opsPhrase = operationsAccountsPhrase(operationsAccounts) || 'le compte du ménage';
  $('#openingModalTitle').textContent = isPrompt ? 'Nouveau mois : montant sur compte' : `Montant sur compte de ${monthName} ${year}`;
  $('#openingLabel').textContent = isPrompt
    ? `Montant sur ${opsPhrase} en ${previousName} ${previousYear}`
    : `Montant sur compte au 1er ${monthName} ${year}`;
  $('#openingContext').innerHTML = isPrompt
    ? `Nous sommes passés en <strong>${escapeHtml(monthName)} ${year}</strong>. Indiquez le montant disponible sur <strong>${escapeHtml(opsPhrase)}</strong> (compte utilisé pour les recettes et les dépenses du ménage) en <strong>${escapeHtml(previousName)} ${previousYear}</strong> : c’est le point de départ de ce mois. À défaut, il est de <strong>0 €</strong>. Vous pourrez le modifier en cours de mois depuis le bilan du mois.`
    : `Ajustez le montant sur compte au 1er ${escapeHtml(monthName)} ${year} (solde de ${escapeHtml(opsPhrase)} à l’entrée dans le mois).`;
  const hint = $('#openingHint');
  const suggestion = $('#openingUseClosing');
  const hasClosing = previousClosing !== null && previousClosing !== undefined && previousClosing !== '' && Number.isFinite(Number(previousClosing));
  if (hasClosing) {
    hint.textContent = `Pour information : le solde du compte calculé en fin de ${previousName} ${previousYear} est ${money(previousClosing)} (montant sur compte + recettes − dépenses).`;
    suggestion.hidden = false;
    suggestion.textContent = `Utiliser le solde calculé (${money(previousClosing)})`;
    suggestion.dataset.value = String(previousClosing);
  } else {
    hint.textContent = 'À défaut, le montant sur compte est de 0 €.';
    suggestion.hidden = true;
  }
  $('#openingZero').hidden = !isPrompt;
  $('#openingSubmit').textContent = isPrompt ? 'Enregistrer le montant sur compte' : 'Enregistrer';
  $('#openingModal').showModal();
  setTimeout(() => { form.elements.opening.focus(); form.elements.opening.select(); }, 60);
}

async function saveMonthOpening(value) {
  const context = state.openingContext;
  if (!context) return;
  $('#openingError').textContent = '';
  const opening = Number(value || 0);
  try {
    await api('/api/month-opening', {
      method: 'PUT', headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({year: context.year, month: context.month, opening}),
    });
    $('#openingModal').close();
    state.openingPromptedFor = `${context.year}-${context.month}`;
    showToast('Montant sur compte enregistré.');
    if (state.year === context.year) await loadMonthSummary();
  } catch (error) {
    $('#openingError').textContent = error.message;
  }
}

function startOpeningInlineEdit() {
  const data = state.monthSummary;
  if (!data) return;
  const input = $('#monthOpeningInput');
  input.value = String(Math.round(Number(data.opening_balance || 0) * 100) / 100);
  $('#monthOpeningMetric').classList.add('editing');
  $('#monthOpeningEdit').hidden = false;
  input.focus();
  input.select();
}

function cancelOpeningInlineEdit() {
  $('#monthOpeningEdit').hidden = true;
  $('#monthOpeningMetric').classList.remove('editing');
}

async function saveOpeningInlineEdit() {
  const data = state.monthSummary;
  if (!data) return;
  const opening = Number($('#monthOpeningInput').value || 0);
  try {
    await api('/api/month-opening', {
      method: 'PUT', headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({year: data.year, month: data.month, opening}),
    });
    state.openingPromptedFor = `${data.year}-${data.month}`;
    cancelOpeningInlineEdit();
    showToast('Montant sur compte enregistré.');
    await loadMonthSummary();
  } catch (error) {
    showToast(error.message, true);
  }
}

async function loadMembers() {
  const [members, accounts] = await Promise.all([api('/api/members'), api('/api/savings')]);
  state.members = members;
  state.savingsAccounts = accounts;
  ensureSavingsOwner();
  await loadPets();
  await loadHouseholdEvents();
  renderMembers();
  renderSavings();
  loadAccountControls().then(() => renderSavings());
  $('#transactionForm [name="member"]').innerHTML = memberOptions();
  $('#recurringForm [name="member"]').innerHTML = memberOptions();
}

// Vue « Comptes » : les comptes du foyer et des membres y sont gérés de façon dédiée.
async function loadAccountsView() {
  if (!state.members.length) {
    await loadMembers();
    return;
  }
  await refreshSavingsAccounts();
  renderSavings();
  loadAccountControls().then(() => renderSavings());
  loadBankImportJournal();
}

// Les soldes des comptes changent après un transfert (débit/crédit) : on recharge
// uniquement les comptes, sans toucher aux listes du formulaire d’opération.
async function refreshSavingsAccounts() {
  try {
    state.savingsAccounts = await api('/api/savings');
    ensureSavingsOwner();
    renderMembers();
    renderSavings();
  } catch (error) {
    /* Les soldes seront rechargés à l’affichage de Mon ménage. */
  }
}

/* ---- Situation sociale des membres ---- */
const SOCIAL_STATUS_OPTIONS = ['Travailleur salarié', 'Indépendant', 'Fonctionnaire', 'Retraité / pensionné', 'Chômeur', 'Étudiant', 'Maladie / invalidité', 'Autre'];
const SOCIAL_SECTOR_OPTIONS = [
  'Santé', 'Enseignement', 'Administration publique', 'Finance / assurances', 'Informatique / télécoms',
  'Industrie', 'Construction', 'Commerce / Horeca', 'Services aux entreprises', 'Transport / logistique',
  'Énergie / environnement', 'Autre',
];
const SOCIAL_STUDY_OPTIONS = ['Secondaire inférieur', 'Secondaire supérieur', 'Bachelier', 'Master', 'Doctorat', 'Formation professionnelle', 'Autre'];
const SOCIAL_WORK_REGIME_OPTIONS = ['Temps plein', 'Temps partiel', 'Autre'];
const SOCIAL_EVENT_KINDS_BY_TRACK = {
  professionnel: ['Embauche', 'Poste', 'Promotion', 'Changement de fonction', 'Revalorisation', 'Chômage', 'Retraite', 'Autre'],
  scolarite: ['Année scolaire', 'Diplôme', 'Échange', 'Formation', 'Certificat', 'Autre'],
  projet: ['Projet', 'Mission', 'Réalisation', 'Publication', 'Autre'],
};
const SOCIAL_CEFR_OPTIONS = ['Langue maternelle', 'C2', 'C1', 'B2', 'B1', 'A2', 'A1'];
// Libellés du formulaire d’étape selon la piste (scolarité, professionnel, projet).
const SOCIAL_TRACK_FIELDS = {
  scolarite: {
    date: 'Début', end: 'Fin (ou fin prévue)', title: 'Intitulé du diplôme / de la formation',
    org: 'Établissement', job: '', note: 'Mention / description',
    groups: ['level'], titlePlaceholder: 'Ex. Master en sciences économiques',
    orgPlaceholder: 'Ex. UCLouvain', notePlaceholder: 'Ex. Grande distinction, Erasmus, mémoire…',
  },
  professionnel: {
    date: 'Début', end: 'Fin (vide = en cours)', title: 'Intitulé (facultatif)',
    org: 'Société / employeur', job: 'Poste / fonction', note: 'Missions / réalisations',
    groups: ['job', 'salary'], titlePlaceholder: 'Ex. Promotion analyste crédit',
    orgPlaceholder: 'Ex. Banque Fortis', notePlaceholder: 'Ex. gestion du portefeuille PME…',
  },
  projet: {
    date: 'Début', end: 'Fin (ou prévue)', title: 'Nom du projet',
    org: 'Client / organisation', job: 'Contexte (facultatif)', note: 'Description',
    groups: ['job'], titlePlaceholder: 'Ex. Migration du scoring crédit',
    orgPlaceholder: 'Ex. Banque Fortis', notePlaceholder: 'Ex. refonte du modèle, équipe de 6 personnes…',
  },
};
const SOCIAL_TRACK_LABELS = { scolarite: 'Scolarité', professionnel: 'Professionnel', projet: 'Projet' };
const SOCIAL_STATUS_META = {
  'Travailleur salarié': { icon: '💼', tone: 'work' },
  'Indépendant': { icon: '🏢', tone: 'indep' },
  'Fonctionnaire': { icon: '🏛️', tone: 'public' },
  'Retraité / pensionné': { icon: '🧓', tone: 'retired' },
  'Chômeur': { icon: '🔎', tone: 'jobless' },
  'Étudiant': { icon: '🎓', tone: 'study' },
  'Maladie / invalidité': { icon: '🩺', tone: 'health' },
  'Autre': { icon: '💬', tone: 'other' },
  '': { icon: '•', tone: 'other' },
};
// Champs affichés selon le statut social (les autres sont masqués).
const SOCIAL_FIELD_GROUPS = {
  '': ['employer', 'sector', 'job_title', 'regime', 'salary', 'payroll'],
  'Travailleur salarié': ['employer', 'sector', 'job_title', 'regime', 'salary', 'payroll'],
  'Fonctionnaire': ['employer', 'sector', 'job_title', 'regime', 'salary', 'payroll'],
  'Indépendant': ['employer', 'sector', 'job_title', 'salary', 'payroll'],
  'Retraité / pensionné': ['employer', 'salary'],
  'Chômeur': ['employer', 'salary'],
  'Étudiant': ['study', 'goal'],
  'Maladie / invalidité': ['employer', 'salary'],
  'Autre': ['employer', 'sector', 'job_title', 'regime', 'salary', 'payroll'],
};
const SOCIAL_STATUS_LABELS = {
  '': { employer: 'Employeur / organisme', job_title: 'Fonction / activité', gross: 'Revenu brut mensuel', net: 'Revenu net mensuel' },
  'Travailleur salarié': { employer: 'Employeur', job_title: 'Fonction actuelle', gross: 'Salaire brut mensuel', net: 'Salaire net mensuel' },
  'Fonctionnaire': { employer: 'Administration / service', job_title: 'Fonction actuelle', gross: 'Salaire brut mensuel', net: 'Salaire net mensuel' },
  'Indépendant': { employer: 'Raison sociale', job_title: 'Activité / fonction', gross: 'Revenu brut mensuel', net: 'Revenu net mensuel' },
  'Retraité / pensionné': { employer: 'Organisme de pension', gross: 'Pension brute mensuelle', net: 'Pension nette mensuelle' },
  'Chômeur': { employer: 'Organisme de paiement (ONEM, mutualité…)', gross: 'Allocation brute mensuelle', net: 'Allocation nette mensuelle' },
  'Étudiant': {},
  'Maladie / invalidité': { employer: 'Organisme / mutuelle', gross: 'Indemnité brute mensuelle', net: 'Indemnité nette mensuelle' },
  'Autre': { employer: 'Organisation / organisme', job_title: 'Activité / fonction', gross: 'Revenu brut mensuel', net: 'Revenu net mensuel' },
};

function fillSelectOptions(selector, options, placeholder) {
  // Tolérant : accepte soit un sélecteur CSS, soit l’élément <select> lui-même.
  const select = typeof selector === 'string' ? $(selector) : selector;
  if (!select) return;
  select.innerHTML = (placeholder ? `<option value="">${escapeHtml(placeholder)}</option>` : '')
    + options.map(option => `<option value="${escapeHtml(option)}">${escapeHtml(option)}</option>`).join('');
}

function populateMemberSocialSelects() {
  fillSelectOptions('#memberSocialStatus', SOCIAL_STATUS_OPTIONS, 'Non précisé');
  fillSelectOptions('#memberSectorSelect', SOCIAL_SECTOR_OPTIONS, 'Non précisé');
  fillSelectOptions('#memberWorkRegimeSelect', SOCIAL_WORK_REGIME_OPTIONS, 'Non précisé');
  fillSelectOptions('#memberStudyLevelSelect', SOCIAL_STUDY_OPTIONS, 'Non précisé');
  fillSelectOptions('#memberEventLevelSelect', SOCIAL_STUDY_OPTIONS, 'Non précisé');
  fillSelectOptions('#memberLanguageLevelSelect', SOCIAL_CEFR_OPTIONS, 'Non précisé');
}

function switchMemberTab(name) {
  const target = ['identity', 'social', 'pension', 'parcours', 'cv'].includes(name) ? name : 'identity';
  $$('#memberForm [data-member-tab]').forEach(button => {
    const active = button.dataset.memberTab === target;
    button.classList.toggle('active', active);
    button.setAttribute('aria-selected', active ? 'true' : 'false');
  });
  const panels = { identity: '#memberTabIdentity', social: '#memberTabSocial', pension: '#memberTabPension', parcours: '#memberTabParcours', cv: '#memberTabCv' };
  for (const [key, selector] of Object.entries(panels)) {
    const panel = $(selector);
    if (panel) panel.hidden = key !== target;
  }
}

function applyMemberSocialMode(status) {
  const key = Object.prototype.hasOwnProperty.call(SOCIAL_FIELD_GROUPS, status) ? status : '';
  const groups = new Set(SOCIAL_FIELD_GROUPS[key]);
  $$('#memberTabSocial [data-social]').forEach(element => {
    element.hidden = !groups.has(element.dataset.social);
  });
  const labels = SOCIAL_STATUS_LABELS[key] || SOCIAL_STATUS_LABELS[''];
  const set = (id, text) => { const element = document.getElementById(id); if (element) element.textContent = text; };
  set('memberEmployerLabel', labels.employer || 'Employeur');
  set('memberJobTitleLabel', labels.job_title || 'Fonction actuelle');
  set('memberGrossLabel', labels.gross || 'Revenu brut mensuel');
  set('memberNetLabel', labels.net || 'Revenu net mensuel');
}

function memberSocialLine(member) {
  const social = member.social || {};
  const status = social.status || '';
  const meta = SOCIAL_STATUS_META[status] || SOCIAL_STATUS_META[''];
  const monthly = social.monthly || {};
  const annual = social.annual || {};
  const comparison = social.comparison || {};
  const career = social.career || {};
  const bits = [];
  if (status) bits.push(`<span class="social-badge ${meta.tone}">${meta.icon} ${escapeHtml(status)}</span>`);
  const context = [social.employer, social.job_title, social.work_regime, social.sector].filter(Boolean);
  if (context.length) bits.push(`<span class="member-social-context">${context.map(escapeHtml).join(' · ')}</span>`);
  if (social.study_level || social.study_field || social.school) {
    const study = [social.study_level, social.study_field, social.school].filter(Boolean);
    bits.push(`<span class="member-social-context">${study.map(escapeHtml).join(' · ')}${social.study_end ? ` · fin ${fmtDate(social.study_end)}` : ''}</span>`);
  }
  if (social.seniority?.label) bits.push(`<span class="member-social-since">depuis ${fmtDate(social.since)} · ${escapeHtml(social.seniority.label)}</span>`);
  const payBits = [];
  const grossBase = Number(monthly.gross_base || 0);
  const netBase = Number(monthly.net_base || 0);
  if (grossBase > 0 || netBase > 0) {
    payBits.push(`<span class="member-social-pay"><strong>${money(monthly.gross)}</strong> brut · <strong>${money(monthly.net)}</strong> net / mois</span>`);
  }
  if (Number(annual.gross || 0) > 0) {
    payBits.push(`<span class="member-social-pay">Annuel : <strong>${money(annual.gross)}</strong> brut · <strong>${money(annual.net)}</strong> net</span>`);
  }
  const extras = [];
  if (Number(member.prime_13th || 0) > 0) extras.push(`13e mois ${numberFmt(member.prime_13th, 0)} %`);
  if (Number(member.prime_holiday || 0) > 0) extras.push(`pécule de vacances ${numberFmt(member.prime_holiday, 0)} %`);
  if (Number(member.prime_annual || 0) > 0) extras.push(`autres primes ${money(member.prime_annual)} / an`);
  if (Number(monthly.meal_vouchers || 0) > 0) extras.push(`chèques repas ${money(member.meal_voucher_value)} × ${numberFmt(member.meal_voucher_days, 0)} j = ${money(monthly.meal_vouchers)} / mois`);
  if (extras.length) payBits.push(`<span class="member-social-extras">${escapeHtml(extras.join(' · '))}</span>`);
  const belgium = comparison.belgium || null;
  if (belgium && belgium.median > 0 && Number(monthly.gross || 0) > 0) {
    const europe = comparison.europe || {};
    const tone = belgium.ratio < 0.85 ? 'below' : (belgium.ratio <= 1.15 ? 'near' : 'above');
    payBits.push(`<span class="social-compare ${tone}" title="Médiane belge ${money(belgium.median)} brut / mois${europe.median ? ` · médiane UE ${money(europe.median)}` : ''} (${comparison.year || ''})">${numberFmt(belgium.percent, 0)} % médiane BE${europe.percent ? ` · ${numberFmt(europe.percent, 0)} % UE` : ''}</span>`);
  }
  if (Number(career.start_gross || 0) > 0 && grossBase > 0) {
    payBits.push(`<span class="member-social-career">Carrière : ${money(career.start_gross)} → ${money(grossBase)}${career.delta_percent ? ` (${career.delta_percent >= 0 ? '+' : ''}${numberFmt(career.delta_percent, 1)} %)` : ''}</span>`);
  }
  if (social.goal) bits.push(`<span class="member-social-goal">🎯 ${escapeHtml(social.goal)}</span>`);
  if (!bits.length && !payBits.length) return '';
  return `<div class="member-social">${bits.join('')}${payBits.length ? `<div class="member-social-payline">${payBits.join('')}</div>` : ''}</div>`;
}

function renderHouseholdSocial(active) {
  const container = $('#householdSocialSummary');
  if (!container) return;
  const totals = active.reduce((sum, member) => {
    const monthly = member.social?.monthly || {};
    const annual = member.social?.annual || {};
    return {
      gross: sum.gross + Number(monthly.gross || 0),
      net: sum.net + Number(monthly.net || 0),
      annualGross: sum.annualGross + Number(annual.gross || 0),
      annualNet: sum.annualNet + Number(annual.net || 0),
      meal: sum.meal + Number(monthly.meal_vouchers || 0),
      earning: sum.earning + (Number(monthly.gross_base || 0) > 0 ? 1 : 0),
    };
  }, { gross: 0, net: 0, annualGross: 0, annualNet: 0, meal: 0, earning: 0 });
  if (!totals.earning) { container.hidden = true; container.innerHTML = ''; return; }
  container.hidden = false;
  container.innerHTML =
    `<span class="household-social-title">Revenus déclarés du foyer</span>`
    + `<span class="household-social-figure"><strong>${money(totals.net)}</strong> net / mois${totals.gross > totals.net ? ` · ${money(totals.gross)} brut` : ''}</span>`
    + `<span class="household-social-figure"><strong>${money(totals.annualNet)}</strong> net / an · ${money(totals.annualGross)} brut (primes comprises)</span>`
    + (totals.meal > 0 ? `<span class="household-social-figure">Chèques repas : ${money(totals.meal)} / mois</span>` : '')
    + `<span class="household-social-note">${totals.earning} membre${totals.earning === 1 ? '' : 's'} avec revenus déclarés · vue mensuelle = mensuel + primes lissées sur 12 mois</span>`
    + `<button type="button" class="text-action" data-social-refresh title="Récupère les salaires médians à jour auprès d’Eurostat">↻ Actualiser les médianes</button>`;
}

async function refreshSocialReference() {
  try {
    const reference = await api('/api/social/reference/refresh', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: '{}',
    });
    showToast(`Salaires médians actualisés (${reference.year}) : ${money(reference.monthly_belgium)} en Belgique · ${money(reference.monthly_europe)} dans l’Union européenne.`);
    await loadMembers();
  } catch (error) {
    showToast(error.message, true);
  }
}

function renderMembers() {
  const active = state.members.filter(member => member.active);
  $('#memberCount').textContent = `${active.length} MEMBRE${active.length === 1 ? '' : 'S'}`;
  $('#membersEmpty').hidden = active.length > 0;
  renderHouseholdSocial(active);
  renderFamilyTree(active);
  $('#memberList').innerHTML = active.map((member, index) => {
    const accounts = state.savingsAccounts.filter(account => account.member_id === member.id);
    const currentTotal = accounts
      .filter(account => (account.account_type || 'Épargne') === CURRENT_ACCOUNT_TYPE)
      .reduce((sum, account) => sum + Number(account.balance || 0), 0);
    const savingsTotal = accounts
      .filter(account => (account.account_type || 'Épargne') !== CURRENT_ACCOUNT_TYPE)
      .reduce((sum, account) => sum + Number(account.balance || 0), 0);
    const meta = [];
    if (member.marital_status) meta.push(member.marital_status);
    if (member.birth_date) meta.push(`Naissance : ${fmtDate(member.birth_date)}`);
    if (!accounts.length) {
      meta.push('Aucun compte');
    } else {
      meta.push(`Comptes courants : ${money(currentTotal)}`);
      meta.push(`Épargne & placements : ${money(savingsTotal)}`);
    }
    const name = escapeHtml(member.name);
    const social = memberSocialLine(member);
    return `<article class="member-card ${member.dependent ? 'is-dependent' : ''}" data-row-id="${member.id}">
      <span class="drag-handle" draggable="true" data-drag-member="${member.id}" title="Glisser pour déplacer" aria-hidden="true">⠿</span>
      ${memberAvatarHtml(member)}
      <div class="member-main">
        <div class="member-title"><strong>${name}</strong>${member.relationship ? `<span class="relationship-tag">${escapeHtml(member.relationship)}</span>` : ''}${member.dependent ? '<span class="dependent-badge">À charge</span>' : ''}</div>
        <div class="member-meta">${meta.map(item => `<span>${escapeHtml(item)}</span>`).join('<i>·</i>')}</div>
        ${social}
      </div>
      <div class="member-actions">
        <button type="button" class="row-move" data-member-up="${member.id}" aria-label="Monter ${name}" title="Monter" ${index === 0 ? 'disabled' : ''}>▲</button>
        <button type="button" class="row-move" data-member-down="${member.id}" aria-label="Descendre ${name}" title="Descendre" ${index === active.length - 1 ? 'disabled' : ''}>▼</button>
        <button type="button" class="member-accounts-button" data-member-accounts="${member.id}" title="Gérer les comptes de ${name}">Comptes</button>
        <button type="button" class="member-accounts-button" data-member-social="${member.id}" title="Voir la carrière et la situation professionnelle de ${name}">Carrière</button>
        <button type="button" class="member-accounts-button" data-member-cv="${member.id}" title="Générer le CV de ${name}">CV</button>
        <button type="button" class="member-accounts-button" data-member-health="${member.id}" title="Suivi médical de ${name}">Santé</button>
        <button type="button" class="row-edit" data-member-edit="${member.id}" aria-label="Modifier ${name}" title="Modifier">✎</button>
        <button type="button" class="row-delete" data-member-delete="${member.id}" aria-label="Faire quitter le foyer à ${name}" title="Faire quitter le foyer (départ, études, séparation, décès…)">×</button>
      </div>
    </article>`;
  }).join('');
}

function monthYearLabel(iso) {
  const value = String(iso || '');
  return /^\d{4}-\d{2}/.test(value) ? `${value.slice(5, 7)}/${value.slice(0, 4)}` : '';
}

function periodLabel(start, end, current = false) {
  const from = monthYearLabel(start);
  const to = monthYearLabel(end);
  if (to) return from ? `${from} – ${to}` : to;
  if (current) return from ? `${from} – aujourd’hui` : 'aujourd’hui';
  return from;
}

function eventRowHtml(item, options = {}) {
  const track = item.track || 'professionnel';
  const current = track === 'professionnel' && !item.end_date;
  const period = options.period || periodLabel(item.date, item.end_date, current);
  const title = item.title || item.job_title || item.kind || 'Étape';
  const context = [];
  if (item.employer) context.push(item.employer);
  if (item.level) context.push(item.level);
  if (item.job_title && item.job_title !== title) context.push(item.job_title);
  if (item.note) context.push(item.note);
  const salaryBits = [];
  if (Number(item.salary_gross || 0) > 0) salaryBits.push(`${money(item.salary_gross)} brut`);
  if (Number(item.salary_net || 0) > 0) salaryBits.push(`${money(item.salary_net)} net`);
  const label = SOCIAL_TRACK_LABELS[track] || 'Étape';
  return `<div class="social-event">
    <span class="social-event-date">${escapeHtml(period)}</span>
    <span class="social-event-body">
      <strong>${escapeHtml(title)}</strong>${item.kind ? `<em class="social-event-kind">${escapeHtml(item.kind)}</em>` : ''}
      ${context.length ? `<small>${context.map(escapeHtml).join(' · ')}</small>` : ''}
    </span>
    <span class="social-event-salary">${salaryBits.join(' · ')}</span>
    <span class="social-event-actions">
      <button type="button" class="row-edit" data-career-edit="${item.id}" aria-label="Modifier cet élément (${escapeHtml(label)})" title="Modifier">✎</button>
      <button type="button" class="row-delete" data-career-delete="${item.id}" aria-label="Supprimer cet élément (${escapeHtml(label)})" title="Supprimer">×</button>
    </span>
  </div>`;
}

function languageRowHtml(item) {
  const level = item.cefr_level ? `<em class="social-event-kind cefr">${escapeHtml(item.cefr_level)}</em>` : '';
  const detail = [];
  if (item.certification) detail.push(`Certification : ${item.certification}`);
  if (item.note) detail.push(item.note);
  return `<div class="social-event social-language">
    <span class="social-event-date"><strong>${escapeHtml(item.language || 'Langue')}</strong></span>
    <span class="social-event-body">${level}${detail.length ? `<small>${detail.map(escapeHtml).join(' · ')}</small>` : ''}</span>
    <span class="social-event-salary"></span>
    <span class="social-event-actions">
      <button type="button" class="row-edit" data-language-edit="${item.id}" aria-label="Modifier la langue" title="Modifier">✎</button>
      <button type="button" class="row-delete" data-language-delete="${item.id}" aria-label="Supprimer la langue" title="Supprimer">×</button>
    </span>
  </div>`;
}

function renderMemberParcours(member) {
  const form = $('#memberCareerForm');
  if (form) form.hidden = true;
  const ready = Boolean(member && member.id);
  const hint = $('#memberCareerHint');
  if (hint) hint.hidden = ready;
  ['#memberLanguageAdd', '#memberSchoolAdd', '#memberCareerAdd', '#memberProjectAdd'].forEach(selector => {
    const button = $(selector);
    if (button) button.hidden = !ready;
  });
  const events = ready && Array.isArray(member.social_events) ? member.social_events : [];
  const languages = ready && Array.isArray(member.languages) ? member.languages : [];
  const empty = text => `<p class="rental-empty-note">${text}</p>`;

  const languageList = $('#memberLanguageList');
  if (languageList) {
    languageList.innerHTML = languages.length
      ? languages.map(languageRowHtml).join('')
      : empty('Aucune langue enregistrée : ajoutez le français, le néerlandais, l’anglais… avec le niveau CECRL.');
  }

  const schoolList = $('#memberSchoolList');
  if (schoolList) {
    const school = events.filter(item => (item.track || 'professionnel') === 'scolarite');
    schoolList.innerHTML = school.length
      ? school.map(item => eventRowHtml(item)).join('')
      : empty('Aucune formation enregistrée : ajoutez les études secondaires, le bachelier, le master, les échanges…');
  }

  const careerList = $('#memberCareerEvents');
  if (careerList) {
    const career = events.filter(item => (item.track || 'professionnel') === 'professionnel');
    const careerInfo = member?.social?.career || {};
    const hasOpenPosition = career.some(item => !item.end_date);
    const currentBits = [];
    if (Number(member?.salary_gross || 0) > 0) currentBits.push(`${money(member.salary_gross)} brut`);
    if (Number(member?.salary_net || 0) > 0) currentBits.push(`${money(member.salary_net)} net`);
    const currentRow = ready && !hasOpenPosition && (member.employer || member.job_title || currentBits.length)
      ? `<div class="social-event social-event-current">
          <span class="social-event-date">${member.social_since ? periodLabel(member.social_since, '', true) : 'Aujourd’hui'}</span>
          <span class="social-event-body"><strong>${escapeHtml(member.job_title || member.employer || 'Situation actuelle')}</strong><em class="social-event-kind">${escapeHtml(member.social?.status || 'Statut non précisé')}</em><small>${[member.employer && member.job_title ? member.employer : '', member.work_regime].filter(Boolean).map(escapeHtml).join(' · ')}</small></span>
          <span class="social-event-salary">${currentBits.join(' · ')}</span>
          <span class="social-event-actions"></span>
        </div>`
      : '';
    const evolution = Number(careerInfo.start_gross || 0) > 0 && Number(member?.salary_gross || 0) > 0
      ? `<p class="social-career-evolution">Évolution : ${money(careerInfo.start_gross)} → ${money(member.salary_gross)} brut / mois (${careerInfo.delta >= 0 ? '+' : ''}${money(careerInfo.delta)}${careerInfo.delta_percent ? ` · ${careerInfo.delta_percent >= 0 ? '+' : ''}${numberFmt(careerInfo.delta_percent, 1)} %` : ''}) depuis ${fmtDate(careerInfo.start_date)}</p>`
      : '';
    careerList.innerHTML = career.length || currentRow
      ? career.map(item => eventRowHtml(item)).join('') + currentRow + evolution
      : empty('Aucun poste enregistré : ajoutez l’embauche, une promotion, un changement de société…');
  }

  const projectList = $('#memberProjectList');
  if (projectList) {
    const projects = events.filter(item => item.track === 'projet');
    projectList.innerHTML = projects.length
      ? projects.map(item => eventRowHtml(item)).join('')
      : empty('Aucun projet enregistré : ajoutez les grands projets, missions ou réalisations marquantes.');
  }
}

function elementByName(root, name) {
  return root ? root.querySelector(`[name="${name}"]`) : null;
}

function clearFields(root) {
  if (!root) return;
  root.querySelectorAll('input, select, textarea').forEach(field => { field.value = ''; });
}

function applyMemberEventTrack(track) {
  const key = Object.prototype.hasOwnProperty.call(SOCIAL_TRACK_FIELDS, track) ? track : 'professionnel';
  state.memberEventTrack = key;
  const config = SOCIAL_TRACK_FIELDS[key];
  const form = $('#memberCareerForm');
  if (!form) return;
  $$('#memberEventTrack [data-event-track]').forEach(button => button.classList.toggle('selected', button.dataset.eventTrack === key));
  fillSelectOptions('#memberEventKindSelect', SOCIAL_EVENT_KINDS_BY_TRACK[key], 'Type d’étape');
  const groups = new Set(config.groups);
  $$('#memberCareerForm [data-event-group]').forEach(element => { element.hidden = !groups.has(element.dataset.eventGroup); });
  const set = (id, text) => { const element = document.getElementById(id); if (element) element.textContent = text; };
  set('memberEventDateLabel', config.date);
  set('memberEventEndLabel', config.end);
  set('memberEventTitleLabel', config.title);
  set('memberEventOrgLabel', config.org);
  set('memberEventJobLabel', config.job || 'Poste / fonction');
  set('memberEventNoteLabel', config.note);
  const titleField = document.getElementById('memberEventTitleField');
  if (titleField) titleField.hidden = false;
  const titleInput = elementByName(form, 'event_title');
  if (titleInput) titleInput.placeholder = config.titlePlaceholder;
  const orgInput = elementByName(form, 'event_employer');
  if (orgInput) orgInput.placeholder = config.orgPlaceholder;
  const noteInput = elementByName(form, 'event_note');
  if (noteInput) noteInput.placeholder = config.notePlaceholder;
  const jobInput = elementByName(form, 'event_job');
  if (jobInput) jobInput.placeholder = key === 'professionnel' ? 'Ex. Analyste crédit' : 'Ex. Chef de projet';
  $('#memberCareerSave').textContent = state.memberCareerEventId ? 'Enregistrer les modifications' : `Ajouter — ${SOCIAL_TRACK_LABELS[key]}`;
}

function openMemberEventForm(track = 'professionnel', event = null) {
  const member = state.members.find(item => item.id === state.editingMemberId);
  const form = $('#memberCareerForm');
  if (!form || !member) return;
  const chosen = event ? (event.track || 'professionnel') : track;
  state.memberCareerEventId = event?.id || null;
  clearFields(form);
  const set = (name, value) => { const field = elementByName(form, name); if (field) field.value = value ?? ''; };
  applyMemberEventTrack(chosen);
  if (event) {
    set('event_date', event.date || '');
    set('event_end', event.end_date || '');
    set('event_title', event.title || '');
    set('event_employer', event.employer || '');
    set('event_job', event.job_title || '');
    set('event_level', event.level || '');
    set('event_gross', Number(event.salary_gross || 0) > 0 ? event.salary_gross : '');
    set('event_net', Number(event.salary_net || 0) > 0 ? event.salary_net : '');
    set('event_note', event.note || '');
    const kindSelect = elementByName(form, 'event_kind');
    if (kindSelect && event.kind) {
      // Le type enregistré doit rester sélectionnable même s’il n’est plus proposé.
      if (![...kindSelect.options].some(option => option.value === event.kind)) {
        kindSelect.insertAdjacentHTML('beforeend', `<option value="${escapeHtml(event.kind)}">${escapeHtml(event.kind)}</option>`);
      }
      kindSelect.value = event.kind;
    }
  } else {
    set('event_date', new Date().toISOString().slice(0, 10));
    if (chosen === 'professionnel') {
      set('event_kind', 'Poste');
      set('event_employer', member.employer || '');
      set('event_job', member.job_title || '');
      set('event_gross', Number(member.salary_gross || 0) > 0 ? member.salary_gross : '');
      set('event_net', Number(member.salary_net || 0) > 0 ? member.salary_net : '');
    } else if (chosen === 'scolarite') {
      set('event_kind', member.social?.status === 'Étudiant' ? 'Année scolaire' : 'Diplôme');
      set('event_level', member.study_level || '');
      set('event_employer', member.school || '');
    } else {
      set('event_kind', 'Projet');
      set('event_employer', member.employer || '');
    }
  }
  form.hidden = false;
  $('#memberCareerStatus').textContent = '';
  form.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
}

function closeMemberCareerForm() {
  const form = $('#memberCareerForm');
  if (form) form.hidden = true;
  state.memberCareerEventId = null;
  const status = $('#memberCareerStatus');
  if (status) status.textContent = '';
}

async function saveMemberCareer() {
  const form = $('#memberCareerForm');
  const status = $('#memberCareerStatus');
  if (!form || !state.editingMemberId) return;
  const numberOrZero = value => (value === '' || value === null || value === undefined ? 0 : Number(value));
  const field = name => elementByName(form, name);
  const payload = {
    track: state.memberEventTrack || 'professionnel',
    date: field('event_date')?.value || '',
    end_date: field('event_end')?.value || '',
    kind: field('event_kind')?.value || '',
    title: field('event_title')?.value || '',
    employer: field('event_employer')?.value || '',
    job_title: field('event_job')?.value || '',
    level: field('event_level')?.value || '',
    salary_gross: numberOrZero(field('event_gross')?.value),
    salary_net: numberOrZero(field('event_net')?.value),
    note: field('event_note')?.value || '',
  };
  if (!payload.date) { if (status) status.textContent = 'Indiquez la date de début.'; return; }
  const wasEditing = Boolean(state.memberCareerEventId);
  try {
    const url = wasEditing
      ? `/api/member-social-events/${state.memberCareerEventId}`
      : `/api/members/${state.editingMemberId}/social-events`;
    const updated = await api(url, {
      method: wasEditing ? 'PUT' : 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify(payload),
    });
    state.members = state.members.map(item => (item.id === updated.id ? updated : item));
    renderMembers();
    renderMemberParcours(updated);
    closeMemberCareerForm();
    showToast(wasEditing ? 'Élément modifié.' : `${SOCIAL_TRACK_LABELS[payload.track] || 'Parcours'} : élément ajouté.`);
  } catch (error) {
    if (status) status.textContent = error.message;
  }
}

async function deleteMemberCareer(eventId) {
  const member = state.members.find(item => item.id === state.editingMemberId);
  const item = (member?.social_events || []).find(entry => entry.id === Number(eventId));
  const track = item?.track || 'professionnel';
  const question = track === 'scolarite' ? 'Supprimer cette formation du parcours scolaire ?'
    : track === 'projet' ? 'Supprimer ce projet ?' : 'Supprimer cette étape du parcours professionnel ?';
  if (!confirm(question)) return;
  try {
    const updated = await api(`/api/member-social-events/${eventId}`, {method: 'DELETE'});
    state.members = state.members.map(entry => (entry.id === updated.id ? updated : entry));
    renderMembers();
    renderMemberParcours(updated);
    showToast('Élément supprimé.');
  } catch (error) { showToast(error.message, true); }
}

function handleMemberCareerActions(event) {
  const addButton = event.target.closest('[data-event-add]');
  if (addButton) { openMemberEventForm(addButton.dataset.eventAdd); return; }
  const edit = event.target.closest('[data-career-edit]');
  if (edit) {
    const member = state.members.find(item => item.id === state.editingMemberId);
    const step = (member?.social_events || []).find(item => item.id === Number(edit.dataset.careerEdit));
    if (step) openMemberEventForm(step.track || 'professionnel', step);
    return;
  }
  const remove = event.target.closest('[data-career-delete]');
  if (remove) deleteMemberCareer(Number(remove.dataset.careerDelete));
}

function openMemberLanguageForm(language = null) {
  const member = state.members.find(item => item.id === state.editingMemberId);
  const form = $('#memberLanguageForm');
  if (!form || !member) return;
  clearFields(form);
  state.memberLanguageId = language?.id || null;
  const set = (name, value) => { const field = elementByName(form, name); if (field) field.value = value ?? ''; };
  if (language) {
    set('language', language.language || '');
    set('language_level', language.cefr_level || '');
    set('language_cert', language.certification || '');
    set('language_note', language.note || '');
  } else {
    set('language_level', 'B1');
  }
  $('#memberLanguageSave').textContent = language ? 'Enregistrer les modifications' : 'Ajouter la langue';
  $('#memberLanguageStatus').textContent = '';
  form.hidden = false;
  form.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
}

function closeMemberLanguageForm() {
  const form = $('#memberLanguageForm');
  if (form) form.hidden = true;
  state.memberLanguageId = null;
  const status = $('#memberLanguageStatus');
  if (status) status.textContent = '';
}

async function saveMemberLanguage() {
  const form = $('#memberLanguageForm');
  const status = $('#memberLanguageStatus');
  if (!form || !state.editingMemberId) return;
  const field = name => elementByName(form, name);
  const payload = {
    language: field('language')?.value || '',
    cefr_level: field('language_level')?.value || '',
    certification: field('language_cert')?.value || '',
    note: field('language_note')?.value || '',
  };
  if (!String(payload.language || '').trim()) { if (status) status.textContent = 'Indiquez la langue.'; return; }
  const wasEditing = Boolean(state.memberLanguageId);
  try {
    const url = wasEditing
      ? `/api/member-languages/${state.memberLanguageId}`
      : `/api/members/${state.editingMemberId}/languages`;
    const updated = await api(url, {
      method: wasEditing ? 'PUT' : 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify(payload),
    });
    state.members = state.members.map(item => (item.id === updated.id ? updated : item));
    renderMembers();
    renderMemberParcours(updated);
    closeMemberLanguageForm();
    showToast(wasEditing ? 'Langue modifiée.' : 'Langue ajoutée.');
  } catch (error) {
    if (status) status.textContent = error.message;
  }
}

async function deleteMemberLanguage(languageId) {
  if (!confirm('Supprimer cette langue ?')) return;
  try {
    const updated = await api(`/api/member-languages/${languageId}`, {method: 'DELETE'});
    state.members = state.members.map(item => (item.id === updated.id ? updated : item));
    renderMembers();
    renderMemberParcours(updated);
    showToast('Langue supprimée.');
  } catch (error) { showToast(error.message, true); }
}

function handleMemberLanguageActions(event) {
  const edit = event.target.closest('[data-language-edit]');
  if (edit) {
    const member = state.members.find(item => item.id === state.editingMemberId);
    const language = (member?.languages || []).find(item => item.id === Number(edit.dataset.languageEdit));
    if (language) openMemberLanguageForm(language);
    return;
  }
  const remove = event.target.closest('[data-language-delete]');
  if (remove) deleteMemberLanguage(Number(remove.dataset.languageDelete));
}

function updateMemberPayrollMode(mode) {
  const next = mode === 'net' ? 'net' : 'gross';
  state.memberPayrollMode = next;
  $$('#memberPayrollMode [data-payroll-mode]').forEach(button => button.classList.toggle('selected', button.dataset.payrollMode === next));
  const label = $('#memberPayrollInputLabel');
  if (label) label.textContent = next === 'net' ? 'Salaire net mensuel (€)' : 'Salaire brut mensuel (€)';
  const result = $('#memberPayrollResult');
  if (result) result.textContent = '—';
  const apply = $('#memberPayrollApply');
  if (apply) apply.disabled = true;
  const status = $('#memberPayrollStatus');
  if (status) status.textContent = '';
  state.memberPayroll = null;
}

async function computeMemberPayroll() {
  const status = $('#memberPayrollStatus');
  const input = $('#memberPayrollInput');
  const result = $('#memberPayrollResult');
  const apply = $('#memberPayrollApply');
  const value = Number(input?.value || 0);
  if (!(value > 0)) {
    if (status) status.textContent = 'Indiquez un montant mensuel à convertir.';
    return;
  }
  const mode = state.memberPayrollMode === 'net' ? 'net' : 'gross';
  try {
    const converted = await api('/api/social/salary-conversion', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify(mode === 'net' ? {net: value} : {gross: value}),
    });
    state.memberPayroll = converted;
    if (apply) apply.disabled = false;
    if (result) {
      result.innerHTML = `<strong>${money(converted.gross_monthly)} brut → ${money(converted.net_monthly)} net</strong>`
        + `<small>ONSS ${money(converted.onss_monthly)} · précompte ${money(converted.tax_monthly)} · taux effectif ${numberFmt(converted.effective_rate, 1)} %</small>`
        + `<small>${escapeHtml(converted.model)}</small>`;
    }
    if (status) status.textContent = `Estimation : ${money(converted.gross_monthly)} brut → ${money(converted.net_monthly)} net par mois.`;
  } catch (error) {
    if (status) status.textContent = error.message;
    if (apply) apply.disabled = true;
  }
}

function applyMemberPayroll() {
  const form = $('#memberForm');
  const converted = state.memberPayroll;
  const status = $('#memberPayrollStatus');
  if (!form || !converted) return;
  form.elements.salary_gross.value = String(converted.gross_monthly);
  form.elements.salary_net.value = String(converted.net_monthly);
  if (status) status.textContent = `Reporté : ${money(converted.gross_monthly)} brut et ${money(converted.net_monthly)} net.`;
}

function memberFormPayload(form) {
  if (!form) return null;
  const numberOrZero = value => (value === '' || value === null || value === undefined ? 0 : Number(value));
  return {
    name: form.elements.name.value,
    relationship: form.elements.relationship.value,
    marital_status: form.elements.marital_status.value,
    birth_date: form.elements.birth_date.value,
    dependent: form.elements.dependent.checked,
    city: form.elements.city.value,
    address: form.elements.address ? form.elements.address.value : '',
    phone: form.elements.phone.value,
    email: form.elements.email.value,
    social_status: form.elements.social_status.value,
    social_since: form.elements.social_since.value,
    employer: form.elements.employer.value,
    sector: form.elements.sector.value,
    job_title: form.elements.job_title.value,
    work_regime: form.elements.work_regime.value,
    salary_gross: numberOrZero(form.elements.salary_gross.value),
    salary_net: numberOrZero(form.elements.salary_net.value),
    prime_13th: numberOrZero(form.elements.prime_13th.value),
    prime_holiday: numberOrZero(form.elements.prime_holiday.value),
    prime_annual: numberOrZero(form.elements.prime_annual.value),
    meal_voucher_value: numberOrZero(form.elements.meal_voucher_value.value),
    meal_voucher_days: numberOrZero(form.elements.meal_voucher_days.value),
    meal_voucher_share: numberOrZero(form.elements.meal_voucher_share.value),
    study_level: form.elements.study_level.value,
    study_field: form.elements.study_field.value,
    school: form.elements.school.value,
    study_end: form.elements.study_end.value,
    social_goal: form.elements.social_goal.value,
    social_note: form.elements.social_note.value,
    pension_regime: form.elements.pension_regime.value,
    pension_legal_age: numberOrZero(form.elements.pension_legal_age.value),
    pension_first_date: form.elements.pension_first_date.value,
    pension_legal_date: form.elements.pension_legal_date.value,
    pension_monthly_amount: numberOrZero(form.elements.pension_monthly_amount.value),
    pension_complements_monthly: numberOrZero(form.elements.pension_complements_monthly.value),
    pension_complements_note: form.elements.pension_complements_note.value,
    pension_updated_at: form.elements.pension_updated_at.value,
    photo: form.elements.photo.value,
    photo_style: form.elements.photo_style.value || 'normal',
    cv_profile: form.elements.cv_profile.value,
    cv_skills: form.elements.cv_skills.value,
  };
}

function openMember(member = null, tab = 'identity') {
  if (!member || typeof member !== 'object' || !member.id) member = null;
  state.editingMemberId = member?.id || null;
  state.memberCareerEventId = null;
  state.memberLanguageId = null;
  const form = $('#memberForm');
  form.reset();
  $('#memberError').textContent = '';
  populateMemberSocialSelects();
  form.elements.social_status.value = member?.social_status || '';
  if (member) {
    form.elements.name.value = member.name || '';
    form.elements.relationship.value = member.relationship || '';
    form.elements.marital_status.value = member.marital_status || '';
    form.elements.birth_date.value = member.birth_date || '';
    form.elements.dependent.checked = Boolean(member.dependent);
    form.elements.city.value = member.city || '';
    if (form.elements.address) form.elements.address.value = member.address || '';
    form.elements.phone.value = member.phone || '';
    form.elements.email.value = member.email || '';
    form.elements.social_since.value = member.social_since || '';
    form.elements.employer.value = member.employer || '';
    form.elements.sector.value = member.sector || '';
    form.elements.job_title.value = member.job_title || '';
    form.elements.work_regime.value = member.work_regime || '';
    form.elements.salary_gross.value = Number(member.salary_gross || 0) > 0 ? member.salary_gross : '';
    form.elements.salary_net.value = Number(member.salary_net || 0) > 0 ? member.salary_net : '';
    form.elements.prime_13th.value = Number(member.prime_13th || 0) > 0 ? member.prime_13th : '';
    form.elements.prime_holiday.value = Number(member.prime_holiday || 0) > 0 ? member.prime_holiday : '';
    form.elements.prime_annual.value = Number(member.prime_annual || 0) > 0 ? member.prime_annual : '';
    form.elements.meal_voucher_value.value = Number(member.meal_voucher_value || 0) > 0 ? member.meal_voucher_value : '';
    form.elements.meal_voucher_days.value = Number(member.meal_voucher_days || 0) > 0 ? member.meal_voucher_days : '';
    form.elements.meal_voucher_share.value = Number(member.meal_voucher_share || 0) > 0 ? member.meal_voucher_share : '';
    form.elements.study_level.value = member.study_level || '';
    form.elements.study_field.value = member.study_field || '';
    form.elements.school.value = member.school || '';
    form.elements.study_end.value = member.study_end || '';
    form.elements.social_note.value = member.social_note || '';
    form.elements.social_goal.value = member.social_goal || '';
    form.elements.pension_regime.value = member.pension_regime || '';
    form.elements.pension_legal_age.value = Number(member.pension_legal_age || 0) > 0 ? member.pension_legal_age : '';
    form.elements.pension_first_date.value = member.pension_first_date || '';
    form.elements.pension_legal_date.value = member.pension_legal_date || '';
    form.elements.pension_monthly_amount.value = Number(member.pension_monthly_amount || 0) > 0 ? member.pension_monthly_amount : '';
    form.elements.pension_complements_monthly.value = Number(member.pension_complements_monthly || 0) > 0 ? member.pension_complements_monthly : '';
    form.elements.pension_complements_note.value = member.pension_complements_note || '';
    form.elements.pension_updated_at.value = member.pension_updated_at || '';
    form.elements.cv_profile.value = member.cv_profile || '';
    form.elements.cv_skills.value = member.cv_skills || '';
  }
  applyMemberSocialMode(member?.social_status || '');
  state.memberPhoto = member?.photo || '';
  form.elements.photo.value = member?.photo || '';
  form.elements.photo_style.value = member?.photo_style || 'normal';
  refreshPortraitPreview('member', member?.photo || '', member?.photo_style || 'normal', memberInitials(member?.name || ''));
  switchMemberTab(member ? tab : 'identity');
  updateMemberPayrollMode('gross');
  const payrollInput = $('#memberPayrollInput');
  if (payrollInput) payrollInput.value = '';
  renderMemberParcours(member);
  resetMemberCv();
  $('#memberModalTitle').textContent = member ? 'Modifier le membre' : 'Nouveau membre';
  $('#memberSubmit').textContent = member ? 'Enregistrer les modifications' : 'Ajouter le membre';
  $('#memberModal').showModal();
  if (member && tab === 'cv') generateMemberCv();
}

// Enregistre la fiche sans fermer la modale (utilisé par la génération du CV).
async function persistMemberForm() {
  const form = $('#memberForm');
  const data = memberFormPayload(form);
  if (!data || !state.editingMemberId) return null;
  if (!String(data.name || '').trim()) throw new Error('Indiquez un prénom ou un nom.');
  const saved = await api(`/api/members/${state.editingMemberId}`, {
    method: 'PUT',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify(data),
  });
  if (saved && saved.id) {
    state.members = state.members.map(item => (item.id === saved.id ? saved : item));
    renderMembers();
  }
  return saved;
}

async function saveMember(event) {
  event.preventDefault();
  const data = memberFormPayload(event.currentTarget);
  $('#memberError').textContent = '';
  if (!data) return;
  if (!String(data.name || '').trim()) { $('#memberError').textContent = 'Indiquez un prénom ou un nom.'; switchMemberTab('identity'); return; }
  try {
    const saved = await api(state.editingMemberId ? `/api/members/${state.editingMemberId}` : '/api/members', {
      method: state.editingMemberId ? 'PUT' : 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify(data),
    });
    $('#memberModal').close();
    showToast(state.editingMemberId ? 'Membre mis à jour.' : 'Membre ajouté au ménage.');
    state.editingMemberId = null;
    if (saved && saved.id) {
      // La fiche complète revient du serveur (situation sociale, parcours et langues calculés).
      state.members = state.members.some(item => item.id === saved.id)
        ? state.members.map(item => (item.id === saved.id ? saved : item))
        : [...state.members, saved];
      renderMembers();
    }
    await loadMembers();
  } catch (error) { $('#memberError').textContent = error.message; }
}

/* ---- CV génératif d’un membre ---- */
function resetMemberCv() {
  state.memberCv = null;
  const output = $('#memberCvOutput');
  if (output) output.innerHTML = '';
  const status = $('#memberCvStatus');
  if (status) status.textContent = '';
  ['#memberCvPrint', '#memberCvCopy', '#memberCvDownload'].forEach(selector => {
    const button = $(selector);
    if (button) button.disabled = true;
  });
}

function cvEntryHtml(entry) {
  const heading = escapeHtml(entry.title || '');
  const org = entry.organisation && entry.organisation !== entry.title ? ` <span class="cv-org">— ${escapeHtml(entry.organisation)}</span>` : '';
  const role = entry.role && entry.track === 'scolarite' && !heading.toLocaleLowerCase('fr').includes(entry.role.toLocaleLowerCase('fr'))
    ? ` <em class="cv-level">(${escapeHtml(entry.role)})</em>` : '';
  const description = entry.description
    ? `<p class="cv-desc">${String(entry.description).split('\n').map(line => escapeHtml(line)).join('<br>')}</p>` : '';
  return `<li class="cv-entry">
    <div class="cv-entry-head"><strong>${heading}</strong>${role}${org}</div>
    <span class="cv-period">${escapeHtml(entry.period || '')}</span>
    ${description}
  </li>`;
}

function renderMemberCv(cv) {
  const output = $('#memberCvOutput');
  if (!output) return;
  if (!cv) { output.innerHTML = ''; return; }
  const contactBits = [];
  if (cv.contact?.city) contactBits.push(escapeHtml(cv.contact.city));
  if (cv.contact?.phone) contactBits.push(escapeHtml(cv.contact.phone));
  if (cv.contact?.email) contactBits.push(escapeHtml(cv.contact.email));
  const personalBits = [];
  if (cv.contact?.birth_label) personalBits.push(escapeHtml(cv.contact.birth_label));
  if (cv.contact?.marital_status) personalBits.push(escapeHtml(cv.contact.marital_status));
  const sections = [];
  if (cv.profile) {
    sections.push(`<section class="cv-section"><h3>Profil</h3><p class="cv-profile">${escapeHtml(cv.profile)}</p></section>`);
  }
  if (cv.experiences?.length) {
    sections.push(`<section class="cv-section"><h3>Expérience professionnelle</h3><ul class="cv-list">${cv.experiences.map(cvEntryHtml).join('')}</ul></section>`);
  }
  if (cv.education?.length) {
    sections.push(`<section class="cv-section"><h3>Formation</h3><ul class="cv-list">${cv.education.map(cvEntryHtml).join('')}</ul></section>`);
  }
  if (cv.languages?.length) {
    const rows = cv.languages.map(item => {
      const detail = [item.cefr_level, item.certification ? `Certification : ${item.certification}` : '', item.note].filter(Boolean).map(escapeHtml).join(' · ');
      return `<li><strong>${escapeHtml(item.language)}</strong>${detail ? ` — ${detail}` : ''}</li>`;
    }).join('');
    sections.push(`<section class="cv-section"><h3>Langues</h3><ul class="cv-language-list">${rows}</ul></section>`);
  }
  if (cv.skills?.length) {
    sections.push(`<section class="cv-section"><h3>Compétences</h3><ul class="cv-skills">${cv.skills.map(skill => `<li>${escapeHtml(skill)}</li>`).join('')}</ul></section>`);
  }
  if (cv.projects?.length) {
    sections.push(`<section class="cv-section"><h3>Projets</h3><ul class="cv-list">${cv.projects.map(cvEntryHtml).join('')}</ul></section>`);
  }
  const missing = Array.isArray(cv.missing) && cv.missing.length
    ? `<p class="cv-missing">À compléter pour un CV complet : ${cv.missing.map(escapeHtml).join(' · ')}.</p>` : '';
  output.innerHTML = `<article class="cv-sheet">
    <header class="cv-head">
      <h2>${escapeHtml(cv.name || '')}</h2>
      ${cv.headline ? `<p class="cv-headline">${escapeHtml(cv.headline)}</p>` : ''}
      ${contactBits.length ? `<p class="cv-contact">${contactBits.join(' · ')}</p>` : ''}
      ${personalBits.length ? `<p class="cv-contact muted">${personalBits.join(' · ')}</p>` : ''}
    </header>
    ${sections.length ? sections.join('') : '<p class="rental-empty-note">Le CV est vide pour l’instant : complétez le parcours (scolarité, postes, langues, projets), le profil et les compétences.</p>'}
    ${missing}
  </article>`;
}

async function generateMemberCv() {
  const status = $('#memberCvStatus');
  if (status) status.textContent = '';
  if (!state.editingMemberId) {
    if (status) status.textContent = 'Enregistrez d’abord le membre (bouton « Enregistrer les modifications ») pour générer son CV.';
    renderMemberCv(null);
    return;
  }
  try {
    await persistMemberForm();
    const cv = await api(`/api/members/${state.editingMemberId}/cv`);
    state.memberCv = cv;
    renderMemberCv(cv);
    ['#memberCvPrint', '#memberCvCopy', '#memberCvDownload'].forEach(selector => {
      const button = $(selector);
      if (button) button.disabled = false;
    });
    if (status) status.textContent = `CV généré à ${new Date().toLocaleTimeString('fr-BE', { hour: '2-digit', minute: '2-digit' })}.`;
  } catch (error) {
    state.memberCv = null;
    renderMemberCv(null);
    ['#memberCvPrint', '#memberCvCopy', '#memberCvDownload'].forEach(selector => {
      const button = $(selector);
      if (button) button.disabled = true;
    });
    if (status) status.textContent = error.message;
  }
}

function printMemberCv() {
  if (!state.memberCv) return;
  document.body.classList.add('cv-printing');
  window.print();
}

window.addEventListener('afterprint', () => document.body.classList.remove('cv-printing'));

async function copyMemberCv() {
  const status = $('#memberCvStatus');
  const text = state.memberCv?.markdown || '';
  if (!text) return;
  try {
    if (navigator.clipboard && navigator.clipboard.writeText) {
      await navigator.clipboard.writeText(text);
    } else {
      const helper = document.createElement('textarea');
      helper.value = text;
      document.body.appendChild(helper);
      helper.select();
      document.execCommand('copy');
      helper.remove();
    }
    if (status) status.textContent = 'Texte du CV copié dans le presse-papiers.';
  } catch (error) {
    if (status) status.textContent = 'Copie impossible : sélectionnez le texte du CV à la main.';
  }
}

function downloadMemberCv() {
  const cv = state.memberCv;
  if (!cv) return;
  const slug = String(cv.name || 'membre').normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-+|-+$/g, '') || 'membre';
  const blob = new Blob([cv.markdown || ''], { type: 'text/markdown;charset=utf-8' });
  const link = document.createElement('a');
  link.href = URL.createObjectURL(blob);
  link.download = `cv-${slug}.md`;
  document.body.appendChild(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(link.href), 2000);
  const status = $('#memberCvStatus');
  if (status) status.textContent = 'Fichier Markdown téléchargé.';
}

async function handleMemberActions(event) {
  const upButton = event.target.closest('[data-member-up]');
  if (upButton) { moveMember(upButton.dataset.memberUp, -1); return; }
  const downButton = event.target.closest('[data-member-down]');
  if (downButton) { moveMember(downButton.dataset.memberDown, 1); return; }
  const accountsButton = event.target.closest('[data-member-accounts]');
  if (accountsButton) {
    const memberId = Number(accountsButton.dataset.memberAccounts);
    state.savingsOwner = memberId;
    state.savingsType = 'all';
    ensureSavingsOwner();
    setView('comptes');
    renderSavings();
    const panel = $('.savings-panel');
    if (panel) panel.scrollIntoView({behavior: 'smooth', block: 'start'});
    return;
  }
  const editButton = event.target.closest('[data-member-edit]');
  if (editButton) {
    const member = state.members.find(entry => entry.id === Number(editButton.dataset.memberEdit));
    if (member) openMember(member);
    return;
  }
  const socialButton = event.target.closest('[data-member-social]');
  if (socialButton) {
    const member = state.members.find(entry => entry.id === Number(socialButton.dataset.memberSocial));
    if (member) openMember(member, 'social');
    return;
  }
  const cvButton = event.target.closest('[data-member-cv]');
  if (cvButton) {
    const member = state.members.find(entry => entry.id === Number(cvButton.dataset.memberCv));
    if (member) openMember(member, 'cv');
    return;
  }
  const healthButton = event.target.closest('[data-member-health]');
  if (healthButton) {
    state.healthMember = String(healthButton.dataset.memberHealth);
    showModuleView('sante', `member/${healthButton.dataset.memberHealth}`, { push: true });
    return;
  }
  const leaveButton = event.target.closest('[data-member-delete]');
  if (!leaveButton) return;
  const member = state.members.find(entry => entry.id === Number(leaveButton.dataset.memberDelete));
  if (member) openMemberDeparture(member);
}

function ensureSavingsOwner() {
  if (state.savingsOwner === 'common') return;
  const exists = state.members.some(member => member.active && member.id === Number(state.savingsOwner));
  if (!exists) state.savingsOwner = 'common';
}

function ownerAccounts(owner) {
  if (owner === 'common') return state.savingsAccounts.filter(account => account.member_id === null || account.member_id === undefined);
  return state.savingsAccounts.filter(account => account.member_id === Number(owner));
}

function accountsForOwner(owner) {
  const accounts = ownerAccounts(owner);
  if (state.savingsType === 'all') return accounts;
  return accounts.filter(account => (account.account_type || 'Épargne') === state.savingsType);
}

function ownerTotal(owner) {
  return ownerAccounts(owner).reduce((sum, account) => sum + Number(account.balance || 0), 0);
}

function displayedSavingsTotal() {
  return accountsForOwner(state.savingsOwner).reduce((sum, account) => sum + Number(account.balance || 0), 0);
}

function renderSavingsSubtotals(accounts) {
  const container = $('#savingsSubtotals');
  if (!container) return;
  const totals = new Map();
  accounts.forEach(account => {
    const type = account.account_type || 'Épargne';
    totals.set(type, (totals.get(type) || 0) + Number(account.balance || 0));
  });
  if (totals.size < 2) { container.hidden = true; container.innerHTML = ''; return; }
  const order = ['Épargne', ...ACCOUNT_TYPES.filter(type => type !== 'Épargne')];
  const entries = [...totals.entries()].sort((a, b) => order.indexOf(a[0]) - order.indexOf(b[0]));
  container.hidden = false;
  container.innerHTML = entries.map(([type, amount]) => {
    const meta = ACCOUNT_TYPE_META[type] || ACCOUNT_TYPE_META['Épargne'];
    const isSavings = type === 'Épargne';
    return `<span class="savings-subtotal ${meta.className}${isSavings ? ' is-savings' : ''}"><b>${meta.icon}</b><span>${escapeHtml(isSavings ? 'TOTAL ÉPARGNE' : type)}</span><strong>${money(amount)}</strong></span>`;
  }).join('');
}

function renderSavings() {
  const active = state.members.filter(member => member.active);
  const tabs = [
    `<button type="button" class="savings-tab ${state.savingsOwner === 'common' ? 'active' : ''}" data-owner="common" role="tab" aria-selected="${state.savingsOwner === 'common'}">Comptes communs<i>${money(ownerTotal('common'))}</i></button>`,
    ...active.map(member => {
      const selected = String(state.savingsOwner) === String(member.id);
      return `<button type="button" class="savings-tab ${selected ? 'active' : ''}" data-owner="${member.id}" role="tab" aria-selected="${selected}">${escapeHtml(member.name)}<i>${money(ownerTotal(member.id))}</i></button>`;
    }),
  ];
  $('#savingsTabs').innerHTML = tabs.join('');

  const allOwnerAccounts = ownerAccounts(state.savingsOwner);
  if (state.savingsType !== 'all' && !ACCOUNT_TYPES.includes(state.savingsType)) state.savingsType = 'all';
  const typeFilters = [
    `<button type="button" class="savings-type-chip ${state.savingsType === 'all' ? 'active' : ''}" data-savings-type="all">Tous les types<i>${allOwnerAccounts.length}</i></button>`,
    ...ACCOUNT_TYPES.map(type => {
      const count = allOwnerAccounts.filter(account => (account.account_type || 'Épargne') === type).length;
      const meta = ACCOUNT_TYPE_META[type];
      return `<button type="button" class="savings-type-chip ${state.savingsType === type ? 'active' : ''}" data-savings-type="${escapeHtml(type)}"><b>${meta.icon}</b>${escapeHtml(type)}<i>${count}</i></button>`;
    }),
  ];
  $('#savingsTypeFilters').innerHTML = typeFilters.join('');

  const accounts = accountsForOwner(state.savingsOwner);
  if (state.savingsOwner === 'common') {    $('#savingsOwnerTitle').textContent = 'Comptes communs';
    $('#savingsOwnerSubtitle').textContent = 'Comptes courants, épargne et placements du foyer';
  } else {
    const member = state.members.find(entry => entry.id === Number(state.savingsOwner));
    $('#savingsOwnerTitle').textContent = member ? member.name : 'Membre';
    const memberMeta = member ? [member.relationship, member.dependent ? 'à charge' : ''].filter(Boolean).join(' · ') : '';
    $('#savingsOwnerSubtitle').textContent = memberMeta
      ? `Comptes courants, épargne et placements · ${memberMeta}`
      : 'Comptes courants, épargne et placements personnels';
  }
  if (state.savingsType === 'all') {
    $('#savingsEmptyText').textContent = state.savingsOwner === 'common'
      ? 'Ajoutez un compte courant, un compte d’épargne ou un placement commun au foyer.'
      : 'Ajoutez un compte courant, un compte d’épargne ou un placement pour ce membre.';
  } else {
    $('#savingsEmptyText').textContent = `Aucun compte de type « ${state.savingsType} » ici.`;
  }
  const totalLabel = $('.savings-total span');
  if (totalLabel) totalLabel.textContent = state.savingsType === 'all' ? 'TOTAL' : 'TOTAL FILTRÉ';
  $('#savingsTotal').textContent = money(displayedSavingsTotal());
  renderSavingsSubtotals(allOwnerAccounts);
  $('#savingsCount').textContent = `${accounts.length} COMPTE${accounts.length === 1 ? '' : 'S'}`;
  $('#savingsEmpty').hidden = accounts.length > 0;
  // La synchronisation du solde n’est proposée que pour un compte courant désigné
  // pour les opérations du ménage et grisée dès que plusieurs comptes le sont.
  const designatedCount = state.savingsAccounts.filter(entry =>
    (entry.account_type || 'Épargne') === CURRENT_ACCOUNT_TYPE && Number(entry.operations_account) === 1).length;
  $('#savingsList').innerHTML = accounts.map((account, index) => {
    const type = account.account_type || 'Épargne';
    const meta = ACCOUNT_TYPE_META[type] || ACCOUNT_TYPE_META['Épargne'];
    const status = account.status || 'Actif';
    const statusMeta = ACCOUNT_STATUS_META[status] || ACCOUNT_STATUS_META['Actif'];
    const balance = Number(account.balance || 0);
    const target = Number(account.target || 0);
    const progress = target > 0 ? Math.max(0, Math.min(100, balance / target * 100)) : null;
    const investedRaw = account.invested;
    const invested = investedRaw === null || investedRaw === undefined || investedRaw === '' ? null : Number(investedRaw);
    const gain = invested !== null && invested > 0 ? balance - invested : null;
    const gainPct = gain !== null ? gain / invested * 100 : null;
    const performance = gain !== null
      ? `<div class="savings-performance ${gain > 0 ? 'positive' : gain < 0 ? 'negative' : 'neutral'}"><span>Investi : ${money(invested)}</span><strong>${gain > 0 ? '+' : ''}${money(gain)} (${gainPct > 0 ? '+' : ''}${Math.round(gainPct)} %)</strong></div>`
      : '';
    const name = escapeHtml(account.name);
    const syncable = type === CURRENT_ACCOUNT_TYPE && Number(account.operations_account) === 1;
    const syncDisabled = designatedCount > 1;
    const syncTitle = syncDisabled
      ? 'Synchronisation grisée : plusieurs comptes sont désignés pour les opérations du ménage'
      : 'Synchroniser le solde avec le mois en cours (Opérations)';
    const syncButton = syncable
      ? `<button type="button" class="row-sync" data-savings-sync="${account.id}" aria-label="Synchroniser le solde de ${name} avec le mois en cours" title="${escapeHtml(syncTitle)}" ${syncDisabled ? 'disabled' : ''}>⟳</button>`
      : '';
    return `<article class="savings-item" data-row-id="${account.id}">
      <span class="drag-handle" draggable="true" data-drag-savings="${account.id}" title="Glisser pour déplacer" aria-hidden="true">⠿</span>
      <span class="savings-item-icon ${meta.className}">${meta.icon}</span>
      <div class="savings-item-main">
        <div class="savings-item-title"><strong>${name}</strong><span class="savings-type-badge ${meta.className}">${escapeHtml(type)}</span>${Number(account.operations_account) === 1 ? '<span class="savings-operations-badge" title="Utilisé pour les recettes et dépenses du ménage">Opérations du ménage</span>' : ''}<span class="savings-status-badge ${statusMeta.className}">${escapeHtml(status)}</span>${account.bank ? `<span class="savings-bank">${escapeHtml(account.bank)}</span>` : ''}${account.account_number ? `<span class="savings-account-number">N° ${escapeHtml(account.account_number)}</span>` : ''}</div>
        ${progress !== null ? `<div class="savings-progress"><span class="savings-progress-track"><i style="width:${progress}%"></i></span><span>${Math.round(progress)} % de l’objectif (${money(target)})</span></div>` : ''}
        ${performance}
        ${account.notes ? `<p class="savings-notes">${escapeHtml(account.notes)}</p>` : ''}
        ${(() => { const summary = reconciliationSummaryFor(account.id); return summary ? `<p class="savings-reconciliation">${summary.reference_milestone ? `Jalon confirmé ${fmtDate(summary.reference_milestone.date)} · écart ${summary.gap === null ? '—' : signedMoney(summary.gap)}` : 'Aucun jalon de solde'} · ${summary.counts.pointee} pointée(s), ${summary.counts.rapprochee} rapprochée(s)</p>` : ''; })()}
      </div>
      <div class="savings-item-amount"><strong>${money(balance)}</strong><span>${type === 'Épargne' || type === CURRENT_ACCOUNT_TYPE ? 'SOLDE' : 'VALEUR'}</span></div>
      <div class="member-actions">
        <button type="button" class="button button-quiet savings-reconcile" data-reconciliation-open="${account.id}" aria-label="Rapprochement de ${name}" title="Pointage, jalons de solde et écart de ce compte">Rapprochement</button>
        ${syncButton}
        <button type="button" class="row-move" data-savings-up="${account.id}" aria-label="Monter ${name}" title="Monter" ${index === 0 ? 'disabled' : ''}>▲</button>
        <button type="button" class="row-move" data-savings-down="${account.id}" aria-label="Descendre ${name}" title="Descendre" ${index === accounts.length - 1 ? 'disabled' : ''}>▼</button>
        <button type="button" class="row-edit" data-savings-edit="${account.id}" aria-label="Modifier ${name}" title="Modifier">✎</button>
        <button type="button" class="row-delete" data-savings-delete="${account.id}" aria-label="Supprimer ${name}" title="Supprimer">×</button>
      </div>
    </article>`;
  }).join('');
  renderOperationsAccounts();
}

function renderOperationsAccounts() {
  const container = $('#operationsAccounts');
  if (!container) return;
  const currentAccounts = state.savingsAccounts.filter(account => (account.account_type || 'Épargne') === CURRENT_ACCOUNT_TYPE);
  if (!currentAccounts.length) {
    container.hidden = true;
    $('#operationsAccountsList').innerHTML = '';
    return;
  }
  container.hidden = false;
  const selected = currentAccounts.filter(account => Number(account.operations_account) === 1);
  const defaultAccount = selected.find(account => Number(account.default_operations_account) === 1) || selected[0] || null;
  $('#operationsAccountsList').innerHTML = currentAccounts.map(account => {
    const ownerName = account.member_id === null || account.member_id === undefined
      ? 'Comptes communs'
      : (state.members.find(member => member.id === Number(account.member_id))?.name || account.member_name || 'Membre');
    const checked = Number(account.operations_account) === 1;
    const isDefault = checked && defaultAccount && account.id === defaultAccount.id;
    const defaultTitle = isDefault ? 'Compte proposé par défaut' : 'Proposer ce compte par défaut';
    return `<div class="operations-account ${checked ? 'selected' : ''}${isDefault ? ' is-default' : ''}">
      <button type="button" class="operations-account-toggle" data-operations-toggle="${account.id}" aria-pressed="${checked}">
        <span class="operations-account-check" aria-hidden="true">${checked ? '✓' : ''}</span>
        <span class="operations-account-main"><strong>${escapeHtml(account.name)}</strong><small>${escapeHtml(ownerName)}${account.bank ? ` · ${escapeHtml(account.bank)}` : ''}</small></span>
      </button>
      ${checked ? `<button type="button" class="operations-account-default ${isDefault ? 'active' : ''}" data-operations-default="${account.id}" aria-pressed="${isDefault}" aria-label="${defaultTitle}" title="${defaultTitle}">★</button>` : ''}
    </div>`;
  }).join('');
  const status = $('#operationsAccountsStatus');
  if (status) {
    status.textContent = selected.length
      ? (selected.length === 1 ? `1 compte : ${selected[0].name}` : `${selected.length} comptes : ${selected.map(account => account.name).join(' + ')}`)
      : 'Aucun compte désigné';
    status.classList.toggle('empty', selected.length === 0);
  }
  const hint = $('#operationsAccountsHint');
  if (hint) {
    hint.textContent = selected.length
      ? (selected.length === 1
        ? `Le montant sur compte et les opérations du foyer suivent ce compte${defaultAccount ? ` (proposé par défaut : ${defaultAccount.name})` : ''}.`
        : `Les opérations du foyer suivent ces comptes. L’étoile ★ choisit le compte proposé par défaut${defaultAccount ? ` (actuellement ${defaultAccount.name})` : ''}.`)
      : 'Cliquez sur le ou les comptes courants utilisés pour les recettes et dépenses du ménage.';
  }
}

function applyOperationsDefault(defaultId) {
  const target = defaultId === null || defaultId === undefined ? '' : String(defaultId);
  state.savingsAccounts = state.savingsAccounts.map(account => ({
    ...account,
    default_operations_account: Number(account.operations_account) === 1 && String(account.id) === target ? 1 : 0,
  }));
  renderSavings();
}

async function toggleOperationsAccount(id) {
  const current = state.savingsAccounts.filter(account => Number(account.operations_account) === 1).map(account => account.id);
  const target = Number(id);
  const next = current.includes(target) ? current.filter(value => value !== target) : [...current, target];
  state.savingsAccounts = state.savingsAccounts.map(account => ({
    ...account,
    operations_account: next.includes(account.id) ? 1 : 0,
  }));
  renderSavings();
  try {
    const result = await api('/api/savings/operations', {
      method: 'PUT', headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({ids: next}),
    });
    applyOperationsDefault(result.default_id);
    showToast(next.length ? 'Comptes des opérations enregistrés.' : 'Aucun compte des opérations désigné.');
    if ($('#view-overview').classList.contains('active')) await refreshDashboard();
    else if (state.monthSummary) await loadMonthSummary();
  } catch (error) {
    showToast(error.message, true);
    await loadMembers();
  }
}

async function setDefaultOperationsAccount(id) {
  const target = Number(id);
  const ids = state.savingsAccounts.filter(account => Number(account.operations_account) === 1).map(account => account.id);
  if (!ids.includes(target)) return;
  state.savingsAccounts = state.savingsAccounts.map(account => ({
    ...account,
    default_operations_account: account.id === target ? 1 : 0,
  }));
  renderSavings();
  try {
    const result = await api('/api/savings/operations', {
      method: 'PUT', headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({ids, default_id: target}),
    });
    applyOperationsDefault(result.default_id);
    showToast('Compte proposé par défaut enregistré.');
    if ($('#view-overview').classList.contains('active')) await refreshDashboard();
    else if (state.monthSummary) await loadMonthSummary();
  } catch (error) {
    showToast(error.message, true);
    await loadMembers();
  }
}

/* ---- Déplacement des lignes (membres et comptes) ---- */
function applyMemberOrder(ids) {
  const wanted = ids.map(Number);
  const byId = new Map(state.members.map(member => [member.id, member]));
  const ordered = wanted.map(id => byId.get(id)).filter(Boolean);
  if (ordered.length !== wanted.length) return;
  const rest = state.members.filter(member => !wanted.includes(member.id));
  state.members = [...ordered, ...rest];
  renderMembers();
  renderSavings();
  $('#transactionForm [name="member"]').innerHTML = memberOptions();
  $('#recurringForm [name="member"]').innerHTML = memberOptions();
}

async function persistMemberOrder(ids) {
  try {
    await api('/api/members/order', {method: 'PUT', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({ids})});
    showToast('Ordre des membres enregistré.');
  } catch (error) {
    showToast(error.message, true);
    await loadMembers();
  }
}

function moveMember(id, delta) {
  const ids = state.members.filter(member => member.active).map(member => member.id);
  const index = ids.indexOf(Number(id));
  const target = index + delta;
  if (index < 0 || target < 0 || target >= ids.length) return;
  const [moved] = ids.splice(index, 1);
  ids.splice(target, 0, moved);
  applyMemberOrder(ids);
  persistMemberOrder(ids);
}

function visibleSavingsIds() {
  return accountsForOwner(state.savingsOwner).map(account => account.id);
}

// Place un nouvel ordre des comptes visibles dans l’ordre complet des comptes
// du propriétaire (les comptes masqués par un filtre gardent leur place).
function savingsFullOrder(newVisibleIds) {
  const allIds = state.savingsAccounts.map(account => account.id);
  const visible = new Set(visibleSavingsIds());
  let cursor = 0;
  return allIds.map(id => visible.has(id) ? Number(newVisibleIds[cursor++]) : id);
}

function applySavingsOrder(allIds) {
  const byId = new Map(state.savingsAccounts.map(account => [account.id, account]));
  const ordered = allIds.map(id => byId.get(id)).filter(Boolean);
  if (ordered.length !== state.savingsAccounts.length) return;
  state.savingsAccounts = ordered;
  renderSavings();
}

async function persistSavingsOrder(ids) {
  try {
    await api('/api/savings/order', {method: 'PUT', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({ids})});
    showToast('Ordre des comptes enregistré.');
  } catch (error) {
    showToast(error.message, true);
    await loadMembers();
  }
}

function moveSavings(id, delta) {
  const visible = visibleSavingsIds();
  const index = visible.indexOf(Number(id));
  const target = index + delta;
  if (index < 0 || target < 0 || target >= visible.length) return;
  const reordered = [...visible];
  const [moved] = reordered.splice(index, 1);
  reordered.splice(target, 0, moved);
  const allIds = savingsFullOrder(reordered);
  applySavingsOrder(allIds);
  persistSavingsOrder(allIds);
}

function setupDragSort(container, {itemSelector, handleAttr, onReorder}) {
  if (!container) return;
  let draggingId = null;
  const clearMarkers = () => container.querySelectorAll('.dragging, .drag-over-top, .drag-over-bottom')
    .forEach(el => el.classList.remove('dragging', 'drag-over-top', 'drag-over-bottom'));

  container.addEventListener('dragstart', event => {
    const handle = event.target.closest(`[${handleAttr}]`);
    if (!handle) return;
    const item = handle.closest(itemSelector);
    if (!item) return;
    draggingId = handle.getAttribute(handleAttr);
    item.classList.add('dragging');
    event.dataTransfer.effectAllowed = 'move';
    event.dataTransfer.setData('text/plain', String(draggingId));
  });
  container.addEventListener('dragend', () => { draggingId = null; clearMarkers(); });
  container.addEventListener('dragover', event => {
    if (!draggingId) return;
    const item = event.target.closest(itemSelector);
    if (!item) return;
    event.preventDefault();
    event.dataTransfer.dropEffect = 'move';
    clearMarkers();
    if (String(item.dataset.rowId) === String(draggingId)) return;
    const rect = item.getBoundingClientRect();
    item.classList.add(event.clientY < rect.top + rect.height / 2 ? 'drag-over-top' : 'drag-over-bottom');
  });
  container.addEventListener('drop', event => {
    if (!draggingId) return;
    const item = event.target.closest(itemSelector);
    if (!item) return;
    event.preventDefault();
    const targetId = item.dataset.rowId;
    const rect = item.getBoundingClientRect();
    const before = event.clientY < rect.top + rect.height / 2;
    const ids = [...container.querySelectorAll(itemSelector)].map(el => el.dataset.rowId);
    const fromIndex = ids.indexOf(String(draggingId));
    clearMarkers();
    const dragged = draggingId;
    draggingId = null;
    if (fromIndex < 0 || String(targetId) === String(dragged)) return;
    ids.splice(fromIndex, 1);
    let insertAt = ids.indexOf(String(targetId));
    if (insertAt < 0) insertAt = ids.length;
    else if (!before) insertAt += 1;
    ids.splice(insertAt, 0, String(dragged));
    onReorder(ids.map(Number));
  });
}

function handleSavingsTab(event) {
  const tab = event.target.closest('[data-owner]');
  if (!tab) return;
  state.savingsOwner = tab.dataset.owner === 'common' ? 'common' : Number(tab.dataset.owner);
  state.savingsType = 'all';
  renderSavings();
}

function handleSavingsType(event) {
  const chip = event.target.closest('[data-savings-type]');
  if (!chip) return;
  state.savingsType = chip.dataset.savingsType;
  renderSavings();
}

function updateSavingsTypeFields() {
  const form = $('#savingsForm');
  if (!form) return;
  const type = form.elements.account_type.value || 'Épargne';
  const isCurrent = type === CURRENT_ACCOUNT_TYPE;
  const investedField = $('#savingsInvestedField');
  const targetField = $('#savingsTargetField');
  if (investedField) investedField.hidden = isCurrent;
  if (targetField) targetField.hidden = isCurrent;
  if (isCurrent) {
    form.elements.invested.value = '';
    form.elements.target.value = '';
  }
  const balanceLabel = $('#savingsBalanceLabel');
  if (balanceLabel) balanceLabel.textContent = isCurrent ? 'Solde actuel' : 'Valeur / solde actuel';
  const operationsField = $('#savingsOperationsField');
  if (operationsField) operationsField.hidden = !isCurrent;
  if (!isCurrent && form.elements.operations_account) form.elements.operations_account.checked = false;
  const hint = $('#savingsTypeHint');
  if (hint) hint.textContent = ACCOUNT_TYPE_HINTS[type] || '';
}

function openSavings(account = null) {
  if (!account || typeof account !== 'object' || !account.id) account = null;
  state.editingSavingsId = account?.id || null;
  const form = $('#savingsForm');
  form.reset();
  $('#savingsError').textContent = '';
  const active = state.members.filter(member => member.active);
  form.elements.account_type.innerHTML = ACCOUNT_TYPES.map(type => `<option value="${escapeHtml(type)}">${escapeHtml(type)}</option>`).join('');
  form.elements.member_id.innerHTML = '<option value="common">Comptes communs</option>' + active.map(member => `<option value="${member.id}">${escapeHtml(member.name)}</option>`).join('');

  const editingOwner = account ? (account.member_id === null || account.member_id === undefined ? 'common' : Number(account.member_id)) : state.savingsOwner;
  const lockedOwner = editingOwner !== 'common' ? Number(editingOwner) : null;
  const ownerField = $('#savingsOwnerField');
  const ownerLocked = $('#savingsOwnerLocked');
  if (lockedOwner !== null) {
    const member = state.members.find(entry => entry.id === lockedOwner);
    form.elements.member_id.value = String(lockedOwner);
    if (ownerField) ownerField.hidden = true;
    if (ownerLocked) {
      ownerLocked.hidden = false;
      ownerLocked.innerHTML = `<span>Propriétaire</span><strong>${escapeHtml(member ? member.name : 'Membre')}</strong><small>Compte rattaché à ce membre du foyer</small>`;
    }
  } else {
    form.elements.member_id.value = account && account.member_id ? String(account.member_id) : 'common';
    if (ownerField) ownerField.hidden = false;
    if (ownerLocked) ownerLocked.hidden = true;
  }

  if (account) {
    form.elements.name.value = account.name || '';
    form.elements.account_type.value = account.account_type || 'Épargne';
    form.elements.bank.value = account.bank || '';
    form.elements.account_number.value = account.account_number || '';
    form.elements.status.value = account.status || 'Actif';
    form.elements.balance.value = account.balance;
    form.elements.target.value = account.target ?? '';
    form.elements.invested.value = account.invested ?? '';
    form.elements.notes.value = account.notes || '';
    form.elements.operations_account.checked = Number(account.operations_account) === 1;
  } else {
    form.elements.status.value = 'Actif';
  }
  updateSavingsTypeFields();
  $('#savingsModalTitle').textContent = account ? 'Modifier le compte' : 'Nouveau compte';
  $('#savingsSubmit').textContent = account ? 'Enregistrer les modifications' : 'Ajouter le compte';
  $('#savingsModal').showModal();
}

async function saveSavings(event) {
  event.preventDefault();
  const form = event.currentTarget;
  const ownerValue = form.elements.member_id.value;
  const accountType = form.elements.account_type.value;
  const isCurrent = accountType === CURRENT_ACCOUNT_TYPE;
  const data = {
    name: form.elements.name.value,
    account_type: accountType,
    bank: form.elements.bank.value,
    account_number: form.elements.account_number.value,
    status: form.elements.status.value,
    member_id: ownerValue === 'common' ? null : Number(ownerValue),
    balance: Number(form.elements.balance.value),
    target: isCurrent || form.elements.target.value === '' ? null : Number(form.elements.target.value),
    invested: isCurrent || form.elements.invested.value === '' ? null : Number(form.elements.invested.value),
    notes: form.elements.notes.value,
    operations_account: isCurrent && form.elements.operations_account.checked,
  };
  try {
    await api(state.editingSavingsId ? `/api/savings/${state.editingSavingsId}` : '/api/savings', {
      method: state.editingSavingsId ? 'PUT' : 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify(data),
    });
    state.savingsOwner = data.member_id === null ? 'common' : data.member_id;
    state.savingsType = 'all';
    $('#savingsModal').close();
    showToast(state.editingSavingsId ? 'Compte modifié.' : 'Compte ajouté.');
    state.editingSavingsId = null;
    await loadMembers();
  } catch (error) { $('#savingsError').textContent = error.message; }
}

function handleSavingsActions(event) {
  const reconciliationButton = event.target.closest('[data-reconciliation-open]');
  if (reconciliationButton) { openReconciliation(reconciliationButton.dataset.reconciliationOpen); return; }
  const syncButton = event.target.closest('[data-savings-sync]');
  if (syncButton) { syncSavingsBalance(syncButton.dataset.savingsSync); return; }
  const upButton = event.target.closest('[data-savings-up]');
  if (upButton) { moveSavings(upButton.dataset.savingsUp, -1); return; }
  const downButton = event.target.closest('[data-savings-down]');
  if (downButton) { moveSavings(downButton.dataset.savingsDown, 1); return; }
  const editButton = event.target.closest('[data-savings-edit]');
  if (editButton) {
    const account = state.savingsAccounts.find(entry => entry.id === Number(editButton.dataset.savingsEdit));
    if (account) openSavings(account);
    return;
  }
  const deleteButton = event.target.closest('[data-savings-delete]');
  if (!deleteButton) return;
  if (!confirm('Supprimer ce compte ? Cette action est définitive.')) return;
  api(`/api/savings/${deleteButton.dataset.savingsDelete}`, {method: 'DELETE'})
    .then(() => { showToast('Compte supprimé.'); return loadMembers(); })
    .catch(error => showToast(error.message, true));
}

async function syncSavingsBalance(id) {
  const account = state.savingsAccounts.find(entry => entry.id === Number(id));
  if (!account) return;
  const designatedCount = state.savingsAccounts.filter(entry =>
    (entry.account_type || 'Épargne') === CURRENT_ACCOUNT_TYPE && Number(entry.operations_account) === 1).length;
  if (designatedCount > 1) {
    showToast('Synchronisation grisée : plusieurs comptes portent les opérations du ménage.', true);
    return;
  }
  const period = currentPeriod();
  const monthLabel = new Intl.DateTimeFormat('fr-BE', { month: 'long', year: 'numeric' }).format(new Date(period.year, period.month - 1, 1));
  if (!window.confirm(`Synchroniser le solde de « ${account.name} » avec le solde du mois en cours (${monthLabel}) calculé dans Opérations ?\n\nSolde actuel du compte : ${money(account.balance)}\nLe solde du compte sera remplacé par le solde du mois en cours.`)) return;
  try {
    const data = await api(`/api/savings/${id}/sync-balance`, { method: 'POST' });
    showToast(`Solde synchronisé avec Opérations : ${money(data.balance)} (${monthLabel}).`);
    await loadMembers();
    await refreshDashboard();
  } catch (error) {
    showToast(error.message, true);
  }
}

function propertyOwnerIds(property) {
  if (Array.isArray(property.member_ids) && property.member_ids.length) return property.member_ids.map(Number);
  if (Array.isArray(property.owners) && property.owners.length) return property.owners.map(owner => Number(owner.id));
  if (property.member_id !== null && property.member_id !== undefined) return [Number(property.member_id)];
  return [];
}

function handlePropertyMemberFilter(event) {
  const chip = event.target.closest('[data-property-member]');
  if (!chip) return;
  state.propertyMember = chip.dataset.propertyMember;
  renderProperties();
}

function renderProperties() {
  const properties = state.properties || [];
  const totalCurrent = properties.reduce((sum, property) => sum + Number(property.current_value || 0), 0);
  const totalPurchase = properties.reduce((sum, property) => sum + Number(property.purchase_value || 0), 0);
  const totalGain = totalCurrent - totalPurchase;
  const totalGainPct = totalPurchase > 0 ? totalGain / totalPurchase * 100 : null;

  $('#propertyTotalCurrent').textContent = money(totalCurrent);
  $('#propertyTotalCurrentSub').textContent = `${properties.length} bien${properties.length === 1 ? '' : 's'}`;
  $('#propertyTotalPurchase').textContent = money(totalPurchase);
  const gainEl = $('#propertyTotalGain');
  gainEl.textContent = `${totalGain > 0 ? '+' : ''}${money(totalGain)}`;
  gainEl.classList.remove('positive', 'negative', 'neutral');
  gainEl.classList.add(totalGain > 0 ? 'positive' : totalGain < 0 ? 'negative' : 'neutral');
  $('#propertyTotalGainSub').textContent = totalGainPct === null ? '—' : `${totalGainPct > 0 ? '+' : ''}${Math.round(totalGainPct)} % vs valeur d’achat`;

  const today = new Date().toISOString().slice(0, 10);
  const loans = properties.filter(property => Boolean(property.has_loan));
  const activeLoans = loans.filter(property => !property.loan_end || property.loan_end >= today);
  $('#propertyLoanCount').textContent = String(activeLoans.length);
  if (activeLoans.length) {
    const ended = loans.length - activeLoans.length;
    $('#propertyLoanSub').textContent = `${activeLoans.length} en cours${ended ? ` · ${ended} terminé${ended === 1 ? '' : 's'}` : ''}`;
  } else {
    $('#propertyLoanSub').textContent = loans.length ? `${loans.length} terminé${loans.length === 1 ? '' : 's'}` : 'Aucun emprunt en cours';
  }

  const membersWithProperties = state.members.filter(member => member.active && properties.some(property => propertyOwnerIds(property).includes(member.id)));
  if (state.propertyMember !== 'all' && !membersWithProperties.some(member => String(member.id) === String(state.propertyMember))) state.propertyMember = 'all';
  const chips = [
    `<button type="button" class="property-member-chip ${state.propertyMember === 'all' ? 'active' : ''}" data-property-member="all">Tous les membres<i>${properties.length}</i></button>`,
    ...membersWithProperties.map(member => `<button type="button" class="property-member-chip ${String(state.propertyMember) === String(member.id) ? 'active' : ''}" data-property-member="${member.id}">${escapeHtml(member.name)}<i>${properties.filter(property => propertyOwnerIds(property).includes(member.id)).length}</i></button>`),
  ];
  $('#propertyMemberFilters').innerHTML = chips.join('');
  $('#propertyMemberFilters').hidden = properties.length === 0;

  const visible = state.propertyMember === 'all' ? properties : properties.filter(property => propertyOwnerIds(property).includes(Number(state.propertyMember)));
  renderPropertyFinance(visible);
  $('#propertyEmpty').hidden = visible.length > 0;
  $('#propertyEmptyText').textContent = properties.length === 0
    ? 'Ajoutez un bien et rattachez-le à un ou plusieurs membres du foyer propriétaires.'
    : 'Aucun bien pour ce membre.';
  // La résidence du ménage (occupation « Résidence principale ») est mise en avant
  // en tête de l’écran, séparément des groupes par propriétaire.
  const isResidence = property => property.occupancy === 'Résidence principale';
  const residences = visible.filter(isResidence);
  const others = visible.filter(property => !isResidence(property));
  const residenceSection = $('#propertyResidence');
  if (residenceSection) {
    residenceSection.hidden = residences.length === 0;
    const residenceGrid = $('#propertyResidenceGrid');
    if (residenceGrid) residenceGrid.innerHTML = residences.map(propertyCardHtml).join('');
  }
  if (!visible.length) { $('#propertyGroups').innerHTML = ''; return; }

  const groups = new Map();
  others.forEach(property => {
    const ids = propertyOwnerIds(property).slice().sort((a, b) => a - b);
    const key = ids.length ? ids.join('-') : 'none';
    if (!groups.has(key)) groups.set(key, []);
    groups.get(key).push(property);
  });
  const groupMembers = items => {
    const ids = propertyOwnerIds(items[0]);
    const found = ids.map(id => state.members.find(entry => entry.id === id)).filter(Boolean);
    if (found.length) return found;
    return Array.isArray(items[0].owners) ? items[0].owners : [];
  };
  const ordered = [...groups.entries()].sort((a, b) => {
    const nameA = groupMembers(a[1]).map(owner => owner.name).join(' ');
    const nameB = groupMembers(b[1]).map(owner => owner.name).join(' ');
    return nameA.localeCompare(nameB, 'fr');
  });
  $('#propertyGroups').innerHTML = ordered.map(([groupKey, items]) => {
    const members = groupMembers(items);
    const names = members.length ? members.map(owner => owner.name) : [items[0].member_name || 'Sans propriétaire'];
    const groupName = names.join(' & ');
    const relationships = [...new Set(members.map(owner => owner.relationship).filter(Boolean))];
    const dependents = members.filter(owner => owner.dependent).length;
    const groupCurrent = items.reduce((sum, property) => sum + Number(property.current_value || 0), 0);
    const groupPurchase = items.reduce((sum, property) => sum + Number(property.purchase_value || 0), 0);
    const groupGain = groupCurrent - groupPurchase;
    const meta = [
      members.length > 1 ? `${members.length} propriétaires` : '',
      relationships.join(', '),
      dependents ? `${dependents} à charge` : '',
    ].filter(Boolean).join(' · ');
    const avatar = names.map(name => (name || '?').slice(0, 1).toLocaleUpperCase('fr')).join('').slice(0, 2);
    return `<section class="property-group">
      <div class="property-group-head">
        <span class="member-avatar ${members.length > 1 ? 'shared' : ''}">${escapeHtml(avatar)}</span>
        <div class="property-group-title"><strong>${escapeHtml(groupName)}</strong><span>${items.length} bien${items.length === 1 ? '' : 's'}${meta ? ` · ${escapeHtml(meta)}` : ''}</span></div>
        <div class="property-group-totals"><span>Valeur actuelle</span><strong>${money(groupCurrent)}</strong><em class="${groupGain > 0 ? 'positive' : groupGain < 0 ? 'negative' : 'neutral'}">${groupGain > 0 ? '+' : ''}${money(groupGain)}</em></div>
      </div>
      <div class="property-grid">${items.map(propertyCardHtml).join('')}</div>
    </section>`;
  }).join('');
}

function propertyOwnerNames(property) {
  const owners = Array.isArray(property.owners) ? property.owners.map(owner => owner.name).filter(Boolean) : [];
  if (owners.length) return owners.join(' & ');
  return property.member_name || '';
}

function renderPropertyFinance(properties) {
  const section = $('#propertyFinance');
  const grid = $('#propertyFinanceGrid');
  const badge = $('#propertyFinanceBadge');
  const balance = $('#propertyFinanceBalance');
  if (!section || !grid) return;
  if (!properties.length) {
    section.hidden = true;
    grid.innerHTML = '';
    if (badge) badge.textContent = '—';
    if (balance) { balance.hidden = true; balance.textContent = ''; }
    return;
  }
  const today = new Date().toISOString().slice(0, 10);
  const loans = properties.filter(property => Boolean(property.has_loan));
  const activeLoans = loans.filter(property => !property.loan_end || property.loan_end >= today);
  const endedLoans = loans.filter(property => property.loan_end && property.loan_end < today);
  const rentals = properties.filter(property => property.occupancy === 'En location');

  const loanItemHtml = (property, active) => {
    const monthly = Number(property.loan_monthly || 0);
    const amount = Number(property.loan_amount || 0);
    const owner = propertyOwnerNames(property);
    const period = `${property.loan_start ? fmtDate(property.loan_start) : '—'} → ${property.loan_end ? fmtDate(property.loan_end) : '—'}`;
    return `<div class="finance-item ${active ? 'active' : 'ended'}">
      <div class="finance-item-main">
        <strong>${escapeHtml(property.name)}</strong>
        <small>${escapeHtml(property.property_type || 'Bien')}${owner ? ` · ${escapeHtml(owner)}` : ''}</small>
        <small>${escapeHtml(period)}</small>
      </div>
      <div class="finance-item-amounts">
        ${monthly > 0 ? `<b>${money(monthly)} <em>/ mois</em></b>` : '<span class="finance-missing">Mensualité non renseignée</span>'}
        ${amount > 0 ? `<span>Emprunté ${money(amount)}</span>` : ''}
        <span class="finance-status ${active ? 'active' : 'ended'}">${active ? 'En cours' : 'Terminé'}</span>
      </div>
    </div>`;
  };

  const loanItems = [
    ...activeLoans.map(property => loanItemHtml(property, true)),
    ...endedLoans.map(property => loanItemHtml(property, false)),
  ];
  const activeMonthly = activeLoans.reduce((sum, property) => sum + Number(property.loan_monthly || 0), 0);
  const activeBorrowed = activeLoans.reduce((sum, property) => sum + Number(property.loan_amount || 0), 0);

  const loanColumn = `<div class="finance-col loans">
    <div class="finance-col-head">
      <span class="finance-col-icon">🏦</span>
      <div><strong>Emprunts</strong><span>${loans.length ? `${activeLoans.length} en cours${endedLoans.length ? ` · ${endedLoans.length} terminé${endedLoans.length === 1 ? '' : 's'}` : ''}` : 'Aucun emprunt enregistré'}</span></div>
    </div>
    <div class="finance-totals">
      <div><span>Mensualités en cours</span><strong>${activeMonthly > 0 ? `${money(activeMonthly)}<em>/ mois</em>` : '—'}</strong><small>${activeMonthly > 0 ? `${money(activeMonthly * 12)} / an` : 'à renseigner'}</small></div>
      <div><span>Capital emprunté (en cours)</span><strong>${activeBorrowed > 0 ? money(activeBorrowed) : '—'}</strong><small>montant initial des emprunts actifs</small></div>
    </div>
    <div class="finance-list">${loanItems.length ? loanItems.join('') : '<p class="finance-empty">Aucun emprunt contracté pour ces biens.</p>'}</div>
  </div>`;

  const rentItemHtml = property => {
    const rent = Number(property.rent_amount || 0);
    const isApartment = property.property_type === 'Appartement';
    const charges = isApartment ? Number(property.rent_charges || 0) : 0;
    const owner = propertyOwnerNames(property);
    const meta = [property.property_type, property.lease_type, owner].filter(Boolean).map(value => escapeHtml(value)).join(' · ');
    let chargeLine = '';
    if (isApartment) {
      chargeLine = charges > 0
        ? `<span class="finance-charge">+ ${money(charges)} <em>de charges → syndic</em></span>`
        : '<span class="finance-missing">Charges locatives non renseignées</span>';
    }
    return `<div class="finance-item rental">
      <div class="finance-item-main">
        <strong>${escapeHtml(property.name)}</strong>
        <small>${meta}</small>
      </div>
      <div class="finance-item-amounts">
        <b>${money(rent)} <em>/ mois</em></b>
        ${chargeLine}
        ${charges > 0 ? `<span class="finance-collected">Encaissé ${money(rent + charges)} <em>/ mois</em></span>` : ''}
      </div>
    </div>`;
  };

  const rentMonthly = rentals.reduce((sum, property) => sum + Number(property.rent_amount || 0), 0);
  const chargesMonthly = rentals.reduce((sum, property) => sum + (property.property_type === 'Appartement' ? Number(property.rent_charges || 0) : 0), 0);
  const collectedMonthly = rentMonthly + chargesMonthly;
  const syndicNote = chargesMonthly > 0
    ? `<p class="finance-syndic-note"><span>🏛</span><span><strong>Charges locatives ventilées : ${money(chargesMonthly)} / mois</strong> — encaissées auprès des locataires et à remettre au syndic. Elles ne sont pas comptées dans vos loyers : votre revenu locatif est de ${money(rentMonthly)} / mois (${money(rentMonthly * 12)} / an).</span></p>`
    : '';

  const rentColumn = `<div class="finance-col rents">
    <div class="finance-col-head">
      <span class="finance-col-icon">🔑</span>
      <div><strong>Rentrées locatives</strong><span>${rentals.length ? `${rentals.length} bien${rentals.length === 1 ? '' : 's'} loué${rentals.length === 1 ? '' : 's'}` : 'Aucune location enregistrée'}</span></div>
    </div>
    <div class="finance-totals">
      <div><span>Loyers (revenu)</span><strong>${money(rentMonthly)}<em>/ mois</em></strong><small>${money(rentMonthly * 12)} / an</small></div>
      <div><span>Charges → syndic</span><strong class="syndic">${money(chargesMonthly)}<em>/ mois</em></strong><small>à remettre, hors revenu</small></div>
      <div><span>Total encaissé</span><strong>${money(collectedMonthly)}<em>/ mois</em></strong><small>loyers + charges</small></div>
    </div>
    <div class="finance-list">${rentals.length ? rentals.map(rentItemHtml).join('') : '<p class="finance-empty">Aucune location enregistrée pour ces biens.</p>'}</div>
    ${syndicNote}
  </div>`;

  if (badge) badge.textContent = `${activeLoans.length} emprunt${activeLoans.length === 1 ? '' : 's'} en cours · ${rentals.length} location${rentals.length === 1 ? '' : 's'}`;
  if (balance) {
    if (activeMonthly > 0 || rentMonthly > 0) {
      const monthlyBalance = rentMonthly - activeMonthly;
      const positive = monthlyBalance >= 0;
      balance.hidden = false;
      balance.className = `finance-balance ${positive ? 'positive' : 'negative'}`;
      balance.innerHTML = `<span>Écart mensuel (loyers − mensualités)</span><strong>${positive ? '+' : '−'}${money(Math.abs(monthlyBalance))} <em>/ mois</em></strong><small>${money(rentMonthly * 12)} de loyers − ${money(activeMonthly * 12)} de mensualités par an · hors charges remises au syndic et fiscalité</small>`;
    } else {
      balance.hidden = true;
      balance.textContent = '';
    }
  }
  grid.innerHTML = loanColumn + rentColumn;
  section.hidden = false;
}

function adviceClass(advice) {
  if (advice === 'Plutôt garder') return 'keep';
  if (advice === 'Envisager la vente') return 'sell';
  return 'watch';
}

function trendClass(value) {
  if (value === null || value === undefined || value === '' || Number.isNaN(Number(value))) return 'flat';
  const number = Number(value);
  return number > 0.05 ? 'up' : number < -0.05 ? 'down' : 'flat';
}

function trendArrow(value) {
  const kind = trendClass(value);
  return kind === 'up' ? '↗' : kind === 'down' ? '↘' : '→';
}

function formatPct(value) {
  if (value === null || value === undefined || value === '' || Number.isNaN(Number(value))) return '—';
  const number = Number(value);
  return `${number > 0 ? '+' : ''}${numberFmt(number, 1)} %`;
}

function formatEstimateDate(value) {
  if (!value) return '';
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return '';
  return new Intl.DateTimeFormat('fr-BE', {day: '2-digit', month: 'short', year: 'numeric'}).format(date);
}

function propertyCardHtml(property) {
  const purchase = Number(property.purchase_value || 0);
  const current = Number(property.current_value || 0);
  const gain = current - purchase;
  const gainPct = purchase > 0 ? gain / purchase * 100 : null;
  const today = new Date().toISOString().slice(0, 10);
  const loanActive = Boolean(property.has_loan) && (!property.loan_end || property.loan_end >= today);
  const originClass = property.origin === 'Héritage/Succession' ? 'inheritance' : 'purchase';
  const stateClass = ({ 'Excellent': 'excellent', 'Bon': 'good', 'À rafraîchir': 'refresh', 'À rénover': 'renovate', 'En travaux': 'works', 'Autre': 'other' })[property.state] || 'other';
  const loanMonthly = Number(property.loan_monthly || 0);
  const loanAmount = Number(property.loan_amount || 0);
  const loanDetails = [
    `${property.loan_start ? fmtDate(property.loan_start) : '—'} → ${property.loan_end ? fmtDate(property.loan_end) : '—'}`,
    loanMonthly > 0 ? `${money(loanMonthly)} / mois` : '',
    loanAmount > 0 ? `Emprunté ${money(loanAmount)}` : '',
  ].filter(Boolean).join(' · ');
  const loanBlock = property.has_loan
    ? `<div class="property-loan ${loanActive ? 'active' : 'ended'}"><span class="property-loan-icon">🏦</span><div><strong>Emprunt ${loanActive ? 'en cours' : 'terminé'}</strong><small>${escapeHtml(loanDetails)}</small></div></div>`
    : `<div class="property-loan none"><span class="property-loan-icon">✓</span><div><strong>Sans emprunt</strong><small>Bien financé sans crédit</small></div></div>`;

  const specs = [];
  if (property.property_type === 'Terrain') {
    if (property.surface_m2) specs.push(`${numberFmt(property.surface_m2, 2)} m² de terrain`);
    const dimensions = [property.land_length, property.land_width, property.land_depth].filter(value => value !== null && value !== undefined && value !== '');
    if (dimensions.length) specs.push(`Dimensions ${dimensions.map(value => numberFmt(value, 2)).join(' × ')} m`);
    if (property.land_status) specs.push(property.land_status === 'À bâtir' ? 'Terrain à bâtir' : `Terrain : ${escapeHtml(property.land_status)}`);
  } else {
    if (property.surface_m2) specs.push(`${numberFmt(property.surface_m2, 2)} m²`);
    if (property.bedrooms) specs.push(`🛏 ${numberFmt(property.bedrooms)} chambre${Number(property.bedrooms) > 1 ? 's' : ''}`);
    if (property.standing) specs.push(`Statut ${escapeHtml(property.standing.toLowerCase())}`);
    if (property.facades) specs.push(`${escapeHtml(property.facades)} façade${Number(property.facades) > 1 ? 's' : ''}`);
    if (property.floor_number) specs.push(`Étage ${escapeHtml(property.floor_number)}`);
    if (property.land_area_m2) specs.push(`Terrain ${numberFmt(property.land_area_m2, 2)} m²`);
    if (property.peb) specs.push(`PEB ${escapeHtml(property.peb)}`);
    if (property.equipped_kitchen) specs.push('🍳 Cuisine équipée');
    if (property.solar_panels) specs.push('☀ Photovoltaïque');
    if (property.garage || property.garage_area_m2) specs.push(`🚗 Garage${property.garage_area_m2 ? ` ${numberFmt(property.garage_area_m2, 2)} m²` : ''}`);
    if (property.pool) specs.push(`🏊 Piscine${property.pool_type ? ` ${escapeHtml(property.pool_type.toLowerCase())}` : ''}`);
    if (property.cellar || property.cellar_area_m2) specs.push(`🍷 Cave${property.cellar_area_m2 ? ` ${numberFmt(property.cellar_area_m2, 2)} m²` : ''}`);
    if (property.parking_area_m2) specs.push(`🅿 Parking ${numberFmt(property.parking_area_m2, 2)} m²`);
    if (property.annexes) specs.push(`Annexes : ${escapeHtml(property.annexes)}`);
    if (Array.isArray(property.energy_sources) && property.energy_sources.length) {
      specs.push(`⚡ ${property.energy_sources.map(source => escapeHtml(source)).join(' · ')}`);
    }
  }
  if (property.cadastral_income !== null && property.cadastral_income !== undefined && property.cadastral_income !== '') {
    specs.push(`RC ${moneyRound(property.cadastral_income)}`);
  }
  const specsHtml = specs.length ? `<div class="property-specs">${specs.map(spec => `<span class="property-spec">${spec}</span>`).join('')}</div>` : '';

  const locationBits = [];
  if (property.address) locationBits.push(`📍 ${escapeHtml(property.address)}`);
  else if (property.commune_name) locationBits.push(`📍 ${escapeHtml(property.commune_name)}`);
  if (property.commune_name && property.address && !String(property.address).toLocaleLowerCase('fr').includes(String(property.commune_name).toLocaleLowerCase('fr'))) {
    locationBits.push(escapeHtml(property.commune_name));
  }
  if (property.nis_code) locationBits.push(`NIS ${escapeHtml(property.nis_code)}`);
  if (property.latitude && property.longitude) locationBits.push(`GPS ${Number(property.latitude).toFixed(4)}, ${Number(property.longitude).toFixed(4)}`);
  const locationLine = locationBits.length ? `<p class="property-address">${locationBits.join(' · ')}</p>` : '';
  const owners = Array.isArray(property.owners) ? property.owners : [];
  const ownerLabel = owner => `${escapeHtml(owner.name)}${owner.share_pct !== null && owner.share_pct !== undefined ? ` (${numberFmt(owner.share_pct, 2)} %${owner.right_type ? `, ${escapeHtml(owner.right_type.toLowerCase())}` : ''})` : (owner.right_type ? ` (${escapeHtml(owner.right_type.toLowerCase())})` : '')}`;
  const ownersLine = owners.length
    ? `<p class="property-owners">👥 ${owners.map(ownerLabel).join(' & ')}${property.owners_share?.warning ? ` <small>${escapeHtml(property.owners_share.warning)}</small>` : ''}</p>`
    : '';
  const detail = property.detail || {};
  const detailLines = [];
  const cad = detail.cadastre || {};
  if (cad.capakey || cad.parcel_number) {
    detailLines.push(`Cadastre : ${[cad.division, cad.section ? `section ${cad.section}` : '', cad.parcel_number ? `parcelle ${cad.parcel_number}${cad.exponent || ''}` : '', cad.capakey ? `CAPAKey ${cad.capakey}` : '', cad.cadastral_area_m2 ? `${numberFmt(cad.cadastral_area_m2, 2)} m² cadastraux` : ''].filter(Boolean).map(escapeHtml).join(' · ')}${cad.checked_at ? ` (vérifié le ${escapeHtml(cad.checked_at)}${cad.source ? `, ${escapeHtml(cad.source)}` : ''})` : ''}`);
  }
  const zones = detail.urbanisme?.zones || [];
  if (zones.length) {
    detailLines.push(`Plan de secteur consigné : ${zones.map(zone => `${escapeHtml(zone.kind)}${zone.pct !== null && zone.pct !== undefined ? ` ${numberFmt(zone.pct, 1)} %` : ''}${zone.area_m2 ? ` (${numberFmt(zone.area_m2, 0)} m²)` : ''}`).join(' · ')}${detail.urbanisme.checked_at ? ` — vérifié le ${escapeHtml(detail.urbanisme.checked_at)}${detail.urbanisme.source ? `, ${escapeHtml(detail.urbanisme.source)}` : ''}` : ''}`);
  }
  const ter = detail.terrain || {};
  if (ter.buildable_pct !== null && ter.buildable_pct !== undefined) {
    detailLines.push(`Part constructible estimée : ${numberFmt(ter.buildable_pct, 1)} %${ter.buildable_area_m2 ? ` (${numberFmt(ter.buildable_area_m2, 0)} m²)` : ''}${ter.reserved_parcel ? ` — réservée : ${escapeHtml(ter.reserved_parcel)}` : ''} (à confirmer auprès de la commune / du notaire)`);
  }
  if (ter.green_area_m2) {
    detailLines.push(`Part verte/agricole : ${numberFmt(ter.green_area_m2, 0)} m²${ter.green_pct ? ` (${numberFmt(ter.green_pct, 1)} %)` : ''}${ter.green_use ? ` — ${escapeHtml(ter.green_use)}` : ''}`);
  }
  const floodLabels = {aucun: 'hors zone inondable (consigné)', faible: 'aléa faible', moyen: 'aléa moyen', eleve: 'aléa élevé', inconnu: 'inconnu'};
  if (detail.urbanisme && (detail.urbanisme.flood_level !== 'inconnu' || detail.urbanisme.flood_checked_at)) {
    detailLines.push(`Zone inondable : ${escapeHtml(floodLabels[detail.urbanisme.flood_level] || 'inconnu')}${detail.urbanisme.flood_source ? ` (${escapeHtml(detail.urbanisme.flood_source)}${detail.urbanisme.flood_checked_at ? `, ${escapeHtml(detail.urbanisme.flood_checked_at)}` : ''})` : ''}`);
  }
  const connLabels = {raccorde: 'raccordé', raccordable_rue: 'raccordable à rue', raccordable_extension: 'raccordable avec extension', non_raccordable: 'non raccordable', inconnu: 'inconnu', non_applicable: 'non applicable'};
  const connNames = {eau: 'Eau', egouttage: 'Égouttage', electricite: 'Électricité', gaz: 'Gaz', telecom: 'Télécom', voirie: 'Voirie'};
  const connections = detail.raccordements || {};
  const knownConnections = Object.entries(connections).filter(([, conn]) => conn.state && conn.state !== 'inconnu');
  if (knownConnections.length) {
    detailLines.push(`Raccordements : ${knownConnections.map(([kind, conn]) => `${connNames[kind] || kind} ${connLabels[conn.state] || conn.state}${conn.distance_m ? ` (${numberFmt(conn.distance_m, 0)} m)` : ''}`).join(' · ')}`);
  }
  if (detail.actes?.farm_lease && detail.actes.farm_lease !== 'inconnu') {
    detailLines.push(`Bail à ferme : ${detail.actes.farm_lease === 'oui' ? `oui${detail.actes.farm_lease_occupant ? ` (${escapeHtml(detail.actes.farm_lease_occupant)})` : ''}${detail.actes.farm_lease_end ? `, échéance ${escapeHtml(detail.actes.farm_lease_end)}` : ''}` : 'non (consigné)'}`);
  }
  if (property.copro_shares_num && property.copro_shares_den) {
    detailLines.push(`Copropriété : ${numberFmt(property.copro_shares_num, 0)}/${numberFmt(property.copro_shares_den, 0)} quotes-parts${property.syndic_name ? ` · syndic ${escapeHtml(property.syndic_name)}` : ''}${property.copro_reserve_fund !== null && property.copro_reserve_fund !== undefined ? ` · fonds de réserve ${money(property.copro_reserve_fund)}` : ''}`);
  }
  if (property.peb && property.peb_date) {
    detailLines.push(`PEB ${escapeHtml(property.peb)}${property.peb_value_kwh ? ` (${numberFmt(property.peb_value_kwh, 0)} kWh/m²/an)` : ''} du ${escapeHtml(property.peb_date)}${property.peb_expiry ? `, échéance ${escapeHtml(property.peb_expiry)}` : ''}`);
  }
  if (property.heating_type || property.roof_year) {
    detailLines.push(`Technique : ${[property.heating_type ? `chauffage ${escapeHtml(property.heating_type.toLowerCase())}${property.heating_year ? ` (${property.heating_year})` : ''}` : '', property.roof_year ? `toiture ${property.roof_year}${property.roof_material ? ` (${escapeHtml(property.roof_material.toLowerCase())})` : ''}` : ''].filter(Boolean).join(' · ')}`);
  }
  if (property.documents_count) {
    detailLines.push(`Registre documents : ${property.documents_count} document${property.documents_count > 1 ? 's' : ''} référencé${property.documents_count > 1 ? 's' : ''} (aucun fichier hébergé)`);
  }
  const detailHtml = detailLines.length
    ? `<ul class="property-detail-lines">${detailLines.map(line => `<li>${line}</li>`).join('')}</ul>` : '';
  const completeness = property.completeness;
  const completenessHtml = completeness ? `<div class="property-completeness">
      <div class="property-completeness-bar" role="progressbar" aria-valuenow="${completeness.pct}" aria-valuemin="0" aria-valuemax="100" aria-label="Complétude de la fiche"><i style="width:${completeness.pct}%"></i></div>
      <small>${escapeHtml(completeness.label)}</small>
    </div>` : '';
  const explanation = property.value_explanation || {};
  const explainHtml = `<details class="property-explain"><summary>D’où vient cette valeur ?</summary>
      <ul class="property-detail-lines">
        <li>Valeur actuelle : ${money(property.current_value || 0)}${explanation.current_value_date ? ` au ${escapeHtml(explanation.current_value_date)}` : ' (date non consignée)'} — source : ${escapeHtml(explanation.current_value_source || 'non précisée')}</li>
        <li>Valeur d’origine (${escapeHtml(property.origin || '')}${property.purchase_year ? ` ${property.purchase_year}` : ''}) : ${money(property.purchase_value || 0)}${explanation.succession_value ? ` · valeur de succession : ${money(explanation.succession_value)}` : ''}</li>
        ${(explanation.terrain_parts || []).map(part => `<li>${escapeHtml(part.label)} : ${escapeHtml(part.formula)} = ${money(part.amount)}</li>`).join('')}
        ${explanation.market_estimate ? `<li>Estimation Statbel indicative : ${moneyRound(explanation.market_estimate)}</li>` : ''}
        <li>${escapeHtml(property.disclaimer || '')}</li>
      </ul></details>`;
  const itineraryHtml = property.itinerary_url
    ? `<p class="property-address"><a href="${escapeHtml(property.itinerary_url)}" target="_blank" rel="noopener">Itinéraire vers ce bien</a>${property.geo_source ? ` · localisation ${escapeHtml(property.geo_source)}${property.geo_checked_at ? ` le ${escapeHtml(property.geo_checked_at)}` : ''}` : ''}</p>` : '';

  let occupancyBlock = '';
  if (property.occupancy) {
    const rental = property.occupancy === 'En location';
    const rentCharges = rental && property.property_type === 'Appartement' ? Number(property.rent_charges || 0) : 0;
    const sub = rental
      ? (property.rent_amount
          ? `${money(property.rent_amount)} / mois${rentCharges > 0 ? ` + ${money(rentCharges)} de charges locatives (à remettre au syndic)` : ''}${property.rent_account ? ` · Compte ${escapeHtml(property.rent_account)}` : ''}`
          : 'Loyer non renseigné')
      : property.occupancy === 'Résidence principale'
        ? 'Occupé par le propriétaire'
        : property.occupancy === 'Seconde résidence' ? 'Résidence secondaire du propriétaire' : 'Occupation du bien';
    occupancyBlock = `<div class="property-occupancy ${rental ? 'rental' : 'owner'}"><span class="property-occupancy-icon">${rental ? '🔑' : '🏠'}</span><div><strong>${escapeHtml(property.occupancy)}${rental && property.lease_type ? ` · ${escapeHtml(property.lease_type)}` : ''}</strong><small>${escapeHtml(sub)}</small></div></div>`;
  }

  let marketBlock = '';
  const market = property.market;
  if (market && market.estimate_value) {
    const oneYear = market.market_change_1y;
    const fiveYears = market.market_change_5y;
    const details = Array.isArray(market.market_advice_detail) ? market.market_advice_detail.slice(0, 2) : [];
    marketBlock = `<div class="property-market">
      <div class="property-market-head">
        <div><span>Estimation de marché</span><strong>${moneyRound(market.estimate_value)}</strong>${market.estimate_low && market.estimate_high ? `<small>Fourchette ${moneyRound(market.estimate_low)} – ${moneyRound(market.estimate_high)}</small>` : ''}</div>
        <span class="market-advice ${adviceClass(market.market_advice)}">${escapeHtml(market.market_advice || 'Indicatif')}</span>
      </div>
      <div class="property-market-meta">
        <span class="market-trend ${trendClass(oneYear)}">${trendArrow(oneYear)} ${formatPct(oneYear)} sur 1 an</span>
        <span class="market-trend ${trendClass(fiveYears)}">${trendArrow(fiveYears)} ${formatPct(fiveYears)} sur 5 ans</span>
        <span>${escapeHtml(String(market.market_year || ''))}${market.type_libelle ? ` · ${escapeHtml(market.type_libelle)}` : ''}</span>
      </div>
      ${details.length ? `<ul class="property-market-details">${details.map(item => `<li>${escapeHtml(item)}</li>`).join('')}</ul>` : ''}
      ${market.market_note ? `<p class="property-market-note">${escapeHtml(market.market_note)}</p>` : ''}
      <p class="property-market-foot">${escapeHtml(market.market_scope_label || '')}${market.market_fetched_at ? ` · estimé le ${escapeHtml(formatEstimateDate(market.market_fetched_at))}` : ''}</p>
    </div>`;
  }

  const rentalManageButton = property.occupancy === 'En location'
    ? `<button type="button" class="property-rental-button" data-rental-manage="${property.id}"><span>🔑</span><span>Gestion location${property.current_tenant ? ` · ${escapeHtml(property.current_tenant.full_name)}` : ''}</span></button>`
    : '';

  return `<article class="property-card">
    <div class="property-card-top">
      <span class="property-card-icon">⌂</span>
      <div class="property-card-title">
        <strong>${escapeHtml(property.name)}</strong>
        <div class="property-tags">
          <span class="property-tag type">${escapeHtml(property.property_type)}</span>
          <span class="property-tag origin ${originClass}">${escapeHtml(property.origin)}</span>
          <span class="property-tag state ${stateClass}">${escapeHtml(property.state)}</span>
        </div>
      </div>
      <div class="member-actions">
        <button type="button" class="row-edit" data-property-edit="${property.id}" aria-label="Modifier ${escapeHtml(property.name)}" title="Modifier">✎</button>
        <button type="button" class="row-delete" data-property-delete="${property.id}" aria-label="Supprimer ${escapeHtml(property.name)}" title="Supprimer">×</button>
      </div>
    </div>
    ${locationLine}
    ${itineraryHtml}
    ${ownersLine}
    ${specsHtml}
    ${detailHtml}
    ${completenessHtml}
    <div class="property-values">
      <div><span>Valeur d’achat${property.purchase_year ? ` (${escapeHtml(String(property.purchase_year))})` : ''}</span><strong>${money(purchase)}</strong></div>
      <div><span>Valeur actuelle</span><strong>${money(current)}</strong></div>
      <div class="property-gain ${gain > 0 ? 'positive' : gain < 0 ? 'negative' : 'neutral'}"><span>Plus-value</span><strong>${gain > 0 ? '+' : ''}${money(gain)}${gainPct !== null ? ` (${gainPct > 0 ? '+' : ''}${Math.round(gainPct)} %)` : ''}</strong></div>
    </div>
    ${occupancyBlock}
    ${rentalManageButton}
    ${loanBlock}
    ${marketBlock}
    ${explainHtml}
    ${property.notes ? `<p class="property-notes">${escapeHtml(property.notes)}</p>` : ''}
  </article>`;
}

async function loadProperties() {
  const [members, properties] = await Promise.all([api('/api/members'), api('/api/properties')]);
  state.members = members;
  state.properties = properties;
  renderProperties();
  loadNetWorth();
}

async function loadNetWorth() {
  const grid = $('#netWorthGrid');
  if (!grid) return;
  try {
    const data = await api('/api/patrimoine/net-worth');
    state.netWorth = data;
    grid.innerHTML = `
      <div class="net-worth-cell"><span>Biens (valeur actuelle)</span><strong>${money(data.properties_value)}</strong></div>
      <div class="net-worth-cell"><span>Comptes actifs</span><strong>${money(data.accounts_value)}</strong></div>
      <div class="net-worth-cell"><span>Emprunts (capital restant dû)</span><strong>− ${money(data.loans_remaining)}</strong></div>
      <div class="net-worth-cell total"><span>Actif net au ${escapeHtml(data.date)}</span><strong>${money(data.net_worth)}</strong></div>`;
    const explain = $('#netWorthExplain');
    if (explain) {
      explain.textContent = `Formule : ${data.formula}. ${data.limits}`
        + (data.undated_properties?.length
            ? ` Valeur sans date consignée : ${data.undated_properties.join(', ')}.` : '');
    }
    const history = $('#netWorthHistory');
    if (history) {
      history.innerHTML = (data.history || []).map(snap =>
        `<span>${escapeHtml(snap.snapshot_date)} : <strong>${money(snap.net_worth)}</strong></span>`).join('')
        || '<span>Aucun instantané historisé pour le moment.</span>';
    }
    const snapshotButton = $('#netWorthSnapshot');
    if (snapshotButton) snapshotButton.disabled = Boolean(state.readOnly);
  } catch (error) {
    grid.innerHTML = `<p class="form-hint">Actif net indisponible : ${escapeHtml(error.message)}</p>`;
  }
}

async function snapshotNetWorth(replace = false) {
  try {
    await api('/api/patrimoine/net-worth/snapshots', {
      method: 'POST', headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({replace}),
    });
    showToast('Actif net du jour historisé.');
    loadNetWorth();
  } catch (error) {
    if (error.status === 409 && confirm(`${error.message} Remplacer l’instantané du jour ?`)) {
      snapshotNetWorth(true);
      return;
    }
    showToast(error.message, true);
  }
}

async function loadPropertyDocuments(propertyId) {
  const list = $('#propertyDocumentsList');
  const valuationsBox = $('#propertyValuations');
  if (!list) return;
  if (!propertyId) {
    list.innerHTML = '<p class="form-hint">Enregistrez d’abord le bien pour tenir son registre de documents.</p>';
    if (valuationsBox) valuationsBox.innerHTML = '';
    return;
  }
  try {
    const detail = await api(`/api/properties/${propertyId}`);
    const documents = detail.documents || [];
    list.innerHTML = documents.length ? documents.map(doc => `
      <div class="document-row">
        <div><strong>${escapeHtml(doc.doc_type)}</strong>${doc.title ? ` — ${escapeHtml(doc.title)}` : ''}
          <small>${[doc.reference, doc.location, doc.doc_date ? `du ${doc.doc_date}` : '',
            doc.expiry_date ? `échéance ${doc.expiry_date}` : '',
            doc.informed_person ? `informé : ${doc.informed_person}` : '']
            .filter(Boolean).map(escapeHtml).join(' · ')}</small>
          ${doc.summary ? `<small>${escapeHtml(doc.summary)}</small>` : ''}</div>
        <button type="button" class="row-delete" data-property-document-delete="${doc.id}" aria-label="Retirer du registre" title="Retirer du registre">×</button>
      </div>`).join('')
      : '<p class="form-hint">Aucun document au registre pour ce bien.</p>';
    list.querySelectorAll('[data-property-document-delete]').forEach(button => {
      button.addEventListener('click', async () => {
        if (!confirm('Retirer ce document du registre ? Le fichier lui-même n’est pas touché.')) return;
        try {
          await api(`/api/properties/${propertyId}/documents/${button.dataset.propertyDocumentDelete}`,
            {method: 'DELETE'});
          loadPropertyDocuments(propertyId);
        } catch (error) { showToast(error.message, true); }
      });
    });
    if (valuationsBox) {
      const valuations = detail.valuations || [];
      valuationsBox.innerHTML = valuations.length
        ? `<p class="form-hint"><strong>Valorisations historisées :</strong> ${valuations.map(v =>
            `${escapeHtml(v.value_date)} : ${money(v.value)}${v.source ? ` (${escapeHtml(v.source)})` : ''}`).join(' · ')}</p>`
        : '';
    }
  } catch (error) {
    list.innerHTML = `<p class="form-hint">Registre indisponible : ${escapeHtml(error.message)}</p>`;
  }
}

async function addPropertyDocument() {
  const form = $('#propertyForm');
  const status = $('#propertyDocumentStatus');
  const propertyId = state.editingPropertyId;
  if (!propertyId) {
    if (status) status.textContent = 'Enregistrez d’abord le bien, puis rouvrez sa fiche pour le registre.';
    return;
  }
  const value = name => form.elements[name] ? form.elements[name].value : '';
  try {
    await api(`/api/properties/${propertyId}/documents`, {
      method: 'POST', headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({
        doc_type: value('doc_type'), title: value('doc_title'),
        reference: value('doc_reference'), location: value('doc_location'),
        doc_date: value('doc_date'), expiry_date: value('doc_expiry_date'),
        summary: value('doc_summary'), informed_person: value('doc_informed_person'),
      }),
    });
    ['doc_title', 'doc_reference', 'doc_location', 'doc_date', 'doc_expiry_date',
     'doc_summary', 'doc_informed_person'].forEach(name => {
      if (form.elements[name]) form.elements[name].value = '';
    });
    if (status) status.textContent = 'Document ajouté au registre.';
    loadPropertyDocuments(propertyId);
  } catch (error) {
    if (status) status.textContent = error.message;
  }
}

function updatePropertyLoanFields() {
  const checkbox = $('#propertyForm [name="has_loan"]');
  const fields = $('#loanFields');
  fields.hidden = !checkbox.checked;
  fields.querySelectorAll('input').forEach(input => { input.required = checkbox.checked; });
}

let propertyMap = null;
let propertyMarker = null;
let propertyGeoRequest = 0;

function updatePropertyTypeFields() {
  const form = $('#propertyForm');
  if (!form) return;
  const type = form.elements.property_type.value;
  const isTerrain = type === 'Terrain';
  const isApartment = type === 'Appartement';
  const isHouse = type === 'Maison' || type === 'Villa';
  const isHome = HOME_PROPERTY_TYPES.includes(type);
  $('#propertySurfaceLabel').textContent = isTerrain ? 'Surface du terrain (m²)' : isApartment ? 'Surface habitable (m²)' : 'Surface (m²)';
  $('#propertyFacadesField').hidden = !isHouse;
  $('#propertyFloorField').hidden = !isApartment;
  $('#propertyBedroomsField').hidden = !isHome;
  ['propertyLandStatusField', 'propertyLandLengthField', 'propertyLandWidthField', 'propertyLandDepthField'].forEach(id => { $(`#${id}`).hidden = !isTerrain; });
  $('#propertyLandAreaField').hidden = !isHome;
  $('#propertyStandingField').hidden = !isHome;
  $('#propertyPebField').hidden = !isHome;
  $('#propertyFeaturesSection').hidden = !isHome;
  $('#propertyOccupancySection').hidden = !isHome;
  const voletTechnique = $('#voletTechnique');
  if (voletTechnique) voletTechnique.hidden = !isHome;
  const voletCopro = $('#voletCopropriete');
  if (voletCopro) voletCopro.hidden = !(isApartment || type === 'Immeuble');
  if (!isHome) {
    form.elements.occupancy.value = '';
    form.elements.standing.value = '';
    ['solar_panels', 'garage', 'pool', 'cellar', 'equipped_kitchen'].forEach(name => { if (form.elements[name]) form.elements[name].checked = false; });
    ['bedrooms', 'garage_area_m2', 'cellar_area_m2', 'parking_area_m2', 'annexes'].forEach(name => { if (form.elements[name]) form.elements[name].value = ''; });
    form.elements.peb.value = '';
    form.elements.pool_type.value = '';
    $$('#propertyEnergyPicker input[name="energy_source"]').forEach(input => { input.checked = false; });
  }
  updatePropertyPoolField();
  updatePropertyEnergySelection();
  const hints = {
    Maison: 'Surface habitable et nombre de façades aident à affiner l’estimation.',
    Villa: 'Surface habitable et nombre de façades aident à affiner l’estimation.',
    Appartement: 'Surface habitable et n° d’étage aident à affiner l’estimation.',
    Terrain: 'Pour un terrain, indiquez la surface totale ou les dimensions (longueur × largeur ou profondeur).',
    Immeuble: 'Surface totale du bâtiment (m²).',
  };
  $('#propertySurfaceHint').textContent = hints[type] || 'Surface indicative du bien (m²).';
  const typeHints = {
    Maison: 'Maison : surface et nombre de façades.',
    Villa: 'Villa : surface et nombre de façades.',
    Appartement: 'Appartement : surface habitable et n° d’étage.',
    Terrain: 'Terrain : statut (à bâtir ou autre) et surface ou dimensions.',
    Immeuble: 'Immeuble : surface totale du bâtiment.',
  };
  $('#propertyTypeHint').textContent = typeHints[type] || 'Caractéristiques du bien.';
  updatePropertyOccupancyFields();
}

function updatePropertyOccupancyFields() {
  const form = $('#propertyForm');
  if (!form) return;
  const isRental = form.elements.occupancy.value === 'En location';
  const isApartment = form.elements.property_type.value === 'Appartement';
  $('#propertyLeaseField').hidden = !isRental;
  $('#propertyRentField').hidden = !isRental;
  const chargesField = $('#propertyRentChargesField');
  const showCharges = isRental && isApartment;
  if (chargesField) chargesField.hidden = !showCharges;
  if (!showCharges && form.elements.rent_charges) form.elements.rent_charges.value = '';
  const accountField = $('#propertyRentAccountField');
  if (accountField) accountField.hidden = !isRental;
  if (!isRental && form.elements.rent_account) form.elements.rent_account.value = '';
  form.elements.lease_type.required = isRental;
  form.elements.rent_amount.required = isRental;
}

function updatePropertyPoolField() {
  const form = $('#propertyForm');
  if (!form) return;
  const hasPool = Boolean(form.elements.pool?.checked);
  const field = $('#propertyPoolTypeField');
  if (field) field.hidden = !hasPool;
  if (!hasPool) form.elements.pool_type.value = '';
}

function updatePropertyEnergySelection() {
  $$('#propertyEnergyPicker input[name="energy_source"]').forEach(input => {
    const option = input.closest('.owner-option');
    if (option) option.classList.toggle('selected', input.checked);
  });
}

function updatePropertyGeoStatus(text, isError = false) {
  const status = $('#propertyGeoStatus');
  if (!status) return;
  status.textContent = text;
  status.classList.toggle('error', Boolean(isError));
  status.classList.toggle('ok', !isError && /localis/i.test(text));
}

function updatePropertyGeoDetail(text = '') {
  const detail = $('#propertyGeoDetail');
  if (detail) detail.textContent = text;
}

function initPropertyMap() {
  const container = $('#propertyMap');
  if (!container) return;
  if (typeof L === 'undefined') {
    container.classList.add('offline');
    container.innerHTML = '<p>La carte n’a pas pu être chargée (Leaflet indisponible hors connexion). La localisation par adresse et l’estimation restent disponibles.</p>';
    return;
  }
  if (propertyMap) return;
  propertyMap = L.map(container, {scrollWheelZoom: false}).setView([50.5039, 4.4699], 8);
  L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', {
    maxZoom: 19,
    attribution: '&copy; <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener">OpenStreetMap</a>',
  }).addTo(propertyMap);
  propertyMap.on('click', event => {
    reversePropertyLocation(Number(event.latlng.lat.toFixed(7)), Number(event.latlng.lng.toFixed(7)));
  });
}

function showPropertyOnMap(latitude, longitude, label = '') {
  if (!propertyMap || !Number.isFinite(latitude) || !Number.isFinite(longitude)) return;
  const position = [latitude, longitude];
  if (!propertyMarker) {
    propertyMarker = L.marker(position, {draggable: true, icon: L.divIcon({
      className: 'geo-marker', html: '<span aria-hidden="true">📍</span>',
      iconSize: [28, 28], iconAnchor: [14, 26]})}).addTo(propertyMap);
    propertyMarker.on('dragend', () => {
      const point = propertyMarker.getLatLng();
      reversePropertyLocation(Number(point.lat.toFixed(7)), Number(point.lng.toFixed(7)));
    });
  } else {
    propertyMarker.setLatLng(position);
  }
  if (label) propertyMarker.bindTooltip(escapeHtml(label), {direction: 'top', offset: [0, -28]});
  propertyMap.setView(position, Math.max(propertyMap.getZoom(), 14));
}

function applyPropertyLocation(location, options = {}) {
  const form = $('#propertyForm');
  if (!form || !location) return;
  const latitude = Number(location.latitude);
  const longitude = Number(location.longitude);
  const validCoords = Number.isFinite(latitude) && Number.isFinite(longitude);
  if (validCoords) {
    form.elements.latitude.value = latitude.toFixed(7);
    form.elements.longitude.value = longitude.toFixed(7);
  }
  const commune = location.commune_name || location.city || '';
  if (commune) form.elements.commune_name.value = commune;
  if (location.nis_code) form.elements.nis_code.value = location.nis_code;
  if (options.fillAddress && !form.elements.address.value.trim() && location.display_name) {
    form.elements.address.value = location.address?.label || location.display_name;
  }
  const structured = location.address || {};
  [['street', structured.street], ['house_number', structured.house_number],
   ['postal_code', structured.postal_code || location.postal_code],
   ['locality', structured.locality || commune],
   ['country', structured.country],
   ['geo_source', location.source || 'nominatim'],
   ['geo_precision', location.precision || ''],
   ['geo_checked_at', location.checked_at || ''],
   ['geo_provider', location.provider || 'osm']].forEach(([name, value]) => {
    if (form.elements[name] && value) form.elements[name].value = value;
  });
  const displayName = location.display_name || '';
  if (validCoords) showPropertyOnMap(latitude, longitude, displayName || commune);
  const statusParts = [];
  if (commune) statusParts.push(commune);
  if (location.nis_code) statusParts.push(`NIS ${location.nis_code}`);
  updatePropertyGeoStatus(statusParts.length ? `Localisé : ${statusParts.join(' · ')}` : 'Position enregistrée sur la carte');
  updatePropertyGeoDetail([displayName, location.postal_code ? `Code postal ${location.postal_code}` : ''].filter(Boolean).join(' · '));
  if (state.propertyMarket) markPropertyMarketStale();
}

async function reversePropertyLocation(latitude, longitude) {
  const form = $('#propertyForm');
  if (!form) return;
  form.elements.latitude.value = latitude.toFixed(7);
  form.elements.longitude.value = longitude.toFixed(7);
  form.elements.nis_code.value = '';
  showPropertyOnMap(latitude, longitude);
  updatePropertyGeoStatus('Recherche de la commune…');
  updatePropertyGeoDetail('');
  const requestId = ++propertyGeoRequest;
  try {
    const result = await api('/api/geocode', {
      method: 'POST', headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({latitude, longitude}),
    });
    if (requestId !== propertyGeoRequest) return;
    applyPropertyLocation(result, {fillAddress: true});
  } catch (error) {
    if (requestId !== propertyGeoRequest) return;
    updatePropertyGeoStatus(error.message, true);
    updatePropertyGeoDetail('');
  }
}

async function handleGeocodeProperty() {
  const form = $('#propertyForm');
  const address = form.elements.address.value.trim();
  if (!address) {
    updatePropertyGeoStatus('Indiquez d’abord une adresse.', true);
    form.elements.address.focus();
    return;
  }
  const button = $('#geocodeProperty');
  button.disabled = true;
  button.textContent = 'Localisation…';
  updatePropertyGeoStatus('Recherche de l’adresse…');
  updatePropertyGeoDetail('');
  const requestId = ++propertyGeoRequest;
  try {
    const result = await api('/api/geocode', {
      method: 'POST', headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({address}),
    });
    if (requestId !== propertyGeoRequest) return;
    applyPropertyLocation(result);
    if (!result.nis_code) updatePropertyGeoStatus('Adresse localisée, mais commune belge non reconnue.', true);
  } catch (error) {
    if (requestId !== propertyGeoRequest) return;
    updatePropertyGeoStatus(error.message, true);
  } finally {
    button.disabled = false;
    button.textContent = 'Localiser l’adresse';
  }
}

function markPropertyMarketStale() {
  if (!state.propertyMarket) return;
  state.propertyMarketStale = true;
  const status = $('#propertyEstimateStatus');
  if (status) {
    status.textContent = 'Paramètres modifiés — relancez l’estimation pour actualiser.';
    status.classList.add('error');
    status.classList.remove('ok');
  }
  const container = $('#propertyEstimate');
  if (container) container.classList.add('stale');
}

function renderPropertyEstimate() {
  const container = $('#propertyEstimate');
  const status = $('#propertyEstimateStatus');
  if (!container || !status) return;
  const market = state.propertyMarket;
  if (!market || !market.estimate_value) {
    container.hidden = true;
    container.innerHTML = '';
    container.classList.remove('stale');
    status.textContent = 'Aucune estimation enregistrée';
    status.classList.remove('error', 'ok');
    return;
  }
  container.classList.toggle('stale', state.propertyMarketStale);
  if (state.propertyMarketStale) {
    status.textContent = 'Paramètres modifiés — relancez l’estimation pour actualiser.';
    status.classList.add('error');
    status.classList.remove('ok');
  } else {
    const fetched = market.market_fetched_at ? new Date(market.market_fetched_at) : null;
    const ageDays = fetched && !Number.isNaN(fetched.getTime()) ? (Date.now() - fetched.getTime()) / 86400000 : null;
    const dateLabel = formatEstimateDate(market.market_fetched_at);
    if (ageDays !== null && ageDays > 30) {
      status.textContent = 'Estimation de plus de 30 jours — relancez-la pour actualiser.';
      status.classList.add('error');
      status.classList.remove('ok');
    } else {
      status.textContent = dateLabel ? `Estimation enregistrée le ${dateLabel}` : 'Estimation enregistrée';
      status.classList.add('ok');
      status.classList.remove('error');
    }
  }
  const median = market.market_median;
  const unit = market.market_median_unit === '€/m²' ? '€/m²' : '€';
  const medianLabel = median === null || median === undefined || median === ''
    ? '—'
    : (unit === '€/m²' ? `${numberFmt(median)} €/m²` : moneyRound(median));
  const details = Array.isArray(market.market_advice_detail) ? market.market_advice_detail : [];
  const confidence = market.market_confidence === 'moyen' ? 'moyenne' : market.market_confidence === 'faible' ? 'faible (indicative)' : (market.market_confidence || '—');
  container.innerHTML = `
    <div class="estimate-head">
      <div>
        <span class="estimate-label">VALEUR ESTIMÉE</span>
        <strong class="estimate-value">${moneyRound(market.estimate_value)}</strong>
        ${market.estimate_low && market.estimate_high ? `<small>Fourchette indicative ${moneyRound(market.estimate_low)} – ${moneyRound(market.estimate_high)}</small>` : ''}
      </div>
      <span class="estimate-advice ${adviceClass(market.market_advice)}">${escapeHtml(market.market_advice || 'Indicatif')}</span>
    </div>
    <div class="estimate-grid">
      <div><span>Prix médian de référence</span><strong>${medianLabel}</strong><small>${escapeHtml(market.market_scope_label || '')}${market.market_median_year ? ` · ${escapeHtml(String(market.market_median_year))}` : ''}</small></div>
      <div><span>Tendance sur 1 an</span><strong class="${trendClass(market.market_change_1y)}">${trendArrow(market.market_change_1y)} ${formatPct(market.market_change_1y)}</strong><small>${escapeHtml(market.market_trend || '')}</small></div>
      <div><span>Tendance sur 5 ans</span><strong class="${trendClass(market.market_change_5y)}">${trendArrow(market.market_change_5y)} ${formatPct(market.market_change_5y)}</strong><small>Marché local</small></div>
    </div>
    ${details.length ? `<ul class="estimate-details">${details.map(item => `<li>${escapeHtml(item)}</li>`).join('')}</ul>` : ''}
    ${market.market_method ? `<p class="estimate-method"><b>Méthode :</b> ${escapeHtml(market.market_method)}</p>` : ''}
    ${market.market_note ? `<p class="estimate-note"><b>Précision :</b> ${escapeHtml(market.market_note)}</p>` : ''}
    ${market.market_disclaimer ? `<p class="estimate-disclaimer">${escapeHtml(market.market_disclaimer)}</p>` : ''}
    <p class="estimate-meta">Source : ${escapeHtml(market.market_source || 'Statbel + OpenStreetMap')}${market.type_libelle ? ` · ${escapeHtml(market.type_libelle)}` : ''} · Confiance ${escapeHtml(confidence)}${market.transactions_reference ? ` · ${market.transactions_reference} transaction${market.transactions_reference > 1 ? 's' : ''} de référence` : ''}</p>
  `;
  container.hidden = false;
}

let propertyOwnersDetail = {};
function renderPropertyOwners(selectedIds = [], ownersDetail = null) {
  if (ownersDetail) {
    propertyOwnersDetail = {};
    ownersDetail.forEach(owner => {
      propertyOwnersDetail[owner.id] = {share_pct: owner.share_pct, right_type: owner.right_type || ''};
    });
  }
  const picker = $('#propertyOwnersPicker');
  if (!picker) return;
  const active = state.members.filter(member => member.active);
  const selected = new Set((selectedIds || []).map(Number));
  if (!active.length) {
    picker.innerHTML = '<p class="owner-picker-empty">Ajoutez d’abord un membre dans « Mon ménage ».</p>';
    updatePropertyOwnersSelection();
    return;
  }
  picker.innerHTML = active.map(member => {
    const checked = selected.has(member.id);
    const initial = (member.name || '?').slice(0, 1).toLocaleUpperCase('fr');
    return `<label class="owner-option ${checked ? 'selected' : ''}"><input type="checkbox" name="property_owner" value="${member.id}" ${checked ? 'checked' : ''}><span class="owner-avatar">${escapeHtml(initial)}</span><span class="owner-name">${escapeHtml(member.name)}</span>${member.relationship ? `<em>${escapeHtml(member.relationship)}</em>` : ''}</label>`;
  }).join('');
  updatePropertyOwnersSelection();
}

function updatePropertyOwnersSelection() {
  const picker = $('#propertyOwnersPicker');
  if (!picker) return;
  const checked = $$('input[name="property_owner"]:checked', picker);
  $$('.owner-option', picker).forEach(option => {
    const input = option.querySelector('input');
    option.classList.toggle('selected', Boolean(input && input.checked));
  });
  const hint = $('#propertyOwnersHint');
  if (!hint) return;
  if (!checked.length) {
    hint.textContent = 'Sélectionnez un ou plusieurs membres du foyer propriétaires du bien (par exemple le père et la mère).';
    return;
  }
  const names = checked.map(input => input.closest('.owner-option')?.querySelector('.owner-name')?.textContent || '').filter(Boolean);
  hint.textContent = `${checked.length} propriétaire${checked.length > 1 ? 's' : ''} : ${names.join(' & ')}`;
  renderPropertyOwnerShares(checked);
}

const OWNER_RIGHTS = ['', 'Pleine propriété', 'Usufruit', 'Nue-propriété', 'Indivision', 'Superficie', 'Emphytéose', 'Autre', 'Inconnu'];
function renderPropertyOwnerShares(checkedInputs = null) {
  const box = $('#propertyOwnerShares');
  if (!box) return;
  const checked = checkedInputs || $$('#propertyOwnersPicker input[name="property_owner"]:checked');
  // Conserve les saisies en cours avant de reconstruire les lignes.
  $$('[data-owner-share]', box).forEach(input => {
    const id = input.dataset.ownerShare;
    propertyOwnersDetail[id] = propertyOwnersDetail[id] || {};
    propertyOwnersDetail[id].share_pct = input.value === '' ? null : Number(input.value);
  });
  $$('[data-owner-right]', box).forEach(select => {
    const id = select.dataset.ownerRight;
    propertyOwnersDetail[id] = propertyOwnersDetail[id] || {};
    propertyOwnersDetail[id].right_type = select.value;
  });
  box.innerHTML = checked.map(input => {
    const id = input.value;
    const name = input.closest('.owner-option')?.querySelector('.owner-name')?.textContent || '';
    const detail = propertyOwnersDetail[id] || {};
    return `<div class="owner-share-row">
      <strong>${escapeHtml(name)}</strong>
      <label class="field"><span>Quote-part (%)</span><input type="number" min="0" max="100" step="0.01" data-owner-share="${id}" value="${detail.share_pct ?? ''}" placeholder="Ex. 50"></label>
      <label class="field"><span>Nature du droit</span><select data-owner-right="${id}">${OWNER_RIGHTS.map(right => `<option value="${escapeHtml(right)}" ${right === (detail.right_type || '') ? 'selected' : ''}>${right || 'Non précisée'}</option>`).join('')}</select></label>
    </div>`;
  }).join('');
  box.querySelectorAll('input, select').forEach(field => field.addEventListener('input', updateOwnersShareWarning));
  updateOwnersShareWarning();
}

function collectPropertyOwners() {
  renderPropertyOwnerShares();
  return $$('#propertyOwnersPicker input[name="property_owner"]:checked').map(input => ({
    member_id: Number(input.value),
    share_pct: propertyOwnersDetail[input.value]?.share_pct ?? null,
    right_type: propertyOwnersDetail[input.value]?.right_type || '',
  }));
}

function updateOwnersShareWarning() {
  const warning = $('#propertyOwnersShareWarning');
  if (!warning) return;
  const shares = $$('[data-owner-share]').map(input => input.value === '' ? null : Number(input.value));
  const known = shares.filter(value => value !== null && Number.isFinite(value));
  if (!known.length) { warning.textContent = 'Quotes-parts non précisées : laissez vide si inconnu, plutôt que d’inventer des parts égales.'; return; }
  const total = Math.round(known.reduce((sum, value) => sum + value, 0) * 100) / 100;
  warning.textContent = known.length === shares.length
    ? (Math.abs(total - 100) > 0.01
        ? `Les quotes-parts totalisent ${total} % au lieu de 100 % (indivision partielle, usufruit… ou saisie à vérifier). Non bloquant.`
        : 'Quotes-parts : total 100 %.')
    : `Quotes-parts partiellement précisées (total connu : ${total} %).`;
}

function detailField(form, name) {
  return form.querySelector(`[data-detail="${name}"]`);
}
function detailValue(form, name) {
  const field = detailField(form, name);
  return field ? field.value : '';
}
function detailNumber(form, name) {
  const value = detailValue(form, name);
  return value === '' ? null : Number(value);
}
function setDetailValue(form, name, value) {
  const field = detailField(form, name);
  if (field) field.value = value ?? '';
}

function collectPropertyDetail(form) {
  const block = (prefix, keys) => Object.fromEntries(keys.map(key => [key, detailValue(form, `${prefix}.${key}`)]));
  const cadastre = block('cadastre', ['division', 'section', 'parcel_number', 'exponent', 'capakey', 'nature', 'surveyor', 'survey_date', 'division_project', 'source', 'checked_at', 'note']);
  cadastre.cadastral_area_m2 = detailNumber(form, 'cadastre.cadastral_area_m2');
  const urbanisme = block('urbanisme', ['flood_level', 'flood_source', 'flood_checked_at', 'landscape_interest', 'reservation_zone', 'redevelopment_site', 'natura2000', 'water_protection', 'classified_nearby', 'preemption_right', 'polluted_soil', 'remarkable_trees', 'power_line', 'communal_scheme', 'communal_rules', 'permit_number', 'permit_date', 'permit_object', 'permit_expiry', 'certificate_kind', 'certificate_date', 'certificate_summary', 'official_opinion', 'official_opinion_date', 'source', 'checked_at']);
  urbanisme.zones = [0, 1, 2].map(i => ({
    kind: detailValue(form, `zone_kind_${i}`),
    pct: detailNumber(form, `zone_pct_${i}`),
    area_m2: detailNumber(form, `zone_area_${i}`),
    note: detailValue(form, `zone_note_${i}`),
  })).filter(zone => zone.kind || zone.pct !== null || zone.area_m2 !== null);
  const terrain = block('terrain', ['reserved_parcel', 'green_use', 'division_possible', 'value_source', 'value_date']);
  ['buildable_area_m2', 'buildable_pct', 'reserved_depth_m', 'reserved_width_m',
   'green_area_m2', 'green_pct', 'price_per_m2_buildable', 'price_per_m2_green']
    .forEach(key => { terrain[key] = detailNumber(form, `terrain.${key}`); });
  terrain.dwellings_possible = detailValue(form, 'terrain.dwellings_possible') || 'inconnu';
  const raccordements = {};
  ['eau', 'egouttage', 'electricite', 'gaz', 'telecom', 'voirie'].forEach(kind => {
    raccordements[kind] = {
      state: detailValue(form, `conn_${kind}_state`) || 'inconnu',
      distance_m: detailNumber(form, `conn_${kind}_distance_m`),
      operator: detailValue(form, `conn_${kind}_operator`),
      estimated_cost: detailNumber(form, `conn_${kind}_estimated_cost`),
      sewer_kind: kind === 'egouttage' ? detailValue(form, 'conn_egouttage_sewer_kind') : '',
      note: detailValue(form, `conn_${kind}_note`),
    };
  });
  const actes = block('actes', ['deed_notary', 'deed_date', 'deed_reference', 'indivision', 'indivision_note', 'mortgage', 'mortgage_note', 'farm_lease', 'farm_lease_occupant', 'farm_lease_end', 'land_rental', 'source', 'checked_at']);
  actes.servitudes = [0, 1].map(i => ({
    kind: detailValue(form, `serv_kind_${i}`),
    direction: detailValue(form, `serv_direction_${i}`),
    other_fund: detailValue(form, `serv_other_${i}`),
    deed_source: detailValue(form, `serv_deed_${i}`),
  })).filter(item => item.kind);
  const travaux = [0, 1].map(i => ({
    kind: detailValue(form, `work_kind_${i}`),
    year: detailNumber(form, `work_year_${i}`),
    company: detailValue(form, `work_company_${i}`),
    amount: detailNumber(form, `work_amount_${i}`),
    warranty_until: detailValue(form, `work_warranty_${i}`),
  })).filter(item => item.kind);
  const externalOwners = [0, 1].map(i => ({
    name: detailValue(form, `ext_name_${i}`),
    share_pct: detailNumber(form, `ext_share_${i}`),
    right_type: detailValue(form, `ext_right_${i}`),
  })).filter(item => item.name);
  return {cadastre, urbanisme, terrain, raccordements, actes, travaux, external_owners: externalOwners};
}

function fillPropertyDetail(form, detail) {
  const setBlock = (prefix, values) => Object.entries(values || {}).forEach(([key, value]) => {
    if (value !== null && typeof value === 'object') return;
    setDetailValue(form, `${prefix}.${key}`, value);
  });
  if (!detail) return;
  setBlock('cadastre', detail.cadastre);
  setBlock('urbanisme', detail.urbanisme);
  setBlock('terrain', detail.terrain);
  setBlock('actes', detail.actes);
  (detail.urbanisme?.zones || []).slice(0, 3).forEach((zone, i) => {
    setDetailValue(form, `zone_kind_${i}`, zone.kind);
    setDetailValue(form, `zone_pct_${i}`, zone.pct);
    setDetailValue(form, `zone_area_${i}`, zone.area_m2);
    setDetailValue(form, `zone_note_${i}`, zone.note);
  });
  Object.entries(detail.raccordements || {}).forEach(([kind, conn]) => {
    setDetailValue(form, `conn_${kind}_state`, conn.state || 'inconnu');
    setDetailValue(form, `conn_${kind}_distance_m`, conn.distance_m);
    setDetailValue(form, `conn_${kind}_operator`, conn.operator);
    setDetailValue(form, `conn_${kind}_estimated_cost`, conn.estimated_cost);
    setDetailValue(form, `conn_${kind}_note`, conn.note);
    if (kind === 'egouttage') setDetailValue(form, 'conn_egouttage_sewer_kind', conn.sewer_kind);
  });
  (detail.actes?.servitudes || []).slice(0, 2).forEach((item, i) => {
    setDetailValue(form, `serv_kind_${i}`, item.kind);
    setDetailValue(form, `serv_direction_${i}`, item.direction);
    setDetailValue(form, `serv_other_${i}`, item.other_fund);
    setDetailValue(form, `serv_deed_${i}`, item.deed_source);
  });
  (detail.travaux || []).slice(0, 2).forEach((item, i) => {
    setDetailValue(form, `work_kind_${i}`, item.kind);
    setDetailValue(form, `work_year_${i}`, item.year);
    setDetailValue(form, `work_company_${i}`, item.company);
    setDetailValue(form, `work_amount_${i}`, item.amount);
    setDetailValue(form, `work_warranty_${i}`, item.warranty_until);
  });
  (detail.external_owners || []).slice(0, 2).forEach((item, i) => {
    setDetailValue(form, `ext_name_${i}`, item.name);
    setDetailValue(form, `ext_share_${i}`, item.share_pct);
    setDetailValue(form, `ext_right_${i}`, item.right_type);
  });
}

function propertyPayload(form) {
  const numberOrNull = input => input.value === '' ? null : Number(input.value);
  // Une surface annexe laissée à 0 vaut « non renseignée ».
  const areaOrNull = input => (input.value === '' || Number(input.value) === 0) ? null : Number(input.value);
  const type = form.elements.property_type.value;
  const occupancy = HOME_PROPERTY_TYPES.includes(type) ? form.elements.occupancy.value : '';
  const rental = occupancy === 'En location';
  const owners = collectPropertyOwners();
  const memberIds = owners.map(owner => owner.member_id);
  const textOrEmpty = name => form.elements[name] ? form.elements[name].value : '';
  const numOrNull = name => {
    const field = form.elements[name];
    return !field || field.value === '' ? null : Number(field.value);
  };
  return {
    name: form.elements.name.value,
    member_ids: memberIds,
    owners,
    detail: collectPropertyDetail(form),
    street: textOrEmpty('street'), house_number: textOrEmpty('house_number'),
    postal_code: textOrEmpty('postal_code'), locality: textOrEmpty('locality'),
    country: textOrEmpty('country') || 'Belgique',
    geo_source: textOrEmpty('geo_source'), geo_precision: textOrEmpty('geo_precision'),
    geo_checked_at: textOrEmpty('geo_checked_at'), geo_provider: textOrEmpty('geo_provider'),
    origin_date: textOrEmpty('origin_date'),
    succession_value: numOrNull('succession_value'),
    current_value_date: textOrEmpty('current_value_date'),
    current_value_source: textOrEmpty('current_value_source'),
    cadastral_notified_at: textOrEmpty('cadastral_notified_at'),
    cadastral_indexed: textOrEmpty('cadastral_indexed') || 'inconnu',
    construction_year: numOrNull('construction_year'),
    peb_value_kwh: numOrNull('peb_value_kwh'), peb_date: textOrEmpty('peb_date'),
    peb_expiry: textOrEmpty('peb_expiry'), peb_certifier: textOrEmpty('peb_certifier'),
    heating_type: textOrEmpty('heating_type'), heating_year: numOrNull('heating_year'),
    roof_year: numOrNull('roof_year'), roof_material: textOrEmpty('roof_material'),
    electrical_date: textOrEmpty('electrical_date'),
    electrical_expiry: textOrEmpty('electrical_expiry'),
    electrical_state: textOrEmpty('electrical_state'),
    oil_tank_check_date: textOrEmpty('oil_tank_check_date'),
    oil_tank_expiry: textOrEmpty('oil_tank_expiry'),
    copro_name: textOrEmpty('copro_name'),
    copro_shares_num: numOrNull('copro_shares_num'),
    copro_shares_den: numOrNull('copro_shares_den'),
    copro_lots: textOrEmpty('copro_lots'),
    syndic_name: textOrEmpty('syndic_name'), syndic_contact: textOrEmpty('syndic_contact'),
    syndic_email: textOrEmpty('syndic_email'), syndic_phone: textOrEmpty('syndic_phone'),
    syndic_contract_end: textOrEmpty('syndic_contract_end'),
    copro_reserve_fund: numOrNull('copro_reserve_fund'),
    copro_working_fund: numOrNull('copro_working_fund'),
    copro_monthly_provision: numOrNull('copro_monthly_provision'),
    copro_last_ag_date: textOrEmpty('copro_last_ag_date'),
    copro_planned_works: textOrEmpty('copro_planned_works'),
    copro_notes: textOrEmpty('copro_notes'),
    member_id: memberIds.length ? memberIds[0] : '',
    origin: form.elements.origin.value,
    property_type: type,
    state: form.elements.state.value,
    purchase_value: Number(form.elements.purchase_value.value || 0),
    purchase_year: numberOrNull(form.elements.purchase_year),
    current_value: Number(form.elements.current_value.value || 0),
    address: form.elements.address.value,
    has_loan: form.elements.has_loan.checked,
    loan_start: form.elements.has_loan.checked ? form.elements.loan_start.value : '',
    loan_end: form.elements.has_loan.checked ? form.elements.loan_end.value : '',
    loan_amount: form.elements.has_loan.checked ? numberOrNull(form.elements.loan_amount) : null,
    loan_monthly: form.elements.has_loan.checked ? numberOrNull(form.elements.loan_monthly) : null,
    notes: form.elements.notes.value,
    surface_m2: numberOrNull(form.elements.surface_m2),
    bedrooms: HOME_PROPERTY_TYPES.includes(type) ? numberOrNull(form.elements.bedrooms) : null,
    facades: (type === 'Maison' || type === 'Villa') ? numberOrNull(form.elements.facades) : null,
    floor_number: type === 'Appartement' ? form.elements.floor_number.value : '',
    land_status: type === 'Terrain' ? form.elements.land_status.value : '',
    land_length: type === 'Terrain' ? numberOrNull(form.elements.land_length) : null,
    land_width: type === 'Terrain' ? numberOrNull(form.elements.land_width) : null,
    land_depth: type === 'Terrain' ? numberOrNull(form.elements.land_depth) : null,
    occupancy,
    lease_type: rental ? form.elements.lease_type.value : '',
    rent_amount: rental ? numberOrNull(form.elements.rent_amount) : null,
    rent_charges: rental && type === 'Appartement' ? numberOrNull(form.elements.rent_charges) : null,
    rent_account: rental ? form.elements.rent_account.value : '',
    cadastral_income: numberOrNull(form.elements.cadastral_income),
    land_area_m2: HOME_PROPERTY_TYPES.includes(type) ? numberOrNull(form.elements.land_area_m2) : null,
    solar_panels: HOME_PROPERTY_TYPES.includes(type) && form.elements.solar_panels.checked,
    equipped_kitchen: HOME_PROPERTY_TYPES.includes(type) && form.elements.equipped_kitchen.checked,
    garage: HOME_PROPERTY_TYPES.includes(type) && form.elements.garage.checked,
    garage_area_m2: HOME_PROPERTY_TYPES.includes(type) ? areaOrNull(form.elements.garage_area_m2) : null,
    pool: HOME_PROPERTY_TYPES.includes(type) && form.elements.pool.checked,
    pool_type: HOME_PROPERTY_TYPES.includes(type) && form.elements.pool.checked ? form.elements.pool_type.value : '',
    cellar: HOME_PROPERTY_TYPES.includes(type) && form.elements.cellar.checked,
    cellar_area_m2: HOME_PROPERTY_TYPES.includes(type) ? areaOrNull(form.elements.cellar_area_m2) : null,
    parking_area_m2: HOME_PROPERTY_TYPES.includes(type) ? areaOrNull(form.elements.parking_area_m2) : null,
    annexes: HOME_PROPERTY_TYPES.includes(type) ? form.elements.annexes.value : '',
    standing: HOME_PROPERTY_TYPES.includes(type) ? form.elements.standing.value : '',
    peb: HOME_PROPERTY_TYPES.includes(type) ? form.elements.peb.value : '',
    energy_sources: HOME_PROPERTY_TYPES.includes(type)
      ? $$('#propertyEnergyPicker input[name="energy_source"]:checked').map(input => input.value)
      : [],
    latitude: numberOrNull(form.elements.latitude),
    longitude: numberOrNull(form.elements.longitude),
    commune_name: form.elements.commune_name.value,
    nis_code: form.elements.nis_code.value,
  };
}

async function handleEstimateProperty() {
  const form = $('#propertyForm');
  const payload = propertyPayload(form);
  const button = $('#estimateProperty');
  const status = $('#propertyEstimateStatus');
  if (!payload.nis_code && (payload.latitude === null || payload.longitude === null) && !payload.address.trim()) {
    status.textContent = 'Localisez d’abord le bien (adresse ou carte) pour estimer le marché.';
    status.classList.add('error');
    status.classList.remove('ok');
    return;
  }
  button.disabled = true;
  button.textContent = 'Estimation en cours…';
  status.textContent = 'Analyse du marché local…';
  status.classList.remove('error', 'ok');
  $('#propertyError').textContent = '';
  try {
    const result = await api('/api/properties/market-estimate', {
      method: 'POST', headers: {'Content-Type': 'application/json'},
      body: JSON.stringify(payload),
    });
    state.propertyMarket = result;
    state.propertyMarketStale = false;
    if (result.latitude !== null && result.latitude !== undefined && result.longitude !== null && result.longitude !== undefined) {
      if (!form.elements.commune_name.value && result.commune_name) form.elements.commune_name.value = result.commune_name;
      if (!form.elements.nis_code.value && result.nis_code) form.elements.nis_code.value = result.nis_code;
      if (result.latitude !== payload.latitude || result.longitude !== payload.longitude) {
        form.elements.latitude.value = Number(result.latitude).toFixed(7);
        form.elements.longitude.value = Number(result.longitude).toFixed(7);
        const commune = form.elements.commune_name.value;
        showPropertyOnMap(Number(result.latitude), Number(result.longitude), commune || '');
        updatePropertyGeoStatus(commune ? `Localisé : ${commune}${form.elements.nis_code.value ? ` · NIS ${form.elements.nis_code.value}` : ''}` : 'Position enregistrée sur la carte');
      }
    }
    renderPropertyEstimate();
    showToast('Estimation de marché mise à jour.');
  } catch (error) {
    status.textContent = error.message;
    status.classList.add('error');
    status.classList.remove('ok');
  } finally {
    button.disabled = false;
    button.textContent = 'Estimer le marché';
  }
}

function openProperty(property = null) {
  if (!property || typeof property !== 'object' || !property.id) property = null;
  state.editingPropertyId = property?.id || null;
  state.propertyMarket = property?.market || null;
  state.propertyMarketStale = false;
  propertyGeoRequest += 1;
  const form = $('#propertyForm');
  form.reset();
  $('#propertyError').textContent = '';
  const active = state.members.filter(member => member.active);
  const preselectedOwners = property
    ? propertyOwnerIds(property)
    : (state.propertyMember !== 'all' ? [Number(state.propertyMember)] : []);
  renderPropertyOwners(preselectedOwners, property?.owners || []);
  const assign = (name, value) => { const field = form.elements[name]; if (field) field.value = value ?? ''; };
  if (property) {
    assign('name', property.name || '');
    assign('origin', property.origin || 'Achat');
    assign('property_type', property.property_type || 'Maison');
    assign('state', property.state || 'Bon');
    assign('purchase_value', property.purchase_value ?? 0);
    assign('purchase_year', property.purchase_year ?? '');
    assign('current_value', property.current_value ?? 0);
    assign('address', property.address || '');
    form.elements.has_loan.checked = Boolean(property.has_loan);
    assign('loan_start', property.loan_start || '');
    assign('loan_end', property.loan_end || '');
    assign('loan_amount', property.loan_amount ?? '');
    assign('loan_monthly', property.loan_monthly ?? '');
    assign('notes', property.notes || '');
    assign('surface_m2', property.surface_m2 ?? '');
    assign('bedrooms', property.bedrooms ?? '');
    assign('facades', property.facades ?? '');
    assign('floor_number', property.floor_number || '');
    assign('land_status', property.land_status || 'À bâtir');
    assign('land_length', property.land_length ?? '');
    assign('land_width', property.land_width ?? '');
    assign('land_depth', property.land_depth ?? '');
    assign('occupancy', property.occupancy || '');
    assign('lease_type', property.lease_type || '');
    assign('rent_amount', property.rent_amount ?? '');
    assign('rent_charges', property.rent_charges ?? '');
    assign('rent_account', property.rent_account || '');
    assign('cadastral_income', property.cadastral_income ?? '');
    assign('land_area_m2', property.land_area_m2 ?? '');
    assign('standing', property.standing || '');
    assign('peb', property.peb || '');
    assign('pool_type', property.pool_type || '');
    assign('garage_area_m2', property.garage_area_m2 ?? '');
    assign('cellar_area_m2', property.cellar_area_m2 ?? '');
    assign('parking_area_m2', property.parking_area_m2 ?? '');
    assign('annexes', property.annexes || '');
    form.elements.solar_panels.checked = Boolean(property.solar_panels);
    form.elements.equipped_kitchen.checked = Boolean(property.equipped_kitchen);
    form.elements.garage.checked = Boolean(property.garage);
    form.elements.pool.checked = Boolean(property.pool);
    form.elements.cellar.checked = Boolean(property.cellar);
    $$('#propertyEquipmentPicker input').forEach(input => { input.closest('.equip-option')?.classList.toggle('selected', input.checked); });
    const energySources = Array.isArray(property.energy_sources) ? property.energy_sources : [];
    $$('#propertyEnergyPicker input[name="energy_source"]').forEach(input => { input.checked = energySources.includes(input.value); });
    assign('latitude', property.latitude ?? '');
    assign('longitude', property.longitude ?? '');
    assign('commune_name', property.commune_name || '');
    assign('nis_code', property.nis_code || '');
    ['street', 'house_number', 'postal_code', 'locality', 'country', 'geo_source',
     'geo_precision', 'geo_checked_at', 'geo_provider', 'origin_date',
     'succession_value', 'current_value_date', 'current_value_source',
     'cadastral_notified_at', 'cadastral_indexed', 'construction_year',
     'peb_value_kwh', 'peb_date', 'peb_expiry', 'peb_certifier', 'heating_type',
     'heating_year', 'roof_year', 'roof_material', 'electrical_date',
     'electrical_expiry', 'electrical_state', 'oil_tank_check_date',
     'oil_tank_expiry', 'copro_name', 'copro_shares_num', 'copro_shares_den',
     'copro_lots', 'syndic_name', 'syndic_contact', 'syndic_email',
     'syndic_phone', 'syndic_contract_end', 'copro_reserve_fund',
     'copro_working_fund', 'copro_monthly_provision', 'copro_last_ag_date',
     'copro_planned_works', 'copro_notes'].forEach(name => assign(name, property[name] ?? ''));
    fillPropertyDetail(form, property.detail);
  }
  const completenessHint = $('#propertyCompletenessHint');
  if (completenessHint) {
    completenessHint.textContent = property?.completeness
      ? `${property.completeness.label}. ${property.completeness.formula}.`
      : 'Fiche progressive : nom, type et adresse suffisent pour créer le bien ; complétez les volets ensuite.';
  }
  loadPropertyDocuments(property?.id || null);
  updatePropertyTypeFields();
  updatePropertyLoanFields();
  updatePropertyOccupancyFields();
  updatePropertyPoolField();
  updatePropertyEnergySelection();
  renderPropertyEstimate();
  const hasCoords = Boolean(property && property.latitude !== null && property.latitude !== undefined && property.longitude !== null && property.longitude !== undefined && property.latitude !== '' && property.longitude !== '');
  updatePropertyGeoStatus(
    hasCoords ? `Localisé : ${property.commune_name || 'position enregistrée'}` : (property?.address ? 'Adresse enregistrée — cliquez sur « Localiser l’adresse » pour la géocoder.' : 'Adresse non localisée'),
    false,
  );
  updatePropertyGeoDetail(property?.commune_name ? `Commune : ${property.commune_name}${property.nis_code ? ` · Code NIS ${property.nis_code}` : ''}` : '');
  $('#propertyModalTitle').textContent = property ? 'Modifier le bien immobilier' : 'Nouveau bien immobilier';
  $('#propertySubmit').textContent = property ? 'Enregistrer les modifications' : 'Ajouter le bien';
  $('#propertyModal').showModal();
  requestAnimationFrame(() => {
    initPropertyMap();
    if (!propertyMap) return;
    propertyMap.invalidateSize();
    if (hasCoords) {
      showPropertyOnMap(Number(property.latitude), Number(property.longitude), property.commune_name || property.address || '');
    } else {
      if (propertyMarker) { propertyMarker.remove(); propertyMarker = null; }
      propertyMap.setView([50.5039, 4.4699], 8);
    }
  });
  setTimeout(() => { if (propertyMap) propertyMap.invalidateSize(); }, 200);
}

async function saveProperty(event) {
  event.preventDefault();
  const form = event.currentTarget;
  const data = {...propertyPayload(form), market: state.propertyMarket || null};
  if (!data.member_ids.length) {
    $('#propertyError').textContent = 'Choisissez au moins un membre propriétaire du bien.';
    return;
  }
  try {
    await api(state.editingPropertyId ? `/api/properties/${state.editingPropertyId}` : '/api/properties', {
      method: state.editingPropertyId ? 'PUT' : 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify(data),
    });
    $('#propertyModal').close();
    showToast(state.editingPropertyId ? 'Bien immobilier modifié.' : 'Bien immobilier ajouté.');
    state.editingPropertyId = null;
    state.propertyMarket = null;
    state.propertyMarketStale = false;
    await loadProperties();
  } catch (error) { $('#propertyError').textContent = error.message; }
}

/* ---- Calendrier français (gestion location) ----
   Le sélecteur natif de <input type="date"> s’affiche dans la langue du navigateur
   (souvent l’anglais), pas dans celle de la page. On fournit donc notre propre
   calendrier, en français, pour les dates de la gestion location. ---- */
const FR_MONTH_NAMES = ['janvier', 'février', 'mars', 'avril', 'mai', 'juin', 'juillet', 'août', 'septembre', 'octobre', 'novembre', 'décembre'];
const FR_MONTH_SHORT = ['janv.', 'févr.', 'mars', 'avr.', 'mai', 'juin', 'juil.', 'août', 'sept.', 'oct.', 'nov.', 'déc.'];
const FR_WEEKDAYS = ['lun', 'mar', 'mer', 'jeu', 'ven', 'sam', 'dim'];

function frPad(value) { return String(value).padStart(2, '0'); }

function frIsIsoDate(value) {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(value)) return false;
  const [year, month, day] = value.split('-').map(Number);
  const probe = new Date(year, month - 1, day);
  return probe.getFullYear() === year && probe.getMonth() === month - 1 && probe.getDate() === day;
}

function frIsIsoMonth(value) {
  return /^\d{4}-(0[1-9]|1[0-2])$/.test(value);
}

function frDateDisplay(iso) {
  return frIsIsoDate(iso) ? `${iso.slice(8, 10)}/${iso.slice(5, 7)}/${iso.slice(0, 4)}` : '';
}

function frMonthDisplay(iso) {
  return frIsIsoMonth(iso) ? `${iso.slice(5, 7)}/${iso.slice(0, 4)}` : '';
}

function frFieldMode(input) {
  return input && input.hasAttribute('data-fr-month') ? 'month' : 'date';
}

function frParseInput(text, mode) {
  const value = String(text || '').trim();
  if (!value) return '';
  if (mode === 'month') {
    if (frIsIsoMonth(value)) return value;
    const match = value.match(/^(\d{1,2})\s*[\/\-.]\s*(\d{4})$/);
    if (!match) return '';
    const candidate = `${match[2]}-${frPad(Number(match[1]))}`;
    return frIsIsoMonth(candidate) ? candidate : '';
  }
  if (frIsIsoDate(value)) return value;
  const match = value.match(/^(\d{1,2})\s*[\/\-.]\s*(\d{1,2})\s*[\/\-.]\s*(\d{4})$/);
  if (!match) return '';
  const candidate = `${match[3]}-${frPad(Number(match[2]))}-${frPad(Number(match[1]))}`;
  return frIsIsoDate(candidate) ? candidate : '';
}

function frDateGet(input) {
  if (!input) return '';
  return frParseInput(input.value, frFieldMode(input));
}

function frDateSet(input, iso) {
  if (!input) return;
  const mode = frFieldMode(input);
  const valid = mode === 'month' ? frIsIsoMonth(iso || '') : frIsIsoDate(iso || '');
  const normalized = valid ? iso : '';
  input.value = mode === 'month' ? frMonthDisplay(normalized) : frDateDisplay(normalized);
  input.dataset.iso = normalized;
}

function frSyncField(input) {
  if (!input) return;
  input.dataset.iso = frParseInput(input.value, frFieldMode(input));
}

function frNormalizeField(input) {
  if (!input) return;
  const normalized = frParseInput(input.value, frFieldMode(input));
  frDateSet(input, normalized);
}

function frCalendarElement() {
  return document.getElementById('frCalendar');
}

let frCalendarInput = null;
let frCalendarView = null;

function frOpenCalendar(input) {
  const calendar = frCalendarElement();
  if (!calendar) return;
  const dialog = input.closest('dialog');
  if (dialog && calendar.parentElement !== dialog) dialog.append(calendar);
  frCalendarInput = input;
  const mode = frFieldMode(input);
  const iso = frDateGet(input);
  const today = new Date().toISOString().slice(0, 10);
  const base = mode === 'month' ? (iso ? `${iso}-01` : today) : (iso || today);
  const [year, month] = base.split('-').map(Number);
  frCalendarView = { year, month };
  frRenderCalendar();
  calendar.hidden = false;
  frPositionCalendar(input);
}

function frCloseCalendar() {
  const calendar = frCalendarElement();
  if (!calendar || calendar.hidden) return;
  calendar.hidden = true;
  frCalendarInput = null;
}

function frPositionCalendar(input) {
  const calendar = frCalendarElement();
  if (!calendar || !input) return;
  const rect = input.getBoundingClientRect();
  calendar.style.visibility = 'hidden';
  calendar.style.top = '0px';
  calendar.style.left = '0px';
  const width = calendar.offsetWidth;
  const height = calendar.offsetHeight;
  let top = rect.bottom + 6;
  if (top + height > window.innerHeight - 8) top = Math.max(8, rect.top - height - 6);
  let left = rect.left;
  if (left + width > window.innerWidth - 8) left = Math.max(8, window.innerWidth - width - 8);
  calendar.style.top = `${Math.round(top)}px`;
  calendar.style.left = `${Math.round(left)}px`;
  calendar.style.visibility = '';
}

function frRenderCalendar() {
  const calendar = frCalendarElement();
  if (!calendar || !frCalendarInput || !frCalendarView) return;
  const mode = frFieldMode(frCalendarInput);
  const { year, month } = frCalendarView;
  const selected = frDateGet(frCalendarInput);
  const todayIso = new Date().toISOString().slice(0, 10);
  const [todayYear, todayMonth] = todayIso.split('-').map(Number);
  let title = '';
  let body = '';
  if (mode === 'month') {
    title = String(year);
    body = `<div class="fr-cal-months">${FR_MONTH_NAMES.map((name, index) => {
      const value = `${year}-${frPad(index + 1)}`;
      const classes = ['fr-cal-month'];
      if (selected && selected.slice(0, 7) === value) classes.push('selected');
      if (todayYear === year && todayMonth === index + 1) classes.push('today');
      return `<button type="button" class="${classes.join(' ')}" data-fr-month-pick="${value}" aria-label="${escapeHtml(name)} ${year}">${escapeHtml(FR_MONTH_SHORT[index])}</button>`;
    }).join('')}</div>`;
  } else {
    title = `${FR_MONTH_NAMES[month - 1]} ${year}`;
    const first = new Date(year, month - 1, 1);
    const offset = (first.getDay() + 6) % 7;
    const daysInMonth = new Date(year, month, 0).getDate();
    const cells = [];
    for (let index = 0; index < offset; index += 1) cells.push('<span class="fr-cal-blank"></span>');
    for (let day = 1; day <= daysInMonth; day += 1) {
      const value = `${year}-${frPad(month)}-${frPad(day)}`;
      const classes = ['fr-cal-day'];
      if (selected === value) classes.push('selected');
      if (todayIso === value) classes.push('today');
      cells.push(`<button type="button" class="${classes.join(' ')}" data-fr-day="${value}" aria-label="${day} ${FR_MONTH_NAMES[month - 1]} ${year}">${day}</button>`);
    }
    body = `<div class="fr-cal-weekdays">${FR_WEEKDAYS.map(day => `<span>${day}</span>`).join('')}</div>`
      + `<div class="fr-cal-days">${cells.join('')}</div>`;
  }
  calendar.innerHTML = `<div class="fr-cal-head">
      <button type="button" class="fr-cal-nav" data-fr-nav="prev" aria-label="${mode === 'month' ? 'Année précédente' : 'Mois précédent'}">‹</button>
      <strong class="fr-cal-title">${escapeHtml(title)}</strong>
      <button type="button" class="fr-cal-nav" data-fr-nav="next" aria-label="${mode === 'month' ? 'Année suivante' : 'Mois suivant'}">›</button>
    </div>
    ${body}
    <div class="fr-cal-foot">
      <button type="button" class="fr-cal-action" data-fr-today>${mode === 'month' ? 'Ce mois-ci' : 'Aujourd’hui'}</button>
      <button type="button" class="fr-cal-action" data-fr-clear>Effacer</button>
    </div>`;
}

function frNavigateCalendar(step) {
  if (!frCalendarView || !frCalendarInput) return;
  const mode = frFieldMode(frCalendarInput);
  if (mode === 'month') {
    frCalendarView = { year: frCalendarView.year + step, month: frCalendarView.month };
  } else {
    let month = frCalendarView.month + step;
    let year = frCalendarView.year;
    if (month < 1) { month = 12; year -= 1; }
    if (month > 12) { month = 1; year += 1; }
    frCalendarView = { year, month };
  }
  frRenderCalendar();
  frPositionCalendar(frCalendarInput);
}

function frApplyPick(value) {
  const input = frCalendarInput;
  if (!input) return;
  frDateSet(input, value);
  input.dispatchEvent(new Event('input', { bubbles: true }));
  input.dispatchEvent(new Event('change', { bubbles: true }));
  frCloseCalendar();
  input.focus();
}

function handleFrCalendarClick(event) {
  const calendar = frCalendarElement();
  if (!calendar || calendar.hidden) return;
  const nav = event.target.closest('[data-fr-nav]');
  if (nav) { frNavigateCalendar(nav.dataset.frNav === 'next' ? 1 : -1); return; }
  const day = event.target.closest('[data-fr-day]');
  if (day) { frApplyPick(day.dataset.frDay); return; }
  const month = event.target.closest('[data-fr-month-pick]');
  if (month) { frApplyPick(month.dataset.frMonthPick); return; }
  if (event.target.closest('[data-fr-today]')) {
    const today = new Date().toISOString().slice(0, 10);
    frApplyPick(frFieldMode(frCalendarInput) === 'month' ? today.slice(0, 7) : today);
    return;
  }
  if (event.target.closest('[data-fr-clear]')) frApplyPick('');
}

function bindFrenchCalendar() {
  const calendar = frCalendarElement();
  if (calendar) calendar.addEventListener('click', handleFrCalendarClick);
  document.addEventListener('click', event => {
    const input = event.target.closest?.('input[data-fr-date], input[data-fr-month]');
    if (!input) return;
    event.preventDefault();
    frOpenCalendar(input);
    input.focus();
  });
  document.addEventListener('input', event => {
    const input = event.target.closest?.('input[data-fr-date], input[data-fr-month]');
    if (input) frSyncField(input);
  });
  document.addEventListener('change', event => {
    const input = event.target.closest?.('input[data-fr-date], input[data-fr-month]');
    if (input) frNormalizeField(input);
  });
  document.addEventListener('mousedown', event => {
    const active = frCalendarElement();
    if (!active || active.hidden) return;
    if (active.contains(event.target)) return;
    if (event.target.closest?.('input[data-fr-date], input[data-fr-month]')) return;
    frCloseCalendar();
  });
  document.addEventListener('keydown', event => {
    const active = frCalendarElement();
    if (!active || active.hidden) return;
    if (event.key === 'Escape') {
      // Ferme d’abord le calendrier sans fermer la fenêtre de gestion location.
      event.preventDefault();
      event.stopPropagation();
      frCloseCalendar();
      if (frCalendarInput) frCalendarInput.focus();
    }
  }, true);
  document.addEventListener('scroll', () => frCloseCalendar(), true);
  window.addEventListener('resize', () => frCloseCalendar());
  const rentalModal = $('#rentalModal');
  if (rentalModal) rentalModal.addEventListener('close', () => frCloseCalendar());
}

/* ---- Gestion location : locataire actuel, historique et indexation ---- */
function rentalParseDate(value) {
  if (!value) return null;
  const parsed = new Date(`${value}T12:00:00`);
  return Number.isNaN(parsed.getTime()) ? null : parsed;
}

function addYearsIso(iso, years) {
  const [year, month, day] = String(iso).split('-').map(Number);
  if (!year || !month || !day) return '';
  const targetYear = year + years;
  const lastDay = new Date(targetYear, month, 0).getDate();
  return `${targetYear}-${String(month).padStart(2, '0')}-${String(Math.min(day, lastDay)).padStart(2, '0')}`;
}

function rentalIndexMetrics({start_date, rent_base, index_base, index_current, index_month}) {
  const today = new Date().toISOString().slice(0, 10);
  const metrics = { coefficient: null, indexedRent: null, nextDate: '', lastAnniversary: '', indexDue: false, years: null };
  const rent = Number(rent_base || 0);
  const base = Number(index_base || 0);
  const current = Number(index_current || 0);
  if (rent > 0 && base > 0 && current > 0) {
    metrics.coefficient = Math.round(current / base * 10000) / 10000;
    metrics.indexedRent = Math.round(rent * metrics.coefficient * 100) / 100;
  }
  if (start_date) {
    const start = rentalParseDate(start_date);
    if (start) {
      const startYear = start.getFullYear();
      const todayYear = Number(today.slice(0, 4));
      const years = todayYear - startYear - (today.slice(5) < start_date.slice(5) ? 1 : 0);
      metrics.years = Math.max(0, years);
      if (years >= 1) {
        for (let year = todayYear; year >= startYear + 1; year -= 1) {
          const candidate = addYearsIso(start_date, year - startYear);
          if (candidate && candidate <= today) { metrics.lastAnniversary = candidate; break; }
        }
      }
      for (let year = Math.max(todayYear, startYear + 1); year <= startYear + 100; year += 1) {
        const candidate = addYearsIso(start_date, year - startYear);
        if (candidate && candidate >= today) { metrics.nextDate = candidate; break; }
      }
      if (metrics.lastAnniversary && index_month) {
        metrics.indexDue = String(index_month).slice(0, 7) < metrics.lastAnniversary.slice(0, 7);
      }
    }
  }
  return metrics;
}

function addHouseholdRow(member = {}) {
  const list = $('#householdList');
  if (!list) return;
  const row = document.createElement('div');
  row.className = 'household-row';
  const options = ['', ...HOUSEHOLD_LINKS].map(link => `<option value="${escapeHtml(link)}" ${member.relationship === link ? 'selected' : ''}>${escapeHtml(link || 'Lien (facultatif)')}</option>`).join('');
  row.innerHTML = `<input name="household_first_name" placeholder="Prénom" maxlength="80" value="${escapeHtml(member.first_name || '')}" aria-label="Prénom de la personne du ménage">`
    + `<input name="household_last_name" placeholder="Nom" maxlength="80" value="${escapeHtml(member.last_name || '')}" aria-label="Nom de la personne du ménage">`
    + `<input name="household_birth_date" type="text" data-fr-date value="${escapeHtml(frDateDisplay(member.birth_date))}" placeholder="jj/mm/aaaa" autocomplete="off" aria-label="Date de naissance de la personne du ménage" title="Date de naissance">`
    + `<select name="household_relationship" aria-label="Lien avec le locataire">${options}</select>`
    + `<button type="button" class="row-delete" data-household-remove aria-label="Retirer cette personne" title="Retirer">×</button>`;
  list.append(row);
}

function updateRentalDepositVisibility() {
  const prop = state.rental?.property || {};
  const isAis = Boolean(prop.is_ais);
  const depositSection = $('#rentalDepositSection');
  const aisNote = $('#rentalAisNote');
  if (depositSection) depositSection.hidden = isAis;
  if (aisNote) aisNote.hidden = !isAis;
  if (isAis) {
    const form = $('#tenancyForm');
    if (form) {
      form.elements.deposit_amount.value = '';
      form.elements.deposit_type.value = '';
      frDateSet(form.elements.deposit_date, '');
    }
  }
}

function rentalPayableContext(form) {
  const target = form || $('#tenancyForm');
  if (!target) return null;
  const values = {
    start_date: frDateGet(target.elements.start_date),
    rent_base: target.elements.rent_base.value,
    index_base: target.elements.index_base.value,
    index_current: target.elements.index_current.value,
    index_month: frDateGet(target.elements.index_month),
  };
  const metrics = rentalIndexMetrics(values);
  const autoIndex = target.elements.auto_index.checked;
  const base = Number(target.elements.rent_base.value || 0);
  // Loyer calculé : loyer indexé si l’indexation automatique s’applique, sinon loyer de base.
  const autoAmount = autoIndex && metrics.indexedRent !== null ? metrics.indexedRent : base;
  return { values, metrics, autoIndex, autoAmount };
}

function refreshRentPayableField(context) {
  const form = $('#tenancyForm');
  const payableInput = form?.elements?.rent_payable;
  if (!form || !payableInput) return;
  // Tant que le propriétaire n’a pas ajusté le montant, le champ suit le loyer calculé.
  if (payableInput.dataset.adjusted === '1') return;
  payableInput.value = context.autoAmount > 0 ? String(Math.round(context.autoAmount * 100) / 100) : '';
}

function payableIncoherenceWarning(context) {
  const baseValue = Number(context?.values?.index_base || 0);
  const currentValue = Number(context?.values?.index_current || 0);
  if (!(baseValue > 0 && currentValue > 0)) return '';
  const ratio = currentValue / baseValue;
  if (ratio >= 0.5 && ratio <= 2) return '';
  // Un coefficient aberrant signale un indice de base d’une autre base (base 2013 = 100).
  return `<span class="payable-warning">⚠ Loyer calculé incohérent : indice de base ${numberFmt(baseValue, 2)} contre dernier indice ${numberFmt(currentValue, 2)} — vérifiez que les deux indices sont de la même base (base 2013 = 100).</span>`;
}

function renderPayableSummary(context) {
  const form = $('#tenancyForm');
  const summary = $('#payableSummary');
  const payableInput = form?.elements?.rent_payable;
  if (!summary || !payableInput) return;
  const warning = payableIncoherenceWarning(context);
  const raw = payableInput.value;
  const payable = raw === '' ? 0 : Number(raw);
  const autoAmount = Number(context?.autoAmount || 0);
  if (!raw || Number.isNaN(payable) || payable <= 0) {
    summary.innerHTML = '<span class="payable-note">Laissez vide ou saisissez un montant : le loyer calculé servira de référence.</span>' + warning;
    return;
  }
  const delta = Math.round((payable - autoAmount) * 100) / 100;
  if (Math.abs(delta) < 0.005) {
    const label = context?.autoIndex && context?.metrics?.indexedRent ? 'loyer indexé' : 'loyer de base';
    summary.innerHTML = `<span class="payable-auto">✓ Loyer calculé (${label}) : ${money(autoAmount)} / mois</span>${warning}`;
    return;
  }
  const perYear = Math.round(Math.abs(delta) * 12 * 100) / 100;
  if (warning) {
    // Indices de bases différentes : le calcul automatique est suspect, on reste neutre.
    const signed = delta < 0 ? `−${money(Math.abs(delta))}` : `+${money(delta)}`;
    summary.innerHTML = `<span class="payable-above">Loyer à payer ajusté : ${money(payable)} / mois (${signed} / mois, ${money(perYear)} / an par rapport au calcul de ${money(autoAmount)}).</span>${warning}`;
  } else if (delta < 0) {
    summary.innerHTML = `<span class="payable-gesture">Geste du propriétaire : −${money(Math.abs(delta))} / mois (${money(perYear)} / an) par rapport au loyer calculé de ${money(autoAmount)}.</span>`;
  } else {
    summary.innerHTML = `<span class="payable-above">Majoration : +${money(delta)} / mois (${money(perYear)} / an) par rapport au loyer calculé de ${money(autoAmount)}.</span>`;
  }
}

function updateRentalIndexPreview({ refreshPayable = true } = {}) {
  const form = $('#tenancyForm');
  const container = $('#indexPreview');
  if (!form || !container || form.hidden) return;
  const context = rentalPayableContext(form);
  if (!context) return;
  if (refreshPayable) refreshRentPayableField(context);
  renderPayableSummary(context);
  if (!context.autoIndex) {
    container.innerHTML = '<span class="index-hint">Indexation automatique désactivée : le loyer de base est utilisé tel quel.</span>';
    return;
  }
  const metrics = context.metrics;
  if (metrics.coefficient === null) {
    container.innerHTML = '<span class="index-hint">Saisissez le loyer de base, l’indice santé de base et le dernier indice connu pour calculer l’indexation automatique.</span>';
    return;
  }
  const items = [
    `<div class="index-metric"><span>Loyer de base</span><strong>${money(context.values.rent_base)}</strong></div>`,
    `<div class="index-metric"><span>Coefficient d’indexation</span><strong>× ${numberFmt(metrics.coefficient, 4)}</strong></div>`,
    `<div class="index-metric highlight"><span>Loyer indexé</span><strong>${money(metrics.indexedRent)} / mois</strong><small>${money(metrics.indexedRent * 12)} / an</small></div>`,
  ];
  if (metrics.nextDate) {
    items.push(`<div class="index-metric"><span>Prise en compte du prochain indice</span><strong>${fmtDate(metrics.nextDate)}</strong><small>${metrics.years ?? 0} an${(metrics.years ?? 0) === 1 ? '' : 's'} de bail</small></div>`);
  }
  // Loyer à payer ajusté par le propriétaire : rappelé à part du loyer indexé.
  const payableRaw = form.elements.rent_payable?.value;
  const payableValue = payableRaw === '' || payableRaw === undefined ? context.autoAmount : Number(payableRaw);
  if (Number.isFinite(payableValue) && payableValue > 0 && Math.abs(payableValue - context.autoAmount) > 0.005) {
    items.push(`<div class="index-metric highlight"><span>Loyer à payer (ajusté)</span><strong>${money(payableValue)} / mois</strong><small>au lieu de ${money(context.autoAmount)} calculé</small></div>`);
  }
  const status = metrics.indexDue
    ? '<span class="index-status due">Indexation à appliquer : le dernier indice connu est antérieur à la date anniversaire du bail.</span>'
    : '<span class="index-status ok">Indexation à jour</span>';
  container.innerHTML = `<div class="index-metrics">${items.join('')}</div><div class="index-status-row">${status}</div>`;
}

function updateTenancyManagerFields() {
  const form = $('#tenancyForm');
  if (!form) return;
  const manager = form.elements.manager_type?.value || 'Propriétaire';
  const isAgency = manager !== 'Propriétaire';
  const fields = $('#tenancyAgencyFields');
  if (fields) fields.hidden = !isAgency;
  if (form.elements.agency_name) form.elements.agency_name.required = isAgency;
  if (!isAgency) {
    ['agency_name', 'agency_contact', 'agency_phone', 'agency_email', 'agency_address'].forEach(name => {
      if (form.elements[name]) form.elements[name].value = '';
    });
  }
}

async function fetchHealthIndexHelper() {
  const form = $('#tenancyForm');
  const info = $('#healthIndexInfo');
  const button = $('#fetchHealthIndex');
  if (!form) return;
  if (button) { button.disabled = true; button.textContent = 'Recherche…'; }
  if (info) info.textContent = 'Récupération du dernier indice santé publié par Statbel…';
  try {
    const data = await api('/api/health-index/latest');
    form.elements.index_current.value = String(data.value);
    frDateSet(form.elements.index_month, data.month_iso);
    updateRentalIndexPreview();
    const metrics = rentalIndexMetrics({
      start_date: frDateGet(form.elements.start_date),
      rent_base: form.elements.rent_base.value,
      index_base: form.elements.index_base.value,
      index_current: form.elements.index_current.value,
      index_month: frDateGet(form.elements.index_month),
    });
    const nextText = metrics.nextDate
      ? `Date de prise en compte du prochain indice : ${fmtDate(metrics.nextDate)} (date anniversaire du bail).`
      : 'Indiquez la date de début d’occupation pour connaître la date de prise en compte du prochain indice.';
    // L’indice de base doit appartenir à la même base que le dernier indice récupéré :
    // un coefficient aberrant (× 0,16 ou × 6,3) signale deux bases différentes.
    const baseInput = Number(form.elements.index_base.value || 0);
    const mismatch = baseInput > 0 && (data.value / baseInput < 0.5 || data.value / baseInput > 2);
    const baseWarning = mismatch
      ? ' ⚠ Votre indice de base semble d’une autre base (base 2013 = 100) : vérifiez-le avant d’enregistrer.'
      : '';
    if (info) info.textContent = `Dernier indice santé (base ${data.base_year} = 100) : ${numberFmt(data.value, 2)} pour ${data.month_label}. ${nextText}${baseWarning}`;
    showToast(`Dernier indice santé (${data.month_label}) : ${numberFmt(data.value, 2)}.`);
  } catch (error) {
    if (info) info.textContent = error.message;
    showToast(error.message, true);
  } finally {
    if (button) { button.disabled = false; button.textContent = 'Dernier indice santé (Statbel)'; }
  }
}

function fillTenancyForm(tenant) {
  const form = $('#tenancyForm');
  const prop = state.rental?.property || {};
  if (!form) return;
  form.reset();
  $('#rentalError').textContent = '';
  $('#rentalExitError').textContent = '';
  const exitForm = $('#rentalExitForm');
  if (exitForm) { exitForm.hidden = true; exitForm.reset(); }
  const exitBlock = $('#rentalStartExit')?.closest('.rental-exit-block');
  if (exitBlock) exitBlock.hidden = !tenant;
  const set = (name, value) => { const field = form.elements[name]; if (field) field.value = value ?? ''; };
  set('first_name', tenant?.first_name || '');
  set('last_name', tenant?.last_name || '');
  frDateSet(form.elements.birth_date, tenant?.birth_date || '');
  set('marital_status', tenant?.marital_status || '');
  frDateSet(form.elements.start_date, tenant?.start_date || '');
  form.elements.confidence.value = String(tenant?.confidence ?? 3);
  set('comment', tenant?.comment || '');
  set('tenant_email', tenant?.tenant_email || '');
  set('tenant_phone', tenant?.tenant_phone || '');
  set('rent_due_day', tenant?.rent_due_day ?? 1);
  const healthInfo = $('#healthIndexInfo');
  if (healthInfo) healthInfo.textContent = 'Récupère le dernier indice santé publié (base 2013 = 100) et la date de prise en compte du prochain indice.';
  set('manager_type', tenant?.manager_type || 'Propriétaire');
  set('agency_name', tenant?.agency_name || '');
  set('agency_contact', tenant?.agency_contact || '');
  set('agency_phone', tenant?.agency_phone || '');
  set('agency_email', tenant?.agency_email || '');
  set('agency_address', tenant?.agency_address || '');
  set('rent_base', tenant?.rent_base ?? prop.rent_amount ?? '');
  set('rent_charges', prop.rent_charges ?? '');
  const chargesField = $('#rentalRentChargesField');
  if (chargesField) chargesField.hidden = prop.property_type !== 'Appartement';
  set('index_base', tenant?.index_base ?? '');
  set('index_current', tenant?.index_current ?? '');
  frDateSet(form.elements.index_month, tenant?.index_month ? String(tenant.index_month).slice(0, 7) : '');
  form.elements.auto_index.checked = tenant ? Number(tenant.auto_index) === 1 : true;
  form.elements.rent_payable.dataset.adjusted = tenant && tenant.rent_payable_adjusted ? '1' : '0';
  set('rent_payable', tenant?.rent_payable ?? '');
  set('deposit_amount', tenant?.deposit_amount ?? '');
  set('deposit_type', tenant?.deposit_type || '');
  frDateSet(form.elements.deposit_date, tenant?.deposit_date || '');
  const list = $('#householdList');
  if (list) {
    list.innerHTML = '';
    (Array.isArray(tenant?.household) ? tenant.household : []).forEach(addHouseholdRow);
  }
  $('#tenancySubmit').textContent = tenant ? 'Enregistrer les modifications' : 'Enregistrer le locataire';
  updateTenancyManagerFields();
  updateRentalDepositVisibility();
  updateRentalIndexPreview();
}

function renderRentalHistory(history) {
  const list = $('#rentalHistoryList');
  const empty = $('#rentalHistoryEmpty');
  if (!list || !empty) return;
  if (!history.length) {
    list.innerHTML = '';
    empty.hidden = false;
    return;
  }
  empty.hidden = true;
  list.innerHTML = history.map(item => {
    const agency = item.manager_type && item.manager_type !== 'Propriétaire';
    const managerLine = agency
      ? `🏢 Géré par : ${escapeHtml(item.manager_type)}${item.agency_name ? ` · ${escapeHtml(item.agency_name)}` : ''}${item.agency_contact ? ` · ${escapeHtml(item.agency_contact)}` : ''}${item.agency_phone ? ` · ${escapeHtml(item.agency_phone)}` : ''}${item.agency_email ? ` · ${escapeHtml(item.agency_email)}` : ''}${item.agency_address ? ` · ${escapeHtml(item.agency_address)}` : ''}`
      : '🏠 Géré par le propriétaire';
    return `<article class="rental-history-item">
      <div class="rental-history-head"><strong>${escapeHtml(item.full_name || 'Locataire')}</strong>${item.end_reason ? `<span class="rental-exit-reason">${escapeHtml(item.end_reason)}</span>` : ''}</div>
      <div class="rental-history-dates"><span>Entrée ${item.start_date ? fmtDate(item.start_date) : '—'}</span><i>→</i><span>Sortie ${item.end_date ? fmtDate(item.end_date) : '—'}</span></div>
      <p class="rental-history-manager">${managerLine}</p>
      ${item.end_comment ? `<p class="rental-history-comment">${escapeHtml(item.end_comment)}</p>` : ''}
      ${item.comment ? `<p class="rental-history-note">${escapeHtml(item.comment)}</p>` : ''}
    </article>`;
  }).join('');
}

function applyRentalTab() {
  const tab = state.rentalTab === 'history' ? 'history' : 'current';
  $$('#rentalTabs [data-rental-tab]').forEach(button => {
    const active = button.dataset.rentalTab === tab;
    button.classList.toggle('active', active);
    button.setAttribute('aria-selected', active ? 'true' : 'false');
  });
  $('#rentalCurrentView').hidden = tab !== 'current';
  $('#rentalHistoryView').hidden = tab !== 'history';
}

function renderRentalModal(fillForm = true) {
  const data = state.rental;
  if (!data) return;
  const prop = data.property || {};
  const current = data.current;
  const history = Array.isArray(data.history) ? data.history : [];
  $('#rentalModalTitle').textContent = `Gestion location · ${prop.name || ''}`;
  $('#rentalModalSubtitle').textContent = `${prop.property_type || 'Bien'} · ${prop.lease_type || 'Location'} · ${prop.rent_amount ? `${money(prop.rent_amount)} / mois` : 'loyer non renseigné'}${prop.property_type === 'Appartement' && Number(prop.rent_charges || 0) > 0 ? ` + ${money(prop.rent_charges)} de charges locatives` : ''}${prop.is_ais ? ' · garantie locative non gérée' : ''}`;
  $('#rentalHistoryCount').textContent = String(history.length);
  const showForm = Boolean(current) || Boolean(state.rentalCreating);
  $('#rentalCurrentEmpty').hidden = showForm;
  const form = $('#tenancyForm');
  const exitForm = $('#rentalExitForm');
  if (exitForm) exitForm.hidden = true;
  const exitBlock = $('#rentalStartExit')?.closest('.rental-exit-block');
  if (exitBlock) exitBlock.hidden = true;
  if (fillForm) {
    form.hidden = !showForm;
    if (showForm) fillTenancyForm(current);
  } else {
    form.hidden = !showForm;
  }
  renderRentalHistory(history);
  applyRentalTab();
  updateRentalDepositVisibility();
}

async function reloadRental(id = state.rentalPropertyId) {
  if (!id) return;
  const data = await api(`/api/properties/${id}/tenancies`);
  state.rental = data;
  renderRentalModal(true);
  if (!$('#rentalModal').open) $('#rentalModal').showModal();
}

async function openRental(propertyId) {
  const id = Number(propertyId);
  if (!id) return;
  state.rentalPropertyId = id;
  state.rentalTab = 'current';
  state.rentalCreating = false;
  try {
    await reloadRental(id);
  } catch (error) {
    showToast(error.message, true);
  }
}

function handleRentalTab(event) {
  const button = event.target.closest('[data-rental-tab]');
  if (!button) return;
  state.rentalTab = button.dataset.rentalTab === 'history' ? 'history' : 'current';
  applyRentalTab();
}

function startRentalCreate() {
  state.rentalCreating = true;
  $('#rentalCurrentEmpty').hidden = true;
  $('#tenancyForm').hidden = false;
  fillTenancyForm(null);
  $('#tenancyForm').elements.first_name.focus();
}

async function saveTenancy(event) {
  event.preventDefault();
  const form = event.currentTarget;
  const id = state.rentalPropertyId;
  const prop = state.rental?.property || {};
  if (!id) return;
  const household = $$('#householdList .household-row').map(row => ({
    first_name: row.querySelector('[name="household_first_name"]').value,
    last_name: row.querySelector('[name="household_last_name"]').value,
    birth_date: frDateGet(row.querySelector('[name="household_birth_date"]')),
    relationship: row.querySelector('[name="household_relationship"]').value,
  })).filter(entry => entry.first_name.trim() || entry.last_name.trim());
  const payableContext = rentalPayableContext(form);
  const payableRaw = form.elements.rent_payable.value;
  const payableNumber = payableRaw === '' ? null : Number(payableRaw);
  if (payableRaw !== '' && (Number.isNaN(payableNumber) || payableNumber <= 0)) {
    $('#rentalError').textContent = 'Le loyer à payer doit être supérieur à zéro.';
    return;
  }
  // Égal au loyer calculé : on envoie null pour que le loyer reste automatique.
  const payablePayload = payableNumber === null || (payableContext && Math.abs(payableNumber - payableContext.autoAmount) < 0.005)
    ? null
    : payableNumber;
  const payload = {
    first_name: form.elements.first_name.value,
    last_name: form.elements.last_name.value,
    birth_date: frDateGet(form.elements.birth_date),
    marital_status: form.elements.marital_status.value,
    start_date: frDateGet(form.elements.start_date),
    confidence: Number(form.elements.confidence.value),
    comment: form.elements.comment.value,
    tenant_email: form.elements.tenant_email.value,
    tenant_phone: form.elements.tenant_phone.value,
    rent_due_day: Number(form.elements.rent_due_day.value || 1),
    manager_type: form.elements.manager_type.value,
    agency_name: form.elements.agency_name.value,
    agency_contact: form.elements.agency_contact.value,
    agency_phone: form.elements.agency_phone.value,
    agency_email: form.elements.agency_email.value,
    agency_address: form.elements.agency_address.value,
    household,
    rent_base: form.elements.rent_base.value === '' ? null : Number(form.elements.rent_base.value),
    rent_charges: prop.property_type === 'Appartement' && form.elements.rent_charges && form.elements.rent_charges.value !== '' ? Number(form.elements.rent_charges.value) : null,
    rent_payable: payablePayload,
    index_base: form.elements.index_base.value === '' ? null : Number(form.elements.index_base.value),
    index_current: form.elements.index_current.value === '' ? null : Number(form.elements.index_current.value),
    index_month: frDateGet(form.elements.index_month),
    auto_index: form.elements.auto_index.checked,
    deposit_amount: prop.is_ais || form.elements.deposit_amount.value === '' ? null : Number(form.elements.deposit_amount.value),
    deposit_type: prop.is_ais ? '' : form.elements.deposit_type.value,
    deposit_date: prop.is_ais ? '' : frDateGet(form.elements.deposit_date),
  };
  if (!payload.first_name.trim() || !payload.last_name.trim()) {
    $('#rentalError').textContent = 'Indiquez le prénom et le nom du locataire.';
    return;
  }
  if (!payload.start_date) {
    $('#rentalError').textContent = 'Indiquez la date de début d’occupation.';
    return;
  }
  if (payload.manager_type !== 'Propriétaire' && !payload.agency_name.trim()) {
    $('#rentalError').textContent = 'Indiquez le nom de l’agence qui gère la location.';
    return;
  }
  if (!Number.isInteger(payload.rent_due_day) || payload.rent_due_day < 1 || payload.rent_due_day > 31) {
    $('#rentalError').textContent = 'Le jour d’échéance du loyer doit être compris entre 1 et 31.';
    return;
  }
  if (payload.rent_charges !== null && (!Number.isFinite(payload.rent_charges) || payload.rent_charges < 0 || payload.rent_charges > 100000)) {
    $('#rentalError').textContent = 'Les charges locatives doivent être un montant positif ou nul (maximum 100 000 €).';
    return;
  }
  $('#rentalError').textContent = '';
  try {
    await api(`/api/properties/${id}/tenancy`, {method: 'PUT', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(payload)});
    state.rentalCreating = false;
    showToast('Locataire enregistré.');
    await loadProperties();
    await reloadRental(id);
    if ($('#view-locations').classList.contains('active')) await loadRentals();
  } catch (error) {
    $('#rentalError').textContent = error.message;
  }
}

function startRentalExit() {
  const form = $('#rentalExitForm');
  if (!form) return;
  form.reset();
  form.hidden = false;
  $('#tenancyForm').hidden = true;
  const exitBlock = $('#rentalStartExit')?.closest('.rental-exit-block');
  if (exitBlock) exitBlock.hidden = true;
  frDateSet(form.elements.end_date, new Date().toISOString().slice(0, 10));
  $('#rentalExitError').textContent = '';
  form.elements.end_date.focus();
}

function cancelRentalExit() {
  const exitForm = $('#rentalExitForm');
  if (exitForm) exitForm.hidden = true;
  const showForm = Boolean(state.rental?.current) || Boolean(state.rentalCreating);
  $('#tenancyForm').hidden = !showForm;
  const exitBlock = $('#rentalStartExit')?.closest('.rental-exit-block');
  if (exitBlock) exitBlock.hidden = !showForm;
}

async function submitRentalExit(event) {
  event.preventDefault();
  const form = event.currentTarget;
  const id = state.rentalPropertyId;
  if (!id) return;
  const payload = {
    end_date: frDateGet(form.elements.end_date),
    end_reason: form.elements.end_reason.value,
    end_comment: form.elements.end_comment.value,
  };
  if (!payload.end_date) {
    $('#rentalExitError').textContent = 'Indiquez la date de sortie.';
    return;
  }
  $('#rentalExitError').textContent = '';
  try {
    await api(`/api/properties/${id}/tenancy/exit`, {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(payload)});
    state.rentalCreating = false;
    state.rentalTab = 'history';
    showToast('Sortie enregistrée : le locataire rejoint l’historique.');
    await loadProperties();
    await reloadRental(id);
    if ($('#view-locations').classList.contains('active')) await loadRentals();
  } catch (error) {
    $('#rentalExitError').textContent = error.message;
  }
}

function handlePropertyActions(event) {
  const rentalButton = event.target.closest('[data-rental-manage]');
  if (rentalButton) { openRental(rentalButton.dataset.rentalManage); return; }
  const editButton = event.target.closest('[data-property-edit]');
  if (editButton) {
    const property = state.properties.find(entry => entry.id === Number(editButton.dataset.propertyEdit));
    if (property) openProperty(property);
    return;
  }
  const deleteButton = event.target.closest('[data-property-delete]');
  if (!deleteButton) return;
  if (!confirm('Supprimer ce bien immobilier ? Cette action est définitive.')) return;
  api(`/api/properties/${deleteButton.dataset.propertyDelete}`, {method: 'DELETE'})
    .then(() => { showToast('Bien immobilier supprimé.'); return loadProperties(); })
    .catch(error => showToast(error.message, true));
}

/* ---- Locations & rentes : loyers, paiements, alertes et courriers ---- */
function updateLocationsBadge(count) {
  const badge = $('#locationsBadge');
  if (!badge) return;
  const value = Number(count || 0);
  badge.textContent = value > 99 ? '99+' : String(value);
  badge.hidden = value <= 0;
}

function rentalPeriodLabel(iso) {
  if (!/^\d{4}-\d{2}$/.test(String(iso || ''))) return String(iso || '');
  const month = Number(iso.slice(5, 7));
  return `${FR_MONTH_NAMES[month - 1] || ''} ${iso.slice(0, 4)}`.trim();
}

function findRentalProperty(id) {
  return (state.rentals || []).find(item => item.id === Number(id));
}

async function loadRentals() {
  try {
    const data = await api('/api/rentals');
    state.rentals = Array.isArray(data) ? data : [];
    const alertProperties = state.rentals.filter(item => item.alert).length;
    updateLocationsBadge(alertProperties);
    renderRentals();
  } catch (error) {
    showToast(error.message, true);
  }
}

function rentalPeriodRow(item, entry) {
  const payment = entry.payment;
  const labels = { paid: 'Payé', partial: 'Partiel', unpaid: 'Non enregistré', upcoming: 'À venir' };
  const status = entry.status;
  const remaining = Number(entry.remaining || 0);
  let actions = '';
  if (status === 'paid') {
    actions = payment
      ? `<button type="button" class="mini-icon" data-rental-payment-edit="${payment.id}" data-rental-property="${item.id}" data-rental-period="${entry.period}" title="Modifier le paiement" aria-label="Modifier le paiement de ${escapeHtml(entry.label)}">✎</button><button type="button" class="mini-icon danger" data-rental-payment-delete="${payment.id}" title="Supprimer le paiement" aria-label="Supprimer le paiement de ${escapeHtml(entry.label)}">×</button>`
      : '';
  } else if (status === 'partial') {
    actions = `<button type="button" class="mini-button primary" data-rental-pay="${item.id}" data-rental-period="${entry.period}">Compléter</button>`
      + (payment ? `<button type="button" class="mini-icon" data-rental-payment-edit="${payment.id}" data-rental-property="${item.id}" data-rental-period="${entry.period}" title="Modifier">✎</button><button type="button" class="mini-icon danger" data-rental-payment-delete="${payment.id}" title="Supprimer">×</button>` : '');
  } else {
    actions = `<button type="button" class="mini-button primary" data-rental-pay="${item.id}" data-rental-period="${entry.period}">${status === 'upcoming' ? 'Enregistrer' : 'Enregistrer le paiement'}</button>`;
  }
  const paidMeta = payment
    ? `<span class="pay-meta">Reçu le ${payment.paid_date ? fmtDate(payment.paid_date) : '—'}${payment.method ? ` · ${escapeHtml(payment.method)}` : ''}${payment.note ? ` · ${escapeHtml(payment.note)}` : ''}</span>`
    : '';
  const partialMeta = status === 'partial' ? `<span class="pay-meta">Reste ${money(remaining)}</span>` : '';
  const delayMeta = entry.late && entry.delay_days ? `<span class="pay-meta">${entry.delay_days} j de retard</span>` : '';
  const graceMeta = entry.in_grace && entry.grace_end
    ? `<span class="pay-meta">Tolérance de 5 jours ouvrables · jusqu’au ${fmtDate(entry.grace_end)}</span>`
    : '';
  const prorataMeta = entry.prorated ? `<span class="pay-meta">au prorata · ${entry.prorated_days}/${entry.prorated_month_days} j</span>` : '';
  const chargesMeta = Number(item.rent_charges || 0) > 0 ? `<span class="pay-meta">loyer + charges</span>` : '';
  return `<tr>
    <td><strong>${escapeHtml(entry.label)}</strong>${entry.prorated ? `<span class="pay-meta">Mois d’entrée</span>` : ''}</td>
    <td>${entry.due_date ? fmtDate(entry.due_date) : '—'}</td>
    <td class="amount">${money(entry.expected)}${prorataMeta}${chargesMeta}</td>
    <td class="amount">${payment ? money(entry.amount) : '—'}${paidMeta}${partialMeta}</td>
    <td><span class="pay-badge ${status}">${labels[status] || status}</span>${delayMeta}${graceMeta}</td>
    <td class="actions"><span class="pay-actions">${actions}</span></td>
  </tr>`;
}

function rentalCardHtml(item) {
  const tenant = item.current_tenant;
  const household = Array.isArray(tenant?.household) ? tenant.household : [];
  const periods = Array.isArray(item.periods) ? item.periods : [];
  const tenantBlock = tenant ? `
    <div class="rent-portlet">
      <h3>Locataire en place (gestion du bien)</h3>
      <div class="rent-portlet-head"><span class="rent-portlet-icon">👤</span><div><strong>${escapeHtml(tenant.full_name)}</strong><small>${escapeHtml(tenant.confidence_label || '')}${tenant.manager_type && tenant.manager_type !== 'Propriétaire' ? ` · Géré par ${escapeHtml(tenant.manager_type)}` : ' · Géré par le propriétaire'}</small></div></div>
      <div class="rent-data">
        <div><span class="rent-data-label">Naissance</span><span class="rent-data-value">${tenant.birth_date ? fmtDate(tenant.birth_date) : '—'}</span></div>
        <div><span class="rent-data-label">État civil</span><span class="rent-data-value">${tenant.marital_status ? escapeHtml(tenant.marital_status) : '—'}</span></div>
        <div><span class="rent-data-label">Début d’occupation</span><span class="rent-data-value">${tenant.start_date ? fmtDate(tenant.start_date) : '—'}</span></div>
        <div><span class="rent-data-label">Confiance</span><span class="rent-data-value">${escapeHtml(tenant.confidence_label || '—')}</span></div>
        <div><span class="rent-data-label">E-mail</span><span class="rent-data-value">${tenant.tenant_email ? escapeHtml(tenant.tenant_email) : '—'}</span></div>
        <div><span class="rent-data-label">Téléphone</span><span class="rent-data-value">${tenant.tenant_phone ? escapeHtml(tenant.tenant_phone) : '—'}</span></div>
      </div>
      ${household.length ? `<p class="rent-data-full"><strong>Ménage :</strong> ${household.map(person => `${escapeHtml(`${person.first_name || ''} ${person.last_name || ''}`.trim())}${person.relationship ? ` (${escapeHtml(person.relationship)})` : ''}`).join(' · ')}</p>` : ''}
      ${tenant.manager_type && tenant.manager_type !== 'Propriétaire' ? `<p class="rent-data-full"><strong>Agence :</strong> ${escapeHtml(tenant.agency_name || '')}${tenant.agency_contact ? ` · ${escapeHtml(tenant.agency_contact)}` : ''}${tenant.agency_phone ? ` · ${escapeHtml(tenant.agency_phone)}` : ''}${tenant.agency_email ? ` · ${escapeHtml(tenant.agency_email)}` : ''}${tenant.agency_address ? ` · ${escapeHtml(tenant.agency_address)}` : ''}</p>` : ''}
      ${tenant.comment ? `<p class="rent-data-full"><strong>Commentaire :</strong> ${escapeHtml(tenant.comment)}</p>` : ''}
    </div>` : `
    <div class="rent-portlet">
      <h3>Locataire</h3>
      <div class="rental-empty-note">Aucun locataire enregistré pour ce bien. Ouvrez « Gestion location » dans Patrimoine pour renseigner le locataire, le bail et l’échéance.</div>
    </div>`;

  const rentRows = [
    `<div><span class="rent-data-label">Loyer de base</span><span class="rent-data-value">${tenant ? money(tenant.rent_base || item.rent_amount || 0) : '—'}</span></div>`,
    `<div><span class="rent-data-label">${tenant && tenant.rent_payable_adjusted ? 'Loyer à payer (ajusté)' : `Loyer attendu${tenant && Number(tenant.auto_index) === 1 && tenant.indexed_rent ? ' (indexé)' : ''}`}</span><span class="rent-data-value"><strong>${item.effective_rent ? money(item.effective_rent) : '—'}</strong> / mois${tenant && tenant.rent_payable_adjusted && tenant.rent_payable_auto ? `<small class="rent-data-delta">au lieu de ${money(tenant.rent_payable_auto)} (loyer calculé)</small>` : ''}</span></div>`,
    `<div><span class="rent-data-label">Échéance du loyer</span><span class="rent-data-value">${tenant ? `Le ${item.due_day === 1 ? '1er' : item.due_day} du mois` : '—'}</span></div>`,
    `<div><span class="rent-data-label">Prochaine échéance</span><span class="rent-data-value">${item.next_due_date ? fmtDate(item.next_due_date) : '—'}</span></div>`,
    `<div><span class="rent-data-label">Compte du propriétaire</span><span class="rent-data-value">${item.rent_account ? escapeHtml(item.rent_account) : 'Non renseigné'}</span></div>`,
    `<div><span class="rent-data-label">Charges locatives</span><span class="rent-data-value">${item.rent_charges ? `${money(item.rent_charges)} / mois` : '—'}</span></div>`,
  ];
  const monthlyExpected = Number(item.monthly_expected ?? (Number(item.effective_rent || 0) + Number(item.rent_charges || 0)));
  if (tenant && Number(item.rent_charges || 0) > 0) {
    rentRows.push(`<div><span class="rent-data-label">Total attendu (loyer + charges)</span><span class="rent-data-value"><strong>${money(monthlyExpected)}</strong> / mois<small class="rent-data-delta">loyer ${money(item.effective_rent || 0)} + charges ${money(item.rent_charges)}</small></span></div>`);
  }
  const proratedPeriod = periods.find(entry => entry.prorated);
  if (proratedPeriod) {
    rentRows.push(`<div><span class="rent-data-label">Premier loyer (prorata)</span><span class="rent-data-value">${money(proratedPeriod.expected)}${tenant?.start_date ? ` · entrée le ${fmtDate(tenant.start_date)}` : ''}<small class="rent-data-delta">${proratedPeriod.prorated_days}/${proratedPeriod.prorated_month_days} jours occupés${Number(item.rent_charges || 0) > 0 ? ' · loyer + charges' : ''}</small></span></div>`);
  }
  if (tenant && tenant.deposit_amount) {
    rentRows.push(`<div><span class="rent-data-label">Garantie locative</span><span class="rent-data-value">${money(tenant.deposit_amount)}${tenant.deposit_type ? ` · ${escapeHtml(tenant.deposit_type)}` : ''}</span></div>`);
  }
  const rentBlock = `<div class="rent-portlet">
    <h3>Loyer, échéance &amp; versement</h3>
    <div class="rent-data">${rentRows.join('')}</div>
  </div>`;

  const archives = Array.isArray(item.archives) ? item.archives : [];
  const archivedYears = new Set(archives.map(archive => Number(archive.year)));
  // Le tableau des paiements disparaît pour les années archivées, au profit de leur tuile.
  const visiblePeriods = periods.filter(entry => !archivedYears.has(Number(String(entry.period || '').slice(0, 4))));
  const archivesHtml = archives.length
    ? `<div class="rental-archives"><div class="rental-periods-head"><strong>Années archivées</strong><span>Le tableau de ces années est remplacé par la tuile récapitulative — désarchivez pour retrouver le détail.</span></div><div class="rental-archive-tiles">${archives.map(archive => rentalArchiveTileHtml(item, archive)).join('')}</div></div>`
    : '';
  const periodsHtml = visiblePeriods.length
    ? `<div class="rental-periods-head"><strong>Historique des paiements</strong><span>${visiblePeriods.length} mois suivi${visiblePeriods.length > 1 ? 's' : ''}${item.periods_start ? ` · depuis ${escapeHtml(rentalPeriodLabel(item.periods_start))}` : ''} — un paiement n’est enregistré que sur votre action</span></div>
      <div class="rental-periods"><table>
        <thead><tr><th>Période</th><th>Échéance</th><th>Attendu</th><th>Reçu</th><th>Statut</th><th></th></tr></thead>
        <tbody>${visiblePeriods.map(entry => rentalPeriodRow(item, entry)).join('')}</tbody>
      </table></div>`
    : (archives.length ? '' : `<div class="rental-empty-note">${tenant ? 'Aucune période de loyer à afficher pour le moment.' : 'Le suivi des loyers démarre dès qu’un locataire est enregistré.'}</div>`);

  const alertBlock = item.alert
    ? `<div class="rental-card-alert ${item.alert.level}"><span>⚠ ${escapeHtml(item.alert.message)}</span></div>`
    : '';
  const tags = [
    `<span class="rental-tag">${escapeHtml(item.property_type || 'Bien')}</span>`,
    item.lease_type ? `<span class="rental-tag">${escapeHtml(item.lease_type)}</span>` : '',
    item.is_ais ? '<span class="rental-tag">AIS (social)</span>' : '',
    item.bedrooms ? `<span class="rental-tag">🛏 ${numberFmt(item.bedrooms)} ch.</span>` : '',
  ].filter(Boolean).join('');
  const archivableYears = Array.isArray(item.archivable_years) ? item.archivable_years : [];
  const archiveButton = `<button type="button" class="button button-quiet" data-rental-archive-open="${item.id}" ${archivableYears.length ? '' : 'disabled title="Aucune année complète à archiver"'}>🗄 Archiver l’année…</button>`;
  const actions = `<div class="rental-card-actions">
    <button type="button" class="button button-quiet" data-rental-manage="${item.id}">🔑 ${tenant ? 'Gestion location' : 'Définir le locataire'}</button>
    ${archiveButton}
    <button type="button" class="button button-quiet" data-rental-letter="relance" data-rental-property="${item.id}" ${item.reminder_allowed ? '' : 'disabled title="Aucun loyer non enregistré en retard"'}>✉ Relance</button>
    <button type="button" class="button button-quiet ${item.formal_notice_allowed ? 'button-warning' : ''}" data-rental-letter="mise_en_demeure" data-rental-property="${item.id}" ${item.formal_notice_allowed ? '' : 'disabled title="Disponible au-delà de 2 mois de loyer en retard"'}>⚖ Mise en demeure</button>
    <button type="button" class="button button-quiet" data-rental-letter="renon" data-rental-property="${item.id}" ${tenant ? '' : 'disabled'}>🚪 Congé (vente / travaux)</button>
  </div>`;
  return `<article class="rental-card" data-rental-card="${item.id}">
    <div class="rental-card-head">
      <div class="rental-card-title"><span class="rental-card-icon">🔑</span><div><strong>${escapeHtml(item.name)}</strong><small>${item.address ? `📍 ${escapeHtml(item.address)}` : 'Adresse non renseignée'}${item.owner_names ? ` · 👥 ${escapeHtml(item.owner_names)}` : ''}${tenant ? ` · locataire : ${escapeHtml(tenant.full_name)}` : ''}</small><div class="rental-card-tags">${tags}</div></div></div>
    </div>
    ${alertBlock}
    <div class="rental-card-grid">${tenantBlock}${rentBlock}</div>
    ${archivesHtml}
    ${periodsHtml}
    ${actions}
  </article>`;
}

function renderRentals() {
  const container = $('#rentalCards');
  if (!container) return;
  const items = state.rentals || [];
  const totalUnpaid = items.reduce((sum, item) => sum + Number(item.unpaid_total || 0), 0);
  const totalUnpaidCount = items.reduce((sum, item) => sum + Number(item.arrears_months || 0), 0);
  const expected = items.reduce((sum, item) => sum + Number(item.effective_rent || 0), 0);
  const paid = items.reduce((sum, item) => sum + Number(item.paid_total || 0), 0);
  const tenants = items.filter(item => item.current_tenant).length;
  const set = (id, value) => { const el = document.getElementById(id); if (el) el.textContent = value; };
  set('rentalStatCount', String(items.length));
  set('rentalStatTenants', `${tenants} locataire${tenants > 1 ? 's' : ''} en place`);
  set('rentalStatExpected', money(expected));
  set('rentalStatUnpaidCount', String(totalUnpaidCount));
  set('rentalStatUnpaidTotal', `${money(totalUnpaid)} à régulariser`);
  set('rentalStatPaid', money(paid));

  const alertItems = items.filter(item => item.alert);
  const alertsPanel = $('#rentalAlerts');
  const alertsList = $('#rentalAlertsList');
  const alertsBadge = $('#rentalAlertsBadge');
  if (alertsPanel && alertsList) {
    alertsPanel.hidden = !alertItems.length;
    if (alertsBadge) alertsBadge.textContent = `${totalUnpaidCount} loyer${totalUnpaidCount > 1 ? 's' : ''}`;
    alertsList.innerHTML = alertItems.map(item => `<div class="rental-alert-row ${item.alert.level}">
      <div><strong>${escapeHtml(item.name)}${item.current_tenant ? ` · ${escapeHtml(item.current_tenant.full_name)}` : ''}</strong><span>${escapeHtml(item.alert.message)}</span></div>
      <div class="rental-alert-actions">
        ${item.alert.level === 'formal' ? `<button type="button" class="button button-quiet" data-rental-letter="mise_en_demeure" data-rental-property="${item.id}">⚖ Mise en demeure</button>` : ''}
        <button type="button" class="button button-quiet" data-rental-letter="relance" data-rental-property="${item.id}">✉ Relance</button>
        <button type="button" class="button button-primary" data-rental-manage="${item.id}">🔑 Gestion location</button>
      </div>
    </div>`).join('');
  }

  const empty = $('#rentalsEmpty');
  const note = $('#rentalToolbarNote');
  if (!items.length) {
    if (empty) empty.hidden = false;
    container.innerHTML = '';
    if (note) note.textContent = '';
    return;
  }
  if (empty) empty.hidden = true;
  const query = (state.rentalSearch || '').trim().toLowerCase();
  const visible = items.filter(item => {
    if (!query) return true;
    const tenant = item.current_tenant || {};
    const haystack = [item.name, item.address, item.owner_names, item.lease_type, tenant.full_name, tenant.first_name, tenant.last_name, tenant.tenant_email]
      .filter(Boolean).join(' ').toLowerCase();
    return haystack.includes(query);
  });
  if (note) note.textContent = query ? `${visible.length} bien${visible.length > 1 ? 's' : ''} sur ${items.length}` : `${items.length} bien${items.length > 1 ? 's' : ''} en location`;
  container.innerHTML = visible.length
    ? visible.map(rentalCardHtml).join('')
    : `<p class="rental-no-result">Aucun bien, locataire ou adresse ne correspond à « ${escapeHtml(state.rentalSearch)} ».</p>`;
}

function handleRentalCardActions(event) {
  const manage = event.target.closest('[data-rental-manage]');
  if (manage) { openRental(manage.dataset.rentalManage); return; }
  const pay = event.target.closest('[data-rental-pay]');
  if (pay) { openRentPayment(Number(pay.dataset.rentalPay), pay.dataset.rentalPeriod); return; }
  const editButton = event.target.closest('[data-rental-payment-edit]');
  if (editButton) {
    openRentPayment(Number(editButton.dataset.rentalProperty), editButton.dataset.rentalPeriod, Number(editButton.dataset.rentalPaymentEdit));
    return;
  }
  const deleteButton = event.target.closest('[data-rental-payment-delete]');
  if (deleteButton) { deleteRentPayment(Number(deleteButton.dataset.rentalPaymentDelete)); return; }
  const letterButton = event.target.closest('[data-rental-letter]');
  if (letterButton) { openRentalLetter(Number(letterButton.dataset.rentalProperty), letterButton.dataset.rentalLetter); return; }
  const archiveOpen = event.target.closest('[data-rental-archive-open]');
  if (archiveOpen) { openRentArchive(Number(archiveOpen.dataset.rentalArchiveOpen)); return; }
  const unarchiveButton = event.target.closest('[data-rental-unarchive]');
  if (unarchiveButton) { unarchiveRentYear(Number(unarchiveButton.dataset.rentalProperty), Number(unarchiveButton.dataset.rentalUnarchive)); return; }
}

function rentalArchiveTileHtml(item, archive) {
  const unpaid = Array.isArray(archive.unpaid_months) ? archive.unpaid_months : [];
  const months = Number(archive.months_count || 0);
  const paidMonths = Number(archive.paid_months || 0);
  const monthsLabel = `${months} loyer${months > 1 ? 's' : ''} · ${paidMonths} payé${paidMonths > 1 ? 's' : ''}${unpaid.length ? ` · ${unpaid.length} impayé${unpaid.length > 1 ? 's' : ''}` : ''}`;
  const unpaidHtml = unpaid.length
    ? `<div class="rental-archive-unpaid"><strong>Loyers impayés repris sur l’archive (${unpaid.length})</strong><ul>${unpaid.map(entry => `<li><span>${escapeHtml(entry.label || rentalPeriodLabel(entry.period))}</span><span>${entry.status === 'partial' ? `reçu ${money(entry.amount)} · ` : ''}reste ${money(entry.remaining)}</span></li>`).join('')}</ul></div>`
    : '';
  const archivedDate = archive.archived_at ? String(archive.archived_at).slice(0, 10) : '';
  const archivedIso = /^\d{4}-\d{2}-\d{2}$/.test(archivedDate) ? archivedDate : '';
  const metaBits = [
    archive.tenant_name ? `Locataire : ${escapeHtml(archive.tenant_name)}` : '',
    archivedIso ? `archivée le ${fmtDate(archivedIso)}` : '',
  ].filter(Boolean).join(' · ');
  return `<article class="rental-archive-tile ${unpaid.length ? 'has-unpaid' : ''}">
    <div class="rental-archive-top">
      <div><span class="rental-archive-kicker">ANNÉE ARCHIVÉE</span><strong class="rental-archive-year">${escapeHtml(String(archive.year))}</strong>${metaBits ? `<small>${metaBits}</small>` : ''}</div>
      <button type="button" class="button button-quiet" data-rental-unarchive="${escapeHtml(String(archive.year))}" data-rental-property="${item.id}">Désarchiver</button>
    </div>
    <div class="rental-archive-total">
      <span>Total versé par le locataire</span>
      <strong>${money(archive.total_paid)}</strong>
      <small>${monthsLabel}${Number(archive.total_expected || 0) > 0 ? ` · attendu ${money(archive.total_expected)}` : ''}</small>
    </div>
    ${unpaidHtml}
  </article>`;
}

function rentArchiveYearStats(item, year) {
  const periods = (item.periods || []).filter(entry => String(entry.period || '').startsWith(`${year}-`) && entry.status !== 'upcoming');
  const paid = periods.filter(entry => entry.status === 'paid');
  const unpaid = periods.filter(entry => entry.status === 'unpaid' || entry.status === 'partial');
  const totalPaid = Math.round(periods.reduce((sum, entry) => sum + Number(entry.amount || 0), 0) * 100) / 100;
  const totalExpected = Math.round(periods.reduce((sum, entry) => sum + Number(entry.expected || 0), 0) * 100) / 100;
  const unpaidTotal = Math.round(unpaid.reduce((sum, entry) => sum + Number(entry.remaining || 0), 0) * 100) / 100;
  return { periods, paid, unpaid, totalPaid, totalExpected, unpaidTotal };
}

function openRentArchive(propertyId) {
  const item = findRentalProperty(propertyId);
  if (!item) return;
  const years = Array.isArray(item.archivable_years) ? item.archivable_years : [];
  if (!years.length) {
    showToast('Aucune année complète à archiver pour ce bien.', true);
    return;
  }
  state.rentalArchive = { propertyId: item.id, item };
  const form = $('#rentArchiveForm');
  if (!form) return;
  form.reset();
  $('#rentArchiveError').textContent = '';
  $('#rentArchiveSubtitle').textContent = `${item.name}${item.current_tenant ? ` · ${item.current_tenant.full_name}` : ''}`;
  $('#rentArchiveYear').innerHTML = years.map(year => `<option value="${year}">${year}</option>`).join('');
  renderRentArchiveRecap();
  $('#rentArchiveModal').showModal();
}

function renderRentArchiveRecap() {
  const context = state.rentalArchive;
  const container = $('#rentArchiveRecap');
  if (!context || !container) return;
  const year = Number($('#rentArchiveYear').value);
  if (!year) {
    container.innerHTML = '<span class="recap-ok">Choisissez une année.</span>';
    return;
  }
  const stats = rentArchiveYearStats(context.item, year);
  if (!stats.periods.length) {
    container.innerHTML = `<strong>Année ${year}</strong><p class="recap-ok">Aucun loyer suivi pour cette année.</p>`;
    return;
  }
  const unpaidHtml = stats.unpaid.length
    ? `<div class="recap-unpaid"><strong>${stats.unpaid.length} loyer${stats.unpaid.length > 1 ? 's' : ''} impayé${stats.unpaid.length > 1 ? 's' : ''} — repris sur la tuile d’archive :</strong><ul>${stats.unpaid.map(entry => `<li>${escapeHtml(entry.label || rentalPeriodLabel(entry.period))} : ${entry.status === 'partial' ? `reçu ${money(entry.amount)} · ` : ''}reste ${money(entry.remaining)}</li>`).join('')}</ul></div>`
    : '<p class="recap-ok">✓ Tous les loyers de l’année sont soldés.</p>';
  container.innerHTML = `<strong>Année ${year}</strong> — ${stats.periods.length} loyer${stats.periods.length > 1 ? 's' : ''} · ${stats.paid.length} payé${stats.paid.length > 1 ? 's' : ''}`
    + `<span class="recap-total">${money(stats.totalPaid)} versés par le locataire</span>`
    + `<span>Attendu : ${money(stats.totalExpected)}${stats.unpaidTotal > 0 ? ` · restant dû ${money(stats.unpaidTotal)}` : ''}</span>`
    + unpaidHtml;
}

async function saveRentArchive(event) {
  event.preventDefault();
  const context = state.rentalArchive;
  if (!context) return;
  const year = Number($('#rentArchiveYear').value);
  if (!year) {
    $('#rentArchiveError').textContent = 'Choisissez une année à archiver.';
    return;
  }
  const button = $('#rentArchiveSubmit');
  if (button) button.disabled = true;
  $('#rentArchiveError').textContent = '';
  try {
    const archive = await api(`/api/properties/${context.propertyId}/rent-archives`, {
      method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({ year }),
    });
    $('#rentArchiveModal').close();
    state.rentalArchive = null;
    showToast(`Année ${archive.year} archivée · ${money(archive.total_paid)} versés par le locataire.`);
    await loadRentals();
  } catch (error) {
    $('#rentArchiveError').textContent = error.message;
  } finally {
    if (button) button.disabled = false;
  }
}

async function unarchiveRentYear(propertyId, year) {
  if (!confirm(`Désarchiver l’année ${year} ? Le tableau des paiements de cette année réapparaîtra.`)) return;
  try {
    await api(`/api/properties/${propertyId}/rent-archives/${year}`, { method: 'DELETE' });
    showToast(`Année ${year} désarchivée.`);
    await loadRentals();
  } catch (error) {
    showToast(error.message, true);
  }
}

function openRentPayment(propertyId, period, paymentId = null) {
  const item = findRentalProperty(propertyId);
  if (!item || !item.current_tenant) {
    showToast('Aucun locataire actuel pour ce bien : renseignez-le dans la gestion location.', true);
    return;
  }
  const form = $('#rentPaymentForm');
  if (!form) return;
  form.reset();
  $('#rentPaymentError').textContent = '';
  const entry = (item.periods || []).find(candidate => candidate.period === period);
  const editing = paymentId
    ? (item.periods || []).map(candidate => candidate.payment).find(payment => payment && Number(payment.id) === Number(paymentId))
    : null;
  // « Compléter » : un paiement partiel existe déjà ; le montant saisi s'ajoute à celui déjà reçu.
  const topUp = !editing && Boolean(entry && entry.payment && entry.status === 'partial');
  state.rentalPayment = { propertyId: Number(propertyId), period, paymentId: editing ? editing.id : null, add: topUp };
  const expected = Number((editing ? editing.expected_amount : null) ?? (entry ? entry.expected : (item.monthly_expected ?? item.effective_rent)) ?? 0);
  const alreadyPaid = Number(editing ? editing.amount : (entry ? entry.amount : 0) || 0);
  const remaining = Math.max(0, Math.round((expected - alreadyPaid) * 100) / 100);
  $('#rentPaymentTitle').textContent = editing ? 'Modifier le paiement du loyer' : (topUp ? 'Compléter le paiement du loyer' : 'Enregistrer le paiement du loyer');
  $('#rentPaymentSubmit').textContent = editing ? 'Enregistrer les modifications' : (topUp ? 'Ajouter ce montant' : 'Enregistrer le paiement');
  form.elements.period.value = period;
  form.elements.expected_display.value = numberFmt(expected, 2);
  form.elements.amount.value = String(editing ? editing.amount : (remaining > 0 ? remaining : expected));
  form.elements.method.value = editing ? (editing.method || '') : 'Virement';
  form.elements.note.value = editing ? (editing.note || '') : '';
  frDateSet(form.elements.paid_date, editing ? (editing.paid_date || '') : new Date().toISOString().slice(0, 10));
  const label = entry ? entry.label : (editing ? editing.period_label : rentalPeriodLabel(period));
  const dueText = entry && entry.due_date ? ` · échéance du ${fmtDate(entry.due_date)}` : '';
  const amountHint = editing
    ? `total reçu pour le mois : ${money(editing.amount)}`
    : (topUp ? `déjà reçu ${money(alreadyPaid)} · reste à recevoir ${money(remaining)} — le montant saisi s’ajoute au paiement existant` : `reste à recevoir ${money(remaining)}`);
  const prorataText = entry && entry.prorated ? ` · mois d’entrée au prorata (${entry.prorated_days}/${entry.prorated_month_days} jours)` : '';
  const chargesText = Number(item.rent_charges || 0) > 0 ? ` · loyer + ${money(item.rent_charges)} de charges locatives` : '';
  $('#rentPaymentContext').textContent = `${item.name} · ${item.current_tenant.full_name} · loyer de ${label}${chargesText}${dueText}${prorataText} · ${amountHint}`;
  $('#rentPaymentModal').showModal();
}

async function saveRentPayment(event) {
  event.preventDefault();
  const form = event.currentTarget;
  const context = state.rentalPayment;
  if (!context) return;
  const rawAmount = form.elements.amount.value;
  const amount = rawAmount === '' ? null : Number(rawAmount);
  if (amount === null || Number.isNaN(amount) || amount < 0) {
    $('#rentPaymentError').textContent = 'Indiquez un montant reçu valide (0 ou plus).';
    return;
  }
  const paidDate = frDateGet(form.elements.paid_date);
  if (form.elements.paid_date.value && !paidDate) {
    $('#rentPaymentError').textContent = 'La date du paiement est invalide (format jj/mm/aaaa).';
    return;
  }
  if (paidDate && paidDate > new Date().toISOString().slice(0, 10)) {
    $('#rentPaymentError').textContent = 'La date du paiement ne peut pas être dans le futur.';
    return;
  }
  const extra = { amount, paid_date: paidDate, method: form.elements.method.value, note: form.elements.note.value };
  $('#rentPaymentError').textContent = '';
  try {
    if (context.paymentId) {
      await api(`/api/rent-payments/${context.paymentId}`, {
        method: 'PUT', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(extra),
      });
      showToast('Paiement modifié.');
    } else {
      await api(`/api/properties/${context.propertyId}/rent-payments`, {
        method: 'POST', headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({ period: context.period, add: Boolean(context.add), ...extra }),
      });
      showToast(context.add ? 'Complément de paiement ajouté.' : 'Paiement du loyer enregistré.');
    }
    $('#rentPaymentModal').close();
    state.rentalPayment = null;
    await loadRentals();
    if ($('#view-patrimoine').classList.contains('active')) await loadProperties();
    if ($('#rentalModal').open) await reloadRental(state.rentalPropertyId);
  } catch (error) {
    $('#rentPaymentError').textContent = error.message;
  }
}

async function deleteRentPayment(paymentId) {
  if (!confirm('Supprimer ce paiement enregistré ? Le mois redeviendra « non enregistré ».')) return;
  try {
    await api(`/api/rent-payments/${paymentId}`, { method: 'DELETE' });
    showToast('Paiement supprimé.');
    await loadRentals();
    if ($('#rentalModal').open) await reloadRental(state.rentalPropertyId);
  } catch (error) {
    showToast(error.message, true);
  }
}

function rentalEmailValid(value) {
  return /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(String(value || '').trim());
}

function currentRentalLetter() {
  const context = state.rentalLetter;
  if (!context?.letter) return null;
  const subjectField = $('#rentalLetterSubject');
  const textField = $('#rentalLetterText');
  return {
    ...context.letter,
    subject: subjectField ? subjectField.value : (context.letter.subject || ''),
    body: textField ? textField.value : (context.letter.body || ''),
  };
}

function syncRentalLetterFields() {
  const letter = currentRentalLetter();
  if (!letter) return;
  state.rentalLetter.letter = letter;
  const status = $('#rentalLetterStatus');
  if (status) status.textContent = '';
}

function restoreRentalLetter() {
  const context = state.rentalLetter;
  if (!context?.generated) return;
  const subjectField = $('#rentalLetterSubject');
  const textField = $('#rentalLetterText');
  if (subjectField) subjectField.value = context.generated.subject || '';
  if (textField) textField.value = context.generated.body || '';
  context.letter = { ...context.letter, subject: context.generated.subject || '', body: context.generated.body || '' };
  const status = $('#rentalLetterStatus');
  if (status) status.textContent = 'Texte généré à partir du modèle rétabli.';
}

function updateRentalLetterActions() {
  const context = state.rentalLetter;
  const letter = context?.letter;
  const sendButton = $('#sendRentalLetter');
  const printButton = $('#printRentalLetter');
  const hint = $('#rentalLetterSendHint');
  if (printButton) {
    printButton.disabled = false;
    printButton.title = 'Imprimer le courrier (toujours disponible)';
  }
  const email = String(letter?.meta?.tenant_email || '').trim();
  const valid = rentalEmailValid(email);
  if (sendButton) {
    sendButton.disabled = !valid;
    sendButton.title = valid
      ? `Envoyer à ${email}`
      : (email
        ? `L’adresse e-mail « ${email} » du locataire n’est pas valide (à corriger dans la gestion location).`
        : 'Le locataire n’a pas d’adresse e-mail (à renseigner dans la gestion location).');
  }
  if (hint) {
    hint.className = valid ? 'letter-send-hint' : 'letter-send-hint unavailable';
    if (valid) hint.textContent = `Envoi par e-mail activé vers ${email}. Vous pouvez toujours modifier le texte, imprimer ou télécharger le courrier.`;
    else if (email) hint.textContent = `L’adresse e-mail du locataire (« ${email} ») n’est pas valide : corrigez-la dans la gestion location pour activer l’envoi. L’impression reste disponible.`;
    else hint.textContent = 'Le locataire n’a pas d’adresse e-mail : l’envoi par e-mail est désactivé. L’impression reste toujours disponible (ou renseignez l’e-mail dans la gestion location).';
  }
}

function rentalLetterParams() {
  const context = state.rentalLetter;
  const params = new URLSearchParams({ type: context.type });
  if (context.type === 'renon') {
    params.set('reason', $('#renonReason').value || 'vente');
    const iso = frDateGet($('#renonNoticeEnd'));
    if (iso) params.set('notice_end', iso);
    const details = $('#renonDetails').value.trim();
    if (details) params.set('details', details);
  }
  return params.toString();
}

async function loadRentalLetter() {
  const context = state.rentalLetter;
  if (!context) return;
  const errorBox = $('#rentalLetterError');
  if (errorBox) errorBox.textContent = '';
  const subjectField = $('#rentalLetterSubject');
  const textField = $('#rentalLetterText');
  if (subjectField) subjectField.value = '';
  if (textField) textField.value = '';
  try {
    const data = await api(`/api/properties/${context.propertyId}/letter?${rentalLetterParams()}`);
    context.letter = data;
    context.generated = { subject: data.subject || '', body: data.body || '' };
    $('#rentalLetterTitle').textContent = data.title || 'Courrier';
    $('#rentalLetterSubtitle').textContent = `${context.propertyName || ''}${data.meta?.tenant_name ? ` · ${data.meta.tenant_name}` : ''}`;
    if (subjectField) subjectField.value = data.subject || '';
    if (textField) textField.value = data.body || '';
    const renonOptions = $('#renonOptions');
    if (renonOptions) renonOptions.hidden = context.type !== 'renon';
    if (context.type === 'renon') {
      frDateSet($('#renonNoticeEnd'), data.meta?.notice_end || '');
      if (data.meta?.reason) $('#renonReason').value = data.meta.reason;
    }
    const status = $('#rentalLetterStatus');
    if (status) status.textContent = '';
    updateRentalLetterActions();
  } catch (error) {
    if (errorBox) errorBox.textContent = error.message;
    context.letter = null;
    if (subjectField) subjectField.value = '';
    if (textField) textField.value = '';
    const sendButton = $('#sendRentalLetter');
    if (sendButton) sendButton.disabled = true;
    const hint = $('#rentalLetterSendHint');
    if (hint) { hint.className = 'letter-send-hint unavailable'; hint.textContent = ''; }
  }
}

async function openRentalLetter(propertyId, type) {
  const item = findRentalProperty(propertyId);
  if (!item) return;
  if (!item.current_tenant) {
    showToast('Aucun locataire enregistré pour ce bien.', true);
    return;
  }
  state.rentalLetter = { propertyId: Number(propertyId), type, propertyName: item.name, letter: null, generated: null };
  const renonOptions = $('#renonOptions');
  if (renonOptions) renonOptions.hidden = type !== 'renon';
  $('#renonReason').value = 'vente';
  $('#renonDetails').value = '';
  frDateSet($('#renonNoticeEnd'), '');
  $('#rentalLetterSubject').value = '';
  $('#rentalLetterText').value = '';
  $('#rentalLetterError').textContent = '';
  $('#rentalLetterStatus').textContent = '';
  $('#rentalLetterSendHint').textContent = '';
  $('#rentalLetterModal').showModal();
  await loadRentalLetter();
  if (type !== 'renon') $('#renonOptions').hidden = true;
}

async function regenerateRentalLetter() {
  if (!state.rentalLetter) return;
  $('#rentalLetterStatus').textContent = '';
  await loadRentalLetter();
}

function rentalLetterAsText() {
  const letter = currentRentalLetter();
  if (!letter) return '';
  return `${letter.subject || ''}\n\n${letter.body || ''}`;
}

async function copyRentalLetter() {
  const textValue = rentalLetterAsText();
  if (!textValue) return;
  const status = $('#rentalLetterStatus');
  try {
    await navigator.clipboard.writeText(textValue);
    if (status) status.textContent = 'Courrier copié dans le presse-papiers.';
    showToast('Courrier copié.');
  } catch (error) {
    const area = document.createElement('textarea');
    area.value = textValue;
    area.style.position = 'fixed';
    area.style.opacity = '0';
    document.body.append(area);
    area.select();
    try {
      document.execCommand('copy');
      if (status) status.textContent = 'Courrier copié.';
    } catch (copyError) {
      $('#rentalLetterError').textContent = 'Copie impossible : sélectionnez le texte et copiez-le manuellement.';
    }
    area.remove();
  }
}

function downloadRentalLetter() {
  const letter = currentRentalLetter();
  if (!letter) return;
  const blob = new Blob([rentalLetterAsText()], { type: 'text/plain;charset=utf-8' });
  const url = URL.createObjectURL(blob);
  const link = document.createElement('a');
  link.href = url;
  const slug = String(state.rentalLetter.propertyName || 'bien').replace(/[^a-z0-9]+/gi, '-').toLowerCase();
  link.download = `courrier-${letter.type}-${slug}.txt`;
  document.body.append(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

function printRentalLetter() {
  const letter = currentRentalLetter();
  if (!letter) return;
  const printWindow = window.open('', '_blank', 'width=820,height=920');
  if (!printWindow) {
    $('#rentalLetterError').textContent = 'La fenêtre d’impression a été bloquée par le navigateur.';
    return;
  }
  printWindow.document.write(`<!doctype html><html lang="fr"><head><meta charset="utf-8"><title>${escapeHtml(letter.subject || 'Courrier')}</title><style>body{font-family:Arial,Helvetica,sans-serif;font-size:12pt;line-height:1.55;margin:2.2cm;color:#111}pre{white-space:pre-wrap;font-family:inherit;margin:0}h1{font-size:12pt;font-weight:700;margin:0 0 1.4cm}</style></head><body><h1>${escapeHtml(letter.subject || '')}</h1><pre>${escapeHtml(letter.body || '')}</pre></body></html>`);
  printWindow.document.close();
  printWindow.focus();
  printWindow.print();
}

async function sendRentalLetter() {
  const context = state.rentalLetter;
  const letter = currentRentalLetter();
  if (!context || !letter) return;
  const status = $('#rentalLetterStatus');
  const errorBox = $('#rentalLetterError');
  const button = $('#sendRentalLetter');
  if (button) button.disabled = true;
  if (status) status.textContent = 'Envoi en cours…';
  if (errorBox) errorBox.textContent = '';
  try {
    const payload = {
      type: context.type,
      reason: $('#renonReason').value,
      notice_end: frDateGet($('#renonNoticeEnd')),
      details: $('#renonDetails').value,
      subject: letter.subject,
      body: letter.body,
    };
    const data = await api(`/api/properties/${context.propertyId}/letter/send`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload),
    });
    if (status) status.textContent = data.message || 'Courrier envoyé.';
    showToast('Courrier envoyé au locataire.');
  } catch (error) {
    if (status) status.textContent = '';
    if (errorBox) errorBox.textContent = `${error.message}${error.data?.conseil ? ` ${error.data.conseil}` : ''}`;
    showToast('Envoi impossible.', true);
  } finally {
    updateRentalLetterActions();
  }
}

/* ---- Paramètres : thème de l’application et configuration e-mail ---- */
function applyTheme(theme, persistLocal = true) {
  const normalized = theme === 'dark' ? 'dark' : 'light';
  if (normalized === 'dark') document.documentElement.dataset.theme = 'dark';
  else delete document.documentElement.dataset.theme;
  if (persistLocal) {
    try { localStorage.setItem('gestimenage-theme', normalized); } catch (e) { /* stockage indisponible */ }
  }
  $$('[data-theme-choice]').forEach(button => {
    const active = button.dataset.themeChoice === normalized;
    button.classList.toggle('active', active);
    button.setAttribute('aria-pressed', active ? 'true' : 'false');
  });
  const badge = $('#themeBadge');
  if (badge) badge.textContent = normalized === 'dark' ? 'SOMBRE' : 'CLAIR';
}

async function chooseTheme(theme) {
  applyTheme(theme);
  const status = $('#themeStatus');
  if (state.readOnly) {
    // Démo : le thème change à l’écran pour la visite, sans être enregistré.
    if (status) status.textContent = 'Mode démo : thème appliqué pour la visite (non enregistré).';
    showToast(theme === 'dark' ? 'Thème sombre (aperçu, non enregistré).' : 'Thème clair (aperçu, non enregistré).');
    return;
  }
  if (status) status.textContent = 'Enregistrement…';
  try {
    const settings = await api('/api/settings', {
      method: 'PUT', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({theme}),
    });
    state.settings = settings;
    state.settingsLoaded = true;
    if (status) status.textContent = 'Thème enregistré.';
    showToast(theme === 'dark' ? 'Thème sombre activé.' : 'Thème clair activé.');
  } catch (error) {
    if (status) status.textContent = error.message;
    showToast(error.message, true);
  }
}

const PALETTE_LABELS = {
  emeraude: 'Émeraude',
  rose: 'Rose poudré',
  lavande: 'Lavande',
  ambre: 'Ambre',
  ocean: 'Océan',
  custom: 'Personnalisée',
};
const PALETTE_COLORS_FALLBACK = { accent: '#14856b', soft: '#e9f5ef', ink: '#18332e' };
let customPaletteSaveTimer = null;
let customPalettePending = false;
let paletteRequestSeq = 0;

function paletteCustomDefaults() {
  return { ...PALETTE_COLORS_FALLBACK, ...(state.settings?.palette_custom_default || {}) };
}

function paletteCustomEngineColors(colors) {
  const fallback = paletteCustomDefaults();
  const source = colors && typeof colors === 'object' ? colors : {};
  if (window.GestiPalette?.normalizeColors) {
    return window.GestiPalette.normalizeColors(source, fallback);
  }
  const pick = (value, key) => (/^#[0-9a-fA-F]{6}$/.test(String(value || '')) ? String(value).toLowerCase() : fallback[key]);
  return {
    accent: pick(source.accent, 'accent'),
    soft: pick(source.soft, 'soft'),
    ink: pick(source.ink, 'ink'),
  };
}

function paletteCustomCardSwatches(colors) {
  const paint = (selector, values) => {
    const items = $$(`${selector} i`);
    values.forEach((value, index) => { if (items[index]) items[index].style.background = value; });
  };
  paint('#paletteCustomSwatches', [colors.soft, colors.accent, colors.ink]);
  paint('#paletteCustomDark', [colors.ink, colors.accent, colors.soft]);
}

function paletteCustomFillFields(colors, force = false) {
  const pairs = [
    ['paletteCustomAccent', 'paletteCustomAccentHex', colors.accent],
    ['paletteCustomSoft', 'paletteCustomSoftHex', colors.soft],
    ['paletteCustomInk', 'paletteCustomInkHex', colors.ink],
  ];
  pairs.forEach(([colorId, hexId, value]) => {
    const colorField = document.getElementById(colorId);
    const hexField = document.getElementById(hexId);
    // Ne réécrit pas un champ qui affiche déjà la couleur : évite de déplacer le curseur pendant la saisie.
    if (colorField && (force || String(colorField.value).toLowerCase() !== value)) colorField.value = value;
    if (hexField && (force || String(hexField.value).toLowerCase() !== value)) hexField.value = value;
  });
}

function paletteCustomFromFields() {
  const read = id => document.getElementById(id)?.value || '';
  return paletteCustomEngineColors({
    accent: read('paletteCustomAccent'),
    soft: read('paletteCustomSoft'),
    ink: read('paletteCustomInk'),
  });
}

function applyPalette(palette, persistLocal = true, customColors = null, forceFill = false) {
  const normalized = Object.prototype.hasOwnProperty.call(PALETTE_LABELS, palette) ? palette : 'emeraude';
  const stored = paletteCustomEngineColors(customColors || state.paletteCustomColors || state.settings?.palette_custom || paletteCustomDefaults());
  state.paletteCustomColors = stored;
  const colors = stored;
  if (window.GestiPalette?.apply) {
    window.GestiPalette.apply(normalized, colors, persistLocal);
  } else {
    document.documentElement.dataset.palette = normalized;
    if (persistLocal) {
      try {
        localStorage.setItem('gestimenage-palette', normalized);
        localStorage.setItem('gestimenage-palette-colors', JSON.stringify(colors));
      } catch (error) { /* stockage indisponible */ }
    }
  }
  $$('[data-palette-choice]').forEach(button => {
    const active = button.dataset.paletteChoice === normalized;
    button.classList.toggle('active', active);
    button.setAttribute('aria-pressed', active ? 'true' : 'false');
  });
  const badge = $('#paletteBadge');
  if (badge) badge.textContent = (PALETTE_LABELS[normalized] || 'Émeraude').toUpperCase();
  paletteCustomCardSwatches(colors);
  const editor = $('#paletteCustomEditor');
  if (editor) editor.hidden = normalized !== 'custom';
  if (normalized === 'custom') paletteCustomFillFields(colors, forceFill);
  return colors;
}

async function choosePalette(palette) {
  if (!Object.prototype.hasOwnProperty.call(PALETTE_LABELS, palette)) return;
  if (palette !== 'custom' && customPalettePending) {
    // Une couleur vient d’être réglée : on l’enregistre avant de quitter « Personnalisée ».
    clearTimeout(customPaletteSaveTimer);
    customPalettePending = false;
    await saveCustomPalette();
  }
  let colors = null;
  if (palette === 'custom') {
    // Les couleurs choisies par l’utilisateur sont conservées : on ne repart de la palette
    // affichée que la toute première fois, quand aucune couleur personnalisée n’a été enregistrée.
    const hasSaved = Boolean(state.settings?.palette_custom_saved) || Boolean(state.paletteCustomDirty);
    const savedColors = state.paletteCustomDirty && state.paletteCustomColors
      ? state.paletteCustomColors
      : (state.settings?.palette_custom || state.paletteCustomColors);
    if (hasSaved && savedColors) {
      colors = paletteCustomEngineColors(savedColors);
    } else {
      const activeButton = $('.palette-option.active');
      if (activeButton && activeButton.dataset.paletteChoice !== 'custom') {
        colors = paletteCustomEngineColors({
          accent: activeButton.dataset.paletteAccent,
          soft: activeButton.dataset.paletteSoft,
          ink: activeButton.dataset.paletteInk,
        });
      } else {
        colors = paletteCustomEngineColors(paletteCustomDefaults());
      }
    }
    state.paletteCustomColors = colors;
  }
  const applied = applyPalette(palette, true, colors, true);
  const status = $('#paletteStatus');
  if (status) status.textContent = 'Enregistrement…';
  const customStatus = $('#paletteCustomStatus');
  if (customStatus) customStatus.textContent = '';
  clearTimeout(customPaletteSaveTimer);
  customPalettePending = false;
  const token = ++paletteRequestSeq;
  try {
    const payload = palette === 'custom' ? { palette, palette_custom: applied } : { palette };
    const settings = await api('/api/settings', {
      method: 'PUT', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(payload),
    });
    if (token !== paletteRequestSeq) return; // une sauvegarde plus récente a pris le relais
    state.settings = settings;
    state.settingsLoaded = true;
    if (palette === 'custom' && !customPalettePending) {
      state.paletteCustomColors = paletteCustomEngineColors(settings.palette_custom || applied);
    }
    if (status) status.textContent = palette === 'custom' ? 'Palette personnalisée enregistrée.' : 'Palette enregistrée.';
    showToast(palette === 'custom' ? 'Palette personnalisée appliquée.' : `Palette « ${PALETTE_LABELS[palette]} » appliquée.`);
  } catch (error) {
    if (status) status.textContent = error.message;
    showToast(error.message, true);
  }
}

function handlePaletteCustomInput(sourceId, immediate = false) {
  const isHex = sourceId.endsWith('Hex');
  const colorId = isHex ? sourceId.replace(/Hex$/, '') : sourceId;
  const colorField = document.getElementById(colorId);
  const hexField = document.getElementById(`${colorId}Hex`);
  if (isHex) {
    const value = (hexField?.value || '').trim();
    if (!/^#[0-9a-fA-F]{6}$/.test(value)) return; // saisie incomplète : on attend une couleur valide
    if (colorField) colorField.value = value.toLowerCase();
    if (hexField) hexField.value = value.toLowerCase();
  } else if (hexField) {
    hexField.value = colorField?.value || '';
  }
  const colors = paletteCustomFromFields();
  state.paletteCustomDirty = true;
  applyPalette('custom', true, colors);
  if (immediate) {
    // Validation (fermeture du sélecteur, blur, Entrée) : enregistrement sans attendre.
    clearTimeout(customPaletteSaveTimer);
    customPalettePending = false;
    saveCustomPalette();
  } else {
    scheduleCustomPaletteSave();
  }
}

function scheduleCustomPaletteSave() {
  clearTimeout(customPaletteSaveTimer);
  customPalettePending = true;
  customPaletteSaveTimer = setTimeout(() => {
    customPalettePending = false;
    saveCustomPalette();
  }, 450);
}

async function saveCustomPalette() {
  clearTimeout(customPaletteSaveTimer);
  customPalettePending = false;
  const colors = paletteCustomFromFields();
  state.paletteCustomColors = colors;
  const status = $('#paletteStatus');
  const customStatus = $('#paletteCustomStatus');
  if (customStatus) customStatus.textContent = 'Enregistrement…';
  const token = ++paletteRequestSeq;
  try {
    const settings = await api('/api/settings', {
      method: 'PUT', headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({ palette: 'custom', palette_custom: colors }),
    });
    if (token !== paletteRequestSeq) return;
    state.settings = settings;
    state.settingsLoaded = true;
    if (status) status.textContent = 'Palette personnalisée enregistrée.';
    if (customStatus) customStatus.textContent = 'Couleurs enregistrées.';
  } catch (error) {
    if (customStatus) customStatus.textContent = '';
    if (status) status.textContent = error.message;
    showToast(error.message, true);
  }
}

function resetPaletteCustom() {
  const defaults = paletteCustomEngineColors(paletteCustomDefaults());
  clearTimeout(customPaletteSaveTimer);
  customPalettePending = false;
  state.paletteCustomColors = defaults;
  state.paletteCustomDirty = true;
  applyPalette('custom', true, defaults, true);
  saveCustomPalette();
}

/* ---- Gestion des emprunts ---- */
const LOAN_TYPE_OPTIONS = ['Voiture', 'Véhicule / Moto', 'Appartement', 'Maison', 'Terrain', 'Immeuble', 'Travaux / Rénovation', 'Études', 'Autre'];
const LOAN_RENTING_TYPE_OPTIONS = ['Voiture', 'Véhicule / Moto'];
const LOAN_RENTING_MAX_MONTHS = 60;

function loanMonthlyRate(loan) {
  const rate = Number(loan?.interest_rate || 0);
  return Math.max(0, rate) / 100 / 12;
}

function loanAnnuityMonthly(principal, annualRate, months) {
  const value = Number(principal || 0);
  const count = Math.round(Number(months || 0));
  if (!(value > 0) || !(count > 0)) return 0;
  const rate = Math.max(0, Number(annualRate || 0)) / 100 / 12;
  if (rate <= 0) return Math.round(value / count * 100) / 100;
  return Math.round(value * rate / (1 - Math.pow(1 + rate, -count)) * 100) / 100;
}

function loanRentingPayment(principal, annualRate, months, residual, firstRent = 0) {
  const value = Number(principal || 0);
  const residualValue = Math.max(0, Number(residual || 0));
  const first = Math.max(0, Number(firstRent || 0));
  const count = Math.round(Number(months || 0));
  if (!(value > 0) || !(count > 0)) return 0;
  const amortized = value - residualValue;
  if (!(amortized > 0)) return 0;
  // Le premier loyer est hors capital : c’est un apport versé avant les loyers, qui n’amortit rien.
  // Il occupe la première échéance ; les loyers mensuels couvrent tout le capital sur les échéances restantes.
  const monthlyCount = first > 0 && count > 1 ? count - 1 : count;
  if (!(monthlyCount > 0)) return 0;
  const rate = Math.max(0, Number(annualRate || 0)) / 100 / 12;
  if (rate <= 0) return Math.round(amortized / monthlyCount * 100) / 100;
  const discount = Math.pow(1 + rate, -monthlyCount);
  return Math.round((value - residualValue * discount) * rate / (1 - discount) * 100) / 100;
}

// Taux annuel implicite d’un financement — formule TAUX d’Excel :
// =TAUX(nb de loyers; loyer; montant à financer; −valeur de rachat) × 12, résolue par dichotomie.
// Renvoie null si le loyer ne couvre pas le capital au taux 0 %.
function loanImpliedRate(principal, monthly, months, residual = 0) {
  const value = Number(principal || 0);
  const payment = Number(monthly || 0);
  const count = Math.round(Number(months || 0));
  const buyout = Math.max(0, Number(residual || 0));
  if (!(value > 0) || !(payment > 0) || !(count > 0)) return null;
  const presentValue = rate => {
    if (rate <= 0) return payment * count + buyout;
    const factor = Math.pow(1 + rate, -count);
    return payment * (1 - factor) / rate + buyout * factor;
  };
  const atZero = presentValue(0);
  if (atZero < value - 0.005) return null;
  if (atZero <= value + 0.005) return 0;
  let low = 0;
  let high = 1;
  while (presentValue(high) > value && high < 1e6) high *= 2;
  for (let step = 0; step < 200; step += 1) {
    const mid = (low + high) / 2;
    if (presentValue(mid) > value) low = mid; else high = mid;
    if (high - low < 1e-12) break;
  }
  const annual = (low + high) / 2 * 12 * 100;
  return annual < 0.001 ? 0 : Math.round(annual * 10000) / 10000;
}

// Répartition prévisionnelle des loyers mensuels (hors premier loyer apport) : à chaque échéance,
// les intérêts = capital restant × taux mensuel (décroissants) et le capital = loyer − intérêts
// (croissant). Reproduit la logique de l’échéancier du serveur.
function loanRentingSplit(principal, monthly, annualRate, months, residual, firstRent = 0) {
  const rate = Math.max(0, Number(annualRate || 0)) / 100 / 12;
  const payment = Math.max(0, Number(monthly || 0));
  const total = Math.max(0, Math.round(Number(months || 0)));
  const first = Math.max(0, Number(firstRent || 0));
  const count = first > 0 ? Math.max(0, total - 1) : total;
  const buyout = Math.min(Math.max(0, Number(residual || 0)), Number(principal || 0));
  const rows = [];
  if (!(payment > 0) || count <= 0) return rows;
  let balance = Number(principal || 0);
  for (let step = 0; step < count; step += 1) {
    if (balance <= buyout + 0.005) break;
    const interest = Math.round(balance * rate * 100) / 100;
    const capital = step === count - 1
      ? Math.round((balance - buyout) * 100) / 100
      : Math.round(Math.min(balance - buyout, Math.max(0, payment - interest)) * 100) / 100;
    if (capital <= 0 && interest >= payment) break;
    balance = Math.round(Math.max(buyout, balance - capital) * 100) / 100;
    rows.push({ interest, capital, payment: Math.round((interest + capital) * 100) / 100 });
  }
  return rows;
}

// TVA d’un montant hors taxe (affichage TVAC à titre indicatif : l’amortissement reste hors TVA).
function loanVatAmount(amount, vatRate) {
  return Math.round(Math.max(0, Number(amount || 0)) * Math.max(0, Number(vatRate || 0)) / 100 * 100) / 100;
}

function loanAddMonthsIso(iso, months) {
  if (!frIsIsoDate(iso)) return '';
  const [year, month, day] = iso.split('-').map(Number);
  const total = year * 12 + (month - 1) + Math.round(Number(months || 0));
  const targetYear = Math.floor(total / 12);
  const targetMonth = ((total % 12) + 12) % 12 + 1;
  const lastDay = new Date(targetYear, targetMonth, 0).getDate();
  return `${targetYear}-${String(targetMonth).padStart(2, '0')}-${String(Math.min(day, lastDay)).padStart(2, '0')}`;
}

function findLoan(id) {
  return (state.loans || []).find(item => item.id === Number(id));
}

function bindLoanEvents() {
  $('#openLoan')?.addEventListener('click', () => openLoan());
  $$('[data-new-loan]').forEach(button => button.addEventListener('click', () => openLoan()));
  $('#loanForm')?.addEventListener('submit', saveLoan);
  $('#loanForm')?.addEventListener('input', event => {
    if (['principal', 'interest_rate', 'duration_months', 'monthly_payment', 'insurance_monthly', 'file_fees', 'residual_value', 'first_rent', 'vat_rate'].includes(event.target.name)) updateLoanPreview(event.target.name !== 'interest_rate');
  });
  $('#loanForm')?.addEventListener('change', event => {
    if (event.target.name === 'financing_type') { applyLoanFinancingMode(); return; }
    if (event.target.name === 'start_date' || event.target.name === 'first_payment_date') handleLoanFormDates();
    updateLoanPreview(event.target.name !== 'interest_rate');
  });
  $('#computeLoanMonthly')?.addEventListener('click', computeLoanMonthly);
  $('#loanSearch')?.addEventListener('input', event => { state.loanSearch = event.target.value; renderLoans(); });
  $('#view-emprunts')?.addEventListener('click', handleLoanActions);
  $('#loanPaymentForm')?.addEventListener('submit', saveLoanPayment);
  $('#autoSplitLoanPayment')?.addEventListener('click', () => applyLoanPaymentSplit(true));
  ['amount', 'fees_part', 'insurance_part'].forEach(name => {
    $('#loanPaymentForm')?.elements[name]?.addEventListener('input', () => applyLoanPaymentSplit(false));
  });
}

async function loadLoans() {
  try {
    const [loans, properties] = await Promise.all([
      api('/api/loans'),
      api('/api/properties').catch(() => state.properties || []),
    ]);
    state.loans = Array.isArray(loans) ? loans : [];
    if (Array.isArray(properties)) state.properties = properties;
    renderLoans();
  } catch (error) {
    showToast(error.message, true);
  }
}

function renderLoans() {
  const loans = state.loans || [];
  const active = loans.filter(loan => loan.status !== 'settled');
  const settled = loans.filter(loan => loan.status === 'settled');
  const totalPrincipal = loans.reduce((sum, loan) => sum + Number(loan.principal || 0), 0);
  const activePrincipal = active.reduce((sum, loan) => sum + Number(loan.principal || 0), 0);
  const totalRemaining = loans.reduce((sum, loan) => sum + Number(loan.remaining || 0), 0);
  const paidCapital = loans.reduce((sum, loan) => sum + Number(loan.paid_capital || 0), 0);
  const activeMonthly = active.reduce((sum, loan) => sum + Number(loan.monthly_payment || 0), 0);
  const activeInsurance = active.reduce((sum, loan) => sum + Number(loan.insurance_monthly || 0), 0);
  const set = (id, value) => { const el = document.getElementById(id); if (el) el.textContent = value; };
  set('loanStatCount', String(loans.length));
  set('loanStatActive', `${active.length} en cours${settled.length ? ` · ${settled.length} remboursé${settled.length === 1 ? '' : 's'}` : ''}`);
  set('loanStatPrincipal', money(totalPrincipal));
  set('loanStatPrincipalSub', `${money(activePrincipal)} en cours · ${loans.length} emprunt${loans.length === 1 ? '' : 's'}`);
  set('loanStatRemaining', money(totalRemaining));
  set('loanStatRemainingSub', totalPrincipal > 0 ? `${Math.round(paidCapital / totalPrincipal * 100)} % du capital remboursé` : '0 % remboursé');
  set('loanStatMonthly', money(activeMonthly));
  set('loanStatMonthlySub', activeInsurance > 0 ? `+ ${money(activeInsurance)} d’assurance / mois` : 'hors assurance');

  // Filtre par emprunteur : tous, emprunts communs (foyer), membres.
  const hasCommon = loans.some(loan => loan.member_id === null || loan.member_id === undefined);
  const membersWithLoans = (state.members || []).filter(member => member.active && loans.some(loan => Number(loan.member_id) === Number(member.id)));
  if (state.loanMember !== 'all' && state.loanMember !== 'common' && !membersWithLoans.some(member => String(member.id) === String(state.loanMember))) {
    state.loanMember = 'all';
  }
  const commonCount = loans.filter(loan => loan.member_id === null || loan.member_id === undefined).length;
  const chips = [
    `<button type="button" class="property-member-chip ${state.loanMember === 'all' ? 'active' : ''}" data-loan-member="all">Tous les emprunteurs<i>${loans.length}</i></button>`,
  ];
  if (hasCommon) chips.push(`<button type="button" class="property-member-chip ${state.loanMember === 'common' ? 'active' : ''}" data-loan-member="common">Commun (foyer)<i>${commonCount}</i></button>`);
  membersWithLoans.forEach(member => {
    const count = loans.filter(loan => Number(loan.member_id) === Number(member.id)).length;
    chips.push(`<button type="button" class="property-member-chip ${String(state.loanMember) === String(member.id) ? 'active' : ''}" data-loan-member="${member.id}">${escapeHtml(member.name)}<i>${count}</i></button>`);
  });
  const filterBar = $('#loanMemberFilters');
  if (filterBar) {
    filterBar.innerHTML = chips.join('');
    filterBar.hidden = loans.length === 0;
  }

  const search = (state.loanSearch || '').trim().toLocaleLowerCase('fr');
  const visible = loans.filter(loan => {
    if (state.loanMember === 'common') {
      if (!(loan.member_id === null || loan.member_id === undefined)) return false;
    } else if (state.loanMember !== 'all' && Number(loan.member_id) !== Number(state.loanMember)) {
      return false;
    }
    if (!search) return true;
    const haystack = [loan.label, loan.lender, loan.purpose, loan.loan_number, loan.loan_type, loan.borrower_label, loan.property_name, loan.financing_type === 'renting' ? 'renting financier' : '']
      .filter(Boolean).join(' ').toLocaleLowerCase('fr');
    return haystack.includes(search);
  });
  const note = $('#loanToolbarNote');
  if (note) {
    note.textContent = loans.length
      ? `${visible.length} emprunt${visible.length === 1 ? '' : 's'} affiché${visible.length === 1 ? '' : 's'} sur ${loans.length} · ${money(totalRemaining)} de capital restant dû`
      : '';
  }
  const container = $('#loanCards');
  if (container) {
    container.innerHTML = visible.length
      ? visible.map(loanCardHtml).join('')
      : (loans.length ? `<p class="rental-no-result">Aucun emprunt ne correspond à « ${escapeHtml(state.loanSearch)} ».</p>` : '');
  }
  const empty = $('#loansEmpty');
  if (empty) empty.hidden = loans.length > 0;
}

function loanPaymentRowHtml(loan, payment) {
  const metaBits = [payment.method ? escapeHtml(payment.method) : '', payment.note ? escapeHtml(payment.note) : ''].filter(Boolean);
  return `<tr>
    <td><strong>${fmtDate(payment.date)}</strong>${metaBits.length ? `<span class="pay-meta">${metaBits.join(' · ')}</span>` : ''}</td>
    <td class="align-right amount">${money(payment.amount)}</td>
    <td class="align-right">${money(payment.capital_part)}</td>
    <td class="align-right">${money(payment.interest_part)}</td>
    <td class="align-right">${money(payment.insurance_part)}</td>
    <td class="align-right">${money(payment.fees_part)}</td>
    <td class="align-right"><strong>${money(payment.balance_after)}</strong></td>
    <td class="actions"><span class="pay-actions"><button type="button" class="mini-icon" data-loan-payment-edit="${payment.id}" data-loan-id="${loan.id}" title="Modifier le versement" aria-label="Modifier le versement du ${fmtDate(payment.date)}">✎</button><button type="button" class="mini-icon danger" data-loan-payment-delete="${payment.id}" data-loan-id="${loan.id}" title="Supprimer le versement" aria-label="Supprimer le versement du ${fmtDate(payment.date)}">×</button></span></td>
  </tr>`;
}

function loanCardHtml(loan) {
  const settled = loan.status === 'settled';
  const isRenting = loan.financing_type === 'renting';
  const rentsFinished = Boolean(loan.rents_finished);
  const residual = Number(loan.residual_value || 0);
  const firstRent = Number(loan.first_rent || 0);
  const vatRate = Number(loan.vat_rate || 0);
  const hasVat = isRenting && vatRate > 0;
  const monthlyTtc = Number(loan.monthly_ttc || 0);
  const firstPaymentTtc = Number(loan.first_payment_ttc || 0);
  const residualTtc = Number(loan.residual_ttc || 0);
  const totalVat = Number(loan.total_vat || 0);
  const totalCostTtc = Number(loan.total_cost_ttc || 0);
  const nextPayment = Number(loan.next_payment || 0) || Number(loan.monthly_payment || 0);
  const amortized = Number(loan.amortized_capital || 0);
  const payments = Array.isArray(loan.payments) ? loan.payments : [];
  const progress = Math.max(0, Math.min(100, Number(loan.progress || 0)));
  const principal = Number(loan.principal || 0);
  const monthly = Number(loan.monthly_payment || 0);
  const insurance = Number(loan.insurance_monthly || 0);
  // Renting : le taux annuel affiché est celui déduit du loyer (formule TAUX d’Excel).
  const rate = Number((isRenting ? loan.implied_rate : 0) || loan.interest_rate || 0);
  const duration = Number(loan.duration_months || 0);
  const progressBase = isRenting && amortized > 0 ? amortized : principal;
  const paidCapital = Number(loan.paid_capital || 0);
  const amortizedPaid = isRenting ? Math.min(paidCapital, progressBase) : paidCapital;
  const buyoutPaid = isRenting ? Math.max(0, Math.round((paidCapital - progressBase) * 100) / 100) : 0;
  const borrower = loan.member_id === null || loan.member_id === undefined ? 'Commun (foyer)' : (loan.member_name || 'Membre');
  const metaBits = [loan.lender ? `🏦 ${loan.lender}` : '', loan.loan_number ? `Contrat ${loan.loan_number}` : '', loan.purpose || ''].filter(Boolean);
  const tags = [
    isRenting ? `<span class="rental-tag loan-tag-renting">Renting financier</span>` : '',
    `<span class="rental-tag">${escapeHtml(loan.loan_type || 'Emprunt')}</span>`,
    `<span class="rental-tag">${escapeHtml(borrower)}</span>`,
    loan.property_name ? `<span class="rental-tag">🏠 ${escapeHtml(loan.property_name)}</span>` : '',
  ].filter(Boolean).join('');
  const contractRows = [
    `<div><span class="rent-data-label">${isRenting ? 'Montant à financer (HTVA)' : 'Capital emprunté'}</span><span class="rent-data-value"><strong>${money(principal)}</strong></span></div>`,
    `<div><span class="rent-data-label">${isRenting ? 'Taux annuel (déduit du loyer)' : 'Taux annuel'}</span><span class="rent-data-value">${rate > 0 ? `${numberFmt(rate, 3)} %` : '0 % (taux zéro)'}${isRenting && rate > 0 ? '<small>formule TAUX : durée, loyer, montant à financer, valeur de rachat</small>' : ''}</span></div>`,
    `<div><span class="rent-data-label">Durée</span><span class="rent-data-value">${duration} mois</span></div>`,
    isRenting ? `<div><span class="rent-data-label">Valeur de rachat (HTVA, fin de renting)</span><span class="rent-data-value"><strong>${money(residual)}</strong>${hasVat ? `<small>TVAC ${money(residualTtc)} · TVA ${numberFmt(vatRate, 2)} %</small>` : ''}${loan.buyout_date ? `<small>option d’achat le ${fmtDate(loan.buyout_date)}</small>` : ''}</span></div>` : '',
    isRenting && firstRent > 0 ? `<div><span class="rent-data-label">Premier loyer (HTVA)</span><span class="rent-data-value"><strong>${money(firstRent)}</strong>${hasVat ? `<small>TVAC ${money(firstPaymentTtc)}</small>` : ''}</span></div>` : '',
    `<div><span class="rent-data-label">${isRenting ? 'Loyer mensuel (HTVA, hors assurance)' : 'Mensualité (hors assurance)'}</span><span class="rent-data-value"><strong>${money(monthly)}</strong>${hasVat ? `<small>TVAC ${money(monthlyTtc)} · TVA ${numberFmt(vatRate, 2)} %</small>` : ''}</span></div>`,
    `<div><span class="rent-data-label">Assurance mensuelle</span><span class="rent-data-value">${insurance > 0 ? money(insurance) : '—'}</span></div>`,
    `<div><span class="rent-data-label">${isRenting ? 'Total loyer mensuel' : 'Total mensuel'}</span><span class="rent-data-value"><strong>${money(monthly + insurance)}</strong>${hasVat ? `<small>HTVA · ${money(monthlyTtc + insurance)} TVAC</small>` : ''}</span></div>`,
    `<div><span class="rent-data-label">Date de signature</span><span class="rent-data-value">${loan.start_date ? fmtDate(loan.start_date) : '—'}</span></div>`,
    `<div><span class="rent-data-label">${isRenting ? 'Date du premier loyer' : 'Première mensualité'}</span><span class="rent-data-value">${loan.first_payment_date ? fmtDate(loan.first_payment_date) : '—'}</span></div>`,
    `<div><span class="rent-data-label">${isRenting ? 'Fin du renting' : 'Fin prévue'}</span><span class="rent-data-value">${loan.planned_end_date ? fmtDate(loan.planned_end_date) : '—'}</span></div>`,
    `<div><span class="rent-data-label">Frais de dossier</span><span class="rent-data-value">${Number(loan.file_fees || 0) > 0 ? money(loan.file_fees) : '—'}</span></div>`,
    `<div><span class="rent-data-label">${isRenting ? 'Coût total prévu (HTVA)' : 'Coût total prévu'}</span><span class="rent-data-value"><strong>${money(loan.total_cost || 0)}</strong><small>dont ${money(loan.planned_interest || 0)} d’intérêts${isRenting ? ` · rachat ${money(residual)} compris` : ''}${hasVat ? ` · TVA ${money(totalVat)} · TVAC ${money(totalCostTtc)}` : ''}</small></span></div>`,
    `<div><span class="rent-data-label">${isRenting ? 'Prochain loyer' : 'Prochaine échéance'}</span><span class="rent-data-value">${loan.next_due_date ? fmtDate(loan.next_due_date) : (settled ? (isRenting ? 'Renting soldé' : 'Emprunt soldé') : (rentsFinished ? 'Loyers terminés' : '—'))}${!settled && !rentsFinished && nextPayment > 0 ? `<small>${money(nextPayment)}${isRenting ? ' HTVA' : ''}${isRenting && hasVat ? ` · ${money(loanVatAmount(nextPayment, vatRate))} de TVA` : ''}</small>` : ''}</span></div>`,
  ].filter(Boolean).join('');
  const followRows = [
    `<div><span class="rent-data-label">${isRenting ? 'Capital amorti remboursé' : 'Capital remboursé'}</span><span class="rent-data-value"><strong>${money(amortizedPaid)}</strong>${progressBase > 0 ? `<small>${progress} % ${isRenting ? 'du capital amorti' : 'du capital'}</small>` : ''}</span></div>`,
    isRenting ? `<div><span class="rent-data-label">Valeur de rachat payée</span><span class="rent-data-value">${buyoutPaid > 0 ? `<strong>${money(buyoutPaid)}</strong>` : money(0)}</span></div>` : '',
    `<div><span class="rent-data-label">Intérêts payés</span><span class="rent-data-value">${money(loan.paid_interest || 0)}</span></div>`,
    `<div><span class="rent-data-label">Assurance payée</span><span class="rent-data-value">${money(loan.paid_insurance || 0)}</span></div>`,
    `<div><span class="rent-data-label">Frais / pénalités payés</span><span class="rent-data-value">${money(loan.paid_fees || 0)}</span></div>`,
    `<div><span class="rent-data-label">Total versé</span><span class="rent-data-value"><strong>${money(loan.paid_total || 0)}</strong><small>${Number(loan.payments_count || 0)} versement${Number(loan.payments_count || 0) === 1 ? '' : 's'}</small></span></div>`,
    `<div><span class="rent-data-label">Capital restant dû</span><span class="rent-data-value"><strong>${money(loan.remaining || 0)}</strong>${isRenting && residual > 0 && !settled ? `<small>dont valeur de rachat ${money(Math.min(residual, Number(loan.remaining || 0)))}</small>` : ''}</span></div>`,
    `<div><span class="rent-data-label">${isRenting ? 'Loyers restants' : 'Mensualités restantes'}</span><span class="rent-data-value"><strong>${Number(loan.remaining_months || 0)}</strong> mois${Number(loan.remaining_months || 0) > 0 && loan.next_due_date ? `<small>${isRenting ? 'prochain' : 'prochaine'} le ${fmtDate(loan.next_due_date)}</small>` : (rentsFinished ? '<small>valeur de rachat à lever</small>' : '')}</span></div>`,
    `<div><span class="rent-data-label">Dernier versement</span><span class="rent-data-value">${payments.length ? fmtDate(payments[payments.length - 1].date) : '—'}</span></div>`,
  ].filter(Boolean).join('');
  const paymentsHtml = payments.length
    ? `<div class="loan-payments">
        <div class="loan-payments-head"><strong>Historique des versements</strong><span>${payments.length} versement${payments.length === 1 ? '' : 's'} · capital, intérêts et solde restant après chaque versement</span></div>
        <div class="rental-periods loan-payment-table"><table>
          <thead><tr><th>Date</th><th class="align-right">Montant</th><th class="align-right">Capital</th><th class="align-right">Intérêts</th><th class="align-right">Assurance</th><th class="align-right">Frais</th><th class="align-right">Restant dû</th><th></th></tr></thead>
          <tbody>${payments.map(payment => loanPaymentRowHtml(loan, payment)).join('')}</tbody>
        </table></div>
      </div>`
    : `<div class="rental-empty-note">Aucun versement enregistré — le suivi des versements est facultatif : ${isRenting
        ? `le montant à financer (${money(principal)}) reste le capital restant dû et l’échéancier présente les ${duration} loyers fixes prévus${residual > 0 ? `, puis la valeur de rachat de ${money(residual)}` : ''}`
        : `le capital emprunté (${money(principal)}) reste le solde dû et l’échéancier présente les ${duration} mensualités prévues`}.</div>`;
  const buyoutAction = isRenting && rentsFinished && !settled
    ? `<button type="button" class="button button-primary" data-loan-buyout="${loan.id}">🔑 Lever l’option d’achat</button>`
    : '';
  const actions = `<div class="rental-card-actions">
    ${buyoutAction}
    <button type="button" class="button ${buyoutAction ? 'button-quiet' : 'button-primary'}" data-loan-add-payment="${loan.id}" ${settled ? 'disabled title="Emprunt soldé"' : ''}>＋ Enregistrer un versement</button>
    <button type="button" class="button button-quiet" data-loan-schedule="${loan.id}">📅 Échéancier</button>
    <button type="button" class="button button-quiet" data-loan-edit="${loan.id}">✎ Modifier</button>
    <button type="button" class="button button-quiet" data-loan-delete="${loan.id}">🗑 Supprimer</button>
  </div>`;
  const badgeClass = settled ? 'settled' : (rentsFinished ? 'pending' : 'active');
  const badgeLabel = settled ? 'Remboursé' : (rentsFinished ? 'Rachat à lever' : 'En cours');
  return `<article class="rental-card loan-card" data-loan-card="${loan.id}">
    <div class="rental-card-head">
      <div class="rental-card-title"><span class="rental-card-icon">${isRenting ? '🚗' : '🏦'}</span><div><strong>${escapeHtml(loan.label)}</strong><small>${metaBits.map(escapeHtml).join(' · ')}</small><div class="rental-card-tags">${tags}</div></div></div>
      <span class="loan-badge ${badgeClass}">${badgeLabel}</span>
    </div>
    <div class="loan-progress">
      <div class="loan-progress-track" role="progressbar" aria-label="Progression du remboursement" aria-valuemin="0" aria-valuemax="100" aria-valuenow="${progress}"><i style="width:${progress}%"></i></div>
      <div class="loan-progress-meta"><span><strong>${progress} %</strong> ${isRenting ? 'du capital amorti remboursé' : 'du capital remboursé'} · ${money(amortizedPaid)} sur ${money(progressBase)}</span><span>Capital restant dû : <strong>${money(loan.remaining || 0)}</strong></span></div>
    </div>
    <div class="rental-card-grid">
      <div class="rent-portlet"><h3>${isRenting ? 'Conditions du renting' : 'Conditions du contrat'}</h3><div class="loan-data">${contractRows}</div></div>
      <div class="rent-portlet"><h3>Suivi du remboursement</h3><div class="loan-data">${followRows}</div></div>
    </div>
    ${paymentsHtml}
    ${actions}
  </article>`;
}

function handleLoanActions(event) {
  const memberChip = event.target.closest('[data-loan-member]');
  if (memberChip) { state.loanMember = memberChip.dataset.loanMember; renderLoans(); return; }
  const buyout = event.target.closest('[data-loan-buyout]');
  if (buyout) { openLoanPayment(Number(buyout.dataset.loanBuyout), null, true); return; }
  const addPayment = event.target.closest('[data-loan-add-payment]');
  if (addPayment) { openLoanPayment(Number(addPayment.dataset.loanAddPayment)); return; }
  const schedule = event.target.closest('[data-loan-schedule]');
  if (schedule) { openLoanSchedule(Number(schedule.dataset.loanSchedule)); return; }
  const edit = event.target.closest('[data-loan-edit]');
  if (edit) { const loan = findLoan(edit.dataset.loanEdit); if (loan) openLoan(loan); return; }
  const remove = event.target.closest('[data-loan-delete]');
  if (remove) { deleteLoan(Number(remove.dataset.loanDelete)); return; }
  const editPayment = event.target.closest('[data-loan-payment-edit]');
  if (editPayment) { openLoanPayment(Number(editPayment.dataset.loanId), Number(editPayment.dataset.loanPaymentEdit)); return; }
  const removePayment = event.target.closest('[data-loan-payment-delete]');
  if (removePayment) { deleteLoanPayment(Number(removePayment.dataset.loanPaymentDelete)); return; }
}

function applyLoanFinancingMode() {
  const form = $('#loanForm');
  if (!form) return;
  const isRenting = form.elements.financing_type.value === 'renting';
  const typeSelect = form.elements.loan_type;
  const currentType = typeSelect.value;
  const options = isRenting ? LOAN_RENTING_TYPE_OPTIONS : LOAN_TYPE_OPTIONS;
  typeSelect.innerHTML = options.map(type => `<option value="${escapeHtml(type)}">${escapeHtml(type)}</option>`).join('');
  if (options.includes(currentType)) typeSelect.value = currentType;
  else typeSelect.value = isRenting ? LOAN_RENTING_TYPE_OPTIONS[0] : 'Autre';
  const duration = form.elements.duration_months;
  duration.max = String(isRenting ? LOAN_RENTING_MAX_MONTHS : 600);
  if (isRenting && Number(duration.value || 0) > LOAN_RENTING_MAX_MONTHS) duration.value = String(LOAN_RENTING_MAX_MONTHS);
  const residualField = $('#loanResidualField');
  if (residualField) residualField.hidden = !isRenting;
  const firstRentField = $('#loanFirstRentField');
  if (firstRentField) firstRentField.hidden = !isRenting;
  const vatField = $('#loanVatField');
  if (vatField) vatField.hidden = !isRenting;
  // Renting : la TVA est proposée à 21 % (taux belge) quand elle n’est pas encore renseignée.
  if (form.elements.vat_rate) {
    if (isRenting && (form.elements.vat_rate.value === '' || form.elements.vat_rate.value === null)) {
      form.elements.vat_rate.value = '21';
    } else if (!isRenting) {
      form.elements.vat_rate.value = '';
      if (form.elements.first_rent) form.elements.first_rent.value = '';
    }
  }
  const set = (id, text) => { const el = document.getElementById(id); if (el) el.textContent = text; };
  set('loanPrincipalLabel', isRenting ? 'Montant à financer (HTVA)' : 'Capital emprunté');
  set('loanDurationLabel', isRenting ? 'Durée du renting (mois, max 60)' : 'Durée (mois)');
  set('loanFirstPaymentLabel', isRenting ? 'Date du premier loyer' : 'Première mensualité');
  set('loanMonthlyLabel', isRenting ? 'Loyer mensuel (HTVA, hors assurance)' : 'Mensualité (hors assurance)');
  set('loanMonthlyHelp', isRenting
    ? 'Montant hors TVA, hors assurance. Saisi, il fixe le taux annuel (formule TAUX) ; laissé vide, il est calculé à partir du taux, de la durée, de la valeur de rachat et du premier loyer.'
    : 'Laissez vide pour calculer automatiquement la mensualité à partir du capital, du taux et de la durée.');
  set('loanRateHelp', isRenting
    ? 'Déduit du loyer mensuel par la formule TAUX d’Excel (=TAUX(nb de loyers; loyer; montant à financer; −valeur de rachat) × 12).'
    : 'Taux annuel du contrat : sert à calculer la mensualité et la part d’intérêts.');
  set('loanRateLabel', isRenting ? 'Taux annuel (%) — déduit du loyer' : 'Taux annuel (%)');
  set('loanConditionsHelp', isRenting
    ? 'Montant à financer, premier loyer, loyer mensuel et valeur de rachat sont exprimés hors TVA ; le loyer TVAC est affiché pour information. Le taux annuel est déduit du loyer mensuel (formule TAUX).'
    : 'Capital emprunté, taux annuel, durée, échéance et mensualité hors assurance.');
  const compute = $('#computeLoanMonthly');
  if (compute) compute.textContent = isRenting ? 'Calculer le loyer' : 'Calculer la mensualité';
  const modalTitle = $('#loanModalTitle');
  if (modalTitle) modalTitle.textContent = state.editingLoanId ? (isRenting ? 'Modifier le renting financier' : 'Modifier l’emprunt') : (isRenting ? 'Nouveau renting financier' : 'Nouvel emprunt');
  const subtitle = $('#loanModalSubtitle');
  if (subtitle) subtitle.textContent = isRenting
    ? 'Un renting financier par contrat : société de leasing, acheteur (foyer ou membre), montant à financer sur 60 mois maximum, premier loyer éventuel, loyers fixes et valeur de rachat — tous exprimés hors TVA ; le loyer TVAC est affiché pour information.'
    : 'Un emprunt par contrat : banque ou organisme, emprunteur (foyer ou membre), capital, taux, durée et mensualité.';
  const submit = $('#loanSubmit');
  if (submit) submit.textContent = state.editingLoanId ? 'Enregistrer les modifications' : (isRenting ? 'Ajouter le renting' : 'Ajouter l’emprunt');
  updateLoanPreview();
}

function openLoan(loan = null) {
  if (!loan || typeof loan !== 'object' || !loan.id) loan = null;
  state.editingLoanId = loan?.id || null;
  const form = $('#loanForm');
  if (!form) return;
  form.reset();
  $('#loanError').textContent = '';
  $('#loanCalcStatus').textContent = '';
  form.elements.financing_type.value = loan && loan.financing_type === 'renting' ? 'renting' : 'credit';
  const activeMembers = (state.members || []).filter(member => member.active || (loan && Number(member.id) === Number(loan.member_id)));
  form.elements.member_id.innerHTML = '<option value="">Commun (foyer)</option>'
    + activeMembers.map(member => `<option value="${member.id}">${escapeHtml(member.name)}${member.relationship ? ` · ${escapeHtml(member.relationship)}` : ''}</option>`).join('');
  const properties = state.properties || [];
  form.elements.property_id.innerHTML = '<option value="">Aucun bien lié</option>'
    + properties.map(property => `<option value="${property.id}">${escapeHtml(property.name)}</option>`).join('');
  if (loan) {
    form.elements.label.value = loan.label || '';
    form.elements.lender.value = loan.lender || '';
    form.elements.member_id.value = loan.member_id === null || loan.member_id === undefined ? '' : String(loan.member_id);
    form.elements.loan_number.value = loan.loan_number || '';
    form.elements.property_id.value = loan.property_id === null || loan.property_id === undefined ? '' : String(loan.property_id);
    form.elements.purpose.value = loan.purpose || '';
    form.elements.principal.value = loan.principal ?? '';
    form.elements.interest_rate.value = loan.interest_rate ?? 0;
    form.elements.duration_months.value = loan.duration_months ?? '';
    frDateSet(form.elements.start_date, loan.start_date || '');
    frDateSet(form.elements.first_payment_date, loan.first_payment_date || '');
    form.elements.payment_day.value = loan.payment_day ?? '';
    form.elements.monthly_payment.value = loan.monthly_payment ?? '';
    form.elements.residual_value.value = loan.residual_value ?? '';
    if (form.elements.first_rent) form.elements.first_rent.value = loan.first_rent ? loan.first_rent : '';
    if (form.elements.vat_rate) form.elements.vat_rate.value = loan.vat_rate ? loan.vat_rate : '';
    form.elements.insurance_monthly.value = loan.insurance_monthly ?? '';
    form.elements.file_fees.value = loan.file_fees ?? '';
    form.elements.notes.value = loan.notes || '';
  } else {
    form.elements.interest_rate.value = '0';
    form.elements.residual_value.value = '';
    if (form.elements.first_rent) form.elements.first_rent.value = '';
    if (form.elements.vat_rate) form.elements.vat_rate.value = '';
    const today = new Date().toISOString().slice(0, 10);
    const first = loanAddMonthsIso(today, 1);
    frDateSet(form.elements.start_date, today);
    frDateSet(form.elements.first_payment_date, first);
    form.elements.payment_day.value = String(Number((first || today).slice(8, 10)));
  }
  applyLoanFinancingMode();
  if (loan) {
    const allowed = [...form.elements.loan_type.options].map(option => option.value);
    form.elements.loan_type.value = allowed.includes(loan.loan_type) ? loan.loan_type : allowed[0];
  }
  $('#loanModal').showModal();
}

function handleLoanFormDates() {
  const form = $('#loanForm');
  if (!form) return;
  const start = frDateGet(form.elements.start_date);
  const first = frDateGet(form.elements.first_payment_date);
  if (start && !first) {
    const auto = loanAddMonthsIso(start, 1);
    frDateSet(form.elements.first_payment_date, auto);
    if (!form.elements.payment_day.value) form.elements.payment_day.value = String(Number(auto.slice(8, 10)));
  } else if (first && !form.elements.payment_day.value) {
    form.elements.payment_day.value = String(Number(first.slice(8, 10)));
  }
}

function loanFormValues() {
  const form = $('#loanForm');
  if (!form) return null;
  const numberOrZero = value => (value === '' || value === null || value === undefined ? 0 : Number(value));
  return {
    financing_type: form.elements.financing_type.value,
    principal: numberOrZero(form.elements.principal.value),
    residual_value: numberOrZero(form.elements.residual_value.value),
    first_rent: numberOrZero(form.elements.first_rent.value),
    vat_rate: numberOrZero(form.elements.vat_rate.value),
    interest_rate: numberOrZero(form.elements.interest_rate.value),
    duration_months: Math.round(numberOrZero(form.elements.duration_months.value)),
    monthly_payment: form.elements.monthly_payment.value === '' ? null : Number(form.elements.monthly_payment.value),
    insurance_monthly: numberOrZero(form.elements.insurance_monthly.value),
    file_fees: numberOrZero(form.elements.file_fees.value),
  };
}

function updateLoanPreview(syncRate = true) {
  const form = $('#loanForm');
  const preview = $('#loanCalcPreview');
  if (!form || !preview) return;
  const values = loanFormValues();
  const isRenting = values.financing_type === 'renting';
  if (isRenting && !(values.residual_value > 0)) {
    preview.hidden = true;
    preview.innerHTML = '';
    return;
  }
  // Renting : le loyer est la donnée du contrat ; le taux annuel en est déduit par la formule TAUX
  // d’Excel (=TAUX(nb de loyers; loyer; montant à financer; −valeur de rachat) × 12).
  const givenRent = values.monthly_payment !== null && values.monthly_payment > 0 ? values.monthly_payment : null;
  const paymentsCount = values.duration_months;
  const firstRent = isRenting && values.first_rent > 0 ? values.first_rent : 0;
  // Le premier loyer est hors capital : il occupe la première échéance, il reste (durée − 1) loyers.
  const rentCount = firstRent > 0 ? Math.max(0, paymentsCount - 1) : paymentsCount;
  let deducedRate = null;
  if (isRenting && rentCount > 0) {
    const rentForRate = givenRent !== null
      ? givenRent
      : loanRentingPayment(values.principal, values.interest_rate, paymentsCount, values.residual_value, values.first_rent);
    deducedRate = loanImpliedRate(values.principal, rentForRate, rentCount, values.residual_value);
    // Dès qu’un loyer est saisi, le champ « Taux annuel » affiche le taux déduit. On n’écrit pas
    // pendant une saisie dans ce champ : l’appelant passe syncRate = false pour ce champ.
    if (givenRent !== null && deducedRate !== null && syncRate && form.elements.interest_rate) {
      const next = String(Math.round(deducedRate * 10000) / 10000);
      if (form.elements.interest_rate.value !== next) form.elements.interest_rate.value = next;
      values.interest_rate = deducedRate;
    }
  }
  const computedMonthly = isRenting
    ? loanRentingPayment(values.principal, values.interest_rate, paymentsCount, values.residual_value, values.first_rent)
    : loanAnnuityMonthly(values.principal, values.interest_rate, paymentsCount);
  const monthly = givenRent !== null ? givenRent : computedMonthly;
  if (!(values.principal > 0) || !(paymentsCount > 0) || !(monthly > 0)) {
    preview.hidden = true;
    preview.innerHTML = '';
    return;
  }
  const auto = givenRent === null;
  const totalMonthly = Math.round(monthly * rentCount * 100) / 100;
  const totalPayments = Math.round((firstRent + totalMonthly) * 100) / 100;
  const totalInterest = isRenting
    ? Math.max(0, Math.round((totalMonthly + values.residual_value - values.principal) * 100) / 100)
    : Math.max(0, Math.round((totalPayments - values.principal) * 100) / 100);
  const totalInsurance = Math.round(values.insurance_monthly * paymentsCount * 100) / 100;
  const totalCost = Math.round((totalPayments + (isRenting ? values.residual_value : 0) + totalInsurance + values.file_fees) * 100) / 100;
  preview.hidden = false;
  if (isRenting) {
    // Montants saisis hors TVA : le loyer est proposé HTVA et TVAC (à titre indicatif).
    const vatRate = Math.max(0, values.vat_rate);
    const firstAmount = firstRent > 0 ? firstRent : monthly;
    const vatSuffix = vatRate > 0 ? ` · TVAC : ${money(monthly + loanVatAmount(monthly, vatRate))} (TVA ${numberFmt(vatRate, 2)} %)` : '';
    const firstRentLine = firstRent > 0
      ? `Premier loyer HTVA (apport hors capital) : ${money(firstRent)}${vatRate > 0 ? ` · TVAC : ${money(firstRent + loanVatAmount(firstRent, vatRate))}` : ''}`
      : 'Aucun premier loyer distinct : le premier loyer est le loyer mensuel.';
    const totalVat = Math.round((loanVatAmount(totalPayments, vatRate) + loanVatAmount(values.residual_value, vatRate)) * 100) / 100;
    // Taux annuel déduit du loyer (formule TAUX) et évolution des intérêts / du capital.
    const typed = Number(values.interest_rate || 0);
    let rateLine;
    if (rentCount <= 0) {
      rateLine = 'Taux annuel : <strong>indéterminé</strong> — un premier loyer occupe le premier mois : indiquez une durée d’au moins 2 mois.';
    } else if (deducedRate === null) {
      rateLine = givenRent === null && !(typed > 0)
        ? 'Taux annuel : <strong>indéterminé</strong> — indiquez le loyer mensuel (il fixe le taux par la formule TAUX) ou un taux annuel.'
        : `Taux annuel : <strong>indéterminé</strong> — le loyer ne couvre pas le montant à financer hors valeur de rachat sur ${rentCount} loyer${rentCount === 1 ? '' : 's'}.`;
    } else {
      const mismatch = givenRent !== null && typed > 0 && Math.abs(typed - deducedRate) > 0.005
        ? ` <em>(le taux saisi de ${numberFmt(typed, 3)} % est remplacé par le taux déduit du loyer)</em>`
        : '';
      const split = loanRentingSplit(values.principal, monthly, deducedRate, paymentsCount, values.residual_value, values.first_rent);
      const monthlyRatePct = Math.max(0, deducedRate) / 12;
      rateLine = `Taux annuel : <strong>${numberFmt(deducedRate, 3)} %</strong> — déduit du loyer par la formule TAUX (=TAUX(${rentCount}; ${money(monthly)}; ${money(values.principal)}; −${money(values.residual_value)}) × 12)${mismatch}`
        + (split.length
          ? `<br>Répartition : 1er loyer mensuel ${money(split[0].interest)} d’intérêts + ${money(split[0].capital)} de capital → dernier loyer ${money(split[split.length - 1].interest)} d’intérêts + ${money(split[split.length - 1].capital)} de capital (taux mensuel ${numberFmt(monthlyRatePct, 4)} % : les intérêts diminuent et le capital augmente chaque mois)`
          : '');
    }
    preview.innerHTML = `<strong>Loyer mensuel HTVA (hors assurance) : ${money(monthly)}</strong>${auto ? ' <em>(calculé automatiquement)</em>' : ''}${vatSuffix}`
      + `<br>${rateLine}`
      + `<br>${firstRentLine} · avec assurance : ${money(firstAmount + values.insurance_monthly)} pour la première échéance, puis ${money(monthly + values.insurance_monthly)} / mois`
      + `<br>Intérêts totaux prévus : ${money(totalInterest)} · Valeur de rachat (fin de renting) HTVA : ${money(values.residual_value)}${vatRate > 0 ? ` · TVAC : ${money(values.residual_value + loanVatAmount(values.residual_value, vatRate))}` : ''} · Assurance totale : ${money(totalInsurance)} · Frais de dossier : ${money(values.file_fees)}`
      + `<br><strong>Coût total prévu du renting (HTVA, rachat compris) : ${money(totalCost)}</strong> (${firstRent > 0 ? `1er loyer + ${rentCount} loyers` : `${rentCount} loyers`} + valeur de rachat)`
      + (vatRate > 0 ? ` · TVA sur loyers et rachat : ${money(totalVat)} · coût total TVAC : ${money(totalCost + totalVat)}` : '');
    return;
  }
  preview.innerHTML = `<strong>Mensualité hors assurance : ${money(monthly)}</strong>${auto ? ' <em>(calculée automatiquement)</em>' : ''}`
    + ` · avec assurance : ${money(monthly + values.insurance_monthly)} / mois`
    + `<br>Intérêts totaux prévus : ${money(totalInterest)} · Assurance totale : ${money(totalInsurance)} · Frais de dossier : ${money(values.file_fees)}`
    + `<br><strong>Coût total prévu du crédit : ${money(totalCost)}</strong> (${paymentsCount} mensualités).`;
}

function computeLoanMonthly() {
  const form = $('#loanForm');
  const status = $('#loanCalcStatus');
  if (!form) return;
  const values = loanFormValues();
  const isRenting = values.financing_type === 'renting';
  if (!(values.principal > 0) || !(values.duration_months > 0)) {
    if (status) status.textContent = `Indiquez d’abord ${isRenting ? 'le montant à financer' : 'le capital'} et la durée (en mois).`;
    return;
  }
  if (isRenting && !(values.residual_value > 0)) {
    if (status) status.textContent = 'Indiquez la valeur de rachat du véhicule en fin de renting.';
    return;
  }
  if (isRenting && values.duration_months > LOAN_RENTING_MAX_MONTHS) {
    if (status) status.textContent = 'Le renting financier ne peut pas dépasser 60 mois.';
    return;
  }
  const monthly = isRenting
    ? loanRentingPayment(values.principal, values.interest_rate, values.duration_months, values.residual_value, values.first_rent)
    : loanAnnuityMonthly(values.principal, values.interest_rate, values.duration_months);
  if (!(monthly > 0)) {
    if (status) status.textContent = isRenting ? 'Impossible de calculer le loyer avec ces valeurs.' : 'Impossible de calculer la mensualité avec ces valeurs.';
    return;
  }
  form.elements.monthly_payment.value = String(monthly);
  const vatRate = Math.max(0, values.vat_rate);
  const rentCount = values.first_rent > 0 ? Math.max(0, values.duration_months - 1) : values.duration_months;
  const implied = isRenting && rentCount > 0 ? loanImpliedRate(values.principal, monthly, rentCount, values.residual_value) : null;
  if (status) status.textContent = isRenting
    ? `Loyer mensuel calculé : ${money(monthly)} HTVA (hors assurance)${vatRate > 0 ? ` · TVAC : ${money(monthly + loanVatAmount(monthly, vatRate))} (TVA ${numberFmt(vatRate, 2)} %)` : ''}${implied !== null ? ` · taux annuel correspondant : ${numberFmt(implied, 3)} %` : ''}.`
    : `Mensualité calculée : ${money(monthly)} (hors assurance).`;
  updateLoanPreview();
}

async function saveLoan(event) {
  event.preventDefault();
  const form = event.currentTarget;
  const values = loanFormValues();
  const isRenting = values.financing_type === 'renting';
  const numberOrNull = value => (value === '' || value === null || value === undefined ? null : Number(value));
  const payload = {
    label: form.elements.label.value,
    loan_type: form.elements.loan_type.value,
    financing_type: values.financing_type,
    lender: form.elements.lender.value,
    member_id: form.elements.member_id.value ? Number(form.elements.member_id.value) : null,
    loan_number: form.elements.loan_number.value,
    property_id: form.elements.property_id.value ? Number(form.elements.property_id.value) : null,
    purpose: form.elements.purpose.value,
    principal: values.principal,
    residual_value: isRenting ? values.residual_value : 0,
    first_rent: isRenting ? values.first_rent : 0,
    vat_rate: isRenting ? values.vat_rate : 0,
    interest_rate: values.interest_rate,
    duration_months: numberOrNull(form.elements.duration_months.value),
    start_date: frDateGet(form.elements.start_date),
    first_payment_date: frDateGet(form.elements.first_payment_date),
    payment_day: numberOrNull(form.elements.payment_day.value),
    monthly_payment: values.monthly_payment,
    insurance_monthly: values.insurance_monthly,
    file_fees: values.file_fees,
    notes: form.elements.notes.value,
  };
  $('#loanError').textContent = '';
  if (!payload.label.trim()) { $('#loanError').textContent = isRenting ? 'Indiquez le libellé du renting.' : 'Indiquez le libellé de l’emprunt.'; return; }
  if (!payload.lender.trim()) { $('#loanError').textContent = isRenting ? 'Indiquez la société de leasing ou l’organisme prêteur.' : 'Indiquez la banque ou l’organisme prêteur.'; return; }
  if (!(payload.principal > 0)) { $('#loanError').textContent = isRenting ? 'Indiquez le montant à financer (montant positif).' : 'Indiquez le capital emprunté (montant positif).'; return; }
  const maxMonths = isRenting ? LOAN_RENTING_MAX_MONTHS : 600;
  if (!Number.isInteger(payload.duration_months) || payload.duration_months < 1 || payload.duration_months > maxMonths) {
    $('#loanError').textContent = isRenting
      ? 'La durée du renting financier doit être comprise entre 1 et 60 mois.'
      : 'La durée de l’emprunt doit être comprise entre 1 et 600 mois.';
    return;
  }
  if (isRenting) {
    if (!LOAN_RENTING_TYPE_OPTIONS.includes(payload.loan_type)) {
      $('#loanError').textContent = 'Le renting financier est réservé aux véhicules : choisissez « Voiture » ou « Véhicule / Moto ».';
      return;
    }
    if (!(payload.residual_value > 0)) { $('#loanError').textContent = 'Indiquez la valeur de rachat du véhicule en fin de renting.'; return; }
    if (payload.residual_value >= payload.principal) {
      $('#loanError').textContent = 'La valeur de rachat doit être inférieure au montant à financer.';
      return;
    }
    if (!(payload.first_rent >= 0) || payload.first_rent > 10000000) {
      $('#loanError').textContent = 'Le premier loyer (hors TVA) doit être un montant positif ou nul.';
      return;
    }
    if (!(payload.vat_rate >= 0) || payload.vat_rate > 30) {
      $('#loanError').textContent = 'Le taux de TVA doit être compris entre 0 et 30 %.';
      return;
    }
  }
  if (!payload.start_date) { $('#loanError').textContent = 'Indiquez la date de signature de l’emprunt (format jj/mm/aaaa).'; return; }
  try {
    await api(state.editingLoanId ? `/api/loans/${state.editingLoanId}` : '/api/loans', {
      method: state.editingLoanId ? 'PUT' : 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify(payload),
    });
    $('#loanModal').close();
    showToast(state.editingLoanId
      ? (isRenting ? 'Renting modifié.' : 'Emprunt modifié.')
      : (isRenting ? 'Renting financier ajouté.' : 'Emprunt ajouté.'));
    state.editingLoanId = null;
    await loadLoans();
  } catch (error) {
    $('#loanError').textContent = error.message;
  }
}

function openLoanPayment(loanId, paymentId = null, buyout = false) {
  const loan = findLoan(loanId);
  const form = $('#loanPaymentForm');
  if (!loan || !form) return;
  const editing = paymentId ? (loan.payments || []).find(item => Number(item.id) === Number(paymentId)) : null;
  if (paymentId && !editing) return;
  const isRenting = loan.financing_type === 'renting';
  const buyingOut = Boolean(buyout && !editing && isRenting);
  state.loanPayment = { loanId: loan.id, paymentId: editing ? editing.id : null, buyout: buyingOut };
  form.reset();
  $('#loanPaymentError').textContent = '';
  $('#loanPaymentHint').textContent = '';
  const remaining = Number(loan.remaining || 0);
  const monthly = Number(loan.monthly_payment || 0);
  // Prochaine échéance : le premier loyer s’il est distinct (aucun versement encore enregistré).
  const nextRent = Number(loan.next_payment || monthly);
  const insurance = Number(loan.insurance_monthly || 0);
  $('#loanPaymentTitle').textContent = editing ? 'Modifier le versement' : (buyingOut ? 'Lever l’option d’achat' : 'Enregistrer un versement');
  $('#loanPaymentSubmit').textContent = editing ? 'Enregistrer les modifications' : (buyingOut ? 'Enregistrer la levée d’option' : 'Enregistrer le versement');
  const today = new Date().toISOString().slice(0, 10);
  if (editing) {
    frDateSet(form.elements.date, editing.date || today);
    form.elements.amount.value = editing.amount;
    form.elements.capital_part.value = editing.capital_part;
    form.elements.interest_part.value = editing.interest_part;
    form.elements.insurance_part.value = editing.insurance_part;
    form.elements.fees_part.value = editing.fees_part;
    form.elements.rent_part.value = editing.rent_part ?? 0;
    form.elements.method.value = editing.method || '';
    form.elements.note.value = editing.note || '';
  } else if (buyingOut) {
    frDateSet(form.elements.date, today);
    form.elements.amount.value = String(remaining);
    form.elements.capital_part.value = String(remaining);
    form.elements.interest_part.value = '0';
    form.elements.insurance_part.value = '0';
    form.elements.fees_part.value = '0';
    form.elements.rent_part.value = '0';
    form.elements.method.value = 'Virement';
    form.elements.note.value = 'Levée d’option d’achat — valeur de rachat';
  } else if (loan.next_is_first_rent) {
    // Premier loyer d’un renting : apport hors capital (ni intérêts, ni capital remboursé).
    frDateSet(form.elements.date, today);
    form.elements.amount.value = String(Math.round((nextRent + insurance) * 100) / 100);
    form.elements.capital_part.value = '0';
    form.elements.interest_part.value = '0';
    form.elements.insurance_part.value = String(insurance);
    form.elements.fees_part.value = '0';
    form.elements.rent_part.value = String(nextRent);
    form.elements.method.value = 'Prélèvement';
    form.elements.note.value = 'Premier loyer (hors capital)';
  } else {
    frDateSet(form.elements.date, today);
    form.elements.amount.value = String(Math.round((nextRent + insurance) * 100) / 100);
    form.elements.capital_part.value = String(loan.expected_capital ?? '');
    form.elements.interest_part.value = String(loan.expected_interest ?? '');
    form.elements.insurance_part.value = String(insurance);
    form.elements.fees_part.value = '0';
    form.elements.rent_part.value = '0';
    form.elements.method.value = 'Prélèvement';
    form.elements.note.value = '';
  }
  const vatRate = Number(loan.vat_rate || 0);
  const contextBits = [
    loan.label,
    loan.borrower_label,
    isRenting ? 'renting financier' : '',
    `capital restant dû : ${money(remaining)}`,
    buyingOut
      ? `valeur de rachat à payer : ${money(Math.min(Number(loan.residual_value || 0), remaining))} (sans intérêts)`
      : `${isRenting ? (loan.next_is_first_rent ? 'premier loyer prévu (hors capital)' : 'loyer prévu') : 'mensualité prévue'} : ${money(nextRent)}${isRenting ? ' HTVA' : ''}${isRenting && vatRate > 0 ? ` (${money(nextRent + loanVatAmount(nextRent, vatRate))} TVAC)` : ''}${insurance > 0 ? ` + ${money(insurance)} d’assurance` : ''}`,
    loan.next_due_date ? `${isRenting ? 'prochain loyer' : 'prochaine échéance'} : ${fmtDate(loan.next_due_date)}` : '',
    buyingOut ? '' : (loan.next_is_first_rent ? 'premier loyer : apport hors capital (ni intérêts ni capital remboursé)' : `intérêts du mois : ${money(loan.expected_interest || 0)}`),
  ].filter(Boolean);
  $('#loanPaymentContext').textContent = contextBits.join(' · ');
  $('#loanPaymentModal').showModal();
}

function applyLoanPaymentSplit(showHint = false) {
  const context = state.loanPayment;
  const form = $('#loanPaymentForm');
  if (!context || !form) return;
  const loan = findLoan(context.loanId);
  if (!loan) return;
  const hint = $('#loanPaymentHint');
  if (form.elements.amount.value === '') {
    if (hint) hint.textContent = 'Indiquez d’abord le montant versé.';
    return;
  }
  if (context.buyout) {
    // Levée d’option d’achat : le montant est affecté au capital (valeur de rachat), sans intérêts.
    const amount = Number(form.elements.amount.value || 0);
    const fees = Math.max(0, Number(form.elements.fees_part.value || 0));
    const capital = Math.max(0, Math.round((amount - fees) * 100) / 100);
    form.elements.capital_part.value = String(capital);
    form.elements.interest_part.value = '0';
    form.elements.insurance_part.value = '0';
    form.elements.rent_part.value = '0';
    if (hint) hint.textContent = `Levée d’option d’achat : ${money(capital)} affectés au capital, sans intérêts${fees > 0 ? ` (+ ${money(fees)} de frais)` : ''}.`;
    return;
  }
  const editing = context.paymentId ? (loan.payments || []).find(item => Number(item.id) === Number(context.paymentId)) : null;
  const firstRentMode = Boolean(loan.next_is_first_rent && !context.paymentId) || Boolean(editing && Number(editing.rent_part || 0) > 0);
  const amount = Number(form.elements.amount.value || 0);
  const fees = Math.max(0, Number(form.elements.fees_part.value || 0));
  const insuranceInput = form.elements.insurance_part.value;
  const insurance = insuranceInput !== '' && Number(insuranceInput) >= 0
    ? Math.min(Number(insuranceInput || 0), Math.max(0, amount))
    : Math.min(Number(loan.insurance_monthly || 0), Math.max(0, amount));
  if (firstRentMode) {
    // Premier loyer d’un renting : apport hors capital (le capital restant dû ne bouge pas).
    const rent = Math.max(0, Math.round((amount - insurance - fees) * 100) / 100);
    form.elements.rent_part.value = String(rent);
    form.elements.capital_part.value = '0';
    form.elements.interest_part.value = '0';
    form.elements.insurance_part.value = String(Math.round(insurance * 100) / 100);
    if (hint) hint.textContent = `Premier loyer (apport hors capital) : ${money(rent)} — n’amortit pas le capital et ne porte pas d’intérêts.`;
    return;
  }
  const remainingBefore = Math.max(0, Math.round((Number(loan.remaining || 0) + (editing ? Number(editing.capital_part || 0) : 0)) * 100) / 100);
  const available = Math.max(0, Math.round((amount - insurance - fees) * 100) / 100);
  const rate = loanMonthlyRate(loan);
  const interest = Math.round(Math.min(available, remainingBefore * rate) * 100) / 100;
  const capital = Math.max(0, Math.round((available - interest) * 100) / 100);
  form.elements.capital_part.value = String(capital);
  form.elements.interest_part.value = String(interest);
  form.elements.insurance_part.value = String(Math.round(insurance * 100) / 100);
  form.elements.rent_part.value = '0';
  if (hint) {
    hint.textContent = showHint
      ? `Réparti : ${money(interest)} d’intérêts, ${money(capital)} de capital, ${money(insurance)} d’assurance.`
      : `Capital restant avant ce versement : ${money(remainingBefore)} · intérêts du mois : ${money(interest)}.`;
  }
}

async function saveLoanPayment(event) {
  event.preventDefault();
  const form = event.currentTarget;
  const context = state.loanPayment;
  if (!context) return;
  const numberOrZero = value => (value === '' || value === null || value === undefined ? 0 : Number(value));
  const payload = {
    date: frDateGet(form.elements.date),
    amount: numberOrZero(form.elements.amount.value),
    capital_part: numberOrZero(form.elements.capital_part.value),
    interest_part: numberOrZero(form.elements.interest_part.value),
    insurance_part: numberOrZero(form.elements.insurance_part.value),
    fees_part: numberOrZero(form.elements.fees_part.value),
    rent_part: numberOrZero(form.elements.rent_part?.value),
    method: form.elements.method.value,
    note: form.elements.note.value,
  };
  $('#loanPaymentError').textContent = '';
  if (!(payload.amount > 0)) { $('#loanPaymentError').textContent = 'Indiquez le montant versé (montant positif).'; return; }
  if (!payload.date) { $('#loanPaymentError').textContent = 'La date du versement n’est pas valide (format jj/mm/aaaa).'; return; }
  try {
    const url = context.paymentId ? `/api/loan-payments/${context.paymentId}` : `/api/loans/${context.loanId}/payments`;
    const updated = await api(url, {
      method: context.paymentId ? 'PUT' : 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify(payload),
    });
    state.loans = state.loans.map(item => item.id === updated.id ? updated : item);
    $('#loanPaymentModal').close();
    state.loanPayment = null;
    showToast(context.paymentId ? 'Versement modifié.' : 'Versement enregistré.');
    renderLoans();
  } catch (error) {
    $('#loanPaymentError').textContent = error.message;
  }
}

async function deleteLoanPayment(paymentId) {
  if (!confirm('Supprimer ce versement ? Le capital restant dû sera recalculé.')) return;
  try {
    const updated = await api(`/api/loan-payments/${paymentId}`, { method: 'DELETE' });
    state.loans = state.loans.map(item => item.id === updated.id ? updated : item);
    showToast('Versement supprimé.');
    renderLoans();
  } catch (error) {
    showToast(error.message, true);
  }
}

async function deleteLoan(loanId) {
  const loan = findLoan(loanId);
  if (!loan) return;
  const count = Number(loan.payments_count || 0);
  if (!confirm(`Supprimer l’emprunt « ${loan.label} »${count ? ` et ses ${count} versement${count === 1 ? '' : 's'}` : ''} ? Cette action est définitive.`)) return;
  try {
    await api(`/api/loans/${loanId}`, { method: 'DELETE' });
    showToast('Emprunt supprimé.');
    await loadLoans();
  } catch (error) {
    showToast(error.message, true);
  }
}

async function openLoanSchedule(loanId) {
  try {
    const loan = await api(`/api/loans/${loanId}`);
    const schedule = Array.isArray(loan.schedule) ? loan.schedule : [];
    const isRenting = loan.financing_type === 'renting';
    const residual = Number(loan.residual_value || 0);
    const firstRent = Number(loan.first_rent || 0);
    const vatRate = Number(loan.vat_rate || 0);
    // Montants saisis hors TVA : la colonne TVA / TVAC est affichée à titre indicatif pour un renting.
    const showVat = isRenting && vatRate > 0;
    const columnCount = showVat ? 8 : 6;
    const totals = schedule.reduce((sum, row) => ({
      payment: sum.payment + Number(row.payment || 0),
      vat: sum.vat + Number(row.vat || 0),
      interest: sum.interest + Number(row.interest || 0),
      capital: sum.capital + Number(row.capital || 0),
    }), { payment: 0, vat: 0, interest: 0, capital: 0 });
    const residualVat = loanVatAmount(residual, vatRate);
    // Taux annuel utilisé pour répartir chaque échéance : déduit du loyer (formule TAUX) en renting.
    const rateUsed = Number((isRenting ? loan.implied_rate : 0) || loan.interest_rate || 0);
    const rentRows = schedule.filter(row => row.label !== '1er loyer');
    const rateSubtitle = isRenting && rateUsed > 0 ? ` · taux annuel déduit du loyer ${numberFmt(rateUsed, 3)} %` : '';
    $('#loanScheduleTitle').textContent = isRenting ? `Échéancier du renting — ${loan.label}` : `Échéancier — ${loan.label}`;
    const vatSubtitle = showVat ? ` · TVA ${numberFmt(vatRate, 2)} %` : '';
    $('#loanScheduleSubtitle').textContent = isRenting
      ? `${loan.lender || 'Prêteur non précisé'} · ${loan.borrower_label} · ${loan.duration_months} loyers (dont ${firstRent > 0 ? `1er loyer ${money(firstRent)} HTVA` : '1er loyer = loyer mensuel'} ; loyer mensuel ${money(loan.monthly_payment)} HTVA${showVat ? ` · ${money(loan.monthly_ttc)} TVAC` : ''}) · valeur de rachat ${money(residual)} HTVA${showVat ? ` · ${money(residual + residualVat)} TVAC` : ''}${rateSubtitle}${vatSubtitle}`
      : `${loan.lender || 'Prêteur non précisé'} · ${loan.borrower_label} · ${loan.duration_months} mensualités de ${money(loan.monthly_payment)} (hors assurance)`;
    const head = $('#loanScheduleHead');
    if (head) {
      head.innerHTML = showVat
        ? '<tr><th>Échéance</th><th>Date</th><th class="align-right">Loyer HTVA</th><th class="align-right">TVA</th><th class="align-right">Loyer TVAC</th><th class="align-right">Intérêts</th><th class="align-right">Capital</th><th class="align-right">Capital restant</th></tr>'
        : `<tr><th>Échéance</th><th>Date</th><th class="align-right">${isRenting ? 'Loyer' : 'Mensualité'}</th><th class="align-right">Intérêts</th><th class="align-right">Capital</th><th class="align-right">Capital restant</th></tr>`;
    }
    const hint = $('#loanScheduleHint');
    if (hint) hint.textContent = isRenting
      ? `Échéancier théorique du renting : ${loan.duration_months} loyers fixes${firstRent > 0 ? ' (dont un premier loyer hors capital)' : ''} hors assurance, puis la valeur de rachat à payer si l’option d’achat est levée. Le taux annuel est déduit du loyer par la formule TAUX (=TAUX(nb de loyers; loyer; montant à financer; −valeur de rachat) × 12) : à chaque échéance, les intérêts (capital restant × taux mensuel) diminuent et la part de capital augmente. Tous les montants sont hors TVA${showVat ? ' ; la TVA et le loyer TVAC sont indiqués pour information et n’entrent pas dans l’amortissement' : ''}. Les versements réellement enregistrés déterminent le capital restant dû et les loyers restants affichés sur la fiche.`
      : 'Échéancier théorique calculé sur le capital initial, le taux et la mensualité du contrat (hors assurance). Les versements réellement enregistrés déterminent le capital restant dû et les mensualités restantes affichés sur la fiche.';
    const evolution = isRenting && rentRows.length > 1
      ? `<br>Taux annuel déduit du loyer : <strong>${numberFmt(rateUsed, 3)} %</strong> (formule TAUX) · 1er loyer mensuel : ${money(rentRows[0].interest)} d’intérêts + ${money(rentRows[0].capital)} de capital → dernier loyer : ${money(rentRows[rentRows.length - 1].interest)} d’intérêts + ${money(rentRows[rentRows.length - 1].capital)} de capital`
      : '';
    $('#loanScheduleRecap').innerHTML = isRenting
      ? `<strong>${money(totals.payment)} de loyers HTVA sur ${loan.duration_months} mois${firstRent > 0 ? ' (1er loyer compris)' : ''} — dont ${money(totals.interest)} d’intérêts et ${money(totals.capital)} de capital amorti</strong>`
        + `Montant à financer : ${money(loan.principal)} HTVA · valeur de rachat (option d’achat) : ${money(residual)} HTVA${loan.buyout_date ? ` le ${fmtDate(loan.buyout_date)}` : ''}`
        + (showVat
          ? ` · TVA sur loyers et rachat : ${money(totals.vat + residualVat)} · coût total prévu TVAC ${money(Number(loan.total_cost_ttc || 0))}`
          : ` · coût total prévu (rachat, assurance et frais compris) : ${money(loan.total_cost)}`)
        + evolution
        + (loan.duration_months > schedule.length ? ` · L’échéancier s’arrête après ${schedule.length} loyers (loyer insuffisant pour amortir le capital).` : '')
      : `<strong>${money(totals.payment)} remboursés sur ${loan.duration_months} mois — dont ${money(totals.interest)} d’intérêts et ${money(totals.capital)} de capital</strong>`
        + `Capital emprunté : ${money(loan.principal)} · coût total prévu (assurance et frais compris) : ${money(loan.total_cost)}`
        + (loan.duration_months > schedule.length ? ` · L’échéancier s’arrête après ${schedule.length} mensualités (mensualité insuffisante pour amortir le capital).` : '');
    const body = $('#loanScheduleBody');
    if (body) {
      const firstRentTag = row => (row.label === '1er loyer' ? ' <small class="loan-first-rent-tag">1er loyer</small>' : '');
      const rows = schedule.map(row => showVat
        ? `<tr class="${row.label === '1er loyer' ? 'loan-schedule-first-rent' : ''}">
            <td><strong>${row.index}</strong>${firstRentTag(row)}</td>
            <td>${fmtDate(row.due_date)}</td>
            <td class="align-right">${money(row.payment)}</td>
            <td class="align-right">${money(row.vat)}</td>
            <td class="align-right"><strong>${money(row.payment_ttc)}</strong></td>
            <td class="align-right">${money(row.interest)}</td>
            <td class="align-right">${money(row.capital)}</td>
            <td class="align-right"><strong>${money(row.remaining)}</strong></td>
          </tr>`
        : `<tr class="${row.label === '1er loyer' ? 'loan-schedule-first-rent' : ''}">
            <td><strong>${row.index}</strong>${firstRentTag(row)}</td>
            <td>${fmtDate(row.due_date)}</td>
            <td class="align-right">${money(row.payment)}</td>
            <td class="align-right">${money(row.interest)}</td>
            <td class="align-right">${money(row.capital)}</td>
            <td class="align-right"><strong>${money(row.remaining)}</strong></td>
          </tr>`).join('');
      const buyoutRow = isRenting && residual > 0
        ? (showVat
          ? `<tr class="loan-schedule-buyout"><td><strong>Rachat</strong></td><td>${loan.buyout_date ? fmtDate(loan.buyout_date) : '—'}</td><td class="align-right">${money(residual)}</td><td class="align-right">${money(residualVat)}</td><td class="align-right"><strong>${money(residual + residualVat)}</strong></td><td class="align-right">${money(0)}</td><td class="align-right">${money(residual)}</td><td class="align-right"><strong>${money(0)}</strong></td></tr>`
          : `<tr class="loan-schedule-buyout"><td><strong>Rachat</strong></td><td>${loan.buyout_date ? fmtDate(loan.buyout_date) : '—'}</td><td class="align-right">${money(residual)}</td><td class="align-right">${money(0)}</td><td class="align-right">${money(residual)}</td><td class="align-right"><strong>${money(0)}</strong></td></tr>`)
        : '';
      body.innerHTML = schedule.length
        ? rows + buyoutRow
        : `<tr><td colspan="${columnCount}">Aucun échéancier : vérifiez le capital, la durée et la mensualité.</td></tr>`;
    }
    $('#loanScheduleModal').showModal();
  } catch (error) {
    showToast(error.message, true);
  }
}

function updateEmailModeBadge() {
  const port = Number($('#emailPort')?.value || 587);
  const badge = $('#emailModeBadge');
  const text = $('#emailModeText');
  let mode = 'clair';
  let label = 'En clair';
  if (port === 465) { mode = 'ssl'; label = 'SSL direct'; }
  else if (port === 587) { mode = 'starttls'; label = 'STARTTLS'; }
  if (badge) { badge.textContent = label; badge.className = `panel-badge email-mode ${mode}`; }
  if (text) {
    text.textContent = mode === 'ssl'
      ? 'Port 465 : connexion chiffrée dès l’ouverture (SSL direct).'
      : mode === 'starttls'
        ? 'Port 587 : connexion en clair puis passage en TLS (STARTTLS).'
        : 'Autre port : connexion sans chiffrement — préférez 587 (STARTTLS) ou 465 (SSL direct).';
  }
}

function applyEmailProvider() {
  const select = $('#emailProvider');
  if (!select) return;
  const provider = (state.settings?.email_providers || []).find(item => item.key === select.value);
  if (!provider || !provider.server) return;
  const server = $('#emailServer');
  const port = $('#emailPort');
  if (server) server.value = provider.server;
  if (port) port.value = provider.port || 587;
  updateEmailModeBadge();
}

function renderSettings(data, options = {}) {
  if (!data) return;
  applyTheme(data.theme || 'light', false);
  applyPalette(data.palette || 'emeraude', false, data.palette_custom);
  applySidebarOptions(data.sidebar_options);
  renderSidebarOptions(data.sidebar_options, data.sidebar_options_meta);
  applyModules(data.modules);
  renderModules(data.modules);
  const select = $('#emailProvider');
  const providers = Array.isArray(data.email_providers) ? data.email_providers : [];
  if (select) {
    select.innerHTML = providers.map(provider => `<option value="${escapeHtml(provider.key)}">${escapeHtml(provider.label)}</option>`).join('');
  }
  const email = data.email || {};
  const set = (id, value) => { const field = document.getElementById(id); if (field) field.value = value ?? ''; };
  set('emailProvider', email.provider || '');
  set('emailServer', email.smtp_server || '');
  set('emailPort', email.smtp_port || 587);
  set('emailSender', email.sender_name || '');
  set('emailUsername', email.username || '');
  const password = $('#emailPassword');
  if (password) password.value = '';
  const passwordHelp = $('#emailPasswordHelp');
  if (passwordHelp) {
    passwordHelp.textContent = email.password_set
      ? 'Un mot de passe est enregistré. Laissez vide pour le conserver.'
      : 'Aucun mot de passe enregistré pour le moment.';
  }
  updateEmailModeBadge();
  renderPivotSetting(data.pivot_day);
  if (data.operation_categories) applyOperationCategories(data.operation_categories);
  renderCategoriesSettings(data);
  renderAuthSettings(data.auth);
  if (options.resetTemplates !== false || !state.letterTemplateMeta.length) {
    initLetterTemplates(data);
  }
}

function renderPivotSetting(value) {
  const select = $('#pivotDay');
  if (!select) return;
  const current = Math.max(1, Math.min(31, Number(value) || 1));
  if (!select.options.length) {
    select.innerHTML = Array.from({ length: 31 }, (_, index) => index + 1)
      .map(day => `<option value="${day}">${day === 1 ? '1er du mois' : `Le ${day}`}</option>`).join('');
  }
  select.value = String(current);
  state.pivotDay = current;
  const badge = $('#pivotBadge');
  if (badge) badge.textContent = current === 1 ? 'LE 1ER' : `LE ${current}`;
  updatePivotPreview();
}

function updatePivotPreview() {
  const select = $('#pivotDay');
  const preview = $('#pivotPreview');
  if (!select || !preview) return;
  const day = Math.max(1, Math.min(31, Number(select.value) || 1));
  if (day === 1) {
    preview.textContent = 'Le mois budgétaire correspond au mois calendaire : chaque nouvelle opération est imputée à son propre mois et le mois en cours suit le calendrier. Les opérations déjà enregistrées ne sont pas modifiées.';
    return;
  }
  const previousDay = day - 1;
  preview.textContent = `Le mois budgétaire commence le ${day} : il couvre du ${day} au ${previousDay} du mois suivant. Une nouvelle opération datée entre le 1er et le ${previousDay} est imputée au mois précédent ; à partir du ${day}, elle appartient au mois en cours. Un mois plus court que ${day} jours commence le dernier jour de ce mois. Côté mois en cours : du 1er au ${previousDay}, le mois en cours reste le mois calendaire ; à partir du ${day}, c’est le mois suivant (le ${day} décembre, le mois en cours devient janvier de l’année suivante). Les opérations déjà enregistrées ne sont pas modifiées.`;
}

async function savePivotDay() {
  const select = $('#pivotDay');
  const status = $('#pivotStatus');
  if (!select) return;
  if (status) status.textContent = 'Enregistrement…';
  try {
    const data = await api('/api/settings', {
      method: 'PUT', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ pivot_day: Number(select.value) }),
    });
    state.settings = data;
    state.pivotDay = Number(data.pivot_day) || 1;
    renderPivotSetting(data.pivot_day);
    if (status) status.textContent = 'Jour pivot enregistré : il s’applique aux prochaines opérations.';
    showToast('Date pivot enregistrée : les opérations existantes ne sont pas modifiées.');
    await handleMonthRollover();
    await refreshDashboard();
    if ($('#view-transactions').classList.contains('active')) loadTransactions();
  } catch (error) {
    if (status) status.textContent = '';
    showToast(error.message, true);
  }
}

function applyOperationCategories(categories) {
  if (!categories) return;
  state.categories = {
    ...(state.categories || {}),
    income: Array.isArray(categories.income) ? categories.income : (state.categories?.income || []),
    expense: Array.isArray(categories.expense) ? categories.expense : (state.categories?.expense || []),
  };
  // Les listes déroulantes déjà affichées (formulaires d’opération et de récurrence)
  // reprennent immédiatement les nouvelles natures sans perdre la sélection en cours.
  const transactionForm = $('#transactionForm');
  if (transactionForm) {
    const kind = transactionForm.elements.kind ? transactionForm.elements.kind.value : 'expense';
    $$('#allocationsList .allocation-row select').forEach(select => refreshCategorySelect(select, kind));
  }
  const recurringSelect = $('#recurringForm [name="category"]');
  if (recurringSelect) {
    const kind = $('#recurringForm [name="kind"]')?.value || 'expense';
    refreshCategorySelect(recurringSelect, kind);
  }
}

function refreshCategorySelect(select, kind) {
  if (!select) return;
  const value = select.value;
  select.innerHTML = categoryOptions(kind, value);
  if (value && ![...select.options].some(option => option.value === value)) {
    select.insertAdjacentHTML('beforeend', `<option value="${escapeHtml(value)}" selected>${escapeHtml(value)}</option>`);
  }
  select.value = value;
}

function renderCategoriesSettings(data) {
  const container = $('#categoriesManager');
  if (!container || !data) return;
  const all = data.operation_categories || { income: [], expense: [] };
  const custom = data.operation_categories_custom || { income: [], expense: [] };
  const sections = [['income', 'Recettes'], ['expense', 'Dépenses']];
  container.innerHTML = sections.map(([kind, label]) => {
    const names = all[kind] || [];
    const customNames = new Set(custom[kind] || []);
    const chips = names.map(name => {
      const isCustom = customNames.has(name);
      const remove = isCustom
        ? `<button type="button" class="category-chip-remove" data-remove-category="${escapeHtml(name)}" data-category-kind="${kind}" title="Retirer cette nature" aria-label="Retirer la nature ${escapeHtml(name)}">×</button>`
        : '';
      const tag = isCustom ? '<em class="category-chip-tag">Ajoutée</em>' : '';
      return `<span class="category-chip${isCustom ? ' custom' : ''}" title="${escapeHtml(name)}">${escapeHtml(name)}${tag}${remove}</span>`;
    }).join('');
    return `<div class="category-group"><div class="category-group-head"><strong>${label}</strong><span>${names.length} nature${names.length === 1 ? '' : 's'}</span></div><div class="category-chip-list">${chips}</div></div>`;
  }).join('');
  const badge = $('#categoriesBadge');
  if (badge) badge.textContent = `${(all.income || []).length + (all.expense || []).length} NATURES`;
}

async function addOperationCategory() {
  const kindSelect = $('#categoryKind');
  const input = $('#newCategoryName');
  const status = $('#categoryStatus');
  if (!kindSelect || !input) return;
  const kind = kindSelect.value;
  const name = input.value.trim();
  if (!name) {
    if (status) status.textContent = 'Saisissez le nom de la nature d’opération.';
    input.focus();
    return;
  }
  const send = force => api('/api/settings/categories', {
    method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ kind, name, force }),
  });
  if (status) status.textContent = 'Vérification…';
  try {
    let data;
    try {
      data = await send(false);
    } catch (error) {
      if (error.status === 409 && error.data && error.data.warning) {
        const candidate = error.data.conflict?.candidate || '';
        const kindLabel = kind === 'income' ? 'une recette' : 'une dépense';
        const question = `${error.message}${candidate ? `\n\nNature existante : « ${candidate} ».` : ''}\n\nVoulez-vous forcer l’ajout de « ${name} » comme ${kindLabel} ?`;
        if (!window.confirm(question)) {
          if (status) status.textContent = 'Ajout annulé : nature proche déjà existante.';
          showToast('Ajout annulé.');
          return;
        }
        data = await send(true);
      } else {
        throw error;
      }
    }
    state.settings = data;
    applyOperationCategories(data.operation_categories);
    renderCategoriesSettings(data);
    input.value = '';
    if (status) status.textContent = data.forced ? 'Nature ajoutée malgré la proximité signalée.' : 'Nature ajoutée.';
    showToast(data.forced ? `Nature « ${name} » ajoutée (forcée).` : `Nature « ${name} » ajoutée.`);
  } catch (error) {
    if (status) status.textContent = error.message;
    showToast(error.message, true);
  }
}

async function removeOperationCategory(kind, name) {
  const status = $('#categoryStatus');
  if (!window.confirm(`Retirer la nature « ${name} » ?\n\nLes opérations déjà enregistrées avec cette nature ne sont pas modifiées.`)) return;
  if (status) status.textContent = 'Retrait…';
  try {
    const data = await api(`/api/settings/categories?kind=${encodeURIComponent(kind)}&name=${encodeURIComponent(name)}`, { method: 'DELETE' });
    state.settings = data;
    applyOperationCategories(data.operation_categories);
    renderCategoriesSettings(data);
    if (status) status.textContent = 'Nature retirée.';
    showToast(`Nature « ${name} » retirée.`);
  } catch (error) {
    if (status) status.textContent = error.message;
    showToast(error.message, true);
  }
}

function renderAuthSettings(auth) {
  if (!auth) return;
  const badge = $('#authBadge');
  const methods = [];
  if (auth.google_ready) methods.push('GOOGLE');
  if (auth.password_set) methods.push('MOT DE PASSE');
  if (badge) badge.textContent = methods.length ? methods.join(' + ') : 'NON CONFIGURÉ';
  const set = (id, value) => { const field = document.getElementById(id); if (field) field.value = value ?? ''; };
  set('authGoogleClientId', auth.google_client_id || '');
  set('authGoogleClientSecret', '');
  const secretHelp = $('#authGoogleSecretHelp');
  if (secretHelp) {
    secretHelp.textContent = auth.google_client_secret_set
      ? 'Un client secret est enregistré. Laissez vide pour le conserver.'
      : 'Collez le client secret généré par Google Cloud Console.';
  }
  const emails = $('#authAllowedEmails');
  if (emails && document.activeElement !== emails) emails.value = (auth.allowed_emails || []).join(', ');
  set('authGoogleRedirect', auth.google_redirect_uri || '');
  const currentField = $('#authCurrentPasswordField');
  if (currentField) currentField.hidden = !auth.password_set;
  set('authCurrentPassword', '');
  set('authNewPassword', '');
  set('authNewPasswordConfirm', '');
  const minLength = Number(auth.password_min_length || 12);
  ['authNewPassword', 'authNewPasswordConfirm'].forEach(id => {
    const field = document.getElementById(id);
    if (field) field.minLength = minLength;
  });
  const label = $('#authNewPasswordLabel');
  if (label) label.textContent = `Nouveau mot de passe (${minLength} caractères min.)`;
  const hint = $('#authPasswordHint');
  if (hint) {
    hint.textContent = auth.password_set
      ? 'Le mot de passe actuel est demandé pour le modifier. Changer le mot de passe déconnecte les autres appareils.'
      : 'Aucun mot de passe de secours : la connexion se fait par Google. Définissez-en un pour pouvoir vous connecter sans Internet.';
  }
}

async function saveAuthGoogle() {
  const status = $('#authGoogleStatus');
  if (status) status.textContent = 'Enregistrement…';
  const payload = {
    client_id: $('#authGoogleClientId').value.trim(),
    client_secret: $('#authGoogleClientSecret').value,
    allowed_emails: $('#authAllowedEmails').value,
  };
  try {
    const data = await api('/api/auth/google', {
      method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload),
    });
    state.settings = data;
    renderSettings(data, { resetTemplates: false });
    if (status) {
      status.textContent = data.auth?.google_ready
        ? 'Connexion Google activée.'
        : 'Enregistré — Google reste inactif tant que le client ID, le secret et une adresse autorisée ne sont pas tous renseignés.';
    }
    showToast('Réglages de connexion enregistrés.');
  } catch (error) {
    if (status) status.textContent = '';
    showToast(error.message, true);
  }
}

async function saveAuthPassword() {
  const status = $('#authPasswordStatus');
  const newPassword = $('#authNewPassword').value;
  const confirm = $('#authNewPasswordConfirm').value;
  if (newPassword !== confirm) {
    showToast('Les deux mots de passe ne correspondent pas.', true);
    return;
  }
  if (status) status.textContent = 'Enregistrement…';
  try {
    const data = await api('/api/auth/password', {
      method: 'PUT', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        current_password: $('#authCurrentPassword')?.value || '',
        new_password: newPassword,
        confirm_password: confirm,
      }),
    });
    state.settings = data;
    renderSettings(data, { resetTemplates: false });
    if (status) status.textContent = 'Mot de passe enregistré.';
    showToast('Mot de passe enregistré.');
  } catch (error) {
    if (status) status.textContent = '';
    showToast(error.message, true);
  }
}

function initLetterTemplates(data) {
  const meta = Array.isArray(data.rental_letter_meta) ? data.rental_letter_meta : [];
  const letters = data.rental_letters || {};
  const defaults = data.rental_letter_defaults || {};
  state.letterTemplateMeta = meta;
  state.letterTemplateDefaults = defaults;
  state.letterTemplatePlaceholders = Array.isArray(data.rental_letter_placeholders) ? data.rental_letter_placeholders : [];
  state.letterTemplateDrafts = {};
  meta.forEach(item => {
    const tpl = letters[item.key] || defaults[item.key] || { subject: '', body: '' };
    state.letterTemplateDrafts[item.key] = { subject: tpl.subject || '', body: tpl.body || '' };
  });
  const select = $('#letterTemplateKey');
  if (select) {
    select.innerHTML = meta.map(item => `<option value="${escapeHtml(item.key)}">${escapeHtml(item.title)}</option>`).join('');
    if (!meta.some(item => item.key === state.letterTemplateKey)) state.letterTemplateKey = meta[0]?.key || 'relance';
    select.value = state.letterTemplateKey;
  }
  renderLetterTemplateFields();
}

function renderLetterTemplateFields() {
  const key = state.letterTemplateKey;
  const draft = state.letterTemplateDrafts[key] || { subject: '', body: '' };
  const subjectField = $('#letterTemplateSubject');
  const bodyField = $('#letterTemplateBody');
  if (subjectField) subjectField.value = draft.subject || '';
  if (bodyField) bodyField.value = draft.body || '';
  const select = $('#letterTemplateKey');
  if (select) select.value = key;
  const metaItem = state.letterTemplateMeta.find(item => item.key === key);
  const badge = $('#letterTemplateBadge');
  if (badge) badge.textContent = (metaItem?.title || 'MODÈLE').toUpperCase();
  const list = $('#letterPlaceholdersList');
  if (list) list.innerHTML = state.letterTemplatePlaceholders.map(item => `<li><code>${escapeHtml(item.token)}</code> — ${escapeHtml(item.label)}</li>`).join('');
  const status = $('#letterTemplateStatus');
  if (status) status.textContent = '';
}

function syncLetterTemplateDraft() {
  const key = state.letterTemplateKey;
  if (!key) return;
  state.letterTemplateDrafts[key] = {
    subject: $('#letterTemplateSubject')?.value || '',
    body: $('#letterTemplateBody')?.value || '',
  };
}

function handleLetterTemplateSelection() {
  syncLetterTemplateDraft();
  const select = $('#letterTemplateKey');
  state.letterTemplateKey = select ? select.value : state.letterTemplateKey;
  renderLetterTemplateFields();
}

async function saveLetterTemplates() {
  syncLetterTemplateDraft();
  const status = $('#letterTemplateStatus');
  if (status) status.textContent = 'Enregistrement…';
  try {
    const data = await api('/api/settings', {
      method: 'PUT', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ rental_letters: state.letterTemplateDrafts }),
    });
    state.settings = data;
    initLetterTemplates(data);
    if (status) status.textContent = 'Modèle de courrier enregistré.';
    showToast('Modèles de courriers enregistrés.');
  } catch (error) {
    if (status) status.textContent = '';
    showToast(error.message, true);
  }
}

function resetLetterTemplate() {
  const key = state.letterTemplateKey;
  const fallback = state.letterTemplateDefaults?.[key];
  if (!fallback) return;
  state.letterTemplateDrafts[key] = { subject: fallback.subject || '', body: fallback.body || '' };
  renderLetterTemplateFields();
  const status = $('#letterTemplateStatus');
  if (status) status.textContent = 'Modèle par défaut rétabli — cliquez sur « Enregistrer le modèle » pour l’appliquer.';
}

async function loadSettings() {
  try {
    if (customPalettePending) await saveCustomPalette();
    const data = await api('/api/settings');
    state.settings = data;
    state.settingsLoaded = true;
    renderSettings(data);
    await loadBackup();
  } catch (error) {
    showToast(error.message, true);
  }
}

async function saveSettingsEmail() {
  const status = $('#emailStatus');
  const result = $('#emailTestResult');
  if (result) result.hidden = true;
  if (status) status.textContent = 'Enregistrement…';
  const payload = {
    provider: $('#emailProvider').value,
    smtp_server: $('#emailServer').value,
    smtp_port: Number($('#emailPort').value || 587),
    sender_name: $('#emailSender').value,
    username: $('#emailUsername').value,
    password: $('#emailPassword').value,
  };
  try {
    const data = await api('/api/settings', {
      method: 'PUT', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({email: payload}),
    });
    state.settings = data;
    renderSettings(data, { resetTemplates: false });
    if (status) status.textContent = 'Paramètres e-mail enregistrés.';
    showToast('Configuration e-mail enregistrée.');
  } catch (error) {
    if (status) status.textContent = '';
    showToast(error.message, true);
  }
}

async function testSettingsEmail() {
  const status = $('#emailStatus');
  const result = $('#emailTestResult');
  if (status) status.textContent = 'Test en cours…';
  if (result) { result.hidden = true; result.textContent = ''; }
  try {
    const data = await api('/api/settings/email/test', {
      method: 'POST', headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({recipient: $('#emailTestRecipient').value}),
    });
    if (status) status.textContent = '';
    if (result) {
      result.hidden = false;
      result.className = 'settings-test-result ok';
      result.textContent = `✓ ${data.message || 'E-mail de test envoyé.'}`;
    }
    showToast('E-mail de test envoyé.');
  } catch (error) {
    if (status) status.textContent = '';
    const details = error.data || {};
    const advice = details.conseil ? ` Conseil : ${details.conseil}` : '';
    if (result) {
      result.hidden = false;
      result.className = 'settings-test-result error';
      result.textContent = `✗ ${details.error || error.message}${advice}`;
    }
    showToast('Le test d’envoi a échoué.', true);
  }
}

function clearImport() {
  state.importFile=null; state.importSheets=[]; state.selectedSheet='';
  $('#importFile').value=''; $('#importResults').hidden=true; $('#importResults').innerHTML=''; $('#importError').textContent=''; $('#confirmImport').disabled=true;
}

async function previewImport(file) {
  clearImport(); state.importFile=file;
  const body=new FormData(); body.append('file',file);
  $('#importError').textContent='Lecture du classeur…';
  try {
    const data=await api('/api/import/preview',{method:'POST',body}); state.importSheets=data.sheets;
    $('#importError').textContent=''; $('#importResults').hidden=false;
    $('#importResults').innerHTML=`<p class="import-results-title">${escapeHtml(file.name)} · choisissez une feuille à importer</p>${data.sheets.map((sheet,index)=>`<label class="import-sheet-option"><input type="radio" name="sheet" value="${escapeHtml(sheet.name)}" ${index===0?'checked':''}><span><strong>${escapeHtml(sheet.name)} · ${sheet.count} opération${sheet.count===1?'':'s'}</strong><small>${money(sheet.income)} de recettes · ${money(sheet.expense)} de dépenses · ${sheet.unclassified} à classer</small></span><b>${sheet.year}</b></label>`).join('')}`;
    state.selectedSheet=data.sheets[0]?.name||''; $('#confirmImport').disabled=!state.selectedSheet;
  } catch(error) { $('#importError').textContent=error.message; }
}

async function commitImport() {
  if(!state.importFile||!state.selectedSheet)return;
  const body=new FormData(); body.append('file',state.importFile); body.append('sheet',state.selectedSheet);
  $('#confirmImport').disabled=true; $('#confirmImport').textContent='Import en cours…';
  try { const result=await api('/api/import/commit',{method:'POST',body}); $('#importModal').close(); showToast(`${result.imported} opération${result.imported===1?'':'s'} importée${result.imported===1?'':'s'} pour ${result.year}.`); state.year=result.year; ensureYearOption(result.year); renderYearSelectors(); await refreshDashboard(); if($('#view-transactions').classList.contains('active'))loadTransactions(); }
  catch(error) { $('#importError').textContent=error.message; }
  finally { $('#confirmImport').textContent='Importer la feuille sélectionnée'; $('#confirmImport').disabled=!state.selectedSheet; }
}

// ---- Projets du ménage et des membres : gestion, étapes, budget, seuil de dépassement et assistant ----
const PROJECT_PRIORITY_RANK = { 'Haute': 0, 'Moyenne': 1, 'Basse': 2 };
const PROJECT_STATUS_RANK = { 'En cours': 0, 'En pause': 1, 'À l’étude': 2, 'Réalisé': 3, 'Arrêté': 4 };
const PROJECT_STATUS_CLASS = { 'En cours': 'active', 'En pause': 'frozen', 'À l’étude': 'pending', 'Réalisé': 'settled', 'Arrêté': 'abandoned' };
const PROJECT_PRIORITY_CLASS = { 'Haute': 'high', 'Moyenne': 'medium', 'Basse': 'low' };
const PROJECT_ACTION_ICONS = { start: '▶', pause: '⏸', resume: '▶', finish: '🏁', stop: '⛔', reopen: '↻' };
const PROJECT_LIFECYCLE_LABELS = {
  start: 'Lancé', pause: 'Gelé', resume: 'Repris', finish: 'Réalisé', stop: 'Arrêté', reopen: 'Rouvert',
};
const PROJECT_CATEGORY_SUGGESTIONS = [
  'Vie / famille', 'Sport', 'Artistique', 'Voyage', 'Célébration religieuse',
  'Achat immobilier (Belgique)', 'Achat immobilier (étranger)', 'Achat véhicule',
  'Professionnel', 'Privé',
];
const PROJECT_CATEGORY_OTHER = '__autre__';
// Liquidité de l’épargne : même classement que le serveur.
const PROJECT_LIQUIDITY = {
  'Compte courant': { level: 'available', delay: 'disponible immédiatement' },
  'Épargne': { level: 'available', delay: 'virement possible le jour même' },
  'Compte spécial': { level: 'available', delay: 'compte dédié au projet' },
  'Compte titre': { level: 'conditional', delay: 'vente des titres puis virement (quelques jours ouvrés)' },
  'Compte crypto': { level: 'conditional', delay: 'vente puis virement (quelques jours ouvrés)' },
  'Gestion discrétionnaire': { level: 'managed', delay: 'demande à la banque, signatures puis délai' },
};
const PROJECT_LIQUIDITY_LABELS = {
  available: 'disponible immédiatement',
  conditional: 'à vendre avant de disposer des fonds',
  managed: 'à demander à la banque (délai)',
  blocked: 'gelé ou bloqué : non mobilisable',
};
const PROJECT_FROZEN_STATUSES = ['Gelé', 'Bloqué'];

function projectIcon(category) {
  const key = String(category || '').toLocaleLowerCase('fr');
  if (!key) return '🎯';
  if (key.includes('véhicule') || key.includes('vehicule') || key.includes('voiture') || key.includes('moto')) return '🚗';
  if (key.includes('sport') || key.includes('club') || key.includes('course') || key.includes('foot') || key.includes('tennis')) return '⚽';
  if (key.includes('artist') || key.includes('danse') || key.includes('musique') || key.includes('art ') || key.includes('peinture')) return '🎨';
  if (key.includes('voyage')) return '✈️';
  if (key.includes('relig') || key.includes('bapt') || key.includes('mariage') || key.includes('célébration') || key.includes('celebration')) return '🕊️';
  if (key.includes('immobil')) return '🏠';
  if (key.includes('profession')) return '💼';
  if (key.includes('vie') || key.includes('famille') || key.includes('anniversaire') || key.includes('fête') || key.includes('fete')) return '💍';
  if (key.includes('privé') || key.includes('prive')) return '🔒';
  return '🎯';
}

function projectMembers() {
  return (state.members || []).filter(member => member.active);
}

function projectMemberIncome(member) {
  return Number(member?.social?.monthly?.net || 0);
}

function projectMonthsLeft(targetDate) {
  if (!targetDate) return null;
  const target = new Date(`${targetDate}T12:00:00`);
  if (Number.isNaN(target.getTime())) return null;
  const today = new Date();
  today.setHours(12, 0, 0, 0);
  if (target < today) return 0;
  return Math.max(1, (target.getFullYear() - today.getFullYear()) * 12 + (target.getMonth() - today.getMonth()));
}

// Épargne du périmètre du projet (comptes communs ou du membre), ventilée par liquidité.
function projectSavings(memberId) {
  const accounts = (state.savingsAccounts || []).filter(account => (
    memberId
      ? Number(account.member_id) === Number(memberId)
      : (account.member_id === null || account.member_id === undefined)
  )).map(account => {
    const type = account.account_type || 'Épargne';
    const status = account.status || 'Actif';
    const frozen = PROJECT_FROZEN_STATUSES.includes(status);
    const rule = PROJECT_LIQUIDITY[type] || { level: 'available', delay: 'disponible' };
    const level = frozen ? 'blocked' : rule.level;
    return {
      id: account.id,
      name: account.name || '',
      account_type: type,
      status,
      balance: Math.max(0, Number(account.balance || 0)),
      liquidity: level,
      liquidity_label: PROJECT_LIQUIDITY_LABELS[level],
      delay: frozen ? 'compte gelé ou bloqué : aucune libération possible' : rule.delay,
    };
  });
  const sum = level => Math.round(accounts.filter(account => account.liquidity === level)
    .reduce((total, account) => total + account.balance, 0) * 100) / 100;
  const available = sum('available');
  const conditional = sum('conditional');
  const managed = sum('managed');
  const blocked = sum('blocked');
  return {
    scope: memberId ? 'member' : 'common',
    scope_label: memberId ? 'du membre' : 'du foyer',
    accounts, count: accounts.length,
    available, conditional, managed, blocked,
    total: Math.round((available + conditional + managed + blocked) * 100) / 100,
    releasable: Math.round((available + conditional + managed) * 100) / 100,
  };
}

// Avis de liquidité : l’épargne existe-t-elle, et peut-on la libérer à temps ?
function projectSavingsWarnings(savings, remaining, cashNeeded) {
  const warnings = [];
  if (remaining <= 0) return warnings;
  if (!savings.count) {
    warnings.push({
      level: 'info',
      message: 'Aucun compte de ce périmètre n’est renseigné dans Mon ménage : l’épargne mobilisable n’est pas prise en compte.',
    });
    return warnings;
  }
  if (savings.available >= remaining) {
    warnings.push({
      level: 'info',
      message: `L’épargne disponible immédiatement (${money(savings.available)}) couvre le reste à financer (${money(remaining)}) : le projet est réalisable sans effort d’épargne supplémentaire.`,
    });
  }
  if (cashNeeded > 0) {
    if (savings.managed > 0) {
      warnings.push({
        level: 'risk',
        message: `Gestion discrétionnaire : ${money(savings.managed)} ne se libèrent pas dans l’heure — une demande écrite à la banque, des signatures et un délai sont nécessaires. Le système ne gère pas ce délai : anticipez la demande avant l’échéance du projet.`,
      });
    }
    if (savings.conditional > 0) {
      warnings.push({
        level: 'warn',
        message: `Comptes titres / crypto : ${money(savings.conditional)} doivent être vendus au cours du marché puis virés (quelques jours ouvrés) — le montant encaissé n’est pas garanti.`,
      });
    }
    const gap = Math.round((remaining - savings.releasable) * 100) / 100;
    if (savings.available > 0 && gap > 0) {
      warnings.push({
        level: 'info',
        message: `Épargne totale mobilisable (${money(savings.releasable)}) inférieure au reste à financer : ${money(gap)} devront venir des revenus ou d’un financement.`,
      });
    }
  }
  if (savings.blocked > 0) {
    warnings.push({
      level: 'warn',
      message: `${money(savings.blocked)} placés sur des comptes gelés ou bloqués ne sont pas mobilisables et ne sont pas comptés dans l’épargne du projet.`,
    });
  }
  return warnings;
}

// Même logique que l’assistant du serveur : épargne mobilisable, puis effort mensuel / revenu net.
function projectAdequacy({ memberId, budget, spent, targetDate }) {
  const scope = memberId ? 'member' : 'common';
  const members = projectMembers();
  const income = memberId
    ? projectMemberIncome(members.find(member => Number(member.id) === Number(memberId))
      || (state.members || []).find(member => Number(member.id) === Number(memberId)))
    : members.reduce((sum, member) => sum + projectMemberIncome(member), 0);
  const remaining = Math.max(0, Math.round((Number(budget || 0) - Number(spent || 0)) * 100) / 100);
  const monthsLeft = projectMonthsLeft(targetDate);
  const scopeLabel = scope === 'member' ? 'du membre' : 'du foyer';
  const savings = projectSavings(memberId);
  const usable = Math.round(Math.min(remaining, savings.available) * 100) / 100;
  const cashNeeded = Math.round(Math.max(0, remaining - usable) * 100) / 100;
  const result = {
    scope, income, remaining, cash_needed: cashNeeded, savings_used: usable, savings,
    months_left: monthsLeft, monthly_needed: 0, percent: 0,
    level: 'unknown', label: 'Revenus non renseignés',
    advice: 'Renseignez le salaire net dans Mon ménage › Carrière et situation professionnelle pour évaluer l’adéquation du budget.',
    warnings: projectSavingsWarnings(savings, remaining, cashNeeded),
  };
  if (remaining <= 0) {
    result.level = 'covered';
    result.label = 'Budget couvert';
    result.advice = 'Le montant dépensé couvre déjà le budget prévu : aucun effort d’épargne n’est nécessaire.';
    return result;
  }
  if (cashNeeded <= 0) {
    result.level = 'savings';
    result.label = 'Réalisable sur l’épargne';
    result.savings_used = remaining;
    result.advice = `Le reste à financer de ${money(remaining)} est couvert par l’épargne disponible immédiatement (${money(savings.available)} sur les comptes ${scopeLabel}). Aucun effort mensuel n’est nécessaire ; vérifiez seulement que ces fonds ne sont pas déjà réservés à autre chose.`;
    return result;
  }
  if (monthsLeft === null) {
    result.label = 'Échéance non définie';
    result.advice = `Il reste ${money(cashNeeded)} à financer après l’épargne mobilisable. Indiquez une date cible pour calculer l’effort mensuel nécessaire et juger de l’adéquation.`;
    return result;
  }
  const monthly = monthsLeft === 0 ? cashNeeded : Math.round(cashNeeded / monthsLeft * 100) / 100;
  result.monthly_needed = monthly;
  if (income <= 0) {
    result.advice = `Il reste ${money(remaining)} à financer${usable > 0 ? ` (soit ${money(cashNeeded)} après l’épargne mobilisable)` : ''}${monthsLeft ? ` en ${monthsLeft} mois (${money(monthly)}/mois).` : ' immédiatement.'}`;
    return result;
  }
  const ratio = monthly / income;
  const percent = Math.round(ratio * 100);
  result.percent = percent;
  let level = 'risky';
  let label = 'Risqué';
  let tail = 'Le budget dépasse la capacité d’épargne : revoyez le montant ou la date cible.';
  if (monthsLeft === 0) {
    label = 'Échéance dépassée';
    tail = 'La date cible est dépassée : le reste à financer doit être disponible maintenant.';
  } else if (ratio <= 0.10) {
    level = 'comfortable';
    label = 'Très confortable';
    tail = 'Le projet tient sans effort particulier.';
  } else if (ratio <= 0.25) {
    level = 'ok';
    label = 'Confortable';
    tail = 'Le projet reste soutenable : provisionnez la somme chaque mois.';
  } else if (ratio <= 0.40) {
    level = 'tight';
    label = 'Tendu';
    tail = 'Allongez la date cible ou réduisez le budget pour revenir sous 25 % du revenu net.';
  }
  const effort = monthsLeft
    ? `${money(monthly)} par mois pendant ${monthsLeft} mois`
    : `${money(monthly)} à débloquer immédiatement`;
  const savingsNote = usable > 0
    ? ` (l’épargne mobilisable de ${money(usable)} ramène le besoin de ${money(remaining)} à ${money(cashNeeded)})`
    : '';
  result.level = level;
  result.label = label;
  result.advice = `${effort} = ${percent} % du revenu net mensuel ${scopeLabel} (${money(income)})${savingsNote}. ${tail}`;
  return result;
}

function projectWarningsHtml(warnings) {
  if (!Array.isArray(warnings) || !warnings.length) return '';
  return `<ul class="project-alerts">${warnings.map(item => (
    `<li class="level-${escapeHtml(item.level || 'info')}"><span>${escapeHtml(item.message)}</span></li>`
  )).join('')}</ul>`;
}

function projectSavingsFactsHtml(savings) {
  if (!savings || !savings.count) return '';
  const facts = [
    ['Épargne mobilisable', savings.available, 'available'],
    ['Titres / crypto (à vendre)', savings.conditional, 'conditional'],
    ['Gestion discrétionnaire', savings.managed, 'managed'],
    ['Gelé ou bloqué', savings.blocked, 'blocked'],
  ].filter(([, amount]) => Number(amount) > 0);
  return `<div class="project-savings">
    <div class="project-savings-head"><strong>Épargne du périmètre</strong><span>${savings.count} compte${savings.count === 1 ? '' : 's'} · ${money(savings.total)} au total</span></div>
    <div class="project-savings-facts">${facts.map(([label, amount, level]) => (
      `<span class="project-savings-fact level-${level}"><span>${escapeHtml(label)}</span><strong>${money(amount)}</strong></span>`
    )).join('')}</div>
  </div>`;
}

function findProject(id) {
  return (state.projects || []).find(item => item.id === Number(id));
}

function populateProjectCategories() {
  const select = $('#projectCategorySelect');
  if (!select) return;
  const current = select.value;
  const extra = (state.projects || []).map(project => String(project.category || '').trim()).filter(Boolean);
  const names = [...new Set([...PROJECT_CATEGORY_SUGGESTIONS, ...extra])];
  if (current && current !== PROJECT_CATEGORY_OTHER && !names.includes(current)) names.unshift(current);
  select.innerHTML = '<option value="">Aucun type (facultatif)</option>'
    + names.map(name => `<option value="${escapeHtml(name)}">${escapeHtml(name)}</option>`).join('')
    + `<option value="${PROJECT_CATEGORY_OTHER}">Autre type (préciser)…</option>`;
  select.value = current;
}

// Le type d’activité est une liste de suggestions ; « Autre type (préciser)… » ouvre la saisie libre.
function applyProjectCategoryMode() {
  const select = $('#projectCategorySelect');
  const field = $('#projectCategoryOtherField');
  const form = $('#projectForm');
  if (!select || !field) return;
  const other = select.value === PROJECT_CATEGORY_OTHER;
  field.hidden = !other;
  if (!other && form?.elements.category_other) form.elements.category_other.value = '';
}

function projectCategoryValue() {
  const form = $('#projectForm');
  const select = $('#projectCategorySelect');
  if (!form || !select) return '';
  if (select.value === PROJECT_CATEGORY_OTHER) return (form.elements.category_other?.value || '').trim();
  return select.value;
}

function setProjectCategory(value) {
  const form = $('#projectForm');
  const select = $('#projectCategorySelect');
  if (!form || !select) return;
  const text = String(value || '').trim();
  const known = [...select.options].some(option => option.value === text && text !== PROJECT_CATEGORY_OTHER);
  if (!text) { select.value = ''; form.elements.category_other.value = ''; }
  else if (known) { select.value = text; form.elements.category_other.value = ''; }
  else { select.value = PROJECT_CATEGORY_OTHER; form.elements.category_other.value = text; }
  applyProjectCategoryMode();
}

function bindProjectEvents() {
  $('#openProject')?.addEventListener('click', () => openProject());
  $$('[data-new-project]').forEach(button => button.addEventListener('click', () => openProject()));
  $('#projectForm')?.addEventListener('submit', saveProject);
  ['budget', 'spent', 'overshoot_pct', 'target_date', 'member_id', 'label', 'category_other'].forEach(name => {
    $('#projectForm')?.elements[name]?.addEventListener('input', updateProjectPreview);
    $('#projectForm')?.elements[name]?.addEventListener('change', updateProjectPreview);
  });
  $('#projectCategorySelect')?.addEventListener('change', () => { applyProjectCategoryMode(); updateProjectPreview(); });
  $('#computeProjectAdequacy')?.addEventListener('click', event => {
    event.preventDefault();
    updateProjectPreview();
    const status = $('#projectCalcStatus');
    if (status) status.textContent = `${status.textContent || 'Adéquation évaluée'} · évalué`;
  });
  $('#projectSearch')?.addEventListener('input', event => { state.projectSearch = event.target.value; renderProjects(); });
  $('#projectScopeFilter')?.addEventListener('change', event => { state.projectMember = event.target.value; renderProjects(); });
  $('#view-projets')?.addEventListener('click', handleProjectActions);
  $('#projectStepForm')?.addEventListener('submit', saveProjectStep);
}

async function loadProjects() {
  try {
    const [projects, accounts] = await Promise.all([
      api('/api/projects'),
      api('/api/savings').catch(() => state.savingsAccounts || []),
    ]);
    state.projects = Array.isArray(projects) ? projects : [];
    if (Array.isArray(accounts)) state.savingsAccounts = accounts;
    populateProjectCategories();
    renderProjects();
  } catch (error) {
    showToast(error.message, true);
  }
}

function sortProjects() {
  state.projects = [...(state.projects || [])].sort((a, b) => {
    const statusDiff = (PROJECT_STATUS_RANK[a.status] ?? 9) - (PROJECT_STATUS_RANK[b.status] ?? 9);
    if (statusDiff) return statusDiff;
    const priorityDiff = (PROJECT_PRIORITY_RANK[a.priority] ?? 1) - (PROJECT_PRIORITY_RANK[b.priority] ?? 1);
    if (priorityDiff) return priorityDiff;
    const dateDiff = String(a.target_date || '9999-12-31').localeCompare(String(b.target_date || '9999-12-31'));
    if (dateDiff) return dateDiff;
    return String(a.label || '').localeCompare(String(b.label || ''), 'fr');
  });
  return state.projects;
}

function replaceProject(saved) {
  if (!saved || !saved.id) return;
  const list = [...(state.projects || [])];
  const index = list.findIndex(item => Number(item.id) === Number(saved.id));
  if (index >= 0) list[index] = saved;
  else list.push(saved);
  state.projects = list;
  sortProjects();
}

function projectStepRowHtml(project, step) {
  const meta = [
    step.due_date ? fmtDate(step.due_date) : '',
    Number(step.amount || 0) > 0 ? money(step.amount) : '',
    step.note || '',
  ].filter(Boolean);
  return `<li class="project-step ${step.done ? 'done' : ''}">
    <button type="button" class="project-step-mark" data-project-step-toggle="${step.id}" data-project-id="${project.id}" aria-pressed="${step.done ? 'true' : 'false'}" title="${step.done ? 'Marquer comme à faire' : 'Marquer comme réalisée'}">${step.done ? '✓' : ''}</button>
    <span class="project-step-body"><strong>${escapeHtml(step.label)}</strong>${meta.length ? `<small>${escapeHtml(meta.join(' · '))}</small>` : ''}</span>
    <span class="pay-actions"><button type="button" class="mini-icon" data-project-step-edit="${step.id}" data-project-id="${project.id}" title="Modifier l’étape" aria-label="Modifier l’étape ${escapeHtml(step.label)}">✎</button><button type="button" class="mini-icon danger" data-project-step-delete="${step.id}" data-project-id="${project.id}" title="Supprimer l’étape" aria-label="Supprimer l’étape ${escapeHtml(step.label)}">×</button></span>
  </li>`;
}

function projectCardHtml(project) {
  const budget = Number(project.budget || 0);
  const spent = Number(project.spent || 0);
  const overshootPct = Number(project.overshoot_pct || 0);
  const limitAmount = Number(project.overshoot_limit || 0) || budget * (1 + overshootPct / 100);
  const spentPct = budget > 0 ? Math.round(spent / budget * 1000) / 10 : 0;
  const barWidth = limitAmount > 0 ? Math.max(0, Math.min(100, spent / limitAmount * 100)) : 0;
  const markerPos = limitAmount > 0 ? Math.max(0, Math.min(100, budget / limitAmount * 100)) : 100;
  const overBudget = budget > 0 && spent > budget + 0.005;
  const overshoot = Boolean(project.overshoot);
  const spentClass = overshoot ? 'over' : (overBudget ? 'warn' : '');
  const adequacy = project.adequacy || {};
  const adequacyLevel = adequacy.level || 'unknown';
  const steps = Array.isArray(project.steps) ? project.steps : [];
  const stepsDone = Number(project.steps_done || 0);
  const stepsTotal = Number(project.steps_total || steps.length);
  const stepsAmount = Number(project.steps_amount || 0);
  const scopeLabel = project.member_id === null || project.member_id === undefined
    ? 'Commun (foyer)'
    : (project.member_name || 'Membre');
  const metaBits = [
    project.category ? `${projectIcon(project.category)} ${project.category}` : '',
    `Périmètre : ${scopeLabel}`,
    project.start_date ? `Début ${fmtDate(project.start_date)}` : '',
    project.target_date ? `Cible ${fmtDate(project.target_date)}` : '',
  ].filter(Boolean);
  const tags = [
    project.category ? `<span class="rental-tag">${escapeHtml(project.category)}</span>` : '',
    `<span class="rental-tag">${escapeHtml(scopeLabel)}</span>`,
    project.target_date ? `<span class="rental-tag">🎯 ${fmtDate(project.target_date)}${project.days_left !== null && project.days_left !== undefined ? ` · ${project.days_left < 0 ? 'échéance dépassée' : `dans ${numberFmt(project.days_left, 0)} j`}` : ''}</span>` : '',
  ].filter(Boolean).join('');
  const statusClass = PROJECT_STATUS_CLASS[project.status] || 'pending';
  const priorityClass = PROJECT_PRIORITY_CLASS[project.priority] || 'medium';
  const stepsHtml = steps.length
    ? `<div class="project-steps">
        <div class="project-steps-head"><strong>Étapes &amp; phases</strong><span>${stepsDone} / ${stepsTotal} réalisée${stepsDone === 1 ? '' : 's'}${stepsAmount > 0 ? ` · ${money(stepsAmount)} chiffrés sur ${money(budget)}` : ''}</span></div>
        <ul class="project-step-list">${steps.map(step => projectStepRowHtml(project, step)).join('')}</ul>
      </div>`
    : `<div class="rental-empty-note">Aucune étape définie : ajoutez les phases du projet (devis, réservation, paiement…) pour suivre son avancement.</div>`;
  const overshootNote = overshoot
    ? `<span class="project-overshoot-alert">⚠️ Dépassement du seuil accepté de ${money(project.overshoot_over || 0)} (budget + ${numberFmt(overshootPct, 0)} % = ${money(limitAmount)})</span>`
    : '';
  const lifecycle = projectLifecycleHtml(project);
  const links = Array.isArray(project.links) ? project.links : [];
  const linksHtml = links.length
    ? `<div class="project-links"><strong>Éléments liés au projet</strong>${links.map(link => (
      `<button type="button" class="project-link" data-project-goto="${escapeHtml(link.view || '')}"><span>${escapeHtml(link.kind_label || link.kind)}</span><b>${escapeHtml(link.label || '')}</b> →</button>`
    )).join('')}</div>`
    : '';
  const automations = Array.isArray(project.automations) ? project.automations : [];
  const pendingAutomations = automations.filter(item => !item.done);
  const automateButton = pendingAutomations.length
    ? `<button type="button" class="button button-quiet" data-project-automate="${project.id}">⚙ Automatiser</button>`
    : '';
  // Actions de suivi proposées par le serveur selon le statut (lancer, geler, reprendre, réaliser, arrêter, rouvrir).
  const followButtons = (Array.isArray(project.actions) ? project.actions : []).map(action => (
    `<button type="button" class="button ${action.action === 'start' || action.action === 'resume' ? 'button-primary-soft' : 'button-quiet'}${action.action === 'stop' ? ' button-danger-soft' : ''}" data-project-status="${action.action}" data-project-id="${project.id}">${PROJECT_ACTION_ICONS[action.action] || ''} ${escapeHtml(action.short)}</button>`
  )).join('');
  const actions = `<div class="rental-card-actions">
    ${followButtons}
    ${automateButton}
    <button type="button" class="button button-quiet" data-project-step-add="${project.id}">＋ Ajouter une étape</button>
    <button type="button" class="button button-quiet" data-project-edit="${project.id}">✎ Modifier</button>
    <button type="button" class="button button-quiet" data-project-delete="${project.id}">🗑 Supprimer</button>
  </div>`;
  const stopReasonNote = project.status === 'Arrêté' && project.stop_reason
    ? `<p class="project-stop-reason"><strong>Motif d’arrêt :</strong> ${escapeHtml(project.stop_reason)}</p>`
    : '';
  return `<article class="rental-card project-card ${overshoot ? 'is-over' : ''} ${project.status === 'Arrêté' ? 'is-stopped' : ''}" data-project-card="${project.id}">
    <div class="rental-card-head">
      <div class="rental-card-title"><span class="rental-card-icon">${projectIcon(project.category)}</span><div><strong>${escapeHtml(project.label)}</strong><small>${metaBits.map(escapeHtml).join(' · ')}</small><div class="rental-card-tags">${tags}</div></div></div>
      <div class="project-card-badges">
        <span class="project-badge status-${statusClass}">${escapeHtml(project.status)}</span>
        <span class="project-badge priority-${priorityClass}">Priorité ${escapeHtml(project.priority)}</span>
      </div>
    </div>
    ${project.objective ? `<p class="project-objective"><strong>Objectif :</strong> ${escapeHtml(project.objective)}</p>` : ''}
    ${lifecycle}
    ${stopReasonNote}
    <div class="project-budget ${overshoot ? 'is-over' : (overBudget ? 'is-warn' : '')}">
      <div class="project-budget-track" role="progressbar" aria-label="Budget consommé" aria-valuemin="0" aria-valuemax="100" aria-valuenow="${Math.round(Math.min(100, spentPct))}"><i class="${spentClass}" style="width:${barWidth}%"></i><b class="project-budget-threshold" style="left:${markerPos}%" title="Budget prévu : ${money(budget)}"></b></div>
      <div class="project-budget-meta">
        <span><strong>${money(spent)}</strong> dépensé${spent === 1 ? '' : 's'} sur <strong>${money(budget)}</strong> (${numberFmt(spentPct, 1)} %)</span>
        <span>Seuil accepté : +${numberFmt(overshootPct, 0)} % → ${money(limitAmount)} · reste ${money(project.remaining || 0)}</span>
      </div>
      ${overshootNote}
    </div>
    <div class="project-adequacy level-${adequacyLevel}">
      <span class="project-adequacy-badge">${escapeHtml(adequacy.label || 'À compléter')}</span>
      <span class="project-adequacy-text">${escapeHtml(adequacy.advice || '')}</span>
    </div>
    ${projectSavingsFactsHtml(project.savings)}
    ${projectWarningsHtml(adequacy.warnings)}
    ${linksHtml}
    ${stepsHtml}
    ${project.notes ? `<p class="project-notes">${escapeHtml(project.notes)}</p>` : ''}
    ${actions}
  </article>`;
}

// Chronologie du suivi : dates clés et journal des actions (lancer, geler, reprendre, réaliser, arrêter, rouvrir).
function projectLifecycleHtml(project) {
  const facts = [
    ['Lancé le', project.started_at],
    ['Gelé le', project.paused_at],
    ['Clôturé le', project.ended_at],
  ].filter(([, value]) => Boolean(value));
  const events = Array.isArray(project.events) ? project.events : [];
  if (!facts.length && !events.length) return '';
  const factsHtml = facts.map(([label, value]) => (
    `<span class="project-lifecycle-fact"><span>${label}</span><strong>${fmtDate(value)}</strong></span>`
  )).join('');
  const eventsHtml = events.length
    ? `<ul class="project-timeline">${events.map(event => (
      `<li class="project-timeline-item">
        <span class="project-timeline-dot" aria-hidden="true"></span>
        <span class="project-timeline-body"><strong>${escapeHtml(PROJECT_LIFECYCLE_LABELS[event.action] || event.label || event.action)}</strong>${event.date ? `<small>${fmtDate(event.date)}</small>` : ''}${event.note ? `<em>${escapeHtml(event.note)}</em>` : ''}</span>
      </li>`
    )).join('')}</ul>`
    : '';
  return `<div class="project-lifecycle">
    ${factsHtml ? `<div class="project-lifecycle-facts">${factsHtml}</div>` : ''}
    ${eventsHtml}
  </div>`;
}

function renderProjects() {
  const projects = state.projects || [];
  const set = (id, value) => { const el = document.getElementById(id); if (el) el.textContent = value; };
  const totalBudget = projects.reduce((sum, project) => sum + Number(project.budget || 0), 0);
  const totalSpent = projects.reduce((sum, project) => sum + Number(project.spent || 0), 0);
  const totalRemaining = projects.reduce((sum, project) => sum + Number(project.remaining || 0), 0);
  const active = projects.filter(project => project.status === 'En cours');
  const over = projects.filter(project => project.overshoot);
  const done = projects.filter(project => project.status === 'Réalisé');
  const budgeted = projects.filter(project => Number(project.budget || 0) > 0);
  set('projectStatCount', String(projects.length));
  set('projectStatActive', `${active.length} en cours${done.length ? ` · ${done.length} réalisé${done.length === 1 ? '' : 's'}` : ''}`);
  set('projectStatBudget', money(totalBudget));
  set('projectStatBudgetSub', `${budgeted.length} projet${budgeted.length === 1 ? '' : 's'} chiffré${budgeted.length === 1 ? '' : 's'}`);
  set('projectStatSpent', money(totalSpent));
  set('projectStatSpentSub', totalBudget > 0 ? `${numberFmt(totalSpent / totalBudget * 100, 1)} % du budget total` : '0 % du budget');
  set('projectStatRemaining', money(totalRemaining));
  set('projectStatRemainingSub', over.length ? `${over.length} projet${over.length === 1 ? '' : 's'} en dépassement de seuil` : 'aucun dépassement de seuil');

  // Filtre par périmètre : tout le ménage, projets communs (foyer) ou un membre du ménage.
  const commonCount = projects.filter(project => project.member_id === null || project.member_id === undefined).length;
  const members = projectMembers();
  if (state.projectMember !== 'all' && state.projectMember !== 'common'
    && !members.some(member => String(member.id) === String(state.projectMember))) {
    state.projectMember = 'all';
  }
  const scopeSelect = $('#projectScopeFilter');
  if (scopeSelect) {
    const options = [
      `<option value="all">Ménage (tous les projets) · ${projects.length}</option>`,
      `<option value="common">Commun (foyer) · ${commonCount}</option>`,
      ...members.map(member => {
        const count = projects.filter(project => Number(project.member_id) === Number(member.id)).length;
        return `<option value="${member.id}">${escapeHtml(member.name)}${member.relationship ? ` · ${escapeHtml(member.relationship)}` : ''} · ${count}</option>`;
      }),
    ];
    scopeSelect.innerHTML = options.join('');
    scopeSelect.value = String(state.projectMember);
  }

  const search = (state.projectSearch || '').trim().toLocaleLowerCase('fr');
  const visible = projects.filter(project => {
    if (state.projectMember === 'common') {
      if (!(project.member_id === null || project.member_id === undefined)) return false;
    } else if (state.projectMember !== 'all' && Number(project.member_id) !== Number(state.projectMember)) {
      return false;
    }
    if (!search) return true;
    const haystack = [project.label, project.category, project.objective, project.notes, project.scope_label, project.status, project.priority]
      .filter(Boolean).join(' ').toLocaleLowerCase('fr');
    return haystack.includes(search);
  });
  const selectedMember = state.projectMember === 'all' || state.projectMember === 'common'
    ? null
    : projectMembers().find(member => String(member.id) === String(state.projectMember));
  const note = $('#projectToolbarNote');
  if (note) {
    const scopeText = selectedMember
      ? ` · projets individuels de ${selectedMember.name} · budget ${money(visible.reduce((sum, item) => sum + Number(item.budget || 0), 0))}`
      : (state.projectMember === 'common' ? ' · projets communs du foyer' : '');
    note.textContent = projects.length
      ? `${visible.length} projet${visible.length === 1 ? '' : 's'} affiché${visible.length === 1 ? '' : 's'} sur ${projects.length} · ${money(totalBudget)} de budget${scopeText}`
      : '';
  }
  const container = $('#projectCards');
  if (container) {
    container.innerHTML = visible.length
      ? visible.map(projectCardHtml).join('')
      : (projects.length ? `<p class="rental-no-result">Aucun projet ne correspond à « ${escapeHtml(state.projectSearch)} ».</p>` : '');
  }
  const empty = $('#projectsEmpty');
  if (empty) empty.hidden = projects.length > 0;
}

function updateProjectPreview() {
  const form = $('#projectForm');
  const preview = $('#projectCalcPreview');
  const status = $('#projectCalcStatus');
  if (!form || !preview) return;
  const label = form.elements.label.value.trim();
  const budget = Number(form.elements.budget.value || 0);
  const spent = Number(form.elements.spent.value || 0);
  if (!label && budget <= 0 && spent <= 0) {
    preview.hidden = true;
    preview.innerHTML = '';
    if (status) status.textContent = '';
    return;
  }
  const memberId = form.elements.member_id.value || null;
  const targetDate = frDateGet(form.elements.target_date);
  const overshootPct = form.elements.overshoot_pct.value === '' ? 10 : Math.max(0, Number(form.elements.overshoot_pct.value || 0));
  const limitAmount = budget * (1 + overshootPct / 100);
  const overshoot = budget > 0 && spent > limitAmount + 0.005;
  const result = projectAdequacy({ memberId, budget, spent, targetDate });
  preview.hidden = false;
  preview.className = `project-adequacy-preview level-${result.level}`;
  preview.innerHTML = `<div class="project-adequacy-head"><strong>Assistant d’adéquation · ${escapeHtml(result.label)}</strong><span>${result.income > 0 ? `Revenu net mensuel ${result.scope === 'member' ? 'du membre' : 'du foyer'} : ${money(result.income)}` : 'Revenu net non renseigné'}</span></div>
    <p>${escapeHtml(result.advice)}</p>
    <div class="project-adequacy-facts">
      <span>Reste à financer<strong>${money(result.remaining)}</strong></span>
      <span>Épargne mobilisable<strong>${money(result.savings.available)}</strong></span>
      <span>Reste après épargne<strong>${money(result.cash_needed)}</strong></span>
      <span>Effort mensuel<strong>${money(result.monthly_needed)}</strong></span>
      <span>Part du revenu net<strong>${result.income > 0 ? `${result.percent} %` : '—'}</strong></span>
      <span>Échéance<strong>${result.months_left === null ? '—' : (result.months_left === 0 ? 'dépassée' : `${result.months_left} mois`)}</strong></span>
      <span>Seuil accepté (+${numberFmt(overshootPct, 0)} %)<strong>${money(limitAmount)}</strong></span>
    </div>
    ${projectSavingsFactsHtml(result.savings)}
    ${projectWarningsHtml(result.warnings)}
    ${overshoot ? `<p class="project-overshoot-alert">⚠️ Dépassement du seuil accepté de ${money(spent - limitAmount)}.</p>` : ''}`;
  if (status) status.textContent = `${result.label}${result.income > 0 ? ` · ${result.percent} % du revenu net` : ''}`;
}

function openProject(project = null) {
  if (!project || typeof project !== 'object' || !project.id) project = null;
  state.editingProjectId = project?.id || null;
  const form = $('#projectForm');
  if (!form) return;
  form.reset();
  $('#projectError').textContent = '';
  $('#projectCalcStatus').textContent = '';
  populateProjectCategories();
  form.elements.category_other.value = '';
  applyProjectCategoryMode();
  const members = (state.members || []).filter(member => member.active || (project && Number(member.id) === Number(project.member_id)));
  form.elements.member_id.innerHTML = '<option value="">Commun (foyer)</option>'
    + members.map(member => `<option value="${member.id}">${escapeHtml(member.name)}${member.relationship ? ` · ${escapeHtml(member.relationship)}` : ''}</option>`).join('');
  form.elements.priority.value = 'Moyenne';
  form.elements.status.value = 'À l’étude';
  form.elements.overshoot_pct.value = '10';
  frDateSet(form.elements.start_date, '');
  frDateSet(form.elements.target_date, '');
  if (project) {
    form.elements.label.value = project.label || '';
    setProjectCategory(project.category || '');
    form.elements.member_id.value = project.member_id === null || project.member_id === undefined ? '' : String(project.member_id);
    form.elements.objective.value = project.objective || '';
    if (form.elements.address) form.elements.address.value = project.address || '';
    form.elements.budget.value = project.budget ?? '';
    form.elements.spent.value = project.spent ?? '';
    form.elements.priority.value = project.priority || 'Moyenne';
    form.elements.status.value = project.status || 'À l’étude';
    form.elements.overshoot_pct.value = project.overshoot_pct ?? 10;
    frDateSet(form.elements.start_date, project.start_date || '');
    frDateSet(form.elements.target_date, project.target_date || '');
    form.elements.notes.value = project.notes || '';
  }
  const title = $('#projectModalTitle');
  if (title) title.textContent = project ? 'Modifier le projet' : 'Nouveau projet';
  const submit = $('#projectSubmit');
  if (submit) submit.textContent = project ? 'Enregistrer les modifications' : 'Ajouter le projet';
  updateProjectPreview();
  $('#projectModal')?.showModal();
}

async function saveProject(event) {
  event.preventDefault();
  const form = $('#projectForm');
  const error = $('#projectError');
  if (error) error.textContent = '';
  const payload = {
    label: form.elements.label.value.trim(),
    category: projectCategoryValue(),
    member_id: form.elements.member_id.value || null,
    objective: form.elements.objective.value.trim(),
    address: form.elements.address ? form.elements.address.value.trim() : '',
    budget: Number(form.elements.budget.value || 0),
    spent: Number(form.elements.spent.value || 0),
    priority: form.elements.priority.value,
    status: form.elements.status.value,
    overshoot_pct: form.elements.overshoot_pct.value === '' ? 10 : Number(form.elements.overshoot_pct.value),
    start_date: frDateGet(form.elements.start_date),
    target_date: frDateGet(form.elements.target_date),
    notes: form.elements.notes.value.trim(),
  };
  if (!payload.label) {
    if (error) error.textContent = 'Indiquez le nom du projet.';
    form.elements.label.focus();
    return;
  }
  const editing = state.editingProjectId;
  const submit = $('#projectSubmit');
  if (submit) submit.disabled = true;
  try {
    const saved = await api(editing ? `/api/projects/${editing}` : '/api/projects', {
      method: editing ? 'PUT' : 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
    replaceProject(saved);
    $('#projectModal')?.close();
    showToast(editing ? 'Projet mis à jour.' : 'Projet ajouté.');
    renderProjects();
  } catch (err) {
    if (error) error.textContent = err.message;
  } finally {
    if (submit) submit.disabled = false;
  }
}

async function deleteProject(projectId) {
  const project = findProject(projectId);
  if (!project) return;
  const count = Number(project.steps_total || 0);
  if (!confirm(`Supprimer le projet « ${project.label} »${count ? ` et ses ${count} étape${count === 1 ? '' : 's'}` : ''} ? Cette action est définitive.`)) return;
  try {
    await api(`/api/projects/${projectId}`, { method: 'DELETE' });
    state.projects = (state.projects || []).filter(item => Number(item.id) !== Number(projectId));
    renderProjects();
    showToast('Projet supprimé.');
  } catch (error) {
    showToast(error.message, true);
  }
}

function openProjectStep(projectId, stepId = null) {
  const project = findProject(projectId);
  if (!project) return;
  const step = stepId ? (project.steps || []).find(item => Number(item.id) === Number(stepId)) : null;
  state.projectStep = { projectId: Number(projectId), stepId: step ? step.id : null };
  const form = $('#projectStepForm');
  if (!form) return;
  form.reset();
  $('#projectStepError').textContent = '';
  const title = $('#projectStepTitle');
  if (title) title.textContent = step ? 'Modifier l’étape' : 'Ajouter une étape';
  const subtitle = $('#projectStepSubtitle');
  if (subtitle) subtitle.textContent = `${project.label} · ${project.member_id === null || project.member_id === undefined ? 'Commun (foyer)' : (project.member_name || 'Membre')}`;
  const submit = $('#projectStepSubmit');
  if (submit) submit.textContent = step ? 'Enregistrer l’étape' : 'Ajouter l’étape';
  frDateSet(form.elements.due_date, '');
  if (step) {
    form.elements.label.value = step.label || '';
    frDateSet(form.elements.due_date, step.due_date || '');
    form.elements.amount.value = step.amount ?? '';
    form.elements.done.checked = Boolean(step.done);
    form.elements.note.value = step.note || '';
  }
  $('#projectStepModal')?.showModal();
}

async function saveProjectStep(event) {
  event.preventDefault();
  const context = state.projectStep;
  const form = $('#projectStepForm');
  const error = $('#projectStepError');
  if (!context || !form) return;
  if (error) error.textContent = '';
  const payload = {
    label: form.elements.label.value.trim(),
    due_date: frDateGet(form.elements.due_date),
    amount: Number(form.elements.amount.value || 0),
    done: form.elements.done.checked,
    note: form.elements.note.value.trim(),
  };
  if (!payload.label) {
    if (error) error.textContent = 'Indiquez le libellé de l’étape.';
    form.elements.label.focus();
    return;
  }
  const submit = $('#projectStepSubmit');
  if (submit) submit.disabled = true;
  try {
    const saved = await api(
      context.stepId ? `/api/project-steps/${context.stepId}` : `/api/projects/${context.projectId}/steps`,
      { method: context.stepId ? 'PUT' : 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload) },
    );
    replaceProject(saved);
    $('#projectStepModal')?.close();
    showToast(context.stepId ? 'Étape mise à jour.' : 'Étape ajoutée.');
    renderProjects();
  } catch (err) {
    if (error) error.textContent = err.message;
  } finally {
    if (submit) submit.disabled = false;
  }
}

async function toggleProjectStep(projectId, stepId) {
  const project = findProject(projectId);
  const step = project && (project.steps || []).find(item => Number(item.id) === Number(stepId));
  if (!project || !step) return;
  try {
    const saved = await api(`/api/project-steps/${stepId}`, {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        label: step.label,
        due_date: step.due_date || '',
        amount: Number(step.amount || 0),
        done: !step.done,
        note: step.note || '',
        position: step.position || 0,
      }),
    });
    replaceProject(saved);
    renderProjects();
  } catch (error) {
    showToast(error.message, true);
  }
}

async function deleteProjectStep(projectId, stepId) {
  const project = findProject(projectId);
  const step = project && (project.steps || []).find(item => Number(item.id) === Number(stepId));
  if (!project || !step) return;
  if (!confirm(`Supprimer l’étape « ${step.label} » ?`)) return;
  try {
    const saved = await api(`/api/project-steps/${stepId}`, { method: 'DELETE' });
    replaceProject(saved);
    renderProjects();
    showToast('Étape supprimée.');
  } catch (error) {
    showToast(error.message, true);
  }
}

function handleProjectActions(event) {
  const statusButton = event.target.closest('[data-project-status]');
  if (statusButton) {
    changeProjectStatus(Number(statusButton.dataset.projectId), statusButton.dataset.projectStatus);
    return;
  }
  const automateButton = event.target.closest('[data-project-automate]');
  if (automateButton) { openProjectAutomate(Number(automateButton.dataset.projectAutomate)); return; }
  const goto = event.target.closest('[data-project-goto]');
  if (goto) { setView(goto.dataset.projectGoto || 'overview'); return; }
  const addStep = event.target.closest('[data-project-step-add]');
  if (addStep) { openProjectStep(Number(addStep.dataset.projectStepAdd)); return; }
  const toggle = event.target.closest('[data-project-step-toggle]');
  if (toggle) { toggleProjectStep(Number(toggle.dataset.projectId), Number(toggle.dataset.projectStepToggle)); return; }
  const editStep = event.target.closest('[data-project-step-edit]');
  if (editStep) { openProjectStep(Number(editStep.dataset.projectId), Number(editStep.dataset.projectStepEdit)); return; }
  const removeStep = event.target.closest('[data-project-step-delete]');
  if (removeStep) { deleteProjectStep(Number(removeStep.dataset.projectId), Number(removeStep.dataset.projectStepDelete)); return; }
  const edit = event.target.closest('[data-project-edit]');
  if (edit) { const project = findProject(edit.dataset.projectEdit); if (project) openProject(project); return; }
  const remove = event.target.closest('[data-project-delete]');
  if (remove) { deleteProject(Number(remove.dataset.projectDelete)); return; }
}

// ---- Suivi d’un projet : lancer, geler, reprendre, réaliser, arrêter (motif facultatif), rouvrir ----

const PROJECT_STATUS_MESSAGES = {
  start: 'Projet lancé.', pause: 'Projet gelé : il pourra être repris plus tard.',
  resume: 'Projet repris.', finish: 'Projet marqué comme réalisé.',
  stop: 'Projet arrêté.', reopen: 'Projet rouvert.',
};

async function changeProjectStatus(projectId, action) {
  const project = findProject(projectId);
  if (!project) return;
  if (action === 'stop') { openProjectStop(project); return; }
  try {
    const saved = await api(`/api/projects/${projectId}/status`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ action }),
    });
    replaceProject(saved);
    renderProjects();
    showToast(PROJECT_STATUS_MESSAGES[action] || 'Statut mis à jour.');
  } catch (error) {
    showToast(error.message, true);
  }
}

function openProjectStop(project) {
  state.projectStopId = project.id;
  const form = $('#projectStopForm');
  if (!form) return;
  form.reset();
  $('#projectStopError').textContent = '';
  const subtitle = $('#projectStopSubtitle');
  if (subtitle) {
    subtitle.textContent = `${project.label} · ${project.member_id === null || project.member_id === undefined ? 'Commun (foyer)' : (project.member_name || 'Membre')}`;
  }
  $('#projectStopModal')?.showModal();
}

async function saveProjectStop(event) {
  event.preventDefault();
  const projectId = state.projectStopId;
  const form = $('#projectStopForm');
  const error = $('#projectStopError');
  if (!projectId || !form) return;
  if (error) error.textContent = '';
  const submit = $('#projectStopSubmit');
  if (submit) submit.disabled = true;
  try {
    const saved = await api(`/api/projects/${projectId}/status`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ action: 'stop', reason: form.elements.reason.value.trim() }),
    });
    replaceProject(saved);
    $('#projectStopModal')?.close();
    renderProjects();
    showToast('Projet arrêté.');
  } catch (err) {
    if (error) error.textContent = err.message;
  } finally {
    if (submit) submit.disabled = false;
  }
}

// ---- Automatisation : créer préremplis le bien, l’emprunt, le voyage ou le compte d’épargne liés au projet ----

function openProjectAutomate(projectId) {
  const project = findProject(projectId);
  if (!project) return;
  const proposals = (project.automations || []).filter(item => !item.done);
  if (!proposals.length) { showToast('Tous les éléments de ce projet ont déjà été créés.'); return; }
  state.projectAutomateId = project.id;
  const form = $('#projectAutomateForm');
  if (form) { form.reset(); $('#projectAutomateError').textContent = ''; }
  const subtitle = $('#projectAutomateSubtitle');
  if (subtitle) subtitle.textContent = `${project.label} · ${project.member_id === null || project.member_id === undefined ? 'Commun (foyer)' : (project.member_name || 'Membre')} · budget ${money(project.budget || 0)}${Number(project.spent || 0) > 0 ? ` · dépensé ${money(project.spent)}` : ''}`;
  const list = $('#projectAutomateList');
  if (list) {
    list.innerHTML = proposals.map(item => `<label class="automate-option">
      <input type="checkbox" data-automate-key="${escapeHtml(item.key)}" checked>
      <span><strong>${escapeHtml(item.label)}</strong><small>${escapeHtml(item.hint || '')}</small></span>
    </label>`).join('');
  }
  const ownerField = $('#projectAutomateOwnerField');
  const ownerSelect = $('#projectAutomateOwner');
  const propertyProposal = proposals.some(item => item.key === 'property');
  if (ownerField) ownerField.hidden = !propertyProposal;
  if (ownerSelect) {
    const members = projectMembers();
    ownerSelect.innerHTML = members.map(member => `<option value="${member.id}">${escapeHtml(member.name)}${member.relationship ? ` · ${escapeHtml(member.relationship)}` : ''}</option>`).join('');
    if (project.member_id) ownerSelect.value = String(project.member_id);
  }
  $('#projectAutomateModal')?.showModal();
}

async function runProjectAutomate(event) {
  event.preventDefault();
  const projectId = state.projectAutomateId;
  const form = $('#projectAutomateForm');
  const error = $('#projectAutomateError');
  if (!projectId || !form) return;
  if (error) error.textContent = '';
  const keys = $$('#projectAutomateList [data-automate-key]').filter(box => box.checked).map(box => box.dataset.automateKey);
  if (!keys.length) { if (error) error.textContent = 'Choisissez au moins un élément à créer.'; return; }
  const submit = $('#projectAutomateSubmit');
  if (submit) submit.disabled = true;
  const createdMessages = [];
  let lastProject = null;
  try {
    for (const key of keys) {
      const payload = key === 'property' ? { action: key, owner_id: form.elements.owner_id.value || null } : { action: key };
      const result = await api(`/api/projects/${projectId}/automate`, {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      });
      if (result.project) lastProject = result.project;
      if (result.created?.message) createdMessages.push(result.created.message);
    }
    if (lastProject) replaceProject(lastProject);
    $('#projectAutomateModal')?.close();
    renderProjects();
    showToast(createdMessages.join(' ') || 'Éléments créés depuis le projet.');
  } catch (err) {
    if (error) error.textContent = err.message;
    if (lastProject) { replaceProject(lastProject); renderProjects(); }
  } finally {
    if (submit) submit.disabled = false;
  }
}

// ---- Voyages du ménage et des membres (option latérale) ----

const TRIP_TYPE_OPTIONS = ['Vacances', 'Week-end', 'City trip', 'Voyage familial', 'Voyage d’affaires', 'Aventure', 'Pèlerinage', 'Autre'];
const TRIP_STATUS_OPTIONS = ['Projet', 'En cours', 'Terminé', 'Annulé'];
const TRIP_TRANSPORT_OPTIONS = ['Voiture', 'Avion', 'Train', 'Bateau', 'Bus', 'Vélo', 'Autre'];
const TRIP_STATUS_CLASS = { 'Projet': 'pending', 'En cours': 'active', 'Terminé': 'settled', 'Annulé': 'abandoned' };

function tripIcon(status) {
  if (status === 'Projet') return '🗺️';
  if (status === 'En cours') return '🧳';
  if (status === 'Annulé') return '🚫';
  return '✈️';
}

function tripStars(rating) {
  const value = Math.max(0, Math.min(5, Number(rating || 0)));
  return value > 0 ? '★'.repeat(value) + '☆'.repeat(5 - value) : '';
}

function findTrip(id) {
  return (state.trips || []).find(item => item.id === Number(id));
}

function bindTripEvents() {
  $('#openTrip')?.addEventListener('click', () => openTrip());
  $$('[data-new-trip]').forEach(button => button.addEventListener('click', () => openTrip()));
  $('#tripForm')?.addEventListener('submit', saveTrip);
  ['label', 'budget', 'spent', 'member_id', 'start_date', 'end_date', 'status'].forEach(name => {
    $('#tripForm')?.elements[name]?.addEventListener('input', updateTripPreview);
    $('#tripForm')?.elements[name]?.addEventListener('change', updateTripPreview);
  });
  $('#computeTripFinance')?.addEventListener('click', event => {
    event.preventDefault();
    updateTripPreview();
    const status = $('#tripCalcStatus');
    if (status) status.textContent = `${status.textContent || 'Financement évalué'} · évalué`;
  });
  $('#tripSearch')?.addEventListener('input', event => { state.tripSearch = event.target.value; renderTrips(); });
  $('#tripScopeFilter')?.addEventListener('change', event => { state.tripScope = event.target.value; renderTrips(); });
  $('#view-voyages')?.addEventListener('click', handleTripActions);
}

async function loadTrips() {
  try {
    const [trips, accounts] = await Promise.all([
      api('/api/trips'),
      api('/api/savings').catch(() => state.savingsAccounts || []),
    ]);
    state.trips = Array.isArray(trips) ? trips : [];
    if (Array.isArray(accounts)) state.savingsAccounts = accounts;
    renderTrips();
  } catch (error) {
    showToast(error.message, true);
  }
}

// Analyse de financement du voyage : l’épargne mobilisable des comptes du périmètre permet-elle le voyage ?
function updateTripPreview() {
  const form = $('#tripForm');
  const preview = $('#tripCalcPreview');
  const status = $('#tripCalcStatus');
  if (!form || !preview) return;
  const label = form.elements.label.value.trim();
  const budget = Number(form.elements.budget.value || 0);
  const spent = Number(form.elements.spent.value || 0);
  if (!label && budget <= 0 && spent <= 0) {
    preview.hidden = true;
    preview.innerHTML = '';
    if (status) status.textContent = '';
    return;
  }
  const tripStatus = form.elements.status.value;
  preview.hidden = false;
  if (tripStatus === 'Terminé' || tripStatus === 'Annulé') {
    preview.className = 'project-adequacy-preview level-unknown';
    preview.innerHTML = `<div class="project-adequacy-head"><strong>${tripStatus === 'Terminé' ? 'Voyage terminé · souvenir' : 'Voyage annulé'}</strong><span>${tripStatus === 'Terminé'
      ? 'Plus d’analyse de financement : le voyage est conservé à titre informatif (souvenirs).'
      : 'Plus d’analyse de financement : le voyage annulé est conservé pour mémoire.'}</span></div>`;
    if (status) status.textContent = tripStatus;
    return;
  }
  const memberId = form.elements.member_id.value || null;
  const targetDate = frDateGet(form.elements.end_date) || frDateGet(form.elements.start_date);
  const result = projectAdequacy({ memberId, budget, spent, targetDate });
  preview.className = `project-adequacy-preview level-${result.level}`;
  preview.innerHTML = `<div class="project-adequacy-head"><strong>Financement du voyage · ${escapeHtml(result.label)}</strong><span>${result.income > 0 ? `Revenu net mensuel ${result.scope === 'member' ? 'du membre' : 'du foyer'} : ${money(result.income)}` : 'Revenu net non renseigné'}</span></div>
    <p>${escapeHtml(result.advice)}</p>
    <div class="project-adequacy-facts">
      <span>Reste à financer<strong>${money(result.remaining)}</strong></span>
      <span>Épargne mobilisable<strong>${money(result.savings.available)}</strong></span>
      <span>Reste après épargne<strong>${money(result.cash_needed)}</strong></span>
      <span>Effort mensuel<strong>${money(result.monthly_needed)}</strong></span>
      <span>Part du revenu net<strong>${result.income > 0 ? `${result.percent} %` : '—'}</strong></span>
      <span>Échéance<strong>${result.months_left === null ? '—' : (result.months_left === 0 ? 'dépassée' : `${result.months_left} mois`)}</strong></span>
    </div>
    ${projectSavingsFactsHtml(result.savings)}
    ${projectWarningsHtml(result.warnings)}`;
  if (status) status.textContent = `${result.label}${result.income > 0 ? ` · ${result.percent} % du revenu net` : ''}`;
}

function tripCardHtml(trip) {
  const budget = Number(trip.budget || 0);
  const spent = Number(trip.spent || 0);
  const spentPct = budget > 0 ? Math.round(spent / budget * 1000) / 10 : 0;
  const barWidth = budget > 0 ? Math.max(0, Math.min(100, spent / budget * 100)) : 0;
  const overshoot = Boolean(trip.overshoot);
  const statusClass = TRIP_STATUS_CLASS[trip.status] || 'pending';
  const memory = Boolean(trip.is_memory);
  const adequacy = trip.adequacy || {};
  const adequacyLevel = adequacy.level || 'unknown';
  const scopeLabel = trip.member_id === null || trip.member_id === undefined
    ? 'Commun (foyer)'
    : (trip.member_name || 'Membre');
  const dates = trip.start_date
    ? `${fmtDate(trip.start_date)}${trip.end_date && trip.end_date !== trip.start_date ? ` → ${fmtDate(trip.end_date)}` : ''}`
    : '';
  const metaBits = [
    trip.destination || '',
    trip.country || '',
    dates,
    trip.days ? `${trip.days} jour${trip.days === 1 ? '' : 's'}` : '',
    `Périmètre : ${scopeLabel}`,
  ].filter(Boolean);
  const tags = [
    trip.trip_type ? `<span class="rental-tag">${escapeHtml(trip.trip_type)}</span>` : '',
    trip.transport ? `<span class="rental-tag">${escapeHtml(trip.transport)}</span>` : '',
    `<span class="rental-tag">${trip.travelers} voyageur${Number(trip.travelers) === 1 ? '' : 's'}</span>`,
    trip.project_label ? `<span class="rental-tag">🎯 ${escapeHtml(trip.project_label)}</span>` : '',
    trip.rating ? `<span class="rental-tag trip-rating" title="Note du voyage">${tripStars(trip.rating)}</span>` : '',
  ].filter(Boolean).join('');
  const budgetHtml = budget > 0
    ? `<div class="project-budget trip-budget ${overshoot ? 'is-over' : ''}">
        <div class="project-budget-track" role="progressbar" aria-label="Budget du voyage consommé" aria-valuemin="0" aria-valuemax="100" aria-valuenow="${Math.round(Math.min(100, spentPct))}"><i class="${overshoot ? 'over' : ''}" style="width:${barWidth}%"></i></div>
        <div class="project-budget-meta"><span><strong>${money(spent)}</strong> dépensé${spent === 1 ? '' : 's'} sur <strong>${money(budget)}</strong> (${numberFmt(spentPct, 1)} %)</span><span>Reste ${money(trip.remaining || 0)}${overshoot ? ' · budget dépassé' : ''}</span></div>
      </div>`
    : `<p class="trip-spent-only">Dépensé : <strong>${money(spent)}</strong></p>`;
  // Analyse de financement : masquée pour un voyage terminé ou annulé (souvenir, information).
  const financeHtml = memory ? '' : `<div class="project-adequacy level-${adequacyLevel}">
      <span class="project-adequacy-badge">${escapeHtml(adequacy.label || 'À compléter')}</span>
      <span class="project-adequacy-text">${escapeHtml(adequacy.advice || '')}</span>
    </div>
    ${projectSavingsFactsHtml(trip.savings)}
    ${projectWarningsHtml(adequacy.warnings)}`;
  const projectLink = trip.project_label
    ? `<div class="project-links"><strong>Projet du voyage</strong><button type="button" class="project-link" data-trip-open-project="${escapeHtml(trip.project_label)}"><span>Budget &amp; couverture dans</span><b>Projets</b> →</button></div>`
    : '';
  const memoryNote = memory && trip.status === 'Terminé'
    ? `<p class="trip-memory-note">Souvenir : voyage terminé, conservé à titre informatif.</p>`
    : '';
  return `<article class="rental-card trip-card ${memory ? 'is-memory' : ''}" data-trip-card="${trip.id}">
    <div class="rental-card-head">
      <div class="rental-card-title"><span class="rental-card-icon">${tripIcon(trip.status)}</span><div><strong>${escapeHtml(trip.label)}</strong><small>${metaBits.map(escapeHtml).join(' · ')}</small><div class="rental-card-tags">${tags}</div></div></div>
      <div class="project-card-badges">
        <span class="project-badge status-${statusClass}">${escapeHtml(trip.status)}</span>
        ${memory && trip.status === 'Terminé' ? '<span class="project-badge souvenir">Souvenir</span>' : ''}
      </div>
    </div>
    ${memoryNote}
    ${budgetHtml}
    ${financeHtml}
    ${projectLink}
    ${trip.notes ? `<p class="project-notes">${escapeHtml(trip.notes)}</p>` : ''}
    <div class="rental-card-actions">
      <button type="button" class="button button-quiet" data-trip-edit="${trip.id}">✎ Modifier</button>
      <button type="button" class="button button-quiet" data-trip-delete="${trip.id}">🗑 Supprimer</button>
    </div>
  </article>`;
}

function renderTrips() {
  const trips = state.trips || [];
  const set = (id, value) => { const el = document.getElementById(id); if (el) el.textContent = value; };
  const totalBudget = trips.reduce((sum, trip) => sum + Number(trip.budget || 0), 0);
  const totalSpent = trips.reduce((sum, trip) => sum + Number(trip.spent || 0), 0);
  const totalDays = trips.reduce((sum, trip) => sum + Number(trip.days || 0), 0);
  const done = trips.filter(trip => trip.status === 'Terminé');
  const budgeted = trips.filter(trip => Number(trip.budget || 0) > 0);
  const destinations = new Set(trips.map(trip => `${trip.destination || ''}|${trip.country || ''}`.trim()).filter(item => item !== '|'));
  const countries = new Set(trips.map(trip => String(trip.country || '').trim().toLocaleLowerCase('fr')).filter(Boolean));
  set('tripStatCount', String(trips.length));
  set('tripStatDone', `${done.length} terminé${done.length === 1 ? '' : 's'}`);
  set('tripStatDays', String(totalDays));
  set('tripStatCountries', `${countries.size || destinations.size} destination${(countries.size || destinations.size) === 1 ? '' : 's'}`);
  set('tripStatBudget', money(totalBudget));
  set('tripStatBudgetSub', `${budgeted.length} voyage${budgeted.length === 1 ? '' : 's'} chiffré${budgeted.length === 1 ? '' : 's'}`);
  set('tripStatSpent', money(totalSpent));
  set('tripStatSpentSub', totalBudget > 0 ? `${numberFmt(totalSpent / totalBudget * 100, 1)} % du budget total` : '0 % du budget');

  // Filtre par périmètre : tout le ménage, voyages communs ou voyages d’un membre.
  const commonCount = trips.filter(trip => trip.member_id === null || trip.member_id === undefined).length;
  const members = projectMembers();
  if (state.tripScope !== 'all' && state.tripScope !== 'common'
    && !members.some(member => String(member.id) === String(state.tripScope))) {
    state.tripScope = 'all';
  }
  const scopeSelect = $('#tripScopeFilter');
  if (scopeSelect) {
    const options = [
      `<option value="all">Ménage (tous les voyages) · ${trips.length}</option>`,
      `<option value="common">Commun (foyer) · ${commonCount}</option>`,
      ...members.map(member => {
        const count = trips.filter(trip => Number(trip.member_id) === Number(member.id)).length;
        return `<option value="${member.id}">${escapeHtml(member.name)}${member.relationship ? ` · ${escapeHtml(member.relationship)}` : ''} · ${count}</option>`;
      }),
    ];
    scopeSelect.innerHTML = options.join('');
    scopeSelect.value = String(state.tripScope);
  }

  const search = (state.tripSearch || '').trim().toLocaleLowerCase('fr');
  const visible = trips.filter(trip => {
    if (state.tripScope === 'common') {
      if (!(trip.member_id === null || trip.member_id === undefined)) return false;
    } else if (state.tripScope !== 'all' && Number(trip.member_id) !== Number(state.tripScope)) {
      return false;
    }
    if (!search) return true;
    const haystack = [trip.label, trip.destination, trip.country, trip.trip_type, trip.transport,
      trip.notes, trip.scope_label, trip.status, trip.project_label].filter(Boolean).join(' ').toLocaleLowerCase('fr');
    return haystack.includes(search);
  });
  const note = $('#tripToolbarNote');
  if (note) {
    note.textContent = trips.length
      ? `${visible.length} voyage${visible.length === 1 ? '' : 's'} affiché${visible.length === 1 ? '' : 's'} sur ${trips.length} · ${money(visible.reduce((sum, trip) => sum + Number(trip.spent || 0), 0))} dépensés`
      : '';
  }
  const container = $('#tripCards');
  if (container) {
    container.innerHTML = visible.length
      ? visible.map(tripCardHtml).join('')
      : (trips.length ? `<p class="rental-no-result">Aucun voyage ne correspond à « ${escapeHtml(state.tripSearch)} ».</p>` : '');
  }
  const empty = $('#tripsEmpty');
  if (empty) empty.hidden = trips.length > 0;
}

function openTrip(trip = null) {
  if (!trip || typeof trip !== 'object' || !trip.id) trip = null;
  state.editingTripId = trip?.id || null;
  const form = $('#tripForm');
  if (!form) return;
  form.reset();
  $('#tripError').textContent = '';
  form.elements.trip_type.innerHTML = TRIP_TYPE_OPTIONS.map(value => `<option value="${escapeHtml(value)}">${escapeHtml(value)}</option>`).join('');
  form.elements.status.innerHTML = TRIP_STATUS_OPTIONS.map(value => `<option value="${escapeHtml(value)}">${escapeHtml(value)}</option>`).join('');
  form.elements.transport.innerHTML = '<option value="">Non précisé</option>'
    + TRIP_TRANSPORT_OPTIONS.map(value => `<option value="${escapeHtml(value)}">${escapeHtml(value)}</option>`).join('');
  const members = (state.members || []).filter(member => member.active || (trip && Number(member.id) === Number(trip.member_id)));
  form.elements.member_id.innerHTML = '<option value="">Commun (foyer)</option>'
    + members.map(member => `<option value="${member.id}">${escapeHtml(member.name)}${member.relationship ? ` · ${escapeHtml(member.relationship)}` : ''}</option>`).join('');
  form.elements.trip_type.value = 'Vacances';
  form.elements.status.value = 'Projet';
  form.elements.travelers.value = '1';
  form.elements.rating.value = '0';
  frDateSet(form.elements.start_date, '');
  frDateSet(form.elements.end_date, '');
  if (trip) {
    form.elements.label.value = trip.label || '';
    form.elements.destination.value = trip.destination || '';
    form.elements.country.value = trip.country || '';
    form.elements.trip_type.value = trip.trip_type || 'Vacances';
    form.elements.member_id.value = trip.member_id === null || trip.member_id === undefined ? '' : String(trip.member_id);
    form.elements.status.value = trip.status || 'Projet';
    form.elements.transport.value = trip.transport || '';
    form.elements.travelers.value = String(trip.travelers || 1);
    form.elements.budget.value = trip.budget ?? '';
    form.elements.spent.value = trip.spent ?? '';
    form.elements.rating.value = String(trip.rating || 0);
    frDateSet(form.elements.start_date, trip.start_date || '');
    frDateSet(form.elements.end_date, trip.end_date || '');
    form.elements.notes.value = trip.notes || '';
  }
  const title = $('#tripModalTitle');
  if (title) title.textContent = trip ? 'Modifier le voyage' : 'Nouveau voyage';
  const submit = $('#tripSubmit');
  if (submit) submit.textContent = trip ? 'Enregistrer les modifications' : 'Ajouter le voyage';
  updateTripPreview();
  $('#tripModal')?.showModal();
}

async function saveTrip(event) {
  event.preventDefault();
  const form = $('#tripForm');
  const error = $('#tripError');
  if (error) error.textContent = '';
  const payload = {
    label: form.elements.label.value.trim(),
    destination: form.elements.destination.value.trim(),
    country: form.elements.country.value.trim(),
    trip_type: form.elements.trip_type.value,
    member_id: form.elements.member_id.value || null,
    status: form.elements.status.value,
    transport: form.elements.transport.value,
    travelers: Number(form.elements.travelers.value || 1),
    budget: Number(form.elements.budget.value || 0),
    spent: Number(form.elements.spent.value || 0),
    rating: Number(form.elements.rating.value || 0),
    start_date: frDateGet(form.elements.start_date),
    end_date: frDateGet(form.elements.end_date),
    notes: form.elements.notes.value.trim(),
  };
  if (!payload.label) {
    if (error) error.textContent = 'Indiquez le nom du voyage.';
    form.elements.label.focus();
    return;
  }
  const editing = state.editingTripId;
  const submit = $('#tripSubmit');
  if (submit) submit.disabled = true;
  try {
    const saved = await api(editing ? `/api/trips/${editing}` : '/api/trips', {
      method: editing ? 'PUT' : 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
    const list = [...(state.trips || [])];
    const index = list.findIndex(item => Number(item.id) === Number(saved.id));
    if (index >= 0) list[index] = saved; else list.unshift(saved);
    state.trips = list;
    $('#tripModal')?.close();
    renderTrips();
    showToast(editing ? 'Voyage mis à jour.' : 'Voyage ajouté.');
  } catch (err) {
    if (error) error.textContent = err.message;
  } finally {
    if (submit) submit.disabled = false;
  }
}

async function deleteTrip(tripId) {
  const trip = findTrip(tripId);
  if (!trip) return;
  const linkedNote = trip.project_id ? ' et le projet lié (créé par ce voyage)' : '';
  if (!confirm(`Supprimer le voyage « ${trip.label} »${linkedNote} ? Cette action est définitive.`)) return;
  try {
    await api(`/api/trips/${tripId}`, { method: 'DELETE' });
    state.trips = (state.trips || []).filter(item => Number(item.id) !== Number(tripId));
    renderTrips();
    showToast('Voyage supprimé.');
  } catch (error) {
    showToast(error.message, true);
  }
}

function handleTripActions(event) {
  const openProject = event.target.closest('[data-trip-open-project]');
  if (openProject) {
    state.projectMember = 'all';
    state.projectSearch = openProject.dataset.tripOpenProject || '';
    const search = $('#projectSearch');
    if (search) search.value = state.projectSearch;
    setView('projets');
    return;
  }
  const edit = event.target.closest('[data-trip-edit]');
  if (edit) { const trip = findTrip(edit.dataset.tripEdit); if (trip) openTrip(trip); return; }
  const remove = event.target.closest('[data-trip-delete]');
  if (remove) { deleteTrip(Number(remove.dataset.tripDelete)); return; }
}

/* =====================================================================
   Portraits (membres et animaux), arbre de la famille, animaux, santé
   ===================================================================== */

const PET_SPECIES_OPTIONS = ['Chien', 'Chat', 'Lapin', 'Hamster', 'Cochon d’Inde', 'Perroquet', 'Perruche', 'Tortue terrestre'];
const PET_SPECIES_EMOJI = {
  'Chien': '🐕', 'Chat': '🐈', 'Lapin': '🐇', 'Hamster': '🐹', 'Cochon d’Inde': '🐹',
  'Perroquet': '🦜', 'Perruche': '🦜', 'Tortue terrestre': '🐢',
};
const HEALTH_PRACTITIONER_OPTIONS = [
  'Médecin traitant', 'Médecin généraliste', 'Spécialiste', 'Pédiatre', 'Gynécologue',
  'Kinésithérapeute', 'Dentiste', 'Ophtalmologue', 'Dermatologue', 'ORL', 'Psychologue',
  'Diététicien', 'Infirmier', 'Ostéopathe', 'Autre',
];
const HEALTH_KIND_META = {
  'Pathologie': { icon: '🩺', className: 'pathology' },
  'Maladie': { icon: '🤒', className: 'illness' },
  'Traitement': { icon: '💊', className: 'treatment' },
  'Hospitalisation': { icon: '🏥', className: 'hospital' },
  'Chirurgie': { icon: '🔬', className: 'surgery' },
  'Vaccination': { icon: '💉', className: 'vaccine' },
  'Allergie': { icon: '⚠', className: 'allergy' },
  'Suivi': { icon: '📋', className: 'followup' },
  'Autre': { icon: '•', className: 'other' },
};
const HEALTH_KIND_OPTIONS = Object.keys(HEALTH_KIND_META);
const HEALTH_STATUS_OPTIONS = ['En cours', 'Terminé'];

function memberInitials(name) {
  const parts = String(name || '').trim().split(/\s+/).filter(Boolean);
  if (!parts.length) return '?';
  if (parts.length === 1) return parts[0].slice(0, 2).toLocaleUpperCase('fr');
  return (parts[0][0] + parts[parts.length - 1][0]).toLocaleUpperCase('fr');
}

function petEmoji(species) {
  return PET_SPECIES_EMOJI[species] || '🐾';
}

// Portrait : photo réelle ou rendu « façon dessin animé » (filtre SVG #toonFilter).
function portraitHtml(photo, style, fallback, extraClass = 'member-avatar') {
  const cartoon = style === 'cartoon' ? ' cartoon' : '';
  if (photo) return `<span class="${extraClass} has-photo${cartoon}"><img src="${escapeHtml(photo)}" alt=""></span>`;
  return `<span class="${extraClass}${cartoon}">${escapeHtml(fallback || '?')}</span>`;
}

function memberAvatarHtml(member, extraClass = 'member-avatar') {
  return portraitHtml(member?.photo, member?.photo_style, memberInitials(member?.name), extraClass);
}

function memberAgeLabel(birthDate) {
  if (!birthDate) return '';
  const born = new Date(`${birthDate}T12:00:00`);
  if (Number.isNaN(born.getTime())) return '';
  const now = new Date();
  let years = now.getFullYear() - born.getFullYear();
  const beforeBirthday = now.getMonth() < born.getMonth()
    || (now.getMonth() === born.getMonth() && now.getDate() < born.getDate());
  if (beforeBirthday) years -= 1;
  if (years < 0) return '';
  if (years === 0) {
    const months = Math.max(0, (now.getFullYear() - born.getFullYear()) * 12 + (now.getMonth() - born.getMonth()) - (beforeBirthday ? 1 : 0));
    return months <= 1 ? 'moins d’un mois' : `${months} mois`;
  }
  return `${years} an${years > 1 ? 's' : ''}`;
}

// L’image choisie (PC, tablette ou GSM) est recadrée à 480 px et allégée avant l’envoi :
// la base reste petite et l’affichage rapide, même sur un téléphone.
function readPortraitFile(file) {
  return new Promise((resolve, reject) => {
    if (!file || !String(file.type || '').startsWith('image/')) {
      reject(new Error('Choisissez une image (photo).'));
      return;
    }
    const reader = new FileReader();
    reader.onerror = () => reject(new Error('Impossible de lire cette image.'));
    reader.onload = () => {
      const image = new Image();
      image.onerror = () => reject(new Error('Le fichier choisi n’est pas une image lisible.'));
      image.onload = () => {
        const max = 480;
        const scale = Math.min(1, max / Math.max(image.width, image.height));
        const width = Math.max(1, Math.round(image.width * scale));
        const height = Math.max(1, Math.round(image.height * scale));
        const canvas = document.createElement('canvas');
        canvas.width = width;
        canvas.height = height;
        canvas.getContext('2d').drawImage(image, 0, 0, width, height);
        try {
          resolve(canvas.toDataURL('image/jpeg', 0.82));
        } catch (error) {
          reject(new Error('Cette image ne peut pas être convertie.'));
        }
      };
      image.src = reader.result;
    };
    reader.readAsDataURL(file);
  });
}

function portraitPrefix(kind) {
  return kind === 'pet' ? 'petPhoto' : 'memberPhoto';
}

function refreshPortraitPreview(kind, photo, style, fallback) {
  const prefix = portraitPrefix(kind);
  const preview = document.getElementById(`${prefix}Preview`);
  if (!preview) return;
  preview.className = `portrait-preview${photo ? ' has-photo' : ''}${style === 'cartoon' ? ' cartoon' : ''}`;
  preview.innerHTML = photo
    ? `<img src="${escapeHtml(photo)}" alt="Portrait">`
    : `<span class="portrait-initial">${escapeHtml(fallback || '')}</span>`;
  const remove = document.getElementById(`${prefix}Remove`);
  if (remove) remove.hidden = !photo;
}

async function pickPortrait(kind, input) {
  const file = input.files && input.files[0];
  const prefix = portraitPrefix(kind);
  const status = document.getElementById(`${prefix}Status`);
  if (!file) return;
  if (status) status.textContent = 'Préparation de la photo…';
  const form = $(kind === 'pet' ? '#petForm' : '#memberForm');
  try {
    const dataUrl = await readPortraitFile(file);
    if (kind === 'pet') state.petPhoto = dataUrl; else state.memberPhoto = dataUrl;
    if (form) form.elements.photo.value = dataUrl;
    refreshPortraitPreview(kind, dataUrl, form?.elements.photo_style.value || 'normal',
      kind === 'pet' ? '🐾' : memberInitials(form?.elements.name.value || ''));
    if (status) status.textContent = 'Photo prête : elle sera enregistrée avec la fiche.';
  } catch (error) {
    if (status) status.textContent = error.message;
  } finally {
    input.value = '';
  }
}

function clearPortrait(kind) {
  const form = $(kind === 'pet' ? '#petForm' : '#memberForm');
  if (!form) return;
  if (kind === 'pet') state.petPhoto = ''; else state.memberPhoto = '';
  form.elements.photo.value = '';
  refreshPortraitPreview(kind, '', form.elements.photo_style.value || 'normal',
    kind === 'pet' ? '🐾' : memberInitials(form.elements.name.value || ''));
  const status = document.getElementById(`${portraitPrefix(kind)}Status`);
  if (status) status.textContent = 'Photo retirée.';
}

/* ---- Arbre de la famille (organigramme) ---- */

function familyTreeNodeHtml(member) {
  const age = memberAgeLabel(member.birth_date);
  const subtitle = [member.relationship, age].filter(Boolean).join(' · ') || 'Membre du foyer';
  return `<button type="button" class="tree-node" data-tree-member="${member.id}" title="Ouvrir la fiche de ${escapeHtml(member.name)}">
    ${memberAvatarHtml(member, 'tree-avatar')}
    <strong>${escapeHtml(member.name)}</strong>
    <small>${escapeHtml(subtitle)}</small>
  </button>`;
}

function renderFamilyTree(active = state.members.filter(member => member.active)) {
  const container = $('#familyTree');
  if (!container) return;
  const badge = $('#familyTreeBadge');
  if (!active.length) {
    container.innerHTML = '<p class="rental-empty-note">Ajoutez les membres du foyer pour dessiner l’arbre de la famille.</p>';
    if (badge) badge.textContent = '—';
    return;
  }
  const childLabels = ['Fils', 'Fille', 'Beau-fils', 'Belle-fille'];
  const isChild = member => Boolean(member.dependent) || childLabels.includes(member.relationship);
  const parents = active.filter(member => !isChild(member));
  const children = active.filter(isChild);
  const pets = state.pets || [];
  if (badge) {
    badge.textContent = `${active.length} PERSONNE${active.length === 1 ? '' : 'S'}${pets.length ? ` · ${pets.length} ${pets.length === 1 ? 'ANIMAL' : 'ANIMAUX'}` : ''}`;
  }
  const parentsHtml = parents.length
    ? `<div class="tree-level tree-parents">${parents.map(familyTreeNodeHtml).join('')}</div>` : '';
  const unionHtml = parents.length ? '<div class="tree-union" aria-hidden="true"></div>' : '';
  const childrenHtml = children.length
    ? `<div class="tree-branch" aria-hidden="true"></div><div class="tree-level tree-children">${children.map(familyTreeNodeHtml).join('')}</div>`
    : '';
  const petsHtml = pets.length
    ? `<div class="tree-branch" aria-hidden="true"></div><div class="tree-level tree-pets">${pets.map(pet => `<button type="button" class="tree-node tree-pet-node" data-pet-edit="${pet.id}" title="Modifier ${escapeHtml(pet.name)}">
        ${portraitHtml(pet.photo, pet.photo_style, petEmoji(pet.species), 'tree-avatar tree-avatar-pet')}
        <strong>${escapeHtml(pet.name)}</strong>
        <small>${escapeHtml(pet.species)}</small>
      </button>`).join('')}</div>`
    : '';
  container.innerHTML = `${parentsHtml}${unionHtml}${childrenHtml}${petsHtml}`;
}

function handleTreeActions(event) {
  const memberButton = event.target.closest('[data-tree-member]');
  if (memberButton) {
    const member = state.members.find(item => item.id === Number(memberButton.dataset.treeMember));
    if (member) openMember(member);
    return;
  }
  const petButton = event.target.closest('[data-pet-edit]');
  if (petButton) {
    const pet = (state.pets || []).find(item => item.id === Number(petButton.dataset.petEdit));
    if (pet) openPet(pet);
  }
}

/* ---- Animaux domestiques ---- */

async function loadPets() {
  try {
    const pets = await api('/api/pets');
    state.pets = Array.isArray(pets) ? pets : [];
  } catch (error) {
    state.pets = [];
  }
  renderPets();
  renderFamilyTree();
}

function petCardHtml(pet) {
  const species = [pet.species, pet.breed].filter(Boolean).map(escapeHtml).join(' · ');
  const details = [];
  const age = memberAgeLabel(pet.birth_date);
  if (age) details.push(age);
  if (pet.sex) details.push(pet.sex);
  if (pet.color) details.push(pet.color);
  const owner = pet.member_name ? `De ${pet.member_name}` : 'Animal du foyer';
  const line = [details.join(' · '), owner].filter(Boolean).join(' — ');
  return `<article class="pet-card">
    ${portraitHtml(pet.photo, pet.photo_style, petEmoji(pet.species), 'pet-avatar')}
    <div class="pet-main">
      <strong>${escapeHtml(pet.name)}</strong>
      <span class="pet-species">${species}</span>
      <small>${escapeHtml(line)}</small>
      ${pet.notes ? `<p class="pet-notes">${escapeHtml(pet.notes)}</p>` : ''}
    </div>
    <div class="pet-actions">
      <button type="button" class="row-edit" data-pet-edit="${pet.id}" aria-label="Modifier ${escapeHtml(pet.name)}" title="Modifier">✎</button>
      <button type="button" class="row-delete" data-pet-delete="${pet.id}" aria-label="Supprimer ${escapeHtml(pet.name)}" title="Supprimer">×</button>
    </div>
  </article>`;
}

function renderPets() {
  const pets = state.pets || [];
  const grid = $('#petGrid');
  if (grid) grid.innerHTML = pets.map(petCardHtml).join('');
  const empty = $('#petsEmpty');
  if (empty) empty.hidden = pets.length > 0;
  const badge = $('#petCount');
  if (badge) badge.textContent = `${pets.length} ${pets.length === 1 ? 'ANIMAL' : 'ANIMAUX'}`;
}

function openPet(pet = null) {
  const form = $('#petForm');
  if (!form) return;
  state.editingPetId = pet?.id || null;
  state.petPhoto = pet?.photo || '';
  form.reset();
  fillSelectOptions('#petSpeciesSelect', PET_SPECIES_OPTIONS, 'Choisir une espèce');
  const memberSelect = $('#petMemberSelect');
  if (memberSelect) {
    memberSelect.innerHTML = '<option value="">Animal du foyer</option>'
      + state.members.filter(member => member.active)
        .map(member => `<option value="${member.id}">${escapeHtml(member.name)}</option>`).join('');
  }
  if (pet) {
    form.elements.name.value = pet.name || '';
    form.elements.species.value = pet.species || '';
    form.elements.breed.value = pet.breed || '';
    form.elements.sex.value = pet.sex || '';
    form.elements.birth_date.value = pet.birth_date || '';
    form.elements.acquired_date.value = pet.acquired_date || '';
    form.elements.color.value = pet.color || '';
    form.elements.member_id.value = pet.member_id ? String(pet.member_id) : '';
    form.elements.notes.value = pet.notes || '';
    form.elements.photo_style.value = pet.photo_style || 'normal';
  }
  form.elements.photo.value = pet?.photo || '';
  refreshPortraitPreview('pet', pet?.photo || '', pet?.photo_style || 'normal', '🐾');
  const status = $('#petPhotoStatus');
  if (status) status.textContent = '';
  $('#petModalTitle').textContent = pet ? 'Modifier l’animal' : 'Nouvel animal';
  $('#petSubmit').textContent = pet ? 'Enregistrer les modifications' : 'Ajouter l’animal';
  $('#petError').textContent = '';
  $('#petModal').showModal();
}

async function savePet(event) {
  event.preventDefault();
  const form = event.currentTarget;
  const error = $('#petError');
  if (error) error.textContent = '';
  const payload = {
    name: form.elements.name.value,
    species: form.elements.species.value,
    breed: form.elements.breed.value,
    sex: form.elements.sex.value,
    birth_date: form.elements.birth_date.value,
    acquired_date: form.elements.acquired_date.value,
    color: form.elements.color.value,
    member_id: form.elements.member_id.value || null,
    photo: form.elements.photo.value,
    photo_style: form.elements.photo_style.value || 'normal',
    notes: form.elements.notes.value,
  };
  if (!String(payload.name || '').trim()) { if (error) error.textContent = 'Indiquez le nom de l’animal.'; return; }
  if (!payload.species) { if (error) error.textContent = 'Choisissez une espèce.'; return; }
  const submit = $('#petSubmit');
  if (submit) submit.disabled = true;
  try {
    const editing = Boolean(state.editingPetId);
    const saved = await api(editing ? `/api/pets/${state.editingPetId}` : '/api/pets', {
      method: editing ? 'PUT' : 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
    state.pets = editing
      ? state.pets.map(item => (item.id === saved.id ? saved : item))
      : [...state.pets, saved];
    state.pets.sort((a, b) => String(a.name).localeCompare(String(b.name), 'fr'));
    $('#petModal').close();
    renderPets();
    renderFamilyTree();
    showToast(editing ? 'Animal mis à jour.' : 'Animal ajouté au foyer.');
  } catch (err) {
    if (error) error.textContent = err.message;
  } finally {
    if (submit) submit.disabled = false;
  }
}

async function deletePet(petId) {
  const pet = (state.pets || []).find(item => item.id === Number(petId));
  if (!pet) return;
  if (!confirm(`Supprimer « ${pet.name} » des animaux du foyer ?`)) return;
  try {
    await api(`/api/pets/${petId}`, { method: 'DELETE' });
    state.pets = state.pets.filter(item => item.id !== Number(petId));
    renderPets();
    renderFamilyTree();
    showToast('Animal supprimé.');
  } catch (error) {
    showToast(error.message, true);
  }
}

function handlePetActions(event) {
  const edit = event.target.closest('[data-pet-edit]');
  if (edit) {
    const pet = (state.pets || []).find(item => item.id === Number(edit.dataset.petEdit));
    if (pet) openPet(pet);
    return;
  }
  const remove = event.target.closest('[data-pet-delete]');
  if (remove) deletePet(Number(remove.dataset.petDelete));
}

/* ---- Suivi médical (Santé) ---- */

async function loadHealth() {
  try {
    const [practitioners, records] = await Promise.all([
      api('/api/health/practitioners'),
      api('/api/health/records'),
    ]);
    state.healthPractitioners = Array.isArray(practitioners) ? practitioners : [];
    state.healthRecords = Array.isArray(records) ? records : [];
  } catch (error) {
    showToast(error.message, true);
  }
  renderHealth();
}

function healthFilteredRecords() {
  const search = (state.healthSearch || '').trim().toLocaleLowerCase('fr');
  return (state.healthRecords || []).filter(record => {
    if (state.healthMember !== 'all' && String(record.member_id) !== String(state.healthMember)) return false;
    if (state.healthKind && record.kind !== state.healthKind) return false;
    if (!search) return true;
    const haystack = [record.title, record.kind, record.diagnosis, record.treatment, record.notes,
      record.practitioner_name, record.practitioner_specialty, record.member_name, record.status]
      .filter(Boolean).join(' ').toLocaleLowerCase('fr');
    return haystack.includes(search);
  });
}

function healthPeriodLabel(record) {
  const start = record.start_date ? fmtDate(record.start_date) : '';
  const end = record.end_date ? fmtDate(record.end_date) : '';
  if (start && end) return `${start} → ${end}`;
  if (start) return `depuis le ${start}`;
  if (end) return `jusqu’au ${end}`;
  return '';
}

function renderHealthStats() {
  const records = state.healthRecords || [];
  const practitioners = state.healthPractitioners || [];
  const active = records.filter(record => record.status === 'En cours');
  const followed = new Set(records.map(record => Number(record.member_id)));
  const members = state.members.filter(member => member.active);
  const set = (id, value) => { const el = document.getElementById(id); if (el) el.textContent = String(value); };
  set('healthStatPractitioners', practitioners.length);
  set('healthStatPractitionersSub', practitioners.length === 1 ? 'référencé' : 'référencés');
  set('healthStatRecords', records.length);
  set('healthStatRecordsSub', `sur ${followed.size} membre${followed.size === 1 ? '' : 's'} suivi${followed.size === 1 ? '' : 's'}`);
  set('healthStatActive', active.length);
  set('healthStatMembers', followed.size);
  set('healthStatMembersSub', `sur ${members.length} membre${members.length === 1 ? '' : 's'} du foyer`);
}

function practitionerCardHtml(item) {
  const place = [item.practice, item.address].filter(Boolean).map(escapeHtml).join(' · ');
  const links = [];
  if (item.phone) links.push(`<a href="tel:${escapeHtml(String(item.phone).replace(/\s+/g, ''))}">${escapeHtml(item.phone)}</a>`);
  if (item.email) links.push(`<a href="mailto:${escapeHtml(item.email)}">${escapeHtml(item.email)}</a>`);
  const total = Number(item.records_total || 0);
  return `<article class="practitioner-card">
    <div class="practitioner-head">
      <span class="practitioner-icon" aria-hidden="true">⚕</span>
      <div class="practitioner-title"><strong>${escapeHtml(item.name)}</strong><span>${escapeHtml(item.specialty || '')}</span></div>
      <div class="practitioner-actions">
        <button type="button" class="row-edit" data-practitioner-edit="${item.id}" aria-label="Modifier ${escapeHtml(item.name)}" title="Modifier">✎</button>
        <button type="button" class="row-delete" data-practitioner-delete="${item.id}" aria-label="Retirer ${escapeHtml(item.name)}" title="Retirer">×</button>
      </div>
    </div>
    ${place ? `<p class="practitioner-place">${place}</p>` : ''}
    ${links.length ? `<p class="practitioner-links">${links.join(' · ')}</p>` : ''}
    ${total > 0 ? `<span class="practitioner-count">${total} entrée${total === 1 ? '' : 's'} du suivi</span>` : ''}
    ${item.notes ? `<p class="practitioner-notes">${escapeHtml(item.notes)}</p>` : ''}
  </article>`;
}

function renderPractitioners() {
  const items = state.healthPractitioners || [];
  const grid = $('#practitionerGrid');
  if (grid) grid.innerHTML = items.map(practitionerCardHtml).join('');
  const empty = $('#practitionersEmpty');
  if (empty) empty.hidden = items.length > 0;
  const badge = $('#practitionerCount');
  if (badge) badge.textContent = `${items.length} PRATICIEN${items.length === 1 ? '' : 'S'}`;
}

function healthRecordCardHtml(record) {
  const meta = HEALTH_KIND_META[record.kind] || HEALTH_KIND_META['Autre'];
  const period = healthPeriodLabel(record);
  const active = record.status === 'En cours';
  const member = state.members.find(item => Number(item.id) === Number(record.member_id));
  const practitioner = record.practitioner_name
    ? `<span class="health-practitioner">Suivi par <strong>${escapeHtml(record.practitioner_name)}</strong>${record.practitioner_specialty ? ` · ${escapeHtml(record.practitioner_specialty)}` : ''}</span>`
    : '';
  const blocks = [];
  if (record.diagnosis) blocks.push(`<p class="health-block"><span>Diagnostic</span>${escapeHtml(record.diagnosis)}</p>`);
  if (record.treatment) blocks.push(`<p class="health-block treatment"><span>Traitement</span>${escapeHtml(record.treatment)}</p>`);
  if (record.notes) blocks.push(`<p class="health-block"><span>Notes</span>${escapeHtml(record.notes)}</p>`);
  return `<article class="health-record kind-${meta.className} ${active ? 'is-active' : 'is-closed'}">
    <div class="health-record-head">
      <span class="health-kind">${meta.icon} ${escapeHtml(record.kind)}</span>
      <strong class="health-title">${escapeHtml(record.title)}</strong>
      <span class="health-status ${active ? 'active' : 'closed'}">${escapeHtml(record.status)}</span>
      <span class="health-record-actions">
        <button type="button" class="row-edit" data-health-edit="${record.id}" aria-label="Modifier cette entrée" title="Modifier">✎</button>
        <button type="button" class="row-delete" data-health-delete="${record.id}" aria-label="Supprimer cette entrée" title="Supprimer">×</button>
      </span>
    </div>
    <div class="health-record-meta">
      ${member ? memberAvatarHtml(member, 'health-avatar') : ''}
      <span>${escapeHtml(record.member_name || '')}</span>
      ${period ? `<i>·</i><span>${escapeHtml(period)}</span>` : ''}
      ${practitioner ? `<i>·</i>${practitioner}` : ''}
    </div>
    ${blocks.join('')}
  </article>`;
}

// Fiche maladie d’un membre : synthèse des pathologies, traitements, allergies et praticiens.
function healthSheetHtml() {
  if (state.healthMember === 'all') return '';
  const member = state.members.find(item => Number(item.id) === Number(state.healthMember));
  if (!member) return '';
  const records = (state.healthRecords || []).filter(record => Number(record.member_id) === Number(member.id));
  if (!records.length) return '';
  const list = (items, empty) => (items.length
    ? `<ul>${items.map(item => `<li>${escapeHtml(item)}</li>`).join('')}</ul>`
    : `<p class="health-sheet-empty">${empty}</p>`);
  const pathologies = records
    .filter(record => ['Pathologie', 'Maladie', 'Chirurgie', 'Hospitalisation'].includes(record.kind))
    .map(record => `${record.title}${record.start_date ? ` (${healthPeriodLabel(record)})` : ''}`);
  const treatments = records.filter(record => record.treatment)
    .map(record => `${record.title} : ${record.treatment}`);
  const allergies = records.filter(record => record.kind === 'Allergie').map(record => record.title);
  const practitioners = [...new Set(records.map(record => record.practitioner_name).filter(Boolean))];
  const activeCount = records.filter(record => record.status === 'En cours').length;
  return `<article class="health-sheet-card">
    <header class="health-sheet-head">
      ${memberAvatarHtml(member, 'health-sheet-avatar')}
      <div>
        <span class="section-kicker">FICHE MÉDICALE DU MEMBRE</span>
        <strong>${escapeHtml(member.name)}</strong>
        <small>${records.length} entrée${records.length === 1 ? '' : 's'} · ${activeCount} suivi${activeCount === 1 ? '' : 's'} en cours${member.birth_date ? ` · ${memberAgeLabel(member.birth_date)}` : ''}</small>
      </div>
    </header>
    <div class="health-sheet-grid">
      <div><h4>Pathologies &amp; antécédents</h4>${list(pathologies, 'Aucune pathologie notée.')}</div>
      <div><h4>Traitements suivis</h4>${list(treatments, 'Aucun traitement renseigné.')}</div>
      <div><h4>Allergies</h4>${list(allergies, 'Aucune allergie signalée.')}</div>
      <div><h4>Praticiens impliqués</h4>${list(practitioners, 'Aucun praticien associé.')}</div>
    </div>
  </article>`;
}

function renderHealthTimeline() {
  const all = state.healthRecords || [];
  const records = healthFilteredRecords();
  const members = state.members.filter(member => member.active);
  const memberSelect = $('#healthMemberFilter');
  if (memberSelect) {
    if (state.healthMember !== 'all' && !members.some(member => String(member.id) === String(state.healthMember))) {
      state.healthMember = 'all';
    }
    memberSelect.innerHTML = `<option value="all">Tous les membres · ${all.length}</option>`
      + members.map(member => {
        const count = all.filter(record => Number(record.member_id) === Number(member.id)).length;
        return `<option value="${member.id}">${escapeHtml(member.name)} · ${count}</option>`;
      }).join('');
    memberSelect.value = String(state.healthMember);
  }
  const kindSelect = $('#healthKindFilter');
  if (kindSelect && !kindSelect.dataset.filled) {
    fillSelectOptions('#healthKindFilter', HEALTH_KIND_OPTIONS, 'Tous les types');
    kindSelect.dataset.filled = '1';
  }
  if (kindSelect) kindSelect.value = state.healthKind || '';
  const search = $('#healthSearch');
  if (search && search.value !== (state.healthSearch || '')) search.value = state.healthSearch || '';
  const note = $('#healthToolbarNote');
  if (note) {
    note.textContent = all.length
      ? `${records.length} entrée${records.length === 1 ? '' : 's'} affichée${records.length === 1 ? '' : 's'} sur ${all.length}`
      : '';
  }
  const sheet = $('#healthSheet');
  if (sheet) {
    const html = healthSheetHtml();
    sheet.hidden = !html;
    sheet.innerHTML = html;
  }
  const timeline = $('#healthTimeline');
  if (timeline) {
    timeline.innerHTML = records.length
      ? records.map(healthRecordCardHtml).join('')
      : (all.length ? '<p class="rental-no-result">Aucune entrée ne correspond à ces filtres.</p>' : '');
  }
  const empty = $('#healthRecordsEmpty');
  if (empty) empty.hidden = all.length > 0;
  const badge = $('#healthRecordCount');
  if (badge) badge.textContent = `${all.length} ENTRÉE${all.length === 1 ? '' : 'S'}`;
}

function renderHealth() {
  renderHealthStats();
  renderPractitioners();
  renderHealthTimeline();
}

function openPractitioner(item = null) {
  const form = $('#practitionerForm');
  if (!form) return;
  state.editingPractitionerId = item?.id || null;
  form.reset();
  fillSelectOptions('#practitionerSpecialtySelect', HEALTH_PRACTITIONER_OPTIONS);
  if (item) {
    form.elements.name.value = item.name || '';
    form.elements.specialty.value = item.specialty || 'Médecin généraliste';
    form.elements.practice.value = item.practice || '';
    form.elements.phone.value = item.phone || '';
    form.elements.email.value = item.email || '';
    form.elements.address.value = item.address || '';
    form.elements.notes.value = item.notes || '';
  } else {
    form.elements.specialty.value = 'Médecin traitant';
  }
  $('#practitionerModalTitle').textContent = item ? 'Modifier le praticien' : 'Nouveau praticien';
  $('#practitionerSubmit').textContent = item ? 'Enregistrer les modifications' : 'Ajouter le praticien';
  $('#practitionerError').textContent = '';
  $('#practitionerModal').showModal();
}

async function savePractitioner(event) {
  event.preventDefault();
  const form = event.currentTarget;
  const error = $('#practitionerError');
  if (error) error.textContent = '';
  const payload = {
    name: form.elements.name.value,
    specialty: form.elements.specialty.value,
    practice: form.elements.practice.value,
    phone: form.elements.phone.value,
    email: form.elements.email.value,
    address: form.elements.address.value,
    notes: form.elements.notes.value,
  };
  if (!String(payload.name || '').trim()) { if (error) error.textContent = 'Indiquez le nom du praticien ou du cabinet.'; return; }
  const submit = $('#practitionerSubmit');
  if (submit) submit.disabled = true;
  try {
    const editing = Boolean(state.editingPractitionerId);
    const saved = await api(editing ? `/api/health/practitioners/${state.editingPractitionerId}` : '/api/health/practitioners', {
      method: editing ? 'PUT' : 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
    await loadHealth();
    $('#practitionerModal').close();
    showToast(editing ? 'Praticien mis à jour.' : 'Praticien ajouté à l’annuaire.');
    if (saved && saved.id) { /* le rechargement complet a déjà rafraîchi la liste */ }
  } catch (err) {
    if (error) error.textContent = err.message;
  } finally {
    if (submit) submit.disabled = false;
  }
}

async function deletePractitioner(practitionerId) {
  const item = (state.healthPractitioners || []).find(entry => entry.id === Number(practitionerId));
  if (!item) return;
  if (!confirm(`Retirer « ${item.name} » de l’annuaire des praticiens ? Les entrées du suivi sont conservées.`)) return;
  try {
    await api(`/api/health/practitioners/${practitionerId}`, { method: 'DELETE' });
    await loadHealth();
    showToast('Praticien retiré de l’annuaire.');
  } catch (error) {
    showToast(error.message, true);
  }
}

function handlePractitionerActions(event) {
  const edit = event.target.closest('[data-practitioner-edit]');
  if (edit) {
    const item = (state.healthPractitioners || []).find(entry => entry.id === Number(edit.dataset.practitionerEdit));
    if (item) openPractitioner(item);
    return;
  }
  const remove = event.target.closest('[data-practitioner-delete]');
  if (remove) deletePractitioner(Number(remove.dataset.practitionerDelete));
}

function openHealthRecord(record = null) {
  const form = $('#healthRecordForm');
  if (!form) return;
  state.editingHealthRecordId = record?.id || null;
  form.reset();
  const memberSelect = $('#healthRecordMemberSelect');
  if (memberSelect) {
    memberSelect.innerHTML = '<option value="">Choisir le membre…</option>'
      + state.members.filter(member => member.active)
        .map(member => `<option value="${member.id}">${escapeHtml(member.name)}</option>`).join('');
  }
  fillSelectOptions('#healthRecordKindSelect', HEALTH_KIND_OPTIONS);
  fillSelectOptions('#healthRecordStatusSelect', HEALTH_STATUS_OPTIONS);
  const practitionerSelect = $('#healthRecordPractitionerSelect');
  if (practitionerSelect) {
    practitionerSelect.innerHTML = '<option value="">Aucun praticien</option>'
      + (state.healthPractitioners || []).map(item => `<option value="${item.id}">${escapeHtml(item.name)}${item.specialty ? ` — ${escapeHtml(item.specialty)}` : ''}</option>`).join('');
  }
  if (record) {
    form.elements.member_id.value = String(record.member_id || '');
    form.elements.kind.value = record.kind || 'Pathologie';
    form.elements.title.value = record.title || '';
    form.elements.start_date.value = record.start_date || '';
    form.elements.end_date.value = record.end_date || '';
    form.elements.status.value = record.status || 'En cours';
    form.elements.practitioner_id.value = record.practitioner_id ? String(record.practitioner_id) : '';
    form.elements.diagnosis.value = record.diagnosis || '';
    form.elements.treatment.value = record.treatment || '';
    form.elements.notes.value = record.notes || '';
  } else {
    form.elements.member_id.value = state.healthMember !== 'all' ? String(state.healthMember) : '';
    form.elements.kind.value = 'Pathologie';
    form.elements.status.value = 'En cours';
  }
  $('#healthRecordModalTitle').textContent = record ? 'Modifier l’entrée médicale' : 'Nouvelle entrée médicale';
  $('#healthRecordSubmit').textContent = record ? 'Enregistrer les modifications' : 'Ajouter l’entrée';
  $('#healthRecordError').textContent = '';
  $('#healthRecordModal').showModal();
}

async function saveHealthRecord(event) {
  event.preventDefault();
  const form = event.currentTarget;
  const error = $('#healthRecordError');
  if (error) error.textContent = '';
  const payload = {
    member_id: form.elements.member_id.value,
    kind: form.elements.kind.value,
    title: form.elements.title.value,
    start_date: form.elements.start_date.value,
    end_date: form.elements.end_date.value,
    status: form.elements.status.value,
    practitioner_id: form.elements.practitioner_id.value || null,
    diagnosis: form.elements.diagnosis.value,
    treatment: form.elements.treatment.value,
    notes: form.elements.notes.value,
  };
  if (!payload.member_id) { if (error) error.textContent = 'Choisissez le membre concerné.'; return; }
  if (!String(payload.title || '').trim()) { if (error) error.textContent = 'Indiquez l’intitulé de l’entrée.'; return; }
  const submit = $('#healthRecordSubmit');
  if (submit) submit.disabled = true;
  try {
    const editing = Boolean(state.editingHealthRecordId);
    await api(editing ? `/api/health/records/${state.editingHealthRecordId}` : '/api/health/records', {
      method: editing ? 'PUT' : 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
    $('#healthRecordModal').close();
    await loadHealth();
    showToast(editing ? 'Entrée médicale mise à jour.' : 'Entrée médicale ajoutée à la ligne du temps.');
  } catch (err) {
    if (error) error.textContent = err.message;
  } finally {
    if (submit) submit.disabled = false;
  }
}

async function deleteHealthRecord(recordId) {
  const record = (state.healthRecords || []).find(entry => entry.id === Number(recordId));
  if (!record) return;
  if (!confirm(`Supprimer « ${record.title} » de la ligne du temps de ${record.member_name || 'ce membre'} ?`)) return;
  try {
    await api(`/api/health/records/${recordId}`, { method: 'DELETE' });
    await loadHealth();
    showToast('Entrée médicale supprimée.');
  } catch (error) {
    showToast(error.message, true);
  }
}

function handleHealthRecordActions(event) {
  const edit = event.target.closest('[data-health-edit]');
  if (edit) {
    const record = (state.healthRecords || []).find(entry => entry.id === Number(edit.dataset.healthEdit));
    if (record) openHealthRecord(record);
    return;
  }
  const remove = event.target.closest('[data-health-delete]');
  if (remove) deleteHealthRecord(Number(remove.dataset.healthDelete));
}

function bindHouseholdFunEvents() {
  // Portraits des membres
  $('#memberPhotoInput')?.addEventListener('change', event => pickPortrait('member', event.target));
  $('#memberPhotoRemove')?.addEventListener('click', () => clearPortrait('member'));
  $('#memberForm [name="photo_style"]')?.addEventListener('change', event => {
    const form = $('#memberForm');
    refreshPortraitPreview('member', state.memberPhoto, event.target.value, memberInitials(form.elements.name.value || ''));
  });
  $('#memberForm [name="name"]')?.addEventListener('input', () => {
    if (state.memberPhoto) return;
    const form = $('#memberForm');
    refreshPortraitPreview('member', '', form.elements.photo_style.value || 'normal', memberInitials(form.elements.name.value || ''));
  });
  // Portraits des animaux
  $('#petPhotoInput')?.addEventListener('change', event => pickPortrait('pet', event.target));
  $('#petPhotoRemove')?.addEventListener('click', () => clearPortrait('pet'));
  $('#petForm [name="photo_style"]')?.addEventListener('change', event => {
    refreshPortraitPreview('pet', state.petPhoto, event.target.value, '🐾');
  });
  // Arbre et animaux
  $('#familyTree')?.addEventListener('click', handleTreeActions);
  $('#openPet')?.addEventListener('click', () => openPet());
  $$('[data-new-pet]').forEach(button => button.addEventListener('click', () => openPet()));
  $('#petForm')?.addEventListener('submit', savePet);
  $('#petGrid')?.addEventListener('click', handlePetActions);
  // Santé
  $('#openHealthRecord')?.addEventListener('click', () => openHealthRecord(undefined));
  $$('[data-new-health-record]').forEach(button => button.addEventListener('click', () => openHealthRecord()));
  $('#openPractitioner')?.addEventListener('click', () => openPractitioner());
  $$('[data-new-practitioner]').forEach(button => button.addEventListener('click', () => openPractitioner()));
  $('#practitionerForm')?.addEventListener('submit', savePractitioner);
  $('#healthRecordForm')?.addEventListener('submit', saveHealthRecord);
  $('#practitionerGrid')?.addEventListener('click', handlePractitionerActions);
  $('#healthTimeline')?.addEventListener('click', handleHealthRecordActions);
  $('#healthMemberFilter')?.addEventListener('change', event => {
    state.healthMember = event.target.value;
    renderHealthTimeline();
  });
  $('#healthKindFilter')?.addEventListener('change', event => {
    state.healthKind = event.target.value;
    renderHealthTimeline();
  });
  $('#healthSearch')?.addEventListener('input', event => {
    state.healthSearch = event.target.value;
    renderHealthTimeline();
  });
}


/* ==== Arbre de la famille : repli / dépli ==== */

function applyFamilyTreeToggle() {
  const body = $('#familyTreeBody');
  const button = $('#toggleFamilyTree');
  if (!body || !button) return;
  body.hidden = !state.familyTreeOpen;
  button.setAttribute('aria-expanded', state.familyTreeOpen ? 'true' : 'false');
  const icon = $('.family-tree-toggle-icon', button);
  if (icon) icon.textContent = state.familyTreeOpen ? '▾' : '▸';
  const label = $('#toggleFamilyTreeLabel');
  if (label) label.textContent = state.familyTreeOpen ? 'Replier l’arbre' : 'Afficher l’arbre';
}

function toggleFamilyTree() {
  state.familyTreeOpen = !state.familyTreeOpen;
  applyFamilyTreeToggle();
  if (state.familyTreeOpen) renderFamilyTree();
}

/* ==== Vie du foyer : évènements marquants et départ d’un membre ==== */

const HOUSEHOLD_EVENT_KIND_OPTIONS = ['Arrivée', 'Naissance', 'Adoption', 'Mariage', 'Déménagement', 'Départ', 'Décès', 'Séparation', 'Autre'];
const HOUSEHOLD_EVENT_MOOD_OPTIONS = [
  { value: 'heureux', label: 'Évènement heureux' },
  { value: 'neutre', label: 'Évènement neutre' },
  { value: 'triste', label: 'Évènement triste' },
];
const HOUSEHOLD_EVENT_MOOD_ICON = { heureux: '🎉', neutre: '📌', triste: '🕯' };
const DEPARTURE_KIND_OPTIONS = ['Départ volontaire', 'Études / indépendance', 'Mise en couple', 'Séparation', 'Décès', 'Autre'];

async function loadHouseholdEvents() {
  try {
    const events = await api('/api/household-events');
    state.householdEvents = Array.isArray(events) ? events : [];
  } catch (error) {
    state.householdEvents = [];
  }
  renderHouseholdEvents();
}

function householdEventHtml(item) {
  const mood = item.mood || 'neutre';
  const kind = item.kind || 'Évènement';
  const badge = mood === 'heureux' ? 'is-happy' : (mood === 'triste' ? 'is-sad' : 'is-neutral');
  const who = item.member_name ? `<span class="household-event-member">${escapeHtml(item.member_name)}</span>` : '';
  return `<article class="household-event ${badge}">
    <span class="household-event-icon" aria-hidden="true">${HOUSEHOLD_EVENT_MOOD_ICON[mood] || '📌'}</span>
    <div class="household-event-body">
      <div class="household-event-head"><strong>${escapeHtml(item.title || kind)}</strong><em class="household-event-kind">${escapeHtml(kind)}</em>${who}</div>
      <span class="household-event-date">${item.date ? fmtDate(item.date) : ''}</span>
      ${item.note ? `<p class="household-event-note">${escapeHtml(item.note)}</p>` : ''}
    </div>
    <div class="household-event-actions">
      <button type="button" class="row-edit" data-household-event-edit="${item.id}" aria-label="Modifier l’évènement" title="Modifier">✎</button>
      <button type="button" class="row-delete" data-household-event-delete="${item.id}" aria-label="Supprimer l’évènement" title="Supprimer">×</button>
    </div>
  </article>`;
}

function renderHouseholdEvents() {
  const items = state.householdEvents || [];
  const timeline = $('#householdEventTimeline');
  if (timeline) timeline.innerHTML = items.map(householdEventHtml).join('');
  const empty = $('#householdEventsEmpty');
  if (empty) empty.hidden = items.length > 0;
  const badge = $('#householdEventCount');
  if (badge) badge.textContent = `${items.length} ÉVÈNEMENT${items.length === 1 ? '' : 'S'}`;
}

function memberChoiceHtml(selected = '') {
  return `<option value="">Aucun membre</option>` + (state.members || []).map(member => `<option value="${member.id}" ${String(selected) === String(member.id) ? 'selected' : ''}>${escapeHtml(member.name)}${member.active ? '' : ' (a quitté le foyer)'}</option>`).join('');
}

function openHouseholdEvent(item = null) {
  const form = $('#householdEventForm');
  if (!form) return;
  state.editingHouseholdEventId = item?.id || null;
  form.reset();
  fillSelectOptions('#householdEventKindSelect', HOUSEHOLD_EVENT_KIND_OPTIONS);
  const moodSelect = $('#householdEventMoodSelect');
  if (moodSelect) moodSelect.innerHTML = HOUSEHOLD_EVENT_MOOD_OPTIONS.map(option => `<option value="${option.value}">${escapeHtml(option.label)}</option>`).join('');
  const memberSelect = $('#householdEventMemberSelect');
  if (memberSelect) memberSelect.innerHTML = memberChoiceHtml(item?.member_id || '');
  if (item) {
    form.elements.date.value = item.date || '';
    form.elements.kind.value = item.kind || 'Autre';
    form.elements.title.value = item.title || '';
    form.elements.mood.value = item.mood || 'neutre';
    form.elements.note.value = item.note || '';
  } else {
    form.elements.date.value = new Date().toISOString().slice(0, 10);
    form.elements.kind.value = 'Arrivée';
    form.elements.mood.value = 'heureux';
  }
  $('#householdEventModalTitle').textContent = item ? 'Modifier l’évènement' : 'Nouvel évènement';
  $('#householdEventSubmit').textContent = item ? 'Enregistrer les modifications' : 'Ajouter l’évènement';
  $('#householdEventError').textContent = '';
  $('#householdEventModal').showModal();
}

async function saveHouseholdEvent(event) {
  event.preventDefault();
  const form = event.currentTarget;
  const error = $('#householdEventError');
  if (error) error.textContent = '';
  const payload = {
    date: form.elements.date.value,
    kind: form.elements.kind.value,
    title: form.elements.title.value,
    member_id: form.elements.member_id.value || null,
    mood: form.elements.mood.value,
    note: form.elements.note.value,
  };
  if (!payload.date) { if (error) error.textContent = 'Indiquez la date de l’évènement.'; return; }
  if (!String(payload.title || '').trim()) { if (error) error.textContent = 'Indiquez l’intitulé de l’évènement.'; return; }
  const submit = $('#householdEventSubmit');
  if (submit) submit.disabled = true;
  try {
    const editing = Boolean(state.editingHouseholdEventId);
    await api(editing ? `/api/household-events/${state.editingHouseholdEventId}` : '/api/household-events', {
      method: editing ? 'PUT' : 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
    $('#householdEventModal').close();
    await loadHouseholdEvents();
    showToast(editing ? 'Évènement mis à jour.' : 'Évènement ajouté à l’histoire du foyer.');
  } catch (err) {
    if (error) error.textContent = err.message;
  } finally {
    if (submit) submit.disabled = false;
  }
}

async function deleteHouseholdEvent(eventId) {
  const item = (state.householdEvents || []).find(entry => entry.id === Number(eventId));
  if (!item) return;
  if (!confirm(`Supprimer « ${item.title || item.kind} » de l’histoire du foyer ?`)) return;
  try {
    await api(`/api/household-events/${eventId}`, { method: 'DELETE' });
    await loadHouseholdEvents();
    showToast('Évènement supprimé.');
  } catch (error) {
    showToast(error.message, true);
  }
}

function handleHouseholdEventActions(event) {
  const edit = event.target.closest('[data-household-event-edit]');
  if (edit) {
    const item = (state.householdEvents || []).find(entry => entry.id === Number(edit.dataset.householdEventEdit));
    if (item) openHouseholdEvent(item);
    return;
  }
  const remove = event.target.closest('[data-household-event-delete]');
  if (remove) deleteHouseholdEvent(Number(remove.dataset.householdEventDelete));
}

function openMemberDeparture(member) {
  const form = $('#memberDepartureForm');
  if (!form || !member) return;
  state.departureMemberId = member.id;
  form.reset();
  fillSelectOptions('#departureKindSelect', DEPARTURE_KIND_OPTIONS);
  form.elements.date.value = new Date().toISOString().slice(0, 10);
  form.elements.kind.value = 'Départ volontaire';
  $('#memberDepartureTitle').textContent = `Faire quitter le foyer : ${member.name}`;
  $('#memberDepartureSubtitle').textContent = 'Le départ est conservé dans l’histoire du foyer, heureux ou triste.';
  $('#memberDepartureNote').textContent = `Le départ de ${member.name} sera consigné dans les évènements de vie du foyer. Ses comptes seront masqués et ses opérations existantes restent conservées : il n’apparaît plus dans la composition active du ménage.`;
  $('#memberDepartureError').textContent = '';
  $('#memberDepartureModal').showModal();
}

async function saveMemberDeparture(event) {
  event.preventDefault();
  const form = event.currentTarget;
  const error = $('#memberDepartureError');
  if (error) error.textContent = '';
  const memberId = state.departureMemberId;
  if (!memberId) { if (error) error.textContent = 'Membre introuvable.'; return; }
  const payload = {
    date: form.elements.date.value,
    kind: form.elements.kind.value,
    note: form.elements.note.value,
  };
  if (!payload.date) { if (error) error.textContent = 'Indiquez la date du départ.'; return; }
  const submit = $('#memberDepartureSubmit');
  if (submit) submit.disabled = true;
  try {
    await api(`/api/members/${memberId}/departure`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
    $('#memberDepartureModal').close();
    if (String(state.savingsOwner) === String(memberId)) state.savingsOwner = 'common';
    if (String(state.propertyMember) === String(memberId)) state.propertyMember = 'all';
    showToast('Départ enregistré : la trace de l’évènement est conservée.');
    await loadMembers();
    if ($('#view-patrimoine').classList.contains('active')) await loadProperties();
  } catch (err) {
    if (error) error.textContent = err.message;
  } finally {
    if (submit) submit.disabled = false;
  }
}

function bindHouseholdLifeEvents() {
  applyFamilyTreeToggle();
  $('#toggleFamilyTree')?.addEventListener('click', toggleFamilyTree);
  $('#openHouseholdEvent')?.addEventListener('click', () => openHouseholdEvent());
  $$('[data-new-household-event]').forEach(button => button.addEventListener('click', () => openHouseholdEvent()));
  $('#householdEventForm')?.addEventListener('submit', saveHouseholdEvent);
  $('#householdEventTimeline')?.addEventListener('click', handleHouseholdEventActions);
  $('#memberDepartureForm')?.addEventListener('submit', saveMemberDeparture);
}

/* ==== Assurances : compagnies, polices, historique et vue hélicoptère ==== */

const INSURANCE_COMPANY_TYPE_OPTIONS = ['Assureur', 'Courtier', 'Agence', 'Banque / bancassurance', 'Comparateur', 'Autre'];
const INSURANCE_POLICY_TYPE_OPTIONS = [
  'Assurance vie', 'Assurance décès', 'Incendie', 'Habitation / Maison',
  'Perte de salaire', 'Garantie de revenu', 'Assurance groupe',
  'Assurance complémentaire (hospitalisation)', 'Voiture / Véhicule',
  'Assistance mobilité', 'Assistance juridique', 'Protection juridique',
  'Assurance voyage', 'Assurance animaux', 'Assurance scolaire',
  'Épargne-pension', 'Autre',
];
const INSURANCE_FREQUENCY_OPTIONS = ['Mensuel', 'Trimestriel', 'Semestriel', 'Annuel', 'Unique'];
const INSURANCE_STATUS_OPTIONS = ['Active', 'Suspendue', 'Résiliée', 'Échue'];
const INSURANCE_HISTORY_OPTIONS = ['Souscription', 'Avenant', 'Renouvellement', 'Revalorisation', 'Changement de bénéficiaire', 'Résiliation', 'Sinistre', 'Autre'];
const INSURANCE_STATUS_CLASS = { 'Active': 'active', 'Suspendue': 'suspended', 'Résiliée': 'ended', 'Échue': 'expired' };

function setText(id, value) {
  const element = document.getElementById(id);
  if (element) element.textContent = value;
}

async function loadInsurance() {
  const year = state.year || new Date().getFullYear();
  const [companies, policies, overview] = await Promise.all([
    api('/api/insurance/companies').catch(() => []),
    api('/api/insurance/policies').catch(() => []),
    api(`/api/insurance/overview?year=${year}`).catch(() => null),
  ]);
  state.insuranceCompanies = Array.isArray(companies) ? companies : [];
  state.insurancePolicies = Array.isArray(policies) ? policies : [];
  state.insuranceOverview = overview;
  renderInsurance();
}

function renderInsurance() {
  renderInsuranceStats();
  renderInsuranceCompanies();
  renderInsurancePolicies();
  renderInsuranceSpend();
}

function renderInsuranceStats() {
  const policies = state.insurancePolicies || [];
  const active = policies.filter(item => item.status === 'Active');
  const overview = state.insuranceOverview || {};
  setText('insuranceStatPolicies', String(policies.length));
  setText('insuranceStatPoliciesSub', `${active.length} active${active.length === 1 ? '' : 's'}`);
  setText('insuranceStatMonthly', money(overview.monthly_total != null ? overview.monthly_total : active.reduce((sum, item) => sum + Number(item.monthly_equivalent || 0), 0)));
  setText('insuranceStatYear', money(overview.annual_total != null ? overview.annual_total : active.reduce((sum, item) => sum + Number(item.annual_equivalent || 0), 0)));
  setText('insuranceStatCompanies', String((state.insuranceCompanies || []).length));
  const badge = $('#insurancePolicyCount');
  if (badge) badge.textContent = `${policies.length} POLICE${policies.length === 1 ? '' : 'S'}`;
}

function insuranceCompanyCardHtml(item) {
  const links = [];
  if (item.phone) links.push(`<a href="tel:${escapeHtml(String(item.phone).replace(/\s+/g, ''))}">${escapeHtml(item.phone)}</a>`);
  if (item.email) links.push(`<a href="mailto:${escapeHtml(item.email)}">${escapeHtml(item.email)}</a>`);
  if (item.website) {
    const href = /^https?:\/\//i.test(item.website) ? item.website : `https://${item.website}`;
    links.push(`<a href="${escapeHtml(href)}" target="_blank" rel="noopener">${escapeHtml(item.website)}</a>`);
  }
  const total = Number(item.policies_total || 0);
  return `<article class="practitioner-card insurance-company-card">
    <div class="practitioner-head">
      <span class="practitioner-icon insurer-icon" aria-hidden="true">☂</span>
      <div class="practitioner-title"><strong>${escapeHtml(item.name)}</strong><span>${escapeHtml(item.company_type || 'Assureur')}</span></div>
      <div class="practitioner-actions">
        <button type="button" class="row-edit" data-company-edit="${item.id}" aria-label="Modifier ${escapeHtml(item.name)}" title="Modifier">✎</button>
        <button type="button" class="row-delete" data-company-delete="${item.id}" aria-label="Retirer ${escapeHtml(item.name)}" title="Retirer">×</button>
      </div>
    </div>
    ${item.contact_name ? `<p class="practitioner-place">Contact : ${escapeHtml(item.contact_name)}</p>` : ''}
    ${item.address ? `<p class="practitioner-place">${escapeHtml(item.address)}</p>` : ''}
    ${links.length ? `<p class="practitioner-links">${links.join(' · ')}</p>` : ''}
    ${total > 0 ? `<span class="practitioner-count">${total} police${total === 1 ? '' : 's'}</span>` : ''}
    ${item.notes ? `<p class="practitioner-notes">${escapeHtml(item.notes)}</p>` : ''}
  </article>`;
}

function renderInsuranceCompanies() {
  const items = state.insuranceCompanies || [];
  const grid = $('#insuranceCompanyGrid');
  if (grid) grid.innerHTML = items.map(insuranceCompanyCardHtml).join('');
  const empty = $('#insuranceCompaniesEmpty');
  if (empty) empty.hidden = items.length > 0;
  const badge = $('#insuranceCompanyCount');
  if (badge) badge.textContent = `${items.length} SOCIÉTÉ${items.length === 1 ? '' : 'S'}`;
}

function insuranceFilteredPolicies() {
  let items = state.insurancePolicies || [];
  const term = (state.insuranceSearch || '').trim().toLowerCase();
  if (state.insuranceScope === 'household') items = items.filter(item => !item.member_id);
  else if (state.insuranceScope && state.insuranceScope !== 'all') items = items.filter(item => String(item.member_id) === String(state.insuranceScope));
  if (state.insuranceType) items = items.filter(item => item.policy_type === state.insuranceType);
  if (term) {
    items = items.filter(item => [item.label, item.policy_number, item.coverage, item.insurer_name,
      item.broker_name, item.holder_name, item.member_name, item.notes, item.policy_type]
      .some(value => String(value || '').toLowerCase().includes(term)));
  }
  return items;
}

function insuranceHistoryHtml(item) {
  const history = Array.isArray(item.history) ? item.history : [];
  if (!history.length) return '<li class="policy-history-empty">Aucun évènement : ajoutez la souscription, un avenant, un renouvellement, un sinistre…</li>';
  return history.map(entry => `<li class="policy-history-item">
    <span class="policy-history-date">${entry.date ? fmtDate(entry.date) : '—'}</span>
    <strong>${escapeHtml(entry.event || 'Évènement')}</strong>
    ${Number(entry.premium || 0) > 0 ? `<em>${money(entry.premium)}</em>` : ''}
    ${entry.note ? `<small>${escapeHtml(entry.note)}</small>` : ''}
    <span class="policy-history-actions">
      <button type="button" class="row-edit" data-insurance-history-edit="${entry.id}" data-insurance-policy="${item.id}" aria-label="Modifier l’évènement" title="Modifier">✎</button>
      <button type="button" class="row-delete" data-insurance-history-delete="${entry.id}" aria-label="Supprimer l’évènement" title="Supprimer">×</button>
    </span>
  </li>`).join('');
}

function insurancePolicyCardHtml(item) {
  const statusClass = INSURANCE_STATUS_CLASS[item.status] || 'ended';
  const scope = item.member_name ? item.member_name : 'Ménage';
  const insurer = item.insurer_name ? `Assureur : ${escapeHtml(item.insurer_name)}` : '';
  const broker = item.broker_name ? `Courtier / agence : ${escapeHtml(item.broker_name)}` : '';
  const holder = item.holder_name ? `Souscripteur : ${escapeHtml(item.holder_name)}` : '';
  const context = [insurer, broker, holder].filter(Boolean).join(' · ');
  const dates = [item.start_date ? `Du ${fmtDate(item.start_date)}` : '', item.end_date ? `au ${fmtDate(item.end_date)}` : ''].filter(Boolean).join(' ');
  const category = item.category ? `<span class="policy-linked-category">Nature liée : ${escapeHtml(item.category)}</span>` : '';
  return `<article class="policy-card status-${statusClass}">
    <div class="policy-head">
      <span class="policy-icon" aria-hidden="true">🛡</span>
      <div class="policy-title">
        <strong>${escapeHtml(item.label)}</strong>
        <span class="policy-type">${escapeHtml(item.policy_type || 'Autre')}</span>
        <div class="policy-badges">
          <em class="policy-badge status-${statusClass}">${escapeHtml(item.status || 'Active')}</em>
          <em class="policy-badge scope">${escapeHtml(scope)}</em>
        </div>
      </div>
      <div class="policy-actions">
        <button type="button" class="row-edit" data-policy-edit="${item.id}" aria-label="Modifier ${escapeHtml(item.label)}" title="Modifier">✎</button>
        <button type="button" class="row-delete" data-policy-delete="${item.id}" aria-label="Supprimer ${escapeHtml(item.label)}" title="Supprimer">×</button>
      </div>
    </div>
    <div class="policy-figures">
      <span><small>PRIME</small><strong>${money(item.premium)}</strong><em>${escapeHtml(item.frequency || 'Mensuel')}</em></span>
      <span><small>ÉQUIVALENT / MOIS</small><strong>${money(item.monthly_equivalent)}</strong></span>
      <span><small>ÉQUIVALENT / AN</small><strong>${money(item.annual_equivalent)}</strong></span>
    </div>
    ${context ? `<p class="policy-line">${context}</p>` : ''}
    ${item.policy_number || dates ? `<p class="policy-line">${item.policy_number ? `Police n° ${escapeHtml(item.policy_number)}` : ''}${item.policy_number && dates ? ' · ' : ''}${dates}</p>` : ''}
    ${item.coverage ? `<p class="policy-coverage"><strong>Assuré pour :</strong> ${escapeHtml(item.coverage)}</p>` : ''}
    ${item.notes ? `<p class="policy-notes">${escapeHtml(item.notes)}</p>` : ''}
    <div class="policy-footnote">${category}</div>
    <div class="policy-history">
      <div class="policy-history-head"><strong>Historique du contrat</strong><button type="button" class="small-add" data-policy-history-add="${item.id}">+ Ajouter un évènement</button></div>
      <ul class="policy-history-list">${insuranceHistoryHtml(item)}</ul>
    </div>
  </article>`;
}

function renderInsurancePolicies() {
  const all = state.insurancePolicies || [];
  const members = state.members || [];
  const scopeSelect = $('#insuranceScopeFilter');
  if (scopeSelect) {
    const current = state.insuranceScope || 'all';
    scopeSelect.innerHTML = `<option value="all">Tous les périmètres</option><option value="household">Ménage (commun)</option>`
      + members.map(member => `<option value="${member.id}">${escapeHtml(member.name)}</option>`).join('');
    if ([...scopeSelect.options].some(option => option.value === String(current))) scopeSelect.value = String(current);
    else state.insuranceScope = 'all';
  }
  const typeSelect = $('#insuranceTypeFilter');
  if (typeSelect && !typeSelect.dataset.filled) {
    fillSelectOptions('#insuranceTypeFilter', INSURANCE_POLICY_TYPE_OPTIONS, 'Tous les types');
    typeSelect.dataset.filled = '1';
  }
  if (typeSelect) typeSelect.value = state.insuranceType || '';
  const search = $('#insuranceSearch');
  if (search && search.value !== (state.insuranceSearch || '')) search.value = state.insuranceSearch || '';
  const items = insuranceFilteredPolicies();
  const grid = $('#insurancePolicyGrid');
  if (grid) grid.innerHTML = items.map(insurancePolicyCardHtml).join('');
  const empty = $('#insurancePoliciesEmpty');
  if (empty) empty.hidden = all.length > 0;
  const note = $('#insuranceToolbarNote');
  if (note) note.textContent = all.length ? `${items.length} police${items.length === 1 ? '' : 's'} affichée${items.length === 1 ? '' : 's'} sur ${all.length}` : '';
  if (grid && all.length && !items.length) grid.innerHTML = '<p class="rental-no-result">Aucune police ne correspond à ces filtres.</p>';
}

function renderInsuranceSpend() {
  const container = $('#insuranceSpendGrid');
  if (!container) return;
  const overview = state.insuranceOverview;
  const year = state.year || (overview && overview.year) || '';
  setText('insuranceSpendBadge', String(year || 'ANNÉE'));
  const preferred = ['Assurances', 'Santé'];
  container.innerHTML = spendSplitHtml(overview, {
    preferred,
    title: 'Primes actives & dépenses enregistrées',
    theoreticalLabel: 'Primes',
    note: spendNote(overview, preferred, 'primes théoriques'),
    breakdown: (overview && overview.by_type) || [],
    breakdownTitle: 'Par type de police',
    byMember: (overview && overview.by_member) || [],
  });
}

function openInsuranceCompany(item = null) {
  const form = $('#insuranceCompanyForm');
  if (!form) return;
  state.editingCompanyId = item?.id || null;
  form.reset();
  fillSelectOptions('#insuranceCompanyTypeSelect', INSURANCE_COMPANY_TYPE_OPTIONS);
  if (item) {
    form.elements.name.value = item.name || '';
    form.elements.company_type.value = item.company_type || 'Assureur';
    form.elements.contact_name.value = item.contact_name || '';
    form.elements.phone.value = item.phone || '';
    form.elements.email.value = item.email || '';
    form.elements.address.value = item.address || '';
    form.elements.website.value = item.website || '';
    form.elements.notes.value = item.notes || '';
  } else {
    form.elements.company_type.value = 'Assureur';
  }
  $('#insuranceCompanyModalTitle').textContent = item ? 'Modifier la société' : 'Nouvelle société';
  $('#insuranceCompanySubmit').textContent = item ? 'Enregistrer les modifications' : 'Ajouter la société';
  $('#insuranceCompanyError').textContent = '';
  $('#insuranceCompanyModal').showModal();
}

async function saveInsuranceCompany(event) {
  event.preventDefault();
  const form = event.currentTarget;
  const error = $('#insuranceCompanyError');
  if (error) error.textContent = '';
  const payload = {
    name: form.elements.name.value,
    company_type: form.elements.company_type.value,
    contact_name: form.elements.contact_name.value,
    phone: form.elements.phone.value,
    email: form.elements.email.value,
    address: form.elements.address.value,
    website: form.elements.website.value,
    notes: form.elements.notes.value,
  };
  if (!String(payload.name || '').trim()) { if (error) error.textContent = 'Indiquez le nom de la société d’assurance.'; return; }
  const submit = $('#insuranceCompanySubmit');
  if (submit) submit.disabled = true;
  try {
    const editing = Boolean(state.editingCompanyId);
    await api(editing ? `/api/insurance/companies/${state.editingCompanyId}` : '/api/insurance/companies', {
      method: editing ? 'PUT' : 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
    $('#insuranceCompanyModal').close();
    await loadInsurance();
    showToast(editing ? 'Société d’assurance mise à jour.' : 'Société d’assurance ajoutée.');
  } catch (err) {
    if (error) error.textContent = err.message;
  } finally {
    if (submit) submit.disabled = false;
  }
}

async function deleteInsuranceCompany(companyId) {
  const item = (state.insuranceCompanies || []).find(entry => entry.id === Number(companyId));
  if (!item) return;
  if (!confirm(`Retirer « ${item.name} » de l’annuaire des sociétés d’assurance ? Les polices qui la référencent sont conservées.`)) return;
  try {
    await api(`/api/insurance/companies/${companyId}`, { method: 'DELETE' });
    await loadInsurance();
    showToast('Société retirée de l’annuaire.');
  } catch (error) {
    showToast(error.message, true);
  }
}

function handleInsuranceCompanyActions(event) {
  const edit = event.target.closest('[data-company-edit]');
  if (edit) {
    const item = (state.insuranceCompanies || []).find(entry => entry.id === Number(edit.dataset.companyEdit));
    if (item) openInsuranceCompany(item);
    return;
  }
  const remove = event.target.closest('[data-company-delete]');
  if (remove) deleteInsuranceCompany(Number(remove.dataset.companyDelete));
}

function policyCompanySelectHtml(selected = '', emptyLabel = 'Aucune') {
  return `<option value="">${escapeHtml(emptyLabel)}</option>` + (state.insuranceCompanies || []).map(company =>
    `<option value="${company.id}" ${String(selected) === String(company.id) ? 'selected' : ''}>${escapeHtml(company.name)}${company.company_type ? ` — ${escapeHtml(company.company_type)}` : ''}</option>`).join('');
}

function openInsurancePolicy(item = null) {
  const form = $('#insurancePolicyForm');
  if (!form) return;
  state.editingPolicyId = item?.id || null;
  form.reset();
  fillSelectOptions('#insurancePolicyTypeSelect', INSURANCE_POLICY_TYPE_OPTIONS);
  fillSelectOptions('#insuranceFrequencySelect', INSURANCE_FREQUENCY_OPTIONS);
  fillSelectOptions('#insuranceStatusSelect', INSURANCE_STATUS_OPTIONS);
  const categories = state.categories.expense || [];
  fillSelectOptions('#insurancePolicyCategorySelect', categories, 'Aucune nature liée');
  if (item?.category && !categories.includes(item.category)) {
    const select = $('#insurancePolicyCategorySelect');
    if (select) select.insertAdjacentHTML('beforeend', `<option value="${escapeHtml(item.category)}">${escapeHtml(item.category)}</option>`);
  }
  const memberSelect = $('#insurancePolicyMemberSelect');
  if (memberSelect) {
    memberSelect.innerHTML = '<option value="">Ménage (commun)</option>'
      + (state.members || []).filter(member => member.active)
        .map(member => `<option value="${member.id}">${escapeHtml(member.name)}</option>`).join('');
  }
  const insurerSelect = $('#insuranceInsurerSelect');
  if (insurerSelect) insurerSelect.innerHTML = policyCompanySelectHtml(item?.insurer_id || '', 'Aucun assureur choisi');
  const brokerSelect = $('#insuranceBrokerSelect');
  if (brokerSelect) brokerSelect.innerHTML = policyCompanySelectHtml(item?.broker_id || '', 'Aucun courtier / agence');
  if (item) {
    form.elements.label.value = item.label || '';
    form.elements.policy_type.value = item.policy_type || 'Autre';
    form.elements.policy_number.value = item.policy_number || '';
    form.elements.member_id.value = item.member_id ? String(item.member_id) : '';
    form.elements.holder_name.value = item.holder_name || '';
    form.elements.insurer_id.value = item.insurer_id ? String(item.insurer_id) : '';
    form.elements.broker_id.value = item.broker_id ? String(item.broker_id) : '';
    form.elements.premium.value = item.premium || '';
    form.elements.frequency.value = item.frequency || 'Mensuel';
    form.elements.payment_day.value = item.payment_day || 1;
    form.elements.status.value = item.status || 'Active';
    form.elements.start_date.value = item.start_date || '';
    form.elements.end_date.value = item.end_date || '';
    form.elements.category.value = item.category || '';
    form.elements.coverage.value = item.coverage || '';
    form.elements.notes.value = item.notes || '';
  } else {
    form.elements.policy_type.value = 'Habitation / Maison';
    form.elements.frequency.value = 'Mensuel';
    form.elements.payment_day.value = 1;
    form.elements.status.value = 'Active';
  }
  $('#insurancePolicyModalTitle').textContent = item ? 'Modifier la police' : 'Nouvelle police';
  $('#insurancePolicySubmit').textContent = item ? 'Enregistrer les modifications' : 'Ajouter la police';
  $('#insurancePolicyError').textContent = '';
  $('#insurancePolicyModal').showModal();
}

async function saveInsurancePolicy(event) {
  event.preventDefault();
  const form = event.currentTarget;
  const error = $('#insurancePolicyError');
  if (error) error.textContent = '';
  const payload = {
    label: form.elements.label.value,
    policy_type: form.elements.policy_type.value,
    policy_number: form.elements.policy_number.value,
    member_id: form.elements.member_id.value || null,
    holder_name: form.elements.holder_name.value,
    insurer_id: form.elements.insurer_id.value || null,
    broker_id: form.elements.broker_id.value || null,
    premium: form.elements.premium.value,
    frequency: form.elements.frequency.value,
    payment_day: form.elements.payment_day.value,
    status: form.elements.status.value,
    start_date: form.elements.start_date.value,
    end_date: form.elements.end_date.value,
    category: form.elements.category.value,
    coverage: form.elements.coverage.value,
    notes: form.elements.notes.value,
  };
  if (!String(payload.label || '').trim()) { if (error) error.textContent = 'Indiquez l’intitulé de la police.'; return; }
  const submit = $('#insurancePolicySubmit');
  if (submit) submit.disabled = true;
  try {
    const editing = Boolean(state.editingPolicyId);
    await api(editing ? `/api/insurance/policies/${state.editingPolicyId}` : '/api/insurance/policies', {
      method: editing ? 'PUT' : 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
    $('#insurancePolicyModal').close();
    await loadInsurance();
    showToast(editing ? 'Police mise à jour.' : 'Police ajoutée : le coût mensuel est calculé.');
  } catch (err) {
    if (error) error.textContent = err.message;
  } finally {
    if (submit) submit.disabled = false;
  }
}

async function deleteInsurancePolicy(policyId) {
  const item = (state.insurancePolicies || []).find(entry => entry.id === Number(policyId));
  if (!item) return;
  if (!confirm(`Supprimer la police « ${item.label} » et son historique ?`)) return;
  try {
    await api(`/api/insurance/policies/${policyId}`, { method: 'DELETE' });
    await loadInsurance();
    showToast('Police supprimée.');
  } catch (error) {
    showToast(error.message, true);
  }
}

function openInsuranceHistory(policyId, entry = null) {
  const form = $('#insuranceHistoryForm');
  if (!form) return;
  const policy = (state.insurancePolicies || []).find(item => item.id === Number(policyId));
  if (!policy) return;
  state.historyPolicyId = policy.id;
  state.editingHistoryId = entry?.id || null;
  form.reset();
  fillSelectOptions('#insuranceHistoryKindSelect', INSURANCE_HISTORY_OPTIONS);
  $('#insuranceHistoryModalTitle').textContent = entry ? 'Modifier l’évènement du contrat' : 'Nouvel évènement du contrat';
  $('#insuranceHistorySubtitle').textContent = policy.label;
  if (entry) {
    form.elements.date.value = entry.date || '';
    form.elements.event.value = entry.event || 'Avenant';
    form.elements.premium.value = entry.premium || '';
    form.elements.note.value = entry.note || '';
  } else {
    form.elements.date.value = new Date().toISOString().slice(0, 10);
    form.elements.event.value = policy.history && policy.history.length ? 'Renouvellement' : 'Souscription';
    form.elements.premium.value = policy.premium || '';
  }
  $('#insuranceHistorySubmit').textContent = entry ? 'Enregistrer les modifications' : 'Ajouter à l’historique';
  $('#insuranceHistoryError').textContent = '';
  $('#insuranceHistoryModal').showModal();
}

async function saveInsuranceHistory(event) {
  event.preventDefault();
  const form = event.currentTarget;
  const error = $('#insuranceHistoryError');
  if (error) error.textContent = '';
  const payload = {
    date: form.elements.date.value,
    event: form.elements.event.value,
    premium: form.elements.premium.value,
    note: form.elements.note.value,
  };
  if (!payload.date) { if (error) error.textContent = 'Indiquez la date de l’évènement.'; return; }
  const submit = $('#insuranceHistorySubmit');
  if (submit) submit.disabled = true;
  try {
    const editing = Boolean(state.editingHistoryId);
    if (editing) {
      await api(`/api/insurance/policy-history/${state.editingHistoryId}`, {
        method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload),
      });
    } else {
      await api(`/api/insurance/policies/${state.historyPolicyId}/history`, {
        method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload),
      });
    }
    $('#insuranceHistoryModal').close();
    await loadInsurance();
    showToast(editing ? 'Évènement du contrat mis à jour.' : 'Évènement ajouté à l’historique du contrat.');
  } catch (err) {
    if (error) error.textContent = err.message;
  } finally {
    if (submit) submit.disabled = false;
  }
}

async function deleteInsuranceHistory(historyId) {
  const policy = (state.insurancePolicies || []).find(item => (item.history || []).some(entry => entry.id === Number(historyId)));
  const entry = policy ? (policy.history || []).find(item => item.id === Number(historyId)) : null;
  if (!confirm(`Supprimer « ${entry ? entry.event : 'cet évènement'} » de l’historique du contrat ?`)) return;
  try {
    await api(`/api/insurance/policy-history/${historyId}`, { method: 'DELETE' });
    await loadInsurance();
    showToast('Évènement retiré de l’historique.');
  } catch (error) {
    showToast(error.message, true);
  }
}

function handleInsurancePolicyActions(event) {
  const edit = event.target.closest('[data-policy-edit]');
  if (edit) {
    const item = (state.insurancePolicies || []).find(entry => entry.id === Number(edit.dataset.policyEdit));
    if (item) openInsurancePolicy(item);
    return;
  }
  const remove = event.target.closest('[data-policy-delete]');
  if (remove) { deleteInsurancePolicy(Number(remove.dataset.policyDelete)); return; }
  const addHistory = event.target.closest('[data-policy-history-add]');
  if (addHistory) { openInsuranceHistory(Number(addHistory.dataset.policyHistoryAdd)); return; }
  const editHistory = event.target.closest('[data-insurance-history-edit]');
  if (editHistory) {
    const policy = (state.insurancePolicies || []).find(entry => entry.id === Number(editHistory.dataset.insurancePolicy));
    const entry = policy ? (policy.history || []).find(item => item.id === Number(editHistory.dataset.insuranceHistoryEdit)) : null;
    if (policy) openInsuranceHistory(policy.id, entry);
    return;
  }
  const removeHistory = event.target.closest('[data-insurance-history-delete]');
  if (removeHistory) deleteInsuranceHistory(Number(removeHistory.dataset.insuranceHistoryDelete));
}

function bindInsuranceEvents() {
  $('#openInsuranceCompany')?.addEventListener('click', () => openInsuranceCompany());
  $$('[data-new-insurance-company]').forEach(button => button.addEventListener('click', () => openInsuranceCompany()));
  $('#insuranceCompanyForm')?.addEventListener('submit', saveInsuranceCompany);
  $('#insuranceCompanyGrid')?.addEventListener('click', handleInsuranceCompanyActions);
  $('#openInsurancePolicy')?.addEventListener('click', () => openInsurancePolicy());
  $$('[data-new-insurance-policy]').forEach(button => button.addEventListener('click', () => openInsurancePolicy()));
  $('#insurancePolicyForm')?.addEventListener('submit', saveInsurancePolicy);
  $('#insurancePolicyGrid')?.addEventListener('click', handleInsurancePolicyActions);
  $('#insuranceSearch')?.addEventListener('input', event => { state.insuranceSearch = event.target.value; renderInsurancePolicies(); });
  $('#insuranceScopeFilter')?.addEventListener('change', event => { state.insuranceScope = event.target.value; renderInsurancePolicies(); });
  $('#insuranceTypeFilter')?.addEventListener('change', event => { state.insuranceType = event.target.value; renderInsurancePolicies(); });
  $('#insuranceHistoryForm')?.addEventListener('submit', saveInsuranceHistory);
}

/* ==== Comparaison coûts théoriques / dépenses enregistrées ==== */

function spendNote(overview, preferred, label) {
  if (!overview) return '';
  const categories = overview.expense_categories || {};
  const matched = preferred.reduce((sum, key) => sum + Number(categories[key] || 0), 0);
  if (!matched) return '';
  const annual = Number(overview.annual_total || 0);
  return `Dépenses enregistrées dans ${preferred.join(' / ')} : ${money(matched)} sur ${overview.year}, contre ${money(annual)} de ${label} sur l’année.`;
}

function spendSplitHtml(overview, options = {}) {
  if (!overview) return '<p class="rental-empty-note">Aucune donnée de dépenses disponible.</p>';
  const preferred = options.preferred || [];
  const categories = overview.expense_categories || {};
  const entries = Object.entries(categories);
  const matched = preferred.reduce((sum, key) => sum + Number(categories[key] || 0), 0);
  const allExpenses = entries.reduce((sum, [, value]) => sum + Number(value || 0), 0);
  const theoreticalLabel = options.theoreticalLabel || 'Coût théorique';
  const facts = `<div class="spend-facts">
      <span class="spend-fact"><small>${escapeHtml(theoreticalLabel)} / MOIS</small><strong>${money(overview.monthly_total || 0)}</strong></span>
      <span class="spend-fact"><small>${escapeHtml(theoreticalLabel)} / AN</small><strong>${money(overview.annual_total || 0)}</strong></span>
      <span class="spend-fact"><small>DÉPENSES ENREGISTRÉES ${escapeHtml(String(overview.year || ''))}</small><strong>${money(matched || allExpenses)}</strong></span>
    </div>`;
  const note = options.note || '';
  const categoryList = entries.length
    ? `<ul class="spend-list">${entries.slice(0, 10).map(([name, amount]) => `<li class="${preferred.includes(name) ? 'is-linked' : ''}"><span>${escapeHtml(name)}</span><strong>${money(amount)}</strong></li>`).join('')}</ul>`
    : '<p class="rental-empty-note">Aucune dépense ventilée n’a encore été enregistrée pour cette année.</p>';
  const breakdown = (options.breakdown || []).length
    ? `<ul class="spend-list">${options.breakdown.map(row => `<li><span>${escapeHtml(row.label)}</span><strong>${money(row.monthly)}</strong><em>${Number(row.count || 0)}</em></li>`).join('')}</ul>`
    : '<p class="rental-empty-note">—</p>';
  const byMember = (options.byMember || []).length
    ? `<ul class="spend-list">${options.byMember.map(row => `<li><span>${escapeHtml(row.label)}</span><strong>${money(row.monthly)}</strong><em>${Number(row.count || 0)}</em></li>`).join('')}</ul>`
    : '<p class="rental-empty-note">—</p>';
  return `<div class="spend-block"><h3>${escapeHtml(options.title || 'Ce que vous payez')}</h3>${facts}${note ? `<p class="spend-note">${escapeHtml(note)}</p>` : ''}</div>
    <div class="spend-block"><h3>Dépenses de l’année par nature</h3>${categoryList}</div>
    <div class="spend-block"><h3>${escapeHtml(options.breakdownTitle || 'Répartition')}</h3>${breakdown}</div>
    <div class="spend-block"><h3>Par membre</h3>${byMember}</div>`;
}

/* ==== Loisirs & activités ==== */

const LEISURE_CATEGORY_OPTIONS = ['Sport', 'Arts', 'Cinéma', 'Danse', 'Activité extra-scolaire', 'Abonnement', 'Autre'];
const LEISURE_KIND_OPTIONS = ['Abonnement', 'Carte de fidélité', 'Cours', 'Stage', 'Entrée libre', 'Autre'];
const LEISURE_FREQUENCY_OPTIONS = ['Mensuel', 'Trimestriel', 'Semestriel', 'Annuel', 'Par séance', 'Unique'];
const LEISURE_STATUS_OPTIONS = ['Actif', 'En pause', 'Terminé', 'Résilié'];
const LEISURE_HISTORY_OPTIONS = ['Inscription', 'Renouvellement', 'Changement de formule', 'Changement de tarif', 'Interruption', 'Reprise', 'Fin', 'Autre'];
const LEISURE_STATUS_CLASS = { 'Actif': 'active', 'En pause': 'paused', 'Terminé': 'ended', 'Résilié': 'ended' };
const LEISURE_CATEGORY_ICON = { 'Sport': '⚽', 'Arts': '🎨', 'Cinéma': '🎬', 'Danse': '💃', 'Activité extra-scolaire': '🎒', 'Abonnement': '🎟', 'Autre': '✨' };

async function loadLeisures() {
  const year = state.year || new Date().getFullYear();
  const [items, overview] = await Promise.all([
    api('/api/leisures').catch(() => []),
    api(`/api/leisures/overview?year=${year}`).catch(() => null),
  ]);
  state.leisures = Array.isArray(items) ? items : [];
  state.leisureOverview = overview;
  renderLeisures();
}

function renderLeisures() {
  const items = state.leisures || [];
  const overview = state.leisureOverview || {};
  const active = items.filter(item => item.status === 'Actif');
  setText('leisureStatCount', String(items.length));
  setText('leisureStatCountSub', `${active.length} active${active.length === 1 ? '' : 's'}`);
  setText('leisureStatMonthly', money(overview.monthly_total != null ? overview.monthly_total : active.reduce((sum, item) => sum + Number(item.monthly_equivalent || 0), 0)));
  setText('leisureStatBudget', money(overview.budget_total != null ? overview.budget_total : active.reduce((sum, item) => sum + Number(item.budget || 0), 0)));
  const preferred = ['Loisirs', 'Activités'];
  const categories = overview.expense_categories || {};
  const matched = preferred.reduce((sum, key) => sum + Number(categories[key] || 0), 0);
  setText('leisureStatSpent', money(matched));
  setText('leisureStatSpentSub', 'Loisirs & Activités');
  const badge = $('#leisureCount');
  if (badge) badge.textContent = `${items.length} ACTIVITÉ${items.length === 1 ? '' : 'S'}`;
  renderLeisureFilters();
  renderLeisureCards();
  renderLeisureSpend();
}

function renderLeisureFilters() {
  const items = state.leisures || [];
  const members = state.members || [];
  const scopeSelect = $('#leisureScopeFilter');
  if (scopeSelect) {
    const current = state.leisureScope || 'all';
    scopeSelect.innerHTML = `<option value="all">Tous les périmètres</option><option value="household">Ménage (commun)</option>`
      + members.map(member => `<option value="${member.id}">${escapeHtml(member.name)}</option>`).join('');
    if ([...scopeSelect.options].some(option => option.value === String(current))) scopeSelect.value = String(current);
    else state.leisureScope = 'all';
  }
  const categorySelect = $('#leisureCategoryFilter');
  if (categorySelect && !categorySelect.dataset.filled) {
    const used = [...new Set(items.map(item => item.category).filter(Boolean))];
    fillSelectOptions('#leisureCategoryFilter', used.length ? used : LEISURE_CATEGORY_OPTIONS, 'Toutes les catégories');
    categorySelect.dataset.filled = '1';
  }
  if (categorySelect) categorySelect.value = state.leisureCategory || '';
  const search = $('#leisureSearch');
  if (search && search.value !== (state.leisureSearch || '')) search.value = state.leisureSearch || '';
}

function leisureFilteredItems() {
  let items = state.leisures || [];
  const term = (state.leisureSearch || '').trim().toLowerCase();
  if (state.leisureScope === 'household') items = items.filter(item => !item.member_id);
  else if (state.leisureScope && state.leisureScope !== 'all') items = items.filter(item => String(item.member_id) === String(state.leisureScope));
  if (state.leisureCategory) items = items.filter(item => item.category === state.leisureCategory);
  if (term) {
    items = items.filter(item => [item.label, item.provider, item.place, item.address, item.member_name,
      item.notes, item.kind, item.category].some(value => String(value || '').toLowerCase().includes(term)));
  }
  return items;
}

function leisureHistoryHtml(item) {
  const history = Array.isArray(item.history) ? item.history : [];
  if (!history.length) return '<li class="policy-history-empty">Aucun évènement : ajoutez l’inscription, un renouvellement, un changement de tarif…</li>';
  return history.map(entry => `<li class="policy-history-item">
    <span class="policy-history-date">${entry.date ? fmtDate(entry.date) : '—'}</span>
    <strong>${escapeHtml(entry.event || 'Évènement')}</strong>
    ${Number(entry.amount || 0) > 0 ? `<em>${money(entry.amount)}</em>` : ''}
    ${entry.note ? `<small>${escapeHtml(entry.note)}</small>` : ''}
    <span class="policy-history-actions">
      <button type="button" class="row-edit" data-leisure-history-edit="${entry.id}" data-leisure-activity="${item.id}" aria-label="Modifier l’évènement" title="Modifier">✎</button>
      <button type="button" class="row-delete" data-leisure-history-delete="${entry.id}" aria-label="Supprimer l’évènement" title="Supprimer">×</button>
    </span>
  </li>`).join('');
}

function leisureCardHtml(item) {
  const statusClass = LEISURE_STATUS_CLASS[item.status] || 'ended';
  const scope = item.member_name ? item.member_name : 'Ménage';
  const links = [];
  if (item.phone) links.push(`<a href="tel:${escapeHtml(String(item.phone).replace(/\s+/g, ''))}">${escapeHtml(item.phone)}</a>`);
  if (item.website) {
    const href = /^https?:\/\//i.test(item.website) ? item.website : `https://${item.website}`;
    links.push(`<a href="${escapeHtml(href)}" target="_blank" rel="noopener">${escapeHtml(item.website)}</a>`);
  }
  const place = [item.place, item.address].filter(Boolean).map(escapeHtml).join(' · ');
  const dates = [item.start_date ? `Depuis le ${fmtDate(item.start_date)}` : '', item.end_date ? `jusqu’au ${fmtDate(item.end_date)}` : ''].filter(Boolean).join(' ');
  const budgetLine = Number(item.budget || 0) > 0
    ? `<span class="leisure-budget">Budget consacré : <strong>${money(item.budget)}</strong> / an${Number(item.annual_equivalent || 0) > 0 ? ` · coût annuel ${money(item.annual_equivalent)}` : ''}</span>`
    : '';
  return `<article class="leisure-card status-${statusClass}">
    <div class="policy-head">
      <span class="leisure-icon" aria-hidden="true">${LEISURE_CATEGORY_ICON[item.category] || '✨'}</span>
      <div class="policy-title">
        <strong>${escapeHtml(item.label)}</strong>
        <span class="policy-type">${escapeHtml(item.category || 'Autre')} · ${escapeHtml(item.kind || 'Abonnement')}</span>
        <div class="policy-badges">
          <em class="policy-badge status-${statusClass}">${escapeHtml(item.status || 'Actif')}</em>
          <em class="policy-badge scope">${escapeHtml(scope)}</em>
        </div>
      </div>
      <div class="policy-actions">
        <button type="button" class="row-edit" data-leisure-edit="${item.id}" aria-label="Modifier ${escapeHtml(item.label)}" title="Modifier">✎</button>
        <button type="button" class="row-delete" data-leisure-delete="${item.id}" aria-label="Supprimer ${escapeHtml(item.label)}" title="Supprimer">×</button>
      </div>
    </div>
    <div class="policy-figures">
      <span><small>COÛT</small><strong>${money(item.cost)}</strong><em>${escapeHtml(item.frequency || 'Mensuel')}</em></span>
      <span><small>ÉQUIVALENT / MOIS</small><strong>${money(item.monthly_equivalent)}</strong></span>
      <span><small>ÉQUIVALENT / AN</small><strong>${money(item.annual_equivalent)}</strong></span>
    </div>
    ${item.provider || place ? `<p class="policy-line">${[item.provider, place].filter(Boolean).map(escapeHtml).join(' · ')}</p>` : ''}
    ${links.length ? `<p class="practitioner-links">${links.join(' · ')}</p>` : ''}
    ${budgetLine}
    ${item.category_expense ? `<p class="policy-line"><span class="policy-linked-category">Nature liée : ${escapeHtml(item.category_expense)}</span></p>` : ''}
    ${dates ? `<p class="policy-line">${dates}</p>` : ''}
    ${item.notes ? `<p class="policy-notes">${escapeHtml(item.notes)}</p>` : ''}
    <div class="policy-history">
      <div class="policy-history-head"><strong>Historique de l’activité</strong><button type="button" class="small-add" data-leisure-history-add="${item.id}">+ Ajouter un évènement</button></div>
      <ul class="policy-history-list">${leisureHistoryHtml(item)}</ul>
    </div>
  </article>`;
}

function renderLeisureCards() {
  const all = state.leisures || [];
  const items = leisureFilteredItems();
  const grid = $('#leisureGrid');
  if (grid) {
    grid.innerHTML = items.length
      ? items.map(leisureCardHtml).join('')
      : (all.length ? '<p class="rental-no-result">Aucune activité ne correspond à ces filtres.</p>' : '');
  }
  const empty = $('#leisuresEmpty');
  if (empty) empty.hidden = all.length > 0;
  const note = $('#leisureToolbarNote');
  if (note) note.textContent = all.length ? `${items.length} activité${items.length === 1 ? '' : 's'} affichée${items.length === 1 ? '' : 's'} sur ${all.length}` : '';
}

function renderLeisureSpend() {
  const container = $('#leisureSpendGrid');
  if (!container) return;
  const overview = state.leisureOverview;
  const year = state.year || (overview && overview.year) || '';
  setText('leisureSpendBadge', String(year || 'ANNÉE'));
  const preferred = ['Loisirs', 'Activités'];
  container.innerHTML = spendSplitHtml(overview, {
    preferred,
    title: 'Coûts actifs & dépenses enregistrées',
    theoreticalLabel: 'Coût théorique',
    note: spendNote(overview, preferred, 'coûts théoriques'),
    breakdown: (overview && overview.by_category) || [],
    breakdownTitle: 'Par catégorie d’activité',
    byMember: (overview && overview.by_member) || [],
  });
}

function openLeisure(item = null) {
  const form = $('#leisureForm');
  if (!form) return;
  state.editingLeisureId = item?.id || null;
  form.reset();
  fillSelectOptions('#leisureCategorySelect', LEISURE_CATEGORY_OPTIONS);
  fillSelectOptions('#leisureKindSelect', LEISURE_KIND_OPTIONS);
  fillSelectOptions('#leisureFrequencySelect', LEISURE_FREQUENCY_OPTIONS);
  fillSelectOptions('#leisureStatusSelect', LEISURE_STATUS_OPTIONS);
  const categories = state.categories.expense || [];
  fillSelectOptions('#leisureCategoryExpenseSelect', categories, 'Aucune nature liée');
  if (item?.category_expense && !categories.includes(item.category_expense)) {
    const select = $('#leisureCategoryExpenseSelect');
    if (select) select.insertAdjacentHTML('beforeend', `<option value="${escapeHtml(item.category_expense)}">${escapeHtml(item.category_expense)}</option>`);
  }
  const memberSelect = $('#leisureMemberSelect');
  if (memberSelect) {
    memberSelect.innerHTML = '<option value="">Ménage (commun)</option>'
      + (state.members || []).filter(member => member.active)
        .map(member => `<option value="${member.id}">${escapeHtml(member.name)}</option>`).join('');
  }
  if (item) {
    form.elements.label.value = item.label || '';
    form.elements.category.value = item.category || 'Autre';
    form.elements.kind.value = item.kind || 'Abonnement';
    form.elements.member_id.value = item.member_id ? String(item.member_id) : '';
    form.elements.provider.value = item.provider || '';
    form.elements.place.value = item.place || '';
    form.elements.address.value = item.address || '';
    form.elements.phone.value = item.phone || '';
    form.elements.website.value = item.website || '';
    form.elements.cost.value = item.cost || '';
    form.elements.frequency.value = item.frequency || 'Mensuel';
    form.elements.budget.value = item.budget || '';
    form.elements.category_expense.value = item.category_expense || '';
    form.elements.status.value = item.status || 'Actif';
    form.elements.start_date.value = item.start_date || '';
    form.elements.end_date.value = item.end_date || '';
    form.elements.notes.value = item.notes || '';
  } else {
    form.elements.kind.value = 'Abonnement';
    form.elements.frequency.value = 'Mensuel';
    form.elements.status.value = 'Actif';
  }
  $('#leisureModalTitle').textContent = item ? 'Modifier l’activité' : 'Nouvelle activité';
  $('#leisureSubmit').textContent = item ? 'Enregistrer les modifications' : 'Ajouter l’activité';
  $('#leisureError').textContent = '';
  $('#leisureModal').showModal();
}

async function saveLeisure(event) {
  event.preventDefault();
  const form = event.currentTarget;
  const error = $('#leisureError');
  if (error) error.textContent = '';
  const payload = {
    label: form.elements.label.value,
    category: form.elements.category.value,
    kind: form.elements.kind.value,
    member_id: form.elements.member_id.value || null,
    provider: form.elements.provider.value,
    place: form.elements.place.value,
    address: form.elements.address.value,
    phone: form.elements.phone.value,
    website: form.elements.website.value,
    cost: form.elements.cost.value,
    frequency: form.elements.frequency.value,
    budget: form.elements.budget.value,
    category_expense: form.elements.category_expense.value,
    status: form.elements.status.value,
    start_date: form.elements.start_date.value,
    end_date: form.elements.end_date.value,
    notes: form.elements.notes.value,
  };
  if (!String(payload.label || '').trim()) { if (error) error.textContent = 'Indiquez l’intitulé de l’activité.'; return; }
  const submit = $('#leisureSubmit');
  if (submit) submit.disabled = true;
  try {
    const editing = Boolean(state.editingLeisureId);
    await api(editing ? `/api/leisures/${state.editingLeisureId}` : '/api/leisures', {
      method: editing ? 'PUT' : 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
    $('#leisureModal').close();
    await loadLeisures();
    showToast(editing ? 'Activité mise à jour.' : 'Activité ajoutée avec son coût mensuel.');
  } catch (err) {
    if (error) error.textContent = err.message;
  } finally {
    if (submit) submit.disabled = false;
  }
}

async function deleteLeisure(activityId) {
  const item = (state.leisures || []).find(entry => entry.id === Number(activityId));
  if (!item) return;
  if (!confirm(`Supprimer l’activité « ${item.label} » et son historique ?`)) return;
  try {
    await api(`/api/leisures/${activityId}`, { method: 'DELETE' });
    await loadLeisures();
    showToast('Activité supprimée.');
  } catch (error) {
    showToast(error.message, true);
  }
}

function openLeisureHistory(activityId, entry = null) {
  const form = $('#leisureHistoryForm');
  if (!form) return;
  const activity = (state.leisures || []).find(item => item.id === Number(activityId));
  if (!activity) return;
  state.historyLeisureId = activity.id;
  state.editingLeisureHistoryId = entry?.id || null;
  form.reset();
  fillSelectOptions('#leisureHistoryKindSelect', LEISURE_HISTORY_OPTIONS);
  $('#leisureHistoryModalTitle').textContent = entry ? 'Modifier l’évènement de l’activité' : 'Nouvel évènement de l’activité';
  $('#leisureHistorySubtitle').textContent = activity.label;
  if (entry) {
    form.elements.date.value = entry.date || '';
    form.elements.event.value = entry.event || 'Renouvellement';
    form.elements.amount.value = entry.amount || '';
    form.elements.note.value = entry.note || '';
  } else {
    form.elements.date.value = new Date().toISOString().slice(0, 10);
    form.elements.event.value = activity.history && activity.history.length ? 'Renouvellement' : 'Inscription';
    form.elements.amount.value = activity.cost || '';
  }
  $('#leisureHistorySubmit').textContent = entry ? 'Enregistrer les modifications' : 'Ajouter à l’historique';
  $('#leisureHistoryError').textContent = '';
  $('#leisureHistoryModal').showModal();
}

async function saveLeisureHistory(event) {
  event.preventDefault();
  const form = event.currentTarget;
  const error = $('#leisureHistoryError');
  if (error) error.textContent = '';
  const payload = {
    date: form.elements.date.value,
    event: form.elements.event.value,
    amount: form.elements.amount.value,
    note: form.elements.note.value,
  };
  if (!payload.date) { if (error) error.textContent = 'Indiquez la date de l’évènement.'; return; }
  const submit = $('#leisureHistorySubmit');
  if (submit) submit.disabled = true;
  try {
    const editing = Boolean(state.editingLeisureHistoryId);
    if (editing) {
      await api(`/api/leisure-history/${state.editingLeisureHistoryId}`, {
        method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload),
      });
    } else {
      await api(`/api/leisures/${state.historyLeisureId}/history`, {
        method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload),
      });
    }
    $('#leisureHistoryModal').close();
    await loadLeisures();
    showToast(editing ? 'Évènement de l’activité mis à jour.' : 'Évènement ajouté à l’historique de l’activité.');
  } catch (err) {
    if (error) error.textContent = err.message;
  } finally {
    if (submit) submit.disabled = false;
  }
}

async function deleteLeisureHistory(historyId) {
  const activity = (state.leisures || []).find(item => (item.history || []).some(entry => entry.id === Number(historyId)));
  const entry = activity ? (activity.history || []).find(item => item.id === Number(historyId)) : null;
  if (!confirm(`Supprimer « ${entry ? entry.event : 'cet évènement'} » de l’historique de l’activité ?`)) return;
  try {
    await api(`/api/leisure-history/${historyId}`, { method: 'DELETE' });
    await loadLeisures();
    showToast('Évènement retiré de l’historique.');
  } catch (error) {
    showToast(error.message, true);
  }
}

function handleLeisureActions(event) {
  const edit = event.target.closest('[data-leisure-edit]');
  if (edit) {
    const item = (state.leisures || []).find(entry => entry.id === Number(edit.dataset.leisureEdit));
    if (item) openLeisure(item);
    return;
  }
  const remove = event.target.closest('[data-leisure-delete]');
  if (remove) { deleteLeisure(Number(remove.dataset.leisureDelete)); return; }
  const addHistory = event.target.closest('[data-leisure-history-add]');
  if (addHistory) { openLeisureHistory(Number(addHistory.dataset.leisureHistoryAdd)); return; }
  const editHistory = event.target.closest('[data-leisure-history-edit]');
  if (editHistory) {
    const activity = (state.leisures || []).find(entry => entry.id === Number(editHistory.dataset.leisureActivity));
    const entry = activity ? (activity.history || []).find(item => item.id === Number(editHistory.dataset.leisureHistoryEdit)) : null;
    if (activity) openLeisureHistory(activity.id, entry);
    return;
  }
  const removeHistory = event.target.closest('[data-leisure-history-delete]');
  if (removeHistory) deleteLeisureHistory(Number(removeHistory.dataset.leisureHistoryDelete));
}

function bindLeisureEvents() {
  $('#openLeisure')?.addEventListener('click', () => openLeisure());
  $$('[data-new-leisure]').forEach(button => button.addEventListener('click', () => openLeisure()));
  $('#leisureForm')?.addEventListener('submit', saveLeisure);
  $('#leisureGrid')?.addEventListener('click', handleLeisureActions);
  $('#leisureSearch')?.addEventListener('input', event => { state.leisureSearch = event.target.value; renderLeisureCards(); });
  $('#leisureScopeFilter')?.addEventListener('change', event => { state.leisureScope = event.target.value; renderLeisureCards(); });
  $('#leisureCategoryFilter')?.addEventListener('change', event => { state.leisureCategory = event.target.value; renderLeisureCards(); });
  $('#leisureHistoryForm')?.addEventListener('submit', saveLeisureHistory);
}


/* ==== Assistant budget : avis & conseil ==== */

function adviceTrendHtml(item) {
  const change = item.expense_change;
  let changeHtml = '<span class="advice-trend-change neutral">—</span>';
  if (change !== null && change !== undefined) {
    const tone = change < 0 ? 'good' : (change >= 15 ? 'watch' : 'neutral');
    const arrow = change > 0 ? '▲' : '▼';
    changeHtml = `<span class="advice-trend-change ${tone}">${arrow} ${numberFmt(Math.abs(change), 1)} %</span>`;
  }
  return `<div class="advice-trend">
    <span class="advice-trend-label">${escapeHtml(item.label)}</span>
    <span class="advice-trend-values"><small>${money(item.ref_expense)}</small><span aria-hidden="true">→</span><strong>${money(item.expense)}</strong></span>
    ${changeHtml}
  </div>`;
}

function adviceItemHtml(item, index) {
  const tone = ['positive', 'watch', 'info'].includes(item.tone) ? item.tone : 'info';
  const mark = tone === 'positive' ? '✓' : (tone === 'watch' ? '!' : 'i');
  return `<article class="advice-item tone-${tone}${index === 0 ? ' is-lead' : ''}">
    <span class="advice-item-mark" aria-hidden="true">${mark}</span>
    <div><strong>${escapeHtml(item.title)}</strong><span>${escapeHtml(item.detail)}</span></div>
  </article>`;
}

function renderAdviceAnnual(annual) {
  const container = $('#adviceAnnual');
  if (!container) return;
  if (!annual) { container.hidden = true; container.innerHTML = ''; return; }
  container.hidden = false;
  const months = annual.month_balances || [];
  const max = Math.max(1, ...months.map(item => Math.abs(Number(item.balance || 0))));
  const bars = months.map(item => {
    const value = Number(item.balance || 0);
    const height = item.operations ? Math.max(6, Math.min(100, Math.abs(value) / max * 100)) : 2;
    const cls = value < 0 ? 'negative' : (item.operations ? 'positive' : 'empty');
    return `<span class="advice-month ${cls}" title="${escapeHtml(item.label)} · solde ${money(value)}"><i style="height:${height}%"></i></span>`;
  }).join('');
  const difficult = annual.difficult_months || [];
  const difficultHtml = difficult.length
    ? `<ul class="advice-list">${difficult.map(item => `<li><span>${escapeHtml(item.label)}</span><strong>−${money(item.gap)}</strong></li>`).join('')}</ul>`
      + `<p class="advice-list-foot">Écart cumulé : <strong>${money(annual.difficult_total || 0)}</strong></p>`
    : '<p class="advice-empty-note">Aucun mois où les dépenses dépassent les entrées.</p>';
  const categories = annual.top_categories || [];
  const categoriesHtml = categories.length
    ? `<ul class="advice-list">${categories.map(item => `<li><span>${escapeHtml(item.category)}</span><strong>${money(item.amount)}</strong><em>${numberFmt(item.share, 1)} %</em></li>`).join('')}</ul>`
    : '<p class="advice-empty-note">Aucune dépense ventilée sur l’année.</p>';
  const missing = [];
  const missingMonths = annual.months_missing || [];
  if (missingMonths.length) missing.push(`${missingMonths.length} mois sans opération (${missingMonths.slice(0, 4).map(escapeHtml).join(', ')}${missingMonths.length > 4 ? '…' : ''})`);
  if (Number(annual.unclassified_count || 0) > 0) missing.push(`${annual.unclassified_count} ventilation(s) « À classer » pour ${money(annual.unclassified_total || 0)}`);
  if (Number(annual.pending_count || 0) > 0) missing.push(`${annual.pending_count} opération(s) en attente de validation`);
  const missingHtml = missing.length
    ? `<ul class="advice-list advice-list-plain">${missing.map(item => `<li><span>${item}</span></li>`).join('')}</ul>`
    : '<p class="advice-empty-note">Le suivi est complet : chaque mois renseigné a ses opérations et chaque dépense a sa nature.</p>';
  const best = annual.best_month;
  const worst = annual.worst_month;
  container.innerHTML = `<div class="advice-annual-head"><h3>Statistiques de l’année</h3><span>${annual.months_tracked} mois renseigné${annual.months_tracked === 1 ? '' : 's'}</span></div>
    <div class="advice-figures">
      <span><small>RECETTES / MOIS</small><strong>${money(annual.average_income)}</strong></span>
      <span><small>DÉPENSES / MOIS</small><strong>${money(annual.average_expense)}</strong></span>
      <span><small>SOLDE MOYEN</small><strong>${money(annual.average_balance)}</strong></span>
      <span><small>MOIS LE PLUS CONFORTABLE</small><strong>${best ? escapeHtml(best.label) : '—'}</strong><em>${best ? money(best.balance) : ''}</em></span>
      <span><small>MOIS LE PLUS TENDU</small><strong>${worst ? escapeHtml(worst.label) : '—'}</strong><em>${worst ? money(worst.balance) : ''}</em></span>
    </div>
    <div class="advice-monthbars" aria-label="Solde mois par mois">${bars}</div>
    <div class="advice-annual-grid">
      <div><h4>Mois difficiles (dépenses &gt; entrées)</h4>${difficultHtml}</div>
      <div><h4>Principaux postes de dépenses</h4>${categoriesHtml}</div>
      <div><h4>Ce qui reste à compléter</h4>${missingHtml}</div>
    </div>`;
}

function renderAdvice(advice) {
  const panel = $('#advicePanel');
  if (!panel) return;
  if (!advice) { panel.hidden = true; return; }
  panel.hidden = false;
  const data = state.dashboard || {};
  const split = advice.split || {};
  const badge = $('#adviceBadge');
  if (badge) badge.textContent = data.period_badge || '';
  const observations = advice.observations || [];
  const headline = $('#adviceHeadline');
  if (headline) {
    headline.textContent = observations.length
      ? observations[0].title
      : 'Aucune lecture disponible pour cette période.';
  }
  const ratio = split.expense_ratio;
  const fill = $('#adviceSplitFill');
  if (fill) {
    const width = ratio === null || ratio === undefined ? 0 : Math.max(0, Math.min(100, Number(ratio)));
    fill.style.width = `${width}%`;
    fill.classList.toggle('over', ratio !== null && ratio !== undefined && Number(ratio) > 100);
  }
  const incomeEl = $('#adviceIncome');
  if (incomeEl) incomeEl.textContent = money(split.income || 0);
  const expenseEl = $('#adviceExpense');
  if (expenseEl) expenseEl.textContent = money(split.expense || 0);
  const remainderEl = $('#adviceRemainder');
  if (remainderEl) {
    remainderEl.textContent = money(split.remainder || 0);
    remainderEl.classList.toggle('negative', Number(split.remainder || 0) < 0);
  }
  const ratioEl = $('#adviceRatio');
  if (ratioEl) ratioEl.textContent = ratio === null || ratio === undefined ? '—' : `${numberFmt(ratio, 1)} %`;
  const trends = $('#adviceTrends');
  if (trends) trends.innerHTML = (advice.trends || []).map(adviceTrendHtml).join('');
  const list = $('#adviceObservations');
  if (list) list.innerHTML = observations.map(adviceItemHtml).join('');
  renderAdviceAnnual(advice.annual || null);
}

/* ==== Alertes système (calculées, jamais stockées) ==== */

async function loadAlerts() {
  try {
    const data = await api('/api/alerts');
    state.alerts = Array.isArray(data.alerts) ? data.alerts : [];
    state.alertsCounts = data.counts || {};
    state.alertsUnseen = data.unseen_count ?? state.alerts.length;
    state.alertsHidden = data.hidden_count || 0;
  } catch (error) {
    state.alerts = [];
    state.alertsCounts = {};
    state.alertsUnseen = 0;
    state.alertsHidden = 0;
  }
  renderAlerts();
}

function alertItemHtml(item) {
  const gravity = ['urgent', 'attention', 'info'].includes(item.gravite) ? item.gravite : 'info';
  const mark = gravity === 'urgent' ? '!' : (gravity === 'attention' ? '▲' : 'i');
  return `<article class="alert-item gravity-${gravity}${item.seen ? ' is-seen' : '' }">
    <span class="alert-mark" aria-hidden="true">${mark}</span>
    <div class="alert-body">
      <div class="alert-head"><strong>${escapeHtml(item.title)}</strong><em>${escapeHtml(item.type_label || '')}</em></div>
      <p>${escapeHtml(item.message)}</p>
      <button type="button" class="text-action alert-go" data-alert-view="${escapeHtml(item.view || 'overview')}">${escapeHtml(item.action || 'Ouvrir')} <span aria-hidden="true">→</span></button>
      <div class="alert-memory-actions">
        <button type="button" data-alert-memory="seen" data-alert-key="${escapeHtml(item.id)}" data-alert-fingerprint="${escapeHtml(item.fingerprint || '')}">Vu</button>
        <button type="button" data-alert-memory="snoozed" data-alert-key="${escapeHtml(item.id)}" data-alert-fingerprint="${escapeHtml(item.fingerprint || '')}">Reporter</button>
        <button type="button" data-alert-memory="dismissed" data-alert-key="${escapeHtml(item.id)}" data-alert-fingerprint="${escapeHtml(item.fingerprint || '')}">Écarter</button>
      </div>
    </div>
  </article>`;
}

function renderAlerts() {
  const alerts = state.alerts || [];
  const badge = $('#alertsBadge');
  if (badge) {
    const unseen = state.alertsUnseen ?? alerts.length;
    badge.hidden = unseen === 0;
    badge.textContent = unseen > 99 ? '99+' : String(unseen);
    badge.classList.toggle('is-urgent', Boolean(state.alertsCounts && state.alertsCounts.urgent));
  }
  const bell = $('#alertsBell');
  if (bell) {
    bell.classList.toggle('has-alerts', alerts.length > 0);
    bell.title = alerts.length
      ? `${alerts.length} alerte${alerts.length === 1 ? '' : 's'} système`
      : 'Aucune alerte système';
  }
  const list = $('#alertsList');
  if (list) list.innerHTML = alerts.map(alertItemHtml).join('');
  const empty = $('#alertsEmpty');
  if (empty) empty.hidden = alerts.length > 0;
}

/* ==== Panneaux de la barre supérieure (alertes, boîte à outils) ==== */

function closeTopPanels(except = null) {
  ['alertsPanel', 'toolboxPanel'].forEach(id => {
    const panel = document.getElementById(id);
    if (panel && id !== except) panel.hidden = true;
  });
  ['alertsBell', 'toolboxButton'].forEach(id => {
    const button = document.getElementById(id);
    if (button) button.setAttribute('aria-expanded', 'false');
  });
}

function toggleTopPanel(panelId, buttonId) {
  const panel = document.getElementById(panelId);
  const button = document.getElementById(buttonId);
  if (!panel) return;
  const willOpen = panel.hidden;
  closeTopPanels(willOpen ? panelId : null);
  panel.hidden = !willOpen;
  if (button) button.setAttribute('aria-expanded', willOpen ? 'true' : 'false');
  if (willOpen && panelId === 'alertsPanel') loadAlerts();
}

function bindTopToolsEvents() {
  $('#alertsBell')?.addEventListener('click', event => { event.stopPropagation(); toggleTopPanel('alertsPanel', 'alertsBell'); });
  $('#toolboxButton')?.addEventListener('click', event => { event.stopPropagation(); toggleTopPanel('toolboxPanel', 'toolboxButton'); });
  $('#alertsRefresh')?.addEventListener('click', () => {
    const refresh = $('#alertsRefresh');
    if (refresh) refresh.disabled = true;
    loadAlerts().finally(() => { if (refresh) refresh.disabled = false; });
  });
  $('#alertsList')?.addEventListener('click', async event => {
    const memoryButton = event.target.closest('[data-alert-memory]');
    if (memoryButton) {
      memoryButton.disabled = true;
      try {
        await api('/api/alerts/memory', {
          method: 'POST', headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            alert_key: memoryButton.dataset.alertKey,
            state: memoryButton.dataset.alertMemory,
            fingerprint: memoryButton.dataset.alertFingerprint,
          }),
        });
        await loadAlerts();
      } catch (error) {
        memoryButton.disabled = false;
        showToast(error.message, true);
      }
      return;
    }
    const target = event.target.closest('[data-alert-view]');
    if (!target) return;
    closeTopPanels();
    const view = target.dataset.alertView || 'overview';
    if (view.startsWith('module/')) {
      const [, moduleId, subroute] = view.split('/');
      showModuleView(moduleId, subroute || '', { push: true });
    } else {
      setView(view);
    }
  });
  $('#alertsCentreLink')?.addEventListener('click', () => {
    closeTopPanels();
    showModuleView('pilotage', 'alertes', { push: true });
  });
  document.addEventListener('click', event => {
    if (!event.target.closest('.top-tool')) closeTopPanels();
  });
  document.addEventListener('keydown', event => {
    if (event.key === 'Escape') closeTopPanels();
  });
  // Boîte à outils : un clic sur un outil ouvre sa fenêtre flottante.
  $('#toolboxPanel')?.addEventListener('click', event => {
    const item = event.target.closest('[data-tool]');
    if (!item) return;
    closeTopPanels();
    openToolWindow(item.dataset.tool);
  });
}

/* ==== Boîte à outils (calculs dans le navigateur, sans réseau) ==== */

function copyToolText(text, status) {
  const done = () => { if (status) { status.textContent = '✓ Copié. Collez avec Ctrl+V.'; status.className = 'tool-status is-ok'; } };
  const fallback = () => {
    let ok = false;
    try {
      const helper = document.createElement('textarea');
      helper.value = text;
      helper.setAttribute('readonly', '');
      helper.style.position = 'fixed';
      helper.style.left = '-9999px';
      document.body.appendChild(helper);
      helper.select();
      ok = document.execCommand('copy');
      helper.remove();
    } catch (error) { ok = false; }
    if (ok) { done(); return; }
    if (status) { status.textContent = 'Le presse-papiers est bloqué par le navigateur (site en http). Sélectionnez le texte et copiez-le (Ctrl+C).'; status.className = 'tool-status is-warn'; }
  };
  if (navigator.clipboard && window.isSecureContext) {
    navigator.clipboard.writeText(text).then(done, fallback);
    return;
  }
  fallback();
}

function toolNumber(value, fallback = 0) {
  const text = String(value ?? '').trim().replace(',', '.');
  if (!text) return fallback;
  const number = Number(text);
  return Number.isFinite(number) ? number : fallback;
}

function toolEvaluateExpression(expression) {
  const tokens = String(expression || '')
    .replace(/×/g, '*').replace(/÷/g, '/').replace(/−/g, '-').replace(/,/g, '.')
    .match(/\d+(?:\.\d+)?|[+\-*/()]/g);
  if (!tokens || !tokens.length) return null;
  let index = 0;
  const parseExpression = () => {
    let value = parseTerm();
    while (index < tokens.length && (tokens[index] === '+' || tokens[index] === '-')) {
      const operator = tokens[index++];
      const right = parseTerm();
      value = operator === '+' ? value + right : value - right;
    }
    return value;
  };
  const parseTerm = () => {
    let value = parseFactor();
    while (index < tokens.length && (tokens[index] === '*' || tokens[index] === '/')) {
      const operator = tokens[index++];
      const right = parseFactor();
      if (operator === '/') {
        if (right === 0) throw new Error('division');
        value = value / right;
      } else {
        value = value * right;
      }
    }
    return value;
  };
  const parseFactor = () => {
    if (tokens[index] === '-') { index += 1; return -parseFactor(); }
    if (tokens[index] === '+') { index += 1; return parseFactor(); }
    if (tokens[index] === '(') {
      index += 1;
      const value = parseExpression();
      if (tokens[index] !== ')') throw new Error('parenthèse');
      index += 1;
      return value;
    }
    const token = tokens[index++];
    const number = Number(token);
    if (!Number.isFinite(number)) throw new Error('nombre');
    return number;
  };
  const result = parseExpression();
  if (index !== tokens.length) throw new Error('expression');
  if (!Number.isFinite(result)) throw new Error('résultat');
  return Math.round(result * 1e10) / 1e10;
}

function toolCalculatorHtml() {
  const keys = [
    ['C', 'soft'], ['(', 'soft'], [')', 'soft'], ['⌫', 'soft'],
    ['7', ''], ['8', ''], ['9', ''], ['÷', 'op'],
    ['4', ''], ['5', ''], ['6', ''], ['×', 'op'],
    ['1', ''], ['2', ''], ['3', ''], ['−', 'op'],
    ['0', ''], ['.', ''], ['=', 'eq'], ['+', 'op'],
  ];
  return `<input class="tool-input tool-calc-display" type="text" readonly data-calc-display placeholder="0" aria-label="Calcul en cours">
    <p class="tool-status" data-calc-status role="status"></p>
    <div class="tool-calc-grid">${keys.map(([key, kind]) => `<button type="button" class="tool-key ${kind ? 'tool-key-' + kind : ''}" data-calc-key="${escapeHtml(key)}">${escapeHtml(key)}</button>`).join('')}</div>
    <button type="button" class="button button-quiet tool-action" data-calc-copy>Copier le résultat</button>`;
}

function initToolCalculator(win) {
  const display = $('[data-calc-display]', win);
  const status = $('[data-calc-status]', win);
  const stateCalc = { expression: '', last: '' };
  const refresh = () => { if (display) display.value = stateCalc.expression; };
  const press = key => {
    if (key === 'C') { stateCalc.expression = ''; stateCalc.last = ''; if (status) status.textContent = ''; refresh(); return; }
    if (key === '⌫') { stateCalc.expression = stateCalc.expression.slice(0, -1); refresh(); return; }
    if (key === '=') {
      try {
        const result = toolEvaluateExpression(stateCalc.expression);
        if (result === null) return;
        stateCalc.last = String(result).replace('.', ',');
        stateCalc.expression = String(result).replace('.', ',');
        if (status) { status.textContent = `= ${stateCalc.last}`; status.className = 'tool-status is-ok'; }
        refresh();
      } catch (error) {
        if (status) {
          status.textContent = error && error.message === 'division'
            ? 'Division par zéro : résultat non défini.'
            : 'Calcul incomplet : vérifiez l’expression.';
          status.className = 'tool-status is-warn';
        }
      }
      return;
    }
    stateCalc.expression += key;
    refresh();
  };
  win.addEventListener('click', event => {
    const button = event.target.closest('[data-calc-key]');
    if (button) { press(button.dataset.calcKey); return; }
    if (event.target.closest('[data-calc-copy]')) {
      const value = stateCalc.last || stateCalc.expression;
      if (value) copyToolText(value, status);
    }
  });
  if (display) {
    display.addEventListener('keydown', event => {
      if (event.key === 'Enter') { event.preventDefault(); press('='); return; }
      if (event.key === 'Backspace') { event.preventDefault(); press('⌫'); return; }
      if (event.key === 'Escape') { event.preventDefault(); press('C'); return; }
      if ('0123456789.+-*/()'.includes(event.key)) { event.preventDefault(); press(event.key); }
    });
  }
  win.addEventListener('tool-focus', () => display?.focus());
}

function toolDatesHtml() {
  const today = new Date().toISOString().slice(0, 10);
  return `<div class="tool-block">
      <h4>Écart entre deux dates</h4>
      <label class="tool-row"><span>Date A</span><input type="date" data-dates-a value="${today}"></label>
      <label class="tool-row"><span>Date B</span><input type="date" data-dates-b value="${today}"></label>
      <p class="tool-result" data-dates-diff>—</p>
    </div>
    <div class="tool-block">
      <h4>Ajouter ou retirer des jours</h4>
      <label class="tool-row"><span>Date de départ</span><input type="date" data-dates-base value="${today}"></label>
      <label class="tool-row"><span>Nombre de jours (négatif pour retirer)</span><input type="number" step="1" data-dates-offset value="30"></label>
      <p class="tool-result" data-dates-result>—</p>
    </div>`;
}

function initToolDates(win) {
  const dateFrom = value => { const parsed = new Date(`${value}T12:00:00`); return Number.isNaN(parsed.getTime()) ? null : parsed; };
  const updateDiff = () => {
    const a = dateFrom($('[data-dates-a]', win)?.value);
    const b = dateFrom($('[data-dates-b]', win)?.value);
    const output = $('[data-dates-diff]', win);
    if (!output) return;
    if (!a || !b) { output.textContent = 'Choisissez les deux dates.'; return; }
    const days = Math.round((b - a) / 86400000);
    const absDays = Math.abs(days);
    const weeks = Math.floor(absDays / 7);
    let cursor = days >= 0 ? new Date(a) : new Date(b);
    const target = days >= 0 ? b : a;
    let months = 0;
    while (true) {
      const next = new Date(cursor);
      next.setMonth(next.getMonth() + 1);
      if (next > target) break;
      cursor = next;
      months += 1;
    }
    const restDays = Math.round((target - cursor) / 86400000);
    const parts = [`${absDays} jour${absDays === 1 ? '' : 's'}`];
    if (weeks >= 1) parts.push(`${weeks} semaine${weeks === 1 ? '' : 's'}${absDays % 7 ? ` + ${absDays % 7} jour${absDays % 7 === 1 ? '' : 's'}` : ''}`);
    if (months >= 1) parts.push(`${months} mois${restDays ? ` + ${restDays} jour${restDays === 1 ? '' : 's'}` : ''}`);
    output.textContent = parts.join(' · ') + (days < 0 ? ' (date B avant date A)' : '');
  };
  const updateShift = () => {
    const base = dateFrom($('[data-dates-base]', win)?.value);
    const offset = Math.trunc(toolNumber($('[data-dates-offset]', win)?.value, 0));
    const output = $('[data-dates-result]', win);
    if (!output) return;
    if (!base) { output.textContent = 'Choisissez une date de départ.'; return; }
    const result = new Date(base);
    result.setDate(result.getDate() + offset);
    const label = result.toLocaleDateString('fr-BE', { weekday: 'long', day: 'numeric', month: 'long', year: 'numeric' });
    output.textContent = `${label} (${offset >= 0 ? '+' : ''}${offset} jour${Math.abs(offset) === 1 ? '' : 's'})`;
  };
  win.addEventListener('input', event => {
    if (event.target.closest('[data-dates-diff], [data-dates-a], [data-dates-b]')) updateDiff();
    else updateShift();
  });
  updateDiff();
  updateShift();
}

function toolSavingsHtml() {
  return `<div class="tool-block">
      <label class="tool-row"><span>Objectif (€)</span><input type="number" step="0.01" min="0" data-savings-target value="10000"></label>
      <label class="tool-row"><span>Déjà épargné (€)</span><input type="number" step="0.01" min="0" data-savings-start value="0"></label>
      <label class="tool-row"><span>Versement mensuel (€)</span><input type="number" step="0.01" min="0" data-savings-monthly value="250"></label>
      <label class="tool-row"><span>Taux annuel (%, facultatif)</span><input type="number" step="0.01" min="0" data-savings-rate value="0"></label>
      <p class="tool-result" data-savings-result>—</p>
      <p class="tool-hint">Estimation indicative : les intérêts sont capitalisés chaque mois, sans frais ni fiscalité.</p>
    </div>`;
}

function initToolSavings(win) {
  const update = () => {
    const output = $('[data-savings-result]', win);
    if (!output) return;
    const target = toolNumber($('[data-savings-target]', win)?.value, 0);
    const start = toolNumber($('[data-savings-start]', win)?.value, 0);
    const monthly = toolNumber($('[data-savings-monthly]', win)?.value, 0);
    const rate = toolNumber($('[data-savings-rate]', win)?.value, 0) / 100 / 12;
    if (target <= 0) { output.textContent = 'Indiquez un objectif supérieur à 0 €.'; return; }
    if (start >= target) { output.textContent = 'Objectif déjà atteint avec le montant de départ.'; return; }
    if (monthly <= 0 && rate <= 0) { output.textContent = 'Avec un versement mensuel nul, l’objectif ne sera pas atteint.'; return; }
    let balance = start;
    let months = 0;
    while (balance < target && months < 1200) {
      balance = balance * (1 + rate) + monthly;
      months += 1;
    }
    const paid = start + monthly * months;
    const interest = Math.max(0, balance - paid);
    const years = Math.floor(months / 12);
    const restMonths = months % 12;
    const duration = [years ? `${years} an${years === 1 ? '' : 's'}` : '', restMonths ? `${restMonths} mois` : ''].filter(Boolean).join(' et ') || '0 mois';
    if (months >= 1200 && balance < target) { output.textContent = 'Objectif hors d’atteinte dans les 100 ans avec ces montants.'; return; }
    const reached = new Date();
    reached.setMonth(reached.getMonth() + months);
    const dateLabel = reached.toLocaleDateString('fr-BE', { month: 'long', year: 'numeric' });
    output.textContent = `Objectif atteint en ${duration} (vers ${dateLabel}). Versements : ${money(paid)}${interest > 0.005 ? ` · intérêts : ${money(interest)}` : ''}.`;
  };
  win.addEventListener('input', update);
  update();
}

function toolPercentHtml() {
  return `<div class="tool-block">
      <h4>Pourcentage d’un montant</h4>
      <div class="tool-inline">
        <label class="tool-row tool-row-compact"><span>Montant (€)</span><input type="number" step="0.01" data-pct-amount value="100"></label>
        <label class="tool-row tool-row-compact"><span>Pourcentage (%)</span><input type="number" step="0.01" data-pct-rate value="21"></label>
      </div>
      <p class="tool-result" data-pct-of-result>—</p>
    </div>
    <div class="tool-block">
      <h4>Part d’un montant dans un total</h4>
      <div class="tool-inline">
        <label class="tool-row tool-row-compact"><span>Montant (€)</span><input type="number" step="0.01" data-part-amount value="250"></label>
        <label class="tool-row tool-row-compact"><span>Total (€)</span><input type="number" step="0.01" data-part-total value="1000"></label>
      </div>
      <p class="tool-result" data-part-result>—</p>
    </div>
    <div class="tool-block">
      <h4>Règle de trois</h4>
      <div class="tool-inline">
        <label class="tool-row tool-row-compact"><span>Si A</span><input type="number" step="0.01" data-r3-a value="1"></label>
        <label class="tool-row tool-row-compact"><span>correspond à B</span><input type="number" step="0.01" data-r3-b value="12"></label>
        <label class="tool-row tool-row-compact"><span>alors C</span><input type="number" step="0.01" data-r3-c value="3"></label>
      </div>
      <p class="tool-result" data-r3-result>—</p>
    </div>`;
}

function initToolPercent(win) {
  const update = () => {
    const amount = toolNumber($('[data-pct-amount]', win)?.value, 0);
    const rate = toolNumber($('[data-pct-rate]', win)?.value, 0);
    const ofResult = $('[data-pct-of-result]', win);
    if (ofResult) ofResult.textContent = `${numberFmt(rate, 2)} % de ${money(amount)} = ${money(amount * rate / 100)}`;
    const part = toolNumber($('[data-part-amount]', win)?.value, 0);
    const total = toolNumber($('[data-part-total]', win)?.value, 0);
    const partResult = $('[data-part-result]', win);
    if (partResult) partResult.textContent = total > 0
      ? `${money(part)} représente ${numberFmt(part / total * 100, 2)} % de ${money(total)}`
      : 'Indiquez un total supérieur à 0 €.';
    const a = toolNumber($('[data-r3-a]', win)?.value, 0);
    const b = toolNumber($('[data-r3-b]', win)?.value, 0);
    const c = toolNumber($('[data-r3-c]', win)?.value, 0);
    const r3Result = $('[data-r3-result]', win);
    if (r3Result) r3Result.textContent = a !== 0
      ? `Si ${numberFmt(a, 2)} → ${numberFmt(b, 2)}, alors ${numberFmt(c, 2)} → ${numberFmt(b * c / a, 2)}`
      : '« Si A » doit être différent de 0.';
  };
  win.addEventListener('input', update);
  update();
}

function toolNotesHtml() {
  return `<div class="tool-block">
      <label class="tool-row tool-row-stack"><span>Bloc-note</span><textarea rows="9" maxlength="20000" data-notes-field placeholder="Ex. points à vérifier, questions au courtier, dépenses à contrôler…"></textarea></label>
      <p class="tool-status" data-notes-status role="status"></p>
      <p class="tool-hint">Le texte reste sur cet appareil (stockage du navigateur) : il n’est ni envoyé ni inclus dans la base.</p>
    </div>`;
}

function initToolNotes(win) {
  const field = $('[data-notes-field]', win);
  const status = $('[data-notes-status]', win);
  const key = 'gestimenage_notes_rapides';
  let timer = null;
  try { if (field) field.value = localStorage.getItem(key) || ''; } catch (error) { /* stockage indisponible */ }
  if (field) {
    field.addEventListener('input', () => {
      clearTimeout(timer);
      timer = setTimeout(() => {
        try {
          localStorage.setItem(key, field.value);
          if (status) { status.textContent = 'Enregistré sur cet appareil.'; status.className = 'tool-status is-ok'; }
        } catch (error) {
          if (status) { status.textContent = 'Enregistrement impossible sur cet appareil (navigation privée ?). Le texte reste affiché.'; status.className = 'tool-status is-warn'; }
        }
      }, 350);
    });
  }
}

const TOOL_WINDOW_DEFS = {
  calculator: { title: 'Calculatrice', html: toolCalculatorHtml, init: initToolCalculator },
  dates: { title: 'Calcul de dates', html: toolDatesHtml, init: initToolDates },
  savings: { title: 'Simulateur d’épargne', html: toolSavingsHtml, init: initToolSavings },
  percent: { title: 'Part & pourcentage', html: toolPercentHtml, init: initToolPercent },
  notes: { title: 'Notes rapides', html: toolNotesHtml, init: initToolNotes },
};

function clampToolWindow(win, left, top) {
  const width = win.offsetWidth || 320;
  const height = win.offsetHeight || 240;
  const maxLeft = Math.max(8, window.innerWidth - Math.min(width, 120) - 8);
  const maxTop = Math.max(8, window.innerHeight - 48);
  win.style.left = `${Math.min(Math.max(8, left), maxLeft)}px`;
  win.style.top = `${Math.min(Math.max(8, top), maxTop)}px`;
  void height;
}

function makeToolWindowDraggable(win) {
  const handle = $('[data-tool-drag]', win);
  if (!handle) return;
  let start = null;
  handle.addEventListener('pointerdown', event => {
    if (event.target.closest('button')) return;
    const rect = win.getBoundingClientRect();
    start = { x: event.clientX, y: event.clientY, left: rect.left, top: rect.top };
    handle.setPointerCapture?.(event.pointerId);
    win.classList.add('is-dragging');
    event.preventDefault();
  });
  handle.addEventListener('pointermove', event => {
    if (!start) return;
    clampToolWindow(win, start.left + (event.clientX - start.x), start.top + (event.clientY - start.y));
  });
  const stop = event => {
    if (!start) return;
    start = null;
    win.classList.remove('is-dragging');
    handle.releasePointerCapture?.(event.pointerId);
  };
  handle.addEventListener('pointerup', stop);
  handle.addEventListener('pointercancel', stop);
}

function openToolWindow(name) {
  const def = TOOL_WINDOW_DEFS[name];
  if (!def) return;
  const existing = document.querySelector(`.tool-window[data-tool-window="${name}"]`);
  if (existing) {
    existing.classList.remove('is-pulse');
    existing.classList.add('is-pulse');
    existing.dispatchEvent(new CustomEvent('tool-focus'));
    setTimeout(() => existing.classList.remove('is-pulse'), 600);
    return;
  }
  const container = $('#toolWindows');
  if (!container) return;
  const win = document.createElement('section');
  win.className = 'tool-window';
  win.dataset.toolWindow = name;
  win.setAttribute('role', 'dialog');
  win.setAttribute('aria-label', def.title);
  win.innerHTML = `<header class="tool-window-head" data-tool-drag><strong>${escapeHtml(def.title)}</strong><button type="button" class="tool-window-close" aria-label="Fermer ${escapeHtml(def.title)}">×</button></header><div class="tool-window-body">${def.html()}</div>`;
  container.appendChild(win);
  const cascade = (document.querySelectorAll('.tool-window').length - 1) % 5;
  const width = win.offsetWidth || 320;
  clampToolWindow(win, window.innerWidth - width - 24 - cascade * 22, 84 + cascade * 22);
  def.init(win);
  makeToolWindowDraggable(win);
  $('.tool-window-close', win)?.addEventListener('click', () => win.remove());
  win.addEventListener('keydown', event => {
    if (event.key === 'Escape') { event.stopPropagation(); win.remove(); }
  });
  win.dispatchEvent(new CustomEvent('tool-focus'));
  win.querySelector('input, textarea')?.focus({ preventScroll: true });
}

/* ==== Sauvegarde & restauration de la base (Paramètres) ==== */

function renderBackup(payload) {
  if (!payload) return;
  const settings = payload.settings || {};
  const badge = $('#backupBadge');
  const frequency = (payload.frequencies || []).find(item => item.key === settings.frequency);
  if (badge) {
    badge.textContent = !payload.enabled
      ? 'DÉMO'
      : (settings.auto ? `AUTO · ${(frequency?.label || 'Quotidienne').toUpperCase()}` : 'MANUELLE');
  }
  const auto = $('#backupAuto');
  if (auto) auto.checked = Boolean(settings.auto);
  const frequencySelect = $('#backupFrequency');
  if (frequencySelect) {
    const list = payload.frequencies || [];
    if (!frequencySelect.options.length) {
      frequencySelect.innerHTML = list.map(item => `<option value="${escapeHtml(item.key)}">${escapeHtml(item.label)}</option>`).join('');
    }
    frequencySelect.value = settings.frequency || 'daily';
  }
  const keep = $('#backupKeep');
  if (keep) {
    keep.min = String(payload.keep_min || 1);
    keep.max = String(payload.keep_max || 30);
    keep.value = String(settings.keep || 7);
  }
  const dirHint = $('#backupDirHint');
  if (dirHint) dirHint.textContent = payload.dir ? `Dossier des copies sur le serveur : ${payload.dir}` : '';
  const demoNote = $('#backupDemoNote');
  if (demoNote) demoNote.hidden = Boolean(payload.enabled);
  ['#saveBackupSettings', '#downloadBackup', '#createBackup', '#restoreBackupUpload'].forEach(selector => {
    const button = $(selector);
    if (button) button.disabled = !payload.enabled;
  });
  const fileInput = $('#restoreBackupFile');
  if (fileInput) fileInput.disabled = !payload.enabled;

  // Dernier résultat : dernière sauvegarde ou dernier échec, taille de la base, nombre de copies.
  const stateBox = $('#backupState');
  if (stateBox) {
    const info = payload.state || {};
    const parts = [];
    if (info.last_error) {
      parts.push(`Dernière sauvegarde en échec${info.last_error_at_label ? ` (${info.last_error_at_label})` : ''} : ${info.last_error}`);
    } else if (info.last_at) {
      const kind = info.last_kind === 'auto' ? 'automatique'
        : (info.last_kind === 'avant-restauration' ? 'avant restauration' : 'manuelle');
      parts.push(`Dernière sauvegarde ${kind} : ${info.last_at_label}.`);
    } else {
      parts.push('Aucune sauvegarde effectuée pour le moment.');
    }
    if (info.restored_at) {
      parts.push(`Dernière restauration : ${info.restored_at_label}${info.restored_from ? ` (${info.restored_from})` : ''}.`);
    }
    parts.push(`Base actuelle : ${payload.database_size_label} · copies sur le serveur : ${payload.count} (${payload.total_size_label}).`);
    if (payload.enabled && settings.auto) {
      parts.push(payload.auto_due
        ? 'Sauvegarde automatique due : elle sera créée au prochain passage (dans les cinq minutes).'
        : 'Sauvegarde automatique active.');
    }
    stateBox.textContent = parts.join(' ');
    stateBox.classList.toggle('is-error', Boolean(info.last_error));
  }

  // Liste des copies présentes sur le serveur.
  const list = $('#backupList');
  const countLabel = $('#backupListCount');
  if (countLabel) {
    countLabel.textContent = payload.count
      ? `${payload.count} copie${payload.count === 1 ? '' : 's'} · ${payload.total_size_label}`
      : '';
  }
  if (list) {
    const backups = payload.backups || [];
    if (!backups.length) {
      list.innerHTML = `<p class="backup-empty">${payload.enabled
        ? 'Aucune copie sur le serveur pour le moment. « Créer une copie sur le serveur » en dépose une immédiatement.'
        : 'Mode démo : la sauvegarde n’est pas disponible.'}</p>`;
    } else {
      list.innerHTML = backups.map(item => `<div class="backup-row">
        <div class="backup-row-main">
          <span class="backup-kind kind-${escapeHtml(item.kind || 'manual')}">${escapeHtml(item.kind_label || '')}</span>
          <div><strong>${escapeHtml(item.name)}</strong><small>${escapeHtml(item.created_label || '')} · ${escapeHtml(item.size_label || '')}</small></div>
        </div>
        <div class="backup-row-actions">
          <button type="button" class="text-action" data-backup-download="${escapeHtml(item.name)}">Télécharger</button>
          <button type="button" class="text-action" data-backup-restore="${escapeHtml(item.name)}">Restaurer</button>
          <button type="button" class="text-action danger" data-backup-delete="${escapeHtml(item.name)}">Supprimer</button>
        </div>
      </div>`).join('');
    }
  }
}

async function loadBackup() {
  try {
    const payload = await api('/api/backup');
    renderBackup(payload);
  } catch (error) {
    // La sauvegarde ne doit jamais empêcher l’affichage des Paramètres.
  }
}

async function saveBackupSettings() {
  const status = $('#backupSettingsStatus');
  if (status) status.textContent = 'Enregistrement…';
  try {
    await api('/api/settings', {
      method: 'PUT', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ backup: {
        auto: Boolean($('#backupAuto')?.checked),
        frequency: $('#backupFrequency')?.value || 'daily',
        keep: Number($('#backupKeep')?.value || 7),
      } }),
    });
    if (status) status.textContent = 'Automatisation enregistrée.';
    showToast('Sauvegarde automatique mise à jour.');
    await loadBackup();
    loadAlerts();
  } catch (error) {
    if (status) status.textContent = '';
    showToast(error.message, true);
  }
}

async function createBackupOnServer() {
  const status = $('#backupStatus');
  if (state.readOnly) { showToast(READONLY_MESSAGE, true); return; }
  if (status) status.textContent = 'Copie en cours…';
  try {
    const payload = await api('/api/backup', { method: 'POST' });
    renderBackup(payload);
    if (status) status.textContent = payload.created ? `Copie créée : ${payload.created.name}` : 'Copie créée.';
    showToast('Copie de la base créée sur le serveur.');
    loadAlerts();
  } catch (error) {
    if (status) status.textContent = '';
    showToast(error.message, true);
    await loadBackup();
  }
}

async function downloadBackupNow(name = '') {
  const status = $('#backupStatus');
  if (state.readOnly) { showToast(READONLY_MESSAGE, true); return; }
  const url = name ? `/api/backup/${encodeURIComponent(name)}/download` : '/api/backup/download';
  if (status) status.textContent = 'Préparation de la copie…';
  try {
    const response = await fetch(url, { headers: CSRF_TOKEN ? { 'X-Gesti-CSRF': CSRF_TOKEN } : {} });
    if (response.status === 401) { window.location.href = '/login'; return; }
    if (!response.ok) {
      const data = await response.json().catch(() => ({}));
      throw new Error(data.error || 'Le téléchargement de la copie a échoué.');
    }
    const blob = await response.blob();
    const disposition = response.headers.get('Content-Disposition') || '';
    const match = /filename\*?=(?:UTF-8'')?"?([^";]+)"?/i.exec(disposition);
    const fileName = match ? decodeURIComponent(match[1]) : (name || 'gestimenage.sqlite3');
    const objectUrl = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = objectUrl;
    link.download = fileName;
    document.body.appendChild(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(objectUrl), 4000);
    if (status) status.textContent = `Copie téléchargée : ${fileName}`;
    showToast('Copie de la base téléchargée sur ce poste.');
  } catch (error) {
    if (status) status.textContent = '';
    showToast(error.message, true);
  }
}

async function deleteBackupFile(name) {
  if (!name) return;
  if (!confirm(`Supprimer la copie « ${name} » ? La base actuelle n’est pas modifiée.`)) return;
  try {
    const payload = await api(`/api/backup/${encodeURIComponent(name)}`, { method: 'DELETE' });
    renderBackup(payload);
    showToast('Copie supprimée.');
  } catch (error) {
    showToast(error.message, true);
  }
}

async function restoreBackupFromServer(name) {
  if (!name) return;
  const question = `Restaurer la base depuis la copie « ${name} » ?\n\nToutes les données enregistrées après cette copie seront perdues. Une copie de sécurité de la base actuelle est créée juste avant.`;
  if (!confirm(question)) return;
  await runBackupRestore('/api/backup/restore', {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ name }),
  });
}

async function restoreBackupFromFile() {
  const input = $('#restoreBackupFile');
  const file = input?.files?.[0];
  if (!file) { showToast('Choisissez d’abord un fichier de sauvegarde (.sqlite3).', true); return; }
  const question = `Restaurer la base depuis le fichier « ${file.name} » ?\n\nToutes les données enregistrées après cette copie seront perdues. Une copie de sécurité de la base actuelle est créée juste avant.`;
  if (!confirm(question)) return;
  const body = new FormData();
  body.append('file', file);
  await runBackupRestore('/api/backup/restore', { method: 'POST', body });
}

async function runBackupRestore(url, options) {
  const status = $('#restoreBackupStatus');
  if (status) status.textContent = 'Restauration en cours…';
  try {
    const payload = await api(url, options);
    if (status) status.textContent = 'Base restaurée. Rechargement de l’application…';
    showToast('Base restaurée : l’application se recharge.');
    // La base a changé : un rechargement complet repart des données restaurées.
    setTimeout(() => window.location.reload(), 900);
    return payload;
  } catch (error) {
    if (status) status.textContent = '';
    showToast(error.message, true);
    return null;
  }
}

/* ==== Aide, nouveautés, support ==== */

function loadAide() {
  if (state.aide) { renderAide(); return; }
  api('/api/aide').then(data => { state.aide = data; renderAide(); })
    .catch(error => showToast(error.message, true));
}

function renderAide() {
  const toc = $('#aideToc');
  const content = $('#aideContent');
  const compteur = $('#aideCount');
  if (!toc || !content) return;
  const data = state.aide;
  if (!data || !data.disponible) {
    toc.innerHTML = '';
    content.innerHTML = `<p class="aide-empty">${escapeHtml((data && data.motif) || 'Le centre d’aide est indisponible.')}</p>`;
    return;
  }
  const requete = String(state.aideSearch || '').trim().toLowerCase();
  const sections = (data.sections || []).filter(section => !requete || section.texte.toLowerCase().includes(requete));
  if (compteur) compteur.textContent = requete ? `${sections.length} fiche${sections.length === 1 ? '' : 's'}` : `${(data.sections || []).length} fiches`;
  if (!sections.length) {
    toc.innerHTML = '';
    content.innerHTML = `<p class="aide-empty">Aucune fiche ne correspond à « ${escapeHtml(state.aideSearch)} ». Essayez un autre mot (jour pivot, sauvegarde, ticket…).</p>`;
    return;
  }
  const visibles = new Set(sections.map(section => section.id));
  toc.innerHTML = (data.groupes || []).map(groupe => {
    const items = (groupe.sections || []).filter(item => visibles.has(item.id));
    if (!items.length) return '';
    return `<div class="aide-toc-group"><strong>${escapeHtml(groupe.titre)}</strong>${items.map(item => `<button type="button" class="aide-toc-item" data-aide-section="${escapeHtml(item.id)}">${escapeHtml(item.titre)}</button>`).join('')}</div>`;
  }).join('');
  const courante = sections.find(section => section.id === state.aideSection) || sections[0];
  state.aideSection = courante.id;
  const autres = sections.filter(section => section.id !== courante.id);
  content.innerHTML = `${courante.html}${requete && autres.length ? `<div class="aide-autres"><h3>Autres fiches correspondantes</h3>${autres.map(section => `<button type="button" class="aide-toc-item" data-aide-section="${escapeHtml(section.id)}">${escapeHtml(section.titre)}</button>`).join('')}</div>` : ''}`;
  $$('#aideToc .aide-toc-item').forEach(bouton => bouton.classList.toggle('is-active', bouton.dataset.aideSection === courante.id));
}

function loadNouveautes() {
  if (state.nouveautes) { renderNouveautes(); return; }
  api('/api/nouveautes').then(data => { state.nouveautes = data; renderNouveautes(); })
    .catch(error => showToast(error.message, true));
}

function renderNouveautes() {
  const box = $('#nouveautesList');
  if (!box) return;
  const data = state.nouveautes;
  const badge = $('#nouveautesBadge');
  if (!data || !data.disponible) {
    box.innerHTML = `<p class="aide-empty">${escapeHtml((data && data.motif) || 'Journal des versions indisponible.')}</p>`;
    return;
  }
  if (badge) badge.textContent = `v${data.version_actuelle || ''}`;
  const titres = { nouveautes: 'Nouveautés', ameliorations: 'Améliorations', correctifs: 'Correctifs' };
  box.innerHTML = (data.mises_a_jour || []).map(version => `<article class="nouveaute-card">
      <header>
        <div class="nouveaute-tags"><span class="nouveaute-version">v${escapeHtml(version.version)}</span><span class="nouveaute-type type-${escapeHtml(version.type)}">${escapeHtml(version.type_libelle)}</span></div>
        <span class="nouveaute-date">${escapeHtml(version.date)}${version.anciennete ? ' · ' + escapeHtml(version.anciennete) : ''}</span>
      </header>
      <h2>${escapeHtml(version.titre)}</h2>
      <p>${escapeHtml(version.resume)}</p>
      ${['nouveautes', 'ameliorations', 'correctifs'].filter(cle => (version.sections && version.sections[cle] || []).length).map(cle => `<h3>${titres[cle]}</h3><ul>${version.sections[cle].map(item => `<li>${escapeHtml(item)}</li>`).join('')}</ul>`).join('')}
    </article>`).join('');
}

async function loadSupport() {
  try {
    const data = await api('/api/support/tickets');
    state.support = data;
    state.supportMeta = data.meta || {};
    renderSupportList();
    if (state.supportTicketId) { await openSupportTicket(state.supportTicketId); return; }
    if (state.supportNew) { renderSupportForm(); return; }
    const main = $('#supportMain');
    if (main) main.innerHTML = '<p class="aide-empty">Choisissez un ticket dans la liste, ou créez-en un nouveau pour échanger avec l’éditeur.</p>';
  } catch (error) {
    const liste = $('#supportList');
    const main = $('#supportMain');
    if (liste) liste.innerHTML = '';
    if (main) main.innerHTML = `<p class="aide-empty">${escapeHtml(error.message || 'Le support est indisponible.')}</p>`;
  }
}

function renderSupportList() {
  const liste = $('#supportList');
  if (!liste) return;
  const tickets = (state.support && state.support.tickets) || [];
  const badge = $('#supportBadge');
  const nonLus = (state.support && state.support.non_lus) || 0;
  if (badge) { badge.hidden = !nonLus; badge.textContent = nonLus > 99 ? '99+' : String(nonLus); }
  liste.innerHTML = tickets.length
    ? tickets.map(ticket => `<button type="button" class="support-ticket ${ticket.id === state.supportTicketId ? 'is-active' : ''}" data-support-ticket="${ticket.id}">
        <span class="support-ticket-ref">${escapeHtml(ticket.reference)}</span>
        <strong>${escapeHtml(ticket.sujet)}</strong>
        <small>${escapeHtml(ticket.statut_libelle)} · ${escapeHtml(ticket.priorite_libelle)} · ${escapeHtml(String(ticket.maj_le || '').slice(0, 10))}</small>
      </button>`).join('')
    : '<p class="aide-empty">Aucun ticket pour le moment.</p>';
}

function renderSupportForm() {
  const main = $('#supportMain');
  const meta = state.supportMeta || {};
  if (!main) return;
  const options = (table) => Object.entries(table || {}).map(([cle, libelle]) => `<option value="${escapeHtml(cle)}">${escapeHtml(libelle)}</option>`).join('');
  main.innerHTML = `<h2>Nouveau ticket</h2>
    <form id="supportTicketForm" class="support-form" autocomplete="off">
      <label class="field field-wide"><span>Nature</span><select name="nature">${options(meta.natures)}</select></label>
      <label class="field field-wide"><span>Sujet</span><input name="sujet" maxlength="160" placeholder="En une phrase : ex. le solde de la Vue d’ensemble ne correspond pas" required></label>
      <label class="field field-wide"><span>Décrivez le problème</span><textarea name="description" rows="5" maxlength="6000" placeholder="Ce que vous faisiez, ce que vous attendiez, ce qui se passe à la place." required></textarea></label>
      <div class="form-grid">
        <label class="field"><span>Qui est touché ?</span><select name="impact">${options(meta.impacts)}</select></label>
        <label class="field"><span>Pouvez-vous faire autrement ?</span><select name="urgence">${options(meta.urgences)}</select></label>
      </div>
      <div class="settings-actions">
        <button type="submit" class="button button-primary">Envoyer le ticket</button>
        <button type="button" class="button button-quiet" id="supportFormCancel">Annuler</button>
        <span class="settings-status" id="supportFormStatus" role="status"></span>
      </div>
    </form>`;
}

function renderSupportDetail() {
  const main = $('#supportMain');
  const ticket = state.supportTicket;
  const meta = state.supportMeta || {};
  if (!main || !ticket) return;
  const statuts = meta.statuts || {};
  const transitions = (meta.transitions_client || {})[ticket.statut] || [];
  const messages = (ticket.messages || []).map(message => `<div class="support-msg ${message.role === 'support' ? 'is-editor' : 'is-me'}">
      <small>${escapeHtml(message.auteur)} · ${escapeHtml(message.role === 'support' ? 'éditeur' : 'vous')} · ${escapeHtml(String(message.cree_le || '').slice(0, 16))}</small>
      <p>${escapeHtml(message.texte)}</p>
    </div>`).join('');
  main.innerHTML = `<div class="support-head">
      <div><span class="support-ticket-ref">${escapeHtml(ticket.reference)}</span>
        <h2>${escapeHtml(ticket.sujet)}</h2>
        <p class="support-meta">${escapeHtml(ticket.nature_libelle)} · ${escapeHtml(ticket.priorite_libelle)} (${escapeHtml(ticket.priorite)}) · <strong>${escapeHtml(ticket.statut_libelle)}</strong></p>
      </div>
      <button type="button" class="button button-quiet" id="supportBackToList">← Tous les tickets</button>
    </div>
    <div class="support-thread">${messages}</div>
    <div class="support-reply">
      <textarea id="supportReplyText" rows="3" maxlength="6000" placeholder="Votre réponse…"></textarea>
      <div class="settings-actions">
        <button type="button" class="button button-primary" id="supportReplySend">Envoyer</button>
        ${transitions.map(statut => `<button type="button" class="button button-quiet" data-support-statut="${escapeHtml(statut)}">${escapeHtml(statuts[statut] || statut)}</button>`).join('')}
        <span class="settings-status" id="supportReplyStatus" role="status"></span>
      </div>
    </div>`;
}

async function openSupportTicket(ticketId) {
  state.supportTicketId = ticketId;
  state.supportNew = false;
  try {
    const data = await api(`/api/support/tickets/${ticketId}`);
    state.supportTicket = data.ticket;
    state.supportMeta = data.meta || state.supportMeta;
    if (state.support) { state.support.non_lus = 0; }
    renderSupportList();
    renderSupportDetail();
  } catch (error) { showToast(error.message, true); }
}

async function createSupportTicket() {
  const form = $('#supportTicketForm');
  const status = $('#supportFormStatus');
  if (!form) return;
  const payload = Object.fromEntries(new FormData(form));
  payload.page = location.hash || '';
  if (status) status.textContent = 'Envoi…';
  try {
    const data = await api('/api/support/tickets', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload) });
    state.supportTicket = data.ticket;
    state.supportTicketId = data.ticket.id;
    state.supportNew = false;
    renderSupportDetail();
    const liste = await api('/api/support/tickets');
    state.support = liste;
    state.supportMeta = liste.meta || state.supportMeta;
    renderSupportList();
    showToast('Ticket envoyé : l’éditeur vous répond ici.');
  } catch (error) {
    if (status) status.textContent = '';
    showToast(error.message, true);
  }
}

async function sendSupportReply() {
  const texte = $('#supportReplyText')?.value || '';
  const status = $('#supportReplyStatus');
  if (!state.supportTicketId || !texte.trim()) { if (status) status.textContent = 'Écrivez votre message.'; return; }
  if (status) status.textContent = 'Envoi…';
  try {
    const data = await api(`/api/support/tickets/${state.supportTicketId}/messages`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ texte }),
    });
    state.supportTicket = data.ticket;
    renderSupportDetail();
    const liste = await api('/api/support/tickets');
    state.support = liste;
    renderSupportList();
  } catch (error) {
    if (status) status.textContent = '';
    showToast(error.message, true);
  }
}

async function setSupportTicketStatus(statut) {
  if (!state.supportTicketId) return;
  try {
    const data = await api(`/api/support/tickets/${state.supportTicketId}/statut`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ statut }),
    });
    state.supportTicket = data.ticket;
    renderSupportDetail();
    const liste = await api('/api/support/tickets');
    state.support = liste;
    renderSupportList();
    showToast('Statut du ticket mis à jour.');
  } catch (error) { showToast(error.message, true); }
}

function bindSupportEvents() {
  $('#aideSearch')?.addEventListener('input', event => {
    state.aideSearch = event.target.value;
    state.aideSection = null;
    renderAide();
  });
  $('#aideToc')?.addEventListener('click', event => {
    const item = event.target.closest('[data-aide-section]');
    if (!item) return;
    state.aideSection = item.dataset.aideSection;
    renderAide();
    $('#aideContent')?.scrollIntoView({ block: 'start', behavior: 'smooth' });
  });
  $('#aideContent')?.addEventListener('click', event => {
    const item = event.target.closest('[data-aide-section]');
    if (!item) return;
    state.aideSection = item.dataset.aideSection;
    renderAide();
  });
  $('#openTicketNew')?.addEventListener('click', () => {
    state.supportNew = true;
    state.supportTicketId = null;
    state.supportTicket = null;
    renderSupportForm();
  });
  $('#supportList')?.addEventListener('click', event => {
    const ticket = event.target.closest('[data-support-ticket]');
    if (ticket) openSupportTicket(Number(ticket.dataset.supportTicket));
  });
  $('#supportMain')?.addEventListener('click', event => {
    if (event.target.id === 'supportFormCancel') {
      state.supportNew = false;
      if (state.support) renderSupportList();
      const main = $('#supportMain');
      if (main) main.innerHTML = '<p class="aide-empty">Choisissez un ticket dans la liste, ou créez-en un nouveau pour échanger avec l’éditeur.</p>';
      return;
    }
    if (event.target.id === 'supportReplySend') { sendSupportReply(); return; }
    if (event.target.id === 'supportBackToList') {
      state.supportTicketId = null;
      state.supportTicket = null;
      const main = $('#supportMain');
      if (main) main.innerHTML = '<p class="aide-empty">Choisissez un ticket dans la liste, ou créez-en un nouveau pour échanger avec l’éditeur.</p>';
      renderSupportList();
      return;
    }
    const statut = event.target.closest('[data-support-statut]');
    if (statut) setSupportTicketStatus(statut.dataset.supportStatut);
  });
  $('#supportMain')?.addEventListener('submit', event => {
    if (event.target.id === 'supportTicketForm') {
      event.preventDefault();
      createSupportTicket();
    }
  });
}

init().catch(error=>showToast(error.message,true));
