/* Milow — assistant du ménage, lecture seule (MVP).
   Avatar : image exacte de Muse, animée (idle au repos, working
   pendant la réponse), fond transparent, repli image statique.
   Panneau de chat intégré au shell et vue module complète.
   Aucune écriture dans les données du ménage : Milow pose des
   questions au moteur local et affiche texte, tableaux, graphique,
   liens et sources. Voix : bouton désactivé, phase suivante. */
(function () {
  'use strict';

  const ASSET_BASE = '/modules/milow/assets/';
  const AVATAR_IMG = ASSET_BASE + 'milow.webp';
  const AVATAR_ALT = 'Milow, personnage crème pelucheux en pull et short '
    + 'en maille verte, avec des lunettes de soleil noires';
  const reducedMotion = window.matchMedia
    && window.matchMedia('(prefers-reduced-motion: reduce)').matches;

  /* État global : Milow « travaille » pendant qu'une réponse se prépare. */
  let busyCount = 0;
  const avatarVideos = new Set();

  function avatarSources(state) {
    const name = state === 'working' ? 'milow-working' : 'milow-idle';
    return `<source src="${ASSET_BASE}${name}.webm" type="video/webm">`
      + `<source src="${ASSET_BASE}${name}.mp4" type="video/mp4">`;
  }

  /* Avatar animé identique partout ; image statique si mouvement réduit
     ou si la vidéo n'est pas supportée (repli dans <video>). */
  function avatarHtml(extraClass) {
    const cls = 'milow-avatar-media' + (extraClass ? ' ' + extraClass : '');
    if (reducedMotion) {
      return `<img class="${cls}" src="${AVATAR_IMG}" alt="" `
        + `aria-hidden="true" draggable="false">`;
    }
    const state = busyCount > 0 ? 'working' : 'idle';
    return `<video class="${cls}" data-milow-avatar-video `
      + `poster="${AVATAR_IMG}" autoplay muted loop playsinline `
      + `preload="metadata" aria-hidden="true" tabindex="-1" `
      + `title="${AVATAR_ALT}">${avatarSources(state)}`
      + `<img src="${AVATAR_IMG}" alt="" aria-hidden="true"></video>`;
  }

  function avatarImgHtml(extraClass) {
    const cls = 'milow-avatar-media' + (extraClass ? ' ' + extraClass : '');
    return `<img class="${cls}" src="${AVATAR_IMG}" alt="" `
      + `aria-hidden="true" draggable="false">`;
  }

  function registerAvatarVideo(video) {
    if (!video || reducedMotion) return;
    avatarVideos.add(video);
    video.addEventListener('error', () => {
      const img = document.createElement('img');
      img.className = video.className;
      img.src = AVATAR_IMG;
      img.alt = '';
      img.setAttribute('aria-hidden', 'true');
      video.replaceWith(img);
    }, true);
    const play = video.play && video.play();
    if (play && play.catch) play.catch(() => {});
  }

  function registerAvatars(root) {
    (root || document).querySelectorAll('[data-milow-avatar-video]')
      .forEach(registerAvatarVideo);
  }

  function setBusy(delta) {
    busyCount = Math.max(0, busyCount + delta);
    const state = busyCount > 0 ? 'working' : 'idle';
    avatarVideos.forEach((video) => {
      if (!video.isConnected) { avatarVideos.delete(video); return; }
      if (video.dataset.milowState === state) return;
      video.dataset.milowState = state;
      video.innerHTML = avatarSources(state)
        + `<img src="${AVATAR_IMG}" alt="" aria-hidden="true">`;
      video.load();
      const play = video.play && video.play();
      if (play && play.catch) play.catch(() => {});
    });
    document.querySelectorAll('.milow-floating, .milow-chat')
      .forEach((el) => el.classList.toggle('is-working', busyCount > 0));
  }

  function esc(value) {
    return String(value ?? '').replace(/[&<>"']/g, (ch) => ({
      '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;',
    }[ch]));
  }

  function csrfToken() {
    const meta = document.querySelector('meta[name="csrf-token"]');
    return meta ? meta.getAttribute('content') || '' : '';
  }

  async function apiJson(url, options) {
    const response = await fetch(url, {
      credentials: 'same-origin',
      ...(options || {}),
      headers: {
        'Content-Type': 'application/json',
        ...(csrfToken() ? { 'X-Gesti-CSRF': csrfToken() } : {}),
        ...((options && options.headers) || {}),
      },
    });
    const data = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(data.error || 'Milow n’a pas pu répondre.');
    return data;
  }

  function chartHtml(chart) {
    if (!chart || !Array.isArray(chart.items) || !chart.items.length) return '';
    const max = Math.max(...chart.items.map((item) => Math.abs(Number(item.value) || 0)), 1);
    const bars = chart.items.map((item) => {
      const value = Number(item.value) || 0;
      const width = Math.max(2, Math.round(Math.abs(value) / max * 100));
      return `<div class="milow-bar-row">
        <span class="milow-bar-label">${esc(item.label)}</span>
        <span class="milow-bar-track"><span class="milow-bar-fill${value < 0 ? ' is-negative' : ''}" style="width:${width}%"></span></span>
        <span class="milow-bar-value">${esc(new Intl.NumberFormat('fr-BE', { style: 'currency', currency: 'EUR' }).format(value))}</span>
      </div>`;
    }).join('');
    return `<figure class="milow-chart" aria-label="${esc(chart.title || 'Graphique')}">
      <figcaption>${esc(chart.title || '')}</figcaption>${bars}</figure>`;
  }

  function tableHtml(table) {
    if (!table || !Array.isArray(table.rows) || !table.rows.length) return '';
    const head = (table.columns || []).map((col) => `<th scope="col">${esc(col)}</th>`).join('');
    const rows = table.rows.map((row) =>
      `<tr>${row.map((cell) => `<td>${esc(cell)}</td>`).join('')}</tr>`).join('');
    return `<div class="milow-table-wrap"><table class="milow-table">
      <thead><tr>${head}</tr></thead><tbody>${rows}</tbody></table></div>`;
  }

  function answerHtml(answer, question) {
    const links = (answer.links || []).map((link) =>
      `<a class="button button-quiet milow-link" href="${esc(link.href)}">${esc(link.label)}</a>`).join('');
    const sources = (answer.sources || []).length
      ? `<p class="milow-sources">${answer.sources.map(esc).join('<br>')}</p>` : '';
    return `<p class="milow-answer-text">${esc(answer.text)}</p>
      ${tableHtml(answer.table)}${chartHtml(answer.chart)}${sources}
      <div class="milow-answer-actions">${links}
        <button type="button" class="button button-quiet" data-milow-pdf
                data-question="${esc(question || '')}">Exporter en PDF</button>
      </div>`;
  }

  function buildChat(container, options) {
    const compact = Boolean(options && options.compact);
    container.innerHTML = `
      <div class="milow-chat${compact ? ' is-compact' : ''}">
        <div class="milow-chat-head">
          <span class="milow-head-avatar" aria-hidden="true">${avatarHtml()}</span>
          <div>
            <strong>Milow</strong>
            <small>Assistant du ménage · lecture seule</small>
          </div>
        </div>
        <div class="milow-messages" data-milow-messages role="log"
             aria-live="polite" aria-label="Conversation avec Milow"></div>
        <div class="milow-suggestions" data-milow-suggestions
             aria-label="Questions suggérées"></div>
        <form class="milow-form" data-milow-form>
          <label class="milow-input-label" for="${compact ? 'milowInputFloat' : 'milowInputPage'}">
            Votre question à Milow</label>
          <div class="milow-form-row">
            <input id="${compact ? 'milowInputFloat' : 'milowInputPage'}"
                   data-milow-input type="text" maxlength="500"
                   autocomplete="off"
                   placeholder="Ex. Combien avons-nous dépensé ce mois-ci ?">
            <button type="button" class="button button-quiet milow-mic" disabled
                    title="La voix arrive dans une prochaine phase"
                    aria-label="Micro bientôt disponible" aria-disabled="true">
              <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 3a3 3 0 0 1 3 3v5a3 3 0 0 1-6 0V6a3 3 0 0 1 3-3z"/><path d="M5 11a7 7 0 0 0 14 0M12 18v3"/></svg>
              <span>Bientôt</span>
            </button>
            <button type="submit" class="button button-primary" data-milow-send>Envoyer</button>
          </div>
        </form>
      </div>`;

    registerAvatars(container);
    const messages = container.querySelector('[data-milow-messages]');
    const suggestionsBox = container.querySelector('[data-milow-suggestions]');
    const form = container.querySelector('[data-milow-form]');
    const input = container.querySelector('[data-milow-input]');

    function addMessage(role, html) {
      const bubble = document.createElement('div');
      bubble.className = `milow-message is-${role}`;
      if (role === 'milow') {
        bubble.innerHTML = `<span class="milow-message-avatar" aria-hidden="true">${avatarImgHtml()}</span><div class="milow-bubble">${html}</div>`;
      } else {
        bubble.innerHTML = `<div class="milow-bubble">${html}</div>`;
      }
      messages.appendChild(bubble);
      messages.scrollTop = messages.scrollHeight;
      return bubble;
    }

    function renderSuggestions(suggestions) {
      suggestionsBox.innerHTML = (suggestions || []).map((text) =>
        `<button type="button" class="milow-chip" data-milow-suggestion="${esc(text)}">${esc(text)}</button>`).join('');
      suggestionsBox.querySelectorAll('[data-milow-suggestion]').forEach((chip) => {
        chip.addEventListener('click', () => ask(chip.dataset.milowSuggestion));
      });
    }

    async function exportPdf(question, button) {
      button.disabled = true;
      try {
        const response = await fetch('/api/modules/milow/export-pdf', {
          method: 'POST',
          credentials: 'same-origin',
          headers: {
            'Content-Type': 'application/json',
            ...(csrfToken() ? { 'X-Gesti-CSRF': csrfToken() } : {}),
          },
          body: JSON.stringify({ question }),
        });
        if (!response.ok) {
          const data = await response.json().catch(() => ({}));
          throw new Error(data.error || 'Export PDF impossible.');
        }
        const blob = await response.blob();
        const url = URL.createObjectURL(blob);
        const link = document.createElement('a');
        link.href = url;
        link.download = 'milow-rapport.pdf';
        document.body.appendChild(link);
        link.click();
        link.remove();
        URL.revokeObjectURL(url);
      } catch (error) {
        addMessage('milow', `<p class="milow-answer-text">${esc(error.message)}</p>`);
      } finally {
        button.disabled = false;
      }
    }

    async function ask(question) {
      const text = String(question || '').trim();
      if (!text) return;
      addMessage('user', `<p class="milow-answer-text">${esc(text)}</p>`);
      input.value = '';
      const waiting = addMessage('milow',
        '<p class="milow-answer-text milow-waiting">Je regarde vos données…</p>');
      setBusy(1);
      try {
        const data = await apiJson('/api/modules/milow/ask', {
          method: 'POST',
          body: JSON.stringify({ question: text }),
        });
        const answer = data.answer || {};
        waiting.querySelector('.milow-bubble').innerHTML = answerHtml(answer, text);
        const pdfButton = waiting.querySelector('[data-milow-pdf]');
        if (pdfButton) {
          pdfButton.addEventListener('click', () => exportPdf(text, pdfButton));
        }
        if (answer.suggestions) renderSuggestions(answer.suggestions);
      } catch (error) {
        waiting.querySelector('.milow-bubble').innerHTML =
          `<p class="milow-answer-text">${esc(error.message)}</p>`;
      } finally {
        setBusy(-1);
      }
      messages.scrollTop = messages.scrollHeight;
    }

    form.addEventListener('submit', (event) => {
      event.preventDefault();
      ask(input.value);
    });

    addMessage('milow',
      '<p class="milow-answer-text">Bonjour, je suis Milow, l’assistant de votre ménage. ' +
      'Je réponds en lecture seule, chiffres à l’appui. Posez-moi une question, ' +
      'ou choisissez-en une ci-dessous.</p>');

    apiJson('/api/modules/milow/summary')
      .then((data) => {
        renderSuggestions(data.suggestions || []);
        (data.history || []).slice(-10).forEach((entry) => {
          if (entry.role === 'user') {
            addMessage('user', `<p class="milow-answer-text">${esc(entry.text)}</p>`);
          } else if (entry.role === 'milow') {
            addMessage('milow', `<p class="milow-answer-text">${esc(entry.text)}</p>`);
          }
        });
      })
      .catch(() => renderSuggestions([
        'Quel est le solde total de nos comptes ?',
        'Combien avons-nous dépensé ce mois-ci ?',
        'Fais-moi un résumé du ménage',
      ]));

    return { ask, focus: () => input.focus() };
  }

  /* Vue module complète (#module/milow), intégrée au shell. */
  function mount(host, ctx) {
    registerAvatars(host);
    if (reducedMotion) {
      host.querySelectorAll('[data-milow-avatar-video]').forEach((video) => {
        const img = document.createElement('img');
        img.className = video.className;
        img.src = AVATAR_IMG;
        img.alt = AVATAR_ALT;
        video.replaceWith(img);
      });
    }
    const chatHost = host.querySelector('[data-milow-page-chat]');
    if (chatHost) buildChat(chatHost, { compact: false });

    const form = host.querySelector('[data-milow-settings-form]');
    const status = host.querySelector('[data-milow-settings-status]');
    const provider = host.querySelector('[data-milow-provider]');
    const model = host.querySelector('[data-milow-model]');
    const save = host.querySelector('[data-milow-settings-save]');
    const clear = host.querySelector('[data-milow-clear-history]');
    if (ctx && ctx.readOnly) {
      if (save) save.disabled = true;
      if (clear) clear.disabled = true;
      if (status) status.textContent = 'Mode démo : Milow répond sur les données fictives, réglages en lecture seule.';
    }
    apiJson('/api/modules/milow/summary').then((data) => {
      if (provider && data.settings) provider.value = data.settings.provider || 'local';
      if (model && data.settings) model.value = data.settings.model || '';
    }).catch(() => {});
    if (form) {
      form.addEventListener('submit', async (event) => {
        event.preventDefault();
        try {
          const data = await apiJson('/api/modules/milow/settings', {
            method: 'PUT',
            body: JSON.stringify({
              provider: provider ? provider.value : 'local',
              model: model ? model.value : '',
            }),
          });
          if (status) status.textContent = data.note || 'Paramètres enregistrés.';
        } catch (error) {
          if (status) status.textContent = error.message;
        }
      });
    }
    if (clear) {
      clear.addEventListener('click', async () => {
        try {
          await apiJson('/api/modules/milow/history', { method: 'DELETE' });
          if (status) status.textContent = 'Historique de Milow effacé.';
        } catch (error) {
          if (status) status.textContent = error.message;
        }
      });
    }
    return function cleanup() {};
  }

  /* Avatar flottant présent dans tout le shell quand Milow est activé. */
  let floatingRoot = null;
  function mountFloating() {
    if (floatingRoot) return floatingRoot;
    floatingRoot = document.createElement('div');
    floatingRoot.className = 'milow-floating';
    floatingRoot.innerHTML = `
      <section class="milow-panel" data-milow-panel hidden
               role="dialog" aria-modal="false"
               aria-label="Milow, assistant du ménage">
        <button type="button" class="milow-panel-close" data-milow-close
                aria-label="Fermer Milow">×</button>
        <div data-milow-floating-chat></div>
      </section>
      <button type="button" class="milow-fab" data-milow-fab
              aria-expanded="false" aria-haspopup="dialog"
              aria-label="Ouvrir Milow, assistant du ménage">
        ${avatarHtml()}<span class="milow-fab-label">Milow</span>
      </button>`;
    document.body.appendChild(floatingRoot);
    registerAvatars(floatingRoot);
    const panel = floatingRoot.querySelector('[data-milow-panel]');
    const fab = floatingRoot.querySelector('[data-milow-fab]');
    const close = floatingRoot.querySelector('[data-milow-close]');
    let chat = null;
    function toggle(open) {
      const willOpen = typeof open === 'boolean' ? open : panel.hidden;
      panel.hidden = !willOpen;
      fab.setAttribute('aria-expanded', willOpen ? 'true' : 'false');
      floatingRoot.classList.toggle('is-open', willOpen);
      if (willOpen) {
        if (!chat) {
          chat = buildChat(
            floatingRoot.querySelector('[data-milow-floating-chat]'),
            { compact: true });
        }
        chat.focus();
      } else {
        fab.focus();
      }
    }
    fab.addEventListener('click', () => toggle());
    close.addEventListener('click', () => toggle(false));
    floatingRoot.addEventListener('keydown', (event) => {
      if (event.key === 'Escape' && !panel.hidden) toggle(false);
    });
    floatingRoot.milowToggle = toggle;
    return floatingRoot;
  }

  function unmountFloating() {
    if (floatingRoot) {
      floatingRoot.remove();
      floatingRoot = null;
    }
  }

  window.MilowAssistant = { mountFloating, unmountFloating, buildChat };

  function register() {
    if (window.GestiModules) {
      window.GestiModules.register('milow', { mount, mountFloating, unmountFloating });
    }
  }
  register();
  document.addEventListener('gestimenage:modules-ready', register);
})();
