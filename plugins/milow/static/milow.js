/* Milow — assistant du ménage, lecture seule.
   Avatar : image exacte de Muse, WebP transparent animé en CSS
   (flottement doux, plus vif pendant la réponse). Aucune vidéo :
   les vidéos du MVP avaient perdu leur alpha (carré violet sur
   iPad/Safari). Panneau de chat intégré au shell, scroll tactile,
   propositions de souvenir confirmées par Oui/Non dans le chat.
   Aucune écriture dans les données du ménage. */
(function () {
  'use strict';

  const ASSET_BASE = '/modules/milow/assets/';
  const AVATAR_IMG = ASSET_BASE + 'milow.webp';
  const AVATAR_ALT = 'Milow, personnage crème pelucheux en pull et short '
    + 'en maille verte, avec des lunettes de soleil noires';
  const reducedMotion = window.matchMedia
    && window.matchMedia('(prefers-reduced-motion: reduce)').matches;

  /* État global : Milow « travaille » pendant qu'une réponse se
     prépare ; l'animation CSS de l'image s'accélère, sans vidéo. */
  let busyCount = 0;

  /* Avatar : image exacte transparente partout, animée en CSS.
     Aucun fond, aucune bordure, aucun carré, sur tous navigateurs. */
  function avatarHtml(extraClass) {
    const cls = 'milow-avatar-media milow-avatar-animated'
      + (extraClass ? ' ' + extraClass : '');
    return `<img class="${cls}" src="${AVATAR_IMG}" alt="" `
      + `aria-hidden="true" draggable="false">`;
  }

  function avatarImgHtml(extraClass) {
    return avatarHtml(extraClass);
  }

  function setBusy(delta) {
    busyCount = Math.max(0, busyCount + delta);
    document.querySelectorAll('.milow-floating, .milow-chat, .module-milow')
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
    const proposal = answer.proposal
      ? `<div class="milow-proposal" role="group"
              aria-label="${esc(answer.proposal.text || 'Proposition de Milow')}">
           <button type="button" class="button button-primary"
                   data-milow-confirm="yes">${esc(answer.proposal.confirm_label || 'Oui')}</button>
           <button type="button" class="button button-quiet"
                   data-milow-confirm="no">${esc(answer.proposal.refuse_label || 'Non merci')}</button>
         </div>` : '';
    const followUp = answer.follow_up
      ? `<p class="milow-follow-up">${esc(answer.follow_up)}</p>` : '';
    return `<p class="milow-answer-text">${esc(answer.text)}</p>
      ${tableHtml(answer.table)}${chartHtml(answer.chart)}${sources}
      ${proposal}${followUp}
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
        <div class="milow-messages-wrap">
          <div class="milow-messages" data-milow-messages role="log"
               tabindex="0"
               aria-live="polite" aria-label="Conversation avec Milow"></div>
          <button type="button" class="milow-scroll-down" data-milow-scroll-down
                  hidden aria-label="Descendre au dernier message">
            ↓ Derniers messages</button>
        </div>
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
    const scrollDown = container.querySelector('[data-milow-scroll-down]');
    let discoveryAsked = false;
    let savedScrollTop = null;
    let userScrolledUpWhileWaiting = false;

    /* Scroll tactile : on ne force le bas que si l'utilisateur y est
       déjà (ou vient d'envoyer) ; sinon bouton « descendre ». */
    function nearBottom() {
      return messages.scrollHeight - messages.scrollTop
        - messages.clientHeight < 90;
    }
    function scrollToBottom(smooth) {
      messages.scrollTo({
        top: messages.scrollHeight,
        behavior: smooth && !reducedMotion ? 'smooth' : 'auto',
      });
      if (scrollDown) scrollDown.hidden = true;
    }
    function refreshScrollDown() {
      if (scrollDown) scrollDown.hidden = nearBottom();
    }
    messages.addEventListener('scroll', () => {
      if (busyCount > 0 && !nearBottom()) {
        userScrolledUpWhileWaiting = true;
      }
      refreshScrollDown();
    }, { passive: true });
    if (scrollDown) {
      scrollDown.addEventListener('click', () => scrollToBottom(true));
    }
    /* Clavier virtuel iPad : la zone visible rétrécit, on garde le
       dernier message en vue si l'utilisateur était en bas. */
    if (window.visualViewport) {
      let wasNearBottom = true;
      window.visualViewport.addEventListener('resize', () => {
        document.documentElement.style.setProperty(
          '--milow-viewport-height',
          window.visualViewport.height + 'px');
        if (wasNearBottom) scrollToBottom(false);
        wasNearBottom = nearBottom();
      });
    }

    function addMessage(role, html, options) {
      const stick = nearBottom() || (options && options.forceScroll);
      const bubble = document.createElement('div');
      bubble.className = `milow-message is-${role}`;
      if (role === 'milow') {
        bubble.innerHTML = `<span class="milow-message-avatar" aria-hidden="true">${avatarImgHtml()}</span><div class="milow-bubble">${html}</div>`;
      } else {
        bubble.innerHTML = `<div class="milow-bubble">${html}</div>`;
      }
      messages.appendChild(bubble);
      if (stick) scrollToBottom(false);
      else refreshScrollDown();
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
      addMessage('user', `<p class="milow-answer-text">${esc(text)}</p>`,
        { forceScroll: true });
      input.value = '';
      userScrolledUpWhileWaiting = false;
      const waiting = addMessage('milow',
        '<p class="milow-answer-text milow-waiting">Je regarde vos données…</p>',
        { forceScroll: true });
      setBusy(1);
      try {
        const data = await apiJson('/api/modules/milow/ask', {
          method: 'POST',
          body: JSON.stringify({
            question: text, discovery_asked: discoveryAsked }),
        });
        const answer = data.answer || {};
        waiting.querySelector('.milow-bubble').innerHTML = answerHtml(answer, text);
        const pdfButton = waiting.querySelector('[data-milow-pdf]');
        if (pdfButton) {
          pdfButton.addEventListener('click', () => exportPdf(text, pdfButton));
        }
        if (answer.follow_up) discoveryAsked = true;
        waiting.querySelectorAll('[data-milow-confirm]').forEach((button) => {
          button.addEventListener('click', async () => {
            const accepted = button.dataset.milowConfirm === 'yes';
            waiting.querySelectorAll('[data-milow-confirm]')
              .forEach((b) => { b.disabled = true; });
            if (!accepted) {
              addMessage('milow',
                '<p class="milow-answer-text">Entendu, je ne retiens '
                + 'rien. Vous pourrez changer d’avis quand vous '
                + 'voudrez.</p>', { forceScroll: true });
              return;
            }
            try {
              const result = await apiJson('/api/modules/milow/confirm', {
                method: 'POST',
                body: JSON.stringify({
                  action: (answer.proposal || {}).payload || {} }),
              });
              addMessage('milow',
                `<p class="milow-answer-text">${esc(result.message || 'C’est fait.')}</p>`,
                { forceScroll: true });
              document.dispatchEvent(new CustomEvent(
                'milow:memories-changed'));
            } catch (error) {
              addMessage('milow',
                `<p class="milow-answer-text">${esc(error.message)}</p>`,
                { forceScroll: true });
            }
          });
        });
        if (answer.suggestions) renderSuggestions(answer.suggestions);
      } catch (error) {
        waiting.querySelector('.milow-bubble').innerHTML =
          `<p class="milow-answer-text">${esc(error.message)}</p>`;
      } finally {
        setBusy(-1);
      }
      /* Réponse à sa propre question : on descend jusqu'aux boutons
         de confirmation, sauf si l'utilisateur a volontairement
         remonté l'historique pendant l'attente. */
      if (!userScrolledUpWhileWaiting) scrollToBottom(false);
      else refreshScrollDown();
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
        (data.history || []).slice(-30).forEach((entry) => {
          if (entry.role === 'user') {
            addMessage('user', `<p class="milow-answer-text">${esc(entry.text)}</p>`);
          } else if (entry.role === 'milow') {
            addMessage('milow', `<p class="milow-answer-text">${esc(entry.text)}</p>`);
          }
        });
        scrollToBottom(false);
      })
      .catch(() => renderSuggestions([
        'Quel est le solde total de nos comptes ?',
        'Combien avons-nous dépensé ce mois-ci ?',
        'Fais-moi un résumé du ménage',
      ]));

    return {
      ask,
      focus: () => input.focus({ preventScroll: true }),
      saveScroll: () => { savedScrollTop = messages.scrollTop; },
      restoreScroll: () => {
        if (savedScrollTop !== null) {
          messages.scrollTop = savedScrollTop;
          refreshScrollDown();
        }
      },
    };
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

    /* Souvenirs : liste transparente, suppression unitaire ou totale,
       interrupteur des questions de découverte. */
    const memoriesBox = host.querySelector('[data-milow-memories]');
    const memoriesStatus = host.querySelector(
      '[data-milow-memories-status]');
    const clearMemories = host.querySelector(
      '[data-milow-clear-memories]');
    const discoveryToggle = host.querySelector('[data-milow-discovery]');
    function renderMemories(memories) {
      if (!memoriesBox) return;
      if (!memories || !memories.length) {
        memoriesBox.innerHTML = '<p class="milow-settings-text">'
          + 'Aucun souvenir pour l’instant. Dites à Milow '
          + '« souviens-toi que… » pour commencer.</p>';
        return;
      }
      memoriesBox.innerHTML = '<ul class="milow-memory-list">'
        + memories.map((memory) => `<li>
            <span class="milow-memory-text">${esc(memory.text)}</span>
            <small>${esc(String(memory.created_at || '').slice(0, 10))}
              · ${memory.source === 'explicite'
                ? 'dit explicitement' : 'confirmé dans le chat'}</small>
            <button type="button" class="button button-quiet"
                    data-milow-forget="${esc(memory.id)}"
                    ${ctx && ctx.readOnly ? 'disabled' : ''}
                    aria-label="Oublier ce souvenir">Oublier</button>
          </li>`).join('') + '</ul>';
      memoriesBox.querySelectorAll('[data-milow-forget]')
        .forEach((button) => {
          button.addEventListener('click', async () => {
            try {
              const result = await apiJson(
                '/api/modules/milow/memories/'
                + button.dataset.milowForget, { method: 'DELETE' });
              renderMemories(result.memories || []);
              if (memoriesStatus) {
                memoriesStatus.textContent = result.message || '';
              }
            } catch (error) {
              if (memoriesStatus) {
                memoriesStatus.textContent = error.message;
              }
            }
          });
        });
    }
    function refreshMemories() {
      apiJson('/api/modules/milow/summary').then((data) => {
        renderMemories(data.memories || []);
        if (discoveryToggle && data.identity) {
          discoveryToggle.checked = Boolean(
            data.identity.discovery_enabled);
        }
      }).catch(() => {});
    }
    if (ctx && ctx.readOnly) {
      if (clearMemories) clearMemories.disabled = true;
      if (discoveryToggle) discoveryToggle.disabled = true;
      if (memoriesStatus) {
        memoriesStatus.textContent = 'Mode démo : souvenirs fictifs, '
          + 'rien n’est enregistré.';
      }
    }
    if (clearMemories) {
      clearMemories.addEventListener('click', async () => {
        try {
          const result = await apiJson('/api/modules/milow/memories',
            { method: 'DELETE' });
          renderMemories(result.memories || []);
          if (memoriesStatus) {
            memoriesStatus.textContent = result.message || '';
          }
        } catch (error) {
          if (memoriesStatus) memoriesStatus.textContent = error.message;
        }
      });
    }
    if (discoveryToggle) {
      discoveryToggle.addEventListener('change', async () => {
        try {
          await apiJson('/api/modules/milow/prefs', {
            method: 'PUT',
            body: JSON.stringify({
              discovery_enabled: discoveryToggle.checked }),
          });
          if (memoriesStatus) {
            memoriesStatus.textContent = discoveryToggle.checked
              ? 'Milow peut poser une question de découverte par '
                + 'conversation.'
              : 'Milow ne posera plus de question de découverte.';
          }
        } catch (error) {
          if (memoriesStatus) memoriesStatus.textContent = error.message;
        }
      });
    }
    document.addEventListener('milow:memories-changed', refreshMemories);
    refreshMemories();
    return function cleanup() {
      document.removeEventListener(
        'milow:memories-changed', refreshMemories);
    };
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
        } else {
          /* Réouverture : on retrouve la conversation où on
             l'avait laissée, sans relancer de demande. */
          chat.restoreScroll();
        }
      } else {
        if (chat) chat.saveScroll();
        fab.focus({ preventScroll: true });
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
