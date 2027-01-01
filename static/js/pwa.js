/* GestiMénage — PWA : installation, état hors-ligne, mises à jour.
 *
 * Hors-ligne = lecture seule : les écritures (fetch non-GET, formulaires)
 * sont refusées explicitement avec un message clair, jamais mises en
 * file pour un envoi silencieux. Aucune donnée du foyer n'est stockée
 * par ce script ; seul le refus du bandeau d'installation est mémorisé
 * (localStorage, préférence d'affichage sans donnée personnelle).
 */
(function () {
  'use strict';

  var OFFLINE_MESSAGE = 'Hors ligne — lecture seule : aucune modification n’est enregistrée ni envoyée plus tard. Reconnectez-vous pour continuer.';
  var DISMISS_KEY = 'gestimenage-pwa-install-dismissed';
  var deferredPrompt = null;
  var registration = null;

  function meta(name) {
    var el = document.querySelector('meta[name="' + name + '"]');
    return el ? (el.getAttribute('content') || '') : '';
  }
  var mode = meta('gestimenage-pwa-mode') || 'production';
  var version = meta('gestimenage-pwa-version');

  function isStandalone() {
    return window.matchMedia('(display-mode: standalone)').matches
      || window.matchMedia('(display-mode: fullscreen)').matches
      || window.navigator.standalone === true;
  }
  function isIOS() {
    return /iphone|ipad|ipod/i.test(window.navigator.userAgent)
      || (window.navigator.platform === 'MacIntel' && window.navigator.maxTouchPoints > 1);
  }
  function isSafari() {
    return /safari/i.test(window.navigator.userAgent)
      && !/crios|fxios|edgios|chrome|chromium/i.test(window.navigator.userAgent);
  }

  /* ---- Bandeaux (installation / hors-ligne / mise à jour) ---- */
  function banner(id, className) {
    var el = document.getElementById(id);
    if (el) return el;
    el = document.createElement('div');
    el.id = id;
    el.className = 'pwa-banner ' + (className || '');
    el.setAttribute('role', 'status');
    document.body.appendChild(el);
    return el;
  }
  function hideBanner(id) {
    var el = document.getElementById(id);
    if (el) el.hidden = true;
  }

  function showOfflineBanner() {
    var el = banner('pwaOfflineBanner', 'pwa-banner-offline');
    el.innerHTML = '<strong>Hors ligne — lecture seule.</strong> '
      + 'Vous consultez l’écran déjà chargé ; aucune modification ne sera '
      + 'enregistrée ni envoyée plus tard. Reconnectez-vous pour continuer.';
    el.hidden = false;
    document.documentElement.classList.add('pwa-offline');
    refreshSettingsPanel();
  }
  function hideOfflineBanner() {
    hideBanner('pwaOfflineBanner');
    document.documentElement.classList.remove('pwa-offline');
    refreshSettingsPanel();
  }

  function installDismissed() {
    try { return localStorage.getItem(DISMISS_KEY) === '1'; } catch (e) { return false; }
  }
  function dismissInstall() {
    try { localStorage.setItem(DISMISS_KEY, '1'); } catch (e) { /* préférence seulement */ }
    hideBanner('pwaInstallBanner');
  }

  function showInstallBanner() {
    if (isStandalone() || installDismissed()) return;
    var el = banner('pwaInstallBanner', 'pwa-banner-install');
    var demo = mode === 'demo';
    var text = demo
      ? '<strong>Installer la démo GestiMénage</strong> sur cet appareil : plein écran, icône « DÉMO » distincte de la production.'
      : '<strong>Installer GestiMénage</strong> sur cet appareil : plein écran, sans barre de navigateur.';
    var action = '';
    if (deferredPrompt) {
      action = '<button type="button" class="button button-primary pwa-banner-btn" data-pwa-install>Installer</button>';
    } else if (isIOS()) {
      action = '<span class="pwa-banner-hint">Dans Safari : bouton <strong>Partager</strong> puis <strong>« Sur l’écran d’accueil »</strong>.</span>';
    } else {
      return; /* Ni invite native ni iOS : les instructions restent dans Paramètres. */
    }
    el.innerHTML = '<span class="pwa-banner-text">' + text + '</span>' + action
      + '<button type="button" class="pwa-banner-close" data-pwa-dismiss aria-label="Masquer la proposition d’installation">×</button>';
    el.hidden = false;
    bindInstallButtons(el);
  }

  function promptInstall() {
    if (!deferredPrompt) {
      showInstallBanner();
      var panel = document.getElementById('settingsPwaPanel');
      if (panel) panel.scrollIntoView({ behavior: 'smooth', block: 'center' });
      return;
    }
    deferredPrompt.prompt();
    deferredPrompt.userChoice.then(function () {
      deferredPrompt = null;
      hideBanner('pwaInstallBanner');
      refreshSettingsPanel();
    }).catch(function () { /* invite refusée par le navigateur */ });
  }

  function bindInstallButtons(root) {
    (root || document).querySelectorAll('[data-pwa-install]').forEach(function (btn) {
      if (btn.dataset.pwaBound) return;
      btn.dataset.pwaBound = '1';
      btn.addEventListener('click', promptInstall);
    });
    (root || document).querySelectorAll('[data-pwa-dismiss]').forEach(function (btn) {
      if (btn.dataset.pwaBound) return;
      btn.dataset.pwaBound = '1';
      btn.addEventListener('click', dismissInstall);
    });
  }

  /* ---- Panneau Paramètres › Connexion et mail › Application installable ---- */
  function refreshSettingsPanel() {
    var status = document.getElementById('pwaStatus');
    if (!status) return;
    var badge = document.getElementById('pwaBadge');
    var button = document.getElementById('pwaInstallButton');
    var standalone = isStandalone();
    var online = window.navigator.onLine;
    if (badge) {
      badge.textContent = standalone ? 'INSTALLÉE' : (mode === 'demo' ? 'DÉMO' : 'NAVIGATEUR');
    }
    var parts = [];
    parts.push(mode === 'demo'
      ? 'Instance de <strong>démonstration</strong> (données fictives, lecture seule), icône « DÉMO » distincte.'
      : 'Instance de <strong>production</strong>.');
    parts.push(standalone
      ? 'Application ouverte en <strong>plein écran</strong> depuis l’écran d’accueil.'
      : 'Application ouverte dans le navigateur ; installez-la pour le plein écran.');
    parts.push(online ? 'État : <strong>en ligne</strong>.' : 'État : <strong>hors ligne, lecture seule</strong>.');
    if (version) parts.push('Version du cache : <code>' + version + '</code>.');
    status.innerHTML = parts.join(' ');
    if (button) {
      button.hidden = standalone;
      button.textContent = deferredPrompt ? 'Installer l’application' : 'Voir comment installer';
    }
    var ios = document.getElementById('pwaIosHelp');
    var android = document.getElementById('pwaAndroidHelp');
    if (ios) ios.hidden = !isIOS();
    if (android) android.hidden = isIOS();
  }

  /* ---- Hors-ligne : aucune écriture silencieuse ---- */
  var nativeFetch = window.fetch ? window.fetch.bind(window) : null;
  if (nativeFetch) {
    window.fetch = function (input, init) {
      var method = 'GET';
      try {
        method = ((init && init.method)
          || (input && typeof input === 'object' && input.method)
          || 'GET').toUpperCase();
      } catch (e) { method = 'GET'; }
      if (method !== 'GET' && method !== 'HEAD' && !window.navigator.onLine) {
        showOfflineBanner();
        return Promise.resolve(new Response(
          JSON.stringify({ error: OFFLINE_MESSAGE, offline: true, read_only: true }),
          { status: 503, headers: { 'Content-Type': 'application/json; charset=utf-8' } }
        ));
      }
      return nativeFetch(input, init);
    };
  }
  document.addEventListener('submit', function (event) {
    if (!window.navigator.onLine) {
      event.preventDefault();
      showOfflineBanner();
    }
  }, true);

  window.addEventListener('offline', showOfflineBanner);
  window.addEventListener('online', hideOfflineBanner);

  window.addEventListener('beforeinstallprompt', function (event) {
    event.preventDefault();
    deferredPrompt = event;
    showInstallBanner();
    refreshSettingsPanel();
  });
  window.addEventListener('appinstalled', function () {
    deferredPrompt = null;
    hideBanner('pwaInstallBanner');
    refreshSettingsPanel();
  });

  /* ---- Service worker + mise à jour proposée, jamais forcée ---- */
  function showUpdateBanner(worker) {
    var el = banner('pwaUpdateBanner', 'pwa-banner-update');
    el.innerHTML = '<span class="pwa-banner-text"><strong>Nouvelle version disponible.</strong> '
      + 'Rechargez pour l’appliquer ; vos données ne sont pas touchées.</span>'
      + '<button type="button" class="button button-primary pwa-banner-btn" data-pwa-update>Recharger</button>'
      + '<button type="button" class="pwa-banner-close" data-pwa-update-dismiss aria-label="Plus tard">×</button>';
    el.hidden = false;
    el.querySelector('[data-pwa-update]').addEventListener('click', function () {
      worker.postMessage({ type: 'SKIP_WAITING' });
    });
    el.querySelector('[data-pwa-update-dismiss]').addEventListener('click', function () {
      el.hidden = true;
    });
  }

  function registerServiceWorker() {
    if (!('serviceWorker' in window.navigator)) return;
    if (!window.isSecureContext) return; /* HTTPS ou localhost uniquement */
    window.navigator.serviceWorker.register('/sw.js', { scope: '/' })
      .then(function (reg) {
        registration = reg;
        if (reg.waiting && window.navigator.serviceWorker.controller) {
          showUpdateBanner(reg.waiting);
        }
        reg.addEventListener('updatefound', function () {
          var worker = reg.installing;
          if (!worker) return;
          worker.addEventListener('statechange', function () {
            if (worker.state === 'installed' && window.navigator.serviceWorker.controller) {
              showUpdateBanner(worker);
            }
          });
        });
        refreshSettingsPanel();
      })
      .catch(function () { /* PWA indisponible : l’application reste utilisable */ });
    var reloading = false;
    window.navigator.serviceWorker.addEventListener('controllerchange', function () {
      if (reloading) return;
      reloading = true;
      window.location.reload();
    });
  }

  function init() {
    bindInstallButtons(document);
    if (!window.navigator.onLine) showOfflineBanner();
    if (isIOS() && isSafari() && !isStandalone()) showInstallBanner();
    refreshSettingsPanel();
    registerServiceWorker();
  }
  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init);
  } else {
    init();
  }

  /* Surface de test / diagnostic, sans donnée du foyer. */
  window.GestiPWA = {
    mode: mode,
    version: version,
    isStandalone: isStandalone,
    isIOS: isIOS,
    promptInstall: promptInstall,
    refresh: refreshSettingsPanel
  };
})();
