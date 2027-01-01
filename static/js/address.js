/* Composant adresse réutilisable (Lot 3 patrimoine).
 *
 * Partout où une adresse se saisit : bien, membre, projet, voyage,
 * contact (agence, praticien, compagnie, lieu d'activité)… On l'active
 * avec data-address-autocomplete="entite" sur le champ texte.
 *
 * - Autocomplétion OpenStreetMap/Nominatim via /api/geo/search, seulement
 *   quand l'utilisateur tape (action explicite), jamais en démo/lecture
 *   seule, jamais en arrière-plan.
 * - Saisie manuelle toujours possible : aucune suggestion n'est imposée.
 * - Sélection : adresse structurée (rue/numéro/CP/commune/pays) reportée
 *   dans les champs du formulaire quand ils existent, lat/lng + source +
 *   date conservés, lien itinéraire, carte d'aperçu Leaflet vendorisée
 *   (aucun CDN) dont les tuiles OpenStreetMap ne se chargent qu'au clic
 *   « Afficher la carte ».
 * - Stockage : le bien porte sa géolocalisation dans sa fiche ; les autres
 *   entités la stockent via /api/geo-locations après l'enregistrement du
 *   formulaire (voir le crochet dans api() de app.js).
 * - Google Maps reste une option non activée (clé + facturation + choix
 *   explicite) : voir geo.py.
 */
