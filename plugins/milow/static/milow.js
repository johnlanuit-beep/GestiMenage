/* Milow — assistant du ménage, lecture seule (MVP).
   Avatar flottant pomme verte + lunettes de soleil (SVG/CSS),
   panneau de chat intégré au shell et vue module complète.
   Aucune écriture dans les données du ménage : Milow pose des
   questions au moteur local et affiche texte, tableaux, graphique,
   liens et sources. Voix : bouton désactivé, phase suivante. */
(function () {
  'use strict';

  const AVATAR_SVG = `
    <svg class="milow-avatar-svg" viewBox="0 0 64 64" role="img"
         aria-label="Milow, pomme verte avec lunettes de soleil">
      <path d="M32 14c1-5 5-8 10-8 0 6-4 10-10 10z" fill="#3d9c76"/>
      <path d="M32 16c-2-3-6-5-10-5C13 11 8 19 8 29c0 12 9 25 16 25 3 0 5-1 8-1s5 1 8 1c7 0 16-13 16-25 0-10-5-18-14-18-4 0-8 2-10 5z"
            fill="#8ed081"/>
      <path d="M32 16c0-4 1-7 3-10" fill="none" stroke="#6b4f2a"
            stroke-width="3" stroke-linecap="round"/>
      <g class="milow-glasses">
        <rect x="12" y="27" width="17" height="11" rx="5" fill="#20312a"/>
        <rect x="35" y="27" width="17" height="11" rx="5" fill="#20312a"/>
        <path d="M29 30h6M12 29l-4-2M52 29l4-2" stroke="#20312a"
              stroke-width="3" stroke-linecap="round" fill="none"/>
        <path d="M16 30l5 5M39 30l5 5" stroke="#ffffff" stroke-width="2"
              stroke-linecap="round" opacity=".55"/>
      </g>
      <path d="M25 45c2 3 5 4 7 4s5-1 7-4" fill="none" stroke="#20312a"
            stroke-width="3" stroke-linecap="round"/>
      <circle cx="17" cy="42" r="3.5" fill="#f4a9a0" opacity=".8"/>
      <circle cx="47" cy="42" r="3.5" fill="#f4a9a0" opacity=".8"/>
    </svg>`;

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
          <span class="milow-head-avatar" aria-hidden="true">${AVATAR_SVG}</span>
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

    const messages = container.querySelector('[data-milow-messages]');
    const suggestionsBox = container.querySelector('[data-milow-suggestions]');
    const form = container.querySelector('[data-milow-form]');
    const input = container.querySelector('[data-milow-input]');

    function addMessage(role, html) {
      const bubble = document.createElement('div');
      bubble.className = `milow-message is-${role}`;
      if (role === 'milow') {
        bubble.innerHTML = `<span class="milow-message-avatar" aria-hidden="true">${AVATAR_SVG}</span><div class="milow-bubble">${html}</div>`;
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
        ${AVATAR_SVG}<span class="milow-fab-label">Milow</span>
      </button>`;
    document.body.appendChild(floatingRoot);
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
