/**
 * Resonance Themes: Presets & CSS Custom Property Token Management.
 * Manages the color palette synchronized down to all submodule iframes.
 */
const THEME_PRESETS = {
  emerald: {
    name: "Obsidian Hardware (Default)",
    tokens: {
      "--bg-base": "#070809",
      "--bg-surface": "#111316",
      "--bg-card": "#181A1F",
      "--bg-card-hover": "#21242b",
      "--border": "#21252d",
      "--border-hover": "#333a46",
      "--text-main": "#f3f4f6",
      "--text-muted": "#94a3b8",
      "--text-dim": "#64748b",
      "--brand": "#10B981",
      "--brand-glow": "#00E676",
      "--brand-hover": "#059669",
      "--danger": "#EF4444",
      "--danger-glow": "#FF2A55",
    },
  },
  cyberpunk: {
    name: "Cyberpunk Amber",
    tokens: {
      "--bg-base": "#0e0d0b",
      "--bg-surface": "#171510",
      "--bg-card": "#1f1c15",
      "--bg-card-hover": "#2a251b",
      "--border": "#3b3420",
      "--border-hover": "#574d30",
      "--text-main": "#fef3c7",
      "--text-muted": "#d4b886",
      "--text-dim": "#786548",
      "--brand": "#f59e0b",
      "--brand-glow": "#fbbf24",
      "--brand-hover": "#d97706",
      "--danger": "#ef4444",
      "--danger-glow": "#ff3b5c",
    },
  },
  midnight: {
    name: "Midnight Violet",
    tokens: {
      "--bg-base": "#0c0a14",
      "--bg-surface": "#141124",
      "--bg-card": "#1c1833",
      "--bg-card-hover": "#262044",
      "--border": "#2f2757",
      "--border-hover": "#443980",
      "--text-main": "#f5f3ff",
      "--text-muted": "#a78bfa",
      "--text-dim": "#6d5b99",
      "--brand": "#a855f7",
      "--brand-glow": "#c084fc",
      "--brand-hover": "#9333ea",
      "--danger": "#ef4444",
      "--danger-glow": "#fb7185",
    },
  },
  ocean: {
    name: "Deep Ocean Sky",
    tokens: {
      "--bg-base": "#070d14",
      "--bg-surface": "#0c1524",
      "--bg-card": "#121f33",
      "--bg-card-hover": "#1a2c47",
      "--border": "#1b3354",
      "--border-hover": "#264875",
      "--text-main": "#f0f9ff",
      "--text-muted": "#7dd3fc",
      "--text-dim": "#486e94",
      "--brand": "#38bdf8",
      "--brand-glow": "#7dd3fc",
      "--brand-hover": "#0284c7",
      "--danger": "#ef4444",
      "--danger-glow": "#ff4d6d",
    },
  },
  crimson: {
    name: "Crimson Forge",
    tokens: {
      "--bg-base": "#120a0b",
      "--bg-surface": "#1c1012",
      "--bg-card": "#261518",
      "--bg-card-hover": "#331c20",
      "--border": "#3d1e23",
      "--border-hover": "#5c2d35",
      "--text-main": "#ffe4e6",
      "--text-muted": "#fb7185",
      "--text-dim": "#914853",
      "--brand": "#f43f5e",
      "--brand-glow": "#fb7185",
      "--brand-hover": "#e11d48",
      "--danger": "#dc2626",
      "--danger-glow": "#ff2a55",
    },
  },
  slate: {
    name: "Monochrome Slate",
    tokens: {
      "--bg-base": "#0f172a",
      "--bg-surface": "#1e293b",
      "--bg-card": "#334155",
      "--bg-card-hover": "#3e4e66",
      "--border": "#475569",
      "--border-hover": "#64748b",
      "--text-main": "#f8fafc",
      "--text-muted": "#cbd5e1",
      "--text-dim": "#94a3b8",
      "--brand": "#94a3b8",
      "--brand-glow": "#e2e8f0",
      "--brand-hover": "#cbd5e1",
      "--danger": "#ef4444",
      "--danger-glow": "#f87171",
    },
  },
};

class ThemeManager {
  constructor() {
    this.activePresetKey = "emerald";
    this.currentTokens = Object.assign({}, THEME_PRESETS.emerald.tokens);
    this._load();
  }

  _load() {
    try {
      const savedKey = localStorage.getItem("resonance_theme_preset");
      const savedCustom = localStorage.getItem("resonance_theme_custom");

      if (savedCustom) {
        this.currentTokens = Object.assign({}, THEME_PRESETS.emerald.tokens, JSON.parse(savedCustom));
        this.activePresetKey = savedKey || "custom";
      } else if (savedKey && THEME_PRESETS[savedKey]) {
        this.activePresetKey = savedKey;
        this.currentTokens = Object.assign({}, THEME_PRESETS.emerald.tokens, THEME_PRESETS[savedKey].tokens);
      } else {
        this.currentTokens = Object.assign({}, THEME_PRESETS.emerald.tokens);
      }
    } catch (e) {}

    this.applyToDOM();
  }

  applyToDOM() {
    const root = document.documentElement;
    for (const [token, val] of Object.entries(this.currentTokens)) {
      root.style.setProperty(token, val);
    }
    this.syncDrawerControls();
  }

  syncDrawerControls() {
    document.querySelectorAll(".preset-chip[data-preset]").forEach((chip) => {
      chip.classList.toggle("active", chip.dataset.preset === this.activePresetKey);
    });

    const syncPicker = (id, tokenName) => {
      const el = document.getElementById(id);
      const val = this.currentTokens[tokenName];
      if (el && typeof val === "string" && /^#[0-9a-fA-F]{6}$/.test(val)) {
        el.value = val;
      }
    };
    syncPicker("pickerBrand", "--brand");
    syncPicker("pickerCard", "--bg-card");
    syncPicker("pickerBase", "--bg-base");
  }

  setPreset(presetKey) {
    if (!THEME_PRESETS[presetKey]) return;
    this.activePresetKey = presetKey;
    this.currentTokens = Object.assign({}, THEME_PRESETS.emerald.tokens, THEME_PRESETS[presetKey].tokens);
    try {
      localStorage.setItem("resonance_theme_preset", presetKey);
      localStorage.removeItem("resonance_theme_custom");
    } catch (e) {}
    this.applyToDOM();
    window.dispatchEvent(new CustomEvent("resonance:theme_changed", { detail: this.currentTokens }));
  }

  setToken(token, val) {
    if (!token.startsWith("--") || !val) return;
    this.currentTokens[token] = val;
    if (token === "--brand") {
      this.currentTokens["--brand-glow"] = val;
    }
    this.activePresetKey = "custom";
    try {
      localStorage.setItem("resonance_theme_preset", "custom");
      localStorage.setItem("resonance_theme_custom", JSON.stringify(this.currentTokens));
    } catch (e) {}
    this.applyToDOM();
    window.dispatchEvent(new CustomEvent("resonance:theme_changed", { detail: this.currentTokens }));
  }

  reset() {
    this.setPreset("emerald");
  }

  getTokens() {
    return Object.assign({}, this.currentTokens);
  }
}

window.themeManager = new ThemeManager();
