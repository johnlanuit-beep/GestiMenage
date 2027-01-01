/* Milow — assistant du ménage, lecture + écriture confirmée.
   Avatar : image exacte de Muse, WebP transparent animé en CSS
   selon l'échange (repos vivant, écoute pendant la frappe,
   réflexion pendant le calcul, réussite, clarification,
   incompréhension douce, salutation, au revoir). Aucune vidéo :
   les vidéos du MVP avaient perdu leur alpha (carré violet sur
   iPad/Safari). Aucun fond opaque, aucun carré, fond clair comme
   fond sombre, image statique si mouvement réduit. Panneau de
   chat intégré au shell, scroll tactile, propositions de souvenir
   confirmées par Oui/Non dans le chat. Écriture confirmée : carte
   de validation montrant exactement ce qui sera écrit (opération
   simple, plan d'entretien fait, note ou échéance), champs
   corrigeables, confirmation explicite, annulation tracée ; en
   démo, carte fictive simulée sans aucune écriture. */
(function () {
  'use strict';

  const ASSET_BASE = '/modules/milow/assets/';
  const AVATAR_IMG = ASSET_BASE + 'milow.webp';
  const AVATAR_ALT = 'Milow, personnage crème pelucheux en pull et short '
    + 'en maille verte, avec des lunettes de soleil noires';
  let reducedMotion = Boolean(window.matchMedia
    && window.matchMedia('(prefers-reduced-motion: reduce)').matches);
  if (window.matchMedia) {
    const motionQuery = window.matchMedia(
      '(prefers-reduced-motion: reduce)');
    const onMotionChange = (event) => { reducedMotion = event.matches; };
    if (motionQuery.addEventListener) {
      motionQuery.addEventListener('change', onMotionChange);
    }
  }

  /* Machine à états de l'avatar, sobre et transparente : l'image
     exacte ne change jamais, seuls le geste CSS et un petit accent
     typographique transparent ( ?, ✓, ··· ) racontent l'échange.
     Les états transitoires reviennent seuls au repos vivant. */
  const AVATAR_STATES = ['idle', 'listening', 'thinking', 'success',
    'question', 'error', 'greeting', 'farewell'];
  let busyCount = 0;
  let avatarState = 'idle';
  let avatarStateTimer = null;
  let listeningTimer = null;

  function applyAvatarState() {
    document.querySelectorAll('.milow-floating, .milow-chat, .module-milow')
      .forEach((el) => {
        el.dataset.milowState = avatarState;
        el.classList.toggle('is-working', busyCount > 0);
      });
  }

  function setAvatarState(state, holdMs) {
    if (!AVATAR_STATES.includes(state)) state = 'idle';
    avatarState = state;
    if (avatarStateTimer) {
      clearTimeout(avatarStateTimer);
      avatarStateTimer = null;
    }
    applyAvatarState();
    if (holdMs && state !== 'idle') {
      avatarStateTimer = setTimeout(() => {
        avatarStateTimer = null;
        if (busyCount === 0) setAvatarState('idle');
      }, holdMs);
    }
    return avatarState;
  }

  /* Avatar : image exacte transparente partout, animée en CSS.
     Aucun fond, aucune bordure, aucun carré, sur tous navigateurs.
     L'accent est un glyphe transparent, jamais un badge opaque. */
  function avatarHtml(extraClass) {
    const cls = 'milow-avatar-media milow-avatar-animated'
      + (extraClass ? ' ' + extraClass : '');
    return `<span class="milow-avatar-stage" aria-hidden="true">`
      + `<img class="${cls}" src="${AVATAR_IMG}" alt="" `
      + `draggable="false">`
      + `<span class="milow-avatar-accent" aria-hidden="true"></span>`
      + `</span>`;
  }

  function avatarImgHtml(extraClass) {
    return avatarHtml(extraClass);
  }

  function setBusy(delta) {
    busyCount = Math.max(0, busyCount + delta);
    if (delta > 0) setAvatarState('thinking');
    else if (busyCount === 0 && avatarState === 'thinking') {
      setAvatarState('idle');
    } else applyAvatarState();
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


  /* Carte de validation d'écriture confirmée : exactement ce qui
     sera écrit, champs corrigeables au tactile (zones >= 44px),
     confirmation explicite, « ne rien écrire », puis annulation
     tracée après écriture. En démo, tout est simulé localement :
     aucun appel d'écriture, rien n'est enregistré. */
  function writeCardHtml(proposal) {
    if (!proposal) return '';
    const fields = (proposal.fields || []).map((field) => {
      const id = 'milow-write-' + proposal.id + '-' + field.name;
      let control = '';
      if (field.type === 'readonly') {
        control = `<span class="milow-write-readonly">${esc(field.value)}</span>`;
      } else if (field.type === 'select') {
        const options = (field.options || []).map((option) =>
          `<option value="${esc(option.value)}"`
          + (String(option.value) === String(field.value) ? ' selected' : '')
          + `>${esc(option.label)}</option>`).join('');
        control = `<select id="${esc(id)}" data-milow-write-field="${esc(field.name)}">${options}</select>`;
      } else {
        const inputType = field.type === 'number' ? 'number'
          : field.type === 'date' ? 'date' : 'text';
        const step = field.type === 'number' ? ' step="0.01" min="0" inputmode="decimal"' : '';
        control = `<input id="${esc(id)}" type="${inputType}"${step} `
          + `data-milow-write-field="${esc(field.name)}" `
          + `value="${esc(field.value ?? '')}">`;
      }
      const help = field.help
        ? `<small class="milow-write-help">${esc(field.help)}</small>` : '';
      return `<div class="milow-write-field">
        <label for="${esc(id)}">${esc(field.label)}</label>
        ${control}${help}</div>`;
    }).join('');
    const warnings = (proposal.warnings || []).map((warning) =>
      `<p class="milow-write-warning" role="note">${esc(warning)}</p>`).join('');
    const demo = proposal.demo
      ? '<p class="milow-write-demo">Démo fictive : confirmer simule '
        + 'l’écriture, rien n’est enregistré.</p>' : '';
    return `<section class="milow-write-card" data-milow-write-card="${esc(proposal.id)}"
        aria-label="Carte de validation : ${esc(proposal.title || 'écriture Milow')}">
      <h4>${esc(proposal.title || 'Écriture à valider')}</h4>
      <p class="milow-write-description">${esc(proposal.description || '')}</p>
      ${warnings}${demo}
      <div class="milow-write-fields">${fields}</div>
      <p class="milow-write-note">Rien n’est écrit sans votre confirmation.
        L’écriture sera journalisée et annulable.</p>
      <div class="milow-write-actions">
        <button type="button" class="button button-primary milow-write-confirm"
                data-milow-write-confirm>${esc(proposal.confirm_label || 'Confirmer')}</button>
        <button type="button" class="button button-quiet milow-write-cancel"
                data-milow-write-cancel>${esc(proposal.cancel_label || 'Ne rien écrire')}</button>
      </div>
      <p class="milow-write-status" data-milow-write-status role="status"></p>
    </section>`;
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
    const deduction = answer.deduction && answer.deduction.label
      ? `<p class="milow-deduction is-${esc(answer.deduction.certainty || 'inconnu')}">`
        + `<span class="milow-deduction-label">${esc(answer.deduction.label)}</span>`
        + ((answer.deduction.evidence || []).length
          ? `<span class="milow-deduction-evidence">${esc(answer.deduction.evidence.join(' ; '))}</span>`
          : '')
        + `</p>` : '';
    return `<p class="milow-answer-text">${esc(answer.text)}</p>
      ${deduction}
      ${tableHtml(answer.table)}${chartHtml(answer.chart)}${sources}
      ${writeCardHtml(answer.write_proposal)}${proposal}${followUp}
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
            <small>Assistant du ménage · écriture confirmée</small>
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
        setAvatarState('success', 2000);
      } catch (error) {
        setAvatarState('error', 2400);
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
        /* Réussite, clarification, incompréhension douce,
           salutation ou au revoir : l'état vient du moteur. */
        setAvatarState(answer.avatar_state
          || (answer.proposal ? 'question' : 'success'), 2400);
        waiting.querySelector('.milow-bubble').innerHTML = answerHtml(answer, text);
        const pdfButton = waiting.querySelector('[data-milow-pdf]');
        if (pdfButton) {
          pdfButton.addEventListener('click', () => exportPdf(text, pdfButton));
        }

        const writeCard = waiting.querySelector('[data-milow-write-card]');
        if (writeCard && answer.write_proposal) {
          const proposal = answer.write_proposal;
          const status = writeCard.querySelector('[data-milow-write-status]');
          const setCardBusy = (busy) => {
            writeCard.querySelectorAll('button, input, select')
              .forEach((el) => { el.disabled = busy; });
          };
          const collectFields = () => {
            const fields = {};
            writeCard.querySelectorAll('[data-milow-write-field]')
              .forEach((el) => {
                fields[el.dataset.milowWriteField] =
                  el.type === 'number' ? Number(el.value) : el.value;
              });
            return fields;
          };
          const showUndo = () => {
            const actions = writeCard.querySelector('.milow-write-actions');
            actions.innerHTML = '<button type="button" '
              + 'class="button button-quiet milow-write-undo" '
              + 'data-milow-write-undo>Annuler cette écriture</button>';
            actions.querySelector('[data-milow-write-undo]')
              .addEventListener('click', async (event) => {
                event.target.disabled = true;
                if (proposal.demo) {
                  status.textContent = 'Simulation démo : écriture '
                    + 'annulée, rien n’avait été enregistré.';
                  setAvatarState('success', 2000);
                  return;
                }
                setAvatarState('thinking');
                try {
                  const result = await apiJson(
                    '/api/modules/milow/write/' + proposal.id + '/undo',
                    { method: 'POST', body: JSON.stringify({}) });
                  status.textContent = result.message || 'Écriture annulée.';
                  setAvatarState('success', 2000);
                } catch (error) {
                  event.target.disabled = false;
                  status.textContent = error.message;
                  setAvatarState('error', 2400);
                }
              });
          };
          writeCard.querySelector('[data-milow-write-confirm]')
            .addEventListener('click', async () => {
              if (proposal.demo) {
                setCardBusy(true);
                status.textContent = 'Simulation démo : « '
                  + (proposal.description || 'écriture')
                  + ' » serait enregistrée après confirmation. '
                  + 'Rien n’a été écrit.';
                setAvatarState('success', 2000);
                showUndo();
                return;
              }
              setCardBusy(true);
              setAvatarState('thinking');
              try {
                const result = await apiJson(
                  '/api/modules/milow/write/' + proposal.id + '/confirm',
                  { method: 'POST',
                    body: JSON.stringify({ fields: collectFields() }) });
                status.textContent = result.message || 'C’est écrit.';
                setAvatarState('success', 2400);
                showUndo();
                document.dispatchEvent(new CustomEvent(
                  'milow:write-confirmed'));
              } catch (error) {
                setCardBusy(false);
                status.textContent = error.message;
                setAvatarState('error', 2400);
              }
            });
          writeCard.querySelector('[data-milow-write-cancel]')
            .addEventListener('click', async () => {
              if (proposal.demo) {
                setCardBusy(true);
                status.textContent = 'Entendu, je n’écris rien '
                  + '(démo fictive).';
                setAvatarState('idle');
                return;
              }
              setCardBusy(true);
              try {
                const result = await apiJson(
                  '/api/modules/milow/write/' + proposal.id + '/cancel',
                  { method: 'POST', body: JSON.stringify({}) });
                status.textContent = result.message
                  || 'Proposition annulée.';
                setAvatarState('idle');
              } catch (error) {
                setCardBusy(false);
                status.textContent = error.message;
                setAvatarState('error', 2400);
              }
            });
        }
        if (answer.follow_up) discoveryAsked = true;
        waiting.querySelectorAll('[data-milow-confirm]').forEach((button) => {
          button.addEventListener('click', async () => {
            const accepted = button.dataset.milowConfirm === 'yes';
            waiting.querySelectorAll('[data-milow-confirm]')
              .forEach((b) => { b.disabled = true; });
            if (!accepted) {
              setAvatarState('idle');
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
              setAvatarState('success', 2000);
              addMessage('milow',
                `<p class="milow-answer-text">${esc(result.message || 'C’est fait.')}</p>`,
                { forceScroll: true });
              document.dispatchEvent(new CustomEvent(
                'milow:memories-changed'));
            } catch (error) {
              setAvatarState('error', 2400);
              addMessage('milow',
                `<p class="milow-answer-text">${esc(error.message)}</p>`,
                { forceScroll: true });
            }
          });
        });
        if (answer.suggestions) renderSuggestions(answer.suggestions);
      } catch (error) {
        setAvatarState('error', 2600);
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

    /* Écoute : Milow se penche pendant que l'utilisateur écrit,
       puis revient au repos vivant après une courte pause. */
    input.addEventListener('input', () => {
      if (busyCount > 0) return;
      if (listeningTimer) clearTimeout(listeningTimer);
      if (input.value.trim()) {
        setAvatarState('listening');
        listeningTimer = setTimeout(() => {
          listeningTimer = null;
          if (busyCount === 0 && avatarState === 'listening') {
            setAvatarState('idle');
          }
        }, 1600);
      } else if (avatarState === 'listening') {
        setAvatarState('idle');
      }
    });
    input.addEventListener('blur', () => {
      if (avatarState === 'listening' && busyCount === 0) {
        setAvatarState('idle');
      }
    });

    setAvatarState('greeting', 2200);
    addMessage('milow',
      '<p class="milow-answer-text">Bonjour, je suis Milow, l’assistant de votre ménage. ' +
      'Je réponds chiffres à l’appui, je connais les liens ' +
      'encodés du foyer, et je peux préparer une écriture simple ' +
      'que vous validez sur une carte avant tout enregistrement. ' +
      'Posez-moi une question, ou choisissez-en une ci-dessous.</p>');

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
        'Qui est mon conjoint ?',
        'Qui vit dans le foyer ?',
        'Quel est le solde total de nos comptes ?',
        'Combien avons-nous dépensé ce mois-ci ?',
      ]));

    return {
      ask,
      farewell: () => {
        const last = messages.lastElementChild;
        if (!last || !last.textContent.includes('À bientôt')) {
          addMessage('milow',
            '<p class="milow-answer-text">À bientôt ! Je reste là '
            + 'quand vous voudrez.</p>');
        }
      },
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
    host.dataset.milowState = avatarState;
    setAvatarState('greeting', 2200);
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
    floatingRoot.dataset.milowState = avatarState;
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
        /* Salutation à l'ouverture, petit geste transparent. */
        setAvatarState('greeting', 2200);
        if (!chat) {
          chat = buildChat(
            floatingRoot.querySelector('[data-milow-floating-chat]'),
            { compact: true });
        } else {
          /* Réouverture : on retrouve la conversation où on
             l'avait laissée, sans relancer de demande. */
          chat.restoreScroll();
        }
        applyAvatarState();
      } else {
        /* Au revoir à la fermeture : geste sur l'avatar flottant
           et mot doux retrouvé à la réouverture, sans persistance. */
        if (chat) {
          chat.farewell();
          chat.saveScroll();
        }
        setAvatarState('farewell', 2400);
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

  window.MilowAssistant = {
    mountFloating, unmountFloating, buildChat,
    setAvatarState, AVATAR_STATES,
    getAvatarState: () => avatarState,
  };

  function register() {
    if (window.GestiModules) {
      window.GestiModules.register('milow', { mount, mountFloating, unmountFloating });
    }
  }
  register();
  document.addEventListener('gestimenage:modules-ready', register);
})();
