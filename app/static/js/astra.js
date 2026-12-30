/* Phase 10B: Finvora AI chat frontend controller */
(function () {
  "use strict";

  document.addEventListener("DOMContentLoaded", initAstra);

  function initAstra() {
    const bootstrapEl = document.getElementById("astra-bootstrap");
    if (!bootstrapEl) {
      return;
    }
    let bootstrapData = {};
    try {
      bootstrapData = JSON.parse(bootstrapEl.textContent || "{}");
    } catch (_error) {
      bootstrapData = {};
    }

    const els = {
      shell: document.getElementById("astraApp"),
      historyPanel: document.getElementById("astraHistoryPanel"),
      historyBackdrop: document.getElementById("astraHistoryBackdrop"),
      historyToggle: document.getElementById("astraHistoryToggle"),
      historyClose: document.getElementById("astraHistoryClose"),
      conversationList: document.getElementById("astraConversationList"),
      historyEmpty: document.getElementById("astraHistoryEmpty"),
      newChatBtn: document.getElementById("astraNewChatBtn"),
      clearHistoryBtn: document.getElementById("astraClearHistoryBtn"),
      retentionSelect: document.getElementById("astraRetentionSelect"),
      languageSelect: document.getElementById("astraLanguageSelect"),
      providerStatus: document.getElementById("astraProviderStatus"),
      providerStatusText: document.getElementById("astraProviderStatusText"),
      fallbackStatus: document.getElementById("astraFallbackStatus"),
      cloudStatusText: document.getElementById("astraCloudStatusText"),
      statusNotice: document.getElementById("astraStatusNotice"),
      errorBanner: document.getElementById("astraErrorBanner"),
      errorBannerText: document.getElementById("astraErrorBannerText"),
      errorDismiss: document.getElementById("astraErrorDismiss"),
      messages: document.getElementById("astraMessages"),
      welcome: document.getElementById("astraWelcome"),
      suggestions: document.getElementById("astraSuggestions"),
      typingBar: document.getElementById("astraTypingBar"),
      typingText: document.getElementById("astraTypingText"),
      composerForm: document.getElementById("astraComposerForm"),
      input: document.getElementById("astraInput"),
      charCount: document.getElementById("astraCharCount"),
      sendBtn: document.getElementById("astraSendBtn"),
      stopBtn: document.getElementById("astraStopBtn"),
      stopInlineBtn: document.getElementById("astraStopInlineBtn"),
      sidebarToggle: document.getElementById("astraSidebarToggle"),
      fullscreenToggle: document.getElementById("astraFullscreenToggle"),
      clearContextBtn: document.getElementById("astraClearContextBtn"),
      renameModalEl: document.getElementById("astraRenameModal"),
      renameForm: document.getElementById("astraRenameForm"),
      renameInput: document.getElementById("astraRenameInput"),
      renameError: document.getElementById("astraRenameError"),
      renameSubmit: document.getElementById("astraRenameSubmit"),
      confirmModalEl: document.getElementById("astraConfirmModal"),
      confirmTitle: document.getElementById("astraConfirmModalLabel"),
      confirmMessage: document.getElementById("astraConfirmMessage"),
      confirmButton: document.getElementById("astraConfirmButton"),
      phaseStatus: document.getElementById("astraPhaseStatus"),
      phaseStatusText: document.getElementById("astraPhaseStatusText"),
      voiceListeningStatus: document.getElementById("astraVoiceListeningStatus"),
      retryStatusBtn: document.getElementById("astraRetryStatusBtn"),
      searchInput: document.getElementById("astraSearchInput"),
      archiveFilter: document.getElementById("astraArchiveFilter"),
      scrollBottomBtn: document.getElementById("astraScrollBottomBtn"),
      settingsBtn: document.getElementById("astraSettingsBtn"),
      memoryBtn: document.getElementById("astraMemoryBtn"),
      memoryModalEl: document.getElementById("astraMemoryModal"),
      memoryEnabledToggle: document.getElementById("astraMemoryEnabledToggle"),
      conciseToggle: document.getElementById("astraConciseToggle"),
      currencySelect: document.getElementById("astraCurrencySelect"),
      resetPreferencesBtn: document.getElementById("astraResetPreferencesBtn"),
      memoryList: document.getElementById("astraMemoryList"),
      memoryEmpty: document.getElementById("astraMemoryEmpty"),
      memoryFeedback: document.getElementById("astraMemoryFeedback"),
      memoryKeyInput: document.getElementById("astraMemoryKeyInput"),
      memoryValueInput: document.getElementById("astraMemoryValueInput"),
      memoryKindSelect: document.getElementById("astraMemoryKindSelect"),
      memoryAddBtn: document.getElementById("astraMemoryAddBtn"),
      memoryClearBtn: document.getElementById("astraMemoryClearBtn"),
      voiceSettingsStatus: document.getElementById("astraVoiceSettingsStatus"),
      voiceSettingsTtsToggle: document.getElementById("astraVoiceSettingsTtsToggle"),
      commandMenu: document.getElementById("astraCommandMenu"),
      voiceBtn: document.getElementById("astraVoiceBtn"),
      voiceBar: document.getElementById("astraVoiceBar"),
      voiceBarText: document.getElementById("astraVoiceBarText"),
      voiceTimer: document.getElementById("astraVoiceTimer"),
      voiceStopBtn: document.getElementById("astraVoiceStopBtn"),
      voiceCancelBtn: document.getElementById("astraVoiceCancelBtn"),
      voicePreview: document.getElementById("astraVoicePreview"),
      voicePreviewText: document.getElementById("astraVoicePreviewText"),
      voiceUseBtn: document.getElementById("astraVoiceUseBtn"),
      voiceCancelPreviewBtn: document.getElementById("astraVoiceCancelPreviewBtn"),
      ttsToggle: document.getElementById("astraTtsToggle"),
    };

    const state = {
      conversations: Array.isArray(bootstrapData.conversations)
        ? bootstrapData.conversations
        : [],
      preferences: bootstrapData.preferences || {
        language: "auto",
        history_retention_days: 90,
      },
      status: bootstrapData.status || {},
      suggestions: Array.isArray(bootstrapData.suggestions)
        ? bootstrapData.suggestions
        : [],
      maxMessageChars: Number(bootstrapData.maxMessageChars) || 4000,
      currentConversationId: null,
      isGenerating: false,
      controller: null,
      generationId: null,
      stopRequested: false,
      renameTarget: null,
      confirmAction: null,
      activeAssistantEl: null,
      activeAssistantBubble: null,
      activeAssistantNotes: null,
      activeAssistantText: "",
      hasStreamedToken: false,
      activeCardRendered: false,
      typingTimer: null,
      commands: Array.isArray(bootstrapData.commands)
        ? bootstrapData.commands
        : [],
      memories: [],
      searchQuery: "",
      archiveFilter: "active",
      commandMenuOpen: false,
      commandMatches: [],
      commandIndex: 0,
      ttsEnabled: true,
      audioPlayer: null,
      voice: {
        recording: false,
        mediaRecorder: null,
        stream: null,
        chunks: [],
        startedAt: 0,
        timer: null,
        cancelled: false,
      },
    };
    try {
      state.ttsEnabled =
        window.localStorage.getItem("astra_tts_muted") !== "1";
    } catch (_error) {
      state.ttsEnabled = true;
    }

    const renameModal =
      window.bootstrap && els.renameModalEl
        ? new window.bootstrap.Modal(els.renameModalEl)
        : null;
    const confirmModal =
      window.bootstrap && els.confirmModalEl
        ? new window.bootstrap.Modal(els.confirmModalEl)
        : null;
    const memoryModal =
      window.bootstrap && els.memoryModalEl
        ? new window.bootstrap.Modal(els.memoryModalEl)
        : null;

    // -----------------------------------------------------------------
    // Generic helpers
    // -----------------------------------------------------------------

    function csrfToken() {
      const meta = document.querySelector('meta[name="csrf-token"]');
      return meta ? meta.getAttribute("content") || "" : "";
    }

    function createEl(tag, className, text) {
      const node = document.createElement(tag);
      if (className) {
        node.className = className;
      }
      if (text !== undefined && text !== null) {
        node.textContent = String(text);
      }
      return node;
    }

    function createIcon(iconClass) {
      const icon = document.createElement("i");
      icon.className = "bi " + iconClass;
      icon.setAttribute("aria-hidden", "true");
      return icon;
    }

    async function apiFetch(url, options) {
      const opts = Object.assign({}, options || {});
      const headers = Object.assign(
        { Accept: "application/json" },
        opts.headers || {}
      );
      const token = csrfToken();
      if (token) {
        headers["X-CSRFToken"] = token;
      }
      if (opts.json !== undefined) {
        headers["Content-Type"] = "application/json";
        opts.body = JSON.stringify(opts.json);
      }
      delete opts.json;
      opts.headers = headers;
      opts.credentials = "same-origin";
      const response = await fetch(url, opts);
      let data = {};
      const contentType = response.headers.get("Content-Type") || "";
      if (contentType.indexOf("application/json") !== -1) {
        try {
          data = await response.json();
        } catch (_error) {
          data = {};
        }
      }
      if (!response.ok) {
        const err = new Error(
          data.error || "Request failed. Please try again."
        );
        err.status = response.status;
        err.data = data;
        throw err;
      }
      return data;
    }

    function showError(message) {
      if (!els.errorBanner || !els.errorBannerText) {
        return;
      }
      els.errorBannerText.textContent = message;
      els.errorBanner.classList.remove("d-none");
    }

    function hideError() {
      if (els.errorBanner) {
        els.errorBanner.classList.add("d-none");
      }
    }

    function showStatusNotice(message) {
      if (!els.statusNotice) {
        return;
      }
      if (!message) {
        els.statusNotice.classList.add("d-none");
        els.statusNotice.textContent = "";
        return;
      }
      els.statusNotice.textContent = "";
      const icon = createIcon("bi-info-circle");
      els.statusNotice.appendChild(icon);
      els.statusNotice.appendChild(createEl("span", "", message));
      els.statusNotice.classList.remove("d-none");
    }

    function generateId() {
      if (window.crypto && typeof window.crypto.randomUUID === "function") {
        return window.crypto.randomUUID();
      }
      return (
        "g-" +
        Date.now().toString(36) +
        "-" +
        Math.random().toString(36).slice(2, 12)
      );
    }

    function formatTime(value) {
      if (!value) {
        return "";
      }
      const date = new Date(value);
      if (isNaN(date.getTime())) {
        return "";
      }
      try {
        return date.toLocaleTimeString([], {
          hour: "2-digit",
          minute: "2-digit",
        });
      } catch (_error) {
        return "";
      }
    }

    function setPhaseStatus(label) {
      if (els.phaseStatusText && label) {
        els.phaseStatusText.textContent = label;
      }
    }

    function updateScrollButton() {
      if (!els.scrollBottomBtn || !els.messages) {
        return;
      }
      const distance =
        els.messages.scrollHeight -
        els.messages.scrollTop -
        els.messages.clientHeight;
      els.scrollBottomBtn.classList.toggle("d-none", distance < 220);
    }

    function scrollToBottom(force) {
      if (!els.messages) {
        return;
      }
      if (force) {
        els.messages.scrollTop = els.messages.scrollHeight;
        updateScrollButton();
        return;
      }
      const distance =
        els.messages.scrollHeight -
        els.messages.scrollTop -
        els.messages.clientHeight;
      if (distance < 220) {
        els.messages.scrollTop = els.messages.scrollHeight;
      }
      updateScrollButton();
    }

    // -----------------------------------------------------------------
    // Safe Markdown rendering (DOM text nodes only, never raw HTML)
    // -----------------------------------------------------------------

    function appendInline(parent, text) {
      const chunks = String(text).split(
        /(\*\*[^*\n]+\*\*|`[^`\n]+`|\*[^*\n]+\*)/g
      );
      chunks.forEach(function (chunk) {
        if (!chunk) {
          return;
        }
        if (
          chunk.length > 4 &&
          chunk.slice(0, 2) === "**" &&
          chunk.slice(-2) === "**"
        ) {
          const strong = document.createElement("strong");
          strong.textContent = chunk.slice(2, -2);
          parent.appendChild(strong);
        } else if (
          chunk.length > 2 &&
          chunk.charAt(0) === "`" &&
          chunk.charAt(chunk.length - 1) === "`"
        ) {
          const code = document.createElement("code");
          code.textContent = chunk.slice(1, -1);
          parent.appendChild(code);
        } else if (
          chunk.length > 2 &&
          chunk.charAt(0) === "*" &&
          chunk.charAt(chunk.length - 1) === "*"
        ) {
          const emphasis = document.createElement("em");
          emphasis.textContent = chunk.slice(1, -1);
          parent.appendChild(emphasis);
        } else {
          parent.appendChild(document.createTextNode(chunk));
        }
      });
    }

    function appendTextBlocks(container, text) {
      const lines = String(text).split("\n");
      let index = 0;
      while (index < lines.length) {
        const line = lines[index];
        if (!line.trim()) {
          index += 1;
          continue;
        }
        if (/^#{1,4}\s+/.test(line)) {
          const heading = document.createElement("h4");
          heading.className = "astra-md-heading";
          heading.style.fontSize = "0.98rem";
          heading.style.fontWeight = "700";
          heading.style.margin = "0 0 0.4rem";
          appendInline(heading, line.replace(/^#{1,4}\s+/, ""));
          container.appendChild(heading);
          index += 1;
          continue;
        }
        if (/^\s*[-*]\s+/.test(line)) {
          const list = document.createElement("ul");
          while (index < lines.length && /^\s*[-*]\s+/.test(lines[index])) {
            const item = document.createElement("li");
            appendInline(item, lines[index].replace(/^\s*[-*]\s+/, ""));
            list.appendChild(item);
            index += 1;
          }
          container.appendChild(list);
          continue;
        }
        if (/^\s*\d+[.)]\s+/.test(line)) {
          const list = document.createElement("ol");
          while (
            index < lines.length &&
            /^\s*\d+[.)]\s+/.test(lines[index])
          ) {
            const item = document.createElement("li");
            appendInline(item, lines[index].replace(/^\s*\d+[.)]\s+/, ""));
            list.appendChild(item);
            index += 1;
          }
          container.appendChild(list);
          continue;
        }
        const paragraph = document.createElement("p");
        let firstLine = true;
        while (
          index < lines.length &&
          lines[index].trim() &&
          !/^#{1,4}\s+/.test(lines[index]) &&
          !/^\s*[-*]\s+/.test(lines[index]) &&
          !/^\s*\d+[.)]\s+/.test(lines[index])
        ) {
          if (!firstLine) {
            paragraph.appendChild(document.createElement("br"));
          }
          appendInline(paragraph, lines[index]);
          firstLine = false;
          index += 1;
        }
        container.appendChild(paragraph);
      }
    }

    function renderMarkdown(container, text) {
      while (container.firstChild) {
        container.removeChild(container.firstChild);
      }
      const value = String(text || "").replace(/\r\n/g, "\n");
      if (!value) {
        return;
      }
      const fence = /```([^\n`]*)\n?([\s\S]*?)```/g;
      let lastIndex = 0;
      let match;
      while ((match = fence.exec(value)) !== null) {
        if (match.index > lastIndex) {
          appendTextBlocks(container, value.slice(lastIndex, match.index));
        }
        const pre = document.createElement("pre");
        const code = document.createElement("code");
        if (match[1] && /^[\w+-]+$/.test(match[1].trim())) {
          code.className = "language-" + match[1].trim();
        }
        code.textContent = match[2].replace(/\n$/, "");
        pre.appendChild(code);
        container.appendChild(pre);
        lastIndex = fence.lastIndex;
      }
      if (lastIndex < value.length) {
        appendTextBlocks(container, value.slice(lastIndex));
      }
    }

    // -----------------------------------------------------------------
    // Status, language and retention controls
    // -----------------------------------------------------------------

    function applyProviderStatus(label, ok, provider) {
      if (!els.providerStatus || !els.providerStatusText) {
        return;
      }
      const safeLabel = label || "Rule-based Mode";
      els.providerStatusText.textContent = safeLabel;
      els.providerStatus.classList.toggle(
        "astra-status-online",
        Boolean(ok) && provider !== "rules"
      );
      els.providerStatus.classList.toggle(
        "astra-status-offline",
        !ok && provider !== "rules"
      );
      els.providerStatus.classList.toggle(
        "astra-status-fallback",
        provider === "rules"
      );
      if (els.fallbackStatus) {
        const showFallback =
          provider === "rules" ? false : !ok;
        els.fallbackStatus.classList.toggle("d-none", !showFallback);
      }
    }

    function updateStatus(status) {
      state.status = status || {};
      const label = state.status.label || "Local AI Offline";
      const ok = Boolean(state.status.ok);
      applyProviderStatus(label, ok, state.status.provider);
      if (els.cloudStatusText) {
        els.cloudStatusText.textContent =
          state.status.cloud_label || "Cloud AI Disabled";
      }
      if (!state.isGenerating) {
        const phaseLabel =
          state.status.base_status_label ||
          state.status.status_label ||
          (state.status.local_online
            ? "Ollama Online"
            : state.status.provider === "rules"
              ? "Offline Rules Active"
              : "Connection Unavailable");
        setPhaseStatus(phaseLabel);
      }
      if (els.phaseStatus) {
        els.phaseStatus.classList.toggle(
          "astra-status-online",
          Boolean(state.status.local_online)
        );
        els.phaseStatus.classList.toggle(
          "astra-status-offline",
          !state.status.local_online
        );
      }
      if (els.retryStatusBtn) {
        const showRetry =
          state.status.provider !== "rules" && !state.status.local_online;
        els.retryStatusBtn.classList.toggle("d-none", !showRetry);
      }
      if (els.voiceSettingsStatus && state.status.voice) {
        renderVoiceSettingsStatus(state.status.voice);
      }
      if (
        state.status.provider !== "rules" &&
        state.status.fallback_active
      ) {
        showStatusNotice(
          "Local AI connection unavailable. Offline Rules Active."
        );
      } else if (state.status.provider === "rules") {
        showStatusNotice("Offline Rules Active.");
      } else {
        showStatusNotice("");
      }
    }

    async function retryProviderStatus() {
      if (els.retryStatusBtn) {
        els.retryStatusBtn.disabled = true;
      }
      try {
        const data = await apiFetch("/astra/api/status/refresh", {
          method: "POST",
        });
        if (data && data.status) {
          updateStatus(data.status);
          if (data.status.local_online) {
            showStatusNotice("Ollama Online.");
          } else {
            showError(
              "Local AI is still unavailable. Offline rules remain active."
            );
          }
        }
      } catch (error) {
        showError(error.message || "Could not refresh AI status.");
      } finally {
        if (els.retryStatusBtn) {
          els.retryStatusBtn.disabled = false;
        }
      }
    }

    let statusPollTimer = null;

    async function refreshStatus() {
      try {
        const data = await apiFetch("/astra/api/status");
        if (data && data.status) {
          updateStatus(data.status);
        }
      } catch (_error) {
        /* Keep server-rendered status if refresh fails. */
      }
    }

    function startStatusPolling() {
      if (statusPollTimer) {
        return;
      }
      // Re-check the real provider health periodically so Local AI Online
      // returns automatically when Ollama recovers, without faking status.
      statusPollTimer = window.setInterval(function () {
        if (!document.hidden) {
          refreshStatus();
        }
      }, 15000);
      document.addEventListener("visibilitychange", function () {
        if (!document.hidden) {
          refreshStatus();
        }
      });
      window.addEventListener("focus", refreshStatus);
      window.addEventListener("online", refreshStatus);
    }

    async function saveLanguage() {
      if (!els.languageSelect) {
        return;
      }
      const next = els.languageSelect.value;
      if (next === state.preferences.language) {
        return;
      }
      const previous = state.preferences.language;
      els.languageSelect.disabled = true;
      try {
        const data = await apiFetch("/astra/api/preferences", {
          method: "PATCH",
          json: { language: next },
        });
        state.preferences = data.preferences || state.preferences;
        state.preferences.language = next;
        hideError();
      } catch (error) {
        els.languageSelect.value = previous;
        showError(error.message || "Could not save language preference.");
      } finally {
        els.languageSelect.disabled = false;
      }
    }

    async function saveRetention() {
      if (!els.retentionSelect) {
        return;
      }
      const days = Number(els.retentionSelect.value);
      els.retentionSelect.disabled = true;
      try {
        const data = await apiFetch("/astra/api/preferences", {
          method: "PATCH",
          json: { history_retention_days: days },
        });
        state.preferences = data.preferences || state.preferences;
        hideError();
        await loadConversations();
      } catch (error) {
        showError(error.message || "Could not save retention preference.");
      } finally {
        els.retentionSelect.disabled = false;
      }
    }

    // -----------------------------------------------------------------
    // Conversation history sidebar
    // -----------------------------------------------------------------

    function openHistoryDrawer() {
      if (!els.shell) {
        return;
      }
      els.shell.classList.add("astra-history-open");
      if (els.historyBackdrop) {
        els.historyBackdrop.hidden = false;
      }
      if (els.historyToggle) {
        els.historyToggle.setAttribute("aria-expanded", "true");
      }
    }

    function closeHistoryDrawer() {
      if (!els.shell) {
        return;
      }
      els.shell.classList.remove("astra-history-open");
      if (els.historyBackdrop) {
        els.historyBackdrop.hidden = true;
      }
      if (els.historyToggle) {
        els.historyToggle.setAttribute("aria-expanded", "false");
      }
    }

    function renderConversations() {
      if (!els.conversationList) {
        return;
      }
      while (els.conversationList.firstChild) {
        els.conversationList.removeChild(els.conversationList.firstChild);
      }
      if (!state.conversations.length) {
        if (els.historyEmpty) {
          els.historyEmpty.classList.remove("d-none");
        }
        return;
      }
      if (els.historyEmpty) {
        els.historyEmpty.classList.add("d-none");
      }
      state.conversations.forEach(function (conversation) {
        const item = createEl("div", "astra-conversation-item");
        item.setAttribute("role", "listitem");
        item.dataset.id = String(conversation.id);
        if (state.currentConversationId === conversation.id) {
          item.classList.add("active");
        }

        const main = createEl("button", "astra-conversation-main");
        main.type = "button";
        main.setAttribute(
          "aria-label",
          "Open conversation " + (conversation.title || "New conversation")
        );
        const titleRow = createEl("span", "astra-conv-title-row");
        if (conversation.pinned) {
          const pinMark = createEl("i", "bi bi-pin-angle-fill astra-conv-pin");
          pinMark.setAttribute("aria-hidden", "true");
          titleRow.appendChild(pinMark);
        }
        titleRow.appendChild(
          createEl(
            "span",
            "astra-conv-title",
            conversation.title || "New conversation"
          )
        );
        if (conversation.archived) {
          titleRow.appendChild(
            createEl("span", "astra-conv-badge", "Archived")
          );
        }
        main.appendChild(titleRow);
        const preview =
          conversation.preview ||
          (conversation.message_count
            ? conversation.message_count + " messages"
            : "No messages yet");
        main.appendChild(createEl("span", "astra-conv-preview", preview));
        main.addEventListener("click", function () {
          selectConversation(conversation.id);
        });

        const actions = createEl("div", "astra-conv-actions");

        const pinBtn = createEl("button", "astra-conv-action");
        pinBtn.type = "button";
        pinBtn.title = conversation.pinned
          ? "Unpin conversation"
          : "Pin conversation";
        pinBtn.setAttribute(
          "aria-label",
          pinBtn.title + " " + (conversation.title || "")
        );
        pinBtn.appendChild(
          createIcon(conversation.pinned ? "bi-pin-fill" : "bi-pin-angle")
        );
        pinBtn.addEventListener("click", function (event) {
          event.stopPropagation();
          updateConversationFlag(
            conversation,
            "pinned",
            !conversation.pinned
          );
        });
        actions.appendChild(pinBtn);

        const archiveBtn = createEl("button", "astra-conv-action");
        archiveBtn.type = "button";
        archiveBtn.title = conversation.archived
          ? "Unarchive conversation"
          : "Archive conversation";
        archiveBtn.setAttribute(
          "aria-label",
          archiveBtn.title + " " + (conversation.title || "")
        );
        archiveBtn.appendChild(
          createIcon(
            conversation.archived ? "bi-box-arrow-up" : "bi-archive"
          )
        );
        archiveBtn.addEventListener("click", function (event) {
          event.stopPropagation();
          updateConversationFlag(
            conversation,
            "archived",
            !conversation.archived
          );
        });
        actions.appendChild(archiveBtn);

        const exportBtn = createEl("button", "astra-conv-action");
        exportBtn.type = "button";
        exportBtn.title = "Export conversation";
        exportBtn.setAttribute(
          "aria-label",
          "Export conversation " + (conversation.title || "")
        );
        exportBtn.appendChild(createIcon("bi-download"));
        exportBtn.addEventListener("click", function (event) {
          event.stopPropagation();
          window.location.href =
            "/astra/api/conversations/" +
            encodeURIComponent(conversation.id) +
            "/export?format=md";
        });
        actions.appendChild(exportBtn);

        const renameBtn = createEl("button", "astra-conv-action");
        renameBtn.type = "button";
        renameBtn.title = "Rename conversation";
        renameBtn.setAttribute(
          "aria-label",
          "Rename conversation " + (conversation.title || "")
        );
        renameBtn.appendChild(createIcon("bi-pencil"));
        renameBtn.addEventListener("click", function (event) {
          event.stopPropagation();
          openRenameModal(conversation);
        });

        const deleteBtn = createEl(
          "button",
          "astra-conv-action astra-conv-delete"
        );
        deleteBtn.type = "button";
        deleteBtn.title = "Delete conversation";
        deleteBtn.setAttribute(
          "aria-label",
          "Delete conversation " + (conversation.title || "")
        );
        deleteBtn.appendChild(createIcon("bi-trash3"));
        deleteBtn.addEventListener("click", function (event) {
          event.stopPropagation();
          confirmDeleteConversation(conversation);
        });

        actions.appendChild(renameBtn);
        actions.appendChild(deleteBtn);
        item.appendChild(main);
        item.appendChild(actions);
        els.conversationList.appendChild(item);
      });
    }

    async function updateConversationFlag(conversation, flag, value) {
      try {
        const payload = {};
        payload[flag] = value;
        const data = await apiFetch(
          "/astra/api/conversations/" + encodeURIComponent(conversation.id),
          { method: "PATCH", json: payload }
        );
        const updated = data.conversation || {};
        state.conversations = state.conversations.map(function (item) {
          if (item.id !== conversation.id) {
            return item;
          }
          return Object.assign({}, item, {
            pinned:
              typeof updated.pinned === "boolean"
                ? updated.pinned
                : item.pinned,
            archived:
              typeof updated.archived === "boolean"
                ? updated.archived
                : item.archived,
          });
        });
        await loadConversations();
        hideError();
      } catch (error) {
        showError(error.message || "Could not update conversation.");
      }
    }

    let searchTimer = null;

    async function loadConversations() {
      try {
        const params = [];
        const query = (state.searchQuery || "").trim();
        if (query) {
          params.push("q=" + encodeURIComponent(query));
        }
        if (state.archiveFilter === "active") {
          params.push("archived=false");
        } else if (state.archiveFilter === "archived") {
          params.push("archived=true");
        }
        const url =
          "/astra/api/conversations" +
          (params.length ? "?" + params.join("&") : "");
        const data = await apiFetch(url);
        state.conversations = Array.isArray(data.conversations)
          ? data.conversations
          : [];
        if (
          state.currentConversationId &&
          !state.searchQuery &&
          state.archiveFilter === "active" &&
          !state.conversations.some(function (conversation) {
            return conversation.id === state.currentConversationId;
          })
        ) {
          resetToNewChat({ focus: false });
          return;
        }
        renderConversations();
      } catch (_error) {
        /* Sidebar refresh failure should not interrupt chat. */
      }
    }

    function setActiveConversation(id) {
      state.currentConversationId = id || null;
      if (els.shell) {
        els.shell.dataset.activeConversation = id ? String(id) : "";
      }
      if (els.clearContextBtn) {
        els.clearContextBtn.classList.toggle("d-none", !state.currentConversationId);
      }
      renderConversations();
    }

    function clearRenderedMessages() {
      if (!els.messages) {
        return;
      }
      els.messages
        .querySelectorAll(".astra-message")
        .forEach(function (node) {
          node.remove();
        });
    }

    function showWelcome() {
      clearRenderedMessages();
      if (els.welcome) {
        els.welcome.classList.remove("d-none");
      }
    }

    function resetToNewChat(options) {
      const opts = options || {};
      setActiveConversation(null);
      showWelcome();
      hideError();
      if (els.input) {
        els.input.value = "";
        autoResizeInput();
      }
      updateComposerState();
      closeHistoryDrawer();
      if (opts.focus !== false && els.input) {
        els.input.focus();
      }
      scrollToBottom(true);
    }

    async function selectConversation(conversationId) {
      if (state.isGenerating) {
        showError("Please stop the current response before switching conversations.");
        return;
      }
      hideError();
      try {
        const data = await apiFetch(
          "/astra/api/conversations/" + encodeURIComponent(conversationId)
        );
        const conversation = data.conversation || {};
        setActiveConversation(conversation.id);
        showConversationMessages(conversation.messages || []);
        closeHistoryDrawer();
      } catch (error) {
        showError(error.message || "Could not load that conversation.");
      }
    }

    function showConversationMessages(messages) {
      clearRenderedMessages();
      if (els.welcome) {
        els.welcome.classList.add("d-none");
      }
      const lastAssistantIndex = (function () {
        for (let i = messages.length - 1; i >= 0; i -= 1) {
          if (messages[i].role === "assistant") {
            return i;
          }
        }
        return -1;
      })();
      messages.forEach(function (message, index) {
        appendMessageElement(message, {
          canRegenerate: index === lastAssistantIndex,
        });
      });
      scrollToBottom(true);
    }

    function openRenameModal(conversation) {
      if (state.isGenerating) {
        showError("Please stop the current response before renaming conversations.");
        return;
      }
      state.renameTarget = conversation;
      if (els.renameInput) {
        els.renameInput.value = conversation.title || "";
        els.renameInput.classList.remove("is-invalid");
      }
      if (els.renameError) {
        els.renameError.textContent = "";
      }
      if (renameModal) {
        renameModal.show();
        if (els.renameModalEl) {
          els.renameModalEl.addEventListener(
            "shown.bs.modal",
            function onShown() {
              if (els.renameInput) {
                els.renameInput.focus();
                els.renameInput.select();
              }
              els.renameModalEl.removeEventListener(
                "shown.bs.modal",
                onShown
              );
            }
          );
        }
      } else if (els.renameInput) {
        els.renameInput.focus();
      }
    }

    async function submitRename(event) {
      if (event) {
        event.preventDefault();
      }
      if (!state.renameTarget) {
        return;
      }
      const title = (els.renameInput ? els.renameInput.value : "").trim();
      if (!title) {
        if (els.renameInput) {
          els.renameInput.classList.add("is-invalid");
        }
        if (els.renameError) {
          els.renameError.textContent = "Conversation title is required.";
        }
        return;
      }
      if (title.length > 120) {
        if (els.renameInput) {
          els.renameInput.classList.add("is-invalid");
        }
        if (els.renameError) {
          els.renameError.textContent =
            "Conversation title must be 120 characters or fewer.";
        }
        return;
      }
      const conversation = state.renameTarget;
      if (els.renameSubmit) {
        els.renameSubmit.disabled = true;
      }
      try {
        const data = await apiFetch(
          "/astra/api/conversations/" + encodeURIComponent(conversation.id),
          { method: "PATCH", json: { title: title } }
        );
        const updated = data.conversation || {};
        state.conversations = state.conversations.map(function (item) {
          if (item.id !== conversation.id) {
            return item;
          }
          return Object.assign({}, item, {
            title: updated.title || title,
            updated_at: updated.updated_at || item.updated_at,
          });
        });
        renderConversations();
        if (renameModal) {
          renameModal.hide();
        }
        state.renameTarget = null;
        hideError();
      } catch (error) {
        if (els.renameInput) {
          els.renameInput.classList.add("is-invalid");
        }
        if (els.renameError) {
          els.renameError.textContent =
            error.message || "Could not rename conversation.";
        }
      } finally {
        if (els.renameSubmit) {
          els.renameSubmit.disabled = false;
        }
      }
    }

    function openConfirm(options) {
      state.confirmAction = options.action;
      if (els.confirmTitle) {
        els.confirmTitle.textContent = options.title || "Confirm action";
      }
      if (els.confirmMessage) {
        els.confirmMessage.textContent =
          options.message || "Are you sure you want to continue?";
      }
      if (els.confirmButton) {
        els.confirmButton.textContent = options.buttonText || "Confirm";
        els.confirmButton.disabled = false;
      }
      if (confirmModal) {
        confirmModal.show();
      } else if (
        window.confirm(options.message || "Are you sure you want to continue?")
      ) {
        runConfirmAction();
      }
    }

    async function runConfirmAction() {
      if (!state.confirmAction) {
        return;
      }
      const action = state.confirmAction;
      if (els.confirmButton) {
        els.confirmButton.disabled = true;
      }
      try {
        await action();
        if (confirmModal) {
          confirmModal.hide();
        }
      } finally {
        if (els.confirmButton) {
          els.confirmButton.disabled = false;
        }
        state.confirmAction = null;
      }
    }

    function confirmDeleteConversation(conversation) {
      if (state.isGenerating) {
        showError("Please stop the current response before deleting conversations.");
        return;
      }
      openConfirm({
        title: "Delete conversation",
        message:
          'Delete "' +
          (conversation.title || "this conversation") +
          '"? This cannot be undone.',
        buttonText: "Delete conversation",
        action: async function () {
          try {
            await apiFetch(
              "/astra/api/conversations/" +
                encodeURIComponent(conversation.id),
              { method: "DELETE" }
            );
            state.conversations = state.conversations.filter(function (item) {
              return item.id !== conversation.id;
            });
            if (state.currentConversationId === conversation.id) {
              resetToNewChat({ focus: false });
            } else {
              renderConversations();
            }
            hideError();
          } catch (error) {
            showError(error.message || "Could not delete conversation.");
          }
        },
      });
    }

    function confirmClearHistory() {
      if (state.isGenerating) {
        showError("Please stop the current response before clearing history.");
        return;
      }
      openConfirm({
        title: "Clear chat history",
        message:
          "This will permanently delete all ASTRA conversations for your account.",
        buttonText: "Clear history",
        action: async function () {
          try {
            await apiFetch("/astra/api/conversations", {
              method: "DELETE",
            });
            state.conversations = [];
            resetToNewChat({ focus: false });
            renderConversations();
            hideError();
            showStatusNotice("Chat history cleared.");
          } catch (error) {
            showError(error.message || "Could not clear chat history.");
          }
        },
      });
    }

    // -----------------------------------------------------------------
    // Message rendering and actions
    // -----------------------------------------------------------------

    function appendMessageElement(message, options) {
      const opts = options || {};
      const role = message.role === "user" ? "user" : "assistant";
      const wrapper = createEl(
        "div",
        "astra-message " + role + (opts.streaming ? " streaming" : "")
      );
      wrapper.dataset.role = role;
      if (message.id) {
        wrapper.dataset.messageId = String(message.id);
      }

      const avatar = createEl("div", "astra-message-avatar");
      if (role === "user") {
        avatar.appendChild(createIcon("bi-person-fill"));
      } else {
        avatar.appendChild(createIcon("bi-stars"));
      }

      const content = createEl("div", "astra-message-content");
      const bubble = createEl("div", "astra-bubble");
      const cards = createEl("div", "astra-message-cards");
      if (opts.streaming) {
        const typing = createEl("span", "astra-typing-bubble");
        typing.appendChild(document.createElement("span"));
        typing.appendChild(document.createElement("span"));
        typing.appendChild(document.createElement("span"));
        bubble.appendChild(typing);
        if (role === "assistant") {
          const skeleton = createEl("div", "astra-skeleton");
          skeleton.setAttribute("data-loading", "true");
          skeleton.appendChild(document.createElement("span"));
          skeleton.appendChild(document.createElement("span"));
          skeleton.appendChild(document.createElement("span"));
          cards.appendChild(skeleton);
        }
      } else if (role === "user") {
        bubble.textContent = message.content || "";
      } else {
        renderMarkdown(bubble, message.content || "");
        bubble.dataset.rawContent = message.content || "";
      }
      content.appendChild(bubble);
      content.appendChild(cards);

      const meta = createEl("div", "astra-message-meta");
      meta.appendChild(createEl("span", "", role === "user" ? "You" : "ASTRA"));
      const timeText = formatTime(message.created_at);
      if (timeText) {
        meta.appendChild(createEl("span", "", "·"));
        meta.appendChild(createEl("span", "", timeText));
      }
      if (message.was_cancelled) {
        meta.appendChild(createEl("span", "astra-message-note", "Stopped"));
      }
      if (role === "assistant" && !opts.streaming) {
        addAssistantActions(
          meta,
          bubble,
          opts.canRegenerate,
          wrapper,
          message.content || ""
        );
      } else if (role === "user" && !opts.streaming) {
        addUserActions(meta, bubble, wrapper, message.content || "");
      }
      content.appendChild(meta);

      const notes = createEl("div", "astra-message-notes");
      content.appendChild(notes);

      wrapper.appendChild(avatar);
      wrapper.appendChild(content);
      if (els.welcome) {
        els.welcome.classList.add("d-none");
      }
      if (els.messages) {
        els.messages.appendChild(wrapper);
      }
      wrapper._astra = {
        role: role,
        bubble: bubble,
        cards: cards,
        meta: meta,
        notes: notes,
      };
      if (role === "assistant" && message.card && !opts.streaming) {
        renderMessageCard(cards, message.card);
      }
      return wrapper;
    }

    function confirmDeleteMessage(messageEl) {
      if (!messageEl || !messageEl.dataset.messageId) {
        return;
      }
      const messageId = messageEl.dataset.messageId;
      if (!state.currentConversationId) {
        return;
      }
      openConfirm({
        title: "Delete message",
        message:
          "Delete this message from the conversation? This cannot be undone.",
        buttonText: "Delete message",
        action: async function () {
          try {
            await apiFetch(
              "/astra/api/conversations/" +
                encodeURIComponent(state.currentConversationId) +
                "/messages/" +
                encodeURIComponent(messageId),
              { method: "DELETE" }
            );
            messageEl.remove();
            await loadConversations();
            hideError();
          } catch (error) {
            showError(error.message || "Could not delete message.");
          }
        },
      });
    }

    function addDeleteMessageAction(meta, messageEl) {
      if (!messageEl || !messageEl.dataset.messageId) {
        return;
      }
      const deleteBtn = createEl("button", "astra-message-action");
      deleteBtn.type = "button";
      deleteBtn.title = "Delete message";
      deleteBtn.setAttribute("aria-label", "Delete message");
      deleteBtn.appendChild(createIcon("bi-trash3"));
      deleteBtn.appendChild(createEl("span", "", "Delete"));
      deleteBtn.addEventListener("click", function () {
        if (state.isGenerating) {
          showError("Please stop the current response before deleting messages.");
          return;
        }
        confirmDeleteMessage(messageEl);
      });
      meta.appendChild(deleteBtn);
    }

    function addUserActions(meta, bubble, messageEl, content) {
      const editBtn = createEl("button", "astra-message-action");
      editBtn.type = "button";
      editBtn.title = "Edit and resend";
      editBtn.setAttribute("aria-label", "Edit and resend message");
      editBtn.appendChild(createIcon("bi-pencil-square"));
      editBtn.appendChild(createEl("span", "", "Edit"));
      editBtn.addEventListener("click", function () {
        if (state.isGenerating || !els.input) {
          return;
        }
        els.input.value = content;
        autoResizeInput();
        updateComposerState();
        els.input.focus();
        showStatusNotice(
          "Edit your message and press Enter to resend it as a new message."
        );
      });
      meta.appendChild(editBtn);

      const copyBtn = createEl("button", "astra-message-action");
      copyBtn.type = "button";
      copyBtn.title = "Copy message";
      copyBtn.setAttribute("aria-label", "Copy message");
      copyBtn.appendChild(createIcon("bi-clipboard"));
      const copyLabel = createEl("span", "", "Copy");
      copyBtn.appendChild(copyLabel);
      copyBtn.addEventListener("click", function () {
        copyText(bubble.textContent || "", copyLabel);
      });
      meta.appendChild(copyBtn);
      addDeleteMessageAction(meta, messageEl);
    }

    function speakText(text, language) {
      if (!state.ttsEnabled) {
        showStatusNotice("Spoken replies are muted.");
        return;
      }
      if (!text || !text.trim()) {
        return;
      }
      fetch("/astra/api/voice/synthesize", {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          Accept: "audio/wav, application/json",
          "X-CSRFToken": csrfToken(),
        },
        credentials: "same-origin",
        body: JSON.stringify({
          text: text.slice(0, 1200),
          language: language || "en",
        }),
      })
        .then(async function (response) {
          if (!response.ok) {
            let message = "Local text-to-speech is unavailable.";
            try {
              const data = await response.json();
              if (data && data.error) {
                message = data.error;
              }
            } catch (_error) {
              /* Ignore JSON parse failure. */
            }
            showError(message);
            return;
          }
          const audioBlob = await response.blob();
          if (state.audioPlayer) {
            try {
              state.audioPlayer.pause();
            } catch (_error) {
              /* Ignore. */
            }
          }
          const url = URL.createObjectURL(audioBlob);
          const player = new Audio(url);
          state.audioPlayer = player;
          player.addEventListener("ended", function () {
            URL.revokeObjectURL(url);
          });
          try {
            await player.play();
          } catch (_error) {
            showStatusNotice("Tap Listen again to play the local audio.");
          }
        })
        .catch(function () {
          showError("Local text-to-speech is unavailable.");
        });
    }

    function addAssistantActions(meta, bubble, canRegenerate, messageEl, rawText) {
      const copyBtn = createEl("button", "astra-message-action");
      copyBtn.type = "button";
      copyBtn.title = "Copy response";
      copyBtn.setAttribute("aria-label", "Copy response");
      copyBtn.appendChild(createIcon("bi-clipboard"));
      const copyLabel = createEl("span", "", "Copy");
      copyBtn.appendChild(copyLabel);
      copyBtn.addEventListener("click", function () {
        copyText(bubble.dataset.rawContent || bubble.textContent || "", copyLabel);
      });
      meta.appendChild(copyBtn);

      if (canRegenerate) {
        const regenBtn = createEl(
          "button",
          "astra-message-action astra-regenerate-btn"
        );
        regenBtn.type = "button";
        regenBtn.title = "Regenerate response";
        regenBtn.setAttribute("aria-label", "Regenerate response");
        regenBtn.appendChild(createIcon("bi-arrow-clockwise"));
        regenBtn.appendChild(createEl("span", "", "Regenerate"));
        regenBtn.addEventListener("click", function () {
          regenerateResponse();
        });
        meta.appendChild(regenBtn);
      }

      const listenBtn = createEl("button", "astra-message-action");
      listenBtn.type = "button";
      listenBtn.title = "Listen to response (local TTS)";
      listenBtn.setAttribute("aria-label", "Listen to response");
      listenBtn.appendChild(createIcon("bi-volume-up"));
      listenBtn.appendChild(createEl("span", "", "Listen"));
      listenBtn.addEventListener("click", function () {
        speakText(
          rawText || bubble.dataset.rawContent || bubble.textContent || "",
          state.preferences.language
        );
      });
      meta.appendChild(listenBtn);
      addDeleteMessageAction(meta, messageEl);
    }

    async function copyText(text, labelNode) {
      let copied = false;
      try {
        if (navigator.clipboard && window.isSecureContext) {
          await navigator.clipboard.writeText(text);
          copied = true;
        }
      } catch (_error) {
        copied = false;
      }
      if (!copied) {
        try {
          const area = document.createElement("textarea");
          area.value = text;
          area.setAttribute("readonly", "");
          area.style.position = "fixed";
          area.style.opacity = "0";
          document.body.appendChild(area);
          area.select();
          copied = document.execCommand("copy");
          area.remove();
        } catch (_error) {
          copied = false;
        }
      }
      if (labelNode) {
        const original = labelNode.textContent;
        labelNode.textContent = copied ? "Copied" : "Copy failed";
        window.setTimeout(function () {
          labelNode.textContent = original;
        }, 1600);
      }
    }

    function addMessageNote(messageEl, text, kind) {
      if (!messageEl || !messageEl._astra || !messageEl._astra.notes) {
        return;
      }
      const note = createEl(
        "div",
        "astra-message-note" + (kind === "error" ? " error" : ""),
        text
      );
      if (kind === "error") {
        note.prepend(createIcon("bi-exclamation-triangle"));
      } else if (kind === "cancelled") {
        note.prepend(createIcon("bi-stop-circle"));
      } else {
        note.prepend(createIcon("bi-info-circle"));
      }
      messageEl._astra.notes.appendChild(note);
    }

    // -----------------------------------------------------------------
    // Phase 10C: financial summary cards and transaction previews
    // -----------------------------------------------------------------

    const EXPENSE_CATEGORIES = ["Food", "Travel", "Shopping", "Bills", "Others"];
    const INCOME_CATEGORIES = [
      "Salary", "Freelancing", "Business", "Rental Income", "Investments",
      "Interest", "Delivery Partner", "Bonus", "Other"
    ];
    const EXPENSE_PAYMENT_METHODS = [
      "Cash", "UPI", "Card", "Debit Card", "Credit Card", "Net Banking",
      "Bank Transfer", "Wallet", "Other"
    ];
    const INCOME_PAYMENT_METHODS = [
      "Bank Transfer", "UPI", "Cash", "Cheque", "Debit Card", "Credit Card",
      "Wallet", "Other"
    ];

    function formatInr(value) {
      if (value === null || value === undefined || value === "") {
        return "₹0.00";
      }
      const number = Number(value);
      if (!isFinite(number)) {
        return String(value);
      }
      return "₹" + number.toLocaleString("en-IN", {
        minimumFractionDigits: 2,
        maximumFractionDigits: 2
      });
    }

    function categoryIcon(category) {
      const icons = {
        Food: "bi-egg-fried",
        Travel: "bi-fuel-pump",
        Shopping: "bi-bag",
        Bills: "bi-receipt-cutoff",
        Others: "bi-grid",
        Salary: "bi-briefcase",
        Freelancing: "bi-laptop",
        Business: "bi-shop",
        "Rental Income": "bi-house-door",
        Investments: "bi-graph-up-arrow",
        Interest: "bi-percent",
        "Delivery Partner": "bi-scooter",
        Bonus: "bi-gift",
        Other: "bi-cash-coin"
      };
      return icons[category] || "bi-tag";
    }

    function cardIconFor(type) {
      const map = {
        transaction_preview: "bi-check2-square",
        summary: "bi-bar-chart",
        budget: "bi-pie-chart",
        savings: "bi-bullseye",
        debt: "bi-credit-card-2-front",
        emi: "bi-calendar-check",
        cashflow: "bi-arrow-left-right",
        comparison: "bi-graph-up",
        category: "bi-tags",
        transactions: "bi-list-ul",
        forecast: "bi-graph-up-arrow",
        spending_patterns: "bi-pie-chart",
        anomalies: "bi-exclamation-diamond",
        health: "bi-heart-pulse",
        savings_intel: "bi-piggy-bank",
        debt_intel: "bi-bank2",
        alerts: "bi-bell",
        monthly_summary: "bi-journal-text"
      };
      return map[type] || "bi-stars";
    }

    function makeStat(label, value) {
      const stat = createEl("div", "astra-finance-stat");
      stat.appendChild(createEl("span", "", label));
      stat.appendChild(createEl("strong", "", value));
      return stat;
    }

    function makeListRow(icon, title, subtitle, amount) {
      const li = createEl("li", "");
      if (icon) {
        const iconWrap = createEl("span", "astra-category-icon");
        iconWrap.appendChild(createIcon(icon));
        li.appendChild(iconWrap);
      }
      const main = createEl("span", "astra-list-main");
      main.appendChild(createEl("strong", "", title));
      if (subtitle) {
        main.appendChild(createEl("small", "", subtitle));
      }
      li.appendChild(main);
      if (amount !== undefined && amount !== null && amount !== "") {
        li.appendChild(createEl("span", "astra-list-amount", amount));
      }
      return li;
    }

    function renderFinanceCard(container, card) {
      const wrap = createEl("div", "astra-card astra-finance-card");
      wrap.dataset.cardType = card.type || "summary";
      const data = card.data || {};
      const head = createEl("div", "astra-card-head");
      const headIcon = createEl("span", "astra-card-head-icon");
      headIcon.appendChild(createIcon(cardIconFor(card.type)));
      head.appendChild(headIcon);
      const titleWrap = createEl("div", "min-w-0");
      titleWrap.appendChild(createEl("div", "astra-card-title", card.title || "Financial summary"));
      if (data.start_date && data.end_date) {
        titleWrap.appendChild(
          createEl("div", "astra-card-subtitle", data.start_date + " to " + data.end_date)
        );
      }
      head.appendChild(titleWrap);
      const badge = createEl("span", "astra-card-badge");
      badge.appendChild(createIcon("bi-database-check"));
      badge.appendChild(createEl("span", "", "Your records"));
      head.appendChild(badge);
      wrap.appendChild(head);

      const body = createEl("div", "astra-card-body");
      const grid = createEl("div", "astra-finance-grid");
      if (card.type === "summary" && card.intent === "GET_INCOME_SUMMARY") {
        grid.appendChild(makeStat("Received", formatInr(data.received)));
        grid.appendChild(makeStat("Expected", formatInr(data.expected)));
        grid.appendChild(makeStat("Entries", String((data.received_count || 0) + (data.expected_count || 0))));
      } else if (card.type === "summary") {
        grid.appendChild(makeStat("Total spent", formatInr(data.total)));
        grid.appendChild(makeStat("Transactions", String(data.count || 0)));
        grid.appendChild(makeStat("Daily average", formatInr(data.daily_average)));
      } else if (card.type === "budget") {
        const overall = data.overall || {};
        if (overall.has_budget) {
          grid.appendChild(makeStat("Budget", formatInr(overall.budget)));
          grid.appendChild(makeStat("Spent", formatInr(overall.spent)));
          grid.appendChild(makeStat("Remaining", formatInr(overall.remaining)));
          grid.appendChild(makeStat("Used", (overall.utilization !== null && overall.utilization !== undefined ? overall.utilization : 0) + "%"));
        } else {
          grid.appendChild(makeStat("Monthly budget", "Not configured"));
        }
      } else if (card.type === "savings") {
        grid.appendChild(makeStat("Total saved", formatInr(data.total_saved)));
        grid.appendChild(makeStat("Target", formatInr(data.total_target)));
        grid.appendChild(makeStat("Goals", String(data.goal_count || 0)));
      } else if (card.type === "debt") {
        grid.appendChild(makeStat("Outstanding", formatInr(data.total_outstanding)));
        grid.appendChild(makeStat("Active debts", String(data.active_count || 0)));
        grid.appendChild(makeStat("Monthly EMI", formatInr(data.monthly_emi_total)));
        grid.appendChild(makeStat("Monthly minimum", formatInr(data.monthly_minimum_total)));
      } else if (card.type === "emi") {
        grid.appendChild(makeStat("Monthly EMI", formatInr(data.total_emi)));
        grid.appendChild(makeStat("Total obligation", formatInr(data.total_obligation)));
        grid.appendChild(makeStat("Payment plans", String(data.count || 0)));
      } else if (card.type === "cashflow") {
        grid.appendChild(makeStat("Tracked cash flow", formatInr(data.tracked_cash_flow)));
        grid.appendChild(makeStat("Received income", formatInr(data.received_income)));
        grid.appendChild(makeStat("Expenses", formatInr(data.expenses)));
        grid.appendChild(makeStat("Debt principal", formatInr(data.debt_principal_paid)));
        grid.appendChild(makeStat("Net savings", formatInr(data.net_savings)));
      } else if (card.type === "comparison") {
        grid.appendChild(makeStat("This month", formatInr(data.current_total)));
        grid.appendChild(makeStat("Last month", formatInr(data.previous_total)));
        grid.appendChild(makeStat("Difference", formatInr(data.change)));
        grid.appendChild(makeStat("Change", data.change_percent !== null && data.change_percent !== undefined ? data.change_percent + "%" : "n/a"));
      } else if (card.type === "category") {
        grid.appendChild(makeStat("Total", formatInr(data.total)));
        grid.appendChild(makeStat("Transactions", String(data.count || 0)));
        grid.appendChild(makeStat("Top category", data.highest_category || "—"));
      } else if (card.type === "transactions") {
        grid.appendChild(makeStat("Transactions", String(data.count || 0)));
        grid.appendChild(makeStat("Limit", String(data.limit || 0)));
      } else if (card.type === "forecast") {
        const monthEnd = data.month_end || {};
        const nextMonth = data.next_month || {};
        grid.appendChild(makeStat("Next month", formatInr(nextMonth.predicted_total)));
        grid.appendChild(makeStat("Month-end estimate", formatInr(monthEnd.expected_month_end_expenditure)));
        grid.appendChild(makeStat("Method", data.selected_method_label || "—"));
        grid.appendChild(makeStat("Reliability", data.reliability || "—"));
      } else if (card.type === "spending_patterns") {
        grid.appendChild(makeStat("Total spending", formatInr(data.total_expense)));
        grid.appendChild(makeStat("Transactions", String(data.transaction_count || 0)));
        grid.appendChild(makeStat("Change", data.comparison_percent !== null && data.comparison_percent !== undefined ? data.comparison_percent + "%" : "n/a"));
        const top = (data.largest_categories || [])[0];
        grid.appendChild(makeStat("Largest category", top ? top.category : "—"));
      } else if (card.type === "anomalies") {
        grid.appendChild(makeStat("Candidates", String(data.count || 0)));
        grid.appendChild(makeStat("Period", data.as_of_date || "Current month"));
      } else if (card.type === "health") {
        grid.appendChild(makeStat("Score", data.score !== null && data.score !== undefined ? data.score + " / 100" : "Insufficient data"));
        grid.appendChild(makeStat("Band", data.band || "—"));
        grid.appendChild(makeStat("Data completeness", (data.data_completeness_percent !== undefined ? data.data_completeness_percent : 0) + "%"));
        grid.appendChild(makeStat("Change", data.score_change !== null && data.score_change !== undefined ? (data.score_change > 0 ? "+" : "") + data.score_change : "n/a"));
      } else if (card.type === "savings_intel") {
        grid.appendChild(makeStat("Monthly capacity", formatInr(data.estimated_savings_capacity)));
        grid.appendChild(makeStat("Savings rate", (data.savings_rate_percent !== undefined ? data.savings_rate_percent : 0) + "%"));
        const emergency = data.emergency_fund || {};
        grid.appendChild(makeStat("Emergency months", emergency.months_covered !== null && emergency.months_covered !== undefined ? emergency.months_covered : "n/a"));
        grid.appendChild(makeStat("Goals tracked", String((data.goals || []).length)));
      } else if (card.type === "debt_intel") {
        grid.appendChild(makeStat("Outstanding", formatInr(data.total_outstanding_principal)));
        grid.appendChild(makeStat("Active debts", String(data.active_loan_count || 0)));
        grid.appendChild(makeStat("Monthly obligations", formatInr(data.monthly_emi_obligations)));
        grid.appendChild(makeStat("Debt-to-income", data.debt_to_income_percent !== null && data.debt_to_income_percent !== undefined ? data.debt_to_income_percent + "%" : "n/a"));
      } else if (card.type === "alerts") {
        grid.appendChild(makeStat("Unread", String(data.unread_count || 0)));
        grid.appendChild(makeStat("Active", String(data.active_count || 0)));
        grid.appendChild(makeStat("Timezone", data.timezone || "—"));
      } else if (card.type === "monthly_summary") {
        const income = data.income || {};
        const expenses = data.expenses || {};
        const health = data.financial_health || {};
        const outlook = data.forward_outlook || {};
        grid.appendChild(makeStat("Expenses", formatInr(expenses.total)));
        grid.appendChild(makeStat("Income received", formatInr(income.received)));
        grid.appendChild(makeStat("Tracked cash flow", formatInr(data.tracked_cash_flow)));
        grid.appendChild(makeStat("Next month", formatInr(outlook.next_month)));
        grid.appendChild(makeStat("Health", health.score !== null && health.score !== undefined ? health.score + " / 100" : "Insufficient data"));
        grid.appendChild(makeStat("Band", health.band || "—"));
      }
      if (grid.childNodes.length) {
        body.appendChild(grid);
      }

      const list = createEl("ul", "astra-finance-list");
      if (card.type === "summary" && card.intent !== "GET_INCOME_SUMMARY") {
        (data.breakdown || []).forEach(function (row) {
          list.appendChild(
            makeListRow(
              categoryIcon(row.category),
              row.category,
              (row.count || 0) + " transaction(s) · " + (row.percent || "0") + "%",
              formatInr(row.amount)
            )
          );
        });
      } else if (card.type === "summary") {
        (data.breakdown || []).forEach(function (row) {
          list.appendChild(makeListRow(categoryIcon(row.category), row.category, "Income source", formatInr(row.amount)));
        });
      } else if (card.type === "budget") {
        (data.categories || []).forEach(function (row) {
          list.appendChild(
            makeListRow(
              categoryIcon(row.category),
              row.category,
              formatInr(row.spent) + " of " + formatInr(row.budget) + " · " + (row.utilization || 0) + "% (" + (row.label || "") + ")",
              formatInr(row.remaining)
            )
          );
        });
      } else if (card.type === "savings") {
        (data.goals || []).forEach(function (row) {
          list.appendChild(
            makeListRow(
              "bi-piggy-bank",
              row.goal_name,
              formatInr(row.saved) + " of " + formatInr(row.target) + " · " + (row.completion_pct || 0) + "% · " + (row.status || ""),
              formatInr(row.remaining)
            )
          );
        });
      } else if (card.type === "debt" || card.type === "emi") {
        const rows = card.type === "debt" ? (data.debts || []) : (data.items || []);
        rows.forEach(function (row) {
          const isRevolving = Number(row.emi_amount) <= 0;
          const pay = isRevolving ? formatInr(row.minimum_payment) : formatInr(row.emi_amount);
          list.appendChild(
            makeListRow(
              isRevolving ? "bi-credit-card" : "bi-bank",
              row.lender_name || "Debt",
              (row.loan_type || "") + (row.due_date ? " · due " + row.due_date : "") + " · " + (isRevolving ? "minimum " : "EMI ") + pay,
              formatInr(row.outstanding)
            )
          );
        });
      } else if (card.type === "cashflow") {
        list.appendChild(makeListRow("bi-arrow-up-circle", "Received income", "This month", formatInr(data.received_income)));
        list.appendChild(makeListRow("bi-arrow-down-circle", "Expenses", "This month", formatInr(data.expenses)));
        list.appendChild(makeListRow("bi-percent", "Debt interest paid", "This month", formatInr(data.debt_interest_paid)));
        list.appendChild(makeListRow("bi-bank", "Debt principal paid", "This month", formatInr(data.debt_principal_paid)));
        list.appendChild(makeListRow("bi-piggy-bank", "Net savings", "Contributions minus withdrawals", formatInr(data.net_savings)));
        const note = createEl("div", "astra-card-subtitle mt-2", "Tracked from your records — not a bank balance.");
        body.appendChild(note);
      } else if (card.type === "comparison") {
        (data.category_changes || []).forEach(function (row) {
          list.appendChild(
            makeListRow(
              categoryIcon(row.category),
              row.category,
              "Now " + formatInr(row.current) + " · last month " + formatInr(row.previous),
              formatInr(row.change)
            )
          );
        });
      } else if (card.type === "category") {
        (data.breakdown || []).forEach(function (row) {
          list.appendChild(
            makeListRow(
              categoryIcon(row.category),
              row.category,
              (row.count || 0) + " transaction(s) · " + (row.percent || "0") + "%",
              formatInr(row.amount)
            )
          );
        });
      } else if (card.type === "transactions") {
        (data.items || []).forEach(function (row) {
          const sign = row.type === "expense" ? "−" : "+";
          list.appendChild(
            makeListRow(
              categoryIcon(row.category),
              row.title,
              row.date + " · " + row.category + (row.type === "income" ? " · " + (row.status || "") : ""),
              sign + formatInr(row.amount)
            )
          );
        });
      } else if (card.type === "forecast") {
        (data.horizon_series || []).forEach(function (row) {
          list.appendChild(
            makeListRow(
              "bi-graph-up-arrow",
              row.label || ((row.month || "") + "/" + (row.year || "")),
              "Recurring " + formatInr(row.recurring_estimate) + " · discretionary " + formatInr(row.discretionary_estimate),
              formatInr(row.predicted_total)
            )
          );
        });
      } else if (card.type === "spending_patterns") {
        (data.largest_categories || []).forEach(function (row) {
          list.appendChild(
            makeListRow(
              categoryIcon(row.category),
              row.category,
              (row.percent_of_total || 0) + "% of spending" + (row.direction ? " · " + row.direction : ""),
              formatInr(row.amount)
            )
          );
        });
      } else if (card.type === "anomalies") {
        (data.anomalies || []).forEach(function (row) {
          list.appendChild(
            makeListRow(
              "bi-exclamation-diamond",
              "[" + (row.severity || "Low") + "] " + (row.title || "Unusual transaction"),
              row.message || "",
              row.transaction && row.transaction.amount ? formatInr(row.transaction.amount) : ""
            )
          );
        });
      } else if (card.type === "health") {
        (data.components || []).forEach(function (row) {
          const value = row.available ? row.points + " / " + row.max_points : "Not enough data";
          list.appendChild(
            makeListRow(
              "bi-activity",
              String(row.name || "").replace(/_/g, " "),
              row.status || "",
              value
            )
          );
        });
      } else if (card.type === "savings_intel") {
        (data.scenarios || []).slice(0, 4).forEach(function (row) {
          list.appendChild(
            makeListRow(
              "bi-piggy-bank",
              row.label || "Scenario",
              "Estimated annual " + formatInr(row.estimated_annual_savings),
              formatInr(row.estimated_monthly_savings) + "/mo"
            )
          );
        });
        (data.goals || []).slice(0, 3).forEach(function (row) {
          list.appendChild(
            makeListRow(
              "bi-bullseye",
              row.goal_name || "Goal",
              (row.completion_percent || 0) + "% · target " + formatInr(row.target_amount),
              formatInr(row.saved)
            )
          );
        });
      } else if (card.type === "debt_intel") {
        const comparison = data.comparison || {};
        ["existing", "snowball", "avalanche"].forEach(function (key) {
          const plan = comparison[key];
          if (!plan) return;
          const detail = plan.insufficient
            ? (plan.error || "Insufficient payment capacity")
            : (plan.months + " month(s) · debt-free " + (plan.debt_free_date || "—"));
          list.appendChild(
            makeListRow(
              "bi-bank2",
              plan.method_label || key,
              detail,
              plan.insufficient ? "" : formatInr(plan.total_interest)
            )
          );
        });
      } else if (card.type === "alerts") {
        (data.alerts || []).slice(0, 6).forEach(function (row) {
          list.appendChild(
            makeListRow(
              "bi-bell",
              "[" + (row.priority || "Information") + "] " + (row.title || "Alert"),
              row.message || "",
              row.is_snoozed ? "Snoozed" : (row.status || "")
            )
          );
        });
      } else if (card.type === "monthly_summary") {
        (data.expenses && data.expenses.top_categories || []).slice(0, 4).forEach(function (row) {
          list.appendChild(
            makeListRow(
              categoryIcon(row.category),
              row.category,
              (row.percent_of_total || 0) + "% of monthly spending",
              formatInr(row.amount)
            )
          );
        });
      }
      if (list.childNodes.length) {
        body.appendChild(list);
      }
      wrap.appendChild(body);
      container.appendChild(wrap);
    }

    function renderMessageCard(container, card) {
      if (!container || !card || typeof card !== "object") {
        return;
      }
      container.textContent = "";
      if (card.type === "transaction_preview") {
        renderPreviewCard(container, card);
      } else {
        renderFinanceCard(container, card);
      }
    }

    function todayIso() {
      const now = new Date();
      const offset = now.getTimezoneOffset();
      const local = new Date(now.getTime() - offset * 60000);
      return local.toISOString().slice(0, 10);
    }

    function previewDefaultItem(actionType) {
      const today = todayIso();
      if (actionType === "income") {
        return {
          title: "Income", amount: "0.00", category: "Other", income_date: today,
          payment_method: "Bank Transfer", income_status: "received", description: ""
        };
      }
      if (actionType === "savings_contribution") {
        return { goal_id: "", goal_name: "", amount: "0.00", transaction_date: today, notes: "" };
      }
      if (actionType === "debt_payment") {
        return { debt_id: "", lender_name: "", amount: "0.00", payment_type: "emi", payment_date: today, notes: "" };
      }
      if (actionType === "reminder") {
        return { title: "Reminder", due_date: today, amount: "", reminder_type: "custom", notes: "" };
      }
      return {
        title: "Expense", amount: "0.00", category: "Others", date: today,
        payment_method: "Cash", description: ""
      };
    }

    function previewActionLabel(actionType) {
      return {
        expense: "Expense preview",
        income: "Income preview",
        savings_contribution: "Savings contribution preview",
        debt_payment: "Debt repayment preview",
        reminder: "Reminder preview"
      }[actionType] || "Transaction preview";
    }

    function buildSelect(options, value) {
      const select = document.createElement("select");
      options.forEach(function (optionValue) {
        const option = document.createElement("option");
        option.value = optionValue;
        option.textContent = optionValue;
        if (optionValue === value) {
          option.selected = true;
        }
        select.appendChild(option);
      });
      return select;
    }

    function renderPreviewCard(container, card) {
      const preview = card.preview || {};
      const actionType = card.action_type || preview.action_type || "expense";
      const items = Array.isArray(preview.items) ? JSON.parse(JSON.stringify(preview.items)) : [];
      const cardState = {
        token: preview.token,
        actionType: actionType,
        preview: preview,
        items: items,
        busy: false
      };

      const wrap = createEl("div", "astra-card astra-preview-card");
      wrap.dataset.previewToken = preview.token || "";
      container.appendChild(wrap);

      function collectItems() {
        const rows = wrap.querySelectorAll("tr[data-item-index]");
        rows.forEach(function (row) {
          const index = Number(row.getAttribute("data-item-index"));
          const item = cardState.items[index];
          if (!item) {
            return;
          }
          row.querySelectorAll("[data-field]").forEach(function (input) {
            const field = input.getAttribute("data-field");
            item[field] = input.value;
          });
          if (actionType === "income") {
            item.income_status = item.income_status === "expected" ? "expected" : "received";
          }
          if (actionType === "expense" && item.category && !item.original_category) {
            item.original_category = item.category;
          }
        });
        return cardState.items.slice();
      }

      function updateTotal() {
        const current = collectItems();
        let total = 0;
        current.forEach(function (item) {
          const number = Number(String(item.amount || "").replace(/,/g, ""));
          if (isFinite(number) && number > 0) {
            total += number;
          }
        });
        const totalEl = wrap.querySelector(".astra-preview-total-value");
        if (totalEl) {
          totalEl.textContent = formatInr(total);
        }
      }

      function renderCard() {
        while (wrap.firstChild) {
          wrap.removeChild(wrap.firstChild);
        }
        const currentPreview = cardState.preview || {};
        const status = currentPreview.status || "pending";
        const editable = status === "pending";

        const head = createEl("div", "astra-card-head");
        const headIcon = createEl("span", "astra-card-head-icon");
        headIcon.appendChild(createIcon("bi-check2-square"));
        head.appendChild(headIcon);
        const titleWrap = createEl("div", "min-w-0");
        titleWrap.appendChild(createEl("div", "astra-card-title", previewActionLabel(actionType)));
        titleWrap.appendChild(createEl("div", "astra-card-subtitle", "Nothing is saved until you confirm."));
        head.appendChild(titleWrap);
        const badge = createEl("span", "astra-card-badge is-" + status);
        badge.textContent = status.charAt(0).toUpperCase() + status.slice(1);
        head.appendChild(badge);
        wrap.appendChild(head);

        const body = createEl("div", "astra-card-body");
        const tableWrap = createEl("div", "table-responsive");
        const table = createEl("table", "astra-preview-table");
        const thead = document.createElement("thead");
        const headRow = document.createElement("tr");
        let columns = ["Title", "Amount", "Category", "Date", "Payment"];
        if (actionType === "income") {
          columns = ["Title", "Amount", "Category", "Date", "Payment", "Status"];
        } else if (actionType === "savings_contribution") {
          columns = ["Goal", "Amount", "Date", "Notes"];
        } else if (actionType === "debt_payment") {
          columns = ["Debt", "Amount", "Type", "Date"];
        } else if (actionType === "reminder") {
          columns = ["Title", "Due date", "Amount"];
        }
        columns.forEach(function (colName) {
          headRow.appendChild(createEl("th", "", colName));
        });
        if (editable) {
          headRow.appendChild(createEl("th", "", ""));
        }
        thead.appendChild(headRow);
        table.appendChild(thead);
        const tbody = document.createElement("tbody");

        cardState.items.forEach(function (item, index) {
          const row = document.createElement("tr");
          row.setAttribute("data-item-index", String(index));
          function addCell(field, type, value, label, options) {
            const cell = document.createElement("td");
            cell.setAttribute("data-label", label);
            let input;
            if (options) {
              input = buildSelect(options, value);
            } else {
              input = document.createElement("input");
              input.type = type || "text";
              if (type === "number") {
                input.step = "0.01";
                input.min = "0";
              }
              input.value = value === undefined || value === null ? "" : String(value);
            }
            input.setAttribute("data-field", field);
            input.setAttribute("aria-label", label);
            input.disabled = !editable || type === "static";
            if (type === "static") {
              input = createEl("span", "", value || "");
            }
            input.addEventListener("input", updateTotal);
            input.addEventListener("change", updateTotal);
            cell.appendChild(input);
            row.appendChild(cell);
          }
          if (actionType === "expense") {
            addCell("title", "text", item.title, "Title");
            addCell("amount", "number", item.amount, "Amount");
            addCell("category", null, item.category, "Category", EXPENSE_CATEGORIES);
            addCell("date", "date", item.date, "Date");
            addCell("payment_method", null, item.payment_method || "Cash", "Payment", EXPENSE_PAYMENT_METHODS);
          } else if (actionType === "income") {
            addCell("title", "text", item.title, "Title");
            addCell("amount", "number", item.amount, "Amount");
            addCell("category", null, item.category, "Category", INCOME_CATEGORIES);
            addCell("income_date", "date", item.income_date || item.date, "Date");
            addCell("payment_method", null, item.payment_method || "Bank Transfer", "Payment", INCOME_PAYMENT_METHODS);
            addCell("income_status", null, item.income_status || "received", "Status", ["received", "expected"]);
          } else if (actionType === "savings_contribution") {
            addCell("goal_name", "static", item.goal_name || "Savings goal", "Goal");
            addCell("amount", "number", item.amount, "Amount");
            addCell("transaction_date", "date", item.transaction_date || item.date, "Date");
            addCell("notes", "text", item.notes || "", "Notes");
          } else if (actionType === "debt_payment") {
            addCell("lender_name", "static", item.lender_name || "Debt", "Debt");
            addCell("amount", "number", item.amount, "Amount");
            addCell("payment_type", null, item.payment_type || "emi", "Type", ["emi", "partial", "extra_principal", "settlement"]);
            addCell("payment_date", "date", item.payment_date || item.date, "Date");
          } else if (actionType === "reminder") {
            addCell("title", "text", item.title, "Title");
            addCell("due_date", "date", item.due_date || item.date, "Due date");
            addCell("amount", "text", item.amount || "", "Amount");
          }
          if (editable) {
            const actionCell = createEl("td");
            actionCell.setAttribute("data-label", "Remove");
            const removeBtn = createEl("button", "astra-preview-remove");
            removeBtn.type = "button";
            removeBtn.title = "Remove item";
            removeBtn.setAttribute("aria-label", "Remove item " + (index + 1));
            removeBtn.appendChild(createIcon("bi-x-lg"));
            if (cardState.items.length <= 1) {
              removeBtn.disabled = true;
            }
            removeBtn.addEventListener("click", function () {
              if (cardState.items.length <= 1) {
                return;
              }
              collectItems();
              cardState.items.splice(index, 1);
              renderCard();
            });
            actionCell.appendChild(removeBtn);
            row.appendChild(actionCell);
          }
          tbody.appendChild(row);
        });
        table.appendChild(tbody);
        tableWrap.appendChild(table);
        body.appendChild(tableWrap);

        const total = createEl("div", "astra-preview-total");
        total.appendChild(createEl("span", "", "Total"));
        total.appendChild(createEl("span", "astra-preview-total-value", formatInr(currentPreview.total || 0)));
        body.appendChild(total);

        if (actionType === "expense" || actionType === "income") {
          const addWrap = createEl("div", "mt-2");
          const addBtn = createEl("button", "astra-card-btn");
          addBtn.type = "button";
          addBtn.appendChild(createIcon("bi-plus-lg"));
          addBtn.appendChild(createEl("span", "", "Add item"));
          addBtn.disabled = !editable || cardState.items.length >= 25;
          addBtn.addEventListener("click", function () {
            collectItems();
            cardState.items.push(previewDefaultItem(actionType));
            renderCard();
          });
          addWrap.appendChild(addBtn);
          body.appendChild(addWrap);
        }

        if (status === "confirmed" && currentPreview.result) {
          const result = currentPreview.result;
          const resultEl = createEl("div", "astra-card-result");
          resultEl.appendChild(createIcon("bi-check-circle-fill"));
          resultEl.appendChild(
            document.createTextNode(
              " Saved " + (result.item_count || 0) + " item(s) totaling " + (result.total_formatted || formatInr(result.total)) + "."
            )
          );
          body.appendChild(resultEl);
        }
        wrap.appendChild(body);

        const actions = createEl("div", "astra-card-actions");
        const expiry = createEl("span", "astra-card-expiry");
        if (status === "pending" && currentPreview.expires_at) {
          const expires = new Date(currentPreview.expires_at);
          expiry.textContent = isNaN(expires.getTime())
            ? "Short-lived preview"
            : "Expires " + expires.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
        } else {
          expiry.textContent = status === "pending" ? "Short-lived preview" : status.charAt(0).toUpperCase() + status.slice(1);
        }
        actions.appendChild(expiry);

        if (editable) {
          const cancelBtn = createEl("button", "astra-card-btn astra-card-btn-danger");
          cancelBtn.type = "button";
          cancelBtn.appendChild(createIcon("bi-x-circle"));
          cancelBtn.appendChild(createEl("span", "", "Cancel"));
          cancelBtn.disabled = cardState.busy;
          cancelBtn.addEventListener("click", function () { cancelPreviewCard(cardState); });
          actions.appendChild(cancelBtn);

          const confirmBtn = createEl("button", "astra-card-btn astra-card-btn-primary");
          confirmBtn.type = "button";
          confirmBtn.appendChild(createIcon("bi-check2"));
          confirmBtn.appendChild(createEl("span", "", "Confirm & save"));
          confirmBtn.disabled = cardState.busy;
          confirmBtn.addEventListener("click", function () { confirmPreviewCard(cardState); });
          actions.appendChild(confirmBtn);
        }
        wrap.appendChild(actions);

        wrap._cardRerender = renderCard;
        updateTotal();
      }

      async function saveCardPreview() {
        const items = collectItems();
        const data = await apiFetch(
          "/astra/api/previews/" + encodeURIComponent(cardState.token),
          { method: "PATCH", json: { items: items } }
        );
        cardState.preview = data.preview || cardState.preview;
        cardState.items = Array.isArray(cardState.preview.items)
          ? JSON.parse(JSON.stringify(cardState.preview.items))
          : cardState.items;
      }

      async function confirmPreviewCard() {
        if (cardState.busy) {
          return;
        }
        cardState.busy = true;
        renderCard();
        try {
          await saveCardPreview();
          const data = await apiFetch(
            "/astra/api/previews/" + encodeURIComponent(cardState.token) + "/confirm",
            { method: "POST" }
          );
          cardState.preview = data.preview || cardState.preview;
          if (data.result) {
            cardState.preview.result = data.result;
          }
          cardState.busy = false;
          hideError();
          renderCard();
          showStatusNotice("Saved to your financial records.");
          window.dispatchEvent(new CustomEvent("astra:financial-data-changed", {
            detail: { action_type: cardState.actionType }
          }));
        } catch (error) {
          cardState.busy = false;
          if (error.status === 409) {
            cardState.preview.status = "expired";
          }
          renderCard();
          showError(error.message || "Could not save this preview.");
        }
      }

      async function cancelPreviewCard() {
        if (cardState.busy) {
          return;
        }
        cardState.busy = true;
        renderCard();
        try {
          const data = await apiFetch(
            "/astra/api/previews/" + encodeURIComponent(cardState.token) + "/cancel",
            { method: "POST" }
          );
          cardState.preview = data.preview || cardState.preview;
          cardState.busy = false;
          renderCard();
        } catch (error) {
          cardState.busy = false;
          if (error.status === 409) {
            cardState.preview.status = "expired";
          }
          renderCard();
          showError(error.message || "Could not cancel this preview.");
        }
      }

      renderCard();
    }

    // -----------------------------------------------------------------
    // Streaming chat
    // -----------------------------------------------------------------

    function autoResizeInput() {
      if (!els.input) {
        return;
      }
      els.input.style.height = "auto";
      const next = Math.min(els.input.scrollHeight, 168);
      els.input.style.height = Math.max(24, next) + "px";
    }

    function updateCharCount() {
      if (!els.input || !els.charCount) {
        return;
      }
      const length = els.input.value.length;
      const max = state.maxMessageChars;
      els.charCount.textContent = length + " / " + max;
      els.charCount.classList.toggle("is-near-limit", length >= max * 0.9);
      els.charCount.classList.toggle("is-at-limit", length >= max);
    }

    function updateComposerState() {
      const hasText = Boolean(els.input && els.input.value.trim());
      if (els.sendBtn) {
        els.sendBtn.disabled = state.isGenerating || !hasText;
      }
      if (els.stopBtn) {
        els.stopBtn.classList.toggle("d-none", !state.isGenerating);
      }
      if (els.stopInlineBtn) {
        els.stopInlineBtn.classList.toggle("d-none", !state.isGenerating);
      }
      if (els.typingBar) {
        els.typingBar.classList.toggle("d-none", !state.isGenerating);
      }
      document
        .querySelectorAll(".astra-regenerate-btn")
        .forEach(function (button) {
          button.disabled = state.isGenerating;
        });
      updateCharCount();
    }

    function setGenerating(active) {
      state.isGenerating = active;
      if (active) {
        setPhaseStatus("AI Generating");
      } else {
        setPhaseStatus(
          state.status.base_status_label ||
            state.status.status_label ||
            "Offline Rules Active"
        );
        state.hasStreamedToken = false;
        if (state.typingTimer) {
          window.clearTimeout(state.typingTimer);
          state.typingTimer = null;
        }
      }
      updateComposerState();
    }

    function resetActiveAssistant() {
      state.activeAssistantEl = null;
      state.activeAssistantBubble = null;
      state.activeAssistantNotes = null;
      state.activeAssistantText = "";
      state.hasStreamedToken = false;
    }

    function handleSseBlock(block) {
      const lines = block.split("\n");
      let eventName = "message";
      const dataLines = [];
      lines.forEach(function (line) {
        if (line.indexOf("event:") === 0) {
          eventName = line.slice(6).trim();
        } else if (line.indexOf("data:") === 0) {
          dataLines.push(line.slice(5).trim());
        }
      });
      if (!dataLines.length) {
        return;
      }
      let data;
      try {
        data = JSON.parse(dataLines.join("\n"));
      } catch (_error) {
        return;
      }
      handleSseEvent(eventName, data);
    }

    function handleSseEvent(eventName, data) {
      if (eventName === "meta") {
        setPhaseStatus("AI Generating");
        if (data.conversation_id) {
          setActiveConversation(data.conversation_id);
        }
        const deterministicRules =
          data.deterministic === true && data.engine === "rules";
        if (data.provider && !deterministicRules) {
          const isRules = data.provider === "rules";
          applyProviderStatus(
            data.status_label || (isRules ? "Rule-based Mode" : "Local AI Online"),
            !isRules || data.status_label !== "Local AI Offline",
            data.provider
          );
        }
        if (els.typingText) {
          els.typingText.textContent = "Finvora AI is thinking…";
        }
        return;
      }
      if (eventName === "status") {
        if (data.status_label) {
          applyProviderStatus(data.status_label, false, data.provider || "rules");
        }
        if (data.notice) {
          showStatusNotice(data.notice);
        }
        return;
      }
      if (eventName === "card") {
        if (state.activeAssistantEl && data && data.card) {
          const cardsEl = state.activeAssistantEl._astra.cards;
          if (cardsEl) {
            while (cardsEl.firstChild) {
              cardsEl.removeChild(cardsEl.firstChild);
            }
            renderMessageCard(cardsEl, data.card);
          }
          state.activeCardRendered = true;
          scrollToBottom(false);
        }
        return;
      }
      if (eventName === "token") {
        if (!state.activeAssistantEl) {
          return;
        }
        const assistant = state.activeAssistantEl._astra;
        if (!state.hasStreamedToken) {
          state.hasStreamedToken = true;
          while (assistant.bubble.firstChild) {
            assistant.bubble.removeChild(assistant.bubble.firstChild);
          }
          if (assistant.cards) {
            assistant.cards
              .querySelectorAll("[data-loading='true']")
              .forEach(function (node) {
                node.remove();
              });
          }
          if (els.typingBar) {
            els.typingBar.classList.add("d-none");
          }
        }
        state.activeAssistantText += data.text || "";
        renderMarkdown(assistant.bubble, state.activeAssistantText);
        assistant.bubble.dataset.rawContent = state.activeAssistantText;
        scrollToBottom(false);
        return;
      }
      if (eventName === "cancelled") {
        if (state.activeAssistantEl) {
          state.activeAssistantEl.classList.remove("streaming");
          state.activeAssistantEl.classList.add("was-cancelled");
        }
        return;
      }
      if (eventName === "error") {
        const message = data.message || "The response was interrupted.";
        if (state.activeAssistantEl) {
          addMessageNote(state.activeAssistantEl, message, "error");
        }
        showError(message);
        return;
      }
      if (eventName === "done") {
        if (state.activeAssistantEl) {
          const assistant = state.activeAssistantEl._astra;
          state.activeAssistantEl.classList.remove("streaming");
          if (data.cancelled) {
            if (state.activeAssistantText) {
              addMessageNote(
                state.activeAssistantEl,
                "Generation stopped. Partial response kept.",
                "cancelled"
              );
            } else {
              assistant.bubble.textContent = "Generation stopped.";
            }
          }
          if (data.card && !state.activeCardRendered) {
            const cardsEl = state.activeAssistantEl._astra.cards;
            if (cardsEl) {
              while (cardsEl.firstChild) {
                cardsEl.removeChild(cardsEl.firstChild);
              }
              renderMessageCard(cardsEl, data.card);
            }
            state.activeCardRendered = true;
          }
          if (state.activeAssistantEl && data.message_id) {
            state.activeAssistantEl.dataset.messageId = String(
              data.message_id
            );
          }
          if (state.activeAssistantText) {
            const meta = assistant.meta;
            if (!meta.querySelector(".astra-message-action")) {
              addAssistantActions(
                meta,
                assistant.bubble,
                true,
                state.activeAssistantEl,
                state.activeAssistantText
              );
            }
          }
        }
        setPhaseStatus(
          state.status.base_status_label ||
            state.status.status_label ||
            "Offline Rules Active"
        );
        if (data.conversation_id) {
          setActiveConversation(data.conversation_id);
        }
        const deterministicRules =
          data.deterministic === true && data.engine === "rules";
        if (data.provider && !deterministicRules) {
          applyProviderStatus(
            data.status_label ||
              (data.provider === "rules" ? "Rule-based Mode" : "Local AI Online"),
            data.status_label !== "Local AI Offline",
            data.provider
          );
        }
        loadConversations();
        return;
      }
    }

    async function consumeEventStream(response) {
      if (!response.body || !response.body.getReader) {
        throw new Error("Streaming is not supported by this browser.");
      }
      const reader = response.body.getReader();
      const decoder = new TextDecoder("utf-8");
      let buffer = "";
      while (true) {
        const result = await reader.read();
        if (result.done) {
          break;
        }
        buffer += decoder.decode(result.value, { stream: true });
        buffer = buffer.replace(/\r\n/g, "\n");
        let boundary = buffer.indexOf("\n\n");
        while (boundary !== -1) {
          const block = buffer.slice(0, boundary);
          buffer = buffer.slice(boundary + 2);
          if (block.trim()) {
            handleSseBlock(block);
          }
          boundary = buffer.indexOf("\n\n");
        }
      }
      buffer += decoder.decode();
      if (buffer.trim()) {
        handleSseBlock(buffer);
      }
    }

    async function sendMessage(content, options) {
      const opts = options || {};
      if (state.isGenerating) {
        return false;
      }
      const isRegenerate = Boolean(opts.regenerate);
      let messageText = "";
      if (!isRegenerate) {
        messageText = String(content || "").trim();
        if (!messageText) {
          return false;
        }
        if (messageText.length > state.maxMessageChars) {
          showError(
            "Messages must be " + state.maxMessageChars + " characters or fewer."
          );
          return false;
        }
      }
      if (isRegenerate && !state.currentConversationId) {
        showError("There is no response to regenerate yet.");
        return false;
      }

      hideError();
      if (isRegenerate) {
        const rendered = els.messages
          ? Array.from(els.messages.querySelectorAll(".astra-message"))
          : [];
        for (let i = rendered.length - 1; i >= 0; i -= 1) {
          if (rendered[i].dataset.role === "assistant") {
            rendered[i].remove();
            break;
          }
        }
      } else {
        appendMessageElement({
          role: "user",
          content: messageText,
          created_at: new Date().toISOString(),
        });
        scrollToBottom(true);
      }

      const assistantEl = appendMessageElement(
        {
          role: "assistant",
          content: "",
          created_at: new Date().toISOString(),
        },
        { streaming: true }
      );
      state.activeAssistantEl = assistantEl;
      state.activeAssistantBubble = assistantEl._astra.bubble;
      state.activeAssistantNotes = assistantEl._astra.notes;
      state.activeAssistantText = "";
      state.hasStreamedToken = false;
      state.activeCardRendered = false;
      scrollToBottom(true);

      const generationId = generateId();
      state.generationId = generationId;
      state.stopRequested = false;
      const controller = new AbortController();
      state.controller = controller;
      setGenerating(true);

      const payload = { generation_id: generationId };
      if (state.currentConversationId) {
        payload.conversation_id = state.currentConversationId;
      }
      if (isRegenerate) {
        payload.regenerate = true;
      } else {
        payload.content = messageText;
      }
      if (els.languageSelect && els.languageSelect.value) {
        payload.language = els.languageSelect.value;
      }

      let initialConversationId = state.currentConversationId;
      try {
        const response = await fetch("/astra/api/chat", {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            Accept: "text/event-stream",
            "X-CSRFToken": csrfToken(),
          },
          credentials: "same-origin",
          body: JSON.stringify(payload),
          signal: controller.signal,
        });
        if (!response.ok) {
          let errorData = {};
          try {
            errorData = await response.json();
          } catch (_error) {
            errorData = {};
          }
          throw new Error(
            errorData.error || "Finvora AI could not process that request."
          );
        }
        await consumeEventStream(response);
        if (state.activeAssistantEl) {
          state.activeAssistantEl.classList.remove("streaming");
        }
      } catch (error) {
        if (error && error.name === "AbortError") {
          if (state.activeAssistantEl) {
            state.activeAssistantEl.classList.remove("streaming");
            if (state.activeAssistantText) {
              addMessageNote(
                state.activeAssistantEl,
                "Generation stopped. Partial response kept.",
                "cancelled"
              );
            } else {
              const assistant = state.activeAssistantEl._astra;
              assistant.bubble.textContent = "Generation stopped.";
            }
          }
        } else {
          const messageText =
            (error && error.message) || "Finvora AI could not reach the server.";
          showError(messageText);
          if (state.activeAssistantEl) {
            state.activeAssistantEl.classList.remove("streaming");
            const assistant = state.activeAssistantEl._astra;
            if (!state.activeAssistantText) {
              assistant.bubble.textContent = "";
              addMessageNote(state.activeAssistantEl, messageText, "error");
            } else {
              addMessageNote(state.activeAssistantEl, messageText, "error");
            }
          }
          if (isRegenerate && initialConversationId) {
            selectConversation(initialConversationId);
          }
        }
        loadConversations();
      } finally {
        if (state.activeAssistantEl && state.activeAssistantEl._astra && state.activeAssistantEl._astra.cards) {
          state.activeAssistantEl._astra.cards
            .querySelectorAll("[data-loading='true']")
            .forEach(function (node) {
              node.remove();
            });
        }
        if (state.typingTimer) {
          window.clearTimeout(state.typingTimer);
          state.typingTimer = null;
        }
        state.controller = null;
        state.generationId = null;
        setGenerating(false);
        resetActiveAssistant();
      }
      return true;
    }

    async function stopGeneration() {
      if (!state.isGenerating) {
        return;
      }
      state.stopRequested = true;
      const generationId = state.generationId;
      if (generationId) {
        try {
          fetch(
            "/astra/api/chat/" + encodeURIComponent(generationId) + "/cancel",
            {
              method: "POST",
              headers: {
                Accept: "application/json",
                "X-CSRFToken": csrfToken(),
              },
              credentials: "same-origin",
            }
          ).catch(function () {
            /* Abort below still stops the client stream. */
          });
        } catch (_error) {
          /* Ignore cancellation request errors. */
        }
      }
      const controller = state.controller;
      if (controller) {
        // Give the server a moment to finish the cancelled stream and keep
        // any partial response before forcibly aborting the connection.
        window.setTimeout(function () {
          if (state.controller === controller) {
            controller.abort();
          }
        }, 2500);
      }
    }

    async function regenerateResponse() {
      if (state.isGenerating) {
        return;
      }
      if (!state.currentConversationId) {
        showError("There is no response to regenerate yet.");
        return;
      }
      await sendMessage("", { regenerate: true });
    }

    function submitComposer() {
      if (state.isGenerating || !els.input) {
        return;
      }
      const content = els.input.value.trim();
      if (!content) {
        updateComposerState();
        return;
      }
      if (content.length > state.maxMessageChars) {
        showError(
          "Messages must be " + state.maxMessageChars + " characters or fewer."
        );
        return;
      }
      els.input.value = "";
      autoResizeInput();
      updateComposerState();
      sendMessage(content).then(function (started) {
        if (!started && els.input && !els.input.value) {
          els.input.value = content;
          autoResizeInput();
          updateComposerState();
        }
      });
    }

    // -----------------------------------------------------------------
    // Quick commands
    // -----------------------------------------------------------------

    function hideCommandMenu() {
      state.commandMenuOpen = false;
      state.commandMatches = [];
      state.commandIndex = 0;
      if (els.commandMenu) {
        els.commandMenu.classList.add("d-none");
        while (els.commandMenu.firstChild) {
          els.commandMenu.removeChild(els.commandMenu.firstChild);
        }
      }
      if (els.input) {
        els.input.setAttribute("aria-expanded", "false");
      }
    }

    function applyCommand(command) {
      if (!els.input) {
        return;
      }
      els.input.value = command + " ";
      hideCommandMenu();
      autoResizeInput();
      updateComposerState();
      els.input.focus();
    }

    function renderCommandMenu() {
      if (!els.input || !els.commandMenu) {
        return;
      }
      const raw = els.input.value || "";
      if (!raw.startsWith("/") || /\s/.test(raw)) {
        hideCommandMenu();
        return;
      }
      const prefix = raw.toLowerCase();
      const matches = state.commands.filter(function (item) {
        return String(item.command || "").toLowerCase().startsWith(prefix);
      });
      if (!matches.length) {
        hideCommandMenu();
        return;
      }
      state.commandMatches = matches;
      state.commandMenuOpen = true;
      if (state.commandIndex >= matches.length) {
        state.commandIndex = 0;
      }
      while (els.commandMenu.firstChild) {
        els.commandMenu.removeChild(els.commandMenu.firstChild);
      }
      matches.forEach(function (item, index) {
        const button = createEl("button", "astra-command-item");
        button.type = "button";
        button.setAttribute("role", "option");
        button.setAttribute(
          "aria-selected",
          index === state.commandIndex ? "true" : "false"
        );
        if (index === state.commandIndex) {
          button.classList.add("active");
        }
        button.appendChild(createEl("code", "", item.command));
        button.appendChild(createEl("span", "astra-command-label", item.label));
        button.appendChild(
          createEl("span", "astra-command-desc", item.description)
        );
        if (item.requires_confirmation) {
          button.appendChild(
            createEl("span", "astra-command-badge", "Preview + confirm")
          );
        }
        button.addEventListener("mousedown", function (event) {
          event.preventDefault();
          applyCommand(item.command);
        });
        els.commandMenu.appendChild(button);
      });
      els.commandMenu.classList.remove("d-none");
      els.input.setAttribute("aria-expanded", "true");
    }

    async function loadCommands() {
      if (state.commands.length) {
        return;
      }
      try {
        const data = await apiFetch("/astra/api/commands");
        if (Array.isArray(data.commands)) {
          state.commands = data.commands;
        }
      } catch (_error) {
        /* Slash commands remain optional when loading fails. */
      }
    }

    // -----------------------------------------------------------------
    // Memory, preferences and local voice settings
    // -----------------------------------------------------------------

    function renderVoiceSettingsStatus(voice) {
      if (!els.voiceSettingsStatus) {
        return;
      }
      const info = voice || {};
      function describeVoice(available, ready, engine) {
        if (!available) {
          return "not installed";
        }
        if (!ready) {
          return (
            "installed (" +
            (engine || "local") +
            "); configure a local model path"
          );
        }
        return "available (" + (engine || "local") + ")";
      }
      const stt = describeVoice(
        info.stt_available,
        info.stt_ready,
        info.stt_engine
      );
      const tts = describeVoice(
        info.tts_available,
        info.tts_ready,
        info.tts_engine
      );
      els.voiceSettingsStatus.textContent =
        "Local speech-to-text: " +
        stt +
        ". Local text-to-speech: " +
        tts +
        ". Audio never leaves this machine; no models are downloaded automatically.";
    }

    function updateTtsUi() {
      const enabled = Boolean(state.ttsEnabled);
      if (els.ttsToggle) {
        els.ttsToggle.setAttribute("aria-pressed", enabled ? "true" : "false");
        els.ttsToggle.title = enabled
          ? "Spoken replies: on (local only)"
          : "Spoken replies: muted";
        els.ttsToggle.setAttribute(
          "aria-label",
          enabled ? "Mute spoken replies" : "Unmute spoken replies"
        );
        const icon = els.ttsToggle.querySelector("i");
        if (icon) {
          icon.className = enabled ? "bi bi-volume-up" : "bi bi-volume-mute";
        }
      }
      if (els.voiceSettingsTtsToggle) {
        els.voiceSettingsTtsToggle.checked = enabled;
      }
      try {
        window.localStorage.setItem("astra_tts_muted", enabled ? "0" : "1");
      } catch (_error) {
        /* Local storage is optional. */
      }
    }

    function toggleTts() {
      state.ttsEnabled = !state.ttsEnabled;
      updateTtsUi();
      if (!state.ttsEnabled && state.audioPlayer) {
        try {
          state.audioPlayer.pause();
        } catch (_error) {
          /* Ignore. */
        }
      }
      showStatusNotice(
        state.ttsEnabled
          ? "Spoken replies enabled (local TTS when installed)."
          : "Spoken replies muted."
      );
    }

    async function refreshVoiceStatus() {
      try {
        const data = await apiFetch("/astra/api/voice/status");
        if (data && data.voice) {
          state.status.voice = data.voice;
          renderVoiceSettingsStatus(data.voice);
        }
      } catch (_error) {
        renderVoiceSettingsStatus(state.status.voice || {});
      }
    }

    function syncPreferenceControls() {
      const prefs = state.preferences || {};
      if (els.memoryEnabledToggle) {
        els.memoryEnabledToggle.checked = prefs.memory_enabled !== false;
      }
      if (els.conciseToggle) {
        els.conciseToggle.checked = Boolean(prefs.concise_responses);
      }
      if (els.currencySelect) {
        els.currencySelect.value = prefs.display_currency || "INR";
      }
    }

    async function savePreferencePatch(patch) {
      try {
        const data = await apiFetch("/astra/api/preferences", {
          method: "PATCH",
          json: patch,
        });
        state.preferences = data.preferences || state.preferences;
        syncPreferenceControls();
        hideError();
        return true;
      } catch (error) {
        showError(error.message || "Could not save preference.");
        syncPreferenceControls();
        return false;
      }
    }

    function renderMemoryList() {
      if (!els.memoryList) {
        return;
      }
      while (els.memoryList.firstChild) {
        els.memoryList.removeChild(els.memoryList.firstChild);
      }
      if (els.memoryEmpty) {
        els.memoryEmpty.classList.toggle("d-none", state.memories.length > 0);
      }
      state.memories.forEach(function (entry) {
        const row = createEl("div", "astra-memory-item");
        const body = createEl("div", "min-w-0");
        body.appendChild(
          createEl(
            "div",
            "astra-memory-meta",
            (entry.kind || "note") + " · " + (entry.key || "")
          )
        );
        body.appendChild(createEl("div", "astra-memory-value", entry.value));
        const removeBtn = createEl(
          "button",
          "astra-icon-btn astra-memory-delete"
        );
        removeBtn.type = "button";
        removeBtn.title = "Delete memory";
        removeBtn.setAttribute(
          "aria-label",
          "Delete memory " + (entry.key || "")
        );
        removeBtn.appendChild(createIcon("bi-x-lg"));
        removeBtn.addEventListener("click", async function () {
          try {
            await apiFetch(
              "/astra/api/memory/" + encodeURIComponent(entry.id),
              { method: "DELETE" }
            );
            state.memories = state.memories.filter(function (item) {
              return item.id !== entry.id;
            });
            renderMemoryList();
          } catch (error) {
            if (els.memoryFeedback) {
              els.memoryFeedback.textContent =
                error.message || "Could not delete memory.";
            }
          }
        });
        row.appendChild(body);
        row.appendChild(removeBtn);
        els.memoryList.appendChild(row);
      });
    }

    async function loadMemory() {
      if (els.memoryFeedback) {
        els.memoryFeedback.textContent = "";
      }
      try {
        const data = await apiFetch("/astra/api/memory");
        state.memories = Array.isArray(data.memories) ? data.memories : [];
        if (typeof data.memory_enabled === "boolean") {
          state.preferences.memory_enabled = data.memory_enabled;
        }
        renderMemoryList();
      } catch (error) {
        if (els.memoryFeedback) {
          els.memoryFeedback.textContent =
            error.message || "Could not load saved memories.";
        }
      }
    }

    function openMemoryModal() {
      syncPreferenceControls();
      updateTtsUi();
      renderVoiceSettingsStatus(state.status.voice || {});
      if (memoryModal) {
        memoryModal.show();
      } else if (els.memoryModalEl) {
        els.memoryModalEl.classList.add("show");
      }
      loadMemory();
      refreshVoiceStatus();
    }

    async function addMemoryFromForm() {
      if (!els.memoryValueInput) {
        return;
      }
      const value = els.memoryValueInput.value.trim();
      if (!value) {
        if (els.memoryFeedback) {
          els.memoryFeedback.textContent = "Enter a memory value first.";
        }
        return;
      }
      const payload = {
        key: els.memoryKeyInput ? els.memoryKeyInput.value.trim() : "",
        value: value,
        kind: els.memoryKindSelect ? els.memoryKindSelect.value : "preference",
      };
      try {
        await apiFetch("/astra/api/memory", { method: "POST", json: payload });
        if (els.memoryValueInput) {
          els.memoryValueInput.value = "";
        }
        if (els.memoryKeyInput) {
          els.memoryKeyInput.value = "";
        }
        if (els.memoryFeedback) {
          els.memoryFeedback.textContent = "";
        }
        await loadMemory();
      } catch (error) {
        if (els.memoryFeedback) {
          els.memoryFeedback.textContent =
            error.message || "Could not save memory.";
        }
      }
    }

    // -----------------------------------------------------------------
    // Optional local voice recording and editable preview
    // -----------------------------------------------------------------

    function setVoiceRecordingUi(recording) {
      if (els.voiceBar) {
        els.voiceBar.classList.toggle("d-none", !recording);
      }
      if (els.voiceListeningStatus) {
        els.voiceListeningStatus.classList.toggle("d-none", !recording);
      }
      if (els.voiceBtn) {
        els.voiceBtn.classList.toggle("is-recording", recording);
        const icon = els.voiceBtn.querySelector("i");
        if (icon) {
          icon.className = recording ? "bi bi-stop-fill" : "bi bi-mic";
        }
        els.voiceBtn.setAttribute(
          "aria-label",
          recording ? "Stop voice recording" : "Record voice message"
        );
      }
      if (recording) {
        setPhaseStatus("Voice Listening");
      } else if (!state.isGenerating) {
        setPhaseStatus(
          state.status.base_status_label ||
            state.status.status_label ||
            "Offline Rules Active"
        );
      }
    }

    function cleanupVoiceStream() {
      if (state.voice.timer) {
        window.clearInterval(state.voice.timer);
        state.voice.timer = null;
      }
      if (state.voice.stream) {
        state.voice.stream.getTracks().forEach(function (track) {
          try {
            track.stop();
          } catch (_error) {
            /* Ignore. */
          }
        });
      }
      state.voice.stream = null;
      state.voice.recording = false;
      state.voice.mediaRecorder = null;
      setVoiceRecordingUi(false);
    }

    async function uploadVoiceRecording(blob, extension) {
      if (!blob || !blob.size) {
        showError("No audio was recorded. Please try again.");
        return;
      }
      if (els.voiceBarText) {
        els.voiceBarText.textContent = "Transcribing locally…";
      }
      if (els.voiceBar) {
        els.voiceBar.classList.remove("d-none");
      }
      if (els.voiceListeningStatus) {
        els.voiceListeningStatus.classList.add("d-none");
      }
      try {
        const form = new FormData();
        form.append("audio", blob, "recording" + (extension || ".webm"));
        if (els.languageSelect) {
          form.append("language", els.languageSelect.value || "auto");
        }
        const response = await fetch("/astra/api/voice/transcribe", {
          method: "POST",
          headers: {
            Accept: "application/json",
            "X-CSRFToken": csrfToken(),
          },
          credentials: "same-origin",
          body: form,
        });
        let data = {};
        try {
          data = await response.json();
        } catch (_error) {
          data = {};
        }
        if (!response.ok) {
          throw new Error(
            data.error || "Local speech-to-text is not available."
          );
        }
        const text = String(data.text || "").trim();
        if (!text) {
          throw new Error(
            "No speech was detected. Try recording again or type your message."
          );
        }
        if (els.voicePreviewText) {
          els.voicePreviewText.value = text;
        }
        if (els.voicePreview) {
          els.voicePreview.classList.remove("d-none");
          if (els.voicePreviewText) {
            els.voicePreviewText.focus();
          }
        }
        hideError();
      } catch (error) {
        showError(
          error.message || "Local speech-to-text is not available."
        );
      } finally {
        if (els.voiceBar) {
          els.voiceBar.classList.add("d-none");
        }
      }
    }

    function stopVoiceRecording(cancel) {
      state.voice.cancelled = Boolean(cancel);
      const recorder = state.voice.mediaRecorder;
      if (recorder && state.voice.recording) {
        try {
          recorder.stop();
        } catch (_error) {
          cleanupVoiceStream();
        }
      } else {
        const hadStream = Boolean(state.voice.stream);
        cleanupVoiceStream();
        if (hadStream && !cancel) {
          if (els.voicePreview) {
            els.voicePreview.classList.remove("d-none");
          }
        }
      }
    }

    async function startVoiceRecording() {
      if (state.voice.recording) {
        stopVoiceRecording(false);
        return;
      }
      if (
        !navigator.mediaDevices ||
        typeof navigator.mediaDevices.getUserMedia !== "function" ||
        typeof window.MediaRecorder !== "function"
      ) {
        showError(
          "Voice recording is not supported in this browser. You can still type your message."
        );
        return;
      }
      let stream;
      try {
        stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      } catch (_error) {
        showError(
          "Microphone permission was denied or no microphone is available. Text chat remains available."
        );
        return;
      }
      const chunks = [];
      let recorder;
      try {
        recorder = new MediaRecorder(stream);
      } catch (_error) {
        stream.getTracks().forEach(function (track) {
          track.stop();
        });
        showError("Voice recording could not start in this browser.");
        return;
      }
      state.voice.stream = stream;
      state.voice.mediaRecorder = recorder;
      state.voice.chunks = chunks;
      state.voice.cancelled = false;
      state.voice.recording = true;
      state.voice.startedAt = Date.now();
      recorder.addEventListener("dataavailable", function (event) {
        if (event.data && event.data.size > 0) {
          chunks.push(event.data);
        }
      });
      recorder.addEventListener("stop", function () {
        const mime = recorder.mimeType || "audio/webm";
        const extension = mime.indexOf("wav") !== -1
          ? ".wav"
          : mime.indexOf("ogg") !== -1
            ? ".ogg"
            : mime.indexOf("mp4") !== -1
              ? ".m4a"
              : ".webm";
        const cancelled = state.voice.cancelled;
        const blob = new Blob(chunks, { type: mime });
        cleanupVoiceStream();
        if (!cancelled) {
          uploadVoiceRecording(blob, extension);
        }
      });
      recorder.start();
      setVoiceRecordingUi(true);
      if (els.voiceBarText) {
        els.voiceBarText.textContent = "Listening… speak your expense or question";
      }
      if (els.voiceTimer) {
        els.voiceTimer.textContent = "0:00";
      }
      state.voice.timer = window.setInterval(function () {
        const seconds = Math.floor((Date.now() - state.voice.startedAt) / 1000);
        const mins = Math.floor(seconds / 60);
        const secs = seconds % 60;
        if (els.voiceTimer) {
          els.voiceTimer.textContent =
            mins + ":" + (secs < 10 ? "0" : "") + secs;
        }
      }, 500);
    }

    // -----------------------------------------------------------------
    // Event bindings
    // -----------------------------------------------------------------

    if (els.input) {
      els.input.addEventListener("input", function () {
        autoResizeInput();
        updateComposerState();
        renderCommandMenu();
      });
      els.input.addEventListener("keydown", function (event) {
        const menuOpen =
          state.commandMenuOpen && state.commandMatches.length > 0;
        if (menuOpen) {
          if (event.key === "ArrowDown") {
            event.preventDefault();
            state.commandIndex =
              (state.commandIndex + 1) % state.commandMatches.length;
            renderCommandMenu();
            return;
          }
          if (event.key === "ArrowUp") {
            event.preventDefault();
            state.commandIndex =
              (state.commandIndex - 1 + state.commandMatches.length) %
              state.commandMatches.length;
            renderCommandMenu();
            return;
          }
          if (event.key === "Enter" && !event.shiftKey) {
            event.preventDefault();
            applyCommand(state.commandMatches[state.commandIndex].command);
            return;
          }
          if (event.key === "Tab") {
            event.preventDefault();
            applyCommand(state.commandMatches[state.commandIndex].command);
            return;
          }
          if (event.key === "Escape") {
            event.preventDefault();
            hideCommandMenu();
            return;
          }
        }
        if (
          event.key === "Enter" &&
          !event.shiftKey &&
          !event.isComposing
        ) {
          event.preventDefault();
          hideCommandMenu();
          submitComposer();
        }
      });
    }

    if (els.searchInput) {
      els.searchInput.addEventListener("input", function () {
        state.searchQuery = els.searchInput.value || "";
        if (searchTimer) {
          window.clearTimeout(searchTimer);
        }
        searchTimer = window.setTimeout(function () {
          loadConversations();
        }, 220);
      });
    }
    if (els.archiveFilter) {
      els.archiveFilter.addEventListener("change", function () {
        state.archiveFilter = els.archiveFilter.value || "active";
        loadConversations();
      });
    }
    if (els.retryStatusBtn) {
      els.retryStatusBtn.addEventListener("click", retryProviderStatus);
    }
    if (els.scrollBottomBtn) {
      els.scrollBottomBtn.addEventListener("click", function () {
        scrollToBottom(true);
      });
    }
    if (els.messages) {
      els.messages.addEventListener("scroll", updateScrollButton, {
        passive: true,
      });
    }
    if (els.voiceBtn) {
      els.voiceBtn.addEventListener("click", function () {
        if (state.voice.recording) {
          stopVoiceRecording(false);
        } else {
          startVoiceRecording();
        }
      });
    }
    if (els.voiceStopBtn) {
      els.voiceStopBtn.addEventListener("click", function () {
        stopVoiceRecording(false);
      });
    }
    if (els.voiceCancelBtn) {
      els.voiceCancelBtn.addEventListener("click", function () {
        stopVoiceRecording(true);
      });
    }
    if (els.voiceCancelPreviewBtn) {
      els.voiceCancelPreviewBtn.addEventListener("click", function () {
        if (els.voicePreview) {
          els.voicePreview.classList.add("d-none");
        }
        if (els.voicePreviewText) {
          els.voicePreviewText.value = "";
        }
      });
    }
    if (els.voiceUseBtn) {
      els.voiceUseBtn.addEventListener("click", function () {
        if (!els.voicePreviewText || !els.input) {
          return;
        }
        const text = els.voicePreviewText.value.trim();
        if (!text) {
          showError("The transcription preview is empty.");
          return;
        }
        els.input.value = text;
        autoResizeInput();
        updateComposerState();
        if (els.voicePreview) {
          els.voicePreview.classList.add("d-none");
        }
        els.input.focus();
        showStatusNotice(
          "Transcription inserted into the message. Review and send when ready."
        );
      });
    }
    if (els.ttsToggle) {
      els.ttsToggle.addEventListener("click", toggleTts);
    }
    if (els.voiceSettingsTtsToggle) {
      els.voiceSettingsTtsToggle.addEventListener("change", function () {
        state.ttsEnabled = Boolean(els.voiceSettingsTtsToggle.checked);
        updateTtsUi();
      });
    }
    if (els.memoryBtn) {
      els.memoryBtn.addEventListener("click", openMemoryModal);
    }
    if (els.settingsBtn) {
      els.settingsBtn.addEventListener("click", openMemoryModal);
    }
    if (els.memoryEnabledToggle) {
      els.memoryEnabledToggle.addEventListener("change", function () {
        savePreferencePatch({
          memory_enabled: Boolean(els.memoryEnabledToggle.checked),
        });
      });
    }
    if (els.conciseToggle) {
      els.conciseToggle.addEventListener("change", function () {
        savePreferencePatch({
          concise_responses: Boolean(els.conciseToggle.checked),
        });
      });
    }
    if (els.currencySelect) {
      els.currencySelect.addEventListener("change", function () {
        savePreferencePatch({ display_currency: els.currencySelect.value });
      });
    }
    if (els.memoryAddBtn) {
      els.memoryAddBtn.addEventListener("click", addMemoryFromForm);
    }
    if (els.memoryValueInput) {
      els.memoryValueInput.addEventListener("keydown", function (event) {
        if (event.key === "Enter") {
          event.preventDefault();
          addMemoryFromForm();
        }
      });
    }
    if (els.memoryClearBtn) {
      els.memoryClearBtn.addEventListener("click", async function () {
        try {
          await apiFetch("/astra/api/memory", { method: "DELETE" });
          state.memories = [];
          renderMemoryList();
        } catch (error) {
          if (els.memoryFeedback) {
            els.memoryFeedback.textContent =
              error.message || "Could not clear memory.";
          }
        }
      });
    }
    if (els.resetPreferencesBtn) {
      els.resetPreferencesBtn.addEventListener("click", async function () {
        try {
          const data = await apiFetch("/astra/api/preferences", {
            method: "DELETE",
          });
          state.preferences = data.preferences || state.preferences;
          syncPreferenceControls();
          if (els.languageSelect) {
            els.languageSelect.value = state.preferences.language || "auto";
          }
          hideError();
        } catch (error) {
          showError(error.message || "Could not reset preferences.");
        }
      });
    }

    if (els.composerForm) {
      els.composerForm.addEventListener("submit", function (event) {
        event.preventDefault();
        submitComposer();
      });
    }

    if (els.stopBtn) {
      els.stopBtn.addEventListener("click", stopGeneration);
    }
    if (els.stopInlineBtn) {
      els.stopInlineBtn.addEventListener("click", stopGeneration);
    }
    if (els.errorDismiss) {
      els.errorDismiss.addEventListener("click", hideError);
    }
    if (els.newChatBtn) {
      els.newChatBtn.addEventListener("click", function () {
        if (state.isGenerating) {
          stopGeneration();
        }
        resetToNewChat({ focus: true });
      });
    }
    if (els.clearHistoryBtn) {
      els.clearHistoryBtn.addEventListener("click", confirmClearHistory);
    }
    if (els.languageSelect) {
      els.languageSelect.addEventListener("change", saveLanguage);
    }
    if (els.retentionSelect) {
      els.retentionSelect.addEventListener("change", saveRetention);
    }
    if (els.historyToggle) {
      els.historyToggle.addEventListener("click", openHistoryDrawer);
    }
    if (els.historyClose) {
      els.historyClose.addEventListener("click", closeHistoryDrawer);
    }
    if (els.historyBackdrop) {
      els.historyBackdrop.addEventListener("click", closeHistoryDrawer);
    }
    if (els.suggestions) {
      els.suggestions
        .querySelectorAll("[data-prompt]")
        .forEach(function (button) {
          button.addEventListener("click", function () {
            if (state.isGenerating) {
              return;
            }
            const prompt = button.getAttribute("data-prompt") || "";
            if (prompt) {
              sendMessage(prompt);
            }
          });
        });
    }
    if (els.renameForm) {
      els.renameForm.addEventListener("submit", submitRename);
    }
    if (els.renameInput) {
      els.renameInput.addEventListener("input", function () {
        els.renameInput.classList.remove("is-invalid");
        if (els.renameError) {
          els.renameError.textContent = "";
        }
      });
    }
    if (els.confirmButton) {
      els.confirmButton.addEventListener("click", runConfirmAction);
    }
    if (els.sidebarToggle && els.shell) {
      els.sidebarToggle.addEventListener("click", function () {
        const collapsed = els.shell.classList.toggle("astra-sidebar-collapsed");
        els.sidebarToggle.classList.toggle("is-active", collapsed);
        els.sidebarToggle.setAttribute("aria-expanded", collapsed ? "false" : "true");
        els.sidebarToggle.title = collapsed ? "Expand history" : "Collapse history";
        const icon = els.sidebarToggle.querySelector("i");
        if (icon) {
          icon.className = collapsed
            ? "bi bi-layout-sidebar"
            : "bi bi-layout-sidebar-inset";
        }
      });
    }
    if (els.fullscreenToggle && els.shell) {
      function updateFullscreenButton() {
        const active = els.shell.classList.contains("astra-fullscreen");
        els.fullscreenToggle.setAttribute("aria-label", active ? "Exit fullscreen chat" : "Toggle fullscreen chat");
        els.fullscreenToggle.title = active ? "Exit fullscreen" : "Expand chat";
        const icon = els.fullscreenToggle.querySelector("i");
        if (icon) {
          icon.className = active ? "bi bi-fullscreen-exit" : "bi bi-arrows-fullscreen";
        }
      }
      els.fullscreenToggle.addEventListener("click", function () {
        els.shell.classList.toggle("astra-fullscreen");
        updateFullscreenButton();
      });
      document.addEventListener("fullscreenchange", updateFullscreenButton);
    }
    if (els.clearContextBtn) {
      els.clearContextBtn.addEventListener("click", async function () {
        if (!state.currentConversationId) {
          return;
        }
        try {
          await apiFetch(
            "/astra/api/conversations/" + encodeURIComponent(state.currentConversationId) + "/context",
            { method: "DELETE" }
          );
          showStatusNotice("Follow-up context cleared for this conversation.");
        } catch (error) {
          showError(error.message || "Could not clear follow-up context.");
        }
      });
    }
    document.addEventListener("keydown", function (event) {
      if (event.key === "Escape" && els.shell && els.shell.classList.contains("astra-fullscreen")) {
        els.shell.classList.remove("astra-fullscreen");
        if (els.fullscreenToggle) {
          const icon = els.fullscreenToggle.querySelector("i");
          if (icon) {
            icon.className = "bi bi-arrows-fullscreen";
          }
          els.fullscreenToggle.title = "Expand chat";
        }
      }
      if (event.key === "Escape" && els.shell && els.shell.classList.contains("astra-history-open")) {
        closeHistoryDrawer();
      }
    });

    // Initial paint
    renderConversations();
    updateStatus(state.status);
    updateTtsUi();
    loadCommands();
    if (state.archiveFilter && els.archiveFilter) {
      els.archiveFilter.value = state.archiveFilter;
    }
    if (els.languageSelect) {
      els.languageSelect.value = state.preferences.language || "auto";
    }
    if (els.retentionSelect) {
      els.retentionSelect.value = String(
        state.preferences.history_retention_days ?? 90
      );
    }
    autoResizeInput();
    updateComposerState();
    refreshStatus();
    startStatusPolling();
  }
})();
