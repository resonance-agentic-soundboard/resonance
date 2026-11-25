/**
 * Resonance Orchestrator: Multi-service health polling & global playback control.
 * Monitors Bot (:8443), Agent (:8444), and Videology (:8445).
 */
class Orchestrator {
  constructor() {
    this.shellStatus = null;
    this.connectionMode = "direct"; // "direct" | "local" | "remote" | "custom"
    this.remoteUrl = "";
    this._remotePanelOpen = false;
    this.endpoints = this._buildDefaultDirectEndpoints();
    this.status = {
      bot: { online: false, data: null, latency: 0 },
      agent: { online: false, data: null, latency: 0 },
      videology: { online: false, data: null, latency: 0 },
    };
    this.pollTimer = null;
    this._loadEndpoints();
  }

  _buildDefaultDirectEndpoints() {
    if (window.location.protocol === "https:") {
      return this.buildProxyEndpoints(window.location.origin);
    }
    const host = window.location.hostname || "127.0.0.1";
    return {
      bot: `http://${host}:8443`,
      agent: `http://${host}:8444`,
      videology: `http://${host}:8445`,
    };
  }

  buildProxyEndpoints(baseOrigin) {
    const origin = String(baseOrigin || window.location.origin).trim().replace(/\/+$/, "");
    return {
      bot: `${origin}/proxy/bot`,
      agent: `${origin}/proxy/agent`,
      videology: `${origin}/proxy/videology`,
    };
  }

  _normalizeServerUrl(rawUrl) {
    let val = String(rawUrl || "").trim().replace(/\/+$/, "");
    if (!val) return "";
    if (!/^https?:\/\//i.test(val)) {
      const scheme = window.location.protocol === "https:" ? "https" : "http";
      val = `${scheme}://${val}`;
    }
    return val;
  }

  _loadEndpoints() {
    try {
      const savedMode = localStorage.getItem("resonance_connection_mode");
      const savedRemote = localStorage.getItem("resonance_remote_url");
      if (savedMode) {
        this.connectionMode = savedMode;
      }
      if (savedRemote) {
        this.remoteUrl = savedRemote;
        if (this.connectionMode === "remote") {
          this._remotePanelOpen = true;
        }
      }
      const stored = localStorage.getItem("resonance_endpoints");
      if (stored) {
        const parsed = JSON.parse(stored);
        const isHttps = window.location.protocol === "https:";
        const hasPlainHttp =
          parsed &&
          typeof parsed === "object" &&
          Object.values(parsed).some((u) => typeof u === "string" && u.trim().startsWith("http://"));
        if (isHttps && hasPlainHttp && this.connectionMode !== "remote") {
          this.connectionMode = "local";
          this.endpoints = this.buildProxyEndpoints(window.location.origin);
        } else {
          this.endpoints = Object.assign(this.endpoints, parsed);
        }
      }
    } catch (e) {}
  }

  _persistConnectionPrefs() {
    try {
      localStorage.setItem("resonance_connection_mode", this.connectionMode);
      localStorage.setItem("resonance_remote_url", this.remoteUrl || "");
      localStorage.setItem("resonance_endpoints", JSON.stringify(this.endpoints));
    } catch (e) {}
  }

  hydrateDrawerInputs() {
    const botEl = document.getElementById("endpointBot");
    const agentEl = document.getElementById("endpointAgent");
    const videoEl = document.getElementById("endpointVideology");
    if (botEl && document.activeElement !== botEl) botEl.value = this.endpoints.bot || "";
    if (agentEl && document.activeElement !== agentEl) agentEl.value = this.endpoints.agent || "";
    if (videoEl && document.activeElement !== videoEl) videoEl.value = this.endpoints.videology || "";

    const remoteEl = document.getElementById("remoteServerUrl");
    if (remoteEl && document.activeElement !== remoteEl && this.remoteUrl) {
      remoteEl.value = this.remoteUrl;
    }
    this.updateModeUI();
  }

