/* GestiMénage — service worker PWA (servi à /sw.js, versionné par le serveur).
 *
 * Prudence données : ce worker ne met en cache QUE des ressources
 * publiques de l'interface (page hors-ligne, manifeste, icônes, CSS/JS
 * statiques). Aucune page authentifiée, aucune réponse /api/, aucun
 * document du foyer n'entre dans le cache. Hors-ligne = lecture seule :
 * les écritures échouent explicitement (503), elles ne sont JAMAIS mises
 * en file pour un envoi silencieux au retour du réseau.
 *
 * Invalidation : le nom du cache contient l'empreinte des assets
 * (__PWA_VERSION__). Tout changement d'asset change ce fichier servi,
 * le navigateur installe le nouveau worker et l'ancien cache est purgé.
 */
'use strict';

var CACHE = '__PWA_CACHE__';
var MODE = '__PWA_MODE__';
var PRECACHE = __PWA_PRECACHE__;
var OFFLINE_URL = '/offline';
var OFFLINE_MESSAGE = 'Hors ligne — lecture seule : aucune modification n’est enregistrée ni envoyée plus tard. Reconnectez-vous pour continuer.';

self.addEventListener('install', function (event) {
  event.waitUntil(
    caches.open(CACHE).then(function (cache) { return cache.addAll(PRECACHE); })
  );
  /* Pas de skipWaiting automatique : une mise à jour attend que
   * l'utilisateur accepte de recharger (message SKIP_WAITING), pour ne
   * pas changer les assets au milieu d'une saisie. La première
   * installation, elle, s'active immédiatement. */
});

self.addEventListener('activate', function (event) {
  event.waitUntil(
    caches.keys().then(function (names) {
      return Promise.all(names.map(function (name) {
        if (name.indexOf('gestimenage-') === 0 && name !== CACHE) {
          return caches.delete(name);
        }
        return null;
      }));
    }).then(function () { return self.clients.claim(); })
  );
});

self.addEventListener('message', function (event) {
  if (event.data && event.data.type === 'SKIP_WAITING') {
    self.skipWaiting();
  }
});

function offlineJson() {
  return new Response(JSON.stringify({ error: OFFLINE_MESSAGE, offline: true, read_only: true }), {
    status: 503,
    headers: { 'Content-Type': 'application/json; charset=utf-8', 'Cache-Control': 'no-store' }
  });
}

function isStaticAsset(url) {
  return url.pathname.indexOf('/static/') === 0
    || url.pathname.indexOf('/pwa/icons/') === 0
    || url.pathname === '/manifest.webmanifest'
    || url.pathname === OFFLINE_URL;
}

function cacheable(response) {
  if (!response || response.status !== 200 || response.type !== 'basic') return false;
  var control = response.headers.get('Cache-Control') || '';
  if (/no-store|private/i.test(control)) return false;
  if (response.headers.get('Set-Cookie')) return false;
  return true;
}

self.addEventListener('fetch', function (event) {
  var request = event.request;
  var url = new URL(request.url);

  /* Cross-origin (polices, cartes…) : le navigateur gère, rien en cache. */
  if (url.origin !== self.location.origin) return;

  /* Écritures : réseau uniquement, jamais de cache, jamais de file
   * d'attente. Hors-ligne, l'échec est explicite et immédiat. */
  if (request.method !== 'GET' && request.method !== 'HEAD') {
    event.respondWith(fetch(request).catch(function () { return offlineJson(); }));
    return;
  }

  /* API, authentification, administration : réseau uniquement.
   * Les données du foyer ne sont jamais mises en cache. */
  if (url.pathname.indexOf('/api/') === 0
      || url.pathname.indexOf('/auth/') === 0
      || url.pathname === '/login'
      || url.pathname.indexOf('/admin') === 0) {
    event.respondWith(fetch(request).catch(function () {
      if (request.mode === 'navigate') {
        return caches.match(OFFLINE_URL).then(function (page) {
          return page || offlineJson();
        });
      }
      return offlineJson();
    }));
    return;
  }

  /* Navigations : réseau d'abord ; hors-ligne, la page d'attente
   * lecture seule (aucun HTML authentifié n'est conservé). */
  if (request.mode === 'navigate') {
    event.respondWith(fetch(request).catch(function () {
      return caches.match(OFFLINE_URL).then(function (page) {
        return page || offlineJson();
      });
    }));
    return;
  }

  /* Assets publics de l'interface : réseau d'abord (toujours frais en
   * ligne), copie en cache versionné pour le hors-ligne. */
  if (isStaticAsset(url)) {
    event.respondWith(
      fetch(request).then(function (response) {
        if (request.method === 'GET' && cacheable(response)) {
          var copy = response.clone();
          caches.open(CACHE).then(function (cache) { cache.put(request, copy); });
        }
        return response;
      }).catch(function () {
        return caches.match(request, { ignoreSearch: true }).then(function (cached) {
          return cached || new Response('Hors ligne', { status: 503, headers: { 'Cache-Control': 'no-store' } });
        });
      })
    );
    return;
  }

  /* Tout le reste (documents, exports, pièces jointes…) : réseau
   * uniquement, sans cache. */
  event.respondWith(fetch(request).catch(function () { return offlineJson(); }));
});
