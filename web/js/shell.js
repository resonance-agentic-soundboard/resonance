/**
 * Resonance Shell: Hardware DJ Deck Title Bar Controller, Sub-browser host,
 * Master Audio & Theme broadcaster.
 */
const MODULE_ROUTES = {
  soundboard: {
    name: "Soundboard",
    url: "/modules/soundboard/index.html",
  },
  videology: {
    name: "Videology",
    url: "/modules/videology/web/index.html",
  },
  agent: {
    name: "Agent Settings",
    url: "/modules/agent/web/index.html",
  },
  bot: {
    name: "Discord Bot Settings",
    url: "/modules/bot/web/index.html",
  },
};

class ShellController {
  constructor() {
    this.currentModule = "soundboard";
    this.iframe = document.getElementById("subBrowserIframe");
    this.loadingOverlay = document.getElementById("loadingOverlay");
    this.drawer = document.getElementById("resonanceDrawer");
    this.backdrop = document.getElementById("drawerBackdrop");
    this.aboutBackdrop = document.getElementById("aboutModalBackdrop");
    this.telemetryPopover = document.getElementById("sysTelemetryPopover");
    this.sysStatusPill = document.getElementById("sysStatusPill");
    this._lastLevelBroadcastTs = 0;
    this.activeAboutTab = "about";
    this.changelogSelectedVersion = "all";
    this.changelogQuery = "";

    this.browserAudio = typeof window.BrowserAudioRedirector === "function"
      ? new window.BrowserAudioRedirector({
          onStateChange: (snap) => {
            this.updateStreamButton(snap);
            this.broadcastStreamState(snap);
          },
          onLevel: (lvl) => {
            const now = performance.now();
            if (now - this._lastLevelBroadcastTs >= 50) {
              this._lastLevelBroadcastTs = now;
              this.broadcastStreamLevel(lvl);
            }
          },
        })
      : null;

    this._bindEvents();
    this._bindHardwareDeck();
    this._initAboutChangelog();
    this._initStage();
    this.updateStreamButton();
  }

  _initStage() {
    // Check URL hash if user deep-linked
    const hash = (window.location.hash || "").replace("#", "").toLowerCase();
    if (MODULE_ROUTES[hash]) {
      this.currentModule = hash;
    }
    this.loadModule(this.currentModule);
  }