  async detectGateway() {
    try {
      const controller = new AbortController();
      const id = setTimeout(() => controller.abort(), 1500);
      const res = await fetch("/api/shell/status", { signal: controller.signal });
      clearTimeout(id);
      const contentType = (res.headers.get("content-type") || "").toLowerCase();
      if (!res.ok || !contentType.includes("application/json")) {
        return false;
      }
      const data = await res.json();
      if (!data || data.gateway !== true) {
        return false;
      }

      const prevEndpoints = JSON.stringify(this.endpoints);
      this.shellStatus = data;

      const hasInsecureStoredEndpoints =
        window.location.protocol === "https:" &&
        Object.values(this.endpoints || {}).some((u) => typeof u === "string" && u.startsWith("http://"));

      if (data.appMode === "desktop" && data.mode === "remote" && data.remoteUrl) {
        this.connectionMode = "remote";
        this.remoteUrl = data.remoteUrl;
        this._remotePanelOpen = true;
        this.endpoints = this.buildProxyEndpoints(data.remoteUrl);
        this._persistConnectionPrefs();
      } else if (
        hasInsecureStoredEndpoints ||
        (this.connectionMode !== "custom" &&
          !((data.appMode === "cli" || data.appMode === "docker") && this.connectionMode === "remote"))
      ) {
        this.connectionMode = "local";
        if (data.remoteUrl && !this.remoteUrl) {
          this.remoteUrl = data.remoteUrl;
        }
        this.endpoints = this.buildProxyEndpoints(window.location.origin);
        this._persistConnectionPrefs();
      }

      this.hydrateDrawerInputs();
      if (JSON.stringify(this.endpoints) !== prevEndpoints) {
        window.dispatchEvent(new CustomEvent("resonance:endpoints_updated", { detail: this.endpoints }));
      }
      window.dispatchEvent(new CustomEvent("resonance:shell_status", { detail: data }));
      return true;
    } catch (e) {
      return false;
    }
  }

  openRemoteModePrompt() {
    this._remotePanelOpen = true;
    this.updateModeUI();
    const remoteEl = document.getElementById("remoteServerUrl");
    if (remoteEl) {
      remoteEl.focus();
    }
  }