(function () {
  'use strict';

  const DEBOUNCE_MS = 450;
  const MIN_CHARS = 3;

  function csrfToken() {
    const meta = document.querySelector('meta[name="csrf-token"]');
    return meta ? meta.getAttribute('content') : '';
  }

  function readOnly() {
    return document.body.classList.contains('demo-readonly')
      || Boolean(window.__GM_READONLY);
  }

  function escapeHtml(value) {
    return String(value ?? '').replace(/[&<>"']/g, (c) => ({
      '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;',
    }[c]));
  }

  function itineraryUrl(lat, lng, label) {
    if (Number.isFinite(lat) && Number.isFinite(lng)) {
      return 'https://www.openstreetmap.org/directions?engine=fossgis_osrm_car'
        + `&route=%3B${lat.toFixed(7)}%2C${lng.toFixed(7)}`;
    }
    return label
      ? 'https://www.openstreetmap.org/search?query=' + encodeURIComponent(label)
      : '';
  }

  function setField(form, name, value) {
    const field = form && form.elements ? form.elements[name] : null;
    if (field && value !== undefined && value !== null) field.value = value;
    return field;
  }

  function ensureHidden(form, name) {
    let field = form.elements[name];
    if (!field) {
      field = document.createElement('input');
      field.type = 'hidden';
      field.name = name;
      form.appendChild(field);
    }
    return field;
  }

  function applySelection(input, result) {
    const form = input.closest('form');
    const address = result.address || {};
    const label = address.label || result.display_name || '';
    if (label) input.value = label;
    if (form) {
      // Adresse structurée reportée quand le formulaire la porte (bien).
      setField(form, 'street', address.street || '');
      setField(form, 'house_number', address.house_number || '');
      setField(form, 'postal_code', address.postal_code || result.postal_code || '');
      setField(form, 'locality', address.locality || result.city || '');
      setField(form, 'country', address.country || 'Belgique');
      setField(form, 'latitude', result.latitude);
      setField(form, 'longitude', result.longitude);
      setField(form, 'commune_name', result.commune_name || result.city || '');
      setField(form, 'nis_code', result.nis_code || '');
      ensureHidden(form, 'geo_source').value = result.source || 'nominatim';
      ensureHidden(form, 'geo_precision').value = result.precision || '';
      ensureHidden(form, 'geo_checked_at').value = result.checked_at || '';
      ensureHidden(form, 'geo_provider').value = result.provider || 'osm';
      // Localisation en attente : stockée après l'enregistrement de
      // l'entité (sauf le bien, qui la porte dans sa propre fiche).
      form.dataset.geoPending = JSON.stringify({
        entity_type: input.dataset.addressAutocomplete || '',
        label,
        address,
        latitude: result.latitude,
        longitude: result.longitude,
        geo_source: result.source || 'nominatim',
        geo_precision: result.precision || '',
        geo_checked_at: result.checked_at || '',
        geo_provider: result.provider || 'osm',
      });
    }
    input.dataset.geoSuppressSearch = '1';
    input.dispatchEvent(new Event('input', { bubbles: true }));
    input.dispatchEvent(new Event('change', { bubbles: true }));
    showPreview(input, result);
  }

  function previewBox(input) {
    let box = input.parentElement.querySelector(':scope > .geo-preview');
    if (!box) {
      box = document.createElement('div');
      box.className = 'geo-preview';
      box.hidden = true;
      input.parentElement.appendChild(box);
    }
    return box;
  }

  function showPreview(input, result) {
    const box = previewBox(input);
    const lat = Number(result.latitude);
    const lng = Number(result.longitude);
    const url = result.itinerary_url || itineraryUrl(lat, lng, input.value);
    box.hidden = false;
    box.innerHTML = `
      <span class="geo-preview-meta">📍 ${escapeHtml(result.address?.label || result.display_name || input.value)}
        ${Number.isFinite(lat) ? `· ${lat.toFixed(5)}, ${lng.toFixed(5)}` : ''}
        · source ${escapeHtml(result.source || 'nominatim')}${result.checked_at ? ` le ${escapeHtml(result.checked_at)}` : ''}</span>
      <span class="geo-preview-actions">
        <button type="button" class="text-action geo-map-toggle">Afficher la carte</button>
        ${url ? `<a class="text-action" href="${escapeHtml(url)}" target="_blank" rel="noopener">Itinéraire</a>` : ''}
      </span>
      <div class="geo-map" hidden role="application" aria-label="Carte d'aperçu de l'adresse"></div>
      <small class="geo-preview-note">Carte OpenStreetMap chargée seulement à votre demande. Adresse modifiable manuellement à tout moment.</small>`;
    const toggle = box.querySelector('.geo-map-toggle');
    const mapEl = box.querySelector('.geo-map');
    toggle.addEventListener('click', () => {
      if (!mapEl.hidden) {
        mapEl.hidden = true;
        toggle.textContent = 'Afficher la carte';
        return;
      }
      mapEl.hidden = false;
      toggle.textContent = 'Masquer la carte';
      renderMap(mapEl, lat, lng, result.address?.label || input.value);
    });
  }

  function renderMap(el, lat, lng, label) {
    if (typeof L === 'undefined' || !Number.isFinite(lat) || !Number.isFinite(lng)) {
      el.innerHTML = '<p class="geo-map-offline">Carte indisponible hors connexion ; '
        + 'l\'adresse et les coordonnées restent enregistrées.</p>';
      return;
    }
    if (el._gmMap) {
      el._gmMap.invalidateSize();
      el._gmMap.setView([lat, lng], Math.max(el._gmMap.getZoom(), 14));
      if (el._gmMarker) el._gmMarker.setLatLng([lat, lng]);
      return;
    }
    const map = L.map(el, { scrollWheelZoom: false }).setView([lat, lng], 14);
    // Tuiles OpenStreetMap : chargées uniquement maintenant, à l'ouverture
    // explicite de la carte. Leaflet lui-même est vendorisé (aucun CDN).
    L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', {
      maxZoom: 19,
      attribution: '&copy; <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener">OpenStreetMap</a>',
    }).addTo(map);
    const icon = L.divIcon({
      className: 'geo-marker',
      html: '<span aria-hidden="true">📍</span>',
      iconSize: [28, 28],
      iconAnchor: [14, 26],
    });
    el._gmMarker = L.marker([lat, lng], { icon }).addTo(map);
    if (label) el._gmMarker.bindTooltip(label, { direction: 'top', offset: [0, -24] });
    el._gmMap = map;
    requestAnimationFrame(() => map.invalidateSize());
  }

  function enhance(input) {
    if (!input || input.dataset.geoEnhanced) return;
    input.dataset.geoEnhanced = '1';
    input.setAttribute('autocomplete', 'off');
    const wrap = document.createElement('span');
    wrap.className = 'geo-field';
    input.parentElement.insertBefore(wrap, input);
    wrap.appendChild(input);
    const list = document.createElement('div');
    list.className = 'geo-suggestions';
    list.setAttribute('role', 'listbox');
    list.hidden = true;
    wrap.appendChild(list);
    const status = document.createElement('small');
    status.className = 'geo-field-status';
    status.setAttribute('role', 'status');
    wrap.appendChild(status);

    const form = input.closest('form');
    if (form && !form.dataset.geoSubmitHook) {
      form.dataset.geoSubmitHook = '1';
      form.addEventListener('submit', () => { form.dataset.geoSubmitting = '1'; }, true);
      form.addEventListener('reset', () => {
        delete form.dataset.geoPending;
        delete form.dataset.geoSubmitting;
      });
    }

    let timer = null;
    let requestId = 0;
    function closeList() { list.hidden = true; list.innerHTML = ''; }

    input.addEventListener('input', () => {
      if (input.dataset.geoSuppressSearch) {
        delete input.dataset.geoSuppressSearch;
        closeList();
        return;
      }
      const query = input.value.trim();
      // Toute retouche manuelle invalide la localisation précédente :
      // on ne stocke jamais des coordonnées pour une autre adresse.
      if (form && form.dataset.geoPending) {
        try {
          const pending = JSON.parse(form.dataset.geoPending);
          if (pending.label !== query) delete form.dataset.geoPending;
        } catch (e) { delete form.dataset.geoPending; }
      }
      clearTimeout(timer);
      if (readOnly() || query.length < MIN_CHARS) { closeList(); status.textContent = ''; return; }
      timer = setTimeout(async () => {
        const id = ++requestId;
        status.textContent = 'Recherche d\'adresses (OpenStreetMap)…';
        try {
          const response = await fetch('/api/geo/search', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json', 'X-Gesti-CSRF': csrfToken() },
            body: JSON.stringify({ query, limit: 5 }),
          });
          const data = await response.json().catch(() => ({}));
          if (id !== requestId) return;
          if (!response.ok) throw new Error(data.error || 'Géocodage indisponible.');
          const results = data.results || [];
          status.textContent = results.length
            ? 'Choisissez une suggestion, ou continuez la saisie manuelle.'
            : 'Aucune suggestion : la saisie manuelle reste possible.';
          if (!results.length) { closeList(); return; }
          list.innerHTML = results.map((result, index) => `
            <button type="button" class="geo-suggestion" role="option" data-index="${index}">
              <strong>${escapeHtml(result.address?.label || result.display_name)}</strong>
              <small>${escapeHtml(result.display_name || '')}</small>
            </button>`).join('');
          list.hidden = false;
          list.querySelectorAll('.geo-suggestion').forEach((button) => {
            button.addEventListener('click', () => {
              const result = results[Number(button.dataset.index)];
              closeList();
              status.textContent = '';
              applySelection(input, result);
            });
          });
        } catch (error) {
          if (id !== requestId) return;
          closeList();
          status.textContent = `${error.message} Saisie manuelle toujours possible.`;
        }
      }, DEBOUNCE_MS);
    });
    input.addEventListener('blur', () => setTimeout(closeList, 200));
    input.addEventListener('keydown', (event) => {
      if (event.key === 'Escape') closeList();
    });
  }

  function enhanceAll(root) {
    (root || document).querySelectorAll('input[data-address-autocomplete]')
      .forEach(enhance);
  }

  // Les fragments de plugins sont injectés après le chargement : on
  // observe le DOM pour équiper leurs champs adresse aussi.
  const observer = new MutationObserver((mutations) => {
    mutations.forEach((mutation) => {
      mutation.addedNodes.forEach((node) => {
        if (node.nodeType === 1) enhanceAll(node);
      });
    });
  });

  function init() {
    enhanceAll(document);
    observer.observe(document.body, { childList: true, subtree: true });
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init);
  } else {
    init();
  }

  window.GMAddress = { enhance, enhanceAll, applySelection, itineraryUrl, renderMap };
})();