  _bindEvents() {
    // Iframe Load Listener
    this.iframe.addEventListener("load", () => {
      this.loadingOverlay.classList.remove("visible");
      this.broadcastSync();
    });

    // Listen for messages from embedded submodules
    window.addEventListener("message", (e) => {
      if (!e.data || typeof e.data !== "object") return;
      if (e.data.type === "RESONANCE_MODULE_READY") {
        this.broadcastSync();
      }
      if (e.data.type === "RESONANCE_STOP_ALL") {
        window.orchestrator.stopAllAudio();
      }
      if (e.data.type === "RESONANCE_TRIGGER_WAKE" || e.data.type === "RESONANCE_TOGGLE_AGENT") {
        window.orchestrator.toggleAgentState(e.data.action || null);
      }
      if (e.data.type === "RESONANCE_TOGGLE_MUTE") {
        window.orchestrator.toggleAgentMute(e.data.action || null);
      }
      if (e.data.type === "RESONANCE_AGENT_STATE_CHANGED") {
        window.orchestrator.pollAll();
      }
      if (e.data.type === "RESONANCE_STREAM_STOP") {
        this.stopBrowserStream();
      }
      if (e.data.type === "RESONANCE_STREAM_SET_MUTE") {
        this.setBrowserStreamMuted(Boolean(e.data.muted));
      }
      if (e.data.type === "RESONANCE_STREAM_SET_VOLUME") {
        this.setBrowserStreamVolume(e.data.volume);
      }
      if (e.data.type === "RESONANCE_STREAM_REQUEST_STATE") {
        this.broadcastStreamState();
      }
    });

    // Listen for theme / endpoint / health / shell status changes
    window.addEventListener("resonance:theme_changed", () => this.broadcastSync());
    window.addEventListener("resonance:endpoints_updated", () => this.broadcastSync());
    window.addEventListener("resonance:health_updated", () => this.broadcastAgentState());
    window.addEventListener("resonance:shell_status", (e) => {
      if (e?.detail?.version) {
        this._syncVersionBadges(e.detail.version);
      }
    });

    // Drawer & About Modal Toggles
    document.getElementById("openDrawerBtn")?.addEventListener("click", () => this.openDrawer());
    document.getElementById("closeDrawerBtn")?.addEventListener("click", () => this.closeDrawer());
    this.backdrop?.addEventListener("click", () => this.closeDrawer());

    document.getElementById("openAboutBtn")?.addEventListener("click", () => this.openAboutModal("about"));
    document.getElementById("drawerVersionPill")?.addEventListener("click", () => this.openAboutModal("changelog"));
    document.getElementById("closeAboutBtn")?.addEventListener("click", () => this.closeAboutModal());
    this.aboutBackdrop?.addEventListener("click", (e) => {
      if (e.target === this.aboutBackdrop) {
        this.closeAboutModal();
      }
    });

    document.querySelectorAll(".about-tab-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        this.setAboutTab(btn.dataset.aboutTab || "about");
      });
    });

    document.getElementById("changelogFilterInput")?.addEventListener("input", (e) => {
      this.changelogQuery = String(e.target.value || "").trim().toLowerCase();
      this._renderChangelogTimeline();
    });

    // Escape Key
    window.addEventListener("keydown", (e) => {
      if (e.key === "Escape") {
        if (this.isAboutModalOpen()) {
          this.closeAboutModal();
          return;
        }
        if (this.isDrawerOpen()) {
          this.closeDrawer();
        }
        if (this.telemetryPopover?.classList.contains("open")) {
          this.telemetryPopover.classList.remove("open");
        }
      }
    });

    // WAKE / SLEEP Toggle
    document.getElementById("btnToggleAgent")?.addEventListener("click", async () => {
      const btn = document.getElementById("btnToggleAgent");
      btn.style.opacity = "0.7";
      await window.orchestrator.toggleAgentState();
      setTimeout(() => { btn.style.opacity = "1"; }, 300);
    });

    // Browser Audio Stream Quick-Toggle (must invoke start synchronously in click gesture)
    document.getElementById("btnToggleBrowserStream")?.addEventListener("click", () => {
      if (!this.browserAudio) return;
      const snap = this.browserAudio.getSnapshot();
      if (snap.active || snap.status === "requesting" || snap.status === "connecting") {
        this.stopBrowserStream();
      } else {
        this.startBrowserStream().catch(() => {});
      }
    });

    document.getElementById("btnResyncBridges")?.addEventListener("click", () => {
      this.broadcastSync();
    });

    document.getElementById("btnReloadStage")?.addEventListener("click", () => {
      this.reloadCurrentModule();
    });

    document.getElementById("btnModeLocal")?.addEventListener("click", async () => {
      const btn = document.getElementById("btnModeLocal");
      if (btn) btn.disabled = true;
      try {
        await window.orchestrator.switchToLocalMode();
      } finally {
        if (btn) btn.disabled = false;
      }
    });

    document.getElementById("btnModeRemote")?.addEventListener("click", () => {
      window.orchestrator.openRemoteModePrompt();
    });

    const connectRemote = async () => {
      const urlInput = document.getElementById("remoteServerUrl");
      const btn = document.getElementById("btnConnectRemote");
      if (!urlInput) return;
      const val = urlInput.value.trim();
      if (!val) {
        urlInput.focus();
        return;
      }
      if (btn) {
        btn.disabled = true;
        btn.textContent = "Connecting...";
      }
      try {
        await window.orchestrator.connectRemoteServer(val);
      } finally {
        if (btn) {
          btn.disabled = false;
          btn.textContent = "Connect";
        }
      }
    };

    document.getElementById("btnConnectRemote")?.addEventListener("click", connectRemote);
    document.getElementById("remoteServerUrl")?.addEventListener("keydown", (e) => {
      if (e.key === "Enter") {
        e.preventDefault();
        connectRemote();
      }
    });

    document.getElementById("btnInstallDeno")?.addEventListener("click", async () => {
      const btn = document.getElementById("btnInstallDeno");
      if (btn) {
        btn.disabled = true;
        btn.textContent = "Downloading...";
      }
      try {
        await window.orchestrator.installDenoRuntime();
      } finally {
        if (btn) {
          btn.disabled = false;
          btn.textContent = "Fetch Deno";
        }
      }
    });
  }

  _bindHardwareDeck() {
    // 1. Consolidated SYS OK Status Pill & Telemetry Popover
    if (this.sysStatusPill && this.telemetryPopover) {
      this.sysStatusPill.addEventListener("click", (e) => {
        e.stopPropagation();
        this.telemetryPopover.classList.toggle("open");
      });

      document.addEventListener("click", (e) => {
        if (!this.telemetryPopover.contains(e.target) && !this.sysStatusPill.contains(e.target)) {
          this.telemetryPopover.classList.remove("open");
        }
      });
    }

    // 2. Hardware Master Gain Rotary / Slider
    const volSlider = document.getElementById("shellMasterVolSlider");
    if (volSlider) {
      volSlider.addEventListener("input", (e) => {
        const val = parseFloat(e.target.value);
        this.updateGainVisuals(val);
        this.forwardVolumeToSubmodule(val);
      });
      this.updateGainVisuals(parseFloat(volSlider.value) || 1.0);
    }
  }

  updateGainVisuals(vol) {
    const label = document.getElementById("shellMasterVolLabel");
    if (label) {
      label.textContent = `${Math.round(vol * 100)}%`;
    }
    // Update SVG dial arc
    const arc = document.getElementById("gainDialArc");
    if (arc) {
      const maxStroke = 63.6; // Arc length of 270 deg circle with r=13.5
      const pct = Math.min(1.5, Math.max(0, vol)) / 1.5;
      const offset = maxStroke * (1 - pct);
      arc.style.strokeDashoffset = offset;
    }
  }

  forwardVolumeToSubmodule(val) {
    try {
      if (this.iframe?.contentWindow) {
        this.iframe.contentWindow.postMessage({ type: "RESONANCE_SET_VOLUME", volume: val }, "*");
        const doc = this.iframe.contentDocument;
        if (doc) {
          const innerVol = doc.getElementById("masterVolSlider");
          if (innerVol && parseFloat(innerVol.value) !== val) {
            innerVol.value = val;
            innerVol.dispatchEvent(new Event("input"));
          }
        }
      }
    } catch (e) {}
  }

  loadModule(modKey) {
    if (!MODULE_ROUTES[modKey]) return;
    this.currentModule = modKey;
    window.location.hash = modKey;

    // Update Top Title Bar Hardware Tabs
    document.querySelectorAll(".nav-tab").forEach((tab) => {
      tab.classList.toggle("active", tab.dataset.module === modKey);
    });

    // Update Drawer Switch Cards
    document.querySelectorAll(".mod-card").forEach((card) => {
      card.classList.toggle("active", card.dataset.module === modKey);
    });

    // Show loading spinner & bust iframe cache
    this.loadingOverlay.classList.add("visible");
    this.iframe.src = `${MODULE_ROUTES[modKey].url}?_t=${Date.now()}`;
  }

  reloadCurrentModule() {
    this.loadingOverlay.classList.add("visible");
    this.iframe.src = `${MODULE_ROUTES[this.currentModule].url}?_t=${Date.now()}`;
  }

  broadcastSync() {
    if (!this.iframe || !this.iframe.contentWindow) return;

    const payload = {
      type: "RESONANCE_SYNC",
      embedded: true,
      module: this.currentModule,
      theme: window.themeManager.getTokens(),
      endpoints: window.orchestrator.endpoints,
      agent: window.orchestrator.getAgentStateSnapshot(),
      stream: this.browserAudio ? this.browserAudio.getSnapshot() : null,
    };

    try {
      this.iframe.contentWindow.postMessage(payload, "*");
    } catch (e) {
      console.warn("Could not postMessage to submodule iframe:", e);
    }
  }

  broadcastAgentState() {
    if (!this.iframe || !this.iframe.contentWindow || !window.orchestrator) return;
    try {
      this.iframe.contentWindow.postMessage(
        {
          type: "RESONANCE_AGENT_STATE",
          agent: window.orchestrator.getAgentStateSnapshot(),
        },
        "*"
      );
    } catch (e) {}
  }

  startBrowserStream(opts = {}) {
    if (!this.browserAudio) {
      return Promise.reject(new Error("Browser audio engine unavailable."));
    }
    const botUrl = opts.botUrl || window.orchestrator?.endpoints?.bot;
    const sourceType =
      opts.sourceType ||
      window.BrowserAudioRedirector?.getPreferredSource?.() ||
      "display";
    const deviceId =
      opts.deviceId !== undefined && opts.deviceId !== null
        ? opts.deviceId
        : (window.BrowserAudioRedirector?.getPreferredDeviceId?.() || "default");
    const deviceLabel =
      opts.deviceLabel ||
      window.BrowserAudioRedirector?.getPreferredDeviceLabel?.() ||
      "";
    const volume = typeof opts.volume === "number"
      ? opts.volume
      : (typeof window.orchestrator?.status?.bot?.data?.browserStreamVolume === "number"
          ? window.orchestrator.status.bot.data.browserStreamVolume
          : 1.0);
    return this.browserAudio.start({ botUrl, sourceType, deviceId, deviceLabel, volume });
  }

  stopBrowserStream() {
    if (!this.browserAudio) return Promise.resolve();
    return this.browserAudio.stop("user_stop");
  }

  setBrowserStreamMuted(muted) {
    if (!this.browserAudio) return false;
    return this.browserAudio.setMuted(muted);
  }

  setBrowserStreamVolume(volume) {
    if (!this.browserAudio) return 1.0;
    return this.browserAudio.setVolume(volume);
  }

  broadcastStreamState(snapshot = null) {
    if (!this.iframe || !this.iframe.contentWindow || !this.browserAudio) return;
    try {
      this.iframe.contentWindow.postMessage(
        {
          type: "RESONANCE_STREAM_STATE",
          stream: snapshot || this.browserAudio.getSnapshot(),
        },
        "*"
      );
    } catch (e) {}
  }

  broadcastStreamLevel(level) {
    if (!this.iframe || !this.iframe.contentWindow || this.currentModule !== "bot") return;
    try {
      this.iframe.contentWindow.postMessage(
        {
          type: "RESONANCE_STREAM_LEVEL",
          level,
        },
        "*"
      );
    } catch (e) {}
  }

  updateStreamButton(snapshot = null) {
    const btn = document.getElementById("btnToggleBrowserStream");
    const led = document.getElementById("streamToggleLed");
    const label = document.getElementById("streamToggleLabel");
    if (!btn || !led || !label) return;

    const snap = snapshot || (this.browserAudio ? this.browserAudio.getSnapshot() : null);
    const botStatus = window.orchestrator?.status?.bot;
    const botOnline = Boolean(botStatus?.online);
    const vcConnected = Boolean(botStatus?.data?.vcConnected);
    const remoteActive = Boolean(botStatus?.data?.browserStreamActive);

    btn.classList.remove("is-offline", "is-ready", "is-streaming", "is-stream-muted", "is-stream-error");
    led.className = "toggle-led";

    if (snap && snap.active) {
      btn.disabled = false;
      if (snap.muted) {
        btn.classList.add("is-stream-muted");
        led.classList.add("stream-muted");
        label.textContent = "MUTED";
        btn.title = "Browser audio stream is muted — click to stop streaming";
      } else {
        btn.classList.add("is-streaming");
        led.classList.add("streaming");
        label.textContent = "LIVE";
        btn.title = `Streaming browser audio to ${snap.channelName || "Discord VC"} — click to stop`;
      }
      return;
    }

    if (snap && (snap.status === "requesting" || snap.status === "connecting")) {
      btn.disabled = false;
      btn.classList.add("is-ready");
      led.classList.add("stream-connecting");
      label.textContent = "SYNC...";
      btn.title = "Connecting browser audio stream...";
      return;
    }

    if (!botOnline) {
      btn.disabled = true;
      btn.classList.add("is-offline");
      led.classList.add("offline");
      label.textContent = "STREAM";
      btn.title = "Discord Bot Gateway is offline";
      return;
    }

    if (!vcConnected) {
      btn.disabled = true;
      btn.classList.add("is-offline");
      led.classList.add("offline");
      label.textContent = "NO VC";
      btn.title = "Bot is not in a voice channel — run /join in Discord first";
      return;
    }

    if (!snap || !snap.supported) {
      btn.disabled = true;
      btn.classList.add("is-stream-error");
      led.classList.add("stream-error");
      label.textContent = "HTTPS";
      btn.title = "Browser audio capture requires HTTPS or localhost";
      return;
    }

    btn.disabled = false;
    btn.classList.add("is-ready");
    if (remoteActive) {
      led.classList.add("streaming");
      label.textContent = "EXT LIVE";
      btn.title = "Another session is streaming to VC — click to take over from this browser";
    } else if (snap.status === "error" && snap.error) {
      btn.classList.add("is-stream-error");
      led.classList.add("stream-error");
      label.textContent = "STREAM";
      btn.title = snap.error;
    } else {
      label.textContent = "STREAM";
      btn.title = "Stream browser tab or system audio into Discord VC";
    }
  }

  openDrawer() {
    this.drawer.classList.add("active");
    this.backdrop.classList.add("active");
  }

  closeDrawer() {
    this.drawer.classList.remove("active");
    this.backdrop.classList.remove("active");
  }

  isDrawerOpen() {
    return this.drawer.classList.contains("active");
  }

  openAboutModal(initialTab = "about") {
    if (!this.aboutBackdrop) return;
    this.setAboutTab(initialTab);
    this.aboutBackdrop.classList.add("active");
    this.aboutBackdrop.setAttribute("aria-hidden", "false");
  }

  closeAboutModal() {
    if (!this.aboutBackdrop) return;
    this.aboutBackdrop.classList.remove("active");
    this.aboutBackdrop.setAttribute("aria-hidden", "true");
  }

  isAboutModalOpen() {
    return Boolean(this.aboutBackdrop?.classList.contains("active"));
  }

  setAboutTab(tabName) {
    const target = tabName === "changelog" ? "changelog" : "about";
    this.activeAboutTab = target;

    document.querySelectorAll(".about-tab-btn").forEach((btn) => {
      const isMatch = btn.dataset.aboutTab === target;
      btn.classList.toggle("active", isMatch);
      btn.setAttribute("aria-selected", isMatch ? "true" : "false");
    });

    document.querySelectorAll(".about-tab-panel").forEach((panel) => {
      panel.classList.toggle("active", panel.dataset.aboutPanel === target);
    });
  }

  _syncVersionBadges(rawVersion) {
    const clean = String(rawVersion || window.RESONANCE_APP_VERSION || "1.3.0").replace(/^v/i, "");
    const label = `v${clean}`;
    const drawerPill = document.getElementById("drawerVersionPill");
    const modalPill = document.getElementById("aboutModalVersionPill");
    if (drawerPill) drawerPill.textContent = label;
    if (modalPill) modalPill.textContent = label;
  }

  _initAboutChangelog() {
    const entries = Array.isArray(window.RESONANCE_CHANGELOG) ? window.RESONANCE_CHANGELOG : [];
    const liveVer = window.orchestrator?.shellStatus?.version || window.RESONANCE_APP_VERSION || entries[0]?.version || "1.3.0";
    this._syncVersionBadges(liveVer);

    const countBadge = document.getElementById("changelogCountBadge");
    if (countBadge) {
      countBadge.textContent = String(entries.length);
    }

    this._renderChangelogVersionFilters(entries);
    this._renderChangelogTimeline();
  }

  _renderChangelogVersionFilters(entries) {
    const container = document.getElementById("changelogVersionFilters");
    if (!container) return;
    container.textContent = "";

    const makeChip = (value, label) => {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "changelog-ver-chip" + (this.changelogSelectedVersion === value ? " active" : "");
      btn.textContent = label;
      btn.addEventListener("click", () => {
        this.changelogSelectedVersion = value;
        container.querySelectorAll(".changelog-ver-chip").forEach((el) => {
          el.classList.toggle("active", el === btn);
        });
        this._renderChangelogTimeline();
      });
      return btn;
    };

    container.appendChild(makeChip("all", "All"));
    entries.forEach((entry) => {
      container.appendChild(makeChip(entry.version, `v${entry.version}`));
    });
  }

  _renderChangelogTimeline() {
    const container = document.getElementById("changelogTimeline");
    if (!container) return;
    container.textContent = "";

    const entries = Array.isArray(window.RESONANCE_CHANGELOG) ? window.RESONANCE_CHANGELOG : [];
    const q = this.changelogQuery;

    const filtered = entries
      .filter((entry) => this.changelogSelectedVersion === "all" || entry.version === this.changelogSelectedVersion)
      .map((entry) => {
        if (!q) return entry;
        const headerMatch =
          `v${entry.version}`.toLowerCase().includes(q) ||
          String(entry.title || "").toLowerCase().includes(q) ||
          String(entry.summary || "").toLowerCase().includes(q) ||
          String(entry.tag || "").toLowerCase().includes(q);
        if (headerMatch) return entry;
        const matchingChanges = (entry.changes || []).filter(
          (ch) =>
            String(ch.text || "").toLowerCase().includes(q) ||
            String(ch.type || "").toLowerCase().includes(q)
        );
        if (matchingChanges.length === 0) return null;
        return { ...entry, changes: matchingChanges };
      })
      .filter(Boolean);

    if (filtered.length === 0) {
      const empty = document.createElement("div");
      empty.className = "changelog-empty";
      empty.textContent = "No matching release notes found.";
      container.appendChild(empty);
      return;
    }

    filtered.forEach((entry, idx) => {
      const isLatest = entries[0] && entry.version === entries[0].version;
      const card = document.createElement("article");
      card.className = "changelog-card" + (isLatest ? " is-latest" : "");

      const head = document.createElement("div");
      head.className = "changelog-card-head";

      const verRow = document.createElement("div");
      verRow.className = "changelog-ver-row";

      const verNum = document.createElement("span");
      verNum.className = "changelog-ver-num";
      verNum.textContent = `v${entry.version}`;
      verRow.appendChild(verNum);

      if (entry.tag) {
        const tag = document.createElement("span");
        tag.className = "changelog-tag" + (isLatest && idx === 0 ? " is-latest" : "");
        tag.textContent = entry.tag;
        verRow.appendChild(tag);
      }

      head.appendChild(verRow);
      card.appendChild(head);

      if (entry.title) {
        const titleEl = document.createElement("div");
        titleEl.className = "changelog-card-title";
        titleEl.textContent = entry.title;
        card.appendChild(titleEl);
      }

      if (entry.summary) {
        const summaryEl = document.createElement("p");
        summaryEl.className = "changelog-card-summary";
        summaryEl.textContent = entry.summary;
        card.appendChild(summaryEl);
      }

      const list = document.createElement("ul");
      list.className = "changelog-list";

      (entry.changes || []).forEach((item) => {
        const li = document.createElement("li");
        li.className = "changelog-item";

        const kind = String(item.type || "added").toLowerCase();
        const typeBadge = document.createElement("span");
        typeBadge.className = `changelog-type type-${kind}`;
        typeBadge.textContent = kind;

        const textSpan = document.createElement("span");
        textSpan.textContent = item.text || "";

        li.appendChild(typeBadge);
        li.appendChild(textSpan);
        list.appendChild(li);
      });

      card.appendChild(list);
      container.appendChild(card);
    });
  }
}

// Initialize on DOM load
window.addEventListener("DOMContentLoaded", () => {
  window.themeManager?.syncDrawerControls();
  window.orchestrator?.hydrateDrawerInputs();
  window.shell = new ShellController();
  window.orchestrator?.startPolling();
});