  async switchToLocalMode() {
    this._remotePanelOpen = false;
    if (this.shellStatus && this.shellStatus.gateway) {
      try {
        await fetch("/api/shell/mode", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ mode: "local", stopLocalWorkers: true }),
        });
      } catch (e) {}
      this.connectionMode = "local";
      this.endpoints = this.buildProxyEndpoints(window.location.origin);
      await this.detectGateway();
    } else {
      this.connectionMode = "direct";
      this.endpoints = this._buildDefaultDirectEndpoints();
    }
    this._persistConnectionPrefs();
    this.hydrateDrawerInputs();
    await this.pollAll();
    window.dispatchEvent(new CustomEvent("resonance:endpoints_updated", { detail: this.endpoints }));
  }

  async connectRemoteServer(rawUrl) {
    const normalized = this._normalizeServerUrl(rawUrl);
    if (!normalized) return false;
    this.remoteUrl = normalized;
    this.connectionMode = "remote";
    this._remotePanelOpen = true;

    if (this.shellStatus && this.shellStatus.gateway) {
      try {
        const res = await fetch("/api/shell/mode", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            mode: "remote",
            remoteUrl: normalized,
            stopLocalWorkers: true,
          }),
        });
        if (!res.ok) {
          return false;
        }
      } catch (e) {
        return false;
      }
      await this.detectGateway();
    }

    this.endpoints = this.buildProxyEndpoints(normalized);
    this._persistConnectionPrefs();
    this.hydrateDrawerInputs();
    await this.pollAll();
    window.dispatchEvent(new CustomEvent("resonance:endpoints_updated", { detail: this.endpoints }));
    return true;
  }

  async installDenoRuntime() {
    if (!this.shellStatus || !this.shellStatus.gateway) return null;
    const res = await fetch("/api/shell/runtimes/deno", { method: "POST" });
    const data = await res.json().catch(() => ({}));
    if (res.ok) {
      await this.detectGateway();
    }
    return { ok: res.ok, data };
  }

  updateModeUI() {
    const btnLocal = document.getElementById("btnModeLocal");
    const btnRemote = document.getElementById("btnModeRemote");
    const remoteBox = document.getElementById("remoteServerBox");
    const descEl = document.getElementById("modeDescriptionText");
    const gwBox = document.getElementById("gatewayInfoBox");
    const gwModeLabel = document.getElementById("gatewayModeLabel");
    const gwBadges = document.getElementById("gatewayRuntimeBadges");
    const gwDenoRow = document.getElementById("gatewayDenoRow");

    const isRemoteActive = this.connectionMode === "remote";
    const showRemoteBox = isRemoteActive || this._remotePanelOpen;

    if (btnLocal) btnLocal.classList.toggle("active", !showRemoteBox && !isRemoteActive);
    if (btnRemote) btnRemote.classList.toggle("active", showRemoteBox || isRemoteActive);
    if (remoteBox) remoteBox.style.display = showRemoteBox ? "flex" : "none";

    if (descEl) {
      if (isRemoteActive && this.remoteUrl) {
        descEl.textContent = `Connected to remote Resonance server (${this.remoteUrl}).`;
      } else if (showRemoteBox) {
        descEl.textContent = "Enter a remote Resonance host URL (:8440) to pause local workers and proxy remotely.";
      } else if (this.shellStatus && this.shellStatus.gateway) {
        const label =
          this.shellStatus.appMode === "desktop"
            ? "Desktop Local Stack"
            : this.shellStatus.appMode === "docker"
              ? "Docker Reverse Proxy"
              : "Unified CLI Gateway";
        descEl.textContent = `Running ${label} via single-port proxy (:8440/proxy/*).`;
      } else {
        descEl.textContent = "Uses the local Resonance stack services.";
      }
    }

    if (gwBox) {
      if (this.shellStatus && this.shellStatus.gateway) {
        gwBox.style.display = "flex";
        const isDocker = this.shellStatus.appMode === "docker";
        const modeText =
          this.shellStatus.appMode === "desktop"
            ? "Desktop App"
            : isDocker
              ? "Docker Web"
              : "CLI Server";
        if (gwModeLabel) {
          const ver = this.shellStatus.version ? ` v${this.shellStatus.version}` : "";
          gwModeLabel.textContent = `${modeText}${ver}`;
        }
        if (isDocker || !this.shellStatus.runtimes) {
          if (gwBadges) {
            gwBadges.textContent =
              window.location.protocol === "https:" ? "TLS HTTPS • /proxy/*" : "Single-port /proxy/*";
          }
          if (gwDenoRow) {
            gwDenoRow.style.display = "none";
          }
        } else {
          const rt = this.shellStatus.runtimes || {};
          const ffOk = Boolean(rt.ffmpeg);
          const opusOk = Boolean(rt.opus);
          const denoOk = Boolean(rt.deno || rt.jsRuntime);
          if (gwBadges) {
            gwBadges.textContent = `FFmpeg:${ffOk ? "OK" : "--"} • Opus:${opusOk ? "OK" : "--"} • YT-JS:${denoOk ? "OK" : "Lazy"}`;
          }
          if (gwDenoRow) {
            gwDenoRow.style.display = (!denoOk && !isRemoteActive) ? "flex" : "none";
          }
        }
      } else {
        gwBox.style.display = "none";
      }
    }
  }

  _isAgentAwake(ear) {
    if (!ear || ear.transcriptionMuted) return false;
    return Boolean(ear.conversingUser || Number(ear.conversingRemainingSec) > 0);
  }

  getAgentStateSnapshot() {
    const a = this.status.agent;
    const ear = a?.data?.ear || null;
    const online = Boolean(a?.online);
    const transcriptionMuted = online && Boolean(ear?.transcriptionMuted);
    const isAwake = online && !transcriptionMuted && this._isAgentAwake(ear);
    return {
      online,
      isAwake,
      transcriptionMuted,
      activeCharacterId: a?.data?.activeCharacterId || null,
      connected: Boolean(ear?.connected),
      speakingTts: Boolean(ear?.speakingTts),
      conversingUser: ear?.conversingUser || null,
      conversingRemainingSec: Number(ear?.conversingRemainingSec || 0),
      lastSpeaker: ear?.lastSpeaker || null,
      lastTranscript: ear?.lastTranscript || null,
      packetsReceived: Number(ear?.packetsReceived || 0),
    };
  }

  saveEndpoints(newEndpoints) {
    const cleaned = {};
    for (const [k, v] of Object.entries(newEndpoints || {})) {
      if (typeof v === "string" && v.trim()) {
        cleaned[k] = v.trim().replace(/\/+$/, "");
      }
    }
    this.connectionMode = "custom";
    this._remotePanelOpen = false;
    this.endpoints = Object.assign(this.endpoints, cleaned);
    this._persistConnectionPrefs();
    this.hydrateDrawerInputs();
    this.pollAll();
    window.dispatchEvent(new CustomEvent("resonance:endpoints_updated", { detail: this.endpoints }));
  }

  async checkService(name, url, path = "/api/health") {
    const t0 = performance.now();
    try {
      const controller = new AbortController();
      const id = setTimeout(() => controller.abort(), 2500);
      const res = await fetch(`${url}${path}`, { signal: controller.signal });
      clearTimeout(id);
      const latency = Math.round(performance.now() - t0);
      if (res.ok) {
        const data = await res.json().catch(() => ({}));
        this.status[name] = { online: true, data, latency };
      } else {
        this.status[name] = { online: false, data: null, latency, error: `HTTP ${res.status}` };
      }
    } catch (err) {
      this.status[name] = { online: false, data: null, latency: 0, error: err.message };
    }
  }

  async pollAll() {
    await Promise.all([
      this.checkService("bot", this.endpoints.bot),
      this.checkService("agent", this.endpoints.agent),
      this.checkService("videology", this.endpoints.videology),
    ]);
    this.updateUI();
    window.dispatchEvent(new CustomEvent("resonance:health_updated", { detail: this.status }));
  }

  async startPolling(intervalMs = 4000) {
    if (this.pollTimer) clearInterval(this.pollTimer);
    await this.detectGateway();
    this.pollAll();
    this.pollTimer = setInterval(() => {
      this.pollAll();
      if (this.shellStatus && this.shellStatus.gateway) {
        this.detectGateway();
      }
    }, intervalMs);
  }

  stopPolling() {
    if (this.pollTimer) clearInterval(this.pollTimer);
    this.pollTimer = null;
  }

  updateUI() {
    // 0. Consolidated Hardware System Status Indicator
    const sysDot = document.getElementById("sysStatusDot");
    const sysText = document.getElementById("sysStatusText");
    const sysPill = document.getElementById("sysStatusPill");
    if (sysDot && sysText) {
      const services = [this.status.bot, this.status.agent, this.status.videology];
      const onlineCount = services.filter(s => s.online).length;
      if (onlineCount === 3) {
        sysDot.className = "status-led online";
        sysText.textContent = "SYS OK";
        if (sysPill) sysPill.setAttribute("data-status", "ok");
      } else if (onlineCount > 0) {
        sysDot.className = "status-led warn";
        sysText.textContent = `${onlineCount}/3 OK`;
        if (sysPill) sysPill.setAttribute("data-status", "warn");
      } else {
        sysDot.className = "status-led offline";
        sysText.textContent = "SYS ERR";
        if (sysPill) sysPill.setAttribute("data-status", "error");
      }
    }

    // 1. Bot Indicator
    const botDot = document.getElementById("botHealthDot");
    const botText = document.getElementById("botHealthText");
    const botVc = document.getElementById("botVcPill");

    if (botDot && botText) {
      const b = this.status.bot;
      if (b.online) {
        botDot.className = "status-dot online";
        botText.textContent = `Bot: ${b.latency}ms`;
        if (botVc) {
          const inVc = b.data?.vcConnected;
          botVc.style.display = inVc ? "flex" : "none";
          if (inVc) {
            document.getElementById("botVcChannel").textContent = b.data?.channelName || "Connected";
          }
        }
      } else {
        botDot.className = "status-dot offline";
        botText.textContent = "Bot: Offline";
        if (botVc) botVc.style.display = "none";
      }
    }

    if (window.shell && typeof window.shell.updateStreamButton === "function") {
      window.shell.updateStreamButton();
    }

    // 2. Agent Indicator & Shell Hardware Wake/Sleep Switch
    const agentDot = document.getElementById("agentHealthDot");
    const agentText = document.getElementById("agentHealthText");
    const agentToggleBtn = document.getElementById("btnToggleAgent");
    const agentToggleLed = document.getElementById("agentToggleLed");
    const agentToggleLabel = document.getElementById("agentToggleLabel");
    const snap = this.getAgentStateSnapshot();

    if (agentDot && agentText) {
      if (snap.online) {
        agentDot.className = "status-dot online";
        const stateLabel = snap.transcriptionMuted
          ? "Muted"
          : (snap.speakingTts ? "Speaking" : (snap.isAwake ? "Awake" : "Sleeping"));
        agentText.textContent = `Agent: ${stateLabel}`;
      } else {
        agentDot.className = "status-dot offline";
        agentText.textContent = "Agent: Offline";
      }
    }

    if (agentToggleBtn) {
      if (snap.online && snap.transcriptionMuted) {
        agentToggleBtn.disabled = true;
        agentToggleBtn.classList.remove("is-awake", "is-sleep");
        agentToggleBtn.classList.add("is-offline");
        if (agentToggleLed) {
          agentToggleLed.className = "toggle-led offline";
        }
        if (agentToggleLabel) {
          agentToggleLabel.textContent = "MUTED";
        }
        agentToggleBtn.title = "Transcription is muted — use /listen or Bot Gateway to resume";
      } else if (snap.online) {
        agentToggleBtn.disabled = false;
        agentToggleBtn.classList.toggle("is-awake", snap.isAwake);
        agentToggleBtn.classList.toggle("is-sleep", !snap.isAwake);
        agentToggleBtn.classList.remove("is-offline");
        if (agentToggleLed) {
          agentToggleLed.className = `toggle-led ${snap.isAwake ? "awake" : "sleep"}`;
        }
        if (agentToggleLabel) {
          agentToggleLabel.textContent = snap.isAwake ? "SLEEP" : "WAKE";
        }
        agentToggleBtn.title = snap.isAwake
          ? "Agent is awake — click to put to sleep"
          : "Agent is sleeping — click to wake";
      } else {
        agentToggleBtn.disabled = true;
        agentToggleBtn.classList.remove("is-awake", "is-sleep");
        agentToggleBtn.classList.add("is-offline");
        if (agentToggleLed) {
          agentToggleLed.className = "toggle-led offline";
        }
        if (agentToggleLabel) {
          agentToggleLabel.textContent = "OFFLINE";
        }
        agentToggleBtn.title = "Agent service is offline";
      }
    }

    // 3. Videology Indicator
    const videoDot = document.getElementById("videoHealthDot");
    const videoText = document.getElementById("videoHealthText");
    if (videoDot && videoText) {
      const v = this.status.videology;
      if (v.online) {
        videoDot.className = "status-dot online";
        videoText.textContent = `Videology: Live`;
      } else {
        videoDot.className = "status-dot offline";
        videoText.textContent = "Videology: Offline";
      }
    }

    // 4. Drawer Mini Cards
    const offlineHint = (portLabel) => {
      if (this.connectionMode === "remote") return "Remote unreachable";
      return `Port :${portLabel} unreachable`;
    };

    const dBotVal = document.getElementById("drawerBotVal");
    const dBotSub = document.getElementById("drawerBotSub");
    if (dBotVal && dBotSub) {
      const b = this.status.bot;
      dBotVal.textContent = b.online ? "ONLINE" : "OFFLINE";
      dBotVal.style.color = b.online ? "var(--brand)" : "var(--danger)";
      dBotSub.textContent = b.online ? `${b.latency}ms • ${b.data?.catalogCount || 0} sounds` : offlineHint("8443");
    }

    const dAgentVal = document.getElementById("drawerAgentVal");
    const dAgentSub = document.getElementById("drawerAgentSub");
    if (dAgentVal && dAgentSub) {
      const a = this.status.agent;
      dAgentVal.textContent = a.online ? "ONLINE" : "OFFLINE";
      dAgentVal.style.color = a.online ? "var(--brand)" : "var(--danger)";
      dAgentSub.textContent = a.online ? `${a.data?.model || a.data?.llm?.model || "AI Brain"} • ${a.latency}ms` : offlineHint("8444");
    }

    const dVideoVal = document.getElementById("drawerVideoVal");
    const dVideoSub = document.getElementById("drawerVideoSub");
    if (dVideoVal && dVideoSub) {
      const v = this.status.videology;
      dVideoVal.textContent = v.online ? "ONLINE" : "OFFLINE";
      dVideoVal.style.color = v.online ? "var(--brand)" : "var(--danger)";
      dVideoSub.textContent = v.online ? `${v.data?.cachedItems || 0} cached items` : offlineHint("8445");
    }

    const popPortPill = document.querySelector("#sysTelemetryPopover .port-pill");
    if (popPortPill) {
      if (this.connectionMode === "remote") {
        popPortPill.textContent = "REMOTE";
      } else if (this.shellStatus && this.shellStatus.gateway) {
        if (this.shellStatus.appMode === "desktop") {
          popPortPill.textContent = "DESKTOP";
        } else if (this.shellStatus.appMode === "docker") {
          popPortPill.textContent = window.location.protocol === "https:" ? "HTTPS :8440" : "PROXY :8440";
        } else {
          popPortPill.textContent = "CLI :8440";
        }
      } else {
        popPortPill.textContent = ":8440";
      }
    }
    this.updateModeUI();
  }

  // Orchestration Actions
  async stopAllAudio() {
    const promises = [];
    // Stop Bot Mixer
    promises.push(
      fetch(`${this.endpoints.bot}/api/stop`, { method: "POST" }).catch(() => {})
    );
    // Interrupt Agent TTS
    promises.push(
      fetch(`${this.endpoints.agent}/api/interrupt`, { method: "POST" }).catch(() => {})
    );
    await Promise.all(promises);
  }

  async toggleAgentState(explicitAction = null) {
    const a = this.status.agent;
    if (!a.online || a.data?.ear?.transcriptionMuted) return false;
    const isAwake = this._isAgentAwake(a.data?.ear);
    let path;
    if (explicitAction === "wake") {
      path = "/api/wake";
    } else if (explicitAction === "sleep") {
      path = "/api/sleep";
    } else {
      path = isAwake ? "/api/sleep" : "/api/wake";
    }
    const res = await fetch(`${this.endpoints.agent}${path}`, { method: "POST" }).catch(() => null);
    await this.pollAll();
    return Boolean(res && res.ok);
  }

  async toggleAgentMute(explicitAction = null) {
    const a = this.status.agent;
    if (!a.online) return false;
    const isMuted = Boolean(a.data?.ear?.transcriptionMuted);
    let path;
    if (explicitAction === "mute") {
      path = "/api/mute";
    } else if (explicitAction === "listen") {
      path = "/api/listen";
    } else {
      path = isMuted ? "/api/listen" : "/api/mute";
    }
    const res = await fetch(`${this.endpoints.agent}${path}`, { method: "POST" }).catch(() => null);
    await this.pollAll();
    return Boolean(res && res.ok);
  }
}

window.orchestrator = new Orchestrator();
